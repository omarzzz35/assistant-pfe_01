"""Complète les fiches : encadrants et résumés que la lecture automatique n'a pas trouvés.

  python scripts/completer_fiches.py            propose, sans rien changer (data/propositions.json)
  python scripts/completer_fiches.py --ecrire   copie l'index, puis enregistre les propositions

Encadrants : le modèle local lit la page de garde ; un nom n'est gardé que si toutes ses lettres y sont écrites et qu'il n'est pas celui de l'auteur.
Résumés : phrases copiées du rapport (résumé placé ailleurs, sinon phrases de l'introduction qui disent l'objectif), avec leur page. Rien n'est rédigé.
Les fichiers d'origine ne sont jamais modifiés."""
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
import pymupdf  # noqa: E402

from app import config as C  # noqa: E402
from app.clients import chat, embed  # noqa: E402
from app.extract import clean  # noqa: E402
from app.ingest import card_row, clean_people  # noqa: E402
from app.store import Store  # noqa: E402
from app.text import fold, sentences  # noqa: E402

OUT = ROOT / "data" / "propositions.json"
PROMPT = """Voici la page de garde d'un rapport de fin d'études. Donne seulement les noms des encadrants : ceux qui suivent « Encadré par », « Supervisé par », « Supervised by », « المؤطر », « تأطير » ou « تحت إشراف ». Les auteurs (« Réalisé par », « منجز من طرف ») ne sont pas des encadrants, le nom de la promotion non plus. Recopie chaque nom comme il est écrit, sans grade ni titre, un par ligne. S'il n'y en a pas, écris AUCUN."""
ABS = re.compile(r"^\W*(?:resume|abstract|summary|(?:ال)?ملخص)(?! d)")
INTRO = re.compile(r"introduction|المقدم|مقدم|avant[- ]propos|تمهيد")
BUT = re.compile(r"\b(?:ce|notre|le present|cette|la presente|l.objectif de (?:ce|notre|cette)|l.objet de (?:ce|notre|cette)|le but de (?:ce|notre|cette)) (?:projet|travail|memoire|rapport|etude|recherche)\b|\bdans ce (?:cadre|contexte)\b.{0,60}\b(?:projet|travail|memoire|etude)\b"
                 r"|\b(?:this|our|the present) (?:\w+ )?(?:project|report|work|thesis|study|paper|research)\b"
                 r"|(?:هذه المذكره|هذا البحث|هذا العمل|هذه الدراسه|هذا المشروع|موضوع بحثنا|بحثنا هذا|دراستنا|مذكرتنا|اشكاليه البحث|الاشكاليه التاليه)")
PARASITE = re.compile(r"remerci|gratitude|thank|acknowledg|dedicat|reconnaissan|honneur|jury|parents|امي\\b|والدي|والدتي|الحبيب|اشرف علي|اشرفا|بالاشراف|امتنان|العرفان|تشكرات|الي كل من|الي من|اساتذتي|تعتبر خاصه بصاحبها|"
                      r"dedicace|je dedie|اهداء|شكر|\.{4,}|table des|liste des|فهرس|©|https?:")
# la phrase doit dire ce que fait le travail, pas seulement le nommer
VERBE = re.compile(r"\b(?:vis\w+|consist\w+|objectif|but|porte|present\w+|propos\w+|etudi\w+|explor\w+|s.inscrit|s.interess\w+|analys\w+|developp\w+|conce\w+|realis\w+|trait\w+|intitule\w*|aims?|seeks?|examin\w+|focus\w*|investigat\w+|explores?|propos\w+|addresses)\b"
                   r"|يهدف|تهدف|نهدف|سنتناول|نتناول|تتناول|يتناول|سنتطرق|يسعي|تسعي|دراسه|تحليل|الاشكاليه التاليه|تسليط الضوء")
AVIS = re.compile(r"\b(?:opinions?|views?) (?:expressed|exprim)|الاراء|الافكار|الاكاديميه العسكريه في شي|لا تلزم|تلزم|وجهه نظر|بسم الله|قال تعالي|صدق الله|bibliograph")
glue = lambda s: re.sub(r"[\W_ـ]+", "", fold(s))


def encadrants(store, d) -> list[str]:
    path = Path(C.CORPUS_DIR) / d["path"]
    with pymupdf.open(path) as doc:
        pages = [clean(doc[n].get_text()) for n in range(min(3, len(doc)))]
    mark = re.compile(r"encadr|supervis|موطر|تاطير|اشراف|موطير|المؤط|directeur")
    page = next((p for p in pages if mark.search(fold(p))), "")
    if not page:
        return []
    text = re.sub(r"\s*\n\s*", "\n", page)[:1800]
    said = chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": text}], num_predict=70)
    names = [re.sub(r"^\W*(?:\d+[.)])?\s*", "", l).strip(" .-:") for l in said.splitlines() if l.strip() and "AUCUN" not in l.upper()]
    whole, authors = glue(page), [glue(a) for a in d["auteurs"]]
    good = []
    for n in names[:4]:
        n = clean_people([], [n])[1]
        n = n[0] if n else ""
        parts = [glue(w) for w in n.split() if len(glue(w)) > 1]
        if len(parts) < 2 or len(n) > 45 or not all(p in whole for p in parts) or re.search(r"\d|promotion|دوره|sfar|صفر$|moncef bey|المنصف باي|becha|حموده باشا|rachik|رشيق", fold(n)):
            continue
        if any(glue(n) == a or sorted(parts) == sorted(glue(w) for w in x.split()) for a, x in zip(authors, d["auteurs"])):
            continue
        if n not in good:
            good.append(n)
    return good


def resume(store, d) -> tuple[str, int, str]:
    rows = [c for c in store.doc_chunks(d["id"]) if c["kind"] != "fiche"]
    for c in rows:
        if ABS.search(fold(c["section"])):
            text = " ".join(t for _, t in c["segments"])
            if 35 <= len(text.split()) and not PARASITE.search(fold(text)):
                return cut(sentences(text), 130), c["segments"][0][0], "resume"
    early = [c for c in rows if c["page_start"] <= max(12, d["pages"] * 0.3)]
    intro = [c for c in early if INTRO.search(fold(c["section"]))]
    for group in (intro, early):
        for c in group:
            for page, seg in c["segments"]:
                s = sentences(seg)
                if PARASITE.search(fold(seg)):
                    continue
                for k, x in enumerate(s):
                    if 12 <= len(x.split()) <= 90 and BUT.search(fold(x)) and VERBE.search(fold(x)) and not AVIS.search(fold(x)):
                        text = cut(s[k:], 90)
                        if len(text.split()) >= 14:
                            return text, page, "introduction"
    return "", 0, ""


def cut(s: list[str], words: int) -> str:
    out: list[str] = []
    for x in s:
        if out and sum(len(o.split()) for o in out) + len(x.split()) > words:
            break
        out.append(x.strip())
    return " ".join(" ".join(out).split()[:words + 60])


def proposer(store) -> None:
    res = {}
    docs = sorted(store.docs.values(), key=lambda d: d["id"])
    for d in docs:
        if not d["resume"]:
            text, page, how = resume(store, d)
            if text and not re.match(r"\W*\d", text):
                res.setdefault(d["id"], {}).update(resume=text, resume_page=page, _origine=how)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("résumés :", len(res))
    todo = [d for d in docs if not d["encadrants"]]
    for k, d in enumerate(todo, 1):
        try:
            names = encadrants(store, d)
        except Exception as e:
            print("  erreur", d["id"], e); continue
        if names:
            res.setdefault(d["id"], {})["encadrants"] = names
        if k % 20 == 0 or k == len(todo):
            OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"encadrants : {k}/{len(todo)} lus, {sum('encadrants' in v for v in res.values())} trouvés")


def ecrire(store, changes: dict[int, dict]) -> None:
    """Une copie de l'index est faite avant ; les fiches et leurs vecteurs changent ensemble."""
    src = C.DB_PATH
    store.db.commit()
    copy = src.with_name(src.stem + "_avant_fiches.sqlite")
    if not copy.exists():
        shutil.copy2(src, copy)
    ready = []
    for i, ch in changes.items():
        ch = {k: v for k, v in ch.items() if not k.startswith("_")}
        d = {**store.docs[i], **ch}
        d["auteurs"], d["encadrants"], grades = clean_people(d["auteurs"], d["encadrants"])
        ch |= {k: d[k] for k in ("auteurs", "encadrants") if k in ch}
        d["a_verifier"] = [k for k in dict.fromkeys(d["a_verifier"]) if k not in ch or not ch[k]]
        ready.append((i, d, ch, {n: g for n, g in {**d["grades"], **grades}.items() if n in d["auteurs"] + d["encadrants"]}, card_row(d)))
    for k in range(0, len(ready), 16):
        lot = ready[k:k + 16]
        for (i, d, ch, grades, row), v in zip(lot, embed([x[4]["embed"] for x in lot])):
            store.update_card(i, {**ch, "grades": grades, "a_verifier": d["a_verifier"]}, row["segments"], row["tokens"], v)
            store.set_correction(d["sha"], ch)
        print(f"{min(k + 16, len(ready))}/{len(ready)} fiches enregistrées")


if __name__ == "__main__":
    st = Store()
    if "--ecrire" in sys.argv:
        ecrire(st, {int(k): v for k, v in json.loads(OUT.read_text(encoding="utf-8")).items()})
    else:
        proposer(st)
