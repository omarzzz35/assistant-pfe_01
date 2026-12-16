"""Essai du conteneur, sans aucun document du corpus : python scripts/essai_conteneur.py creer DOSSIER, puis interroger [adresse].

`creer` écrit un rapport inventé de six pages ; `interroger` attend son indexation, puis vérifie une réponse citée et un refus."""
import json
import sys
import time
import urllib.request
from pathlib import Path

PAGES = ["ACADEMIE MILITAIRE\n\nPROJET DE FIN D'ETUDES\n\nSpecialite : Genie informatique\n\nConception d'une serre connectee Zephyrine\n\nRealise par : Karim Essai\n\nEncadre par : Salma Modele\n\nAnnee universitaire 2024-2025",
         "Resume\n\nCe projet presente la conception d'une serre connectee nommee Zephyrine. Elle surveille l'humidite du sol et commande l'arrosage.\n\nMots-cles : serre, capteurs, arrosage",
         "Chapitre 1 : Materiel\n\nLa serre Zephyrine utilise un capteur d'humidite du sol SEN0193 relie a une carte ESP32. La pompe d'arrosage consomme 12 watts.",
         "Chapitre 2 : Logiciel\n\nLes mesures sont envoyees toutes les 30 secondes par le protocole MQTT vers un serveur local qui affiche les courbes.",
         "Chapitre 3 : Essais\n\nPendant quatre semaines, la serre a reduit la consommation d'eau de 35 pour cent par rapport a un arrosage manuel.",
         "Conclusion\n\nLa serre connectee Zephyrine fonctionne sans intervention. Une version solaire est envisagee pour la suite du projet."]


def creer(dossier: str) -> None:
    import pymupdf
    out = Path(dossier) / "2024-2025" / "GI"
    out.mkdir(parents=True, exist_ok=True)
    pdf = pymupdf.open()
    for text in PAGES:
        pdf.new_page().insert_textbox(pymupdf.Rect(60, 60, 540, 780), text, fontsize=13)
    pdf.save(out / "serre_connectee.pdf")


def poser(base: str, question: str) -> tuple[str, list, dict]:
    body = json.dumps({"question": question, "session": "essai-conteneur"}).encode()
    with urllib.request.urlopen(urllib.request.Request(f"{base}/api/ask", body, {"Content-Type": "application/json"}), timeout=600) as r:
        ev = [json.loads(line) for line in r if line.strip()]
    return "".join(e["text"] for e in ev if e["type"] == "delta"), next((e["sources"] for e in ev if e["type"] == "sources"), []), ev[-1]


def interroger(base: str) -> None:
    fin, sante = time.time() + 900, {}
    while time.time() < fin:
        try:
            sante = json.load(urllib.request.urlopen(f"{base}/api/sante", timeout=10))
            if sante["documents"] and sante["llm"] and sante["embeddings"] and sante["reranker"]:
                break
        except OSError:
            pass
        time.sleep(5)
    print("état :", sante)
    assert sante.get("documents") == 1, "le rapport n'est pas indexé"
    time.sleep(30)                                             # les vecteurs suivent la lecture
    for question, attendu in (("Quel capteur d'humidité est utilisé dans la serre connectée Zephyrine ?", "SEN0193"), ("Quelle est la capitale du Japon ?", None)):
        texte, sources, bilan = poser(base, question)
        print(f"\n{question}\n  {texte}\n  sources : {len(sources)}, refus : {bilan.get('refus')}, {bilan.get('duree')} s")
        print(f"::notice title=Essai du conteneur::{question} -> {' '.join(texte.split())[:400]} | sources {len(sources)}, {bilan}")      # visible sur la page du test GitHub
        if attendu:
            assert attendu in texte and sources, "réponse ou source manquante"
        else:
            assert bilan.get("refus") and "Tokyo" not in texte, "la question hors corpus aurait dû être refusée"
    print("\nConteneur vérifié.")


if __name__ == "__main__":
    creer(sys.argv[2]) if sys.argv[1] == "creer" else interroger(sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8000")
