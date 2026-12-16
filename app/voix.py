"""Question à la voix (F11) : transcription sur ce poste, avec Whisper, sans aucun service extérieur (NF3).
Facultatif : sans la bibliothèque faster-whisper ou sans le modèle dans models/whisper-small, le bouton micro reste caché."""
from __future__ import annotations

import importlib.util
import io
import logging
import os
import threading

from . import config as C

log = logging.getLogger("pfe")
DOSSIER = C.ROOT / "models" / os.environ.get("WHISPER_DIR", "whisper-small")
LANGUES = ("fr", "ar", "en")
# vocabulaire du corpus : aide à écrire correctement les sigles et les noms de techniques
INDICE = {"fr": "Question sur un projet PFE ou PFA : encadrant, drone, YOLO, capteur, réseau 5G, béton, droit international.",
          "en": "Question about a final-year project (PFE, PFA): supervisor, drone, YOLO, sensor, 5G network.",
          "ar": "سؤال حول مشروع ختم الدروس: المؤطر، الطائرات بدون طيار، الذكاء الاصطناعي، القانون الدولي."}
_model, _lock = None, threading.Lock()


def disponible() -> bool:
    return (DOSSIER / "model.bin").exists() and importlib.util.find_spec("faster_whisper") is not None


def _load():
    global _model
    if _model is None:
        os.environ["HF_HUB_OFFLINE"] = "1"                 # jamais de téléchargement ni d'appel réseau pendant l'utilisation
        from faster_whisper import WhisperModel
        _model = WhisperModel(str(DOSSIER), device="cpu", compute_type="int8", cpu_threads=max(2, (os.cpu_count() or 4) // 2), local_files_only=True)
        log.info("transcription vocale prête")
    return _model


def preparer() -> None:
    if disponible():
        try:
            with _lock:
                _load()
        except Exception:
            log.exception("transcription vocale indisponible")


def transcrire(son: bytes) -> tuple[str, str]:
    """(texte, langue). L'enregistrement reste en mémoire vive : il n'est jamais écrit sur le disque."""
    from faster_whisper.audio import decode_audio
    audio = decode_audio(io.BytesIO(son), sampling_rate=16000)[:16000 * C.VOIX_SECONDES]
    with _lock:
        model = _load()
        if len(audio) < 16000 * 0.4:
            return "", ""
        _, _, probs = model.detect_language(audio, vad_filter=True)
        known = dict(probs or [])
        langue = max(LANGUES, key=lambda x: known.get(x, 0.0))      # trois langues seulement : un accent ne fait pas écrire en portugais
        parts, _ = model.transcribe(audio, language=langue, beam_size=2, vad_filter=True, condition_on_previous_text=False, initial_prompt=INDICE[langue])
        text = " ".join(p.text.strip() for p in parts if p.no_speech_prob < 0.7 or p.avg_logprob > -0.8)
    return " ".join(text.split()), langue
