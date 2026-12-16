"""Sujets courants en trois langues, classements et négations : tout est compté sur les fiches, sans modèle.

Un même sujet s'écrit de plusieurs façons et en trois langues dans le corpus : une liste « sur les drones » doit aussi donner les rapports arabes."""
from __future__ import annotations

import re

from .text import fold

# (expression cherchée dans les fiches et dans la question, formes courtes acceptées seulement dans la question)
SUJETS = [(re.compile(a), re.compile(f"{a}|{b}" if b else a)) for a, b in (
    (r"intelligence artificielle|artificial intelligence|\bia\b|machine learning|deep learning|apprentissage (?:automatique|profond)|reseaux? de neurones|neural networks?|(?:ال)?ذكاء (?:ال)?ا?صطناعي", r"\bai\b"),
    (r"\bdrones?\b|\buavs?\b|\bquadri?copt\w*|(?:ال)?طاير(?:ه|ات) (?:ال)?(?:مسيره|بدون طيار|دون طيار)|(?:ال)?مسيرات|(?:ال)?درون", r""),
    (r"\bcyber[ -]?(?:securit[ey]|\w*)|\bintrusions?\b|\bmalwares?\b|\bpentest\w*|(?:(?:ال)?امن )?(?:ال)?سيبران\w*|(?:ال)?جرايم (?:ال)?ا?لكترونيه", r"securite informatique"),
    (r"\biot\b|internet (?:des objets|of things)|objets? connectes?|انترنت (?:ال)?اشياء", r""),
    (r"\brobots?\b(?! (?:structural|millenium))|\brobot(?:ique|ics?|ises?)\b|(?:ال)?روبوت\w*", r""),
    (r"\bblockchains?\b|chaines? de blocs?|بلوك ?تشين|سلسله (?:ال)?كتل", r""),
    (r"reconnaissance faciale|fac(?:e|ial) recognition|reconnaissance de visages?|(?:ال)?تعرف علي (?:ال)?وجوه?", r""),
    (r"\bterroris\w*|(?:ال)?ا?رهاب\w*", r""),
    (r"\bphotovolta\w+|\bsolaires?\b|\bsolar\b|(?:ال)?طاقه (?:ال)?شمسيه", r""),
    (r"\bagricol\w*|\bagricultur\w*|(?:ال)?زراع\w*|(?:ال)?فلاح\w*", r""),
    (r"realite (?:virtuelle|augmentee)|(?:virtual|augmented) reality|(?:ال)?واقع (?:ال)?(?:افتراضي|معزز)", r""),
    (r"droits? international humanitaire|international humanitarian law|(?:ال)?قانون (?:ال)?دولي (?:ال)?انساني", r"\bdih\b|\bihl\b"),
    (r"\bbetons?\b|\bconcretes?\b|(?:ال)?خرسان\w*", r""),
    (r"\bcovid\w*|\bcorona\w*|(?:ال)?كورونا|كوفيد", r""),
    (r"\bcorruption\b|(?:ال)?فساد", r""),
    (r"impression 3 ?d|3 ?d[- ]print\w*|fabrication additive|additive manufacturing|طباعه ثلاثيه", r""),
)]


def groupes(topic: str) -> tuple[list[re.Pattern], str]:
    """Sujets reconnus dans la demande, et ce qui reste d'elle."""
    f, found = fold(topic), []
    for fiche, question in SUJETS:
        if question.search(f):
            found.append(fiche)
            f = question.sub(" ", f)
    return found, f


_PLUS = r"\b(?:le|les|la|the)? ?plus (?:de\b|d'|grand nombre|actifs?|actives?|souvent|traite\w*|frequent\w*|aborde\w*|courant\w*|populaire\w*|etudie\w*|utilise\w*|represente\w*|presente?s?|productif\w*|choisi\w*)|\bmost\b(?: (?:common|frequent|popular|used|covered|studied|cited|active|important)\b)?|\bclassement\b|\btop \d+|\bprincipa(?:ux|les) (?=(?:themes|sujets|domaines|encadrants|specialites|technologies|thematiques)\b)|\bmain (?=(?:topics|themes|supervisors|subjects)\b)|(?:ال)?اكثر(?: (?:نشاطا|تاطيرا|تداولا|تناولا|استعمالا|استخداما))?|اكبر عدد"
PLUS = re.compile(_PLUS + r"|\b(?:le|the) (?:plus|most)(?= (?:dans|sur|en|in|on)\b|\W*$)")
OBJETS = (("encadrants", re.compile(r"\bencadr(?:ant|eur|ante|euse)s?\b|\bqui (?:a )?encadre\b|\bsupervisors?\b|\bwho supervised\b|\btuteurs?\b|(?:ال)?موطر\w*|(?:ال)?مشرف\w*")),
          ("specialites", re.compile(r"\bspecialites?\b|\bfilieres?\b|\bspecial(?:i?ty|i?ties)\b|(?:ال)?ا?ختصاص\w*")),
          ("langues", re.compile(r"\blangues?\b(?! (?:naturel|de prog))|(?:ال)?لغه (?:ال)?(?:تقارير|مشاريع)")),
          ("annees", re.compile(r"\b(?:quelle|which|what) (?:annee|promotion|year)\b|\bpromotions?\b|اي سنه")),
          ("mots", re.compile(r"\btechnolog\w+|\boutils?\b|\btools?\b|\bmots[- ]cles\b|\bkeywords?\b|(?:ال)?تقنيات|(?:ال)?تكنولوجيا\w*")),
          ("themes", re.compile(r"\bthemes?\b|\bsujets?\b|\btopics?\b|\bsubjects?\b|\bdomaines?\b|\bthematiques?\b|(?:ال)?مواضيع|(?:ال)?مجالات")))


def classement(f: str) -> str:
    """« quel encadrant a encadré le plus de projets ? » : ce qu'il faut classer, ou rien. `f` est déjà sans accents."""
    if not PLUS.search(f) or re.search(r"\b(?:ce|cet|cette|ces|son|sa|this|that|its) (?:projet|rapport|memoire|project|report)\b|\b(?:projet|rapport|memoire) de\b", f):
        return ""
    return next((k for k, rx in OBJETS if rx.search(f)), "")


ORDRE = (("recent", re.compile(r"\b(?:les? |la )?(?:plus|tout) (?:recent|nouveau|nouvel)\w*|\bderniers? (?=pf|rapport|projet|memoire)|\b(?:most recent|latest|newest)\b|(?:ال)?ا?حدث (?=ال|تقر|مشر)")),
         ("ancien", re.compile(r"\b(?:les? |la )?plus (?:ancien|vieux|vieil)\w*|\boldest\b|\bearliest\b|اقدم")),
         ("long", re.compile(r"\b(?:les? |la )?plus (?:longs?|longues?|volumineu\w+|gros|de pages)\b|\blongest\b|اطول")),
         ("court", re.compile(r"\b(?:les? |la )?plus (?:courts?|courtes?|petits?)\b|\bshortest\b|اقصر")))


def ordre(f: str) -> tuple[str, str]:
    """« le rapport le plus long » : critère de tri, et question sans lui."""
    for k, rx in ORDRE:
        if rx.search(f):
            return k, rx.sub(" ", f)
    return "", f


NEG = re.compile(r"\bn(?:e |')(?:\w+ )?(?:utilis\w+|emplo\w+|parl\w+|port\w+|trait\w+|concern\w+|cit\w+|mentionn\w+|abord\w+|sont|est|ont|a) (?:pas|jamais|aucun\w*)\b|\b(?:do|does|did|are|is)(?: not|n't) (?:use|using|deal|cover|about|mention|concern)\w*\b|\b(?:sans|without) (?:utiliser|using|parler|recours)\b|(?<!\w)(?:لا|لم|ليست?) (?:ت|ي)\w+(?!\w)")


def negation(text: str) -> tuple[str, str]:
    """(ce qui est demandé, ce qui est exclu)"""
    f = fold(text)
    m = NEG.search(f)
    return (f[:m.start()], f[m.end():]) if m and m.end() < len(f.rstrip(" ?.!؟")) else (text, "")


T = {
    "fr": {"who_auteur": "Étudiants des rapports {a} à {b}, sur les {n} de la liste :", "who_encadrant": "Encadrants des rapports {a} à {b}, sur les {n} de la liste :", "next": "… et {n} autres rapports. Écrivez « la suite » pour les voir.", "heads_auteur": "**{n} étudiants** ont travaillé sur les {m} rapports de la liste précédente.", "heads_encadrant": "**{n} encadrants** ont suivi les {m} rapports de la liste précédente.",
           "low_themes": "Thèmes les moins traités", "low_specialites": "Spécialités qui comptent le moins de rapports", "low_annees": "Promotions qui comptent le moins de rapports", "low_mots": "Termes techniques les moins cités", "top_encadrants": "Encadrants qui ont suivi le plus de rapports", "top_specialites": "Spécialités qui comptent le plus de rapports", "top_langues": "Langues des rapports", "low_langues": "Langues les moins utilisées", "top_annees": "Promotions qui comptent le plus de rapports", "top_mots": "Termes techniques les plus cités dans les fiches",
           "top_themes": "Thèmes les plus traités", "scope": "compté sur {n} fiches", "n": "{n} rapports", "ex": "par exemple « {t} »", "recent": "du plus récent au plus ancien", "ancien": "du plus ancien au plus récent", "long": "du plus long au plus court", "court": "du plus court au plus long",
           "pages": "{n} pages", "neg": "**{n} rapports** ne citent pas « {x} » dans leur fiche (titre, mots-clés, résumé) :", "none_of": "Aucun des {n} rapports liés à **{x}** ne parle de « {w} » dans sa fiche (titre, mots-clés, résumé)."},
    "en": {"who_auteur": "Students of reports {a} to {b}, out of the {n} in the list:", "who_encadrant": "Supervisors of reports {a} to {b}, out of the {n} in the list:", "next": "… and {n} more reports. Type “next” to see them.", "heads_auteur": "**{n} students** worked on the {m} reports of the previous list.", "heads_encadrant": "**{n} supervisors** followed the {m} reports of the previous list.",
           "low_themes": "Least frequent topics", "low_specialites": "Specialities with the fewest reports", "low_annees": "Years with the fewest reports", "low_mots": "Least cited technical terms", "top_encadrants": "Supervisors with the most reports", "top_specialites": "Specialities with the most reports", "top_langues": "Languages of the reports", "low_langues": "Least used languages", "top_annees": "Years with the most reports", "top_mots": "Most cited technical terms in the records",
           "top_themes": "Most frequent topics", "scope": "counted over {n} records", "n": "{n} reports", "ex": "for example “{t}”", "recent": "newest first", "ancien": "oldest first", "long": "longest first", "court": "shortest first",
           "pages": "{n} pages", "neg": "**{n} reports** do not mention “{x}” in their record (title, keywords, abstract):", "none_of": "None of the {n} reports linked to **{x}** mentions “{w}” in its record (title, keywords, abstract)."},
    "ar": {"who_auteur": "أصحاب التقارير من {a} إلى {b} (عدد تقارير القائمة: {n}):", "who_encadrant": "مؤطرو التقارير من {a} إلى {b} (عدد تقارير القائمة: {n}):", "next": "… وتقارير أخرى، العدد: {n}. اكتبوا «المزيد» لعرضها.", "heads_auteur": "عدد الطلبة الذين أنجزوا تقارير القائمة السابقة ({m}): **{n}**.", "heads_encadrant": "عدد مؤطري تقارير القائمة السابقة ({m}): **{n}**.",
           "low_themes": "المواضيع الأقل تناولًا", "low_specialites": "الاختصاصات الأقل تقارير", "low_annees": "السنوات الأقل تقارير", "low_mots": "المصطلحات الأقل ذكرًا", "top_encadrants": "المؤطرون الأكثر تأطيرًا للتقارير", "top_specialites": "الاختصاصات الأكثر تقارير", "top_langues": "لغات التقارير", "low_langues": "اللغات الأقل استعمالًا", "top_annees": "السنوات الأكثر تقارير", "top_mots": "المصطلحات التقنية الأكثر ذكرًا في البطاقات",
           "top_themes": "المواضيع الأكثر تناولًا", "scope": "العدد محسوب على {n} بطاقة", "n": "عدد التقارير: {n}", "ex": "مثال: « {t} »", "recent": "من الأحدث إلى الأقدم", "ancien": "من الأقدم إلى الأحدث", "long": "من الأطول إلى الأقصر", "court": "من الأقصر إلى الأطول",
           "pages": "عدد الصفحات: {n}", "neg": "**{n} تقرير** لا تذكر « {x} » في بطاقاتها (العنوان، الكلمات المفاتيح، الملخص):", "none_of": "لا يذكر أي من التقارير المرتبطة بـ **{x}** (العدد: {n}) موضوع « {w} » في بطاقته."},
}
