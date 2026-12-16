"""Compréhension des questions que les règles ne reconnaissent pas.

Les règles (`intents`) décident en un instant quand la tournure est connue. Sinon, le modèle local lit la question avec
l'échange précédent et rend seulement une analyse courte : quelle opération, sur quoi, à quel sujet. Il ne répond jamais lui-même :
l'opération est faite par le code sur les fiches, et le sujet rendu doit se retrouver dans la question ou dans la conversation."""
from __future__ import annotations

import re

from .clients import ServiceError, chat
from .text import fold, shorten, tokens

PROMPT = """Tu analyses une question posée à la bibliothèque des projets de fin d'études (PFE) d'une école militaire. Tu n'y réponds pas. La question peut être en français, anglais, arabe ou tunisien, avec des fautes.
Écris une seule ligne : OPERATION | OBJET | SUJET
OPERATION :
- CLASSER : ce qui revient le plus ou le moins dans les projets, le plus populaire, la tendance, la répartition
- COMPTER : combien de projets, d'étudiants…
- LISTER : quels projets, quels étudiants ou encadrants travaillent sur un sujet
- PARLER : salutation, remerciement, politesse, demande d'aide sans sujet, ou question sur toi-même
- LIRE : tout le reste, une explication, un résultat, une méthode ou un fait écrit dans un rapport, et toute question sans rapport avec les projets
OBJET, pour CLASSER, COMPTER et LISTER : themes, encadrants, etudiants, specialites, annees, langues, technologies ou projets. Sinon : -
SUJET : le domaine, la spécialité, l'année ou la personne qui limite la demande, en peu de mots. Si la question renvoie à l'échange précédent (« ce domaine », « et en 2024 ? »), écris le vrai sujet. Sinon : -

Exemples
Question : sur quoi travaillent surtout les élèves de télécom ? => CLASSER | themes | télécom
Question : which professor is the busiest? => CLASSER | encadrants | -
Question : y a des gens qui ont bossé sur les robots ? => LISTER | etudiants | robots
Question : في أي سنة كثرت مشاريع الدرون؟ => CLASSER | annees | الدرون
Question : ahla labes ? => PARLER | - | -
Question : il y a quelque chose sur la pollution ? => LISTER | projets | pollution
Question : statistiques par spécialité => CLASSER | specialites | -
Question : comment fonctionne un radar ? => LIRE | - | radar
Question : quel algorithme donne les meilleurs résultats pour détecter les intrusions ? => LIRE | - | détection d'intrusions
Précédent : Quels projets parlent de blockchain ? => 6 documents
Question : ils sont combien à avoir fait ça ? => COMPTER | etudiants | blockchain
Précédent : Thèmes les plus traités en télécom => Réseaux 5G : 12 rapports
Question : et en génie civil ? => CLASSER | themes | génie civil"""

OPS = {"CLASSER": "top", "COMPTER": "count", "LISTER": "list", "LIRE": "ask", "PARLER": "hello"}
OBJETS = {"themes": "themes", "encadrants": "encadrants", "etudiants": "etudiants", "specialites": "specialites", "annees": "annees", "langues": "langues", "technologies": "mots", "projets": "projets"}

# mots de la bibliothèque, sans lesquels la question porte sur le contenu des rapports
VOCAB = re.compile(r"\b(?:domaines?|themes?|thematiques?|sujets?|topics?|fields?|subjects?|specialites?|filieres?|sections?|promos?|promotions?|annees?|years?|etudiante?s?|eleves?|students?|cadets?|officiers?|encadr\w+|prof\w*|supervis\w+|teachers?|projets?|projects?|pfes?|pfas?|rapports?|reports?|memoires?|travaux|technolog\w+|outils?|tools?|langues?)\b"
                   r"|(?:ال)?(?:مجال|موضوع|مواضيع|مجالات|اختصاص|طلبه|طلاب|طالب|موطر|مشرف|استاذ|اساتذه|مشروع|مشاريع|تقرير|تقارير|سنه|تقنيات)")
AGREGAT = re.compile(r"\b(?:plus|moins|most|least|combien|nombre|many|majorite|majoritaire\w*|surtout|principalement|mostly|mainly|populaire\w*|popular|tendances?|trends?|trending|repartition|distribution|pourcentage|percentage|proportion|statisti\w+|frequent\w*|dominant\w*|domin\w*|prefere\w*|prefer\w*|favori\w*|favourite|favorite|souvent|rare\w*|top|classe\w*|rank\w*|evolu\w+|interess\w+|chois\w*|attire\w*|aime\w*|a la mode|courant\w*|meilleure? (?:encadr|prof)\w*|beaucoup|nombreu\w*|busiest)\b|اكثر|اقل|كم|اغلب|معظم|ترتيب|توزيع|نسبه|شايع|المفضل")


TENDANCE = re.compile(r"\b(?:tendances?|trends?|trending|statisti(?:que|c)s?|repartition|a la mode)\b")


def douteuse(q: str, intent: str, suite: bool) -> bool:
    """La question demande peut-être un calcul sur les fiches, sans que les règles l'aient reconnu."""
    f = fold(q)
    if len(f.split()) > 22:                                   # longue question de contenu
        return False
    if intent == "ask":
        return bool(TENDANCE.search(f)) or bool(VOCAB.search(f) and (AGREGAT.search(f) or suite) or suite and AGREGAT.search(f))
    return intent in ("list", "field") and bool(AGREGAT.search(f))


def analyser(q: str, precedent: tuple[str, str] | None) -> tuple[str, str, str] | None:
    """(opération, objet, sujet) ; None si l'analyse est absente ou si elle invente un sujet."""
    ask = f"Question : {q[:300]} =>"
    if precedent:
        ask = f"Précédent : {shorten(precedent[0], 30)} => {shorten(precedent[1], 25)}\n{ask}"
    try:
        r = chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": ask}], num_predict=40)
    except ServiceError:
        return None
    m = re.search(r"\b(CLASS|COMPT|LIST|LI[RS]|PARL)\w*\s*\|\s*([^|\n]*)\|\s*([^\n|]*)", r)
    if not m:
        return None
    sujet = re.sub(r"(?i)^(?:sur |en |les? |la |l'|par )", "", m[3].strip(" -.«»\"'"))
    if set(tokens(sujet)) <= VIDES:                           # « élèves », « projets » : toute la bibliothèque
        sujet = ""
    obj = OBJETS.get(fold(m[2]).strip(), "")
    if sujet and not ancre(sujet, " ".join([q, *(precedent or ())])):
        return None
    return OPS[next(k for k in OPS if k.startswith(m[1][:3]))], obj, sujet


VIDES = set(tokens("eleve eleves etudiant etudiants cadet cadets student students projet projets project projects pfe pfa rapport rapports annee annees specialite specialites encadrant encadrants professeur academie militaire bibliotheque corpus theme themes sujet sujets domaine domaines technologie technologies الطلبة الطلاب اختصاص الاختصاص اختصاصات المشاريع مشاريع التقارير"))


# une spécialité peut revenir traduite : « civil engineering » -> « génie civil »
ECOLES = {"GC": ("civi", "geni", "engi", "مدني", "هندس"), "GI": ("info", "comp", "geni", "engi", "اعلا", "الاع", "معلو"), "TEL": ("tele", "اتصا", "الات"), "JG": ("juri", "droi", "law", "lega", "قانو", "الق"), "EM": ("elec", "meca"), "TA": ("arme", "weap")}


def ancre(sujet: str, texte: str) -> bool:
    """Le sujet rendu doit venir de la question ou de l'échange précédent : mêmes racines de mots."""
    have = {t[:4] for t in tokens(texte)} | {w[:4] for w in fold(texte).split()}
    have |= {x for k, v in ECOLES.items() for x in v if set(v) & have}
    want = {t[:4] for t in tokens(sujet)} or {w[:4] for w in fold(sujet).split()}
    return not want or len(want & have) * 2 >= len(want)
