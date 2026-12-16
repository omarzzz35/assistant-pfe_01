"""Recherche à deux niveaux : les fiches trouvent le projet, les passages de pages donnent la réponse.
Sémantique + BM25 -> fusion RRF -> reranker -> seuil de refus."""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from dataclasses import dataclass, field

import numpy as np

from . import config as C
from .chunking import best_span, best_window
from .clients import embed, rerank
from .metadata import SPECIALITES
from .grades import WORDS
from .store import Store
from .text import AR, detect_lang, fold, name_key, same_name, same_person_word, skeleton, tokens

# mots des noms de personnes qui sont aussi des mots ordinaires
# mots après lesquels vient un nom de personne
PERSON_CUE = re.compile(r"(?:etudiants?|etudiante|eleves?|encadrants?|encadreur|superviseur|supervisor|student|auteur|author|monsieur|madame|mr|mme|dr|الطالب|الموطر|الاستاذ)$")
# prénoms courants : jamais suffisants pour reconnaître quelqu'un
FIRST = set(("mohamed mohammed ahmed amine aziz anis salah ali rayen louay hassen salem oussama ousema wafa lotfi khalil adel amira hechmi faicel faycel zied "
             "nader fedi iheb marwen marouan youssef ayoub yassine firas محمد احمد علي امين عزيز حسام ايمن اسامه سيف الدين med ahmad mahmoud islem islam aymen "
             "ayman bilel elyes ilyes omar amir amin hamza hatem karim khaled malek maher nour rami sami skander seif slim tarek wael wassim yahia yahya ala "
             "adem achref ghaith iyed moez montassar nidhal nizar sofien").split())
NOT_NAMES = set(tokens("projet rapport memoire drone systeme militaire reseau image robot chatbot application detection agriculture intelligent "
                       "commande surveillance traitement developpement plateforme solution unite champ tir langue signe anis")) | {"الموطر", "موطر", "المشرف", "مشرف", "يعمل", "تعمل", "الطالب"}


DULL = set(tokens("projet application développement conception système solution mise œuvre réalisation implémentation utilisation utilisant base basé grâce aide travers étude analyse "
                  "design implementation using based framework system setup web end personnalisé intelligent intelligente nouveau gestion"))


@dataclass
class Hit:
    chunk: dict
    score: float
    page: int = 0
    passage: str = ""
    span: tuple[int, int] = (0, 0)       # phrases retenues dans le passage indexé


@dataclass
class Result:
    hits: list[Hit] = field(default_factory=list)
    best: float = 0.0
    reranked: bool = False
    lang: str = "fr"

    @property
    def threshold(self) -> float:
        if not self.reranked:
            return C.REFUSE_COSINE
        return C.REFUSE_RERANK if self.lang == "fr" else C.REFUSE_RERANK_CROSS

    @property
    def found(self) -> bool:
        return bool(self.hits) and self.best >= self.threshold


PROJET = re.compile(r"\b(?:projets?|rapport|memoire|etude|project|report|thesis|study)\b|(?:ال)?(?:مشروع|تقرير|مذكره|دراسه)")


class Searcher:
    def __init__(self, store: Store):
        self.store = store
        self._cache: dict = {}

    def cached(self, key: str, build):
        """Valeur calculée une fois, puis refaite seulement quand le corpus change."""
        version = self.store.version
        if (hit := self._cache.get(key)) is None or hit[0] != version:
            hit = self._cache[key] = (version, build())
        return hit[1]

    # --- filtres (F8) ---
    def filter_docs(self, f: dict | None) -> set[int] | None:
        f = {k: v for k, v in (f or {}).items() if v and k in ("specialite", "annee", "type", "langue")}
        if not f:
            return None
        return {i for i, d in self.store.docs.items() if all(d[k] == v for k, v in f.items())}

    # --- personnes ---
    def _names(self) -> dict:
        """Index des noms, refait quand le corpus change : mot -> personnes, sans relire 1 500 fiches par question."""
        def build():
            persons, by_part, owners = [], {}, {}
            for i, d in self.store.docs.items():
                for kind in ("auteurs", "encadrants"):
                    for person in d[kind]:
                        parts = [p for p in re.split(r"[\s\-]+", fold(person)) if len(p) > 2 and p not in ("ben", "bel", "haj", "بن")]
                        for p in parts:
                            by_part.setdefault(p, []).append(len(persons))
                            owners.setdefault(p, set()).add(" ".join(sorted(parts)))
                        persons.append((kind, i, parts))
            return {"persons": persons, "by_part": by_part, "owners": {p: len(o) for p, o in owners.items()}}
        return self.cached("names", build)

    def people(self, text: str, role: str = "", loose: bool = False) -> tuple[set[int], set[int], list[str]]:
        """Documents dont un auteur / un encadrant est nommé dans le texte."""
        words = [w for w in re.findall(r"[^\W\d_]{3,}", text) if fold(w) not in NOT_NAMES and fold(w) not in WORDS and tokens(w)]
        found: dict[str, dict[int, set[str]]] = {"auteurs": {}, "encadrants": {}}
        if not words:
            return set(), set(), []
        idx = self._names()
        match = {w: {p for p in idx["by_part"] if same_name(w, p)} for w in dict.fromkeys(words)}
        common = self._common([w for w in match if match[w]])
        subject, few, titled = self._subjects(), len(words) <= 6, {}

        def plain(hit: set[str]) -> bool:
            """Mots de la langue, pas un nom : « المؤسسة العسكرية » lu comme auteur d'une fiche mal extraite, « moteur muni d'une hélice »."""
            ordinary = lambda w: fold(w) not in FIRST and bool(subject & set(tokens(w)))
            if all(w in common and ordinary(w) for w in hit):
                return True
            key = frozenset(fold(w) for w in hit)
            if few or any(w in FIRST for w in key):
                return False
            if key not in titled:                                # question longue dont ces mots viennent d'un titre
                titled[key] = any(key <= t for t in self._titles())
            return titled[key] or all(w[0].islower() and w.isascii() and ordinary(w) for w in hit)

        near = {n for parts in match.values() for p in parts for n in idx["by_part"][p]}
        for n in near:
            kind, i, parts = idx["persons"][n]
            hit = {w for w in match if any(p in match[w] for p in parts)}
            need = 2 if len(parts) > 1 else 1
            # un patronyme seul suffit s'il n'est ni un prénom courant, ni un mot courant du corpus
            strong = loose or len(hit) >= need or any(p in match[w] and w not in common and self._rare(p) for w in hit for p in parts)
            if hit and strong and not (not loose and plain(hit)):
                found[kind].setdefault(i, set()).update(hit)
        # la même personne dans l'autre alphabet : « نبيل الزفراني » et « Nabil Zafrani ». Deux mots du nom sont exigés.
        for a, b in self._pairs(text):
            if a in match and b in match and len(self._common([a, b])) < 2:
                for n in self._skeletons().get(skeleton(a), set()) & self._skeletons().get(skeleton(b), set()):
                    kind, i, parts = idx["persons"][n]
                    if bool(AR.match(parts[0])) != bool(AR.match(a)):
                        found[kind].setdefault(i, set()).update((a, b))
        out = []
        for kind in ("auteurs", "encadrants"):
            best = max((len(v) for v in found[kind].values()), default=0)
            out.append({i for i, v in found[kind].items() if len(v) == best})
        # « Salma Zafrani » nomme l'auteur : un encadrant qui ne partage que le prénom ne compte pas
        top = [max((len(found[k][i]) for i in ids), default=0) for k, ids in zip(found, out)]
        if not role and top[0] != top[1]:
            out[top.index(min(top))] = set()
        names = sorted({w for kind, ids in zip(found, out) for i in ids for w in found[kind][i]})
        if role == "auteur" and out[0]:
            return out[0], set(), names
        if role == "encadrant" and out[1]:
            return set(), out[1], names
        return out[0], out[1], names

    def _skeletons(self) -> dict[str, set[int]]:
        def build():
            skel: dict[str, set[int]] = {}
            for n, (_, _, parts) in enumerate(self._names()["persons"]):
                for p in parts:
                    skel.setdefault(skeleton(p), set()).add(n)
            return skel
        return self.cached("skel", build)

    @staticmethod
    def _pairs(text: str) -> list[tuple[str, str]]:
        """Deux mots qui se suivent et peuvent former un nom écrit dans l'autre alphabet."""
        words = [(m[0], m.start(), m.end()) for m in re.finditer(r"[^\W\d_]{3,}", text)]
        out = []
        for (a, _, i), (b, j, _) in zip(words, words[1:]):
            if re.fullmatch(r"[\s\-]*(?:(?:ben|bel|el|al|بن|ال)[\s\-]*)?", text[i:j], re.I) and not {fold(a), fold(b)} & NOT_NAMES and a.isupper() == b.isupper():      # « suivi GPS » n'est pas un nom
                ka, kb = skeleton(a), skeleton(b)
                if min(len(ka), len(kb)) >= 2 and len(ka) + len(kb) >= 4 and ka != kb:
                    out.append((a, b))
        return out

    def rescript(self, text: str) -> str:
        """Nom écrit dans l'autre alphabet que les fiches : « سلمى الزفراني » devient « Salma Zafrani ». Seulement si une seule personne correspond."""
        idx, skel = self._names(), self._skeletons()
        for a, b in self._pairs(text):
            if len(self._common([a, b])) == 2:                   # « الأمن القومي » : deux mots courants, pas un nom
                continue
            ka, kb, i = skeleton(a), skeleton(b), text.index(a)
            j = text.index(b, i + len(a)) + len(b)
            other = not AR.match(a)                              # la fiche doit être dans l'autre écriture
            found = {}
            for n in skel.get(ka, set()) & skel.get(kb, set()):
                parts = idx["persons"][n][2]
                x = [p for p in parts if skeleton(p) == ka]
                y = [p for p in parts if skeleton(p) == kb and p not in x[:1]]
                if x and y and bool(AR.match(x[0])) == other:
                    found.setdefault((name_key(x[0]), name_key(y[0])), (x[0], y[0]))
            of = lambda w: {n for p, ns in idx["by_part"].items() if same_name(fold(w), p) for n in ns}
            if not found or of(a) & of(b):
                continue                                         # inconnu, ou déjà écrit comme dans les fiches
            names = list(found.values())
            if all(same_name(x, names[0][0]) and same_name(y, names[0][1]) for x, y in names):
                return text[:i] + " ".join(w if AR.match(w) else w.capitalize() for w in names[0]) + text[j:]
        return text

    def _subjects(self) -> set[str]:
        """Mots des titres et des mots-clés : « guerre » y est un sujet, même si quelqu'un porte ce nom."""
        def build():
            words: set[str] = set()
            for d in self.store.docs.values():
                own = set(tokens(" ".join(d["auteurs"] + d["encadrants"])))
                words |= set(tokens(" ".join([d["titre"], *d["mots_cles"]]))) - own
            return words
        return self.cached("subj", build)

    def _titles(self) -> list[set[str]]:
        own = lambda d: {w for p in d["auteurs"] + d["encadrants"] for w in re.findall(r"\w+", fold(p))}
        return self.cached("tit", lambda: [set(re.findall(r"\w+", fold(d["titre"]))) - own(d) for d in self.store.docs.values()])

    def stranger(self, text: str, skip: set[str]) -> tuple[str, list[tuple[str, str, int]]] | None:
        """Personne nommée dans la question mais absente des fiches : (nom, personnes au nom proche). None si tout va bien.
        « Nabil Karoumi » ne doit jamais être pris pour Nabil Karouch."""
        idx = self._names()
        text = re.sub(r"[\"«“][^\"»”]{25,}[\"»”]", " ", text)                      # un titre entre guillemets n'est pas un nom
        known = lambda w: [p for p in idx["by_part"] if same_name(w, p)]
        subject = self._subjects()
        runs, run, cue = [], [], False
        words = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?|[^\w\s]", text)
        for n, w in enumerate(words + ["."]):
            f = fold(w)
            ok = bool(re.match(r"[^\W\d_]{2,}$", w)) and f not in skip and f not in NOT_NAMES and bool(tokens(w) or f in ("ben", "bel", "el", "al"))
            if ok:
                seen = max(self.store.df(tokens(w)).values(), default=0)
                capital = w[0].isupper() and n > 0
                ok = f in ("ben", "bel", "el", "al") and bool(run) or f in FIRST or capital or seen <= 2 or (not subject & set(tokens(w)) and bool(known(f)))
            if ok:
                run.append(w)
                continue
            if run:
                runs.append((run, cue))
            run, cue = [], bool(PERSON_CUE.match(f))
        rare = lambda w: any(self._rare(p) for p in known(fold(w)))
        people = {}
        for kind, i, parts in idx["persons"]:
            people.setdefault(tuple(parts), []).append((kind, i))
        bad = None
        for run, cue in runs:
            core = [w for w in run if len(w) > 2 and fold(w) not in ("ben", "bel")]
            if not core or not (cue or len(core) > 1 and any(known(fold(w)) for w in core)):
                continue
            if len(core) > 1 and any(all(fold(w) in t for w in core) for t in self._titles()):
                continue                                         # « Jebel Chaanbi » : un lieu cité dans un titre
            if not cue and any(re.match(r"[وفبك]?ال|لل", w) and not known(fold(w)) for w in core):
                continue                                         # « للمستودع الخلفي » : un nom commun avec son article
            match = {w: set(known(fold(w))) for w in core}
            best, who = 0, []
            for parts in people:
                hit = [w for w in core if match[w] & set(parts)]
                if len(hit) == len(core) or (len(hit) >= 2 and any(rare(w) for w in hit)):
                    return None                              # bien connue des fiches
                if hit and any(rare(w) for w in hit):
                    who.append((len(hit), SequenceMatcher(None, " ".join(sorted(fold(" ".join(core)).split())), " ".join(sorted(parts))).ratio(), parts))
            if not who:
                key = " ".join(sorted(fold(" ".join(core)).split()))
                who = [(0, r, parts) for parts in people if (r := SequenceMatcher(None, key, " ".join(sorted(parts))).ratio()) >= 0.72]
            near = []
            for _, _, parts in sorted(who, key=lambda x: (-x[0], -x[1]))[:5]:
                kind, i = people[parts][0]
                name = next((p for p in self.store.docs[i][kind] if [x for x in re.split(r"[\s\-]+", fold(p)) if len(x) > 2 and x not in ("ben", "bel", "haj", "بن")] == list(parts)), " ".join(parts))
                near.append((name, kind, len(people[parts])))
            bad = bad or (" ".join(run), near)
        return bad

    def persons(self, kind: str, ids: set[int], names: list[str]) -> list[tuple[str, list[int]]]:
        """Personnes nommées, une entrée par personne : « Ramzi Jridi » et « Mohamed Ramzi Jeridi » n'en font qu'une."""
        cut = lambda p: [x for x in re.split(r"[\s\-]+", fold(p)) if len(x) > 2]
        near = lambda a, b: sum(any(same_person_word(x, y) for y in b) for x in a)
        groups: list[dict] = []
        rows = [(p, cut(p), i) for i in ids for p in self.store.docs[i][kind]]
        rows = [(p, w, i, near([fold(n) for n in names], w)) for p, w, i in rows]
        best = max((r[3] for r in rows), default=0)
        for person, parts, i, hit in sorted(rows, key=lambda r: -len(r[1])):
            if not hit or hit < best:
                continue
            for g in groups:
                if near(parts, g["parts"]) == len(parts) and (len(parts) > 1 or len(g["parts"]) == 1):
                    break
            else:
                g = {"parts": parts, "forms": [], "ids": set()}
                groups.append(g)
            g["forms"].append(person); g["ids"].add(i)
        docs = self.store.docs
        out = [(max(set(g["forms"]), key=lambda n: (g["forms"].count(n), n)), sorted(g["ids"], key=lambda i: (-int(docs[i]["annee"][:4] or 0), docs[i]["titre"]))) for g in groups]
        return sorted(out, key=lambda x: (-len(x[1]), x[0]))

    @staticmethod
    def named(person: str, names: list[str]) -> int:
        """Combien des mots cités se retrouvent dans ce nom."""
        parts = [w for w in re.split(r"[\s\-]+", fold(person)) if len(w) > 2]
        return sum(any(same_person_word(fold(n), p) for p in parts) for n in names)

    @staticmethod
    def same_person(a: str, b: str) -> bool:
        x, y = sorted(([w for w in re.split(r"[\s\-]+", fold(n)) if len(w) > 2] for n in (a, b)), key=len)
        return bool(x) and all(any(same_person_word(w, v) for v in y) for w in x)

    def _common(self, words: list[str]) -> set[str]:
        """Mots du langage courant qui sont aussi des noms : « سلامة », « guerre », « marine »."""
        limit = max(40, 0.004 * len(self.store.ids))
        return {w for w in words if any(n > limit for n in self.store.df(tokens(w)).values())}

    def _rare(self, part: str) -> bool:
        return part not in FIRST and self._names()["owners"].get(part, 0) <= 14

    # --- moteurs ---
    def _dense(self, qv: np.ndarray, mask: np.ndarray | None, limit: int) -> tuple[list[int], dict[int, float]]:
        st = self.store
        if not len(st.ids):
            return [], {}
        sims = st.vecs @ qv
        if mask is not None:
            sims = np.where(mask, sims, -1.0)
        k = min(limit, len(sims))
        top = np.argpartition(-sims, k - 1)[:k]
        top = top[np.argsort(-sims[top])]
        top = [i for i in top if sims[i] > 0]              # 0 : vecteur pas encore calculé
        return [int(st.ids[i]) for i in top], {int(st.ids[i]): float(sims[i]) for i in top}

    def search(self, query: str, doc_ids: set[int] | None = None, limit: int = C.CONTEXT_CHUNKS, also: tuple[str, ...] = ()) -> Result:
        """`also` : la même question dans d'autres langues, pour la recherche par mots et le choix du passage."""
        st = self.store
        if doc_ids is not None and not doc_ids or not len(st.ids):
            return Result()
        mask = None if doc_ids is None else np.isin(st.doc_of, list(doc_ids))
        qv = embed([query])[0]
        qt = tokens(query)
        dense, sims = self._dense(qv, mask, C.TOP_EACH)
        others = [x for x in (tokens(a) for a in also) if x and x != qt]
        sparse = [st.bm25(x, C.TOP_EACH, doc_ids) for x in (qt, *others)]
        fused: dict[int, float] = {}
        for ranking in (dense, *sparse):
            for rank, cid in enumerate(ranking, 1):
                fused[cid] = fused.get(cid, 0.0) + 1 / (C.RRF_K + rank)
        order = sorted(fused, key=fused.get, reverse=True)[:C.RERANK_CANDIDATES]
        chunks = st.chunks(order)
        idf = st.idf(list(dict.fromkeys(qt + [t for x in others for t in x])))
        cap = C.MAX_PAR_RAPPORT if doc_ids is None or len(doc_ids) > 1 else 0
        hits = []
        for cid in order:
            segs = chunks[cid]["segments"]
            i, j, peak = best_span(segs, idf, C.CONTEXT_WORDS, tokens)
            hits.append(Hit(chunks[cid], sims.get(cid, 0.0), segs[peak][0], " ".join(t for _, t in segs[i:j]), (i, j)))
        scores = rerank(query, [self._doc_head(h) + h.passage for h in hits])
        if scores is None:
            # secours : cosinus réel, départagé par la fusion
            pos = {int(c): i for i, c in enumerate(st.ids)}
            for h in hits:
                h.score = float(st.vecs[pos[h.chunk["id"]]] @ qv)
            best = max((h.score for h in hits), default=0.0)
            hits.sort(key=lambda h: -(h.score + 6 * fused[h.chunk["id"]]))
            return Result(self._select(hits, limit, cap), best, False)
        for h, s in zip(hits, scores):
            h.score = s
        hits.sort(key=lambda h: -h.score)
        best = hits[0].score if hits else 0.0
        keep = [h for h in hits if h.score >= max(0.02, best * 0.12)]
        return Result(self._select(keep, limit, cap), best, True, detect_lang(query))

    def widen(self, h: Hit, words: int) -> list[tuple[int, str]]:
        """Phrases du passage trouvé, complétées par celles d'avant et d'après, même si elles sont dans le passage voisin de l'index."""
        st, segs, (i, j) = self.store, h.chunk["segments"], h.span
        if words <= 0 or h.chunk["kind"] == "fiche" or not j:
            return segs[i:j] if j else [(h.page, h.passage)]
        at = int(np.flatnonzero(st.ids == h.chunk["id"])[0])
        near = [int(st.ids[k]) for k in (at - 1, at + 1) if 0 <= k < len(st.ids) and st.doc_of[k] == h.chunk["doc_id"] and st.kinds[k] != "fiche"]
        got = st.chunks(near)
        before = [s for c in near if c < h.chunk["id"] for s in got[c]["segments"]] + segs[:i]
        after = segs[j:] + [s for c in near if c > h.chunk["id"] for s in got[c]["segments"]]
        head, tail, n = [], [], 0
        for s in reversed(before):
            n += len(s[1].split())
            if n > words:
                break
            head.insert(0, s)
        n = 0
        for s in after:
            n += len(s[1].split())
            if n > words:
                break
            tail.append(s)
        return head + segs[i:j] + tail

    def _doc_head(self, h: Hit) -> str:
        d = self.store.docs[h.chunk["doc_id"]]
        return f"{d['titre']} ({', '.join(d['auteurs'])}). "

    @staticmethod
    def _select(hits: list[Hit], limit: int, cap: int = 0) -> list[Hit]:
        """Évite les passages presque identiques (résumé répété dans la fiche, l'abstract…) et plus de `cap` passages d'un même rapport."""
        out: list[Hit] = []
        for h in hits:
            if cap and sum(o.chunk["doc_id"] == h.chunk["doc_id"] for o in out) >= cap:
                continue
            a = set(tokens(h.passage))
            if any(h.chunk["doc_id"] == o.chunk["doc_id"] and len(a & set(tokens(o.passage))) > 0.7 * min(len(a), len(set(tokens(o.passage)))) for o in out):
                continue
            out.append(h)
            if len(out) == limit:
                break
        return out

    # --- niveau 1 : fiches ---
    def cards(self, topic: str, doc_ids: set[int] | None = None, limit: int = C.CARD_CANDIDATES) -> list[tuple[int, float, bool, float]]:
        """(document, score, reranké, score de base) classés par pertinence du sujet."""
        st = self.store
        mask = st.kinds == "fiche"
        if doc_ids is not None:
            mask = mask & np.isin(st.doc_of, list(doc_ids))
        if not mask.any():
            return []
        qv = embed([topic])[0]
        ids, sims = self._dense(qv, mask, 24)
        qt = tokens(topic)
        sparse = st.bm25(qt, 24, doc_ids, cards=True)
        fused: dict[int, float] = {}
        for ranking in (ids, sparse):
            for rank, cid in enumerate(ranking, 1):
                fused[cid] = fused.get(cid, 0) + 1 / (C.RRF_K + rank)
        order = sorted(fused, key=fused.get, reverse=True)[:C.CARD_CANDIDATES]
        chunks = st.chunks(order)
        idf = st.idf(qt)
        texts = []
        for c in order:
            segs = chunks[c]["segments"]
            extra = best_window([(0, s) for s in re.split(r"(?<=[.!?])\s+", segs[1][1])], idf, 70, tokens)[1] if len(segs) > 1 else ""
            texts.append(segs[0][1] + " " + extra)
        base = []                     # cosinus, plus un bonus si la fiche contient les mots du sujet
        for c, t in zip(order, texts):
            have = set(tokens(t))
            cover = sum(idf[w] for w in set(qt) if w in have) / (sum(idf.values()) or 1)
            base.append(sims.get(c, 0.0) + 0.25 * cover * (cover > 0.45))
        scores = rerank(topic, texts)
        docs = [chunks[c]["doc_id"] for c in order]
        if scores is None:
            rows = [(d, b, False, b) for d, b in zip(docs, base)]
        else:
            rows = [(d, s, True, b) for d, s, b in zip(docs, scores, base)]
        rows.sort(key=lambda r: -(r[1] + (r[3] if r[2] else 0)))
        return rows[:limit]

    def relevant_cards(self, topic: str, doc_ids: set[int] | None = None) -> list[int]:
        rows = self.cards(topic, doc_ids)
        if not rows:
            return []
        if rows[0][2]:
            if max(r[1] for r in rows) < 0.15:
                return []
            return [d for d, s, _, b in rows if s >= 0.3 or (s >= 0.03 and b >= C.REFUSE_COSINE)]
        best = rows[0][1]
        return [d for d, s, *_ in rows if s >= best - 0.12] if best >= C.REFUSE_COSINE else []

    def _card_words(self) -> tuple[dict, dict, dict]:
        """Mots de chaque fiche, refaits quand le corpus change."""
        def build():
            docs = self.store.docs
            cards = {i: set(tokens(" ".join([d["titre"], " ".join(d["mots_cles"]), d["resume"]]))) for i, d in docs.items()}
            core = {i: set(tokens(d["titre"] + " " + " ".join(d["mots_cles"]))) - DULL for i, d in docs.items()}
            df: dict[str, int] = {}
            for s in cards.values():
                for t in s:
                    df[t] = df.get(t, 0) + 1
            return cards, core, df
        return self.cached("cards", build)

    def plain(self) -> dict[int, tuple[str, str]]:
        """Titre et fiche entière de chaque rapport, en minuscules sans accents."""
        return self.cached("plain", lambda: {i: (fold(d["titre"]), fold(" ".join([d["titre"], *d["mots_cles"], d["resume"]]))) for i, d in self.store.docs.items()})

    def _title_words(self) -> tuple[dict[int, set[str]], dict[str, float]]:
        """Mots de chaque titre, et poids de chaque mot : rare dans les titres, il désigne mieux un projet."""
        def build():
            words = {i: set(tokens(d["titre"])) for i, d in self.store.docs.items()}
            df = Counter(t for s in words.values() for t in s)
            return words, {t: float(np.log(1 + len(words) / n)) for t, n in df.items()}
        return self.cached("title_words", build)

    def project(self, q: str) -> set[int]:
        """Projet désigné par son titre dans la question (« … dans le projet sur la conception d'un tour CNC ») : sa recherche se fait dans ce rapport."""
        words, w = self._title_words()
        asked, need = set(tokens(q)), 0.6 if PROJET.search(fold(q)) else 0.75
        heavy = lambda s: sum(w[t] for t in s)
        rows = [(i, s & asked, heavy(s & asked) / heavy(s)) for i, s in words.items() if len(s & asked) >= 3]
        best = max(((c * heavy(s), s) for _, s, c in rows if c >= need), default=None, key=lambda r: r[0])
        return {i for i, s, c in rows if s >= best[1] and c >= 0.4} if best else set()      # titres presque identiques : tous sont consultés

    def warm(self) -> None:
        for build in (self._names, self._skeletons, self._subjects, self._titles, self._card_words, self._title_words, self.plain):
            build()

    # --- F6 : documents proches ---
    def similar(self, doc_id: int, limit: int = 4) -> list[dict]:
        st = self.store
        mask = st.kinds == "fiche"
        idx = np.flatnonzero(mask)
        me = next((i for i in idx if st.doc_of[i] == doc_id), None)
        if me is None:
            return []
        sims = st.vecs[idx] @ st.vecs[me]
        ref = st.docs[doc_id]
        order = np.argsort(-sims)
        cards, core, df = self._card_words()
        n = len(cards)
        # sigles et noms de technologies de la fiche de référence : ESP32, YOLOv8, MQTT, FastAPI…
        tech = {t for w in re.findall(r"\b\w*[A-Z0-9]\w*[A-Z0-9]\w*\b", ref["resume"]) for t in tokens(w)} - DULL
        rows = []
        for k in order[:60]:
            s, d = sims[k], int(st.doc_of[idx[k]])
            if d == doc_id or s <= 0:
                continue
            other = st.docs[d]
            mentors = [a for a in ref["encadrants"] for b in other["encadrants"] if _same_person(a, b)]
            shared = [t for t in cards[d] & cards[doc_id] if df[t] <= max(3, n * 0.4) and len(t) > 2 and not t.isdigit()]
            common = sorted((t for t in shared if t in core[d] or t in core[doc_id] or t in tech), key=lambda t: (-((t in core[d]) + (t in core[doc_id]) + (t in tech)), df[t]))
            rows.append((float(s) + 0.02 * bool(mentors) + 0.004 * min(len(common), 8), float(s), d, mentors, common))
        rows.sort(key=lambda r: -r[0])
        out = []
        for _, s, d, mentors, common in rows[:limit]:
            words = _surface(common, st.docs[d])[:5]
            out.append({"doc_id": d, "proximite": round(100 * s), "termes": words, "encadrants": list(dict.fromkeys(mentors)), "specialite": SPECIALITES[st.docs[d]["specialite"]]})
        return out


def _same_person(a: str, b: str) -> bool:
    pa, pb = a.split(), b.split()
    return sum(any(same_name(x, y) for y in pb) for x in pa) >= 2


def _surface(stems: list[str], doc: dict) -> list[str]:
    """Retrouve la forme lisible d'un terme racinisé dans la fiche citée."""
    text = " ".join([doc["titre"], " ".join(doc["mots_cles"]), doc["resume"]])
    forms: dict[str, str] = {}
    for w in re.findall(r"[\w\-]{3,}", text):
        for t in tokens(w):
            forms.setdefault(t, w)
    seen, out = set(), []
    for s in stems:
        w = forms.get(s)
        if w and fold(w) not in seen:
            seen.add(fold(w))
            out.append(w)
    return out
