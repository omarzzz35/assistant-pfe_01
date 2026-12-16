"""Contrôle de fidélité (NF1) : chaque phrase du LLM est vérifiée AVANT d'être affichée.
- une citation doit renvoyer à un extrait fourni ;
- un nombre doit exister dans l'extrait cité ;
- une phrase sans appui suffisant dans les extraits est retirée."""
from __future__ import annotations

import re
from typing import Iterable, Iterator

from .text import AR, detect_lang, fold, tokens

CITE = re.compile(r"\[(\d{1,2}(?:\s*[,;]\s*\d{1,2})*)\]")
NUM = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![\w])")
END = re.compile(r"((?:[.!?؟]|\.\.\.)[\"»)]?(?:\s*\[\d{1,2}(?:\s*[,;]\s*\d{1,2})*\])*[.]?)(?=\s+[^\s\[]|\s*\n)|\n+")
NOT_FOUND = re.compile(r"NON[_ ]TROUV|NOT[_ ]FOUND|information non trouv|ne (permettent|permet) pas de r[ée]pondre|(extraits?|documents?) ne (mentionn|pr[ée]cis|contien|fourni|indiqu)\w+ (pas|aucun)|(excerpts?|extracts?) do(es)? not (mention|contain|provide|specify)|n['’](?:est|a|ont|étai\w+) pas (?:été )?(?:explicitement |directement )?(?:mentionn|précis|indiqu|spécifi|fourni)\w*|aucune? (?:information|mention|précision)\w* (?:sur|de|n['’])|\b(?:is|are|was|were) not (?:explicitly |directly )?(?:mentioned|specified|provided|stated)|غير موجودة|غير مذكور|لا تذكر المقتطفات", re.I)
ALIEN = re.compile(r"[\u0400-\u04ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")      # cyrillique, chinois, japonais, coréen : le petit modèle y glisse parfois en arabe
ABBR = re.compile(r"(?:\b(?:M|Mr|Dr|Pr|Prof|Fig|fig|etc|ex|p|vs|No|no|Cdt|Cpt|Lt|Col|Slt|e\.g|i\.e|al)|\b[A-Z]|\b\d{1,2})\.$")


def split_stream(pieces: Iterable[str]) -> Iterator[str]:
    """Regroupe le flux du LLM en phrases complètes, citations finales comprises."""
    buf = ""
    for piece in pieces:
        buf += piece
        pos = 0
        while m := END.search(buf, pos):
            head = buf[:m.end()]
            if not m.group(0).startswith("\n") and ABBR.search(CITE.sub("", head).rstrip()):
                pos = m.end()
                continue
            yield head
            buf, pos = buf[m.end():], 0
    if buf.strip():
        yield buf


def _thousands(text: str) -> str:
    """« 1 291 » vaut 1291 : sans cela, le nombre tronqué « 291 » passerait le contrôle."""
    return re.sub(r"(?<![\d.,])(\d{1,3})((?:[ \u202f\u00a0]\d{3})+)(?!\d)", lambda m: m[1] + re.sub(r"\s", "", m[2]), text)


WH = re.compile(r"^\W*(quel(le)?s?|qui|combien|which|what|who|how many)\b")


FILLER = set(tokens("spécifié défini classé nommé appelé désigné comme utilisé type capteur grandeur mesurée specified defined called named used"))


def is_echo(sentence: str, question: str) -> bool:
    """Phrase qui ne fait que répéter une question « quel… ? » : aucune information n'a été trouvée."""
    s = set(tokens(CITE.sub("", sentence)))
    return bool(WH.search(fold(question)) and s and s <= set(tokens(question)) | FILLER)


def _nums(text: str) -> set[str]:
    out = set()
    for n in NUM.findall(_thousands(text)):
        n = n.replace(",", ".").rstrip(".")
        out.add(n)
        if "." in n:
            out.add(n.rstrip("0").rstrip("."))
    return out


def _all_nums(text: str) -> set[str]:
    """Nombres de l'extrait, y compris collés à une unité ou coupés par des espaces de milliers."""
    raw = re.findall(r"\d+(?:[.,]\d+)*", _thousands(text))
    out = set()
    for n in raw:
        n = n.replace(",", ".")
        out |= {n, n.rstrip("0").rstrip(".") if "." in n else n}
    return out


class Verifier:
    def __init__(self, contexts: list[str], question: str, langs: list[str]):
        self.ctx = contexts
        self.toks = [set(tokens(c)) for c in contexts]
        self.nums = [_all_nums(c) for c in contexts]
        self.q_nums = _nums(question)
        self.langs = langs
        self.dropped: list[str] = []
        self.alien = False
        self.order: list[int] = []          # extraits cités, dans l'ordre d'apparition
        self.said: dict[int, list[str]] = {}  # phrases que chaque extrait soutient : sert à montrer la bonne ligne

    def support(self, sentence: str, i: int) -> float:
        t = {x for x in tokens(sentence) if not x.isdigit()}
        if not t:
            return 0.0
        have = self.toks[i]
        hit = sum(1 for x in t if x in have or (len(x) > 5 and any(y.startswith(x[:6]) for y in have)))
        return hit / len(t)

    def check(self, raw: str) -> str | None:
        """Phrase corrigée et renumérotée, ou None si elle n'est pas soutenue."""
        body = CITE.sub("", raw)
        plain = re.sub(r"[*_#`]+", "", body).strip(" \n\t-•.:")
        if not plain:
            return None
        if ALIEN.search(plain) and not any(ALIEN.search(c) for c in self.ctx):
            self.alien = True
            self.dropped.append(plain)
            return None
        if NOT_FOUND.search(raw):
            self.dropped.append(plain)
            return None
        if len(tokens(plain)) == 0:
            return None
        cited = [int(n) - 1 for g in CITE.findall(raw) for n in re.split(r"[,;]\s*", g)]
        cited = [i for i in dict.fromkeys(cited) if 0 <= i < len(self.ctx)]
        nums = {n for n in _nums(re.sub(r"^\s*\d+[.)]\s", "", plain)) if len(n) > 1} - self.q_nums
        lang = detect_lang(plain)
        scores = [self.support(plain, i) for i in range(len(self.ctx))]

        def ok(i: int) -> bool:
            cross = AR.search(plain) is not None or self.langs[i] != lang
            return nums <= self.nums[i] and (scores[i] >= (0.0 if cross else 0.34))

        good = [i for i in cited if ok(i)]
        if not good and len(cited) > 1 and nums <= set().union(*(self.nums[i] for i in cited)) and max(scores[i] for i in cited) >= 0.34:
            good = cited
        if not good:                                  # citation absente ou erronée : on cherche le bon extrait
            best = max(range(len(self.ctx)), key=lambda i: scores[i])
            cross = self.langs[best] != lang
            if nums <= self.nums[best] and scores[best] >= (0.25 if cross else 0.5):
                good = [best]
        if not good:
            self.dropped.append(plain)
            return None
        for i in good:
            self.said.setdefault(i, []).append(plain)
            if i not in self.order:
                self.order.append(i)
        marks = "".join(f"[{self.order.index(i) + 1}]" for i in good[:3])
        text = body.rstrip()
        tail = "\n" if raw.endswith("\n") else " "
        text = re.sub(r"\s+([.,;!?])", r"\1", re.sub(r"[ \t]{2,}", " ", text))
        text = self._limit_copy(text, good)
        m = re.search(r"([.!?؟:]+)$", text)
        text = f"{text[:m.start()]} {marks}{m.group(1)}" if m else f"{text} {marks}"
        return text + tail

    def _limit_copy(self, text: str, good: list[int], limit: int = 45) -> str:
        """R3 : jamais plus de 45 mots consécutifs recopiés."""
        words = text.split()
        if len(words) <= limit:
            return text
        norm = lambda s: " ".join(re.findall(r"\w+", fold(s)))
        run = norm(" ".join(words[:limit]))
        if any(run in norm(self.ctx[i]) for i in good):
            return " ".join(words[:30]) + " […]."
        return text
