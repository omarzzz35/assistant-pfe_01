"""Grades militaires : retirés des noms, gardés à part sous une forme unique (« Sous Lt », « S/Lt », « ملازم » : sous-lieutenant)."""
from __future__ import annotations

import re

from .text import fold

_T = "[\u064b-\u0652\u0640]*"                           # voyelles et allongements arabes


def _ar(word: str) -> str:
    return _T.join(re.escape(c) if c != "ا" else "[اأإآ]" for c in word) + _T


_AL, _THE = rf"(?:[اأ]{_T}ل{_T}\s?|ل(?=ن))?", rf"[اأ]{_T}ل{_T}\s?"
RANKS = [
    ("général de brigade", r"brig(?:adier)?[ .\-]*gen(?:eral)?|g[ée]n[ée]ral(?: de brigade)?|general|" + _ar("امير") + r"\s+" + _ar("لواء")),
    ("colonel-major", r"col(?:onel)?[ .\-]*maj(?:or)?|" + _THE + _ar("عميد")),
    ("lieutenant-colonel", r"(?:lt|lieut(?:enant)?|lieu\w{2,6}t)[ .\-]*col(?:onel)?|lcl|" + _THE + _ar("مقدم")),
    ("sous-lieutenant", r"s(?:ous)?[ ./\-]*l(?:ieu\w{2,6})?t|s\.?l(?=[. ])|2nd[ .]*l(?:ieu\w{2,6})?t|second[ \-]lieu\w{2,6}t"),
    ("lieutenant", r"(?:first|1st)[ .\-]*l(?:ieu\w{2,6})?t|lieu\w{2,6}t|lieut|lt|" + _AL + _ar("ملازم") + r"\s+" + _ar("اول")),
    ("sous-lieutenant", _AL + _ar("ملازم")),
    ("colonel", r"colonel|col|" + _AL + _ar("عقيد")),
    ("commandant", r"commandant|cdt|cmdt|major|" + _THE + _ar("رائد")),
    ("capitaine", r"capitaine|captain|capt?|cpt|cne|" + _AL + _ar("نقيب")),
    ("élève officier", r"(?:l['’ ]\s*)?[ée]l[èe]ve[ \-]*officier|offic(?:i)?er cadet|cadet"),
    ("adjudant", r"adjudant(?:[ \-]chef)?|adj"),
]
_ANY = "|".join(f"(?P<g{i}>{rx})" for i, (_, rx) in enumerate(RANKS))
_SEA = rf"(?:\s*{_ar('بالبحري')}{_ar('ة')})?"
_END = r"(?![^\W\d_])[\s.,:/\-]*"
_RANK = re.compile(rf"(?:{_ANY}){_SEA}{_END}", re.I)
_TITLE = re.compile(r"(?:m[ée]decin|doc\.? ?ing|docteure?|doctor|dr|(?:associate|assistant) prof(?:essor)?|professeure?|professor|prof|pr|enseignante?|ing|ir|mme|mrs?|mlle|monsieur|madame|student|[ée]tudiante?|"
                    + "|".join(map(_ar, ("السيدة", "السيد", "الدكتورة", "الدكتور", "الأستاذة", "الأستاذ"))) + r"|" + _ar("الاسم") + r"\s+" + _ar("واللقب") + rf"){_END}", re.I)
# au milieu d'un nom : deux personnes collées, « Salma Zafrani Cne Nabil Karouch »
_INSIDE = re.compile(r"(?<=\w)(?<!\bsous)(?<!\bfirst)(?<!\bsecond)(?<!\b2nd)(?<!\b1st)\s+(?=(?:s[ ./]?lt|lt|cne|cdt|cpt|capitaine|commandant|colonel|lieutenant|" + "|".join(_THE + _ar(w) for w in ("ملازم", "نقيب", "رائد", "مقدم", "عقيد", "عميد")) + r")(?![^\W\d_]))", re.I)
_TAIL = re.compile(r"\s+(?:speciali[sz]ation|sp[ée]cialit[ée]|specialty)\b.*$|\s+" + _AL + _ar("عقيد") + r"$", re.I)
JUNIOR = {"sous-lieutenant", "élève officier"}
SENIOR = {"capitaine", "commandant", "lieutenant-colonel", "colonel", "colonel-major", "général de brigade"}
LABELS = [g for g, _ in RANKS]


def split_rank(name: str) -> tuple[str, str]:
    """« Lt-Col. David Lecompte » : (« David Lecompte », « lieutenant-colonel »)"""
    grade, name = "", name.strip(" .:;,/-")
    tail = _TAIL.search(" " + name)
    if tail and len(name.split()) > 2:
        if re.search(_ar("عقيد"), tail[0]):
            grade = "colonel"
        name = _TAIL.sub("", name)
    while name:
        if m := _TITLE.match(name):
            name = name[m.end():]
        elif m := _RANK.match(name):
            grade = grade or next(RANKS[int(k[1:])][0] for k, v in m.groupdict().items() if v)
            name = name[m.end():]
        else:
            break
    return name.strip(" .:;,/-"), grade


def clean_people(auteurs: list[str], encadrants: list[str]) -> tuple[list[str], list[str], dict[str, str]]:
    """Noms sans grade ni titre, et les grades à part. Un grade seul dans la liste est celui du nom qui suit."""
    grades: dict[str, str] = {}
    out: dict[str, list[str]] = {"auteurs": [], "encadrants": []}
    for kind, names in (("auteurs", auteurs), ("encadrants", encadrants)):
        waiting = ""
        for raw in names:
            for k, part in enumerate(_INSIDE.split(raw)):
                name, grade = split_rank(part)
                if not name:
                    waiting = grade or waiting
                    continue
                grade, waiting = grade or waiting, ""
                where = kind
                if k and kind == "auteurs" and grade in SENIOR:
                    where = "encadrants"                         # le nom collé est celui de l'encadrant
                if k and kind == "encadrants" and grade in JUNIOR:
                    continue                                     # et ici celui de l'étudiant, déjà lu comme auteur
                if fold(name) not in map(fold, out[where]):
                    out[where].append(name)
                if grade:
                    grades[name] = grade
    return out["auteurs"], out["encadrants"], grades


def cover_grades(text: str, names: list[str]) -> dict[str, str]:
    """Grades écrits juste avant les noms sur la page de garde."""
    found = {}
    for n in names:
        words = [re.escape(w) for w in n.split()]
        if len(words) < 2:
            continue
        for m in re.finditer(r"\s+".join(words), text, re.I):
            before = " ".join(text[max(0, m.start() - 45):m.start()].split())
            for k in range(len(before)):                         # le plus long grade qui touche le nom
                if (k == 0 or not before[k - 1].isalnum()) and not split_rank(before[k:])[0] and (g := split_rank(before[k:])[1]):
                    found[n] = g
                    break
            if n in found:
                break
    return found


_QUERY = re.compile(rf"(?<!\w)(?:{re.sub(r'[?]P<g[0-9]+>', '?:', _ANY)}){_SEA}(?![^\W\d_])[\s.:/]*", re.I)
WORDS = {fold(w) for w in "sous lieutenant lieutnant lieutenent colonel major commandant capitaine captain general brigadier brigade adjudant eleve officier cadet officer first second slt cne cdt cpt lcl ملازم الملازم نقيب النقيب رائد الرائد مقدم المقدم عقيد العقيد عميد العميد".split()}


def without_ranks(question: str) -> str:
    """« par sous-lieutenant Nabil Karouch » : le grade ne sert jamais à reconnaître une personne."""
    return " ".join(_QUERY.sub(" ", question).split())
