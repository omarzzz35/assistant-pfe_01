"""Au-delà des questions : tester une idée de sujet, comparer deux rapports, dégager les tendances du corpus.

Aucun modèle de rédaction ici : tout est calculé ou cité mot à mot, donc rapide et vérifiable."""
from __future__ import annotations

import re
from collections import Counter

import numpy as np

from . import intents as I
from .metadata import SPECIALITES
from .search import DULL, _same_person, _surface
from .text import fold, sentences, shorten, tokens

T = {
    "fr": {"idea_empty": "Décrivez votre idée en une phrase, par exemple : « Mon idée : un drone qui détecte les feux de forêt par caméra thermique ».",
           "done": "**Sujet déjà bien couvert.** Des rapports du corpus traitent presque la même chose :", "near": "**Sujet voisin de travaux existants.** Voici les plus proches :",
           "free": "**Je ne trouve aucun rapport vraiment proche dans ce corpus.** Les moins éloignés :", "scope": "Cet avis porte sur les rapports de ce corpus seulement, pas sur ce qui existe ailleurs.",
           "new": "**Ce qui distingue votre idée** (absent de ces rapports) : {x}.", "w0": "« {w} » (aucun rapport du corpus)", "w": "« {w} » ({n} ailleurs dans le corpus)",
           "none": "**Attention** : le rapport [{k}] contient déjà tous les termes de votre idée. Cherchez un autre angle, un autre terrain ou une autre méthode.",
           "mix": "**Votre angle** : chaque terme existe déjà séparément, mais aucun de ces rapports ne les réunit tous. Il manque au plus proche [{k}] : {x}.",
           "open": "**Pistes laissées ouvertes par leurs auteurs** :", "who": "**Encadrants qui connaissent le sujet** : {x}.", "common": "points communs : {x}", "by": "par",
           "which": "Quels rapports dois-je comparer ? Donnez deux auteurs, deux cotes, ou « le premier et le deuxième » après une liste.", "cmp": "**Comparaison de deux rapports**",
           "goal": "Objectif", "tech": "Propre à ce rapport", "sup": "Encadrement", "spec": "Spécialité", "both": "**En commun** : {x}.", "nothing": "peu de termes en commun", "prox": "proximité sémantique {x} %", "samesup": "même encadrement ({x})", "pages": "{n} pages"},
    "en": {"idea_empty": "Describe your idea in one sentence, for example: “My idea: a drone that detects forest fires with a thermal camera”.",
           "done": "**This topic is already well covered.** Some reports in the corpus address almost the same thing:", "near": "**Related to existing work.** Closest reports:",
           "free": "**I find no really close report in this corpus.** The least distant ones:", "scope": "This opinion covers the reports in this corpus only, not what exists elsewhere.",
           "new": "**What sets your idea apart** (absent from these reports): {x}.", "w0": "“{w}” (no report in the corpus)", "w": "“{w}” ({n} elsewhere in the corpus)",
           "none": "**Careful**: report [{k}] already contains every term of your idea. Look for another angle, field or method.",
           "mix": "**Your angle**: each term already exists separately, but none of these reports combines them all. The closest one [{k}] lacks: {x}.",
           "open": "**Directions left open by their authors**:", "who": "**Supervisors who know the subject**: {x}.", "common": "in common: {x}", "by": "by",
           "which": "Which reports should I compare? Give two authors, two call numbers, or “the first and the second” after a list.", "cmp": "**Comparison of two reports**",
           "goal": "Objective", "tech": "Specific to this report", "sup": "Supervision", "spec": "Specialty", "both": "**In common**: {x}.", "nothing": "few shared terms", "prox": "semantic proximity {x}%", "samesup": "same supervision ({x})", "pages": "{n} pages"},
    "ar": {"idea_empty": "صف فكرتك في جملة واحدة، مثلا: «فكرتي: طائرة مسيرة تكشف حرائق الغابات بكاميرا حرارية».",
           "done": "**هذا الموضوع سبق تناوله.** توجد تقارير تعالج موضوعا قريبا جدا:", "near": "**موضوع قريب من أعمال موجودة.** أقرب التقارير:",
           "free": "**لا أجد تقريرا قريبا فعلا في هذه المدونة.** الأقل بعدا:", "scope": "هذا الرأي يخص تقارير هذه المدونة فقط.",
           "new": "**ما يميز فكرتك** (غير موجود في هذه التقارير): {x}.", "w0": "«{w}» (لا يوجد في أي تقرير)", "w": "«{w}» ({n} في بقية المدونة)",
           "none": "**انتباه**: التقرير [{k}] يحتوي كل كلمات فكرتك. ابحث عن زاوية أخرى.",
           "mix": "**زاويتك**: كل كلمة موجودة على حدة، لكن لا يجمعها أي من هذه التقارير. ينقص الأقرب [{k}]: {x}.",
           "open": "**آفاق تركها أصحاب التقارير مفتوحة**:", "who": "**مؤطرون يعرفون الموضوع**: {x}.", "common": "نقاط مشتركة: {x}", "by": "إعداد",
           "which": "أي تقريرين أقارن؟ اذكر صاحبيهما أو رمزيهما، أو «الأول والثاني» بعد قائمة.", "cmp": "**مقارنة بين تقريرين**",
           "goal": "الهدف", "tech": "خاص بهذا التقرير", "sup": "التأطير", "spec": "الاختصاص", "both": "**مشترك**: {x}.", "nothing": "كلمات مشتركة قليلة", "prox": "القرب الدلالي {x}%", "samesup": "نفس التأطير ({x})", "pages": "{n} صفحة"},
}
JAUGE = {'fr': ('Rapports les plus proches', 'peu original', 'assez original', 'original'), 'en': ('Closest reports', 'low novelty', 'fairly novel', 'novel'), 'ar': ('أقرب التقارير', 'أصالة ضعيفة', 'أصالة متوسطة', 'أصالة عالية')}
OPEN = re.compile(r"\b(perspectives|comme perspective|a l'avenir|travaux futurs|futurs? travaux|ameliorations? (?:futures?|possibles?)|pourr(?:ait|aient|ions) (?:etre|egalement|aussi|envisager|ajouter|integrer)|il serait (?:interessant|souhaitable|possible|judicieux)|envisage\w* (?:de|d')"
                  r"|future (?:work|improvements?|research|directions?)|could be (?:extended|improved|added)|in the future|as future)\b|(?:افاق|مستقبلا|في المستقبل|نوصي|نقترح)")
HOLLOW = re.compile(r"prometteu|nombreuses perspectives|perspectives? (?:d'innovation|critique|multiples)|multiples perspectives|sont multiples|ambitionne|ouvr\w+ la voie|promising")          # phrases sans piste concrète
GOAL = re.compile(r"\b(objectif|but|vise\w*|consiste\w*|propos(?:e|ons|er)|aims?|goal|objective|purpose|presents?|concevoir|developper|developpement|conception)\b|(?:يهدف|تهدف|هدف|الغرض|تتناول|يتناول)")
LEAD = re.compile(r"^.{0,70}?\b(?:idee|idea|sujet|theme|topic|projet)\b[^:]{0,70}:\s*(.{8,})$|^.{0,40}?(?:فكرتي|فكرة|موضوع)[^:]{0,30}:\s*(.{8,})$", re.I)
VAGUE = DULL | set(tokens("idee idea sujet theme projet systeme system base basee utilisant utiliser deja traite traitee fait faite realise original originale nouveau nouvelle new already done covered faire etude application solution "
                          "developper developpement conception realisation mise oeuvre permettre permettant capable intelligent intelligente smart using based design فكرتي فكرة مشروع نظام"))


# thèmes suivis d'une promotion à l'autre, dans les trois langues
THEMES = [(n, re.compile(p)) for n, p in (
    ("Intelligence artificielle", r"intelligence artificielle|artificial intelligence|machine learning|deep learning|apprentissage (?:automatique|profond)|\byolo|\bcnn\b|\bllm\b|reseaux? de neurones|\bai[- ](?:based|powered|techniques?)|vision par ordinateur|computer vision|ا?ل?ذكاء (?:ال)?ا? ?صطناعي"),
    ("Drones", r"\bdrones?\b|\buavs?\b|quadri?copt|طاير(?:ه|ات) (?:ال)?(?:مسيره|بدون طيار|دون طيار)|المسيرات|درون"),
    ("Robotique et automatisation", r"\brobot|\bros2?\b|bras manipulateur|tourelle|\bturret|\barduino|automate programmable|automatisation|wheelchair|روبوت"),
    ("Cybersécurité", r"cyber|intrusion|malware|pentest|\bsiem\b|\bsoc\b|\b[hn]?ids\b|\bips\b|signature electronique|سيبران|السيبر|الجرائم الا?لكترونيه"),
    ("Objets connectés (IoT)", r"\biot\b|internet (?:des objets|of things)|\blora\b|\bmqtt\b|esp32|raspberry|systemes? embarques?|embedded|انترنت الاشياء"),
    ("Applications et systèmes d'information", r"application (?:web|mobile)|web application|plateforme (?:web|mobile|smart|de|pour|dediee|numerique)|systeme d'information|informatise|microservice|\berp\b|digitalisation|numerisation|base de donnees|gestion des rendez|رقمنه|منظومه معلوماتيه"),
    ("Réseaux et télécommunications", r"\b[456]g\b|\bsdr\b|antenne|antenna|\bradio\b|sd-wan|\bsdn\b|telecommunic|reseaux? (?:mobile|informatique|sans fil|lte)|transmission|\bradar\b|اتصالات|رادار"),
    ("Balistique et protection", r"balisti|blindage|explosi|onde de choc|\bblast\b|percuteur|projectile|قذايف|متفجرات"),
    ("Armes, munitions et missiles", r"missile|\bcanons?\b|munition|propergol|\bpoudres?\b|roquette|\bbombes?\b|\barmes?\b|\bweapons?\b|\bchars?\b|blindes?\b|صواريخ|مدفع|دبابات|مدرعات|اسلحه|الذخير"),
    ("Béton et structures", r"\bbeton|concrete|poutre|poteaux|\bdalles?\b|hangar|charpente|dimensionnement d'un (?:pont|batiment|ouvrage)|eurocode|sismique|seismic|\bflambage|خرسان"),
    ("Mortiers, briques et matériaux de construction", r"\bciment|\bmortiers?\b|\bbriques?\b|\bbricks?\b|\bpaves?\b|phosphogypse|phosphogypsum|geopolymere|\bplatre|\bargile|enduit"),
    ("Composites, textiles et matériaux avancés", r"composite|\bfibres?\b|\bfibers?\b|textile|\bfgm\b|alliage|polymere|impression 3 ?d|fabrication additive|soudage|flexoelectri"),
    ("Déchets, recyclage et environnement", r"dechets?|\bwaste|recycl|\benvironnement(?:al|aux|ale)?\b|ecologi|pollution|developpement durable|sustainab|empreinte|النفايات|البييه|البييي|التنميه المستدامه"),
    ("Énergie", r"photovolta|solaire|\bsolar\b|energ(?:ie|y|eti)|eolien|batterie|micro-?grid|micro-?reseau|houlo|biodiesel|pyrolyse|onduleur|hydrogene|الطاقه"),
    ("Mécanique, thermique et simulation numérique", r"elements finis|finite element|ls-?dyna|\babaqus|\bansys|\bcfd\b|thermomecani|thermique|moteur|aerodynami|helice|vibration|neutroni"),
    ("Santé et psychologie", r"\bsante\b|medical|medecine|patient|hopital|biometri|biomecani|psycholog|\bstress|\bemotions?\b|burn-?out|النفسي|الصحه|الصحي"),
    ("Droit pénal et justice", r"penal|\bjustice\b|crimin|\bdelits?\b|القضاء|الجزاييه?|الجريمه|جرايم|الجنايي"),
    ("Droit international et relations internationales", r"droits? international|international law|humanitaire|diplomat|cooperation internationale|nations unies|القانون الدولي|الدوليه|الدولي|الدبلوماسي|النزاعات"),
    ("Droit, libertés et administration", r"\bdroits?\b(?! international)|juridi|constitution|libertes?\b|donnees personnelles|marches? publics?|الدستور|الحريات|المعطيات الشخصيه|الاداري|قانوني"),
    ("Gestion, finance et ressources humaines", r"ressources humaines|management|\baudit|\bgouvernance|financ|comptab|\bmarketing|entreprises?\b|performance organisation|qualite\b.{0,30}\biso|\brse\b|الموارد البشريه|التصرف|الحوكمه"),
    ("Logistique et maintenance", r"logisti|maintenance|approvisionn|\bgmao\b|parc auto|supply chain|لوجست|الصيانه"),
    ("Formation et simulation", r"simulateur|realite (?:virtuelle|augmentee|etendue)|virtual reality|pedagog|entrainement|formation (?:militaire|des)|e-learning|تدريب|التكوين"),
    ("Leadership et vie militaire", r"leadership|commandement|\bmoral\b|discipline|cohesion|motivation|communication interne|القياده|الانضباط|العقوبات"),
    ("Stratégie, opérations et renseignement", r"strategi|geopoliti|guerre|\bwarfare|renseignement|intelligence economique|operations? (?:militaires?|de paix|en faveur)|\botan\b|\bnato\b|الاستراتيجي|الحرب|الاستعلام|الاستخبار|الامن القومي|القتال|المعركه"),
    ("Histoire et patrimoine militaires", r"\bhistoi|patrimoine|archeolog|\bmusee|antiquite|تاريخ|المقاومه|الاثار|العثمان"),
    ("Frontières, migration et terrorisme", r"frontier|terroris|\bborders?\b|migration|contrebande|stupefiant|drogue|الحدود|الا?رهاب|التهريب|الهجره|المخدرات"),
    ("Sécurité civile et catastrophes", r"catastrophe|incendie|forest fire|feux? de foret|inondation|secours|protection civile|\bcovid|crise sanitaire|الكوارث|الحرايق|الحمايه المدنيه|كورونا"),
)]


_VAGUE = set("iii vii viii iso onu otan pdf covid-19 covid pme rh sarl ansi astm din kpa mpa usa deuxieme forces nations unies".split())


def _tech(d: dict) -> list[str]:
    """Technologies citées par la fiche : mots-clés, sigles, noms comme ESP32 ou YOLOv8."""
    found = list(d["mots_cles"]) + re.findall(r"\b(?:[A-Z][a-z]+[A-Z]\w*|[A-Z]{2,}[\w\-]*|[A-Z]\w*\d\w*)\b", d["titre"] + " " + d["resume"] if not d["titre"].isupper() else d["resume"])
    out, seen = [], set()
    for w in found:
        k = fold(w)
        if 2 < len(k) < 40 and k not in seen and set(tokens(w)) - DULL and not re.fullmatch(r"(pf[ea]|sfe|rapport|fig\w*|tab\w*)", k):
            seen.add(k)
            out.append(w)
    return out


class Extras:
    """Fonctions ajoutées à l'assistant (voir `answer.Assistant`)."""

    def _quote(self, text: str, n: int = 36) -> str:
        return shorten(text.strip(" -•–—.;:"), n)

    def _openings(self, doc: int) -> tuple[int, str, str] | None:
        """Phrase de conclusion où l'auteur dit ce qui reste à faire : (page, phrase, section)."""
        best = None
        for c in self.store.doc_chunks(doc):
            if c["kind"] != "conclusion" and "perspective" not in fold(c["section"]):
                continue
            for page, seg in c["segments"]:
                for s in sentences(seg):
                    n = len(s.split())
                    hit = len(OPEN.findall(fold(s)))
                    if not hit or not 12 <= n <= 60 or HOLLOW.search(fold(s)) or re.search(r"https?:|www\.|©|\.{4}|\(\d{4}\)", s):
                        continue
                    score = hit + (12 <= n <= 36) + ("perspective" in fold(c["section"]))
                    if best is None or score > best[0]:
                        best = (score, page, s, c["section"])
        return best[1:] if best else None

    def _goal(self, d: dict) -> str:
        said = [s for s in sentences(d["resume"]) if 7 <= len(s.split()) <= 60]
        return next((s for s in said if GOAL.search(fold(s))), said[0] if said else "")

    @staticmethod
    def _originalite(cos: float, best: float) -> int:
        """0 : un rapport traite déjà ce sujet ; 100 : rien d'approchant. Sens général (vecteurs) et accord précis (reranker) comptent."""
        close = min(1.0, max(0.0, (cos - 0.45) / 0.45))
        return round(100 * (1 - min(1.0, 0.65 * close + 0.35 * best)))

    # --- tester une idée de sujet ---
    def _idea(self, q: str, lang: str, pool, out: dict):
        x = T[lang]
        m = LEAD.match(q)
        idea = next((g for g in m.groups() if g), "") if m else I.topic_text(q)
        words = [w for w in dict.fromkeys(tokens(idea)) if w not in VAGUE and w not in I.GENERIC]
        if not words:
            yield from self._say(x["idea_empty"], out, "idee"); return
        yield {"type": "status", "text": "recherche"}
        docs = self.store.docs
        rows = self.search.cards(idea, pool)
        near = [r for r in rows if not r[2] or r[1] >= 0.02][:5] or rows[:3]
        if not near:
            yield from self._say(x["idea_empty"], out, "idee"); return
        best = max(r[1] for r in near) if near[0][2] else 0
        cos = max(r[3] for r in near)
        level = "done" if cos >= 0.86 and best >= 0.6 or best >= 0.93 else "near" if best >= 0.25 or cos >= 0.66 else "free"
        ids = [r[0] for r in near][: 5 if level != "free" else 3]
        cards = self.search._card_words()[0]
        lines, sources = [x[level]], []
        for k, i in enumerate(ids, 1):
            d = docs[i]
            shared = _surface([w for w in words if w in cards[i]], d)[:5]
            why = f" : {x['common'].format(x=', '.join(shared))}" if shared else ""
            lines.append(f"- **{d['titre']}**, {x['by']} {', '.join(d['auteurs']) or '?'} ({d['type']}, {d['annee'] or '?'}){why} [{k}]")
            sources.append(self._card_source(i))
        # mots de l'idée absents du texte entier de ces rapports, pas seulement de leur fiche
        surface = {}
        for w in re.findall(r"[\w\-]{2,}", idea):
            for s in tokens(w):
                surface.setdefault(s, w)
        fresh, lacks = [], {i: [] for i in ids}
        for w in words:
            where = self.store.docs_with(w)
            for i in ids:
                if i not in where:
                    lacks[i].append(surface.get(w, w))
            if not where & set(ids):
                fresh.append(x["w0"].format(w=surface.get(w, w)) if not where else x["w"].format(w=surface.get(w, w), n=len(where)))
        full = min(ids, key=lambda i: len(lacks[i]))
        sure = x["none"].format(k=ids.index(full) + 1) if not lacks[full] else x["mix"].format(k=ids.index(full) + 1, x=", ".join(lacks[full]))
        lines += ["", x["new"].format(x=", ".join(fresh[:6])) if fresh else sure]
        ways = []
        for k, i in enumerate(ids, 1):
            got = self._openings(i)
            if got and len(ways) < 3:
                sources.append(self.source(i, got[0], got[1], got[2]))
                ways.append(f"- « {self._quote(got[1])} » [{len(sources)}]")
        if ways:
            lines += ["", x["open"], *ways]
        who: list[str] = []
        for i in ids[: 5 if level != "free" else 0]:
            for p in docs[i]["encadrants"]:
                if not any(_same_person(p, o) for o in who):
                    who.append(p)
        if who:
            lines += ["", x["who"].format(x=", ".join(who[:5]))]
        lines += ["", x["scope"]]
        score = self._originalite(cos, best)
        near_p = {r[0]: 100 - self._originalite(r[3], r[1] if r[2] else 0) for r in rows}
        if not lacks[full] and near_p.get(full, 0) >= 40:             # un rapport proche contient déjà chaque terme de l'idée
            score = min(score, 30)
            near_p[full] = max(near_p[full], 100 - score)
        name = "bas" if score < 35 else "moyen" if score < 65 else "haut"
        g = JAUGE[lang]
        out["schema"] = {"genre": "jauge", "score": score, "niveau": name, "legende": g[("bas", "moyen", "haut").index(name) + 1], "titre": g[0],
                         "proches": [{"n": k, "titre": shorten(docs[i]["titre"], 12), "p": near_p[i]} for k, i in enumerate(ids, 1)]}
        out["focus"] = out["ensemble"] = ids
        out["topic"] = " ".join(surface.get(w, w) for w in words)
        yield from self._say("\n".join(lines), out, "idee", sources=sources)

    # --- comparer deux rapports ---
    def _pair(self, q: str, sess, pool) -> list[int]:
        docs = self.store.docs
        cotes = [c for c in re.findall(r"\b[A-Z]{2,3}-\d{4}-\d{3,4}\b", q.upper())]
        got = [next((i for i, d in docs.items() if d["cote"] == c), None) for c in cotes]
        if len([g for g in got if g]) >= 2:
            return list(dict.fromkeys(g for g in got if g))[:2]
        ranks, rest = [], q
        while sess.liste and len(ranks) < 2:
            n, cut = I.rank_in(rest)
            if n is None or cut == rest:
                break
            if -1 <= n <= len(sess.liste) and n:
                ranks.append(sess.liste[n - 1 if n > 0 else -1])
            rest = cut
        if len(dict.fromkeys(ranks)) == 2:
            return ranks
        body = re.sub(r"(?i)\b(compare[rz]?|comparaison|comparison|diff[ée]rences?|between|entre|quelles?|sont|est|les|la|le|the|what|is|are|qu'est-ce qui|distingue|قارن|مقارنة|الفرق|بين)\b", " ", q)
        for sep in (r"\bversus\b|\bvs\.?\b", r"\s(?:et|and|avec|with)\s+(?=(?:celui|celle|le|la|du|de|that|the|pfe|projet)\b)", r"\s(?:et|and|avec|with)\s", r"\sو\s?"):
            for m in re.finditer(sep, body, re.I):
                sides = [self._one(s, pool) for s in (body[:m.start()], body[m.end():])]
                if all(sides) and sides[0] != sides[1]:
                    return sides
        if len(sess.focus) >= 2 and re.search(r"\b(ces|les|leurs?|eux|deux|these|them|two|both)\b|هما|هذين", fold(q)):
            return sess.focus[:2]
        return []

    def _one(self, text: str, pool) -> int | None:
        a, _, names = self.search.people(text)
        if len(a) == 1:
            return next(iter(a))
        words = I.topic_words(text, names)
        if a and names:                                  # plusieurs rapports du même auteur : celui dont on donne le sujet, sinon le plus récent
            rows = self.search.cards(I.topic_text(text, names), a) if words else []
            return rows[0][0] if rows else max(a, key=lambda i: self.store.docs[i]["annee"])
        if words:
            rows = self.search.cards(I.topic_text(text, names), pool)
            if rows and self._titled(text, rows[0][0], names):
                return rows[0][0]
        return None

    def _compare(self, q: str, lang: str, sess, pool, out: dict):
        x = T[lang]
        pair = self._pair(q, sess, pool)
        if len(pair) < 2:
            yield from self._say(x["which"], out, "precision", True); return
        docs, (a, b) = self.store.docs, pair
        cards, core, df = self.search._card_words()
        tech = {i: _tech(docs[i]) for i in pair}
        lines, sources = [x["cmp"]], []
        for k, (i, other) in enumerate(((a, b), (b, a)), 1):
            d = docs[i]
            sources.append(self._card_source(i))
            only = [w for w in tech[i] if not set(tokens(w)) & cards[other]][:7]
            lines += ["", f"**{k}. {d['titre']}** · {', '.join(d['auteurs']) or '?'} · {d['type']} {d['annee']} · {x['pages'].format(n=d['pages'])} [{k}]"]
            goal = self._goal(d)
            if goal:
                lines.append(f"- {x['goal']} : « {self._quote(goal)} » [{k + 2}]")
            if only:
                lines.append(f"- {x['tech']} : {', '.join(only)}")
            lines.append(f"- {x['spec']} : {SPECIALITES[d['specialite']]}")
            if d["encadrants"]:
                lines.append(f"- {x['sup']} : {', '.join(d['encadrants'])}")
        goals = [self._goal(docs[i]) for i in pair]
        if goals[0] and goals[1]:
            sources += [self.source(i, docs[i]["resume_page"] or 1, g, "Résumé") for i, g in zip(pair, goals)]
        else:                                            # renumérote quand un seul résumé est lisible
            n = 3
            for k, g in enumerate(goals):
                if g:
                    sources.append(self.source(pair[k], docs[pair[k]]["resume_page"] or 1, g, "Résumé"))
                    lines = [s.replace(f"[{k + 3}]", f"[{n}]") if s.startswith(f"- {x['goal']}") else s for s in lines]
        shared = sorted((t for t in cards[a] & cards[b] if len(t) > 2 and t not in VAGUE and not t.isdigit() and (t in core[a] or t in core[b]) and df[t] <= len(cards) * 0.2), key=lambda t: (-((t in core[a]) + (t in core[b])), df[t]))
        both = [", ".join(_surface(shared, docs[a])[:7]) or x["nothing"]]
        mentors = [p for p in docs[a]["encadrants"] if any(_same_person(p, o) for o in docs[b]["encadrants"])]
        if mentors:
            both.append(x["samesup"].format(x=", ".join(mentors)))
        va, vb = (self._card_vec(i) for i in pair)
        if va is not None and vb is not None:
            both.append(x["prox"].format(x=round(100 * float(va @ vb))))
        lines += ["", x["both"].format(x=" ; ".join(both))]
        out["focus"] = out["ensemble"] = list(pair)
        yield from self._say("\n".join(lines), out, "comparaison", sources=sources)

    def _card_vec(self, doc: int) -> np.ndarray | None:
        st = self.store
        at = np.flatnonzero((st.doc_of == doc) & (st.kinds == "fiche"))
        return st.vecs[at[0]] if len(at) and st.vecs[at[0]].any() else None

    # --- tendances ---
    def _themes(self) -> dict[str, tuple[set[int], set[int]]]:
        """Rapports de chaque thème : ceux dont le titre le porte, et ceux dont la fiche en parle."""
        plain = self.search.plain()
        return self.search.cached("themes", lambda: {n: ({i for i, v in plain.items() if rx.search(v[0])}, {i for i, v in plain.items() if rx.search(v[1])}) for n, rx in THEMES})

    def ranking(self, kind: str, ids: set[int]) -> list[tuple[str, list[int]]]:
        """Encadrants, thèmes, spécialités, promotions ou termes techniques, du plus au moins représenté, avec leurs rapports."""
        docs = [self.store.docs[i] for i in sorted(ids, key=lambda i: (-int(self.store.docs[i]["annee"][:4] or 0), i))]
        rows: dict[str, list[int]] = {}
        if kind == "themes":
            for name, (titled, every) in self._themes().items():
                rows[name] = sorted((d["id"] for d in docs if d["id"] in every), key=lambda i: i not in titled)      # l'exemple cité porte le thème dans son titre
        elif kind == "encadrants":
            count = Counter(p for d in docs for p in set(d["encadrants"]))
            main: dict[str, str] = {}
            for p, _ in count.most_common():
                main[p] = next((m for m in rows if _same_person(m, p)), p)
                rows.setdefault(main[p], [])
            for d in docs:
                for m in {main[p] for p in d["encadrants"]}:
                    rows[m].append(d["id"])
        else:
            label: dict[str, str] = {}
            for d in docs:
                for v in {"specialites": [SPECIALITES.get(d["specialite"], "")], "annees": [d["annee"]], "langues": [{"fr": "Français", "en": "Anglais", "ar": "Arabe"}.get(d["langue"], "")], "mots": [w for w in _tech(d) if fold(w) not in _VAGUE]}[kind]:
                    if v:
                        k = label.setdefault(fold(v), v)
                        if d["id"] not in rows.setdefault(k, []):
                            rows[k].append(d["id"])
        return sorted(((k, v) for k, v in rows.items() if v), key=lambda r: -len(r[1]))

    def trends(self) -> dict:
        return self.search.cached("trends", self._tendances)

    def _tendances(self) -> dict:
        docs = list(self.store.docs.values())
        years = Counter(d["annee"] for d in docs if d["annee"])
        solid = [y for y in sorted(years) if years[y] >= 40]          # une promotion de quelques rapports ne dit rien d'une tendance
        themes = []
        for name, (_, every) in self._themes().items():
            hit = Counter(self.store.docs[i]["annee"] for i in every)
            part = [round(100 * hit[y] / years[y], 1) for y in solid]
            if sum(hit.values()) >= 5:
                themes.append({"nom": name, "total": sum(hit.values()), "parts": part, "ecart": round(part[-1] - part[0], 1) if len(part) > 1 else 0})
        mentors: list[list] = []
        for p, n in Counter(p for d in docs for p in set(d["encadrants"])).most_common():
            same = next((m for m in mentors if _same_person(m[0], p)), None)
            if same:
                same[1] += n
            else:
                mentors.append([p, n])
        return {"annees": [[y, years[y]] for y in sorted(years)], "promotions": solid, "themes": sorted(themes, key=lambda x: -x["total"])[:12],
                "specialites": [[SPECIALITES[s], n] for s, n in Counter(d["specialite"] for d in docs if d["specialite"]).most_common()],
                "encadrants": sorted(mentors, key=lambda m: -m[1])[:10]}
