# Assistant PFE/PFA

Bibliothèque et chatbot documentaire pour les projets de fin d'études de l'Académie Militaire. Il répond en français, en anglais et en arabe, uniquement à partir des documents du corpus, en citant le titre, les auteurs, l'année, le type, la cote et la page. Quand le corpus ne permet pas de répondre, il écrit « information non trouvée ». Tout s'exécute en local.

Le dossier du corpus est inventorié, dédoublonné et classé par promotion, type et spécialité, puis interrogé en langage naturel. Le classement vient de PFE Manager, l'outil de l'équipe, fusionné avec le chatbot.

Équipe ACA Club. La [note technique](docs/note_technique.pdf) décrit l'architecture, le prétraitement, les limites et l'évaluation.

## Démarrage sous Windows

Il faut Python 3.11 et [Ollama](https://ollama.com).

**1. Installer l'application**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Dans `.env`, indiquez le dossier du corpus (`BIBLIOTHEQUE_DIR`). Les sous-dossiers sont parcourus, les fichiers PDF et Word (.docx) sont lus, rien n'y est modifié.

**2. Installer les modèles** (environ 3,7 Go, une seule fois ; inutile s'ils sont déjà dans Ollama)

```powershell
ollama pull bge-m3
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

Recommandé : placez `bge-reranker-v2-m3-Q8_0.gguf` (606 Mo, dépôt Hugging Face `gpustack/bge-reranker-v2-m3-GGUF`) dans `models/`. Sans lui, l'application fonctionne, mais la recherche et le refus reposent sur le seul score sémantique, moins précis.

Facultatif, pour poser les questions à la voix (environ 550 Mo, une seule fois) :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-voix.txt
.\.venv\Scripts\hf.exe download Systran/faster-whisper-small --local-dir models\whisper-small
```

**3. Démarrer**

```powershell
.\scripts\demarrer.ps1
```

**4. Indexer le corpus**, dans un second terminal. Le chatbot peut rester ouvert : il reprend les nouveaux documents sans redémarrer.

```powershell
.\scripts\indexer.ps1
```

L'indexation se fait en deux temps. La lecture classe les rapports et les rend aussitôt trouvables par mots-clés, par étudiant ou par encadrant. Les vecteurs de la recherche par le sens suivent, sur la carte graphique si possible. Sur un portable avec une GTX 1650, comptez environ 30 minutes de lecture pour 1 500 rapports, puis plusieurs heures de vecteurs. On peut interrompre à tout moment : la commande reprend où elle s'était arrêtée. Lancez-la hors démonstration : elle partage la carte graphique avec le chatbot, dont les réponses ralentissent beaucoup pendant ce temps.

Ouvrez http://localhost:8000. Pour y accéder depuis un téléphone du même réseau : `.\scripts\demarrer.ps1 -Reseau`.

Si PowerShell bloque le script : `powershell -ExecutionPolicy Bypass -File scripts\demarrer.ps1`.

### Avec Docker

```bash
CORPUS=/chemin/des/pdf docker compose up
```

L'interface est disponible dès la lecture des premiers rapports, pendant que l'indexation continue. Les modèles, dont celui de relecture, sont téléchargés au premier lancement.

Sans carte graphique, une réponse prend environ 30 secondes. Ajoutez alors `TIME_BUDGET=60` devant la commande, pour laisser au modèle le temps de finir. Avec une carte NVIDIA, activez la ligne prévue dans `docker-compose.yml`.

À chaque envoi sur GitHub, un test construit le conteneur, indexe un rapport inventé et pose deux questions.

## Conversation

- **Mémoire** : après une liste, on peut demander « et le deuxième ? », « combien ? », « et en 2023-2024 ? », « lesquels utilisent YOLO ? » ou « et leurs encadrants ? ». Une question ouverte trop courte est reformulée avec l'historique avant la recherche.
- **Personnes** : « qui travaille avec Jridi ? » est lu dans les fiches, sans modèle de langue. Auteurs et encadrants sont toujours séparés.
- **Grades** : « sous-lieutenant », « S/Lt » ou « Cne » ne servent jamais à reconnaître quelqu'un ; ils sont gardés à part dans la fiche. Une personne absente des fiches est signalée, avec les noms proches.
- **Historique** : les 40 dernières conversations sont enregistrées dans le navigateur, pas sur le serveur. On peut les rouvrir et les continuer, même après un redémarrage. Sur un poste partagé, pensez à « Effacer l'historique ».

- **Question à la voix** : le bouton micro enregistre jusqu'à 45 s, en français, en arabe ou en anglais. Whisper transcrit sur ce poste, sur le processeur, et le son n'est jamais écrit sur le disque. Le texte arrive dans la zone de saisie : on le relit, puis on envoie. Les navigateurs n'autorisent le micro que sur `localhost` ou en HTTPS ; ailleurs, le bouton est caché.
- **Confiance** : élevée, moyenne ou faible, d'après la pertinence du meilleur passage trouvé. Ce n'est pas l'avis du modèle sur sa propre réponse.
- **Réponses déjà calculées** : la même question, avec les mêmes filtres, revient aussitôt et l'interface le signale. Elles restent en mémoire vive et disparaissent à l'arrêt ou après un avis « Pas utile ».

## Aller plus loin

| Fonction | Comment l'utiliser | Comment c'est calculé |
|---|---|---|
| **Preuve surlignée** | ouvrir une source sous une réponse | la bande de page qui contient l'extrait cité est dessinée à partir du PDF, passage surligné ; une signature empêche de demander autre chose qu'un extrait déjà cité |
| **Tester une idée de sujet** | « Mon idée : un drone pompier à caméra thermique » | rapports les plus proches, termes absents de ces rapports, pistes laissées ouvertes dans leurs conclusions, encadrants du domaine |
| **Comparer deux rapports** | « Compare le projet de X et celui de Y », « compare le premier et le troisième », ou le bouton « Comparer » | objectif cité, technologies propres à chacun, points communs, encadrement, proximité |
| **Tendances du corpus** | onglet Statistiques | part des rapports de chaque promotion par thème, dans les trois langues |
| **Indice d'originalité** | « Mon idée : … », ou Explorer, « Originalité d'un sujet » | note sur 100 d'après la proximité de sens et la relecture des rapports les plus proches ; elle ne porte que sur ce corpus |
| **Carte d'un sujet** | « carte mentale de l'intelligence artificielle », puis « et la cybersécurité ? » | rapports du sujet rangés par thème voisin |
| **Graphiques** | « graphique des thèmes », « évolution des drones par année » | décompte sur toutes les fiches |
| **Carte des connaissances** | page Explorer | domaines, encadrants, étudiants et rapports reliés ; un clic ouvre les voisins |
| **Frise des tendances** | page Explorer | part de chaque thème, promotion par promotion, animée |
| **Organismes d'accueil** | page Explorer | organismes nommés dans les premières pages, avec leurs projets ; un clic demande le résumé |
| **Feuille de route d'un rapport** | « roadmap du projet SD-WAN », ou le bouton du rapport | étapes lues dans les titres de section ; si le rapport en a trop peu, le modèle local nomme les étapes de passages répartis dans le rapport |
| **Mode jury** | « questions de jury sur ce rapport », ou Explorer, « Mode jury » | cinq questions écrites par le modèle local, chacune à partir d'un passage cité |
| **Podcast d'un rapport** | « podcast du rapport … », ou Explorer, « Podcast » | dialogue écrit par le modèle local et lu par deux voix installées sur l'appareil ; une réponse que le contrôle ne retrouve pas dans son passage est supprimée |

Sauf la feuille de route, le mode jury et le podcast, ces fonctions n'utilisent pas le modèle de rédaction : tout est compté ou cité mot à mot.

## Bibliothèque

L'onglet Catalogue montre l'état de chaque fichier du dossier.

| État | Sens |
|---|---|
| Rapports retenus | lus, classés et interrogeables |
| Doublons écartés | même contenu qu'un fichier déjà retenu (SHA-256) |
| Autres versions écartées | même rapport sous une autre forme (PDF et Word, brouillon et version finale) |
| Fiches à compléter | un champ de la page de garde n'a pas pu être lu |
| Erreurs de lecture | fichier abîmé, protégé ou au format `.doc` |

- **Corriger le classement** : titre, étudiants, encadrants, promotion, type et spécialité se corrigent dans l'interface. Les corrections survivent à une réindexation.
- **Ouvrir le fichier** : affiche le PDF dans un onglet, ou le fichier Word dans son logiciel, uniquement sur le poste qui héberge le chatbot. Les autres postes et téléphones n'y ont pas accès. Dans « Doublons écartés » et « Autres versions écartées », les deux fichiers sont cliquables pour les comparer à la main ; les moins semblables sont en tête.
- **Ajouter quelques rapports** : bouton « Ajouter des rapports » (plusieurs fichiers à la fois). Ils sont interrogeables aussitôt, la recherche par le sens se complète en arrière-plan.
- **Exporter une copie classée** (Promotion / Type / Spécialité) : `.\.venv\Scripts\python.exe -m app.ingest --exporter D:\classement`. Cette copie contient le corpus : supprimez-la aussi à la fin du hackathon.

## Nouvelle promotion, chaque année

1. Copiez les rapports dans un sous-dossier daté du dossier de la bibliothèque, par exemple `PFE 2026-2027`. Des sous-dossiers par spécialité aident le classement, sans être obligatoires.
2. Dans Catalogue, cliquez sur « Mettre à jour depuis le dossier ». Seuls les fichiers nouveaux ou modifiés sont lus, classés et indexés. Doublons et autres versions sont écartés.
3. Ouvrez « Fiches à compléter » et « Erreurs de lecture », puis corrigez ce que l'outil n'a pas su lire.

## Fonctionnement

```
Dossier -> inventaire (doublons, versions) -> texte par page -> classement par règles -> passages par section
                                                                     |                       |
                                                          fiches projet (niveau 1)     pages (niveau 2)
Question -> intention (règles) -> liste, fiche, documents proches : réponse calculée par le code
                               -> question ouverte, résumé :
   recherche sémantique (bge-m3) + BM25 -> fusion RRF (k=60) -> reranker -> seuil de refus
   -> LLM -> contrôle de chaque phrase -> réponse citée
```

- **Question traduite** : une question en anglais ou en arabe est traduite en français et en anglais pour la recherche par mots. Une question en français l'est seulement si la première recherche est peu sûre (`TRADUIRE`).
- **Passages voisins** : les deux meilleurs passages sont lus avec les phrases qui les entourent (`VOISINS`), et un même rapport fournit au plus deux extraits (`MAX_PAR_RAPPORT`).
- **Aucun LLM pendant l'indexation** : les fiches ne contiennent que du texte lu dans le document. Le script séparé `scripts/completer_fiches.py` complète ensuite les fiches : résumés copiés mot à mot, encadrants lus par le modèle local et gardés seulement s'ils figurent sur la page de garde.
- **Chaque phrase est contrôlée avant l'affichage** : une citation inexistante est corrigée, un nombre absent de l'extrait ou une phrase sans appui est retiré.
- **Listes et décomptes calculés par le code** à partir des métadonnées : exacts par encadrant, année ou spécialité, classés par pertinence pour un sujet.
- **Mémoire** : les quatre derniers échanges et les documents dont on parle sont conservés par conversation. Une question de suite reste dans le document en cours ; un hors-sujet est refusé même en pleine conversation.
- **Temps de réponse** : après 7,5 s, la réponse s'arrête sur la dernière phrase complète et vérifiée (`TIME_BUDGET`).
- **Seuils de refus** : `REFUSE_RERANK` (français) et `REFUSE_RERANK_CROSS` (anglais, arabe), réglables dans `.env`.

| Fichier | Rôle |
|---|---|
| `app/extract.py`, `chunking.py` | lecture des PDF et Word, découpage en passages |
| `app/classement.py`, `metadata.py` | règles de PFE Manager et lecture de la page de garde, fusionnées champ par champ |
| `app/ingest.py`, `store.py` | inventaire, doublons, versions, corrections, index SQLite |
| `app/search.py` | recherche hybride, filtres, documents proches |
| `app/intents.py`, `answer.py`, `verify.py` | intention, réponse, contrôle de fidélité |
| `app/plus.py`, `preuve.py` | idée de sujet, comparaison, tendances ; passage surligné |
| `app/organismes.py` | organismes d'accueil, repérés hors ligne dans les premières pages |
| `app/schemas.py`, `app/static/schemas.js` | feuille de route, cartes, graphiques, réseau, frise, mode jury, podcast |
| `app/comprendre.py`, `derja.py`, `sujets.py` | compréhension des tournures inconnues, derja, thèmes |
| `app/voix.py` | transcription vocale locale |
| `app/grades.py` | grades séparés des noms |
| `app/server.py`, `app/static/` | API et interface web |

Tests : `python -m pip install -r requirements-dev.txt`, puis `python -m pytest`.

Évaluation sur le corpus réel :

- `python eval/evaluer.py 60` : questions ouvertes tirées de passages au hasard, questions hors corpus, détournements, temps de réponse.
- `python eval/banc.py` : 20 questions, dont 8 posées dans une autre langue que le rapport ; le bon rapport sort-il dans les 5 premiers ?
- `python scripts/evaluer_personnes.py 150` : questions sur des personnes réelles ou inventées, avec ou sans grade.

## Confidentialité

Le corpus, l'index et les modèles sont exclus du dépôt (`.gitignore`). L'interface n'utilise aucune ressource externe et le navigateur le garantit (Content-Security-Policy). Les statistiques n'enregistrent jamais le texte des questions. À la fin du hackathon, `.\scripts\fin_hackathon.ps1` montre puis supprime l'index et les journaux ; supprimez aussi le dossier du corpus et toute copie exportée.

## Limites connues

- Les métadonnées viennent de la page de garde ; un champ illisible est marqué « à vérifier ».
- La cote affichée est générée par l'application. Pour les cotes réelles de la bibliothèque, créez `data/localisation.csv` (colonnes `fichier;cote;rayon`).
- Les rapports Word n'ont pas de pages fixes : leurs numéros sont approximatifs, signalés par « ≈ ».
- L'ancien format `.doc` n'est pas lu : enregistrez ces fichiers en `.docx` ou en PDF.
- Les pages scannées demandent Tesseract (inclus dans l'image Docker).
- Le texte des figures n'est pas lu.

## Composants tiers

| Composant | Usage | Licence |
|---|---|---|
| PyMuPDF | lecture des PDF | AGPL-3.0 |
| FastAPI, Uvicorn, HTTPX | serveur et client HTTP | MIT, BSD |
| NumPy, SQLite (FTS5) | vecteurs, stockage, BM25 | BSD, domaine public |
| Ollama, llama.cpp | exécution locale des modèles | MIT |
| Qwen3 4B Instruct | rédaction | Apache-2.0 |
| BAAI bge-m3 | vecteurs multilingues | MIT |
| BAAI bge-reranker-v2-m3 (recommandé) | reranking | Apache-2.0 |
| Tesseract (facultatif) | OCR | Apache-2.0 |
| faster-whisper, Whisper small (facultatif) | question à la voix | MIT |
