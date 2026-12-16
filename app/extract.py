"""Extraction page par page : PDF avec PyMuPDF (OCR seulement sur les pages sans texte), Word (.docx) en lecture directe."""
from __future__ import annotations

import re
import shutil
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree.ElementTree import ParseError, fromstring

import pymupdf

from .text import clean, fold

MIN_CHARS = 40
OCR_LANGS = "fra+eng+ara"
HAS_OCR = shutil.which("tesseract") is not None


@dataclass
class Extraction:
    pages: list[str]
    toc: list[tuple[int, str, int]]
    missing: list[int] = field(default_factory=list)   # pages contenant une image mais aucun texte
    ocr: list[int] = field(default_factory=list)
    approx: bool = False                                # Word sans pagination enregistrée : numéros de page estimés


def _strip_running_headers(pages: list[str]) -> list[str]:
    """Supprime les en-têtes/pieds répétés et les numéros de page isolés."""
    split = [p.split("\n") for p in pages]
    edge = Counter()
    for lines in split:
        useful = [l.strip() for l in lines if l.strip()]
        for l in set(useful[:2] + useful[-2:]):
            edge[re.sub(r"\d+", "#", fold(l))] += 1
    limit = max(4, len(pages) * 0.12)
    out = []
    for lines in split:
        idx = [i for i, l in enumerate(lines) if l.strip()]
        border = set(idx[:2] + idx[-2:])
        keep = [l for i, l in enumerate(lines) if not (i in border and (
            re.fullmatch(r"\s*(\d{1,3}|[ivxlc]{1,6})\s*", l) or
            (edge[re.sub(r"\d+", "#", fold(l.strip()))] > limit)))]
        out.append("\n".join(keep))
    return out


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
MAX_XML = 80 * 1024 * 1024


def extract_docx(path: Path) -> Extraction:
    """Lit le texte et les sauts de page que Word a enregistrés au dernier affichage : la page citée est celle de Word."""
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > MAX_XML:
                raise ValueError("document Word trop volumineux")
            body = fromstring(z.read("word/document.xml")).find(_W + "body")
    except (zipfile.BadZipFile, KeyError, ParseError) as e:
        raise ValueError("document Word illisible ou endommagé") from e
    pages, toc = [], []
    buf: list[str] = []                                  # texte de la page en cours

    def new_page():
        if "".join(buf).strip():                         # Word note parfois deux fois le même saut
            pages.append("".join(buf))
            buf.clear()

    def newline():
        if buf and not buf[-1].endswith("\n"):
            buf.append("\n")

    def walk(node, words: list[str]):
        for x in node:
            tag = x.tag
            if tag in (_FALLBACK, _W + "del", _W + "instrText"):
                continue
            if tag == _W + "t":
                buf.append(x.text or "")
                words.append(x.text or "")
            elif tag == _W + "lastRenderedPageBreak" or (tag == _W + "br" and x.get(_W + "type") == "page"):
                new_page()
            elif tag in (_W + "tab", _W + "br", _W + "noBreakHyphen"):
                buf.append({"tab": " ", "br": "\n"}.get(tag[len(_W):], "-"))
            elif tag == _W + "p":
                newline()
                own: list[str] = []
                walk(x, own)
                newline()
                style = x.find(f"{_W}pPr/{_W}pStyle")
                level = re.match(r"(?i)(?:heading|titre|berschrift)\s*(\d)", style.get(_W + "val", "")) if style is not None else None
                if level and "".join(own).strip():
                    toc.append((int(level[1]), " ".join(clean("".join(own)).split()), len(pages) + 1))
            else:
                walk(x, words)

    walk(body, [])
    new_page()
    pages = pages or [""]
    pages = [clean(p) for p in pages]
    approx = False
    if sum(len(p.split()) for p in pages) > 700 * len(pages):        # pagination absente ou incomplète : numéros estimés
        approx = True
        lines = [l for p in pages for l in p.split("\n")]
        pages, n = [""], 0
        for l in lines:
            pages[-1] += l + "\n"
            n += len(l.split())
            if n >= 330:
                pages.append("")
                n = 0
        toc = []
    return Extraction(pages[:1] + _strip_running_headers(pages[1:]), toc, approx=approx)


def extract(path: Path) -> Extraction:
    if path.suffix.lower() == ".docx":
        return extract_docx(path)
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise ValueError("PDF protégé par mot de passe")
    pages, missing, ocr = [], [], []
    for i, page in enumerate(doc, 1):
        text = clean(page.get_text("text", sort=False))
        if len(text.strip()) < MIN_CHARS and page.get_images():
            got = ""
            if HAS_OCR:
                try:
                    got = clean(page.get_text("text", textpage=page.get_textpage_ocr(language=OCR_LANGS, dpi=200, full=True)))
                except Exception:
                    got = ""
            if len(got.strip()) >= MIN_CHARS:
                text = got
                ocr.append(i)
            else:
                missing.append(i)
        pages.append(text)
    toc = [(lvl, " ".join(clean(t).split()), p) for lvl, t, p, *_ in doc.get_toc()]
    first = pages[:1]                       # la page de garde reste intacte
    return Extraction(first + _strip_running_headers(pages[1:]), toc, missing, ocr)
