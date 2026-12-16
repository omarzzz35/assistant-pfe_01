"""Contrôle automatique des questions « personne + sujet », sur des personnes tirées au hasard dans les fiches.

    python scripts/evaluer_personnes.py [nombre] [graine]

Aucune question n'est écrite d'avance : noms, grades et tournures sont combinés au hasard. Le modèle de langue n'est pas appelé,
on vérifie à quels rapports la réponse puisera. Faute grave : répondre avec le rapport de quelqu'un d'autre."""
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
from app.answer import Assistant  # noqa: E402
from app.store import Store  # noqa: E402
from app.text import fold, same_name  # noqa: E402

ASK = ["quelle est la technologie utilisée par {n} ?", "quels capteurs utilise {n} dans son projet ?", "quel algorithme a utilisé {n} ?", "quels résultats a obtenus {n} ?", "quelle est la problématique du projet de {n} ?",
       "explique la méthode de {n}", "what technology did {n} use?", "quelles sont les limites du travail de {n} ?", "{n} a utilisé quel langage ?"]
CARD = ["qui a encadré {n} ?", "quel est le sujet de {n} ?", "sur quoi a travaillé {n} ?", "résume le rapport de {n}", "avec qui a travaillé {n} ?", "who supervised {n}?"]
MENTOR = ["quels projets a encadrés {n} ?", "qui travaille avec l'encadrant {n} ?", "rapports encadrés par {n}"]
RANK = ["", "", "sous-lieutenant ", "Sous Lt ", "S/Lt ", "lieutenant ", "Cne ", "commandant ", "le colonel ", "élève officier ", "sous-lieutnant "]
FORM = [str, str.lower, str.upper, lambda n: " ".join(reversed(n.split()))]


def main(count: int, seed: int) -> None:
    rnd = random.Random(seed)
    bot = Assistant(Store())
    docs = bot.store.docs
    bot.store.log = lambda **k: None
    seen: dict = {}

    def stop(*a, **k):                                   # à la place de la rédaction : les documents transmis au modèle
        ctx = a[4]
        seen["docs"] = {c[0] for c in ctx}
        yield {"type": "delta", "text": "…"}
    bot._generate = stop
    latin = lambda p: p.isascii() or all(ord(c) < 0x250 for c in p)
    people = {k: sorted({p for d in docs.values() for p in d[k] if 2 <= len(p.split()) <= 4 and min(map(len, p.split())) > 2}) for k in ("auteurs", "encadrants")}
    lat = [p for p in people["auteurs"] if latin(p)]
    owns = lambda p, kinds=("auteurs", "encadrants"): {i for i, d in docs.items() for k in kinds for q in d[k] if bot.search.same_person(p, q)}
    score, wrong = Counter(), []
    for k in range(count):
        case = rnd.choice(["sujet", "sujet", "fiche", "encadrant", "inconnu", "inconnu"])
        if case == "inconnu":                            # prénom d'une personne, nom d'une autre : cette personne n'existe pas
            while True:
                name = f"{rnd.choice(lat).split()[0]} {rnd.choice(lat).split()[-1]}"
                a, b = fold(name).split()
                if a != b and not any(any(same_name(a, w) for w in fold(p).split()) and any(same_name(b, w) for w in fold(p).split()) for d in docs.values() for p in d["auteurs"] + d["encadrants"]):
                    break
            right = set()
        else:
            name = rnd.choice(people["encadrants"] if case == "encadrant" else people["auteurs"])
            right = owns(name)
        q = rnd.choice({"sujet": ASK, "fiche": CARD, "encadrant": MENTOR, "inconnu": ASK + CARD}[case]).format(n=rnd.choice(RANK if latin(name) else [""]) + rnd.choice(FORM if latin(name) else [str])(name))
        seen.clear()
        out = list(bot.ask(q, sid=f"{seed}-{k}"))
        used = seen.get("docs") or {s["doc_id"] for e in out if e["type"] == "sources" for s in e["sources"]}
        text = "".join(e.get("text", "") for e in out if e["type"] == "delta")
        if case == "inconnu":
            res = "juste" if out[-1]["refus"] else "GRAVE"
        elif used - right:
            res = "GRAVE"
        else:
            res = "juste" if used else "refus à tort"
        score[case, res] += 1
        if res != "juste":
            wrong.append((res, case, q, out[-1]["route"], text[:110].replace("\n", " "), [docs[i]["auteurs"] for i in list(used - right)[:2]]))
    for case in ("sujet", "fiche", "encadrant", "inconnu"):
        row = {r: n for (c, r), n in score.items() if c == case}
        print(f"{case:10} {row}")
    for w in sorted(wrong)[:40]:
        print(*w, sep=" | ")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 120, int(sys.argv[2]) if len(sys.argv) > 2 else 1)
