"""API et interface web. Lancement : python -m app.server"""
from __future__ import annotations

import hmac
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import clients
from . import config as C
from . import voix
from . import preuve
from .answer import SYSTEM, Assistant
from .ingest import correct, ingest_file, lock, long_path, sha256
from .metadata import SPECIALITES
from .organismes import liste
from .store import Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pfe")
STATIC = Path(__file__).parent / "static"
ADMIN_CODE = os.environ.get("ADMIN_CODE", "")
MAX_UPLOAD = 80 * 1024 * 1024
MAIN = {"titre", "auteurs", "annee", "specialite"}        # champs attendus sur toute fiche

state: dict = {}
starting, finishing = threading.Lock(), threading.Lock()
gpu = threading.Semaphore(1)          # un seul calcul LLM à la fois : pas de saturation de la VRAM


def warm_up() -> None:
    try:
        clients.embed(["préchauffage"])
        clients.rerank("préchauffage", ["texte"])
        # La première vraie question ne doit pas payer la lecture du disque : l'index passe en mémoire et une recherche complète est faite.
        with open(C.DB_PATH, "rb") as f:
            while f.read(1 << 22):
                pass
        bot: Assistant = state["bot"]
        with gpu:
            for q in ("Quels capteurs sont utilisés dans ce système de détection ?", "ما هو دور القانون في حماية الأمن؟"):
                if bot.store.docs:
                    bot.search.search(q)
            clients.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": "Bonjour"}], num_predict=2)
        log.info("modèles prêts")
    except (clients.ServiceError, OSError) as e:
        log.warning("%s", e)


def indexing() -> bool:
    """Une indexation tourne-t-elle, lancée d'ici ou d'un terminal ?"""
    held = lock()
    if held:
        held.close()
    return not held


def start_index(vectors_only: bool) -> bool:
    """Lance l'indexation dans un autre processus : le chatbot continue de répondre."""
    with starting:
        if indexing() or (p := state.get("indexeur")) and p.poll() is None:
            return False
        script = C.ROOT / "scripts" / "indexer.ps1"
        if sys.platform == "win32" and script.exists():
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)] + (["-Vecteurs"] if vectors_only else [])
        else:
            cmd = [sys.executable, "-m", "app.ingest"] + (["--vecteurs"] if vectors_only else [])
        state["indexeur"] = subprocess.Popen(cmd, cwd=C.ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True


def finish_vectors(store: Store) -> None:
    """Après des ajouts dans l'interface : calcule les vecteurs manquants dès que la voie est libre."""
    if not finishing.acquire(blocking=False):
        return                                        # un suivi attend déjà
    try:
        for _ in range(5):
            time.sleep(8)                             # laisse arriver les autres fichiers du même envoi
            while indexing():
                time.sleep(10)
            done, total = store.progress()
            if done == total:
                return
            start_index(True)
            state["indexeur"].wait()
    finally:
        finishing.release()


def follow_index(store: Store) -> None:
    """L'indexation tourne dans un autre processus : le chatbot reprend ses ajouts sans redémarrer."""
    version = lambda: store.db.execute("PRAGMA data_version").fetchone()[0]
    count = lambda: store.db.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    with store.lock:
        seen, last = version(), time.time()
    while True:
        time.sleep(20)
        try:
            with store.lock:
                now, n = version(), count()
            if now != seen and (n != len(store.docs) or time.time() - last > 240):
                with gpu:                             # jamais pendant une réponse
                    store.reload()
                state["bot"].warm()
                seen, last = now, time.time()
        except Exception:
            log.exception("index non rechargé")


@asynccontextmanager
async def lifespan(_: FastAPI):
    store = Store()
    state["bot"] = Assistant(store)
    log.info("%d documents, %d passages", len(store.docs), len(store.ids))
    threading.Thread(target=warm_up, daemon=True).start()
    threading.Thread(target=state["bot"].warm, daemon=True).start()
    threading.Thread(target=voix.preparer, daemon=True).start()
    threading.Thread(target=follow_index, args=(store,), daemon=True).start()
    yield


app = FastAPI(title="Assistant PFE/PFA", lifespan=lifespan, docs_url="/api/docs", redoc_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    # aucune ressource externe : le navigateur lui-même ne peut rien envoyer dehors (NF3)
    if not request.url.path.startswith("/api/docs"):
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if not request.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "no-cache"
    return r


@app.exception_handler(Exception)
async def crash(_: Request, exc: Exception):
    log.exception("erreur serveur", exc_info=exc)
    return JSONResponse({"detail": "Un problème inattendu est survenu. Réessayez dans un instant."}, status_code=500)


class Question(BaseModel):
    question: str = Field(default="", max_length=20000)
    session: str = Field(default="web", max_length=64)
    filtres: dict[str, str] = {}
    doc_id: int | None = None
    memoire: dict | None = None          # fil d'une conversation rouverte ; il ne contient que ce que ce navigateur a déjà reçu


@app.post("/api/ask")
def ask(q: Question):
    bot: Assistant = state["bot"]

    def stream():
        if not gpu.acquire(blocking=False):
            yield json.dumps({"type": "status", "text": "attente"}) + "\n"
            gpu.acquire()
        try:
            for ev in bot.ask(q.question, q.session, q.filtres, q.doc_id, q.memoire):
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        finally:
            gpu.release()

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})


class SessionId(BaseModel):
    session: str = Field(max_length=64)


@app.post("/api/reset")
def reset(s: SessionId):
    state["bot"].reset(s.session)
    return {"ok": True}


class Avis(BaseModel):
    id: int
    valeur: int = Field(ge=-1, le=1)


@app.post("/api/avis")
def avis(a: Avis):
    state["bot"].store.rate(a.id, a.valeur)
    if a.valeur < 0:
        state["bot"].cache.clear()                         # réponse jugée mauvaise : elle sera recalculée
    return {"ok": True}


def _card(d: dict) -> dict:
    cote, lieu = state["bot"].place(d)
    return {"id": d["id"], "titre": d["titre"], "auteurs": d["auteurs"], "encadrants": d["encadrants"], "grades": d["grades"], "annee": d["annee"], "type": d["type"],
            "specialite": d["specialite"], "specialite_nom": SPECIALITES[d["specialite"]], "langue": d["langue"], "mots_cles": d["mots_cles"],
            "cote": cote, "ref": d["cote"], "emplacement": lieu, "fichier": d["path"], "pages": d["pages"], "complet": not MAIN & set(d["a_verifier"]), "a_verifier": d["a_verifier"], "pages_vides": len(d["pages_vides"])}


@app.get("/api/documents")
def documents():
    return [_card(d) for d in sorted(state["bot"].store.docs.values(), key=lambda d: d["cote"])]


@app.get("/api/filtres")
def filtres():
    docs = state["bot"].store.docs.values()
    val = lambda k: sorted({d[k] for d in docs if d[k]})
    return {"codes": [{"v": k, "t": v} for k, v in SPECIALITES.items()], "specialite": [{"v": s, "t": SPECIALITES[s]} for s in val("specialite")], "annee": [{"v": a, "t": a} for a in reversed(val("annee"))],
            "type": [{"v": a, "t": a} for a in val("type")], "langue": [{"v": a, "t": {"fr": "Français", "en": "Anglais", "ar": "Arabe"}[a]} for a in val("langue")]}


@app.get("/api/stats")
def stats():
    store = state["bot"].store
    return {**store.stats(), "documents": len(store.docs), "passages": len(store.ids)}


@app.get("/api/tendances")
def tendances():
    return state["bot"].trends()


class Extrait(BaseModel):
    fichier: str = Field(max_length=1000)
    page: int = Field(ge=1, le=5000)
    extrait: str = Field(max_length=2000)
    preuve: str = Field(max_length=64)


class Noeud(BaseModel):
    genre: str = Field(default="", max_length=12)
    nom: str = Field(default="", max_length=200)


@app.post("/api/reseau")
def reseau(n: Noeud):
    """Carte des connaissances : un point et ses voisins."""
    got = state["bot"].reseau(n.genre, n.nom)
    if not got:
        raise HTTPException(404, "Ce point n'existe pas dans la carte.")
    return got


class Cherche(BaseModel):
    texte: str = Field(max_length=200)
    genre: str = Field(default="", max_length=12)


@app.post("/api/reseau/chercher")
def reseau_chercher(c: Cherche):
    return state["bot"].chercher(c.texte, c.genre)


@app.get("/api/organismes")
def organismes():
    return liste(state["bot"].store)


@app.get("/api/frise")
def frise():
    return state["bot"].frise()


@app.post("/api/preuve")
def montrer_preuve(e: Extrait):
    """Image du passage cité, surligné dans le PDF d'origine. Seuls les extraits signés par le chatbot sont acceptés."""
    if not preuve.valid(e.fichier, e.page, e.extrait, e.preuve):
        raise HTTPException(403, "Cet extrait n'a pas été cité par le chatbot.")
    got = preuve.render(_original(e.fichier), e.page, e.extrait.removesuffix(" …"))
    if not got:
        raise HTTPException(404, "Le passage n'a pas pu être repéré sur l'image de la page.")
    return Response(got[0], media_type="image/png", headers={"X-Page": str(got[1]), "Cache-Control": "private, max-age=3600"})


@app.get("/api/sante")
def sante():
    h = clients.health()
    n = len(state["bot"].store.docs)
    problems = []
    if not h["ollama"]:
        problems.append("Le moteur local Ollama n'est pas démarré : les réponses rédigées sont indisponibles.")
    elif not h["llm"] or not h["embeddings"]:
        problems.append("Un modèle manque dans Ollama (voir le README, étape 2).")
    if not n:
        problems.append("Aucun document indexé pour le moment.")
    return {**h, "documents": n, "problemes": problems, "voix": voix.disponible()}


def _guard(request: Request, remote: bool = True) -> None:
    """Écriture réservée au poste serveur, ou protégée par ADMIN_CODE depuis un autre poste.
    L'en-tête maison empêche une autre page web d'agir à la place de l'utilisateur."""
    local = request.client and request.client.host in ("127.0.0.1", "::1")
    coded = remote and ADMIN_CODE and hmac.compare_digest(request.headers.get("x-admin-code", ""), ADMIN_CODE)
    if not (local or coded) or request.headers.get("x-pfe") != "1":
        raise HTTPException(403, "Cette action est réservée au poste qui héberge le chatbot.")


# --- bibliothèque (PFE Manager) ---
@app.get("/api/bibliotheque")
def bibliotheque(request: Request):
    store: Store = state["bot"].store
    n, ecartes = {}, []
    files = store.files()
    for f in files.values():
        n[f["statut"]] = n.get(f["statut"], 0) + 1
        if f["statut"] != "Indexé":
            d = store.docs.get(f["doc_id"])
            # « 98 % du texte en commun avec X » : X est séparé du texte pour devenir un lien
            m = re.match(r"(.*? (?:avec|que|de) )(.+)$", f["note"]) if f["statut"] in ("Doublon", "Variante") else None
            cible = "" if not m else m[2] if m[2] in files else d["path"] if d and d["path"].startswith(m[2]) else ""          # note coupée : chemin très long
            ecartes.append({"fichier": f["path"], "statut": f["statut"], "note": m[1].strip() if cible else f["note"], "cible": cible,
                            "garde": d["path"] if d else "", "titre": d["titre"] if d else ""})
    share = lambda e: int(re.match(r"\d*", e["note"])[0] or 100)
    ecartes.sort(key=lambda e: share(e) if e["statut"] == "Variante" else 0)          # les moins semblables d'abord : à contrôler en premier
    faits, total = store.progress()
    local = bool(request.client and request.client.host in ("127.0.0.1", "::1"))
    try:
        message = json.loads(C.INDEX_STATE.read_text(encoding="utf-8"))["message"]
    except (OSError, ValueError, KeyError):
        message = ""
    return {"dossier": str(C.CORPUS_DIR) if local else "", "indexation": {"en_cours": indexing(), "message": message}, "fichiers": sum(n.values()), "documents": len(store.docs), "statuts": n, "ecartes": ecartes, "vecteurs": faits, "passages": total,
            "a_completer": sum(bool(MAIN & set(d["a_verifier"])) for d in store.docs.values()), "local": local}


@app.post("/api/bibliotheque/actualiser", status_code=202)
def actualiser(request: Request):
    """Nouvelle promotion : relit le dossier de la bibliothèque et n'ajoute que ce qui est nouveau ou modifié."""
    _guard(request, remote=False)
    if not C.CORPUS_DIR.exists():
        raise HTTPException(404, f"Le dossier de la bibliothèque est introuvable : {C.CORPUS_DIR}.")
    if not start_index(False):
        raise HTTPException(409, "Une mise à jour est déjà en cours.")
    return {"ok": True}


class Correction(BaseModel):
    titre: str = Field(min_length=3, max_length=320)
    auteurs: list[str] = Field(max_length=6)
    encadrants: list[str] = Field(max_length=6)
    annee: str = Field(pattern=r"^(|(19|20)\d\d-(19|20)\d\d)$")
    type: str = Field(pattern=r"^(PFE|PFA|SFE|Mémoire)$")
    specialite: str = Field(max_length=8)


@app.put("/api/documents/{doc_id}")
def corriger(doc_id: int, c: Correction, request: Request):
    _guard(request)
    store: Store = state["bot"].store
    if doc_id not in store.docs:
        raise HTTPException(404, "Ce document n'est plus dans la bibliothèque.")
    if c.specialite not in SPECIALITES:
        raise HTTPException(422, "Spécialité inconnue.")
    new = {**c.model_dump(), "auteurs": [a.strip()[:80] for a in c.auteurs if a.strip()], "encadrants": [a.strip()[:80] for a in c.encadrants if a.strip()]}
    old = store.docs[doc_id]
    champs = {k: v for k, v in new.items() if v != old[k] or (k in old["a_verifier"] and v)}
    if champs:
        with gpu:
            correct(store, doc_id, champs)
            store.reload()
    return _card(store.docs[doc_id])


class Fichier(BaseModel):
    fichier: str = Field(max_length=1000)


@app.post("/api/fichiers/ouvrir")
def ouvrir_fichier(f: Fichier, request: Request):
    """Ouvre un fichier de l'inventaire, même écarté, pour comparer deux versions à la main."""
    _guard(request, remote=False)
    if f.fichier not in state["bot"].store.files():          # seuls les fichiers inventoriés : aucun autre chemin du disque
        raise HTTPException(404, "Ce fichier n'est pas dans la bibliothèque.")
    return _open(f.fichier)


def _original(rel: str) -> Path:
    path = C.UPLOAD_DIR / rel.removeprefix("ajouts/") if rel.startswith("ajouts/") else C.CORPUS_DIR / rel
    if len(str(path)) > 250:
        path = long_path(path)
    if path.suffix.lower() not in (".pdf", ".docx", ".doc") or not path.exists():
        raise HTTPException(404, "Le fichier d'origine est introuvable. Le dossier source a peut-être été déplacé.")
    return path


def _open(rel: str) -> dict:
    path = _original(rel)
    if sys.platform != "win32":
        raise HTTPException(501, "L'ouverture directe n'est disponible que sous Windows.")
    if str(path).startswith("\\\\?\\"):
        raise HTTPException(422, "Le chemin de ce fichier est trop long pour Windows. Ouvrez-le depuis son dossier.")
    subprocess.Popen(["explorer.exe", str(path)])     # rend la main aussitôt, même si le lecteur tarde
    return {"ok": True}


@app.get("/api/fichiers/voir")
def voir_fichier(fichier: str, request: Request):
    """Affiche un PDF d'origine dans le navigateur du poste serveur, et de lui seul : un autre poste est refusé (R3, NF3)."""
    local = request.client and request.client.host in ("127.0.0.1", "::1") and request.url.hostname in ("localhost", "127.0.0.1", "::1")
    if not local or request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
        raise HTTPException(403, "Les originaux ne se consultent que sur le poste qui héberge le chatbot.")
    if fichier not in state["bot"].store.files():
        raise HTTPException(404, "Ce fichier n'est pas dans la bibliothèque.")
    path = _original(fichier)
    if path.suffix.lower() != ".pdf":
        raise HTTPException(415, "Seuls les PDF s'affichent dans le navigateur.")
    return FileResponse(path, media_type="application/pdf", filename=path.name, content_disposition_type="inline", headers={"Cache-Control": "no-store"})


@app.post("/api/voix")
def voix_texte(request: Request, son: UploadFile = File(...)):
    """F11 : question dictée. Le son est transcrit ici, puis oublié."""
    if request.headers.get("x-pfe") != "1":
        raise HTTPException(403, "Requête refusée.")
    if not voix.disponible():
        raise HTTPException(503, "La transcription vocale n'est pas installée sur ce poste (voir le README).")
    data = son.file.read(8_000_001)
    if len(data) > 8_000_000:
        raise HTTPException(413, "Cet enregistrement est trop long.")
    try:
        text, langue = voix.transcrire(data)
    except Exception:
        log.exception("transcription impossible")
        raise HTTPException(422, "L'enregistrement n'a pas pu être lu. Réessayez.") from None
    return {"texte": text[:C.MAX_QUESTION_CHARS], "langue": langue}


@app.post("/api/documents")
def add_document(request: Request, fichier: UploadFile = File(...)):
    """NF7 : ajout à chaud."""
    _guard(request)
    name = re.sub(r"[^\w .()\-]", "_", Path(fichier.filename or "document.pdf").name)
    data = fichier.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Ce fichier dépasse 80 Mo.")
    ext = Path(name).suffix.lower()
    if not data.startswith({".pdf": b"%PDF", ".docx": b"PK"}.get(ext, b"\0")):
        raise HTTPException(415, "Seuls les fichiers PDF et Word (.docx) sont acceptés.")
    C.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    tmp = C.UPLOAD_DIR / f".{time.time_ns()}{ext}"
    tmp.write_bytes(data)
    store: Store = state["bot"].store
    try:
        sha = sha256(tmp)
        known = store.known()
        if sha in known:
            raise HTTPException(409, f"Ce document est déjà dans le corpus : {store.docs[known[sha][0]]['titre']}.")
        dest = C.UPLOAD_DIR / name
        if dest.exists():
            dest = C.UPLOAD_DIR / f"{dest.stem}-{sha[:6]}{ext}"
        tmp.rename(dest)
        t = time.time()
        try:
            info = ingest_file(store, dest, f"ajouts/{dest.name}", sha)
            with gpu:
                store.reload()
        except ValueError as e:
            dest.unlink(missing_ok=True)
            raise HTTPException(422, f"Document non indexé : {e}.")
        except clients.ServiceError as e:
            dest.unlink(missing_ok=True)
            raise HTTPException(503, str(e))
        except Exception as e:
            dest.unlink(missing_ok=True)
            log.exception("indexation impossible")
            raise HTTPException(422, "Ce fichier est illisible ou endommagé.") from e
        threading.Thread(target=finish_vectors, args=(store,), daemon=True).start()
        return {**info, "duree": round(time.time() - t, 1), "document": _card(store.docs[info["id"]])}
    finally:
        tmp.unlink(missing_ok=True)


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")), log_level="warning")
