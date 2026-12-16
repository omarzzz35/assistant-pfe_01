"""Organismes d'accueil des projets.

Repérage hors ligne, écrit par l'équipe : une liste d'organismes est cherchée dans les quinze premières pages de chaque rapport. Une mention
compte si elle est dans une phrase d'accueil (stage, remerciements, présentation…) ou répétée."""
from __future__ import annotations

import json
import re
import threading
from collections import Counter, defaultdict

from . import config as C

# id, nom, sigle, catégorie, ville, motif
ORGS = [
    ("crm", "Centre de recherche militaire", "CRM", "recherche", "Tunis",
     r"centre de recherches? militaires?|military research cent(?:er|re)|\bCRMN?\b|مركز البحث العسكري"),
    ("hmpit", "Hôpital militaire principal d'instruction de Tunis", "HMPIT", "sante", "Tunis",
     r"h[ôo]pital militaire principal|\bHMPIT\b|h[ôo]pital militaire de tunis|military hospital of tunis|المستشفى العسكري الرئيسي"),
    ("hmbz", "Hôpital militaire de Bizerte", "HM Bizerte", "sante", "Bizerte", r"h[ôo]pital militaire (?:r[ée]gional )?de bizerte"),
    ("hmgb", "Hôpital militaire de Gabès", "HM Gabès", "sante", "Gabès", r"h[ôo]pital militaire (?:r[ée]gional )?de gab[eè]s"),
    ("hmsf", "Hôpital militaire de Sfax", "HM Sfax", "sante", "Sfax", r"h[ôo]pital militaire (?:r[ée]gional )?de sfax"),
    ("dgsm", "Direction générale de la santé militaire", "DGSM", "sante", "Tunis", r"direction g[ée]n[ée]rale de la sant[ée] militaire"),
    ("esm", "École de la santé militaire", "ESM", "sante", "Tunis", r"[ée]cole (?:de (?:la )?)?sant[ée] militaire|مدرسة الصحة العسكرية"),
    ("arsd", "Agence des renseignements et de la sécurité pour la défense", "ARSD", "renseignement", "Tunis",
     r"agence (?:des |de )?renseignements? et de la s[ée]curit[ée] pour la d[ée]fense|\bARSD\b|وكالة الاستخبارات والأمن للدفاع"),
    ("dgsec", "Direction générale de la sécurité militaire", "DGSécM", "renseignement", "Tunis",
     r"direction g[ée]n[ée]rale de la s[ée]curit[ée] militaire|الإدارة العامة للأمن العسكري"),
    ("dgti", "Direction générale des transmissions et de l'informatique", "DGTI", "militaire", "Tunis",
     r"direction g[ée]n[ée]rale des transmissions|\bDGTI\b"),
    ("dgmre", "Direction générale des matériels roulants et des essences", "DGMRE", "militaire", "Tunis",
     r"direction g[ée]n[ée]rale des mat[ée]riels roulants|\bDGMRE\b"),
    ("olm", "Office des logements militaires", "OLM", "militaire", "Tunis", r"office des logements militaires"),
    ("das", "Direction des affaires sociales (MDN)", "DAS", "militaire", "Tunis", r"direction des affaires sociales"),
    ("mut", "Mutuelle de l'armée nationale", "Mutuelle", "militaire", "Tunis", r"mutuelle de l.arm[ée]e|mutual of (?:the )?national army"),
    ("cmfpo", "Centre militaire de formation professionnelle El Omrane", "CMFP El Omrane", "formation", "Tunis",
     r"\bCMFPO\b|formation professionnelle(?: de)?(?: militaire)?(?: d.| de l.| el[- ])?omrane|centre professionnelle? (?:militaire )?el[- ]?omrane"),
    ("cmfpf", "Centre militaire de formation professionnelle de Fondouk Jedid", "CMFP Fondouk Jedid", "formation", "Fondouk Jedid",
     r"formation professionnelle de (?:foundouk|fondouk)"),
    ("gn", "Laboratoires de la Garde nationale", "Garde nationale", "securite", "Tunis",
     r"laboratoires? de la garde nationale"),
    ("labam", "Laboratoires de l'Académie militaire (dont balistique)", "Labos AM", "academie", "Fondouk Jedid",
     r"laboratoires? de l.acad[ée]mie militaire|laboratoire de balistique"),
    ("cetec", "Centre technique des essais de construction", "CETEC", "civil", "Tunis",
     r"\bCETEC\b|centre technique des essais de construction|centre d.essais et des techniques de la construction"),
    ("cnct", "Centre national de la cartographie et de la télédétection", "CNCT", "civil", "Tunis",
     r"\bCNCT\b|centre national de (?:la )?cartographie"),
    ("ancs", "Agence nationale de la cybersécurité", "ANCS", "civil", "Tunis",  # citée dans beaucoup de mémoires de droit : titre ou sujet répété
     r"agence nationale de la cybers[ée]curit[ée]|agence nationale de la s[ée]curit[ée] informatique|\bANCS\b"),
    ("crten", "Centre de recherches et des technologies de l'énergie", "CRTEn", "recherche", "Borj Cédria",
     r"\bCRTEn\b|centre de recherches? et (?:des )?technologies de l.[ée]nergie|technologies [ée]nerg[ée]tiques de borj"),
    ("enit", "École nationale d'ingénieurs de Tunis", "ENIT", "universite", "Tunis",
     r"\bENIT\b|[ée]cole nationale d.ing[ée]nieurs? de tunis"),
    ("ensit", "École nationale supérieure d'ingénieurs de Tunis", "ENSIT", "universite", "Tunis",
     r"\bENSIT\b|[ée]cole nationale sup[ée]rieure d.ing[ée]nieurs de tunis"),
    ("enis", "École nationale d'ingénieurs de Sfax", "ENIS", "universite", "Sfax", r"[ée]cole nationale d.ing[ée]nieurs de sfax"),
    ("enim", "École nationale d'ingénieurs de Monastir", "ENIM", "universite", "Monastir", r"[ée]cole nationale d.ing[ée]nieurs de monastir"),
    ("eaba", "École de l'aviation de Borj El Amri", "Aviation Borj El Amri", "militaire", "Borj El Amri",
     r"[ée]cole de l.aviation|borj el amri"),
    ("navale", "École navale / Arsenal de Menzel Bourguiba", "Marine", "militaire", "Menzel Bourguiba",
     r"[ée]cole navale|arsenal de menzel"),
    ("ensta", "ENSTA Bretagne (Brest, France)", "ENSTA Bretagne", "etranger", None, r"ensta bretagne"),
]
CUE = re.compile(r"au sein|effectu|r[ée]alis|stage|accueil|remerci|gratitude|personnel|collabor|host|within|internship|"
                 r"carried out|pr[ée]sentation|presentation|lieu|où le travail|pour leur|missions?\b|organigramme|"
                 r"organizational|confié|needs|historique|cadre (?:du|de notre) (?:projet|travail)|propos|بمركز|في إطار|تربص", re.I)
BIBLIO = re.compile(r"\[\d+\]|\bet al\b|https?://|\bvol\.|\bpp\.")
STRICT = {"ancs": 6}      # souvent sujet d'étude, rarement lieu d'accueil : il faut beaucoup de mentions
UN = {o[0]: re.compile(o[5], re.I) for o in ORGS}
TOUS = re.compile("|".join(f"(?P<{o[0]}>{o[5]})" for o in ORGS), re.I)
_verrou = threading.Lock()


def accueils(titre: str, texte: str) -> list[str]:
    """Organismes qui ont accueilli ou proposé ce projet."""
    host, n = Counter(), Counter()
    for m in TOUS.finditer(texte):
        n[m.lastgroup] += 1
        win = texte[max(0, m.start() - 220):m.end() + 220]
        if CUE.search(win) and not BIBLIO.search(win):
            host[m.lastgroup] += 1
    return [o for o, rx in UN.items() if rx.search(titre) or (n[o] >= STRICT[o] if o in STRICT else host[o] >= 1 or n[o] >= 4)]


def _lire(store) -> dict[str, list[int]]:
    with store.lock:
        rows = store.db.execute("SELECT doc_id,segments FROM chunks WHERE page_start<=15 AND kind<>'fiche' ORDER BY id").fetchall()
    pages = defaultdict(list)
    for doc, seg in rows:
        pages[doc].append(" ".join(s[1] for s in json.loads(seg)))
    found = defaultdict(list)
    for doc, d in store.docs.items():
        for o in accueils(d["titre"], re.sub(r"\s+", " ", " ".join(pages[doc]))):
            found[o].append(doc)
    return dict(found)


def trouver(store) -> dict[str, list[int]]:
    """Calcul d'une minute environ, gardé dans data/ à côté de l'index et refait quand le corpus change."""
    with _verrou:
        key, file = [2, len(store.docs), sum(store.docs), len(store.ids)], C.DB_PATH.with_suffix(".organismes.json")
        try:
            old = json.loads(file.read_text(encoding="utf-8"))
            if old["cle"] == key:
                return old["projets"]
        except (OSError, ValueError, KeyError):
            pass
        found = _lire(store)
        try:
            file.write_text(json.dumps({"cle": key, "projets": found}), encoding="utf-8")
        except OSError:
            pass
        return found


def liste(store) -> dict:
    """Organismes et leurs projets, du plus récent au plus ancien."""
    found, docs, rows = trouver(store), store.docs, []
    for oid, nom, sigle, _, ville, _ in ORGS:
        ids = sorted((i for i in found.get(oid, []) if i in docs), key=lambda i: docs[i]["annee"] or "", reverse=True)
        if ids:
            rows.append({"nom": nom, "sigle": sigle, "ville": ville or "À l'étranger", "projets": [{"id": i, **{k: docs[i][k] for k in ("titre", "annee", "type", "auteurs", "cote")}} for i in ids]})
    return {"organismes": sorted(rows, key=lambda o: -len(o["projets"])), "projets": len({p["id"] for o in rows for p in o["projets"]}), "total": len(docs)}
