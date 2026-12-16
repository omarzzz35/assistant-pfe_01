"""Stockage dans un seul fichier SQLite : documents, passages, index plein texte (BM25 de FTS5)
et vecteurs. Les vecteurs sont chargés en mémoire : produit scalaire exact, sans base externe.

Un passage sans vecteur (`vec` vide) est déjà trouvable par mots-clés : tout le corpus est interrogeable
dès la lecture des fichiers, la recherche par le sens se complète ensuite."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

import numpy as np

from . import config as C

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY, path TEXT UNIQUE, sha TEXT UNIQUE, cote TEXT UNIQUE, titre TEXT, auteurs TEXT, encadrants TEXT,
  annee TEXT, type TEXT, specialite TEXT, langue TEXT, mots_cles TEXT, resume TEXT, resume_page INTEGER,
  pages INTEGER, a_verifier TEXT, pages_vides TEXT, pages_ocr TEXT, approx INTEGER DEFAULT 0, empreinte BLOB, ajoute TEXT DEFAULT CURRENT_TIMESTAMP, grades TEXT);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, doc_id INTEGER REFERENCES docs(id) ON DELETE CASCADE, kind TEXT, section TEXT,
  page_start INTEGER, page_end INTEGER, segments TEXT, vec BLOB);
CREATE INDEX IF NOT EXISTS ix_chunks_doc ON chunks(doc_id);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(tok, content='', contentless_delete=1, tokenize="unicode61");
CREATE INDEX IF NOT EXISTS ix_chunks_todo ON chunks(doc_id) WHERE vec IS NULL;
-- inventaire du dossier source : chaque fichier y figure, même écarté (doublon, variante, hors périmètre, erreur)
CREATE TABLE IF NOT EXISTS fichiers(
  path TEXT PRIMARY KEY, stamp TEXT, sha TEXT, statut TEXT, doc_id INTEGER, note TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_fichiers_sha ON fichiers(sha);
-- corrections faites à la main : gardées même si le document est réindexé
CREATE TABLE IF NOT EXISTS corrections(sha TEXT PRIMARY KEY, champs TEXT, quand TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS usage(
  id INTEGER PRIMARY KEY, quand TEXT DEFAULT CURRENT_TIMESTAMP, langue TEXT, route TEXT, refus INTEGER, duree REAL, premier REAL, docs TEXT, avis INTEGER);
"""
_JSON = ("auteurs", "encadrants", "mots_cles", "a_verifier", "pages_vides", "pages_ocr", "grades")


class Store:
    def __init__(self, path: Path = C.DB_PATH):
        self.path = path
        self.version = 0
        self._df: tuple[int, dict[str, int]] = (-1, {})
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=60)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA cache_size=-200000")      # 200 Mo d'index gardés en mémoire
        self.db.executescript(SCHEMA)
        if "grades" not in {r[1] for r in self.db.execute("PRAGMA table_info(docs)")}:      # index créé avant l'ajout de ce champ
            self.db.execute("ALTER TABLE docs ADD COLUMN grades TEXT")
        # statistiques : connexion à part, qui n'attend presque pas. Une indexation en cours ne doit jamais retarder une réponse.
        self.notes = sqlite3.connect(path, check_same_thread=False, timeout=0.2)
        self.notes_lock, self.waiting = threading.Lock(), []
        self.reload()

    def reload(self) -> None:
        with self.lock:
            docs = {}
            for r in self.db.execute("SELECT * FROM docs ORDER BY id"):
                d = dict(r)
                d.pop("empreinte")
                for k in _JSON:
                    d[k] = json.loads(d[k] or ("{}" if k == "grades" else "[]"))
                docs[d["id"]] = d
            rows = self.db.execute("SELECT id, doc_id, kind, vec IS NOT NULL FROM chunks ORDER BY id").fetchall()
            ids = np.array([r[0] for r in rows], dtype=np.int64)
            has = np.array([r[3] for r in rows], dtype=bool)
            vecs = np.zeros((len(rows), C.EMBED_DIM), np.float32)
            at = 0
            for cid, vec in self.db.execute("SELECT id, vec FROM chunks WHERE vec IS NOT NULL ORDER BY id"):
                while at < len(ids) and ids[at] < cid:
                    at += 1
                if at < len(ids) and ids[at] == cid:
                    vecs[at] = np.frombuffer(vec, dtype=np.float16)
            self.docs, self.ids, self.vecs, self.has_vec = docs, ids, vecs, has
            self.doc_of = np.array([r[1] for r in rows], dtype=np.int64)
            self.kinds = np.array([r[2] for r in rows], dtype="U12")
            self.version += 1

    # --- écriture ---
    def next_cote(self, spec: str, annee: str) -> str:
        prefix = f"{spec or 'XX'}-{(annee or '0000')[-4:]}-"
        n = self.db.execute("SELECT COALESCE(MAX(CAST(substr(cote, ?) AS INTEGER)),0) FROM docs WHERE cote LIKE ?", (len(prefix) + 1, prefix + "%")).fetchone()[0]
        return f"{prefix}{n + 1:03d}"

    def add_document(self, info: dict, chunks: list[dict], vecs: np.ndarray | None = None) -> int:
        """Ajout atomique : soit le document entier est indexé, soit rien ne change. Sans `vecs`, les vecteurs sont calculés plus tard."""
        with self.lock, self.db:
            info = {**info, "cote": info.get("cote") or self.next_cote(info["specialite"], info["annee"])}
            row = {k: json.dumps(v, ensure_ascii=False) if k in _JSON else v for k, v in info.items()}
            cur = self.db.execute(f"INSERT INTO docs({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
            for c, v in zip(chunks, vecs if vecs is not None else [None] * len(chunks)):
                cid = self.db.execute("INSERT INTO chunks(doc_id,kind,section,page_start,page_end,segments,vec) VALUES(?,?,?,?,?,?,?)", (
                    cur.lastrowid, c["kind"], c["section"], c["page_start"], c["page_end"], json.dumps(c["segments"], ensure_ascii=False), None if v is None else v.astype(np.float16).tobytes())).lastrowid
                self.db.execute("INSERT INTO fts(rowid, tok) VALUES(?,?)", (cid, " ".join(c["tokens"])))
            return cur.lastrowid

    def remove_document(self, doc_id: int) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM fts WHERE rowid IN (SELECT id FROM chunks WHERE doc_id=?)", (doc_id,))
            self.db.execute("DELETE FROM docs WHERE id=?", (doc_id,))

    def todo(self, limit: int, kind: str = "") -> list[tuple[int, int]]:
        """Passages sans vecteur : fiches d'abord, puis documents les plus récents."""
        with self.lock:
            return [tuple(r) for r in self.db.execute(
                "SELECT c.id, c.doc_id FROM chunks c JOIN docs d ON d.id=c.doc_id WHERE c.vec IS NULL AND (?='' OR c.kind=?) "
                "ORDER BY c.kind<>'fiche', d.annee DESC, c.doc_id, c.id LIMIT ?", (kind, kind, limit))]

    def progress(self) -> tuple[int, int]:
        with self.lock:
            return tuple(self.db.execute("SELECT COUNT(vec), COUNT(*) FROM chunks").fetchone())

    def set_vectors(self, ids: list[int], vecs: np.ndarray) -> None:
        with self.lock, self.db:
            self.db.executemany("UPDATE chunks SET vec=? WHERE id=?", [(v.astype(np.float16).tobytes(), i) for i, v in zip(ids, vecs)])

    def update_card(self, doc_id: int, info: dict, segments: list, toks: list[str], vec: np.ndarray | None) -> None:
        """Correction du classement : métadonnées, fiche et index par mots-clés changent ensemble."""
        with self.lock, self.db:
            row = {k: json.dumps(v, ensure_ascii=False) if k in _JSON else v for k, v in info.items()}
            self.db.execute(f"UPDATE docs SET {','.join(k + '=?' for k in row)} WHERE id=?", (*row.values(), doc_id))
            cid = self.db.execute("SELECT id FROM chunks WHERE doc_id=? AND kind='fiche'", (doc_id,)).fetchone()[0]
            self.db.execute("UPDATE chunks SET segments=?, vec=? WHERE id=?", (json.dumps(segments, ensure_ascii=False), None if vec is None else vec.astype(np.float16).tobytes(), cid))
            self.db.execute("DELETE FROM fts WHERE rowid=?", (cid,))
            self.db.execute("INSERT INTO fts(rowid, tok) VALUES(?,?)", (cid, " ".join(toks)))

    def replace_document(self, doc_id: int, info: dict, chunks: list[dict]) -> None:
        """Relecture d'un document : même identifiant et même cote, passages et vecteurs refaits."""
        with self.lock, self.db:
            row = {k: json.dumps(v, ensure_ascii=False) if k in _JSON else v for k, v in info.items()}
            self.db.execute(f"UPDATE docs SET {','.join(k + '=?' for k in row)} WHERE id=?", (*row.values(), doc_id))
            self.db.execute("DELETE FROM fts WHERE rowid IN (SELECT id FROM chunks WHERE doc_id=?)", (doc_id,))
            self.db.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
            for c in chunks:
                cid = self.db.execute("INSERT INTO chunks(doc_id,kind,section,page_start,page_end,segments) VALUES(?,?,?,?,?,?)", (
                    doc_id, c["kind"], c["section"], c["page_start"], c["page_end"], json.dumps(c["segments"], ensure_ascii=False))).lastrowid
                self.db.execute("INSERT INTO fts(rowid, tok) VALUES(?,?)", (cid, " ".join(c["tokens"])))

    # --- inventaire ---
    def files(self) -> dict[str, dict]:
        with self.lock:
            return {r["path"]: dict(r) for r in self.db.execute("SELECT * FROM fichiers")}

    def set_file(self, path: str, stamp: str, sha: str, statut: str, doc_id: int | None = None, note: str = "") -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO fichiers(path,stamp,sha,statut,doc_id,note) VALUES(?,?,?,?,?,?)", (path, stamp, sha, statut, doc_id, note[:200]))

    def correction(self, sha: str) -> dict:
        with self.lock:
            r = self.db.execute("SELECT champs FROM corrections WHERE sha=?", (sha,)).fetchone()
        return json.loads(r[0]) if r else {}

    def set_correction(self, sha: str, champs: dict) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO corrections(sha,champs) VALUES(?,?)", (sha, json.dumps({**self.correction(sha), **champs}, ensure_ascii=False)))

    def known(self) -> dict[str, tuple[int, str]]:
        with self.lock:
            return {r["sha"]: (r["id"], r["path"]) for r in self.db.execute("SELECT id, sha, path FROM docs")}

    def set_path(self, doc_id: int, path: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE docs SET path=? WHERE id=?", (path, doc_id))

    # --- lecture ---
    def chunks(self, ids: list[int]) -> dict[int, dict]:
        if not ids:
            return {}
        with self.lock:
            rows = self.db.execute(f"SELECT id,doc_id,kind,section,page_start,page_end,segments FROM chunks WHERE id IN ({','.join('?' * len(ids))})", [int(i) for i in ids]).fetchall()
        return {r["id"]: {**dict(r), "segments": [tuple(s) for s in json.loads(r["segments"])]} for r in rows}

    def doc_chunks(self, doc_id: int) -> list[dict]:
        ids = [int(i) for i in self.ids[self.doc_of == doc_id]]
        got = self.chunks(ids)
        return [got[i] for i in ids]

    def bm25(self, toks: list[str], limit: int, doc_ids: set[int] | None = None, cards: bool = False) -> list[int]:
        toks = list(dict.fromkeys(toks))[:40]
        if not toks:
            return []
        match = " OR ".join('"' + t.replace('"', "") + '"' for t in toks)
        with self.lock:
            if doc_ids is None and not cards:
                return [r[0] for r in self.db.execute("SELECT rowid FROM fts WHERE fts MATCH ? ORDER BY bm25(fts) LIMIT ?", (match, limit))]
            # Le filtre se fait ici : dans la requête, SQLite relit l'index pour chaque rapport (6 s pour 100 rapports, 0,05 s ainsi).
            rows = self.db.execute("SELECT rowid FROM fts WHERE fts MATCH ? ORDER BY bm25(fts)", (match,)).fetchall()
        if not rows:
            return []
        found = np.array([r[0] for r in rows])
        order = np.argsort(self.ids)
        at = order[np.minimum(np.searchsorted(self.ids, found, sorter=order), len(order) - 1)]
        ok = self.ids[at] == found
        if cards:
            ok &= self.kinds[at] == "fiche"
        if doc_ids is not None:
            ok &= np.isin(self.doc_of[at], list(doc_ids))
        return [int(i) for i in found[ok][:limit]]

    def cards_with_all(self, toks: list[str]) -> set[int]:
        """Documents dont la fiche contient tous les mots donnés (au radical près) : décompte vérifiable."""
        if not toks:
            return set()
        match = " AND ".join('"' + t.replace('"', "") + '"' for t in dict.fromkeys(toks))
        with self.lock:
            return {r[0] for r in self.db.execute("SELECT doc_id FROM chunks WHERE kind='fiche' AND id IN (SELECT rowid FROM fts WHERE fts MATCH ?)", (match,))}

    def docs_with(self, tok: str) -> set[int]:
        """Documents dont le texte entier contient ce mot."""
        with self.lock:
            return {r[0] for r in self.db.execute("SELECT DISTINCT doc_id FROM chunks WHERE id IN (SELECT rowid FROM fts WHERE fts MATCH ?)", ('"' + tok.replace('"', "") + '"',))}

    def df(self, toks: list[str]) -> dict[str, int]:
        """Nombre de passages contenant chaque mot (gardé en mémoire : un mot courant coûte cher à compter)."""
        with self.lock:
            if self._df[0] != self.version:
                self._df = (self.version, {})
            seen = self._df[1]
            for t in set(toks) - seen.keys():
                seen[t] = self.db.execute("SELECT COUNT(*) FROM (SELECT 1 FROM fts WHERE fts MATCH ? LIMIT 20000)", ('"' + t.replace('"', "") + '"',)).fetchone()[0]
            return {t: seen[t] for t in toks}

    def idf(self, toks: list[str]) -> dict[str, float]:
        n = max(len(self.ids), 1)
        return {t: float(np.log(1 + (max(n - df, 0) + 0.5) / (df + 0.5))) for t, df in self.df(toks).items()}

    # --- statistiques d'usage (F11) : aucune question n'est enregistrée ---
    def log(self, **kw) -> int:
        return self._note("INSERT INTO usage(langue,route,refus,duree,premier,docs) VALUES(?,?,?,?,?,?)", (
            kw["langue"], kw["route"], int(kw["refus"]), kw["duree"], kw["premier"], json.dumps(kw["docs"])))

    def rate(self, usage_id: int, value: int) -> None:
        self._note("UPDATE usage SET avis=? WHERE id=?", (value, usage_id))

    def _note(self, sql: str, values: tuple) -> int:
        """Index occupé : la ligne est gardée et part avec la suivante (0 = pas encore de numéro)."""
        with self.notes_lock:
            self.waiting = [*self.waiting, (sql, values)][-500:]
            try:
                with self.notes:
                    for row in self.waiting:
                        last = self.notes.execute(*row).lastrowid
                self.waiting = []
                return last or 0
            except sqlite3.OperationalError:
                return 0

    def stats(self) -> dict:
        with self.lock:
            rows = [dict(r) for r in self.db.execute("SELECT * FROM usage ORDER BY id")]
        d = sorted(r["duree"] for r in rows)
        pick = lambda q: round(d[min(len(d) - 1, int(np.ceil(q * len(d))) - 1)], 2) if d else None
        count: dict[int, int] = {}
        for r in rows:
            for i in json.loads(r["docs"]):
                count[i] = count.get(i, 0) + 1
        by = lambda k: {str(v): sum(r[k] == v for r in rows) for v in sorted({r[k] for r in rows}, key=str)}
        top = sorted(count.items(), key=lambda x: -x[1])[:8]
        return {"questions": len(rows), "refus": sum(r["refus"] for r in rows), "mediane": pick(.5), "p95": pick(.95),
                "sous_10s": round(100 * sum(x < 10 for x in d) / len(d), 1) if d else None, "langues": by("langue"), "routes": by("route"),
                "avis": {"utile": sum(r["avis"] == 1 for r in rows), "inutile": sum(r["avis"] == -1 for r in rows)},
                "top": [{"titre": self.docs[i]["titre"], "cote": self.docs[i]["cote"], "n": n} for i, n in top if i in self.docs]}
