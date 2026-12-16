"""Configuration centrale. Chaque valeur peut être remplacée par une variable d'environnement
ou par une ligne CLE=valeur du fichier .env placé à la racine du projet."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env_file() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


_load_env_file()


def _path(name: str, default: Path) -> Path:
    p = Path(os.environ.get(name, str(default)))
    return p if p.is_absolute() else ROOT / p


# BIBLIOTHEQUE_DIR : dossier du corpus complet (PDF et Word). CORPUS_DIR reste accepté.
CORPUS_DIR = _path("BIBLIOTHEQUE_DIR" if os.environ.get("BIBLIOTHEQUE_DIR") else "CORPUS_DIR", ROOT / "data" / "corpus")
DATA_DIR = _path("DATA_DIR", ROOT / "data")
DB_PATH = DATA_DIR / os.environ.get("DB_FILE", "bibliotheque.sqlite")
UPLOAD_DIR = DATA_DIR / "ajouts"
INDEX_STATE = DATA_DIR / "indexation.json"                     # dernier message de l'indexation, montré dans le catalogue
INDEX_PORT = int(os.environ.get("INDEX_PORT", "8014"))        # verrou : une seule indexation à la fois

# Services locaux uniquement (NF3)
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
RERANK_URL = os.environ.get("RERANK_URL", "http://127.0.0.1:8012").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen3:4b-instruct-2507-q4_K_M")
# Serveur de vecteurs dédié à l'indexation en masse (scripts/indexer.ps1) ; absent, Ollama prend le relais
EMBED_BULK_URL = os.environ.get("EMBED_BULK_URL", "http://127.0.0.1:8013").rstrip("/")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "bge-m3")
EMBED_DIM = 1024
LLM_NUM_CTX = int(os.environ.get("LLM_NUM_CTX", "3072"))
LLM_NUM_GPU = int(os.environ.get("LLM_NUM_GPU", "-1"))       # -1 : Ollama décide
EMBED_NUM_GPU = int(os.environ.get("EMBED_NUM_GPU", "0"))    # 0 : CPU, garde la VRAM pour le LLM
LLM_MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "230"))

# Découpage
CHUNK_WORDS = int(os.environ.get("CHUNK_WORDS", "400"))
CHUNK_MIN_WORDS = 40
MIN_PAGES = 5                # en dessous : page de garde ou annexe isolée, hors périmètre
VARIANTE = float(os.environ.get("VARIANTE", "0.5"))          # part de texte commune à partir de laquelle deux fichiers sont deux versions du même rapport

# Recherche
TOP_EACH = 30            # candidats de chaque moteur
RRF_K = 60
RERANK_CANDIDATES = int(os.environ.get("RERANK_CANDIDATES", "16"))
CARD_CANDIDATES = int(os.environ.get("CARD_CANDIDATES", "20"))   # fiches relues par le reranker pour une liste
CONTEXT_CHUNKS = int(os.environ.get("CONTEXT_CHUNKS", "4"))
CONTEXT_WORDS = int(os.environ.get("CONTEXT_WORDS", "130"))  # mots transmis au LLM par extrait
TRADUIRE = os.environ.get("TRADUIRE", "1") == "1"             # question traduite en français et en anglais pour la recherche par mots
CONTEXT_TOKENS = int(os.environ.get("CONTEXT_TOKENS", "1100"))  # place donnée aux extraits : le modèle lit environ 430 jetons par seconde, et l'arabe en demande deux fois plus par mot
VOISINS = int(os.environ.get("VOISINS", "60"))                # mots ajoutés avant et après les deux meilleurs passages
MAX_PAR_RAPPORT = int(os.environ.get("MAX_PAR_RAPPORT", "2")) # extraits d'un même rapport quand la recherche porte sur plusieurs
CONFIANCE = (0.6, 0.3)                                        # score du meilleur passage : élevée, moyenne ; en dessous, faible
CACHE_REPONSES = int(os.environ.get("CACHE_REPONSES", "200")) # réponses gardées en mémoire vive, jamais sur le disque
REFUSE_RERANK = float(os.environ.get("REFUSE_RERANK", "0.15"))
REFUSE_RERANK_CROSS = float(os.environ.get("REFUSE_RERANK_CROSS", "0.05"))  # question en anglais ou en arabe : scores plus bas
REFUSE_COSINE = float(os.environ.get("REFUSE_COSINE", "0.52"))  # secours sans reranker

HISTORY_TURNS = 4
VOIX_SECONDES = 45         # durée maximale d'une question à la voix
MEMORY_DOCS = 300         # documents d'une liste gardés en mémoire de conversation
TIME_BUDGET = float(os.environ.get("TIME_BUDGET", "7.5"))      # secondes : au-delà, aucune nouvelle phrase n'est commencée (NF2 : moins de 10 s)
TIME_MAX = TIME_BUDGET + 1.2      # une phrase encore inachevée à ce moment est abandonnée
MAX_QUESTION_CHARS = 1000
EXCERPT_WORDS = 55       # R3 : longueur maximale d'un extrait affiché
