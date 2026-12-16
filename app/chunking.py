"""Découpage par sens : on suit les titres de sections et on ne coupe jamais une phrase.
Chaque segment garde son numéro de page, ce qui permet de citer la page exacte."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .config import CHUNK_MIN_WORDS, CHUNK_WORDS
from .text import fold

NUMBERED = re.compile(r"^\s*(?:chapitre|chapter|الفصل)\s+\w+|^\s*\d{1,2}(?:\.\d{1,2}){0,3}\.?\s+[A-ZÀ-Ü\u0600-\u06FF][^.]{3,90}$", re.I)
SKIP = re.compile(r"^(remerciements?|dedicaces?|acknowledge?ments?|dedications?|table des matieres|table of contents|contents|sommaire|"
                  r"liste? (des|of) (figures?|tableaux|tables?|abreviations?|acronym\w*|algorithm\w*).*|list of .*|bibliograph\w*|references?|webograph\w*|netograph\w*|شكر.*|الاهداء|اهداء|الفهرس)$")
CONCL = re.compile(r"conclusion generale|general conclusion|conclusions? (et|and) perspectives?|الخاتمه")
LEADERS = re.compile(r"(\. ?){5,}|…{2,}")


@dataclass
class Chunk:
    section: str
    segments: list[tuple[int, str]]      # (page, phrase)
    kind: str = "page"

    @property
    def text(self) -> str:
        return " ".join(t for _, t in self.segments)

    @property
    def page_start(self) -> int:
        return self.segments[0][0]

    @property
    def page_end(self) -> int:
        return self.segments[-1][0]


def _toc_map(toc) -> dict[int, set[str]]:
    out: dict[int, set[str]] = {}
    for _, title, page in toc:
        out.setdefault(page, set()).add(re.sub(r"[^a-z0-9\u0600-\u06FF]", "", fold(title)))
    return out


def _lines(pages: list[str]):
    """Produit (page, ligne) ; ignore sommaires et pages de bibliographie."""
    for no, page in enumerate(pages, 1):
        if no == 1:
            continue                          # la page de garde est portée par la fiche
        lines = [" ".join(l.split()) for l in page.split("\n")]
        filled = [l for l in lines if l]
        if not filled:
            continue
        if sum(bool(LEADERS.search(l)) for l in filled) >= max(4, len(filled) * 0.15):
            continue
        for l in filled:
            yield no, l


def chunk_document(pages: list[str], toc: list, target: int = CHUNK_WORDS) -> list[Chunk]:
    titles = _toc_map(toc)
    section, chapter, skipping = "", "", False
    chunks: list[Chunk] = []
    segs: list[tuple[int, str]] = []
    buf, buf_page = "", 0

    def words() -> int:
        return sum(len(t.split()) for _, t in segs)

    def flush_sentence():
        nonlocal buf
        if buf.strip():
            segs.append((buf_page, buf.strip()))
        buf = ""

    def flush_chunk():
        nonlocal segs
        flush_sentence()
        if not segs:
            return
        if words() < CHUNK_MIN_WORDS and chunks and segs[0][0] - chunks[-1].page_end <= 1 and chunks[-1].section == section:
            chunks[-1].segments += segs
        elif words() >= 12:
            chunks.append(Chunk(section, segs, "conclusion" if CONCL.search(fold(section)) else "page"))
        segs = []

    for page, line in _lines(pages):
        key = re.sub(r"[^a-z0-9\u0600-\u06FF]", "", fold(line))
        bare = re.sub(r"^\d+", "", key)
        known = titles.get(page, set())
        is_toc_title = len(bare) > 3 and len(line) < 130 and (key in known or bare in known)
        words_l = line.split()
        is_numbered = bool(NUMBERED.match(line)) and len(words_l) <= 14 and not line.endswith((".", ";", ","))
        plain = re.sub(r"[^\w ]", "", fold(line)).strip()
        is_skip = bool(SKIP.match(plain)) and len(words_l) <= 6
        is_concl = len(words_l) <= 6 and bool(CONCL.search(plain))
        if is_toc_title or is_numbered or is_skip or is_concl or plain in ("resume", "abstract", "introduction generale", "general introduction", "ملخص", "conclusion", "introduction"):
            title = line.strip(" :")
            small = words() + len(buf.split()) < target * 0.4
            chap = re.match(r"(?i)(chapitre|chapter)\b", title)
            if not small or is_skip or skipping or is_concl or chap or plain in ("resume", "abstract"):
                flush_chunk()
            else:
                flush_sentence()
            skipping = is_skip
            if chap:
                chapter = title
            section = title if chap or not chapter or not re.match(r"\d", title) else f"{chapter} › {title}"
            if segs:
                segs.append((page, title + " :"))
            continue
        if skipping:
            continue
        if not buf:
            buf_page = page
        if re.search(r"\w-$", buf):
            buf = buf[:-1] + line
        else:
            buf = f"{buf} {line}".strip()
        # fin de phrase, puce, ou phrase anormalement longue (tableau)
        if re.search(r"[.!?؟:;]\s*$", buf) or len(buf.split()) > 70:
            flush_sentence()
            if words() >= target:
                flush_chunk()
    flush_chunk()
    return chunks


def best_window(segments: list[tuple[int, str]], weights: dict[str, float], size: int, tokenizer) -> tuple[int, str]:
    """Passage contigu d'environ `size` mots le plus dense en termes de la question."""
    i, j, peak = best_span(segments, weights, size, tokenizer)
    return segments[peak][0], " ".join(t for _, t in segments[i:j])


def best_span(segments: list[tuple[int, str]], weights: dict[str, float], size: int, tokenizer) -> tuple[int, int, int]:
    """(début, fin, phrase la plus dense) de ce passage."""
    if sum(len(t.split()) for _, t in segments) <= size * 1.25:
        return 0, len(segments), 0
    scores = [sum(weights.get(w, 0.0) for w in set(tokenizer(t))) for _, t in segments]
    lens = [len(t.split()) for _, t in segments]
    best, span = -1.0, (0, 1)
    for i in range(len(segments)):
        total = n = 0.0
        for j in range(i, len(segments)):
            if n and n + lens[j] > size * 1.15:
                break
            n += lens[j]
            total += scores[j]
            value = total + 0.0005 * min(n, size)
            if value > best:
                best, span = value, (i, j + 1)
    i, j = span
    return i, j, max(range(i, j), key=lambda k: scores[k])
