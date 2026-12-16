"""Lecture de la page de garde, règles issues de PFE Manager (même équipe).

Elles complètent `metadata.py` : elles sont plus sûres pour les couvertures en arabe, le type (PFE, PFA, SFE)
et la promotion. `metadata.fusionner` choisit, champ par champ, la lecture la plus fiable."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import pymupdf

CODES = {"MRSJG": "JG"}          # même spécialité, code utilisé par le chatbot


def tidy(s: str) -> str:
    s = s.replace("ـ", "").replace("´e", "é").replace("´E", "É").replace("`e", "è")
    return " ".join(unicodedata.normalize("NFKC", s).split()).strip(" :–—-_•|*")


def fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", tidy(s).lower()) if not unicodedata.combining(c))


# --- promotion, spécialité, type ---
_Y = r"(?:19[89]|20[0-4])\d"
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_LABEL = r"(?:annee\s*(?:universitaire|academique|scolaire)|(?:academic|university)\s*year|السنة\s*(?:الجامعية|التكوينية|الدراسية))"


def year(txt: str) -> str:
    """Première année de l'année universitaire, « 2023 » pour 2023-2024."""
    t = fold(txt).translate(_DIGITS)
    # l'année écrite à côté de « Année universitaire » prime sur toutes les autres, avant ou après le libellé
    pair = rf"({_Y})\s*[-/–—‐ ]+\s*({_Y})"
    for m in re.finditer(rf"{_LABEL}\s*[:：-]?\s*{pair}(?!\d)|(?<!\d){pair}\s*[:：-]?\s*{_LABEL}", t):
        a, b = (int(x) for x in m.groups() if x)
        if abs(a - b) == 1:
            return str(min(a, b))
    for a, b in reversed(re.findall(rf"(?<!\d)({_Y})\s*[-/–—‐ ]+\s*({_Y})(?!\d)", t)):
        gap = abs(int(a) - int(b))
        if gap == 1:
            return min(a, b)
        if gap in (3, 4, 5, 6):      # « promotion 2020-2024 » : durée de la formation
            return ""
    hits = re.findall(rf"(?:annee universitaire|annee academique|academic year|السنة الجامعية|السنة التكوينية|promotion)\s*[: ]*({_Y})(?!\d)", t)
    if hits:
        return hits[-1]
    nums = set(re.findall(rf"(?<!\d){_Y}(?!\d)", t))
    return next(iter(nums)) if len(nums) == 1 else ""


_SUBJECTS = [(re.compile(p), v) for p, v in (
    (r"electromecan|electromechan|الكت.?وميكانيك|الكتروميكانيك", "EM"), (r"telecommun|اتصالات", "TEL"),
    (r"genie civil|civil engineering|هندسة مدنية", "GC"), (r"genie informatique|computer (?:science|engineering)|اعلامية", "GI"),
    (r"techniques? de l.armement|تقنيات الاسلحة", "TA"), (r"sciences? militaires?|علوم العسكرية|علوم عسكرية|military sciences", "SM"),
    (r"sciences? juridiques?|علوم قانونية|العلوم القانونية|legal science|droit", "MRSJG"), (r"الامن السيبر", "CYBER"))]


def subject(folded: str) -> str:
    for rx, val in _SUBJECTS:
        if rx.search(folded):
            return val
    m = re.search(r"(?<![a-z])(mrsjg|gi|em|gc|tel|sm|ta)(?![a-z])", folded)
    return m[1].upper() if m else ""


def kind(folded: str) -> str:
    for pat, k in ((r"\bpfa\b|fin d.?annee|end.of.year|ختم السنة", "PFA"), (r"\bsfe\b|stage de fin|مذكرة تربص", "SFE"),
                   (r"\bpfe\b|fin d.?etude|end.of.course.project|end.of.stud|ختم الدر|مذكرة|ماجستير", "PFE")):
        if re.search(pat, folded):
            return k
    return ""


# --- auteurs et titre ---
AUTHOR = re.compile(
    r"(?i)(?:(?:prépar|prepar|réalis|realis|présent|present|élabor|elabor|effectu)[ée](?:e?s?|r)\s+par|\bauteurs?\b|\bauthors?\b|(?:developed|prepared|realized|presented|elaborated|submitted|done)\s+by"
    r"|طرف من منجز|منجز[ةه]?\s*من[\s:]*طرف|إعداد الطالب|اعداد الطالب|من إعداد|اعدها|أعدها|من طرف)\s*[:：]?\s*")
GRADE = re.compile(r"(?i)^(?:s[.\s-]*lt|sous[ -]+lieutenant|c\.o|sl|second lieutenant|lt|e\s*\.?\s*o\s*\.?\s*a?|cadet|الملازم|المالزم|املالزم|الملازم الاول|تلميذ ضابط)(?=[\W_]|$)[\s.:\-]*")
BOUNDARY = re.compile(
    r"^(?:موطر|تاطري|الرائد|العميد|العقيد|المقدم|النقيب|encadr|supervis|promotion|special|departement|department|annee|academic|direction|organe|republique|minister|academie|armee|military academy"
    r"|tunisian|republic of|university|education|directorate|jury|devant|soutenu|rapporteur|president|cdt\b|col\b|dr\b|mr\b|pr\b|dedic|remerc|acknow|تحت|اشراف|تاطير|الموطر|المؤطر|الدورة|دورة|السنة"
    r"|اختصاص|الاختصاص|االختصاص|الشعبة|وزارة|الاكاديمية|الجيش|الجمهور|جيش|هيكل|ادارة|شكر|اهداء|لجنة|مناقشة|20\d\d)")
_NOT_TITLE = re.compile(
    r"^(?:memoire|rapport de|projet (de )?fin|de fin|end.of.|master|ingenieur|universitaire|formation|etudes|علم|مذكرة|في العلوم|العلوم القانونية|ماجستير|العسكرية|مشروع ختم|األكاديمية|االكاديمية"
    r"|الاكاديمية|20\d|حمودة|الطاهر|taher sfar|hamm?ouda|ibn rachik|[ivx]{1,4}$|[0-9]+$|slt|lt |lieutenant|capt|monsieur|الدكتور|العقيد|المقدم|الاستاذ)")
_TOPIC_START = re.compile(r"^(etude|analyse|developpement|conception|mise en|realisation|design|impact|evaluation|optimisation|دراسة|تاثير)")
_ADMIN = re.compile(r"تكوين|الدفاع|عسكريـ|التعليم|جامعي|اساتذة|الاشراف|الاكاديم|المشرف|السيد|المناقشة|superv|formation|university|enseign|militaire de|universit|departm|lieutenant|fondouk|specialit|colonel")
_FILENAME = re.compile(r"copie|copier|rapport|final|memoire|pdf|projet|pfe|pfa|sfe|version|page|garde|مشروع|مذكرة|النسخة|الطبعة|العمل|تقرير|النهائية")


@dataclass
class Cover:
    annee: str = ""               # première année universitaire
    type: str = ""
    specialite: str = ""
    auteurs: list[str] = field(default_factory=list)
    titre: str = ""


def _names(lines: list[str], stem: str) -> tuple[list[str], set[int]]:
    names: list[str] = []
    used: set[int] = set()
    for i, line in enumerate(lines):
        a = AUTHOR.search(line)
        if not a or re.search("موطر|تاطير", fold(line)):
            continue
        used.add(i)
        for j in range(i, min(i + 9, len(lines))):
            x = tidy(line[a.end():] if j == i else lines[j])
            x = re.split(r"مؤطر|تأطير|Mme |Mr |Dr\.", x)[0].strip()
            if not x:
                continue
            if BOUNDARY.match(fold(x)) or re.match("^(?:[123](?:st|nd|rd)|genie |sciences |تحت|االستاذ|الاستاذ)", fold(x)):
                break
            ranked = GRADE.match(x)
            x = tidy(GRADE.sub("", x))
            x = re.sub(r"\s*[:، ]*(?:المالزم|الملازم|املالزم)$", "", x).strip()
            if not x:
                used.add(j)
                continue
            if names and not ranked and (len(x.split()) > 4 or re.match("etude|analyse|conception|implementation|development", fold(x))):
                break
            if len(x) > 55 or re.search(r"\d{3}|etude|analyse |conception|projet |master|memoire", fold(x)):
                break
            if len(x) >= 3:
                names.append(x)
            used.add(j)
            if len(names) == 3:
                break
        if names:
            break
    for i, x in enumerate(lines):
        if GRADE.match(x) and re.search(r"^(?:slt|s.lt|sous|e\.?o|cadet|second lieutenant)", fold(x)):
            v = tidy(GRADE.sub("", x))
            if 1 < len(v.split()) <= 5 and v not in names and len(names) < 3:
                names.append(v)
                used.add(i)
    if not names:
        for line in lines:
            if re.match(r"^(?:المالزم|الملازم|املالزم|sous[ -]+lieutenant|s\.?lt\b)", line, re.I):
                v = tidy(re.split(r"Mme |Mr |مؤطر|تأطير", GRADE.sub("", line))[0])
                if 1 < len(v.split()) <= 5 and v not in names:
                    names.append(v)
    names = [v for v in names[:3] if not re.search("موطر|تاطير|encadr|supervis", fold(v))]
    if not names:
        guess = re.sub(r"\b\d{6,}\b", "", stem).strip()
        if re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+){1,3}", guess) and not _FILENAME.search(fold(guess)):
            names = [guess]
    return list(dict.fromkeys(names)), used


def _title(lines: list[str], used: set[int]) -> str:
    groups: list[str] = []
    part: list[str] = []

    def flush():
        u = " ".join(part)
        if 10 <= len(u) <= 390:
            groups.append(u)
        part.clear()

    for i, x in enumerate(lines):
        f = fold(x)
        speciality = len(f) < 36 and subject(f) and re.match(r"^(?:genie|computer|civil|electro|telecom|sciences|علوم|technique)", f)
        if i in used or AUTHOR.search(x) or BOUNDARY.match(f) or _NOT_TITLE.search(f) or speciality:
            flush()
        elif len(x) > 1:
            part.append(x)
    flush()

    def score(u: str) -> int:
        f = fold(u)
        return min(len(u), 135) + 25 * u.isupper() + 32 * bool(_TOPIC_START.search(f)) - 95 * bool(_ADMIN.search(f))

    t = max(groups, key=score, default="")
    t = re.split("(?i)Titre du projet|الموضوع", t)[-1].strip(" :")
    t = re.sub(r"^(?:الموضوع|Sujet|PROFESSIONNEL|Theme|Thème)\s*[: ]+", "", t, flags=re.I)
    t = re.split("مكان اإلنجاز|مكان الإنجاز|أعدها|أعد ها|تحت إشراف|المؤط|مؤطر|األستاذ|الأستاذ|األسـ|المالزم|الملازم", t)[0].strip()
    if re.search("nom et prenom|^dedicace|^introduction|^remerciement|^ملخص|^اهداء", fold(t)):
        return ""
    if t and (score(t) < 12 or (len(t.split()) < 3 and len(t) < 23)):
        return ""
    return t


_NOT_BIG = re.compile(
    r"(العسكري العلوم في|دراسات الماجست|شهادة الماجست|المناقشة|memoire|fin d|projet de fin|end.of|project report|prepare par|reali[sz]|present[e]|elabor|soutenu|supervis|diplome|academ|universit|professor"
    r"|promotion|special|d.etude|formation|department|ingenieur|military academy|minister|الجمهور|وزارة|ادارة|تحت اشراف|مذكرة|دورة|العلوم العسكري|في العلوم|ماجستير|مشروع ختم|ختم الدرا|الاكاد|العسكرية$"
    r"|منجز|المالزم|الملازم|موطر|تاطير|الموضوع$|اعداد|اشراف|هيكل التعليم|مقد[مة] لنيل|20[0-9][0-9])")


def prominent(path: Path) -> str:
    """Plus gros texte de la couverture qui n'est ni une institution, ni un type, ni un nom."""
    if path.suffix.lower() != ".pdf":
        return ""
    found: list[tuple[int, int, str]] = []
    group: list[str] = []
    last = 0

    def flush():
        t = " ".join(group)
        if 12 <= len(t) < 310 and len(t.split()) >= 3:
            found.append((last, min(len(t), 140), t))
        group.clear()

    with pymupdf.open(path) as doc:
        blocks = doc[0].get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
    for b in blocks:
        for line in b.get("lines", []):
            text = tidy("".join(s["text"] for s in line["spans"]))
            if not text:
                continue
            size = round(max(s["size"] for s in line["spans"]))
            t = fold(text)
            if abs(size - last) > 1:
                flush()
            if size < 17 or BOUNDARY.match(t) or GRADE.match(text) or _NOT_BIG.search(t) or (len(t) < 27 and subject(t)):
                flush()
                continue
            group.append(text)
            last = size
    flush()
    return max(found, default=(0, 0, ""))[2]


def read_cover(text: str, rel: str) -> Cover:
    """`rel` : chemin relatif dans le corpus ; ses dossiers complètent une couverture muette."""
    path = PurePosixPath(rel.replace("\\", "/"))
    text = text[:2500]
    lines = [tidy(x) for x in text.splitlines() if tidy(x)]
    whole = fold(text)
    parents = [fold(p) for p in reversed(path.parent.parts)]
    annee = year(text) or next((y for p in parents if (y := year(p))), "")
    typ = kind(whole) or next((k for p in [fold(path.stem)] + parents if (k := kind(p))), "")
    labelled = (subject(fold(x)) for x in lines if re.search("special|اختصاص|شعبة", fold(x)))
    spec = next((s for s in labelled if s), "") or next((s for p in parents if (s := subject(p))), "") or subject(whole)
    names, used = _names(lines, path.stem)
    return Cover(annee, typ, CODES.get(spec, spec), names, _title(lines, used))
