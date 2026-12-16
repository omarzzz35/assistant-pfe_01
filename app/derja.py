"""Derja tunisienne, en lettres latines (« 9adech famma men projet 3la les drones ? ») ou arabes (« قداش فما من مشروع على الدرون؟ »).

Les mots outils de la derja sont remplacés par leurs équivalents français ou arabes standards ; le reste de la question ne change pas.
Des règles suffisent : la réponse garde la même vitesse et les mêmes contrôles que pour une question en français ou en arabe."""
from __future__ import annotations

import re

_DOC = r"(?:projets?|pfes?|pfas?|sfe|rapports?|memoires?|mémoires?|sujets?|th[eè]mes?|travaux|[ée]tudiants?|encadrants?|technologies?|documents?)"

# Mots propres à la derja : un seul suffit pour la reconnaître
_LATIN = [
    (r"[9kqg]a?dd?[ae]+(?:sh|ch|h)(?: (?:fam+a|fem+a|them+a))?(?: (?:men|min|mn))?", " combien de "),
    (r"(?:sh|ch)koun(?:e|ou|hom|houma)?", " qui "),
    (r"(?:sh|ch)n(?:o?u?w+a|oua|eya|iy+a|ia|ouma|owma|uma|houma|houwa|hiya)", " @quoi "),
    (r"(?:fam+a|fem+a|them+ma)(?:(?: ?ch| ?sh| chay))?(?: (?:men|min))?", " @ya "),
    (r"m(?:ta|te|et|at)3(?:a|ou|ha|hom|na)?|ta3", " de "),
    (r"3(?:la|al|lé|le|ala)", " sur "),
    (r"k(?:i|ii)f(?:e|a)(?:ch|sh|h)", " comment "),
    (r"3l(?:e|a)(?:ch|sh)", " pourquoi "),
    (r"w(?:i|ay)n(?:ou|o|hou|i|ha)?", " où se trouve "),
    (r"wa[9qk]t(?:e|a)(?:ch|sh|h)", " quand "),
    (r"(?:war+i|a3ti|3ti|jib|lawe?w?ej)(?:ni|li|lna|na)", " donne-moi "),
    (r"(?:la|5a|kha|lakh|l)(?:kh|5)?[ae]?s+[ae]?s?li|lakh+[ae]s+(?:li)?|la5+[ae]s+(?:li)?", " résume "),
    (r"m[ao]?chrou3|m[ae]?cherou3|mochrou3", " projet "), (r"m[ae]?ch[ae]ri3", " projets "),
    (r"ta[9kq]rir", " rapport "), (r"t[ae]?[9kq]arir", " rapports "),
    (r"t(?:a|o|u|ou)?l+[ae]?ba|t(?:a|e)?l[ae]?m(?:i|e)?(?:dh|th|d)a?", " étudiants "), (r"t(?:a|e)leb", " étudiant "),
    (r"(?:ye|y|i|ya)?(?:kh|5)[ae]?d+[ae]?mou?|(?:ye|y|i)?(?:kh|5)[ae]?dmou|(?:ye|y|i|te|t|e)?(?:kh|5)d[ae]m(?:t|et)?", " @travaille "),
    (r"3(?:a|e)?ml(?:ou|et|o|a)?|3m[ae]l(?:ha|hom|hou)?", " a fait "),
    (r"maw(?:dh|d|th)ou3", " sujet "), (r"maw(?:a|e)(?:dh|d|th)i3", " sujets "),
    (r"(?:t?dh|th|d)a?ka2?(?: el| l| al)? ?(?:i|e)?(?:s|ss)tina3i", " intelligence artificielle "),
    (r"w (?:fi|fel|fil)(?= 20\d\d)", " et en "), (r"w (?:fi|fel|fil)(?= \w)", " et dans "), (r"fi(?= 20\d\d)", " en "), (r"fi(?:hom|ha|h|hem)", " "),
    (r"(?:ye|y|i|ya|te|t|ta)?7k(?:i|iw|iou|aw|a|it)|(?:ye|y|i|te|t)?t?[7h]add?eth(?:ou)?|(?:ye|y|i|te|t)?tkal+[ae]?m(?:ou|et)?", " parle "), (r"(?:ye|y|i|te|t)?7eb(?:ou|bou)?", " veut "),
    (r"(?:ye|y|i|te|t|n|ta)?[nj](?:a|e)?jj?[ae]?m(?:ou|t)? (?:t|y|n)?(?:3|a)(?:a|e)?w(?:e|i)?n(?:i|ni|na)|(?:t|y)?3(?:a|e)?w(?:e|i)?n(?:i|ni|na)", " aide "), (r"mar7(?:a|e)?b(?:a|e|e?k)?|ahla|ya?hla|sbe?7 ?(?:el|e)? ?[5k]h?ir|3(?:a|e)?slem[ae]", " bonjour "),
    (r"cha?7al", " combien de "), (r"a[9k]al(?: wa7ed)?", " le moins de "), (r"sa7a|sa77a|ya?3?tik el? ?sa7a", " merci "), (r"b(?:a|e)sh|bch", " pour "), (r"ma?3r?ou?f", " connu "),
    (r"barcha", " beaucoup "), (r"(?:3|a)(?:s|ss)lema|3aslema", " bonjour "), (r"y?a?3tik (?:e?s+a7+a|e?l? ?3afya)|y3aychek|3aychek", " merci "),
    (r"akth?[ae]r(?: wa7ed)?|aktar(?: wa7ed)?", " le plus de "), (r"a?5ir|ekher", " le plus récent "),
    (r"(?:ye|y|i|te|t)?sta3m(?:e|i)?l(?:ou|ow|et)?", " utilise "), (r"3and(?:ou|ha|hom|na)", " a "), (r"n(?:a|e)l[9qkg]a(?:h|ha)?|n(?:a|e)jem|n7eb(?: na3ref| nchouf)?", " "), (r"(?:y)?encadr(?:a|i|e|ew|aw)", " a encadré "),
]
_FAIBLE = [          # trop courts ou trop courants pour reconnaître la derja à eux seuls
    (r"el+i|li", " qui "), (r"el|il|l", " le "), (r"fi|fel|fil|f", " dans "), (r"men|min|mel|mil", " de "), (r"ala", " sur "), (r"w|wel", " et "), (r"b|bel|bil|bi", " avec "),
    (r"kol|lkol|elkol", " tous "), (r"ma3|m3a", " avec "), (r"mouch|moch|mech", " pas "), (r"ou+ma|homa|houma|houwa|hiya", " "), (r"3am", " année "),
]
_CE = r"(?:h(?:e|a)(?:dh|th|d|dh)(?:a|i|om|ouma|oum|eya|aya)|h(?:e|a)?(?:dh|th)(?:a|i))"
_rx = lambda rows: [(re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.I), v) for p, v in rows]
LATIN, FAIBLE = _rx(_LATIN), _rx(_FAIBLE)
CE = re.compile(rf"(?<!\w){_CE}(?!\w)", re.I)

_W = r"(?<!\w)(?:{})(?!\w)"
ARABE = [(re.compile(_W.format(p)), v) for p, v in (
    (r"(?:[قڨك]د[اّ]+[شه]|قد[اّ]+ش)(?: (?:فما|فمة|فمه|ثمة|ثمه|ثما))?(?: من)?", " كم عدد "),
    (r"شكون(?:هم|هو|ه)?(?: (?:هو|هوما|هم))?", " من "),
    (r"(?:شنو[ةهاى]?|شني[ةهاى]|شنوما|شنوم|آش|أش)(?: (?:هو|هي|هوما|هم|هوة|هية))?", " ما هي "),
    (r"(?:فما|فمة|فمه|ثما)(?:ش)?", " هل يوجد "),
    (r"(?:متاع|متع|تاع|امتاع)(?:و|ها|هم)?", " "),
    (r"(?:ال)?(?:ل)?لي|اللي|إلي|إللي", " الذي "),
    (r"نلقى|نلقاو?|نجم|نحب(?: نعرف| نشوف)?", " "), (r"كيفاش", " كيف "), (r"علاش", " لماذا "), (r"وين(?:و|ها|هو|هي)?", " أين يوجد "), (r"وقتاش|وقتاه", " متى "),
    (r"(?:ور[يّ]+ني|جيب ?لي|لو[ّ]?ج ?لي|هات)", " اعرض "), (r"(?:عطيني|اعطيني)", " اعطني "),
    (r"(?:لخص|لخّص) ?لي", " لخص "), (r"(?:ي|ت)?خدم(?:و|وا|ت)?|يخدمو[اه]?", " يعمل "), (r"(?:عملو|عملوه|عملها|عملو[اه])", " أنجز "),
    (r"عند(?:و|ها|هم)", " "), (r"برشا|برشة|برشه", " كثير "), (r"عسلامة|عسلامه|أهلا|اهلا", " مرحبا "), (r"يعيشك|يعطيك الصحة|يعطيك الصحه", " شكرا "),
    (r"(?:هاذا|هاذي|هذوما|هاذوما|هالـ?)", " هذا "), (r"الكل", " "),
)]
FORT_AR = re.compile(_W.format(r"(?:[قڨك]د[اّ]+[شه]|شكون\w*|شنو[ةهاى]?|شني[ةهاى]|شنوما|متاع\w*|امتاع|كيفاش|علاش|وقتاش|وين(?:و|ها|هو|هي)?|ور[يّ]+ني|جيب ?لي|لو[ّ]?ج ?لي|(?:لخص|لخّص) ?لي|(?:ي|ت)?خدم(?:و|وا)|يخدم|برش[اةه]|فم[اةه]ش?|عسلام[ةه]|يعيشك|يعطيك الصح[ةه]|اللي|هاذا|هاذي|هذوما|هاذوما)"))


# mot écrit avec des chiffres (« yet7asen ») qu'aucune règle ne connaît : de la derja, et jamais un sujet à chercher
INCONNU = re.compile(r"(?<![\w-])(?=[a-z]*[3579][a-z]|[a-z]+[3579](?![\w-]))(?:[a-z]{2,}[3579][a-z]+[3579]?[a-z]*|[a-z]?[379][a-z]{2,}[3579]?[a-z]*)(?![\w-])")


def est_derja(text: str) -> bool:
    return bool(FORT_AR.search(text)) or any(rx.search(text) for rx, _ in LATIN) or bool(INCONNU.search(text))


def traduire(text: str) -> str:
    """Question en derja réécrite avec les mots outils du français (lettres latines) ou de l'arabe standard (lettres arabes) ; toute autre question est rendue telle quelle."""
    if not est_derja(text):
        return text
    if FORT_AR.search(text):
        out = re.sub(r"[ً-ْ]", "", text) if re.search(r"[ً-ْ]", text) else text
        for rx, v in ARABE:
            out = rx.sub(v, out)
        out = re.sub(r"(?<!\w)(ال\w+)\s+هذا(?!\w)", r"هذا \1", out)                       # « المجال هذا »
        out = re.sub(r"^\W*من\s+(?:الذي\s+)?(?:يعمل|أنجز|عمل)\s+(?:حول|على|في)\s+(?!هذا)", "ما هي المشاريع حول ", out)        # « شكون يخدم على الدرون »
        out = re.sub(r"(من)\s+الذي\s+(?=يعمل|أنجز)", r"\1 ", out)
        out = re.sub(r"ما هي\s+(?=هذا)", "ما هو ", out)
        out = re.sub(r"((?:ال)?(?:مشروع|مشاريع|بحوث|تقارير|تقرير)|يعمل)\s+(?:الذي\s+)?على(?=\s)", r"\1 حول", out)
        return re.sub(r"\s+([؟?.,])", r"\1", re.sub(r"\s+", " ", out)).strip()
    out = text
    for rx, v in (*LATIN, (CE, " @ce "), *FAIBLE):
        out = rx.sub(v, out)
    out = re.sub(r"\s+", " ", out).strip()
    out = re.sub(r"(?i)\b(?:les |le |la |l')?((?!dans|avec|pour|travail)[\wéèê]{4,}) @ce(?= |\W|$)", r"ce \1", out)       # « el domaine hedha »
    out = re.sub(r"(?i)@ce (?:les |le |la |l')?(?:les )?", "ce ", out)
    out = re.sub(r"(?i)\bce ((?:projets|rapports|sujets|[ée]tudiants|encadrants)\b)", r"ces \1", out)
    out = re.sub(rf"(?i)@quoi (?:sont )?(?:les |le |la |l')*(?=(?:{_DOC}|[\w-]{{4,}}s)\b)", "quels sont les ", out)
    out = re.sub(r"(?i)@quoi (?=ce |ces )", "quel est ", out)
    out = re.sub(r"(?i)@quoi (?=(?:les? |la |l')*(?:titre|sujet|but|objectif|r[ée]sultat|m[ée]thode|solution|probl[eè]me|diff[ée]rence|conclusion)\w*)", "quel est ", out)
    out = out.replace("@quoi", "qu'est-ce que").replace("@ya", "y a-t-il")
    out = re.sub(r"(?i)\bqui (?:qui )?@travaille", "qui a travaillé", out).replace("@travaille", "travaille")
    out = re.sub(r"(?i)\bcombien de (?:@ya |y a-t-il |de |les |d')*(?:de )?", "combien de ", out)
    out = re.sub(r"(?i)\b(de|sur|dans|avec|que|résume|et) le (le|la|les|l')\b", r"\1 \2", out)
    out = re.sub(r"(?i)\b(les?|de|sur|qui|et) \1\b", r"\1", out)
    out = INCONNU.sub(" ", out)
    out = re.sub(r"\s+([?.,])", r"\1", re.sub(r"\s+", " ", out)).strip()
    return out
