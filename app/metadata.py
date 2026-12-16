"""Métadonnées de citation par règles : page de garde + chemin du fichier. Aucun LLM ici."""
from __future__ import annotations

import re
from datetime import date
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

import pymupdf

from .classement import Cover, prominent, read_cover
from .grades import split_rank
from .text import AR, clean, detect_lang, fold, shorten

SPECIALITES = {
    "GI": "Génie informatique", "GC": "Génie civil", "EM": "Électromécanique", "TEL": "Télécommunications",
    "TA": "Techniques d'armement", "CYBER": "Cybersécurité", "SM": "Sciences militaires", "JG": "Sciences juridiques et gestion", "": "Non précisée",
}
_SPEC_PATH = [
    ("GI", r"\bgi ?\d{0,2}\b|pdf-gi|اعلاميه|informatique"), ("GC", r"\bgc\b|هندسه مدنيه|genie civil"),
    ("EM", r"\bem ?\d{0,4}\b|الكتروميكانيك|الكتوميكانيك|electromeca"), ("TEL", r"\btel\b|اتصالات|telecom"),
    ("TA", r"\bta\b|تقنيات الاسلحه"), ("JG", r"قانونيه|\bmrsjg\b|\bjgam\b"), ("SM", r"\bsm\b|علوم عسكريه"),
]
_SPEC_COVER = [
    ("GI", r"genie (en )?informatique|computer engineering|it engineering|هندسه اعلاميه|computer science"), ("GC", r"genie civil|civil engineering|هندسه مدنيه"),
    ("EM", r"electro-?\s?mecani|electromechanic"), ("TEL", r"telecom|اتصالات"), ("TA", r"armement|weapon|تقنيات الاسلحه"),
    ("JG", r"علوم قانونيه"), ("SM", r"sciences militaires|علوم عسكريه"),
]

_RANK = (r"(?:(?:s(?:ous)?[ \-.]*lieutenant|second lieutenant|2nd lt|lieutenant[ \-]colonel|colonel[ \-]major|colonel|commandant|capitaine|captain|"
         r"e\.?o\.?a?(?=[ .])|cadet|first lieutenant|second-lieutenant|lieutenant|major|s[ ./\-]{0,2}l\.?t|officer|docteure|lt\.? ?col|lt|cdt|cpt|cne|cap|col\.? ?maj|col|ev ?[12]|cc|cf|professeur|professor|prof|pr|docteur|dr|d\.ing|ing[eé]?|"
         r"mr|mrs|ms|mme|madame|monsieur|m|p|mt|ma|m\.a|élève officier|eo|"
         r"الملازم|ملازم|النقيب|نقيب|الرائد|رائد|المقدم|مقدم|العقيد|عقيد|العميد|عميد|السيدة|السيد|الدكتورة|الدكتور|دكتورة|دكتور|الأستاذة|الأستاذ|الاستاذة|الاستاذ|أستاذة|أستاذ|القاضي|قاضي|أول|د)(?:\b\.?|\.)[ /:]*)")
RANK_RE = re.compile(rf"^\s*{_RANK}+", re.I)

LABELS = {
    "auteur": r"(realise|elabore|presente|prepare|redige|soutenu)(\(?e?s?\)?)? ?(et (soutenu|presente) )?par|auteurs?|authors?|(submitted|prepared|presented|elaborated|realized|written|carried out) by|اعداد|انجاز|من اعداد",
    "encadrant": r"(co-?)?encadr(e|ee|es)? ?(et \w+ )?par|(co-?)?encadr(ant|ante|ants|eur|eurs)( academiques?| professionnels?| militaires?)?|supervis(ed by|or|ors)|academic supervisors?|sous la direction de|(?:ال)?تاطير|(?:تحت )?اشراف|(?:ال)?موطره?(?: ?\(ه\))?(?: (?:البيداغوجيه?|المهنيه?|العلميه?|الاكاديميه?))?",
    "specialite": r"specialite|specialty|speciality|filiere|الاختصاص|اختصاص", "promotion": r"promotion|class|دوره",
    "annee": r"annee( universitaire)?|academic year|السنه (الجامعيه|الدراسيه)",
    "jury": r"jury( members)?|president|reviewer|rapporteur|examinateur|membres? du jury|defense date|soutenu le|date de soutenance|لجنه",
}
LABEL_RE = {k: re.compile(rf"^\W*(?:{v})\b\s*[:\-–]?\s*", re.I) for k, v in LABELS.items()}

INSTIT = re.compile(r"republi[qc]|tunisian republic|minist|armee|^army$|^tunisian army|academi|academy|organe d|direction (de|des)|directorate|department|departement|education and training|"
                    r"universit|centre de recherche|societe |projet elabore|partial fulfil|engineering degree|^en$|^intitule|^theme|^sujet|^titre|الجمهوريه|وزاره|الاكاديميه|جيش|اداره|مديريه", re.I)
TYPE = re.compile(r"(projet|memoire|rapport|stage)[^a-z]*(de |du |d')*(projet |stage )?(de )?fin|fin d'? ?(etude|annee)|(end|final)[ \-]*(of)?[ \-]*(stud|year|course)|project report|^rapport( de projet)?$|^memoire$|مذكره|ختم الدروس|مشروع", re.I)


@dataclass
class Meta:
    titre: str = ""
    auteurs: list[str] = field(default_factory=list)
    encadrants: list[str] = field(default_factory=list)
    annee: str = ""
    type: str = "PFE"
    specialite: str = ""
    langue: str = "fr"
    mots_cles: list[str] = field(default_factory=list)
    resume: str = ""
    resume_page: int = 0
    a_verifier: list[str] = field(default_factory=list)

    def dict(self):
        return asdict(self)


def _person(line: str) -> str | None:
    raw = line.strip(" :,;.•-–—")
    ranked = bool(RANK_RE.match(raw))
    name = RANK_RE.sub("", raw).strip(" .,:/-")
    words = name.split()
    while len(words) > 2 and len(words[0].strip(".")) == 1:
        words.pop(0)                                # reste de grade, « Col/M.A »
    name = " ".join(words)
    if not 1 <= len(words) <= 6 or re.search(r"\d|[()@:]", name):
        return None
    if AR.search(name):
        return name if len(words) >= 2 else None
    if any(w[0].islower() for w in words if w.lower() not in ("ben", "bel", "el", "al", "ep")):
        return None
    if len(words) == 1 and not ranked:
        return None
    if INSTIT.search(fold(name)) or TYPE.search(fold(name)):
        return None
    return name


def tidy_name(name: str) -> str:
    return " ".join("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")) for w in name.split())


def _sentence_case(t: str) -> str:
    letters = [c for c in t if c.isalpha() and not AR.match(c)]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.75:
        known = {"ia", "ai", "iot", "dss", "ais", "vr", "hdr", "pid", "gps", "ros", "uav", "ugv", "drl", "llm", "rag", "sql", "mfa", "cnn", "vlm", "scada", "rf", "lora", "3d", "2d", "ii"}
        words = [re.sub(r"[^'’]+$", lambda k: k.group().upper(), w.lower()) if re.sub(r"\W", "", fold(re.split("['’]", w)[-1])) in known else w.lower() for w in t.split()]
        t = " ".join(words)
    return t[:1].upper() + t[1:]


def _people(chunk: str) -> list[str]:
    return [p for part in re.split(r"\s+(?:et|and|&|و)\s+|[&,;]| / ", chunk) if (p := _person(part))]


def parse_cover(text: str) -> dict:
    lines = [" ".join(l.split()) for l in text.split("\n") if l.strip(" :.•|_")]
    res: dict = {"auteur": [], "encadrant": [], "title_lines": [], "annee": "", "spec": ""}
    current, blocks, block = None, [], []
    fresh = 0        # lignes lues depuis la dernière étiquette
    for line in lines:
        f = fold(line)
        label = next((k for k, rx in LABEL_RE.items() if rx.match(f)), None)
        if label == "promotion" and len(line.split()) > 5:
            label = None
        if label:
            if block:
                blocks.append(block); block = []
            current, fresh = label, 0
            rest = line[LABEL_RE[label].match(f).end():].strip(" :") if len(f) == len(line) else (line.split(":", 1)[1].strip() if ":" in line else "")
            if not rest:
                continue
            line, f = rest, fold(rest)
        if current in ("auteur", "encadrant"):
            people = _people(line)
            if people and fresh < 6:
                res[current] += people; fresh += 1
                continue
            if fresh and len(line.split()) == 1 and line[0].isupper() and line.isalpha() and len(res[current]):
                res[current][-1] += " " + line                # nom coupé sur deux lignes
                continue
            if re.fullmatch(r"\W*", line):
                continue
            current = None
        elif current in ("specialite", "promotion", "annee", "jury"):
            if current == "jury" and (_people(line) or re.search(r"\d{4}", line) or len(line) < 4):
                continue
            if current != "jury" and fresh == 0:
                if current == "specialite":
                    res["spec"] = line
                fresh = 1
                continue
            current = None
        if INSTIT.search(f) or TYPE.search(f) or re.search(r"20\d\d\s*[-–—/]\s*20\d\d", line) or any(re.search(p, f) and len(f) < 32 for _, p in _SPEC_COVER) or re.fullmatch(r"\W*\d*\W*", line):
            if block:
                blocks.append(block); block = []
            continue
        block.append(line)
    if block:
        blocks.append(block)
    if blocks:
        res["title_lines"] = max(blocks, key=lambda b: min(sum(len(x) for x in b), 260))
    return res


def _join_title(lines: list[str]) -> str:
    t = ""
    for l in lines:
        t = t[:-1] + l if re.search(r"\w-$", t) else (t + " " + l).strip()
    t = re.sub(r"\b(\w+i) (cations?)\b", r"\1f\2", t).replace("ifcation", "ification")   # ligature « fi » perdue
    return _sentence_case(" ".join(t.replace("\ufffd", "fi").split()).strip(" :.«»\"“”"))


def _font_title(path: Path) -> str:
    """Secours : le texte le plus gros de la page de garde qui n'est ni institution ni type."""
    if path.suffix.lower() != ".pdf":
        return ""
    with pymupdf.open(path) as doc:
        spans = [(round(s["size"], 1), clean(s["text"]).strip()) for b in doc[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
    spans = [(z, t) for z, t in spans if len(t) > 3 and not INSTIT.search(fold(t)) and not TYPE.search(fold(t))]
    if not spans:
        return ""
    top = max(z for z, _ in spans)
    return _join_title([t for z, t in spans if z >= top - 0.6])


_ABS = {"fr": r"r[ée]sum[ée]", "en": r"abstract", "ar": r"ملخص|الملخص"}
_KW = re.compile(r"(mots[\s\-]*cl[ée]s?(?: du projet)?|key\s?-?words|الكلمات المفاتيح|كلمات مفاتيح)\s*[:：\-–—]*\s*(.+?)(?:\n\s*\n|\n(?=[A-ZÀ-Ü][^\n]{0,40}\n)|\Z)", re.I | re.S)


def find_abstract(pages: list[str], lang: str) -> tuple[str, int, list[str]]:
    text, page, kws = "", 0, []
    order = [lang] + [l for l in ("fr", "en", "ar") if l != lang]
    for l in order:
        for i, p in enumerate(pages[1:18], 2):
            m = re.search(rf"(?im)^\W*(?:{_ABS[l]})\s*:?\s*$", p)
            if not m:
                continue
            body = p[m.end():]
            if body.count(". . .") > 1 or body.count("....") > 1 or len(body.split()) < 45:
                continue
            body = re.split(r"(?im)^\W*(?:abstract|r[ée]sum[ée]|mots[\s\-]*cl|key\s?-?words|ملخص)", body)[0]
            if len(body.split()) >= 35:
                text, page = " ".join(re.sub(r"-\n", "", body).split()), i
                break
        if text:
            break
    for p in pages[1:18]:
        m = _KW.search(p)
        if m:
            raw = " ".join(re.sub(r"-\n", "", m.group(2)).split())
            kws = [k.strip(" .") for k in re.split(r"[,;•،؛|]| – | - ", raw) if 1 < len(k.strip(" .")) < 45][:12]
            if len(kws) >= 2:
                break
            kws = []
    return shorten(text, 330), page, kws


_BAD_TITLE = re.compile(
    r"منجز|دافع عنها|^الم راج ع|المراجع باللغة|submitted for|المؤط|مؤطر|التأطير|الأستاذ|دكتور|السيدة?\b|المناقشة|السنة الجامعية|السنة التكوين|الجمهورية التونس|مجلهورية|وزارة الدفاع|الأكاديمية العسكرية|الاكاديمية|دراسات الماج|نفسي|إهداء|شكر|^merci|reconnaissan|remerci|d[ée]die|"
    r"devant le jury|present[ée] le|pr[ée]sident|encadr|r[ée]alis[ée] par|[ée]labor[ée] par|minist[èe]re|ministre|master professionnel|sous[- ]lieutenant|acad[ée]mi|r[ée]publique|\.{4,}|^(rapport|m[ée]moire)\W*$", re.I)
_BAD_TITLE_2 = re.compile(
    r"obtention d|dirig[ée] par|defended|jury|examinateur|avant[- ]propos|avant de pr[ée]senter|je tiens|dierction|enseignement univ|tol[ée]rance|^(monsieur|madame|m|mr|mme)\b|ma[iî]tre (de conf|assistant)|laboratoire de m|^report$", re.I)
# textes arabes éclatés ou collés : comparés sans espaces, signes ni voyelles
_BAD_GLUED = re.compile(r"^(?:[اأ]?ل?م[لا]*لازم|ال?ملازم|املالزم|لازم|الازم|[اأ]?لنقيب|الرائد|العقيد|المقدم|القاضي|[اأ]?لأ?ستاذ|الأستاذ|السنة|التكوينية|نيةال|مقدمة|[إا]ل[ىي]من|صورةعدد|[اأ]?لجمهورية)|دافع(?:ت|ت?عن)|أعدت?ها|^م?نجزةمن|لنيلشهاد|شهادةلنيل|مقدملنيل|لنيل.{0,12}شهادة|ال?ملازم[اأ]?ول|املالزم|وزارةالدفاع|زارةالدفاع|السنةالتكو|التكوالسنة")
# la mention du diplôme précède ou suit le titre : on ne retire qu'elle
_DIPLOMA_LEAD = re.compile(
    r"^.{0,40}?(?:l['’]obtention d).{0,90}?(?:sciences? juridiques?(?: et (?:de )?gestion)?(?: ?\(mrsjg\))?|sciences? militaires?)(?: mention ?: ?\w+)?(?: par ?: ?(?:s\.?lt )?\w+ \w+)?\s*"
    r"|^(?:م ?ذكرة )?(?:ة )?(?:ل ?نيل )?(?:شهاد ?ة )?(?:ال)?ماجي?ستير (?:بحث )?في العلوم القانونية والتصرف\s*|^(?:ة )?ل ?نيل شهاد ?ة الماجستير\s*(?=القانون)|^شهادة بح ?ث في العلوم القانونية والتصرف\s*", re.I)
_DIPLOMA_TAIL = re.compile(r"\s*(?:pr[ée]sent[ée] en vue de|(?:defended|presented) (?:on|in|by)\b|(?<=\s)\W{0,2}(?:[ء-ي] )?[اأإ]?\W{0,2}ع\W{0,2}د\W{0,2}\S{0,3}(?: ?ت)?(?: ?ها)?\S{0,3}\s+\W?و\W?د[اأ]\W?ف).*$", re.I | re.S)
_LEAD_TITLE_2 = re.compile(
    r"^\W*(?:professional master'?s? thesis in (?:military|legal)(?: sciences?)?(?: and management)?|graduation project report|report|title|professionnel|\(?(?:sfe|pfe|pfa)\)|20[12]\d(?=\s+[A-ZÉ])"
    r"|(?:عنوان|موضوع) (?:المذكرة|البحث)|ال ?موضوع|ةّ?العسكري العلوم في|(?:شهادة )?الماجستير المهني(?: في العلوم العسكرية)?|والتصرف(?= ))\s*:?\s*", re.I)
_LEAD_TITLE = re.compile(
    r"^\W*(?:(?:في|ف)\s+(?:ال)?علوم العسكري\S*(?:\s+ة)?|في العلوم القانونية(?: والتصرف)?|الموضوع|العنوان|d['’][ée]tudes?|projet de fin d['’][ée]tudes?|intitul[ée]|th[èe]me|sujet|titre(?! à compl))(?!\w)\s*:?\s*", re.I)
_TAIL_TITLE = re.compile(r"\s*:?\s*(?:هذا العمل|العمل منجز|منجز من|من إعداد|إعداد الطال|م ?كان ال|المؤطر|التأطير|r[ée]alis(?:[ée]|er) par|supervis[ée] par|[ée]labor[ée] par|auteurs? ?:|auteur [A-Z]).*$", re.I | re.S)
_BAD_NAME = re.compile(r"\d|\b(pfe|pfa|sfe|final\w*|version|rapport|page|garde|merged|pdf|new|copie|corrig\w*|m[ée]moire|projet|protection|dirig[ée]?|promi?ssion|promotion|acte|grade|r[ôo]le|les?|des?|du|en|prom|annexe)\b|النهائية|مذكرة|دورة|حمودة باشا|المؤطر|التأطي|اختصاص|المناقشة|المشرف|النسخة|المقدم|النقيب|السنة|ستاذ|البيداغوج|المهني|الاكاديمية|الأكاديمية|من طر|الجامعية|الشعبة", re.I)
_BAD_STEM = re.compile(r"(?i)\b(pfe|pfa|sfe|final\w*|version|rapport|page|garde|merged|pdf|new|copie|corrig\w*|m[ée]moire|annexe|converti)\b|النهائية|مذكرة|النسخة|\d{5,}")
_SPAN = re.compile(r"(?<!\d)(20[0-3]\d|199\d)\s*[-–—/\\_ ]+\s*(20[0-3]\d|199\d)(?!\d)")


def _span(text: str) -> str:
    """Dernière année universitaire écrite en entier ; « promotion 2020-2025 » n'en est pas une."""
    good = [f"{min(a, b)}-{max(a, b)}" for a, b in _SPAN.findall(text) if abs(int(a) - int(b)) == 1]
    return good[-1] if good else ""


def neat_title(t: str) -> str:
    t = _DIPLOMA_LEAD.sub("", " ".join(t.split()))
    t = _TAIL_TITLE.sub("", _DIPLOMA_TAIL.sub("", t) if len(t) > 40 else t)
    for _ in range(2):
        t = _LEAD_TITLE.sub("", _LEAD_TITLE_2.sub("", t))
    if t.count("(") != t.count(")"):                  # parenthèse orpheline, fréquente en arabe : « )الاحتفاظ (الواقع »
        t = re.sub(r"^\s*[()]+|[(]\s*$", "", t)
    return _sentence_case(t.strip(" :.-–—•*_«»\"“”")) if t.strip() else ""


def title_ok(t: str) -> bool:
    bare, grade = split_rank(t)
    if grade and len(bare.split()) <= 4:               # « Col.Major. Karouch Nabil » est une personne
        return False
    words = re.findall(r"[^\W\d_]+", t)
    broken = sum(len(w) == 1 for w in words) > 0.34 * max(len(words), 1)      # « م ذ ك ر ة » : texte éclaté
    return 12 <= len(t) <= 320 and len(words) >= 2 and not broken and not _BAD_TITLE.search(t) and not _BAD_TITLE_2.search(t) and not _BAD_GLUED.search(re.sub(r"[^\w]|[\u064b-\u0652\u0640]", "", t))


def neat_name(n: str) -> str:
    for _ in range(2):
        n = re.sub(r"(?i)^(?:(?:lt|l|s|s/|lieutenant)?[ .-]*(?:cl|col|colonel|cmdt?|cdt|cne|cpt|capt?|captain|major|lt)\.?|grade|professor|prof|docteur|doctor|بالبحري[ّ]?ة|البحرية)\s+(?=\w)", "", n)
    return n.strip(" .:;,-–«»\"“”()*")


def _name_ok(n: str) -> bool:
    return 2 <= len(n.split()) <= 6 and not _BAD_NAME.search(n) and sum(len(w) == 1 for w in n.split()) < 2


def fusionner(m: Meta, cover: Cover, big: str, text: str, path: Path, rel: str) -> Meta:
    """Réunit, champ par champ, la lecture du chatbot (meilleure en français et en anglais) et celle de
    PFE Manager (meilleure en arabe, et pour le type et la promotion)."""
    unsure = set(m.a_verifier)
    m.a_verifier = [x for x in m.a_verifier if x in ("encadrants", "resume")]
    arabic = len(AR.findall(" ".join([cover.titre, big, m.titre]))) > 12
    mine = "" if "titre" in unsure else m.titre
    titles = [t for raw in ([cover.titre, big, mine] if arabic else [mine, cover.titre, big]) if title_ok(t := neat_title(raw))]
    if titles:
        m.titre = next((t for t in titles[1:] if t.startswith(titles[0][:25]) and len(titles[0]) < len(t) <= 220), titles[0])
    else:
        stem = " ".join(re.sub(r"[_\-]+", " ", re.sub(r"[(\[]\d+[)\]]", "", path.stem)).split())
        m.titre = stem if title_ok(stem) and not _BAD_STEM.search(stem) else f"Titre à compléter ({path.stem})"
        m.a_verifier.append("titre")
        if not AR.search(stem) and _name_ok(stem) and len(stem.split()) <= 3 and stem == m.titre:     # fichier nommé d'après l'étudiant
            m.titre = f"Titre à compléter ({path.stem})"
            cover.auteurs = cover.auteurs or [stem]

    own = [n for n in map(neat_name, m.auteurs) if _name_ok(n)]
    m.encadrants = [n for n in map(neat_name, m.encadrants) if not _BAD_NAME.search(n) and len(n) > 4 and not re.match(r"(?i)co\W*encadr", n)]
    if not m.encadrants and "encadrants" not in m.a_verifier:
        m.a_verifier.append("encadrants")
    other = [tidy_name(n) for raw in cover.auteurs for part in re.split(r"(?i)\s+(?:s[./ ]?lt|lt|mme|mr|الملازم|ملازم)\.?\s+", raw) if _name_ok(n := RANK_RE.sub("", part).strip(" .:-"))]
    if len(m.titre.split()) <= 5 and any(fold(m.titre) == fold(n) for n in (*own, *cover.auteurs, *m.encadrants)):      # un nom n'est pas un titre
        m.titre = f"Titre à compléter ({path.stem})"
        m.a_verifier.append("titre")
    title_f = fold(m.titre)
    sure = [] if "auteurs" in unsure else own
    pools = [p for p in ([other, sure, own] if arabic else [sure, other, own]) if p and fold(p[0]) not in title_f]
    m.auteurs = pools[0] if pools else []
    if not m.auteurs:
        m.a_verifier.append("auteurs")

    folder = next((y for p in reversed(PurePosixPath(rel).parent.parts) if (y := _span(p))), "")
    m.annee = _span(text) or (f"{cover.annee}-{int(cover.annee) + 1}" if cover.annee else "")
    if folder and not _span(text) and (not m.annee or abs(int(m.annee[:4]) - int(folder[:4])) <= 1):
        m.annee = folder          # une seule année sur la couverture : le dossier dit si c'est le début ou la fin
    if folder and m.annee and not 2005 <= int(m.annee[:4]) < date.today().year:
        m.annee = folder          # année en cours ou très ancienne : date lue ailleurs que sur la couverture
    if not m.annee:
        m.a_verifier.append("annee")
    m.type = cover.type or m.type
    m.specialite = cover.specialite or m.specialite              # dossier le plus proche du fichier d'abord
    if not m.specialite:
        m.a_verifier.append("specialite")
    return m


def extract_metadata(path: Path, rel: str, pages: list[str]) -> Meta:
    m = Meta()
    cover = next((p for p in pages[:3] if len(p.split()) > 12), pages[0] if pages else "")
    c = parse_cover(cover)
    rel_f, cover_f = fold(rel.replace("\\", "/").replace("_", " ")), fold(cover)

    title = _join_title(c["title_lines"])
    if not 12 <= len(title) <= 320:
        title = _font_title(path)
    if not 12 <= len(title) <= 320:
        title = re.sub(r"[_\s]+", " ", path.stem).strip()
        m.a_verifier.append("titre")
    m.titre = title
    seen: dict[str, None] = {}
    for a in c["auteur"]:
        seen.setdefault(tidy_name(a))
    m.auteurs = list(seen)[:4]
    if not m.auteurs:
        guess = re.sub(r"(?i)\b(rapport|rzpport|pfe|final|report|gi ?\d*|n°? ?\d+|copie|version|slt|le|mr)\b|[\d_()\[\].\-]+", " ", path.stem)
        m.auteurs = [tidy_name(" ".join(guess.split()))] if len(guess.split()) >= 2 else []
        m.a_verifier.append("auteurs")
    m.encadrants = list(dict.fromkeys(tidy_name(e) for e in c["encadrant"]))[:5]
    if not m.encadrants:
        m.a_verifier.append("encadrants")

    y = re.search(r"(20[12]\d)\s*[-–—/]\s*(20[12]\d)", cover) or re.search(r"(20[12]\d)\s*[-–—/]\s*(20[12]\d)", rel)
    if y:
        a, b = sorted(y.groups())
        m.annee = f"{a}-{b}"
    elif y := re.findall(r"20[12]\d", cover) or re.findall(r"20[12]\d", rel):
        m.annee = f"{int(y[-1]) - 1}-{y[-1]}"
    else:
        m.a_verifier.append("annee")

    folder = "/".join(rel_f.split("/")[:-1]) or fold(path.parent.name)
    spec_txt = fold(c["spec"])
    m.specialite = (next((k for k, r in _SPEC_COVER if spec_txt and re.search(r, spec_txt)), "")
                    or next((k for k, r in _SPEC_PATH if re.search(r, folder)), "")
                    or next((k for k, r in _SPEC_PATH if re.search(r, fold(path.parent.name))), "")
                    or next((k for k, r in _SPEC_COVER if re.search(r, cover_f)), ""))
    if not m.specialite:
        m.a_verifier.append("specialite")
    pfa = re.search(r"fin d'? ?annee|end of year|\bpfa\b", cover_f) or re.search(r"\bpfa\b", rel_f)
    if pfa and not re.search(r"\bpfe\b", rel_f) and "promotion" not in cover_f:
        m.type = "PFA"
    elif m.specialite in ("SM", "JG"):
        m.type = "Mémoire"

    votes = Counter(detect_lang(p) for p in pages[len(pages) // 4: len(pages) // 4 * 3 + 1] if len(p.split()) > 60)
    m.langue = votes.most_common(1)[0][0] if votes else detect_lang(cover)
    m.resume, m.resume_page, m.mots_cles = find_abstract(pages, m.langue)
    if not m.resume:
        m.a_verifier.append("resume")
    if len(pages) > 1 and len(cover.strip()) < 80:
        cover += "\n" + pages[1][:1100]
    try:
        big = prominent(path)
    except Exception:                              # couverture sans police lisible
        big = ""
    return fusionner(m, read_cover(cover, rel), clean(big), cover[:2500], path, rel)
