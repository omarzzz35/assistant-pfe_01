"""Outils de texte : nettoyage, langue, normalisation, jetons, comparaison de noms."""
from __future__ import annotations

import re
import sys
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

AR = re.compile(r"[؀-ۿ]")
_LIG = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "’": "'", "­": ""}

STOP = set("""
a ai au aux avec ce ces cet cette ceci cela ca dans de des du donc elle elles en est et etait ete etre eu fait font il ils
je la le les leur leurs lui ma mais me mes moi mon ne nos notre nous on ont ou par pas plus pour qu que quel quelle quelles
quels qui quoi sa sans se ses si son sont sur ta te tes toi ton tu un une vos votre vous y d l s n c j m t
comment pourquoi quand combien peux peut dire donne donner moi parle parler explique expliquer
the of and to in is are was were be been an for on with as by at from that this these those it its or which what who whom
how why when does do did can could about tell me give
في من على الى إلى عن ما هو هي هل التي الذي هذا هذه و أو كيف ماذا لماذا متى مع
""".split())


_ACC = {"´": "\u0301", "`": "\u0300", "ˆ": "\u0302", "¨": "\u0308"}


def _join_accents(text: str) -> str:
    """Anciens PDF LaTeX : « organis´ee » -> « organisée », « tra¸cabilit´e » -> « traçabilité »."""
    text = re.sub(r"([´`ˆ¨]) ?([aeiouıAEIOU])", lambda m: unicodedata.normalize("NFC", m[2].replace("ı", "i") + _ACC[m[1]]), text)
    return re.sub(r"¸ ?([cC])", lambda m: "ç" if m[1] == "c" else "Ç", text)


# Beaucoup de PDF arabes inversent la ligature lam-alef : « المالزم » pour « الملازم », « اإلرهاب » pour « الإرهاب ».
_LAM_ALEF = re.compile(r"(?<![\u0621-\u064A])([وفبك]?)ا(?:([أإآ])ل|(ا)ل(?=[\u0621-\u064A]))")
_LAM_ALEF_WORDS = {"المالزم": "الملازم", "مالزم": "ملازم", "اإلسالم": "الإسلام", "اإلسالمي": "الإسلامي", "اإلسالمية": "الإسلامية", "السالم": "السلام", "السالح": "السلاح", "سالح": "سلاح",
                   "األسلحة": "الأسلحة", "خالل": "خلال", "عالقة": "علاقة", "العالقات": "العلاقات", "العالقة": "العلاقة", "اإلعالم": "الإعلام", "إعالم": "إعلام", "المعالمات": "المعاملات", "ثالثة": "ثلاثة", "الثالثة": "الثالثة"}
_LAM_WORD = re.compile("(?<![\u0621-\u064A])(" + "|".join(sorted(_LAM_ALEF_WORDS, key=len, reverse=True)) + ")(?![\u0621-\u064A])")


def _unmirror(line: str) -> str:
    """Ligne arabe extraite de gauche à droite : « ةيركسعلا مولعلا » -> « العلوم العسكرية »."""
    back = line[::-1]
    return re.sub(r"[A-Za-zÀ-ÿ0-9٠-٩][A-Za-zÀ-ÿ0-9٠-٩.,/%:\-]*", lambda m: m[0][::-1], back)


def repair_arabic(text: str) -> str:
    # « ة » n'existe qu'en fin de mot : en tête, la ligne est à l'envers
    if re.search(r"(?<![\u0600-\u06FF])ة[\u0621-\u064A]", text):
        text = "\n".join(_unmirror(l) if len(re.findall(r"(?<![\u0600-\u06FF])[ةى][\u0621-\u064A]{2}", l)) > len(re.findall(r"[\u0621-\u064A]{2}ة(?![\u0600-\u06FF])", l)) else l
                         for l in text.split("\n"))
    text = _LAM_WORD.sub(lambda m: _LAM_ALEF_WORDS[m[0]], text)
    return _LAM_ALEF.sub(lambda m: f"{m[1]}ال{m[2] or m[3]}", text)


_PERSIAN = str.maketrans({"ی": "ي", "ھ": "ه", "ہ": "ه", "ک": "ك", "ـ": None})      # variantes de lettres produites par certains PDF


def clean(text: str) -> str:
    if re.search(r"[´ˆ¨] ?[eaiou]|¸ ?c", text):
        text = _join_accents(text)
    text = unicodedata.normalize("NFKC", text) if AR.search(text) or re.search(r"[ﭐ-﻿]", text) else text
    for k, v in _LIG.items():
        text = text.replace(k, v)
    text = "".join(c if c in "\n\t" or unicodedata.category(c)[0] != "C" else " " for c in text)
    if AR.search(text):
        text = repair_arabic(text.translate(_PERSIAN))
    return text.replace("\t", " ")


_FOLD = {c: None for c in range(sys.maxunicode + 1) if unicodedata.combining(chr(c))} | str.maketrans({"ى": "ي", "ة": "ه", "œ": "oe", "’": "'"})


def fold(text: str) -> str:
    """minuscules sans accents ; alef/ya arabes unifiés."""
    text = text.lower()
    return text if text.isascii() else unicodedata.normalize("NFD", text).translate(_FOLD)      # NFD sépare déjà l'alef de sa hamza


def _stem(w: str) -> str:
    """Racinisation très légère (FR/EN) : pluriels et terminaisons courantes."""
    if len(w) > 4 and w.endswith("aux"):
        return w[:-3] + "al"
    if len(w) > 3 and w[-1] in "sx" and w[-2] != "s":
        w = w[:-1]
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def tokens(text: str, stop: bool = True) -> list[str]:
    out = []
    text = re.sub(r"-(?:t-)?(?:ils?|elles?|on|je|tu|nous|vous)\b", " ", fold(text))      # « y a-t-il », « utilise-t-on »
    text = re.sub(r"[؟،؛]", " ", text)
    for w in re.findall(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*|[؀-ۿ]+", text):
        if stop and w in STOP:
            continue
        if AR.match(w):
            out.append(w[2:] if w.startswith("ال") and len(w) > 4 else w)
            continue
        parts = re.split(r"[.\-]", w)
        if len(parts) > 1:
            out.append("".join(parts))            # « yolo-v8 » -> « yolov8 »
        out.extend(_stem(p) for p in parts if p and not (stop and (p in STOP or len(p) < 2)))
    return out


_FR = set("le la les des une est dans pour avec sur que qui par sont cette ce du et quel quelle quels quelles quoi comment a ete moi donne".split())
_EN = set("the of and is are for with which what who how this that by from was were in to does about me give list tell".split())


def detect_lang(text: str) -> str:
    ar = len(AR.findall(text))
    letters = sum(c.isalpha() for c in text) or 1
    if ar / letters > 0.35:
        return "ar"
    words = re.findall(r"[a-z]+", fold(text))
    fr = sum(w in _FR for w in words) + 0.6 * len(re.findall(r"[éèêàçùîô]", text.lower()))
    en = sum(w in _EN for w in words)
    return "en" if en > fr else "fr"


def shorten(text: str, n: int) -> str:
    words = text.split()
    return " ".join(words) if len(words) <= n else " ".join(words[:n]) + " …"


def sentences(text: str) -> list[str]:
    flat = " ".join(text.split())
    return [s for s in re.split(r"(?<=[.!?؟;])\s+(?=[A-ZÀ-Ü0-9«\"(—•؀-ۿ])", flat) if s]


# --- Noms propres : les translittérations varient (Jeridi/Jridi, Yakoubi/Yaakoubi) ---
@lru_cache(maxsize=60000)
def name_key(word: str) -> str:
    w = re.sub(r"[^a-z؀-ۿ]", "", fold(word)).replace("ou", "u").replace("y", "i").replace("ph", "f")
    return re.sub(r"(.)\1+", r"\1", w)


def same_person_word(a: str, b: str) -> bool:
    """`same_name`, ou le même mot écrit dans l'autre alphabet. À n'utiliser que sur des noms déjà reconnus."""
    if bool(AR.match(a)) == bool(AR.match(b)):
        return same_name(a, b)
    k = skeleton(a)
    return len(k) >= 2 and k == skeleton(b)


def weight(text: str) -> int:
    """Nombre approché de jetons pour le modèle de rédaction."""
    ar = len(AR.findall(text))
    return int(ar / 2.2 + (len(text) - ar) / 3.8)


@lru_cache(maxsize=400000)
def same_name(a: str, b: str) -> bool:
    ka, kb = name_key(a), name_key(b)
    if min(len(ka), len(kb)) < 4:
        return ka == kb and len(ka) >= 3
    if ka == kb:
        return True
    if 2 * min(len(ka), len(kb)) / (len(ka) + len(kb)) < 0.72:      # borne supérieure de la ressemblance
        return False
    sa, sb = re.sub("[aeiou]", "", ka), re.sub("[aeiou]", "", kb)
    if ka[0] != kb[0] and len(set(ka) & set(kb)) < 0.7 * len(set(ka)):
        return False
    ratio = SequenceMatcher(None, ka, kb).ratio()
    return ratio >= 0.88 or (sa == sb and len(sa) >= 3 and ka[0] == kb[0] and ratio >= 0.72)


# --- Le même nom dans les deux écritures : « سلمى الزفراني » et « Salma Zafrani » ont le même squelette de consonnes ---
_AR_CONS = dict(zip("بتطثجحهخدضذظرزسصشغفقكلمن", "bttTjhhxddDDrzssSgfkklmn"))
_LAT_CONS = [("sch", "S"), ("ch", "S"), ("sh", "S"), ("kh", "x"), ("gh", "g"), ("dh", "D"), ("th", "T"), ("ph", "f"), ("dj", "j"), ("ck", "k"), ("q", "k"), ("v", "f"), ("p", "b")]


@lru_cache(maxsize=60000)
def skeleton(word: str) -> str:
    """Consonnes d'un nom propre, communes à l'arabe et à sa transcription latine ; voyelles et semi-voyelles ignorées sauf en tête."""
    w = fold(word)
    if AR.match(w):
        w = w[2:] if w.startswith("ال") and len(w) > 4 else w
        out = "".join(_AR_CONS.get(c, "") for c in (w[:-1] if w.endswith("ه") else w))
        head = {"و": "w", "ي": "y"}.get(w[:1], "")
    else:
        w = re.sub(r"c(?=[eiy])", "s", re.sub("[^a-z]", "", w))
        head = "w" if w[:1] == "w" or w[:3] in ("oua", "oue", "oui") else "y" if w[:1] == "y" else ""
        for a, b in _LAT_CONS:
            w = w.replace(a, b)
        out = re.sub("[aeiouwy]", "", w).replace("c", "k")
        if out.endswith("h") and len(out) > 2:
            out = out[:-1]                              # « Fatimah », « Salah » : h final souvent muet
    return head + re.sub(r"(.)\1+", r"\1", out.replace("T", "t").replace("D", "d").replace("g", "k"))      # ق s'écrit q, k ou g : « العرقوبي », Argoubi
