"""Banc de 20 questions : le bon rapport sort-il dans les 5 premiers résultats ?  python eval/banc.py [étiquette] [--reponses]

Les questions viennent de passages tirés au hasard ; 8 sur 20 sont posées dans une autre langue que le rapport attendu.
Elles restent dans eval/banc_questions.json, exclu du dépôt (R2). --reponses fait aussi rédiger les réponses, pour mesurer la fin de la chaîne."""
import json
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "eval"))
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
import numpy as np  # noqa: E402

from app.answer import Assistant  # noqa: E402
from app.clients import chat  # noqa: E402
from app.store import Store  # noqa: E402
from evaluer import NOM, run  # noqa: E402

PLAN = [("fr", "fr")] * 6 + [("ar", "ar")] * 4 + [("en", "en")] * 2 + [("ar", "fr")] * 3 + [("en", "fr")] * 2 + [("fr", "ar")] * 2 + [("fr", "en")]      # (question, rapport)
FILE = ROOT / "eval" / "banc_questions.json"


def write(store: Store, rnd: random.Random) -> dict:
    ready = np.linalg.norm(store.vecs, axis=1) > 0
    pool = [i for i in store.docs if ready[store.doc_of == i].all()]          # rapports dont tous les vecteurs sont calculés : mesure stable pendant l'indexation
    out, used = [], set()
    for asked, lang in PLAN:
        docs = [i for i in pool if store.docs[i]["langue"] == lang and i not in used and "titre" not in store.docs[i]["a_verifier"] and len(store.docs[i]["titre"]) > 30]
        while docs:
            i = docs.pop(rnd.randrange(len(docs)))
            rows = [c for c in store.doc_chunks(i) if c["kind"] == "page" and sum(len(t.split()) for _, t in c["segments"]) > 120 and c["page_start"] > 5]
            if not rows:
                continue
            c = rnd.choice(rows)
            body = " ".join(t for _, t in c["segments"])
            if len(re.findall(r"\.{4}|https?:", body)) > 1 or len(re.findall(r"\d", body)) > len(body) * 0.1:
                continue
            q = chat([{"role": "system", "content": f"Tu écris UNE question en {NOM[asked]} qu'un élève poserait sur un projet. La réponse doit se trouver dans l'extrait. Nomme clairement le sujet du projet dans la question, en {NOM[asked]}. "
                                                    "N'écris ni nom de personne, ni « cet extrait ». Écris seulement la question."},
                      {"role": "user", "content": f"Rapport : {store.docs[i]['titre']}\nExtrait : {' '.join(body.split()[:260])}"}], num_predict=70).strip().split("\n")[0].strip(' "«»')
            if 25 < len(q) < 260 and q.endswith(("?", "؟")):
                out.append({"q": q, "doc": i, "pages": [c["page_start"], c["page_end"]], "question": asked, "rapport": lang}); used.add(i)
                print(f"{len(out)}/20 {asked}->{lang} {q}\n      {store.docs[i]['titre'][:110]}")
                break
    return {"pool": pool, "questions": out}


def main(label: str, answers: bool) -> None:
    bot = Assistant(Store())
    bot.store.log = lambda **k: None
    if not FILE.exists():
        FILE.write_text(json.dumps(write(bot.store, random.Random(7)), ensure_ascii=False, indent=1), encoding="utf-8")
    data = json.loads(FILE.read_text(encoding="utf-8"))
    pool, rows = set(bot.store.docs), []                  # tout le corpus, dont le calcul des vecteurs est terminé
    bot.search.filter_docs = lambda f: pool
    for n, x in enumerate(data["questions"]):
        t = time.time()
        res = bot.search.search(x["q"], pool, 5) if not hasattr(bot, "find") else bot.find(x["q"], pool, 5)
        docs = [h.chunk["doc_id"] for h in res.hits]
        row = {"sens": f"{x['question']}->{x['rapport']}", "rang": docs.index(x["doc"]) + 1 if x["doc"] in docs else 0, "page": any(h.chunk["doc_id"] == x["doc"] and x["pages"][0] - 1 <= h.page <= x["pages"][1] + 1 for h in res.hits),
               "trouve": res.found, "score": round(res.best, 3), "rapports": len(set(docs)), "s": round(time.time() - t, 1)}
        if answers:
            getattr(bot, "_said", {}).clear()             # la durée compte aussi la traduction
            r = run(bot, x["q"], f"b{n}")
            row |= {"refus": bool(r["refus"]), "cite": x["doc"] in [s["doc_id"] for s in r["sources"]], "duree": round(r["duree"], 1), "confiance": r.get("confiance"), "texte": r["texte"]}
        rows.append(row)
        print(n + 1, {k: v for k, v in row.items() if k != "texte"}, x["q"][:70])
    n = len(rows)
    bilan = {"etape": label, "hit@5": f"{sum(r['rang'] > 0 for r in rows)}/{n}", "hit@1": f"{sum(r['rang'] == 1 for r in rows)}/{n}", "page@5": f"{sum(r['page'] for r in rows)}/{n}",
             "autre_langue@5": f"{sum(r['rang'] > 0 for r in rows if r['sens'][:2] != r['sens'][-2:])}/{sum(r['sens'][:2] != r['sens'][-2:] for r in rows)}", "recherche_mediane_s": sorted(r["s"] for r in rows)[n // 2]}
    if answers:
        bilan |= {"rapport_cite": f"{sum(r['cite'] for r in rows)}/{n}", "refus": sum(r["refus"] for r in rows), "duree_mediane_s": sorted(r["duree"] for r in rows)[n // 2]}
    print(json.dumps(bilan, ensure_ascii=False))
    with (ROOT / "eval" / "banc_resultats.json").open("a", encoding="utf-8") as f:
        f.write(json.dumps({**bilan, "detail": rows}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(next((a for a in sys.argv[1:] if not a.startswith("--")), "mesure"), "--reponses" in sys.argv)
