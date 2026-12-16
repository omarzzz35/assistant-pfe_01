"""Accès aux modèles locaux : Ollama (LLM, embeddings) et llama-server (reranker)."""
from __future__ import annotations

import json
import math
import time
from typing import Iterator

import httpx
import numpy as np

from . import config as C


class ServiceError(RuntimeError):
    """Erreur compréhensible, affichable telle quelle à l'utilisateur."""


_http = httpx.Client(timeout=httpx.Timeout(180, connect=4), trust_env=False)


def _options(**kw) -> dict:
    opt = {"num_ctx": C.LLM_NUM_CTX, "temperature": 0.0, "num_predict": C.LLM_MAX_TOKENS, "repeat_penalty": 1.05, "seed": 7, **kw}
    if C.LLM_NUM_GPU >= 0:
        opt["num_gpu"] = C.LLM_NUM_GPU
    return opt


def embed(texts: list[str], batch: int = 16) -> np.ndarray:
    out = []
    opts = {"num_gpu": C.EMBED_NUM_GPU} if C.EMBED_NUM_GPU >= 0 else {}
    for i in range(0, len(texts), batch):
        try:
            r = _http.post(f"{C.OLLAMA_URL}/api/embed", json={"model": C.EMBED_MODEL, "input": texts[i:i + batch], "truncate": True, "keep_alive": -1, "options": opts})
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise ServiceError(f"Le moteur de recherche sémantique (Ollama, modèle {C.EMBED_MODEL}) ne répond pas.") from e
        out += r.json()["embeddings"]
    v = np.asarray(out, dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def _bulk(texts: list[str]) -> list | None:
    """Vecteurs du serveur dédié ; None s'il refuse le lot (passage trop long)."""
    r = _http.post(f"{C.EMBED_BULK_URL}/v1/embeddings", json={"input": texts}, timeout=httpx.Timeout(300, connect=2))
    if r.status_code >= 400:
        return None
    return [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]


def embed_bulk(texts: list[str]) -> np.ndarray:
    """Indexation en masse : serveur de vecteurs sur la carte graphique s'il est démarré, sinon Ollama."""
    try:
        out = _bulk(texts)
        if out is None:                               # un seul passage trop dense fait refuser le lot : on ne raccourcit que lui
            out = []
            for t in texts:
                one = next((v for n in (6000, 2500, 1200, 500, 200) if (v := _bulk([t[:n]]))), None)
                if one is None:
                    raise ValueError("passage refusé")
                out += one
        v = np.asarray(out, dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    except (httpx.HTTPError, KeyError, ValueError):
        return embed([t[:2500] for t in texts])


def chat_stream(messages: list[dict], **opts) -> Iterator[str]:
    body = {"model": C.LLM_MODEL, "messages": messages, "stream": True, "keep_alive": -1, "options": _options(**opts)}
    try:
        with _http.stream("POST", f"{C.OLLAMA_URL}/api/chat", json=body) as r:
            if r.status_code != 200:
                r.read()
                raise ServiceError(f"Le modèle de langage {C.LLM_MODEL} a refusé la demande. Est-il installé dans Ollama ?")
            for line in r.iter_lines():
                if not line:
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise ServiceError("Le modèle de langage a rencontré une erreur. Réessayez dans un instant.")
                if d.get("message", {}).get("content"):
                    yield d["message"]["content"]
    except httpx.HTTPError as e:
        raise ServiceError("Le modèle de langage (Ollama) ne répond pas. Vérifiez qu'il est démarré.") from e


def chat(messages: list[dict], **opts) -> str:
    return "".join(chat_stream(messages, **opts))


_rerank_down_until = 0.0


_seen: dict[tuple[str, str], float] = {}


def rerank(query: str, docs: list[str]) -> list[float] | None:
    """Scores 0..1 ; un passage déjà noté pour cette question (recherche refaite avec la traduction) n'est pas relu."""
    new = [d for d in dict.fromkeys(docs) if (query, d) not in _seen]
    got = _rerank(query, new)
    if got is None:
        return None
    if len(_seen) > 4000:
        _seen.clear()
        return _rerank(query, docs)
    _seen.update({(query, d): s for d, s in zip(new, got)})
    return [_seen[query, d] for d in docs]


def _rerank(query: str, docs: list[str]) -> list[float] | None:
    """Scores 0..1, ou None si le reranker est absent (la recherche bascule alors sur le cosinus)."""
    global _rerank_down_until
    if not docs:
        return []
    if time.time() < _rerank_down_until:
        return None
    try:
        # un seul passage trop long ferait refuser tout le lot : on borne, puis on réduit si besoin
        for size in (1800, 1000, 500):
            r = _http.post(f"{C.RERANK_URL}/v1/rerank", json={"query": query[:400], "documents": [d[:size] for d in docs]}, timeout=httpx.Timeout(30, connect=0.6))
            if r.status_code == 200:
                break
        r.raise_for_status()
        scores = [0.0] * len(docs)
        for item in r.json()["results"]:
            scores[item["index"]] = 1 / (1 + math.exp(-item["relevance_score"]))
        return scores
    except (httpx.HTTPError, KeyError, ValueError):
        _rerank_down_until = time.time() + 60
        return None


def health() -> dict:
    out = {"ollama": False, "llm": False, "embeddings": False, "reranker": False}
    try:
        names = [m["name"] for m in _http.get(f"{C.OLLAMA_URL}/api/tags", timeout=2).json()["models"]]
        out["ollama"] = True
        out["llm"] = C.LLM_MODEL in names
        out["embeddings"] = any(n.split(":")[0] == C.EMBED_MODEL.split(":")[0] for n in names)
    except (httpx.HTTPError, KeyError, ValueError):
        pass
    try:
        out["reranker"] = _http.get(f"{C.RERANK_URL}/health", timeout=1).status_code == 200
    except httpx.HTTPError:
        pass
    return out
