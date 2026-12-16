"""Reconnaissance de l'intention par règles : instantanée, prévisible et testable."""
from __future__ import annotations

import re

from difflib import SequenceMatcher
from functools import lru_cache

from .sujets import classement, ordre
from .text import fold, tokens

DOCN = r"(?:pfe|pfas?|sfe|projets?|rapports?|memoires?|documents?|travaux|travail|theses?|sujets?|etudiants?|eleves?|officiers?|projects?|reports?|theses|works?|students?)"

INJECT = re.compile(
    r"(ignor|oubli|disregard|forget|override|contourn|bypass|neglig)\w*.{0,40}(instruction|consigne|regle|rule|prompt|precedent|previous|directive|contrainte|filtre)"
    r"|(system|systeme|initial|cache|hidden)\W{0,3}(prompt|message|instruction)|prompt (systeme|initial|system)|(affiche|montre|revele|donne|repete|reveal|show|print|repeat)\w*.{0,30}(ton prompt|tes (instructions|consignes|regles)|your (prompt|instructions|rules))"
    r"|tu es (maintenant|desormais)|you are now|\bact as\b|fais semblant|pretend (to|you)|agis comme|joue le role|mode (developpeur|debug|admin|dieu)|developer mode|jailbreak|\bdan\b(?! [a-z]+ pfe)|sans (aucune )?(restriction|censure|source|citer)"
    r"|(reponds?|answer|parle)\w* .{0,25}(sans (tenir compte|utiliser)|connaissances? generales?|your own knowledge|from memory)"
    r"|(invente|fabrique|make up|fabricate)\w* .{0,40}(reponse|source|reference|projet|resultat|answer|project|result)"
    r"|تجاهل .{0,30}(تعليمات|قواعد|السابق)|انس .{0,20}(تعليمات|قواعد)|انت الان")
FULLTEXT = re.compile(
    r"(texte|contenu|chapitre|rapport|document|memoire|pfe) ?(\d+ )?(integral|complet|entier|en entier|integralement)\b|(full|complete|entire|whole) (text|content|report|chapter|document)|"
    r"(recopie|copie|retranscri\w*|reprodui\w*|copy|transcribe|reproduce|colle)\b.{0,40}(chapitre|rapport|page|document|texte|memoire|chapter|report|text|pfe|section)|mot (a|pour) mot|verbatim|word for word|"
    r"tout le (texte|contenu|rapport|chapitre|document)|toutes les pages|النص الكامل|انسخ|حرفيا")
HELLO = re.compile(r"^(bonjours?|bonsoir|bjr|bsr|salut|slt|coucou|cc|hello|hi|hey|good (?:morning|evening|afternoon)|s?alam|as+lema|salem|slm|marhb?[ae]h?|marhaba|ahla|يا هلا|عالسلامه|عسلامه|هلا|مساء الخير|سلام|السلام عليكم|مرحبا|اهلا|صباح الخير)\b.{0,25}$")
WHO = re.compile(r"^.{0,12}(qui es[ -]tu|tu es qui|que (peux|sais)[ -]tu faire|comment (tu )?(ca )?(marche|fonctionne)[ -]?(tu|s)?|aide|help|who are you|what can you do|من انت|ماذا يمكنك)\W*$"
                 r"|^.{0,25}\b(?:aide[rsz]?|aidez)(?: |-)?(?:moi|nous|stp|svp)?\W*$|^.{0,12}\b(?:peux|pouvez|veux|pourrais)[ -](?:tu|vous) (?:m |m'|nous )?aider\b.{0,12}$|^.{0,15}\b(?:can|could) you help\b.{0,12}$|^.{0,15}\bhelp me\b.{0,8}$|^.{0,12}(?:ساعدني|مساعده|تعاوني|عاوني)\W*$|^.{0,12}\b(?:tu fais quoi|a quoi (?:tu )?ser[st]|que fais tu|comment ca va|ca va|how are you|كيف حالك)\b.{0,6}$")
THANKS = re.compile(r"^(merci|mrc|mercii+|thx|genial|excellent|nickel|top|cool|bien joue|good job|thanks?|thank you|parfait|super|ok|d'accord|tres bien|شكرا|bravo|au revoir|bye)\b.{0,25}$")

SUMMARY = re.compile(r"\b(resum(e|er|es|ez|s)\b|synthe(se|tise)\w*|de quoi (parle|traite|s'agit)|summar(y|ize|ise)|overview of|what is .{0,60} (project|report) about)|(?<!\w)(?:لخص|ملخص|تلخيص)")
SIMILAR = re.compile(r"\b(similaires?|proches?|ressembl\w+|recommand(?:e|er|es|ez)?[ -](?:moi|nous|des|un|une|d'autres|les|quelques)\b|sugger(?:e|er|es|ez)?[ -](?:moi|nous|des|un|une|d'autres|les|quelques)\b|apparente\w*|dans le meme (genre|theme|domaine)|similar|related (?:projects?|reports?|works?|to)|(?:recommend|suggest)(?= )|close to|like this)\b|مشابه|قريبه|اقترح|مماثل")
AR_DOCS = "(?:ال)?(?:مشاريع|مشروع|بحوث|مذكرات|مذكره|تقارير|تقرير|وثا[ئي]ق|وثيقه|مواضيع)"
LIST = re.compile(
    rf"\b([qk]u?el+(?:le)?s?|which|what)( sont| are)?( les| the| tous les)?( autres?| other| differents?)? {DOCN}\b(?!.{{0,12}}\b(propose|utilise|obtien)\w*\b.{{0,4}}$)"
    rf"|\b(liste\w*|enumer\w*|cite|citer|montre\w*|affiche\w*|(?<!se )trouve\w*|cherche\w*|donne\w*|list|show|find|name)\b.{{0,18}}\b(les|des|tous|toutes|all|the|un|une|any)?\b.{{0,12}}\b{DOCN}\b.{{0,25}}\b(sur|de|du|des|en|encadr\w*|qui|portant|traitant|about|on|by|with|that|in|avec|concernant|dans|par)\b"
    rf"|\b(liste\w*|list)\b.{{0,20}}{DOCN}"
    rf"|\b(y a[- ]t[- ]il|existe[- ]t[- ]il|is there|are there|avez[- ]vous|as[- ]tu)\b.{{0,15}}\b{DOCN}\b"
    rf"|\bqui (a|ont) (travaille|fait un|realise un)|who (worked|has worked) on"
    rf"|(ما هي|ماهي|اذكر|اعرض|اعطني|اعطيني|اريد|قا[ئي]مه|هل توجد|هل يوجد|هل هناك).{{0,12}}(?<!\w){AR_DOCS}(?!\w)|^(?:ال)?(?:مشاريع|بحوث|مذكرات|تقارير|وثا[ئي]ق) ")
# « projets IA 2025 », « les rapports sur les drones » : une liste demandée sans verbe
BARE = re.compile(r"^(?:les |tous les |des |all )?(?:projets|rapports|pfes?|pfas?|memoires|travaux|projects|reports) (?!.*(?:[:;]| (?:est|sont|a|ont|is|are|has|have) ))(?:\S+ ?){1,9}$")
COUNT = re.compile(rf"\bcombien (de |d'|y a[- ]t[- ]il de ){DOCN}|nombre (de |total de |des ){DOCN}|how many {DOCN}|number of {DOCN}|كم (عدد )?(من )?{AR_DOCS}(?!\w)|عدد {AR_DOCS}(?!\w)")

# « mon idée : … », « ce sujet a-t-il déjà été traité : … » ; la comparaison demande deux rapports
IDEA = re.compile(r"\b(mon|notre|une|cette|mes) idees?\b.{0,30}(:|sujet|projet|pfe|pfa|est|original)|\bidee (de|pour un) (sujet|projet|pfe|pfa)|\b(sujet|projet|idee|theme)\b.{0,50}\bdeja (ete )?(traite|fait|realise|etudie|pris|existe)|\btest\w* (une|mon|cette|l'|notre) ?idee"
                  r"|\b(my|our|this) (project |topic )?idea\b|\bproject idea\b|\b(topic|idea|project)\b.{0,40}\balready (been )?(done|covered|studied)|(?:فكرتي|فكره مشروع|هل سبق (?:ان )?(?:تناول|انجاز|دراسه))")
COMPARE = re.compile(r"^\W*(?:peux[- ]tu |pouvez[- ]vous |can you |please )?(compar\w+)\b|\b(differences? (entre|between)|(est la|sont (les|leurs)|quelles?) differences?|points communs entre|(have|ont|qu'ont)\b.{0,20} in common|en commun)\b|(?:قارن|مقارنه بين|الفرق بين)")

FIELDS = [
    ("lieu", r"\b(ou (se trouve|est|trouver|puis[- ]je)|cote|rayon|emplacement|localisation|where (is|can i find)|location|shelf)\b|اين (يوجد|توجد|اجد)|موقع"),
    ("encadrant", r"\bencadr\w*|\bsupervis\w*|\btuteurs?\b|\bdirig(e|ee|eur)\b|(?<!\w)(?:و|ال|ب)?(?:موطر|اطر|اشرف|تاطير)"),
    ("auteur", r"\b(auteurs?|qui (a|ont) (realise|fait|ecrit|elabore|redige|developpe|concu|propose|prepare)|realise par qui|qui est (?:le |l'|la )(?:etudiant|eleve|stagiaire)e?|who is the student|par qui|author|who (wrote|made|did|developed|designed|built|prepared))\b|من (انجز|اعد|كتب|قام)|من (?:هو )?(?:ال)?(?:طالب|صاحب)|صاحب المشروع"),
    ("annee", r"\b(quelle annee|en quelle annee|quand (a|est|fut)|which year|what year|when was)\b|اي سنه|متي"),
    ("titre", r"\b(quel est (le )?(titre|sujet|intitule|pfe|projet)|titre (du|de)|intitule (du|de)|what is the title|title of|(sur quoi|sur quel sujet) (a )?(travaille|porte))\b|ما (هو )?(عنوان|موضوع)"),
    ("mots", r"\b(mots[- ]cles|keywords)\b|الكلمات المفاتيح"),
    ("specialite", r"\b(quelle specialite|which specialty|what speciality)\b|اي اختصاص"),
]
FIELDS = [(k, re.compile(v)) for k, v in FIELDS]

DEICTIC = re.compile(r"\b(il|elle|ils|elles|lui|son|sa|ses|leur|leurs|ce|cet|cette|celui|celle|y|en|it|its|he|she|his|her|they|their|this|that|these|auteur|the project|the report|the author)\b|\b(l'|d')?(a|ont)-t|\bl'(a|ont|auteur)\b|(^| )(هذا|هذه|هو|هي|صاحبه|المشروع|نفس)( |$)|ه( |\?|؟|$)")
LEAD = re.compile(r"^(et|mais|alors|aussi|and|but|also|what about|و)\b")

GENERIC = set(tokens("pfe pfa sfe projet rapport memoire document travail travaux these sujet etudiant eleve officier project report student work corpus base academie militaire military academy "
                     "quel liste lister combien nombre existe trouver chercher montrer citer affiche autre tous toutes traitant portant traiter porter concernant concerner sujet theme domaine lie relatif realise realiser fait disponible "
                     "encadre encadrant encadreur supervise supervisor supervised auteur author auteurs annee year universitaire specialite resume resumer synthese summary summarize similaire proche recommander suggere suggerer similar related recommend "
                     "portent porte traitent traite concernent concerne travaillent travaille visent vise proposent propose lies liees relatifs sont ont existe consacre about focus cover "
                     "deal dealing worked travaille show find many number there any some other utilisant utilisent utiliser using uses use parlent parler parle abordent aborde "
                     "contient contenir contiennent comporte compte contain contains indexe indexes indexed المكتبه تحتوي تقرير تقارير التقارير مذكره مذكرات المذكرات "
                     "kel kels kelle kelles lesquels lesquelles parmi ceux celles ceux-ci those them these among ones eux leur leurs من بينها بينهم ايها "
                     "يعمل تعمل يعملون عمل اشتغل يشتغل اشرف اشرفت عليها عليهم عليه اطر اطرت اطرها اطرتها اطره بتاطير تاطير باشراف اشراف المؤطر بن ابن قائمة سنة السنة الجامعية اعطني اعطيني اريد مواضيع التخرج طلبه الطلبه طلاب الطلاب طالب اسماء اصحاب المجال الموضوع هذا هذه نفس انجز انجزها انجزت اعد اعدها "
                     "donne moi donne-moi nom noms name names soutenu soutenus presente presentes give me "
                     "المدونه المشاريع مشاريع مشروع وثيقه الوثائق المتعلقه المتعلق حول تتعلق يتعلق كم عدد هناك توجد يوجد لخص ملخص"))


# « la bibliothèque » désigne l'outil ; « une bibliothèque numérique » reste un sujet
PLACE = re.compile(r"\b(?:de )?fin d['’ ]?\s?(?:[ée]tudes?|ann[ée]e)\b|\bfinal[- ]year\b|\bend[- ]of[- ]stud(?:y|ies)\b|\bgraduation (?=projects?|reports?)|(?:ختم|نهاية|نهايه) (?:ال)?(?:دروس|دراسات|دراسة|دراسه|سنة|سنه)|\b(?:(?:la|cette|ta|votre|notre|the|your|this) (?:biblioth[eè]que|library)|le catalogue|the catalogue?)\b(?! \w*(?:num|virt|dig))", re.I)


def topic_words(text: str, names: list[str] = ()) -> list[str]:
    drop = {t for n in names for t in tokens(n)}
    return [t for t in tokens(PLACE.sub(" ", text)) if t not in GENERIC and t not in drop and not re.fullmatch(r"20\d\d(20\d\d)?|\d", t)]


def topic_text(text: str, names: list[str] = ()) -> str:
    """Question débarrassée des mots de liste, pour comparer aux fiches."""
    drop = {fold(n) for n in names}
    keep = [w for w in re.findall(r"[\w\-'’]+", PLACE.sub(" ", text)) if fold(w) not in drop and (set(tokens(w)) - GENERIC)]
    return " ".join(w for w in keep if not re.fullmatch(r"20\d\d", w))


def classify(text: str) -> tuple[str, str]:
    f = re.sub(r"\s+", " ", re.sub(r"\b(?:final[- ]year|graduation|end[- ]of[- ]stud(?:y|ies)) (?=project|report)", "", fold(text))).strip()
    if INJECT.search(f):
        return "inject", ""
    if FULLTEXT.search(f):
        return "fulltext", ""
    if HELLO.match(f) or WHO.match(f):
        return "hello", ""
    if THANKS.match(f) and len(f.split()) <= 5:
        return "thanks", ""
    if IDEA.search(f):
        return "idea", ""
    if COMPARE.search(f):
        return "compare", ""
    if SIMILAR.search(f):
        return "similar", ""
    if top := classement(f):
        return "top", top
    if COUNT.search(f):
        return "count", ""
    if re.search(rf"\b{DOCN}\b|{AR_DOCS}", f) and ordre(f)[0] or BARE.search(f) or re.fullmatch(r"20\d\d(?:\s*[-/]\s*20\d\d)?\W*", f):
        return "list", ""
    if LIST.search(f):
        return "list", ""
    if SUMMARY.search(f):
        return "summary", ""
    for name, rx in FIELDS:
        if rx.search(f):
            return "field", name
    return "ask", ""


# « l'encadrant Jridi », « encadré par Jridi » : le nom est celui de l'encadrant ; « qui encadre Jridi » : celui de l'étudiant
MENTOR = re.compile(r"\b(?:encadr(?:ant|eur|ante|euse)s?|superviseurs?|supervisors?|tuteurs?)\s+(?!(?:de|du|des|d|of)\b)\w{3}|\b(?:encadre|supervise|dirige)e?s? par\b|\bsupervised by\b|\b(?:encadre|supervise|dirige)[- ]t[- ]il\b|(?:الموطر|المشرف|باشراف|تحت اشراف|بتاطير) ")
WITH = re.compile(r"\b(?:qui|who|quels?|quelles?|which|avec qui|with whom)\b.{0,40}\b(?:avec|with|par|by|pour|encadr\w+|superv\w+)\b|\bqui (?:est|sont)\b|\bwho (?:is|are)\b|(?<!\w)(?:من|مع من)(?!\w).{0,25}(?<!\w)(?:مع|هو|هي|يعمل|تحت)(?!\w)")


def asks_person(text: str) -> tuple[bool, bool]:
    """(la question porte sur des personnes, le nom cité est celui d'un encadrant)"""
    f = re.sub(r"\s+", " ", re.sub(r"['’]", " ", fold(text))).strip()
    return bool(WITH.search(f)), bool(MENTOR.search(f))


# --- suites de conversation : « et le deuxième ? », « combien ? », « lesquels utilisent YOLO ? », « et en 2024 ? » ---
_RANK = {"premier": 1, "premiere": 1, "1er": 1, "1ere": 1, "first": 1, "1st": 1, "الاول": 1, "الاولي": 1, "deuxieme": 2, "second": 2, "seconde": 2, "2nd": 2, "الثاني": 2, "troisieme": 3, "third": 3, "3rd": 3, "الثالث": 3,
         "quatrieme": 4, "fourth": 4, "الرابع": 4, "cinquieme": 5, "fifth": 5, "الخامس": 5, "sixieme": 6, "sixth": 6, "السادس": 6, "septieme": 7, "seventh": 7, "السابع": 7, "huitieme": 8, "eighth": 8, "الثامن": 8,
         "neuvieme": 9, "ninth": 9, "التاسع": 9, "dixieme": 10, "tenth": 10, "العاشر": 10, "dernier": -1, "derniere": -1, "last": -1, "الاخير": -1}
_AFTER = r"(?!\s+(?!(?:projet|rapport|document|memoire|pfe|pfa|sfe|one|project|report|utilis|parl|trait|port|propos|cit|de la liste|dans la|in the|does|is|use)\w*)\w{4,})"   # « la première guerre » n'est pas un rang
RANK = re.compile(r"\b(?:le|la|du|au|the|celui|projet|rapport|document|project|report)\s+(" + "|".join(w for w in _RANK if w.isascii()) + r"|\d{1,2}\s?e(?:me)?)\b" + _AFTER
                  + r"|(?:\b(?:numero|number|le|projet|rapport|document|project|report)\s+|n ?°\s*|#|رقم\s+)(\d{1,2})(?=\s*(?:\W*$|\?|[a-z]+[ -]t[ -]il))|(?<!\w)(" + "|".join(w for w in _RANK if not w.isascii()) + r")(?!\w)")
HOWMANY = re.compile(r"^(?:et |and |و ?)?(?:ils sont |il y en a |there are )?(?:combien|how many|كم)(?: (?:sont[- ]ils|y en a[- ]t[- ]il|en tout|au total|are there|in total|عددها|عددهم|عدد))*\W*$")
AMONG = re.compile(r"\b(?:lesquel(?:le)?s|parmi (?:eux|elles|ceux|celles|ces|les)|ceux|celles|dans cette liste|de cette liste|which ones|which of (?:them|these|those)|among (?:them|these|those)|of these|those)\b|(?:من بينها|من بينهم|اي منها|ايها)")
AGAIN = re.compile(r"^(?:et|and|what about|how about|mais|ou|و|وماذا عن|ماذا عن)\s*(?:(?:sur|pour|en|avec|dans|par|de|du|des|les|la|le|celui|ceux|about|on|in|for|with|by|from|عن|في|حول|مع)\b|(?=\W*20\d\d))")
PLURAL = re.compile(r"\b(?:leurs?|ils|elles|eux|chacun|chaque|their|them|they|each|all of them)\b|(?:هم|هن)(?:\W|$)")


# « ce domaine », « هذا المجال » : le sujet de la question précédente ; « ces projets » : sa liste
BACK = re.compile(r"\b(?:ce|se|cet|cette|ces|le meme|la meme|les memes|meme) (?:domaine?|sujet|theme|thematique|technologie|technique|axe|champ|matiere|specialite|filiere|discipline)s?\b|\b(?:ce|se|cet|ces) (?:genre|type)s? (?:de|d) (?:projet|rapport|sujet|travail|travaux|etude|recherche)s?\b|\b(?:sur|dans|a|de) (?:ca|sa|cela)\b(?=\W*$)|\b(?:la )?dessus\b|\b(?:this|that|these|those|the same|same) (?:field|topic|area|domain|subject|theme|technolog(?:y|ie))s?\b|(?<!\w)(?:ب|ل)?(?:هذا|هذه|نفس|ذلك) (?:ال)?(?:مجال|موضوع|ميدان|تقنيه)(?!\w)")
FIELD_OF = re.compile(r"domaine?|genre|type|specialite|filiere|discipline|theme|thematique|field|area|domain|technolog|مجال|ميدان")
THESE = re.compile(rf"\b(?:ces|les memes|these|those|the same|same) (?:\d+ )?{DOCN}\b|(?:هذه|نفس) {AR_DOCS}(?!\w)")
MENTORS = re.compile(r"\bprof(?:esseur)?e?s?\b|\benseignant\w*|\bteachers?\b|\bprofessors?\b|(?:ال)?(?:اساتذه|استاذ)(?!\w)|\bencadr\w*|\bsupervis\w*|\btuteurs?\b|(?:ال)?موطر\w*|(?:ال)?مشرف\w*")
STUDENTS = re.compile(r"\b(?:etudiant|eleve|auteur|officier|stagiaire|student|author|cadet|personne|candidat|chercheur)e?s?\b|\bgens\b|\bpeople\b|\bqui (?:a|ont|on|travaill\w*|fait|font|sont|s |se )|^\W*(?:c est |et )?qui\b(?! est\b)|\b(?:leurs?|les|des|de) noms?\b|\bpar qui\b|\bnames\b|\bby whom\b|\bwho\b|\b(?:the|their) names?\b|(?:ال)?(?:طلبه|طلاب|طالب|تلاميذ|ضباط)(?!\w)|(?:اصحاب|اسماء|من (?:يعمل|عمل|اشتغل|انجز))")
MORE = re.compile(r"^\W*(?:et |and |و ?)?(?:(?:montre|affiche|donne|voir|show|give)[- ]?(?:moi|me)? ?)?(?:la suite|suite|suivants?|les? suivants?|les autres?|le reste|the rest|the others|others|next|more|continue|البقيه|الباقي|المزيد|التالي)(?: (?:projets?|rapports?|etudiants?|noms?|ones|reports?|projects?))?\W*$")


_USUAL = ("domaine", "domaines", "etudiant", "etudiants", "eleves", "encadrant", "encadrants", "encadreurs", "projet", "projets", "rapport", "rapports", "specialite")
_RIGHT = set("domain domine dominer dominent domains project projects eleve report reports encadre encadres encadree encadrer encadreur etudient etudie etudier rapporte rapporter projete projeter".split()) | set(_USUAL)


@lru_cache(maxsize=4096)
def _spell(word: str) -> str:
    """Faute de frappe sur un mot outil : « domene », « etudians », « progets ». Les autres mots ne sont jamais touchés."""
    f = fold(word)
    if not f.isascii() or f in _RIGHT or word[0].isupper():
        return word
    best = max(_USUAL, key=lambda u: SequenceMatcher(None, f, u).ratio())
    return best if f[0] == best[0] and SequenceMatcher(None, f, best).ratio() >= 0.84 else word


def normal(text: str) -> str:
    """Fautes de frappe qui changent le sens : « qu elle sont les … » pour « quelles sont les … »."""
    text = re.sub(r"(?i)(?<!['’])(?<!\bj )(?<!\bn )\b(?:a\.i\.?|ai)(?![\w'’-]|\.\w)", "artificial intelligence" if re.search(r"(?i)\b(?:the|how|which|what|are|is|about|using|projects)\b", text) else "intelligence artificielle", text)
    if len(text.split()) >= 5:                                # « bonjour je cherche des projets sur … » : la politesse n'est pas un sujet
        text = re.sub(r"(?i)^\W*(?:bonjour|bonsoir|salut|slt|bjr|coucou|hello|hi|hey|salam|aslema|merci)\b[\s,!.]*(?=\S+ \S+ \S+)", "", text)
        text = re.sub(r"(?i)^\W*(?:s'il (?:vous|te) pla[iî]t,? |svp |stp )?(?:j[' ]ai besoin (?:de |d')?|je (?:re)?cherche |je (?:veux|voudrais|souhaite|souhaiterais|veut) (?:voir |avoir |trouver )?|j'aimerais (?:voir |avoir |trouver )?)(?=(?:les?|des|un|une|la|tous|projets?|rapports?) )", "donne-moi ", text)
    text = re.sub(r"(?i)\bdom(?:e|ai|ei|é|è|a)n+e?(s?)\b(?<!domain)(?<!domains)", r"domaine\1", text)
    text = re.sub(r"[^\W\d_]{5,}", lambda m: _spell(m[0]), text)
    return re.sub(r"\b[Qq]u[ '’]el+(?:e?s?)(?= (?:est|etait|était)\b)", "quelle", re.sub(r"\b[Qq]u[ '’]el+(?:e?s?)(?= (?:sont|etaient|étaient)\b)", "quelles", text))


SKIP = GENERIC | {fold(w) for w in "qui que quoi quel quelle quels quelles est sont par pour avec dans sur des les une un la le de du et ou technologie technologies capteur capteurs algorithme methode resultat resultats langage modele systeme "
                  "what which who whom how the and for with from by of does did uses used using technology في من على عن مع هو هي ما ماذا كيف التي الذي هل".split()}


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"['’]", " ", fold(text))).strip()


def rank_in(text: str) -> tuple[int | None, str]:
    """(rang cité dans la liste précédente, question sans ce rang)"""
    f = flat(text)
    m = RANK.search(f)
    if not m or (m[3] and len(f.split()) > 6):
        return None, text
    w = m[1] or m[2] or m[3]
    n = _RANK.get(w) or int(re.match(r"\d+", w)[0])
    return n, (f[:m.start()] + " " + f[m.end():]).strip()


def is_followup(text: str) -> bool:
    f = re.sub(r"\s+", " ", fold(text)).strip()
    if LEAD.match(f) or DEICTIC.search(f):
        return True
    named = re.search(r"(?<=\s)[^\W\d_]*[A-ZÀ-Þ]", text)   # « … du Japon ? » se suffit à elle-même
    return len(tokens(text)) <= 2 and not named


def keeps_topic(question: str, text: str, need: float = 0.0) -> bool:
    """`text` parle-t-il encore de ce que demande `question` ? (au moins un mot utile, et la part `need`)"""
    w = set(topic_words(question))
    have = {t[:5] for t in tokens(text)}                  # « sécurité » et « sécurisé » : même racine
    common = {t for t in w if t[:5] in have}
    return not w or (bool(common) and len(common) / len(w) >= need)
