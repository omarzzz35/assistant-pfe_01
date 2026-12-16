"""Réponses dessinées : feuille de route d'un rapport, carte d'un sujet, graphiques, réseau des personnes, questions de jury.

Ici on ne calcule que des données (étapes, branches, comptes), toujours reliées à un rapport et à une page ; le navigateur dessine."""
from __future__ import annotations

import re
import time
from collections import Counter, defaultdict

from . import config as C
from . import intents as I
from . import sujets as S
from .chunking import best_window
from .clients import ServiceError, chat, chat_stream
from .metadata import SPECIALITES
from .search import _same_person
from .text import fold, shorten, tokens
from .verify import Verifier

_ART = r"(?:(?:une?|la|le|les|des|du|l'|d'|a|the|en|comme|petite?|belle?|grande?|simple)\s*)*"
_NOMS = (r"cartes? (?:explicati\w+|mentales?|conceptuelles?|heuristiques?)|cartes?(?= (?:des?|du|sur|d'|de l'|3la)\b| ?$)|(?:road ?-?map|feuille de route|parcours|chronologie|etapes)\b|mind ?-?map\b|map(?= (?:of|about|on)\b)|schemas?\b|diagramm?es?\b|diagrams?\b"
         r"|graphe?s?\b|graphi(?:que|c)s?\b|courbes?\b|histogrammes?\b|camemberts?\b|infographi\w+|charts?\b|plots?\b|organigrammes?\b"
         r"|خريطه(?: (?:طريق|ذهنيه|مفاهيم))?|خارطه(?: طريق)?|(?:ال)?رسم بياني|رسما بيانيا|مخططا?(?!\w)|مراحل")
_VERBE = (r"\b(?:fai[ts]?|faire|donne[rz]?|dessine[rz]?|montre[rz]?|gener\w+|cree[rz]?|trace[rz]?|affiche[rz]?|represente[rz]?|construi\w+|prepare[rz]?|veux|voudrais|aimerais|peux|pouvez|propose[rz]?|presente[rz]?|explique[rz]?|pose[rz]?"
          r"|draw|show|make|create|generate|give|build|want|display|present|a3mel\w*|3mel\w*|a3tini\w*|warini\w*|n7eb\w*|7ot\w*)\b|(?<!\w)(?:ارسم|اعطني|اعطيني|انجز|اريد|انشي|قدم|ضع|اعرض|اصنع)(?!\w)")
DESSIN = (re.compile(rf"^\W*(?:(?:et|mais|alors|maintenant|stp|svp|please|and|و)\W+)*{_ART}(?P<nom>{_NOMS})"),
          re.compile(rf"(?:{_VERBE})(?:(?!\b(?:projets|rapports|projects|reports|memoires|qui|which)\b|مشاريع|تقارير).){{0,32}}?(?<!\w)(?P<nom>{_NOMS})"),
          re.compile(rf"\b(?:sous (?:la )?forme (?:de |d )?|as an? |en )(?:une? )?(?P<nom>{_NOMS})\W*$"))
PAS_DESSIN = re.compile(r"\b(?:qu'est[- ]ce|c'est quoi|quels?|quelles?|combien|definition|which|what|how many)\b|(?<!\w)(?:ما هي|ما هو|كم)(?!\w)")
COURBE = re.compile(r"\bevolution\b.{0,60}\b(?:par (?:an|annee|promotion)|au fil|annees|promotions|depuis|temps)|\b(?:trend|evolution)\b.{0,50}\b(?:per|by|over) (?:year|years|time)|تطور.{0,40}(?:حسب|عبر) (?:ال)?(?:سنوات|سنه)")
CHIFFRES = re.compile(r"graphi|courbe|histogr|camembert|chart|plot|بياني")
PAR = re.compile(r"\b(?:par|by|per|selon|chaque)\s+(?:an\b|annees?|promotions?|specialites?|themes?|domaines?|encadrants?|langues?|years?|topics?|supervisors?|languages?)|\b(?:repartition|distribution|statisti\w+)\b|حسب|توزيع")
ROUTE = re.compile(r"road|feuille de route|parcours|chronologie|etapes|طريق|مراحل")
JURY = re.compile(r"\bquestions?\b.{0,30}\b(?:soutenance|jury)\b|\b(?:soutenance|jury)\b.{0,30}\bquestions?\b|\bmode jury\b|\b(?:simule\w*|prepare\w*|entraine\w*)\b.{0,40}\b(?:jury|soutenance)\b|\bdefen[cs]e questions?\b|\bquestions? (?:d'examen|pieges?)\b|(?:اسيله|اسله).{0,20}(?:مناقشه|لجنه)")
PODCAST = re.compile(r"\b(?:pod ?casts?|emission (?:audio|radio)|resume audio|apercu audio|audio (?:overview|summary)|deux voix)\b|بودكاست")
_RESTE = re.compile(rf"{_VERBE}|\b(?:moi|nous|me|us|stp|svp|please|comme|explicati\w+|mentale?s?|conceptuelle|road ?-?map|tu|je|vous|can|you|i|5|cinq|five|questions?|soutenance|jury|mode|defen[cs]e|possibles?|pour|sous forme|visuel\w*|anime\w*)\b|لي(?!\w)|اسيله|اسله|(?:ال)?مناقشه|(?:ال)?لجنه")
UN = re.compile(r"\b(?:projet|rapport|memoire|pfe|pfa|sfe|project|report|celui|celle|ce|cet|cette|son|sa|this|that|its|lui|premier|dernier|\w+ieme|first|second|last)\b|[a-z]{2,3}-\d{4}-\d{3}|«|\"|(?<!\w)(?:هذا|هذه|المشروع|تقرير|مشروع|مذكره)(?!\w)")

PHASES = [(k, re.compile(p)) for k, p in (
    ("but", r"introduction gener|general introduction|problemati|objecti|cahier des charges|cadre (?:general|du)|contexte|presentation (?:de|du|gen)|organisme|context\b|المقدم|مقدم|الاشكاليه|اشكاليه"),
    ("art", r"etat de l.?art|state of the art|existant|bibliograph(?:i(?:que|e) )?|generalit|theori|notions|litterature|literature|related work|concepts|الاطار النظري|المفاهيم|مفهوم|تعريف|ماهيه"),
    ("besoin", r"besoins?|specifi|cas d.utilisation|fonctionnel|acteurs?\b|exigences|requirement|use case|analyse (?:du|de la|des) (?:besoin|probleme|situation)"),
    ("conception", r"\bconception|architecture|diagramme|modelis|modeling|\bdesign|dimensionnement|calcul|choix|solution proposee|proposed"),
    ("methode", r"materiaux|materiel|materials?|method|experimenta|protocole|procedure|campagne|outils|environnement|technolog|dataset|donnees|data\b|المنهج|الوسايل|اليات"),
    ("realisation", r"realisation|implement|developpement|development|interface|fabrication|simulation|deploi|deploy|programm|mise en (?:oeuvre|place)|sprint|التطبيق|انجاز"),
    ("resultat", r"resultat|results?|\btests?\b|essais?\b|validation|evaluation|discussion|performance|interpret|النتايج|تقييم|تحليل"),
    ("fin", r"conclusion gen|general conclusion|perspective|recommand|recommend|future|الخاتمه|خاتمه|توصيات|الافاق"))]
T = {
    "fr": {"but": "Cadre et objectif", "art": "État de l'art", "besoin": "Analyse des besoins", "conception": "Conception", "methode": "Méthode et matériel", "realisation": "Réalisation", "resultat": "Tests et résultats", "fin": "Conclusion et perspectives",
           "route": "**Feuille de route** de « {t} » ({a}, {y}), en {n} étapes lues dans le rapport. Chaque numéro ouvre la page d'où vient l'étape.", "carte": "**Carte du sujet « {x} »** : {n} rapports, rangés par thème voisin. Chaque numéro ouvre la fiche du rapport.",
           "corpus": "**Carte du corpus** : {n} rapports, rangés par grand thème.", "autres": "Autres", "annees": "Rapports par promotion", "chart": "**{t}**{x}, compté sur {n} fiches.", "part": "**Évolution de « {x} »** : {n} rapports, promotion par promotion.", "rapports": "rapports",
           "jury": "**Questions de jury** pour « {t} » ({a}, {y}). Chaque numéro ouvre le passage du rapport où se trouve la matière de la réponse.", "nojury": "Je n'ai pas pu préparer de questions sur ce rapport : son texte lisible est trop court.",
           "which": "Pour quel rapport ? Donnez son titre, son auteur ou sa cote, ou ouvrez-le depuis le catalogue.", "rare": "Le texte de ce rapport n'est pas assez lisible pour en tirer des étapes sûres.",
           "specialites": "Rapports par spécialité", "encadrants": "Encadrants les plus présents", "themes": "Rapports par thème", "langues": "Rapports par langue", "mots": "Termes techniques les plus cités"},
    "en": {"but": "Context and objective", "art": "State of the art", "besoin": "Requirements", "conception": "Design", "methode": "Method and materials", "realisation": "Implementation", "resultat": "Tests and results", "fin": "Conclusion and outlook",
           "route": "**Roadmap** of “{t}” ({a}, {y}), in {n} steps read in the report. Each number opens the page the step comes from.", "carte": "**Map of “{x}”**: {n} reports, grouped by neighbouring topic. Each number opens the report record.",
           "corpus": "**Map of the corpus**: {n} reports, grouped by main topic.", "autres": "Others", "annees": "Reports per year", "chart": "**{t}**{x}, counted over {n} records.", "part": "**Trend of “{x}”**: {n} reports, year by year.", "rapports": "reports",
           "jury": "**Jury questions** for “{t}” ({a}, {y}). Each number opens the passage of the report that holds the material for the answer.", "nojury": "I could not prepare questions on this report: its readable text is too short.",
           "which": "For which report? Give its title, author or call number, or open it from the catalogue.", "rare": "The text of this report is not readable enough to extract reliable steps.",
           "specialites": "Reports per speciality", "encadrants": "Most present supervisors", "themes": "Reports per topic", "langues": "Reports per language", "mots": "Most cited technical terms"},
    "ar": {"but": "الإطار والهدف", "art": "الإطار النظري", "besoin": "تحليل الحاجيات", "conception": "التصميم", "methode": "المنهج والوسائل", "realisation": "الإنجاز", "resultat": "الاختبارات والنتائج", "fin": "الخاتمة والآفاق",
           "route": "**خارطة طريق** «{t}» ({a}، {y})، عدد المراحل المقروءة في التقرير: {n}. كل رقم يفتح الصفحة التي جاءت منها المرحلة.", "carte": "**خريطة موضوع «{x}»**: عدد التقارير {n}، مرتبة حسب الموضوع القريب. كل رقم يفتح بطاقة التقرير.",
           "corpus": "**خريطة المدونة**: عدد التقارير {n}، مرتبة حسب الموضوع.", "autres": "أخرى", "annees": "التقارير حسب السنة", "chart": "**{t}**{x}، محسوبة على {n} بطاقة.", "part": "**تطور «{x}»**: عدد التقارير {n}، سنة بسنة.", "rapports": "تقارير",
           "jury": "**أسئلة لجنة المناقشة** حول «{t}» ({a}، {y}). كل رقم يفتح المقطع الذي توجد فيه مادة الجواب.", "nojury": "لم أستطع إعداد أسئلة حول هذا التقرير: نصه المقروء قصير جدا.",
           "which": "أي تقرير؟ اذكر عنوانه أو صاحبه أو رمزه، أو افتحه من الفهرس.", "rare": "نص هذا التقرير غير مقروء بما يكفي لاستخراج مراحل موثوقة.",
           "specialites": "التقارير حسب الاختصاص", "encadrants": "المؤطرون الأكثر حضورا", "themes": "التقارير حسب الموضوع", "langues": "التقارير حسب اللغة", "mots": "المصطلحات التقنية الأكثر ذكرا"},
}
LANGUE = {"fr": "français", "en": "anglais", "ar": "arabe"}
ETAPES = """Voici des extraits d'un même rapport, dans l'ordre des pages. Pour chaque extrait, écris une ligne : son numéro, deux-points, puis un titre d'étape de 3 à 8 mots qui dit ce que fait cette partie du rapport. N'ajoute rien d'autre. Écris en {l}."""
QUESTIONS = """Tu es membre du jury de soutenance d'un projet de fin d'études. Pour chaque extrait numéroté du rapport, écris une seule question orale, précise et exigeante, dont la réponse demande de connaître cet extrait.
Règles : une ligne par extrait, qui commence par son numéro et deux-points ; une seule phrase, 30 mots au plus ; nomme l'objet précis (méthode, valeur, choix, limite) ; n'invente aucun fait absent de l'extrait ; ne parle pas d'« extrait ». Varie : objectif, choix technique, méthode, résultat, limite ou perspective. Écris en {l}."""
DIALOGUE = """Tu écris le dialogue d'un podcast qui présente un projet de fin d'études à des étudiants. Pour chaque extrait numéroté, écris une seule ligne, exactement sous cette forme :
1 | question de Paul | réponse de Julie
Paul est curieux : une question courte et naturelle, 14 mots au plus. Julie répond en une ou deux phrases simples, 35 mots au plus, avec le fait le plus intéressant de l'extrait (choix, méthode, valeur, résultat).
Règles : uniquement des faits écrits dans l'extrait, aucun autre ; ne parle jamais d'« extrait » ; ne salue pas ; varie les questions et relie-les comme dans une vraie conversation. Écris en {l}."""
VOIX = {"fr": {"debut": ("Bienvenue ! Aujourd'hui, nous ouvrons un projet de fin d'études : « {t} ».", "Il a été réalisé par {a}{y}. Écoutons ce que dit le rapport."), "fin": "Merci de votre écoute. Chaque réponse renvoie à sa page dans le rapport.", "an": ", promotion {y}",
               "tete": "**Podcast du rapport** « {t} », à deux voix. Chaque numéro ouvre la page d'où vient la réponse.", "traduit": " Ce rapport est écrit en arabe : le dialogue en est une traduction automatique, à vérifier à la page indiquée.", "rare": "Je n'ai pas pu préparer ce podcast : le texte lisible de ce rapport est trop court."},
        "en": {"debut": ("Welcome! Today we open a final-year project: “{t}”.", "It was carried out by {a}{y}. Let's hear what the report says."), "fin": "Thank you for listening. Every answer points to its page in the report.", "an": ", class of {y}",
               "tete": "**Podcast of the report** “{t}”, for two voices. Each number opens the page the answer comes from.", "traduit": " This report is written in Arabic: the dialogue is an automatic translation, to be checked on the page shown.", "rare": "I could not prepare this podcast: the readable text of this report is too short."}}
DEDICACE = re.compile(r"mes (?:chers? )?parents|nos (?:chers? )?parents|je dedie|nous dedions|remerciements?\b|(?:je|nous) (?:tiens|tenons) a (?:exprimer|remercier)|my (?:dear )?parents|i dedicate|we dedicate|gratitude|اهدي|نهدي|الوالدين|والدي|بالشكر|الشكر الجزيل")
BRUIT = re.compile(r"remerci|dedica|acknowledg|table des|sommaire|liste des|abreviation|bibliographie|references|webograph|annexe|شكر|اهداء|الفهرس|المراجع|المصادر|fiche du document")
_MOTS = re.compile(r"\b(?:evolution|repartition|distribution|statisti\w+|nombre|number|trend|par|by|per|selon|over|time|au fil|temps|des|de la|de l'|du|de|d'|of|the|les|le|la|l'|annees?|ans?|years?|promotions?|chaque|projets?|rapports?|projects?|reports?"
                   r"|themes?|domaines?|sujets?|encadrants?|specialites?|langues?|topics?|supervisors?|languages?|et|en|depuis|sur|on|about)\b|حسب|السنوات|السنه|سنوات|سنه|تطور|عدد|التقارير|المشاريع|توزيع|(?:ال)?اختصاص\w*|(?:ال)?مواضيع|(?:ال)?موطر\w*")


def _vu(f: str) -> re.Match | None:
    return next((m for rx in DESSIN if (m := rx.search(f))), None)


def mode(q: str) -> str:
    """« jury », « chiffres », « route », « carte » ou rien."""
    f = I.flat(q)
    if PODCAST.search(f):
        return "podcast"
    if JURY.search(f):
        return "jury"
    if COURBE.search(f):
        return "chiffres"
    m = _vu(f)
    if not m or PAS_DESSIN.search(f[:m.start("nom")]):
        return ""
    if CHIFFRES.search(m["nom"]) or PAR.search(f) and not UN.search(f) and not ROUTE.search(m["nom"]):
        return "chiffres"
    return "route" if ROUTE.search(m["nom"]) or UN.search(f) else "carte"


def reste(q: str) -> str:
    """La demande sans « fais-moi un schéma de » : le rapport ou le sujet visé."""
    f = I.flat(q)
    if m := _vu(f):
        f = f[:m.start("nom")] + " " + f[m.end("nom"):]
    f = " ".join(_RESTE.sub(" ", PODCAST.sub(" ", f)).split())
    f = re.sub(r"^\W*(?:(?:un|une|de la|de l'|de|du|des|d|sur|la|le|les|l|of|about|on|the|a|for|et|3la)\s+)+|^(?:عن|حول)\s+", "", f).strip()
    return f"le {f}" if re.match(r"(?:premier|dernier|second|\w+ieme)\w*\b", f) else f


def joli(topic: str, q: str) -> str:
    """Le sujet écrit comme dans la question, avec ses accents."""
    said = {fold(w): w for w in re.findall(r"[\w\-]+", q)}
    return re.sub(r"^(?:l|d|de|des|du|la|le|les) (?=\w)", "", " ".join(said.get(w, w) for w in topic.split())).strip(" ?!.,؟")


def _propre(s: str) -> str:
    s = re.sub(r"^\W*(?:chapitre|chapter|partie|الفصل)?\s*(?:[\dIVX]+(?:\.\d+)*\s*[.:)\-–]*|[a-zA-Z]\))\s+", "", s.split("›")[-1].strip()).strip(" .:-–")
    return s if 4 <= len(s) <= 80 and sum(c.isalpha() for c in s) >= 0.7 * len(s.replace(" ", "")) and len(s.split()) <= 11 else ""


class Schemas:
    """Réponses dessinées, ajoutées à l'assistant (voir `answer.Assistant`)."""

    def _draw(self, schema: dict, text: str, out: dict, route: str, sources: list[dict]):
        out["schema"] = schema
        yield from self._say(text, out, route, sources=sources)

    @staticmethod
    def _tete(d: dict) -> dict:
        return {"t": d["titre"], "a": ", ".join(d["auteurs"]) or "?", "y": d["annee"] or "?"}

    # --- feuille de route d'un rapport ---
    def _roadmap(self, doc: int, lang: str, out: dict):
        x, d = T[lang], self.store.docs[doc]
        yield {"type": "status", "text": "lecture"}
        rows = [c for c in self.store.doc_chunks(doc) if c["kind"] != "fiche" and not BRUIT.search(fold(c["section"]))]
        got: dict[str, list[tuple[int, str, dict]]] = {}
        for c in rows:
            whole, last = fold(c["section"]), _propre(c["section"])
            key = next((k for k, rx in PHASES if rx.search(fold(last))), None) or next((k for k, rx in PHASES if rx.search(whole)), None)
            if c["kind"] == "conclusion":
                key = "fin"
            if key and not (key == "fin" and c["page_start"] < d["pages"] * 0.6) and not (key == "but" and c["page_start"] > d["pages"] * 0.35):
                got.setdefault(key, []).append((c["page_start"], last, c))
        steps = []
        if len(got) >= 4:
            for k, v in got.items():
                v.sort(key=lambda r: r[0])
                subs = [s for s in dict.fromkeys(s for _, s, _ in v if s) if not re.fullmatch(r"(?:conclusion|introduction)(?: gener\w+)?\W*|resume|abstract", fold(s)) and fold(s) != fold(x[k])]
                steps.append({"titre": x[k], "details": subs[:3], "page": v[0][0], "c": v[0][2], "rang": 0 if k == "but" else 9 if k == "fin" else 1})
            steps.sort(key=lambda s: (s["rang"], s["page"]))
        if len(steps) < 5 and sum(len(s["details"]) for s in steps) < 4:                                                # rapport sans chapitres nets : le modèle nomme des passages pris dans l'ordre
            picks = self._repartis([c for c in rows if c["page_start"] <= max(6, 0.93 * d["pages"])], 6)
            names = self._lignes(ETAPES.format(l=LANGUE[lang]), d, picks, 170) if len(picks) >= 4 else {}
            steps = (steps if len(names) < 4 else []) or [{"titre": names[k].rstrip("."), "details": [], "page": p, "c": c, "texte": w} for k, (p, w, c) in enumerate(picks, 1) if k in names]
        if len(steps) < 3:
            yield from self._say(x["rare"], out, "schema", True, [self._card_source(doc)]); return
        sources = [self.source(doc, s["page"], s.get("texte") or shorten(s["c"]["segments"][0][1], 60), s["c"]["section"]) for s in steps]
        out["focus"] = [doc]
        schema = {"genre": "route", "titre": d["titre"], "etapes": [{"n": k, "titre": s["titre"], "details": s["details"], "page": s["page"]} for k, s in enumerate(steps, 1)]}
        yield from self._draw(schema, x["route"].format(n=len(steps), **self._tete(d)), out, "schema", sources)

    @staticmethod
    def _repartis(rows: list[dict], n: int) -> list[tuple[int, str, dict]]:
        """Passages pris à intervalles réguliers, du début à la fin."""
        body = [c for c in rows if sum(len(s.split()) for _, s in c["segments"]) >= 40]
        at = sorted({round(k * (len(body) - 1) / max(1, n - 1)) for k in range(n)}) if body else []
        return [(body[i]["segments"][0][0], shorten(" ".join(s for _, s in body[i]["segments"]), 75), body[i]) for i in at]

    @staticmethod
    def _lignes(system: str, d: dict, picks: list[tuple], room: int) -> dict[int, str]:
        """Une ligne « n : texte » du modèle local pour chaque passage."""
        blocks = "\n\n".join(f"{k} : {w}" for k, (_, w, _) in enumerate(picks, 1))
        try:
            said = chat([{"role": "system", "content": system}, {"role": "user", "content": f"Rapport : {d['titre']}\n\n{blocks}"}], num_predict=room)
        except ServiceError:
            return {}
        found: dict[int, str] = {}
        for line in said.splitlines():
            m = re.match(r"^\W*(\d)\W+(.{6,260})$", line.strip())
            if m and 1 <= int(m[1]) <= len(picks):
                found.setdefault(int(m[1]), m[2].strip(" *\"«»"))
        return found

    # --- carte d'un sujet ---
    def _carte(self, topic: str, lang: str, t: dict, pool, filters, out: dict, ids: set[int] | None = None, q: str = ""):
        x, docs = T[lang], self.store.docs
        base = set(docs) if pool is None else set(pool)
        whole = not topic and ids is None
        if ids is None:
            ids = (self._about(topic) & base) if topic else base
            if topic and len(ids) < 3:
                ids = set(self.search.relevant_cards(topic, base)[:24]) | ids
        if not ids:
            yield from self._refuse(t, out, "schema", filters); return
        ranks = self.ranking("themes", ids)
        mine = {n for n, of in ranks if len(of) > 0.6 * len(ids)} if not whole else set()      # le thème du sujet lui-même ne fait pas une branche
        seen: set[int] = set()
        branches: list[tuple[str, list[int]]] = []
        for name, of in ranks:
            fresh = of if whole else [i for i in of if i not in seen]
            if name in mine or len(fresh) < (2 if len(ids) > 8 else 1) or len(branches) == (8 if whole else 5):
                continue
            seen |= set(fresh)
            branches.append((name, fresh))
        left = sorted(ids - seen, key=lambda i: -int(docs[i]["annee"][:4] or 0))
        if len(branches) < 3 and left:                       # sujet étroit : le reste est rangé par spécialité
            branches += self.ranking("specialites", set(left))[: 6 - len(branches)]
        elif left and not whole:
            branches.append((x["autres"], left))
        sources, rows = [], []
        for name, of in branches:
            leaves = []
            for i in of[:2 if whole else 3]:
                sources.append(self._card_source(i))
                leaves.append({"n": len(sources), "titre": shorten(docs[i]["titre"], 12), "annee": docs[i]["annee"]})
            rows.append({"nom": name, "total": len(of), "feuilles": leaves})
        name = joli(topic, q) or "Corpus"
        order = list(dict.fromkeys(i for _, of in branches for i in of))
        out.update(ensemble=order, focus=order[:10], topic=name if topic else "", theme=name if topic else "", champ="carte")
        text = x["corpus"].format(n=len(ids)) if whole else x["carte"].format(x=name, n=len(ids))
        yield from self._draw({"genre": "carte", "titre": name, "total": len(ids), "branches": rows}, text, out, "schema", sources)

    # --- graphiques ---
    def _chiffres(self, q: str, lang: str, t: dict, pool, filters, out: dict):
        x, docs = T[lang], self.store.docs
        f = I.flat(q)
        rest, crit = self._criteria(reste(q))
        ids = {i for i in (docs if pool is None else pool) if self._meets(docs[i], crit)}
        kind = next((k for k, rx in S.OBJETS if rx.search(f) and k != "annees"), "")
        if COURBE.search(f) or re.search(r"\b(?:ans?|annees?|promotions?|years?)\b|سنه|سنوات", f):
            kind = "annees"
        rest = _MOTS.sub(" ", fold(rest))
        topic = re.sub(r"^(?:[ld]|et) (?=\w)", "", " ".join(rest.split()).strip(" '’?!.؟")) if I.topic_words(rest) else ""
        if topic:
            ids &= self._about(topic)
            kind, topic = kind or "annees", joli(topic, q)
        rows = self.ranking(kind or "themes", ids) if ids else []
        if not rows:
            yield from self._refuse(t, out, "schema", filters); return
        kind = kind or "themes"
        if kind == "annees":
            rows = sorted(rows, key=lambda r: r[0])
            year = Counter(d["annee"] for d in docs.values())
            schema = {"genre": "colonnes", "titre": x["annees"], "unite": x["rapports"], "valeurs": [{"nom": a, "n": len(v), "sur": year[a]} for a, v in rows]}
        else:
            rows = rows[:10]
            schema = {"genre": "barres", "titre": x[kind], "unite": x["rapports"], "valeurs": [{"nom": a, "n": len(v)} for a, v in rows]}
        about = " · ".join([*([topic] if topic else []), *(SPECIALITES.get(v, v) for v in crit.values())])
        shown = list(dict.fromkeys(v[0] for _, v in sorted(rows, key=lambda r: -len(r[1]))[:5]))
        out.update(ensemble=sorted(ids, key=lambda i: -int(docs[i]["annee"][:4] or 0)), focus=shown, topic=topic, theme=topic, criteres=crit)
        text = x["part"].format(x=topic, n=len(ids)) if topic and kind == "annees" else x["chart"].format(t=x[kind], x=f" · {about}" if about else "", n=len(ids))
        yield from self._draw(schema, text, out, "schema", [self._card_source(i) for i in shown])

    # --- mode jury ---
    def _moments(self, doc: int) -> list[tuple[int, str, dict]]:
        """Cinq passages qui racontent le rapport : objectif, conception, méthode, résultat, conclusion."""
        d = self.store.docs[doc]
        rows = [c for c in self.store.doc_chunks(doc) if c["kind"] != "fiche" and not BRUIT.search(fold(c["section"])) and sum(len(s.split()) for _, s in c["segments"]) >= 40
                and not (c["page_start"] < 9 and DEDICACE.search(fold(" ".join(s for _, s in c["segments"]))))]
        aim = {"but": "objectif but problematique objective", "conception": "choix solution architecture choisi choice design", "methode": "methode essai protocole method",
               "resultat": "resultat precision performance valeur results", "fin": "limite perspective conclusion amelioration future"}
        picks, used = [], set()
        for k, rx in PHASES:
            if k in aim:
                c = next((c for c in rows if id(c) not in used and (c["kind"] == "conclusion" if k == "fin" else rx.search(fold(c["section"])) and c["page_start"] < d["pages"] * (0.4 if k == "but" else 1))), None)
                if c:
                    used.add(id(c))
                    p, w = best_window(c["segments"], dict.fromkeys(tokens(aim[k]), 1.0), 110, tokens)
                    picks.append((p, w, c))
        for p, w, c in self._repartis([c for c in rows if id(c) not in used], 5):
            if len(picks) < 5:
                picks.append((p, w, c))
        return sorted(picks, key=lambda r: r[0])

    def _podcast(self, doc: int, lang: str, out: dict):
        """Le rapport raconté par deux voix. Une réponse n'est gardée que si le contrôle la retrouve dans son passage."""
        lang = "en" if lang == "en" else "fr"                  # Windows a rarement une voix arabe : un rapport arabe est présenté en français
        x, d = VOIX[lang], self.store.docs[doc]
        yield {"type": "status", "text": "podcast"}
        out["route"], picks = "podcast", self._moments(doc)
        if len(picks) < 3:
            yield from self._say(x["rare"], out, "podcast", True, [self._card_source(doc)]); return
        tete = {"t": d["titre"], "a": ", ".join(d["auteurs"]) or "?", "y": x["an"].format(y=d["annee"]) if d["annee"] else ""}
        v = Verifier([w for _, w, _ in picks], "", [d["langue"]] * len(picks))
        lines = [{"voix": "a", "texte": x["debut"][0].format(**tete)}, {"voix": "b", "texte": x["debut"][1].format(**tete)}]
        head = x["tete"].format(**tete) + (x["traduit"] if d["langue"] == "ar" else "") + "\n"
        blocks, buf, said = "\n\n".join(f"{k} : {w}" for k, (_, w, _) in enumerate(picks, 1)), "", 0
        half = ""
        ask = [{"role": "system", "content": DIALOGUE.format(l=LANGUE[lang])}, {"role": "user", "content": f"Projet : {d['titre']}\n\n{blocks}"}]
        try:
            for piece in chat_stream(ask, num_predict=430):
                buf += piece
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line, half = self._recolle(half, line)
                    if pair := self._replique(line, v, picks):
                        said += 1
                        lines += pair
                        yield {"type": "delta", "text": (head if said == 1 else "") + f"- **Paul** : {pair[0]['texte']}\n- **Julie** : {pair[1]['texte']} [{pair[1]['n']}]\n"}
                if said >= 3 and time.time() - out["t0"] > C.TIME_BUDGET + 0.8:      # NF2 : l'épisode s'arrête sur une réponse complète
                    buf = ""
                    break
        except ServiceError:
            buf = ""
        if buf and (pair := self._replique(self._recolle(half, buf)[0], v, picks)):
            said += 1
            lines += pair
            yield {"type": "delta", "text": (head if said == 1 else "") + f"- **Paul** : {pair[0]['texte']}\n- **Julie** : {pair[1]['texte']} [{pair[1]['n']}]\n"}
        if not said:
            yield from self._say(x["rare"], out, "podcast", True, [self._card_source(doc)]); return
        out["focus"] = [doc]
        out["schema"] = {"genre": "podcast", "titre": d["titre"], "langue": lang, "repliques": [*lines, {"voix": "a", "texte": x["fin"]}]}
        proofs = [(best_window(picks[i][2]["segments"], dict.fromkeys(tokens(" ".join(v.said[i])), 1.0), C.EXCERPT_WORDS, tokens), picks[i][2]["section"]) for i in v.order]      # la ligne qui soutient la réplique
        yield {"type": "sources", "sources": [{**self.source(doc, p, w, section), "n": n} for n, ((p, w), section) in enumerate(proofs, 1)]}

    @staticmethod
    def _recolle(half: str, line: str) -> tuple[str, str]:
        """Le modèle écrit parfois « 1 | Paul | question » puis « Julie | réponse » : les deux moitiés refont une ligne."""
        line = re.sub(r"\|\s*\**(?:Paul|Julie)\**\s*[|:]", "|", line.strip()).strip(" |")
        if half and (m := re.match(r"^\W*Julie\W+(.+)$", line)):
            return f"{half} | {m[1]}", ""
        return line, line if re.match(r"^\W*\d\s*\|[^|]+$", line) else half if not line else ""

    @staticmethod
    def _replique(line: str, v: Verifier, picks: list) -> list[dict] | None:
        """« 2 | question | réponse » : la paire, ou rien si la réponse n'est pas soutenue par le passage 2."""
        m = re.match(r"^\W*(\d)\s*[|:]\s*(.{8,160}?)\s*\|\s*(.{15,420})$", line.strip())
        if not m or not 1 <= int(m[1]) <= len(picks):
            return None
        ask, answer = (re.sub(r"^\**(?:Paul|Julie)\**\s*:\s*|[*\[\]«»\"]", "", s).strip(" |") for s in (m[2], m[3]))
        if not set(re.findall(r"\d{2,}", ask)) <= set(re.findall(r"\d{2,}", picks[int(m[1]) - 1][1])):
            return None
        got = v.check(f"{answer.rstrip(' .')} [{m[1]}].")
        if not got:
            return None
        n = re.search(r"\[(\d+)\]", got)
        return [{"voix": "a", "texte": ask}, {"voix": "b", "texte": re.sub(r"\s*(?:\[\d+\])+", "", got).strip(), "n": int(n[1])}]

    def _jury(self, doc: int, lang: str, out: dict):
        x, d = T[lang], self.store.docs[doc]
        yield {"type": "status", "text": "jury"}
        picks = self._moments(doc)
        said = self._lignes(QUESTIONS.format(l=LANGUE[lang]), d, picks, 330) if len(picks) >= 3 else {}
        keep = [k for k in sorted(said) if len(said[k].split()) >= 4]
        if len(keep) < 3:
            yield from self._say(x["nojury"], out, "jury", True, [self._card_source(doc)]); return
        out["focus"] = [doc]
        lines = [f"- {re.sub(r' +[?]', chr(160) + '?', s)}{'' if s.endswith(('?', '؟')) else chr(160) + '?'} [{n}]" for n, s in enumerate((said[k].rstrip(" .") for k in keep), 1)]
        yield from self._say(x["jury"].format(**self._tete(d)) + "\n" + "\n".join(lines), out, "jury", sources=[self.source(doc, picks[k - 1][0], picks[k - 1][1], picks[k - 1][2]["section"]) for k in keep])

    # --- réseau : thèmes, encadrants, étudiants, rapports ---
    def _reseau(self) -> tuple[dict[str, dict[str, list[int]]], dict[int, dict[str, list[str]]]]:
        """(rapports de chaque point, points de chaque rapport)"""
        def build():
            net = {"theme": dict(self.ranking("themes", set(self.store.docs))), "encadrant": self._fusion("encadrants"), "etudiant": self._fusion("auteurs"), "rapport": {str(i): [i] for i in self.store.docs}}
            of: dict[int, dict[str, list[str]]] = {i: {"theme": [], "encadrant": [], "etudiant": []} for i in self.store.docs}
            for kind in ("theme", "encadrant", "etudiant"):
                for name, ids in net[kind].items():
                    for i in ids:
                        of[i][kind].append(name)
            return net, of
        return self.search.cached("reseau", build)

    def warm(self) -> None:
        """Tout ce qui se calcule une fois par corpus est prêt avant la première question."""
        self.search.warm()
        self._reseau()
        self.trends()

    def _fusion(self, key: str) -> dict[str, list[int]]:
        """Une personne écrite de plusieurs façons ne fait qu'un point du réseau."""
        count = Counter(p for d in self.store.docs.values() for p in set(d[key]))
        by, main, rows = defaultdict(list), {}, defaultdict(list)
        for p, _ in count.most_common():
            parts = [w for w in fold(p).split() if len(w) > 2]
            main[p] = next((m for w in parts for m in by[w] if _same_person(m, p)), p)
            if main[p] == p:
                for w in parts:
                    by[w].append(p)
        for i, d in self.store.docs.items():
            for m in dict.fromkeys(main[p] for p in d[key]):
                rows[m].append(i)
        return dict(rows)

    def reseau(self, genre: str = "", nom: str = "") -> dict | None:
        """Le point demandé et ses voisins ; sans point, la vue d'ensemble."""
        (net, of), docs = self._reseau(), self.store.docs
        nodes: dict[tuple[str, str], dict] = {}
        links: list[list] = []

        def add(g: str, n: str) -> str:
            nodes.setdefault((g, n), {"id": f"{g}:{n}", "genre": g, "nom": shorten(docs[int(n)]["titre"], 9) if g == "rapport" else n, "cle": n, "poids": len(net[g][n])})
            return f"{g}:{n}"

        if not genre:
            top = list(net["theme"].items())[:12]
            for n, _ in top:
                add("theme", n)
            for n, ids in sorted(net["encadrant"].items(), key=lambda r: -len(r[1]))[:16]:
                best = sorted(((len(set(ids) & set(v)), m) for m, v in top), reverse=True)[:3]
                links += [[f"theme:{m}", add("encadrant", n), w] for w, m in best if w]
            return {"centre": None, "noeuds": list(nodes.values()), "liens": links, "rapports": [], "total": len(docs)}
        ids = net.get(genre, {}).get(nom)
        if not ids:
            return None
        ids = sorted(ids, key=lambda i: (-int(docs[i]["annee"][:4] or 0), i))
        me = add(genre, nom)
        room = {"theme": {"encadrant": 12, "theme": 5, "rapport": 8}, "encadrant": {"theme": 7, "etudiant": 18}, "etudiant": {"rapport": 4, "encadrant": 6, "theme": 5, "etudiant": 3}, "rapport": {"etudiant": 4, "encadrant": 4, "theme": 5}}[genre]
        for g, n in room.items():
            near = [(str(i), 1) for i in ids[:n]] if g == "rapport" else [(m, w) for m, w in Counter(m for i in ids for m in of[i][g]).most_common(n + 1) if (g, m) != (genre, nom)][:n]
            links += [[me, add(g, m), w] for m, w in near]
        if genre == "rapport":
            links += [[me, add("rapport", str(s["doc_id"])), 1] for s in self.search.similar(int(nom), 4)]
        mine = list(nodes)
        for a in range(1, len(mine)):                        # liens entre voisins : ils font apparaître les groupes
            for b in range(a + 1, len(mine)):
                (ga, na), (gb, nb) = mine[a], mine[b]
                if ga != gb and (w := len(set(net[ga][na]) & set(net[gb][nb]) & set(ids))):
                    links.append([f"{ga}:{na}", f"{gb}:{nb}", w])
        rows = [{"id": i, "titre": docs[i]["titre"], "auteurs": docs[i]["auteurs"], "annee": docs[i]["annee"], "type": docs[i]["type"], "cote": docs[i]["cote"]} for i in ids[:40]]
        return {"centre": me, "nom": docs[int(nom)]["titre"] if genre == "rapport" else nom, "genre": genre, "noeuds": list(nodes.values()), "liens": links, "rapports": rows, "total": len(ids)}

    def chercher(self, text: str, genre: str = "") -> list[dict]:
        """Points dont le nom contient tous les mots tapés."""
        words, got = fold(text).split(), []
        for rank, (g, rows) in enumerate(self._reseau()[0].items() if words else ()):
            if genre and g != genre:
                continue
            for n, ids in rows.items():
                name = self.store.docs[int(n)]["titre"] if g == "rapport" else n
                f = fold(name)
                if all(w in f for w in words):
                    got.append(((rank, not f.startswith(words[0]), -len(ids)), {"genre": g, "cle": n, "nom": shorten(name, 14), "n": len(ids)}))
        return [r for _, r in sorted(got, key=lambda r: r[0])[:12]]

    # --- frise : nombre de rapports par thème et par promotion ---
    def frise(self) -> dict:
        docs = self.store.docs
        years = Counter(d["annee"] for d in docs.values() if d["annee"])
        keep = [y for y in sorted(years) if years[y] >= 20]          # une promotion de quelques rapports ne dit rien d'une tendance
        rows = []
        for name, ids in self._reseau()[0]["theme"].items():
            n = Counter(docs[i]["annee"] for i in ids)
            rows.append({"nom": name, "n": [n[y] for y in keep]})
        return {"promotions": keep, "rapports": [years[y] for y in keep], "themes": [r for r in rows if sum(r["n"]) >= 5]}
