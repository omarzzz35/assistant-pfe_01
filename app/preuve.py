"""La preuve en image : le passage cité, surligné dans la page d'origine du PDF.

Seule la bande qui contient l'extrait déjà affiché est montrée, jamais la page entière (R3). La signature garantit
que l'extrait demandé est bien un extrait que le chatbot a cité : on ne peut pas feuilleter un rapport par ce moyen."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from difflib import SequenceMatcher
from pathlib import Path

import pymupdf

from . import config as C
from .text import fold

MAX_SHARE = 0.4          # part maximale de la hauteur de page montrée
_key = b""


def _secret() -> bytes:
    """Clé gardée dans data/ : les preuves de l'historique restent lisibles après un redémarrage."""
    global _key
    if not _key:
        f = C.DATA_DIR / "preuve.key"
        try:
            _key = f.read_bytes()
        except OSError:
            _key = secrets.token_bytes(32)
            C.DATA_DIR.mkdir(parents=True, exist_ok=True)
            f.write_bytes(_key)
    return _key


def sign(path: str, page: int, text: str) -> str:
    return hmac.new(_secret(), f"{path}\n{page}\n{text}".encode(), hashlib.sha256).hexdigest()[:32]


def valid(path: str, page: int, text: str, sig: str) -> bool:
    return hmac.compare_digest(sign(path, page, text), sig)


def _norm(word: str) -> str:
    return re.sub(r"[\W_]+", "", fold(word))


def locate(words: list[tuple], text: str) -> list[int]:
    """Indices des mots de la page qui forment l'extrait, ou [] s'il n'y est pas reconnu."""
    page = [(i, n) for i, w in enumerate(words) if (n := _norm(w[4]))]
    want = [n for w in text.split() if (n := _norm(w))]
    if not page or not want:
        return []
    blocks = SequenceMatcher(None, [n for _, n in page], want, autojunk=False).get_matching_blocks()
    blocks = [b for b in blocks if b.size >= 3 or b.size and b.size >= len(want) * 0.5]
    if sum(b.size for b in blocks) < 0.4 * len(want):
        return []
    found: list[int] = []
    for b in blocks:
        start = b.a if not found or b.a - last > 6 else last          # mot lu autrement : le surlignage reste continu
        found += [page[k][0] for k in range(start, b.a + b.size)]
        last = b.a + b.size
    return found


def render(path: Path, page: int, text: str) -> tuple[bytes, int] | None:
    """(image PNG, page réelle). Un passage peut commencer sur une page et finir sur la suivante."""
    with pymupdf.open(path) as doc:
        for n in (page, page + 1, page - 1):
            if not 1 <= n <= len(doc):
                continue
            p = doc[n - 1]
            words = p.get_text("words")
            hits = locate(words, text)
            if not hits:
                continue
            lines: dict[tuple, pymupdf.Rect] = {}
            for i in hits:
                key = words[i][5:7]
                lines[key] = lines[key] | pymupdf.Rect(words[i][:4]) if key in lines else pymupdf.Rect(words[i][:4])
            rects = list(lines.values())
            for r in rects:
                p.draw_rect(r + (-0.6, -0.4, 0.6, 0.4), color=None, fill=(1, 0.86, 0.2), fill_opacity=0.45, overlay=True)
            box = pymupdf.Rect(p.rect)
            # get_text ignore la rotation de la page, l'image non
            spot = [r * p.rotation_matrix for r in rects]
            top, bottom = min(r.y0 for r in spot) - 14, max(r.y1 for r in spot) + 14
            bottom = min(bottom, top + MAX_SHARE * box.height)
            clip = pymupdf.Rect(box.x0, max(box.y0, top), box.x1, min(box.y1, bottom))
            zoom = min(2.0, 1300 / max(clip.width, 1))
            return p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False).tobytes("png"), n
    return None
