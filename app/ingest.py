"""Bibliothèque et indexation : inventaire du dossier, classement, doublons, puis index.

    python -m app.ingest                       # dossier BIBLIOTHEQUE_DIR : lecture puis vecteurs
    python -m app.ingest "D:/rapports"         # autre dossier
    python -m app.ingest --vecteurs            # seulement les vecteurs manquants (reprise)
    python -m app.ingest --exporter "D:/sortie"   # copie classée : promotion/type/spécialité/étudiant/titre

1. Lecture : tout le corpus est inventorié, classé et interrogeable par mots-clés en quelques minutes.
2. Vecteurs : fiches d'abord, passages ensuite. On peut interrompre à tout moment et relancer (NF7).
L'inventaire et les statuts viennent de PFE Manager (même équipe)."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import time
import socket
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import config as C
from .chunking import chunk_document
from .clients import ServiceError, embed, embed_bulk
from .extract import extract
from .grades import clean_people, cover_grades
from .metadata import SPECIALITES, extract_metadata, neat_name, neat_title, title_ok
from .store import Store
from .text import fold, tokens

EXTENSIONS = (".pdf", ".docx", ".doc")
EDITABLE = ("titre", "auteurs", "encadrants", "annee", "type", "specialite")
HORS = re.compile(r"^(annex[e]?s?|ملاحق|poster)(?:\b|_)", re.I)
SKETCH = 160


def long_path(p: Path) -> Path:
    """Windows : les chemins du corpus dépassent 260 caractères."""
    p = p.resolve()
    return Path("\\\\?\\" + str(p)) if sys.platform == "win32" and not str(p).startswith("\\\\") else p


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def card_text(m: dict) -> str:
    """Fiche projet (niveau 1) : uniquement des champs copiés du document, rien de généré."""
    parts = [f"Titre : {m['titre']}.", f"Auteur(s) : {', '.join(m['auteurs']) or 'non précisé'}.", f"Encadrant(s) : {', '.join(m['encadrants']) or 'non précisé'}.",
             f"Année : {m['annee'] or 'non précisée'}. Type : {m['type']}. Spécialité : {SPECIALITES[m['specialite']]}."]
    if m["mots_cles"]:
        parts.append("Mots-clés : " + ", ".join(m["mots_cles"]) + ".")
    return " ".join(parts)


def card_row(meta: dict) -> dict:
    segments = [(1, card_text(meta))]
    if meta["resume"]:
        segments.append((meta["resume_page"], "Résumé : " + meta["resume"]))
    body = " ".join(t for _, t in segments)
    return {"kind": "fiche", "section": "Fiche du document", "page_start": 1, "page_end": meta["resume_page"] or 1, "segments": segments, "embed": body[:6000], "tokens": tokens(body)}


def passage_text(titre: str, section: str, segments) -> str:
    """L'en-tête relie chaque passage à son document, pour la recherche seulement."""
    return (f"{titre} — {section}\n" + " ".join(t for _, t in segments))[:6000]


# --- versions d'un même rapport ---
def sketch(pages: list[str]) -> np.ndarray:
    """Empreinte du contenu : les plus petites valeurs de hachage des suites de 5 mots (MinHash)."""
    w = re.findall(r"\w{2,}", fold(" ".join(pages[1:] or pages)))
    h = {zlib.crc32(" ".join(w[i:i + 5]).encode()) for i in range(0, max(len(w) - 4, 0))}
    return np.array(sorted(h)[:SKETCH], dtype=np.uint32)


def overlap(a: np.ndarray, b: np.ndarray) -> float:
    """Part de texte commune à deux documents, estimée sur leurs empreintes."""
    if not len(a) or not len(b):
        return 0.0
    union = np.union1d(a, b)[:SKETCH]
    return float(np.isin(union, np.intersect1d(a, b)).sum() / len(union))


def find_versions(store: Store) -> list[tuple[int, int, float]]:
    """(version écartée, version gardée, part commune). On garde la version la plus lisible, puis la plus complète :
    le PDF en français et en anglais, le fichier Word en arabe (les PDF arabes ont souvent un texte abîmé)."""
    rows = store.db.execute("SELECT id, path, pages, empreinte, a_verifier, langue, approx, titre, auteurs FROM docs WHERE empreinte IS NOT NULL").fetchall()
    prints = {r["id"]: np.frombuffer(r["empreinte"], dtype=np.uint32) for r in rows}
    where: dict[int, list[int]] = {}
    for i, p in prints.items():
        for h in p[:60]:
            where.setdefault(int(h), []).append(i)
    pairs = {(a, b) for ids in where.values() if 1 < len(ids) < 40 for k, a in enumerate(ids) for b in ids[k + 1:]}
    # même titre et mêmes auteurs : même rapport, même si le texte arabe de l'un des fichiers est abîmé
    same: dict[tuple, list[int]] = {}
    for r in rows:
        if len(r["titre"]) >= 20 and r["auteurs"] != "[]" and not {"titre", "auteurs"} & set(json.loads(r["a_verifier"])):
            same.setdefault((fold(r["titre"]), fold(r["auteurs"])), []).append(r["id"])
    twins = {(a, b) for ids in same.values() for k, a in enumerate(ids) for b in ids[k + 1:]}
    rank = {r["id"]: (not r["approx"], r["path"].lower().endswith(".docx" if r["langue"] == "ar" else ".pdf"), -len(json.loads(r["a_verifier"])), r["pages"], -r["id"]) for r in rows}
    out, gone = [], set()
    scored = sorted(((max(overlap(prints[a], prints[b]), C.VARIANTE if (a, b) in twins else 0), a, b) for a, b in pairs | twins), reverse=True)
    for s, a, b in scored:
        if s < C.VARIANTE:
            break
        keep, drop = (a, b) if rank[a] >= rank[b] else (b, a)
        if drop not in gone and keep not in gone:
            gone.add(drop)
            out.append((drop, keep, s))
    return out


def lend_metadata(store: Store, src: int, dst: int) -> None:
    """La version écartée complète les champs que la version gardée n'a pas su lire."""
    a, b = ({k: (json.loads(r[k]) if k in ("auteurs", "encadrants", "mots_cles", "a_verifier") else r[k]) for k in r.keys()} for r in
            (store.db.execute("SELECT titre,auteurs,encadrants,annee,type,specialite,langue,mots_cles,resume,resume_page,a_verifier FROM docs WHERE id=?", (i,)).fetchone() for i in (src, dst)))
    got = {k: a[k] for k in (*EDITABLE, "mots_cles") if k in b["a_verifier"] and k not in a["a_verifier"] and a[k]}
    if got:
        b.update(got)
        b["a_verifier"] = [k for k in b["a_verifier"] if k not in got]
        row = card_row(b)
        store.update_card(dst, {**got, "a_verifier": b["a_verifier"]}, row["segments"], row["tokens"], None)


def merge_versions(store: Store) -> int:
    """Une seule version de chaque rapport reste interrogeable ; l'autre est signalée dans le catalogue."""
    paths, n = {i: p for i, p in store.known().values()}, 0
    for drop, keep, s in find_versions(store):
        lend_metadata(store, drop, keep)
        store.remove_document(drop)
        with store.lock, store.db:
            note = f"{round(100 * s)} % du texte en commun avec {paths[keep]}" if s > C.VARIANTE else f"même titre et mêmes auteurs que {paths[keep]}"
            store.db.execute("UPDATE fichiers SET statut='Variante', doc_id=?, note=? WHERE path=?", (keep, note, paths[drop]))
            store.db.execute("UPDATE fichiers SET doc_id=? WHERE doc_id=?", (keep, drop))
        n += 1
    return n


# --- lecture d'un fichier (dans un processus à part) ---
def prepare(path: Path, rel: str, fixes: dict | None = None) -> tuple[dict, list[dict]]:
    ex = extract(path)
    if len(ex.pages) < C.MIN_PAGES and not ex.approx:
        raise ValueError(f"hors périmètre : {len(ex.pages)} page(s) seulement")
    if sum(len(p.split()) for p in ex.pages) < 60:
        raise ValueError("aucun texte exploitable (document scanné ? installez Tesseract pour l'OCR)")
    meta = extract_metadata(path, rel, ex.pages).dict()
    if fixes:
        meta.update(fixes)
    meta["auteurs"], meta["encadrants"], grades = clean_people(meta["auteurs"], meta["encadrants"])
    meta["grades"] = {**cover_grades("\n".join(ex.pages[:3]), meta["auteurs"] + meta["encadrants"]), **grades}
    if fixes:
        meta["a_verifier"] = [k for k in meta["a_verifier"] if k not in fixes]
    info = {**meta, "pages": len(ex.pages), "pages_vides": ex.missing, "pages_ocr": ex.ocr, "approx": int(ex.approx), "empreinte": sketch(ex.pages).tobytes()}
    rows = [card_row(meta)]
    who = " ".join(meta["auteurs"])
    for c in chunk_document(ex.pages, ex.toc):
        text = passage_text(meta["titre"], c.section[:200], c.segments)
        rows.append({"kind": c.kind, "section": c.section[:200], "page_start": c.page_start, "page_end": c.page_end, "segments": c.segments, "embed": text, "tokens": tokens(f"{text} {who}")})
    return info, rows


def _job(args):
    path, rel, fixes = args
    try:
        info, rows = prepare(Path(path), rel, fixes)
        for r in rows:
            del r["embed"]                           # recalculé au moment des vecteurs : moins de mémoire
        return info, rows, ""
    except Exception as e:                           # un fichier défectueux n'arrête pas les autres
        return None, None, str(e)[:200] or type(e).__name__


def ingest_file(store: Store, path: Path, rel: str, sha: str | None = None) -> dict:
    """Ajout à chaud d'un seul document, trouvable aussitôt par sa fiche et par mots-clés."""
    sha = sha or sha256(path)
    info, rows = prepare(path, rel, store.correction(sha))
    try:
        card = embed([rows[0]["embed"]])[0]          # la fiche tout de suite ; les passages suivent en arrière-plan
    except ServiceError:
        card = None
    twin = next(((i, s) for i, s in ((i, overlap(np.frombuffer(info["empreinte"], dtype=np.uint32), np.frombuffer(e, dtype=np.uint32)))
                 for i, e in store.db.execute("SELECT id, empreinte FROM docs WHERE empreinte IS NOT NULL")) if s >= C.VARIANTE), None)
    doc_id = store.add_document({**info, "path": rel, "sha": sha}, rows, [card] + [None] * (len(rows) - 1))
    st = path.stat()
    store.set_file(rel, f"{st.st_size}-{st.st_mtime_ns}", sha, "Indexé", doc_id)
    return {"id": doc_id, "titre": info["titre"], "passages": len(rows), "a_verifier": info["a_verifier"], "pages_vides": info["pages_vides"],
            "proche_de": store.docs[twin[0]]["titre"] if twin and twin[0] in store.docs else ""}


# --- étape 1 : inventaire, classement, doublons ---
def scan(source: Path, store: Store, log=print, workers: int = 3) -> dict:
    single = source.is_file()
    root = long_path(source.parent if single else source)
    files = [long_path(source)] if single else sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink())
    before, known = store.files(), store.known()
    report = {"fichiers": len(files), "ajoutes": 0, "inchanges": 0, "doublons": 0, "variantes": 0, "hors_perimetre": 0, "echecs": []}
    t0, jobs, queued = time.time(), [], {}
    for n, p in enumerate(files, 1):
        rel = p.relative_to(root).as_posix()
        try:
            st = p.stat()
            stamp = f"{st.st_size}-{st.st_mtime_ns}"
            old = before.get(rel)
            if old and old["stamp"] == stamp and old["statut"] not in ("Erreur", "En attente") and (old["doc_id"] is None or old["statut"] != "Indexé" or old["sha"] in known):
                report["inchanges"] += 1
                continue
            ext = p.suffix.lower()
            if ext not in EXTENSIONS or p.name.startswith(("~$", "._")) or HORS.match(p.stem) or any("poster_" in x.lower() for x in p.parts):
                store.set_file(rel, stamp, "", "Hors périmètre", note="" if ext in EXTENSIONS else "format non pris en charge")
                report["hors_perimetre"] += 1
                continue
            # empreinte déjà calculée lors d'un passage interrompu
            sha = old["sha"] if old and old["stamp"] == stamp and old["sha"] else sha256(p)
            if ext == ".doc":
                store.set_file(rel, stamp, sha, "Erreur", note="ancien format Word : enregistrez-le en .docx ou en PDF")
                report["echecs"].append({"fichier": rel, "raison": "ancien format Word (.doc)"})
            elif sha in known:
                doc, path = known[sha]
                if path == rel or path not in before and not (root / path).exists():
                    store.set_path(doc, rel)
                    known[sha] = (doc, rel)          # une deuxième copie sera un doublon de celle-ci
                    store.set_file(rel, stamp, sha, "Indexé", doc)
                    report["inchanges"] += 1
                else:
                    store.set_file(rel, stamp, sha, "Doublon", doc, f"copie identique de {path}")
                    report["doublons"] += 1
            elif sha in queued:
                queued[sha].append((rel, stamp))
                store.set_file(rel, stamp, sha, "En attente")
            else:
                store.set_file(rel, stamp, sha, "En attente")
                queued[sha] = []
                jobs.append((str(p), rel, stamp, sha, next((i for i, q in known.values() if q == rel), None)))
        except OSError as e:
            store.set_file(rel, "", "", "Erreur", note=str(e))
            report["echecs"].append({"fichier": rel, "raison": str(e)[:200]})
        if n % 250 == 0:
            log(f"Inventaire : {n}/{len(files)} fichiers, {len(jobs)} à lire, {time.time() - t0:.0f} s")
    log(f"Inventaire terminé : {len(files)} fichiers, {len(jobs)} documents à lire")
    if jobs:
        args = [(p, rel, store.correction(sha)) for p, rel, _, sha, _ in jobs]
        pool = ProcessPoolExecutor(workers) if len(jobs) > 4 and workers > 1 else None
        try:
            for n, ((p, rel, stamp, sha, old), (info, rows, err)) in enumerate(zip(jobs, pool.map(_job, args, chunksize=2) if pool else map(_job, args)), 1):
                if err:
                    out = err.startswith("hors périmètre")
                    store.set_file(rel, stamp, sha, "Hors périmètre" if out else "Erreur", note=err)
                    if out:
                        report["hors_perimetre"] += 1
                    else:
                        report["echecs"].append({"fichier": rel, "raison": err})
                        log(f"  échec {rel} : {err}")
                    doc = None
                else:
                    if old:
                        store.remove_document(old)        # version modifiée du même fichier
                    doc = store.add_document({**info, "path": rel, "sha": sha}, rows)
                    store.set_file(rel, stamp, sha, "Indexé", doc)
                    report["ajoutes"] += 1
                for copy, st_ in queued[sha]:
                    store.set_file(copy, st_, sha, "Doublon" if doc else "Hors périmètre", doc, f"copie identique de {rel}")
                    report["doublons"] += 1
                if n % 25 == 0 or n == len(jobs):
                    log(f"Lecture : {n}/{len(jobs)} documents, {time.time() - t0:.0f} s")
        finally:
            if pool:
                pool.shutdown()
    if not single:
        report["variantes"] = merge_versions(store)   # ajouts faits depuis l'interface compris
    report["duree_s"] = round(time.time() - t0, 1)
    return report


def reclasser(source: Path, store: Store, log=print, workers: int = 3) -> int:
    """Relit les seuls documents dont la fiche est incomplète ou ne respecte plus les règles de classement."""
    root, store_docs = long_path(source), store.docs
    doubt = [d for d in store_docs.values() if set(d["a_verifier"]) - {"resume"} or not title_ok(d["titre"]) or neat_title(d["titre"]) != d["titre"] or any(neat_name(n) != n for n in d["auteurs"] + d["encadrants"])]
    doubt = [d for d in doubt if not d["path"].startswith("ajouts/") and (root / d["path"]).exists()]
    log(f"{len(doubt)} fiches à relire sur {len(store_docs)}")
    n = 0
    with ProcessPoolExecutor(workers) as pool:
        for k, (d, (info, rows, err)) in enumerate(zip(doubt, pool.map(_job, [(str(root / d["path"]), d["path"], store.correction(d["sha"])) for d in doubt], chunksize=2)), 1):
            if k % 25 == 0:
                log(f"Relecture : {k}/{len(doubt)}")
            if err:
                log(f"  échec {d['path']} : {err}")
                continue
            # un champ prêté par une autre version du rapport reste acquis
            kept = {f: d[f] for f in (*EDITABLE, "mots_cles") if f in info["a_verifier"] and f not in d["a_verifier"] and d[f] and (f != "titre" or title_ok(d[f]))}
            if kept:
                info.update(kept)
                info["a_verifier"] = [f for f in info["a_verifier"] if f not in kept]
                r = card_row(info)
                rows[0].update(segments=r["segments"], tokens=r["tokens"])
            if all(info[f] == d[f] for f in (*EDITABLE, "mots_cles", "a_verifier")):
                continue
            store.replace_document(d["id"], info, rows)
            n += 1
    merged = merge_versions(store)
    store.reload()
    log(f"{n} fiches modifiées, {merged} autres versions écartées")
    return n


# --- étape 2 : vecteurs ---
def vectorise(store: Store, log=print, batch: int = 8, minutes: float = 0) -> int:
    t0, n = time.time(), 0
    done, total = store.progress()
    left = total - done
    while rows := store.todo(batch * 40):
        got = store.chunks([i for i, _ in rows])
        titles = dict(store.db.execute("SELECT id, titre FROM docs").fetchall())
        texts = {i: (" ".join(t for _, t in got[i]["segments"])[:6000] if got[i]["kind"] == "fiche" else passage_text(titles[d], got[i]["section"], got[i]["segments"])) for i, d in rows}
        ids = sorted(texts, key=lambda i: len(texts[i]))          # lots homogènes : moins de remplissage
        fresh: list[tuple[int, np.ndarray]] = []
        for k in range(0, len(ids), batch):
            part = ids[k:k + batch]
            fresh += zip(part, embed_bulk([texts[i] for i in part]))
        store.set_vectors([i for i, _ in fresh], np.array([v for _, v in fresh]))
        n += len(fresh)
        speed = n / max(time.time() - t0, 0.001)
        log(f"Vecteurs : {done + n}/{total} passages, {speed:.1f}/s, reste {max(left - n, 0) / speed / 60:.0f} min")
        if minutes and time.time() - t0 > minutes * 60:
            break
    return n


def ingest(source: Path, store: Store | None = None, log=print, workers: int = 3) -> dict:
    store = store or Store()
    report = scan(source, store, log, workers)
    report["vecteurs"] = vectorise(store, log)
    store.reload()
    return report


# --- correction du classement ---
def correct(store: Store, doc_id: int, champs: dict) -> dict:
    """Enregistre une correction manuelle ; elle survit à une réindexation."""
    champs = {k: v for k, v in champs.items() if k in EDITABLE}
    d = {**store.docs[doc_id], **champs}
    d["auteurs"], d["encadrants"], grades = clean_people(d["auteurs"], d["encadrants"])      # « Sous Lt X » saisi à la main : le grade va dans son champ
    champs |= {k: d[k] for k in ("auteurs", "encadrants") if k in champs}
    grades = {n: g for n, g in {**d["grades"], **grades}.items() if n in d["auteurs"] + d["encadrants"]}
    d["a_verifier"] = [k for k in d["a_verifier"] if k not in champs or not champs[k]]
    row = card_row(d)
    try:
        vec = embed([row["embed"]])[0]
    except ServiceError:
        vec = None                                   # recalculé par `python -m app.ingest --vecteurs`
    store.update_card(doc_id, {**champs, "grades": grades, "a_verifier": d["a_verifier"]}, row["segments"], row["tokens"], vec)
    store.set_correction(d["sha"], champs)
    return d


# --- copie classée sur disque ---
def _safe(s: str, n: int) -> str:
    s = re.sub(r"[^\w-]+", "_", s).strip("_-")[:n].rstrip("_-")
    return ("_" + s if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", s) else s) or "Inconnu"


def export(store: Store, source: Path, dest: Path, log=print) -> int:
    """Arborescence de PFE Manager : promotion/type/spécialité/étudiant/titre. Les originaux ne sont jamais modifiés."""
    source, dest = long_path(source), long_path(dest)
    if dest.is_relative_to(source) or source.is_relative_to(dest):
        raise ValueError("Choisissez un dossier de sortie en dehors du dossier source.")
    n = 0
    for d in store.docs.values():
        src = (C.UPLOAD_DIR / d["path"].removeprefix("ajouts/")) if d["path"].startswith("ajouts/") else source / d["path"]
        if not src.exists():
            log(f"introuvable : {d['path']}")
            continue
        folder = dest / (d["annee"] or "Inconnu") / d["type"] / (d["specialite"] or "Inconnu") / _safe("_et_".join(d["auteurs"]) or f"Inconnu_{d['sha'][:8]}", 60)
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / (_safe(d["titre"], 90) + src.suffix.lower())
        if out.exists() and sha256(out) != d["sha"]:
            out = out.with_stem(f"{out.stem}_{d['sha'][:6]}")
        if not out.exists():
            if shutil.disk_usage(dest).free < src.stat().st_size + 512 * 1024 ** 2:
                raise OSError("Espace disque insuffisant.")
            part = out.with_suffix(".part")
            shutil.copyfile(src, part)
            part.rename(out)
        n += 1
        if n % 100 == 0:
            log(f"Copie : {n}/{len(store.docs)}")
    return n


def lock():
    """Verrou entre processus, libéré par le système même après un arrêt brutal. None : une indexation tourne déjà."""
    s = socket.socket()
    if sys.platform == "win32":
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        s.bind(("127.0.0.1", C.INDEX_PORT))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def tell(message) -> None:
    """Affiche l'avancement et le laisse au catalogue de l'interface."""
    print(message)
    part = C.INDEX_STATE.with_suffix(".part")
    try:
        part.write_text(json.dumps({"message": str(message), "quand": time.time()}, ensure_ascii=False), encoding="utf-8")
        part.replace(C.INDEX_STATE)
    except OSError:
        pass                                         # le fichier est en cours de lecture : le message suivant passera


def summary(r: dict) -> str:
    parts = [f"{r['ajoutes']} rapport(s) ajouté(s)", f"{r['doublons']} doublon(s)", f"{r['variantes']} autre(s) version(s)", f"{len(r['echecs'])} fichier(s) illisible(s)"]
    return "Lecture terminée : " + ", ".join(parts) + "."


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    a = argparse.ArgumentParser(description="Inventaire, classement et indexation de la bibliothèque")
    a.add_argument("source", nargs="?", type=Path, default=C.CORPUS_DIR)
    a.add_argument("--lecture", action="store_true", help="inventaire et lecture seulement")
    a.add_argument("--reclasser", action="store_true", help="relire les documents dont la fiche est douteuse")
    a.add_argument("--vecteurs", action="store_true", help="vecteurs manquants seulement")
    a.add_argument("--exporter", type=Path, metavar="DOSSIER", help="copie classée des documents retenus")
    a.add_argument("--processus", type=int, default=3)
    o = a.parse_args()
    held = None if o.exporter else lock()
    if not o.exporter and not held:
        sys.exit("Une indexation est déjà en cours. Attendez la fin, ou regardez l'avancement dans le catalogue.")
    store = Store()

    def stop(message: str):
        tell(message)
        sys.exit(1)
    try:
        if o.exporter:
            print(export(store, o.source, o.exporter), "documents copiés")
            return
        if o.reclasser:
            reclasser(o.source, store, tell, o.processus)
            return
        if not o.vecteurs:
            if not o.source.exists():
                stop(f"Dossier introuvable : {o.source}. Indiquez BIBLIOTHEQUE_DIR dans .env ou passez un chemin.")
            read = summary(scan(o.source, store, tell, o.processus))
            tell(read)
        if not o.lecture:
            vectorise(store, tell)
            tell((read + " " if not o.vecteurs else "") + "Bibliothèque à jour.")
    except ServiceError as e:
        stop(f"{e} Les documents déjà lus sont conservés ; relancez la commande pour continuer.")
    except KeyboardInterrupt:
        stop("Interrompu. Relancez la commande pour continuer.")


if __name__ == "__main__":
    main()
