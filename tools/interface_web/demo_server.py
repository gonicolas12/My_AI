"""
Serveur de démonstration de l'interface web : le vrai serveur local et le vrai
ChatService, avec un moteur scénarisé, pour les captures et les mesures
Playwright (frontend/scripts/), sans Ollama.

Usage, depuis la racine du dépôt :
  python tools/interface_web/demo_server.py PORT [JETON] [--rate N] [--fast-launch]
                                            [--dist DOSSIER] [--window]
  --rate N        jetons par seconde du streaming (défaut 80, ~ la carte RTX 3060)
  --fast-launch   écran de chargement écourté
  --dist DOSSIER  autre build à servir (build de profilage, par exemple)
  --window        vraie fenêtre WebView2 (pywebview) sur ce serveur, fermée = arrêt ;
                  avec MY_AI_WEBVIEW_CDP_PORT, les scripts window_*.mjs s'y branchent
  --vraie-voix    micro et synthèse du PC ; sinon voix simulée : la dictée renvoie
                  « texte dicté (démo) », la lecture dure deux secondes, en silence
  --premier-lancement
                  l'assistant de premier lancement s'affiche au lancement

Les sessions sont une copie de data/workspaces (les données de test du
suivi, section 4) dans temp/demo_server/PORT/, effacée à l'arrêt (Ctrl+C) ou
au lancement suivant sur le même port : rien n'est écrit dans data/.

Scénarios (mot dans le message) :
  « long »       réponse Markdown d'environ 5 000 jetons (titres, listes, code, tableaux, formules)
  « outils »     préambule, recherche web, calcul, synthèse
  « réflexion »  bloc Réflexion puis réponse
  « supprime »   confirmation de suppression d'un fichier (rien n'est supprimé)
  « prête »      outil MCP qui modifie (bibliotheque__preter_livre) : accord demandé
  « erreur »     réponse en échec
  « attends »    réponse lente (10 s), pour le Stop et la file d'attente
  « indexe »     réponse pendant un calcul Python qui tient le GIL 12 s
  « artefact »   page HTML (avec script) et logo SVG : volet d'aperçu
  « document »   documents produits (PDF, Word, Markdown) : cartes et aperçus
  « chemin »     réponse qui cite des chemins existants (Explorateur au clic)
  « dessine »    génération d'image, avec progression
  « génère un fichier X.py »  génération de fichier (carte, Téléchargements)
  autre          courte réponse avec code et formule

Les fichiers produits vont dans temp/demo_server/PORT/outputs/, dossier des
fichiers « produits par l'appli » pour ce serveur. Rien n'est écrit dans data/ :
les notes restent en mémoire, l'historique des requêtes est une copie de
data/command_history.db, la recherche globale lit les sessions copiées (mots
exacts, sans embeddings) et l'indexation des dossiers projet est simulée. Les
Réglages et l'assistant travaillent sur un Ollama simulé (modèles, téléchargement,
création de my_ai) et des réglages en mémoire : ni config.yaml ni Modelfile ne
changent. Le Relay est simulé : ni serveur ni tunnel, deux tunnels fictifs arrivent
en quelques secondes (le premier ne répond pas, seul le second entre dans le QR
code), puis un appareil. La Mémoire montre des faits et des documents
fictifs, en mémoire, et les
messages des sessions copiées (modifiés ou supprimés à la source dans ces copies).
Son bouton Ajouter (onglet Documents) lit les vrais fichiers choisis, l'OCR des
images compris ; seule leur description par le modèle de vision est simulée (4 s).
Comme dans l'appli, un fichier ajouté garde sa copie pour l'aperçu (clic sur
son nom), dans temp/demo_server/PORT/vector_store/originals/. Les documents
fictifs ont la leur aussi : un vrai PDF et un vrai document Word, créés au
lancement dans temp/demo_server/PORT/fichiers/ (avec un classeur Excel et une
présentation PowerPoint, pour les aperçus Office) ; le dossier site_vitrine
n'en a pas, son aperçu montre le texte en mémoire.
Les Prompts sont ceux par défaut de la vraie bibliothèque, dans
temp/demo_server/PORT/prompt_templates.json. Les Skills sont la vraie
bibliothèque (core/skills.py), vide au lancement, dans
temp/demo_server/PORT/data/skills/ (dossier de travail du serveur) : le mot
« skill » dans le chat en crée un, avec sa carte sous la réponse (« modifie le
skill », « supprime le skill » : le premier, après accord, ce qui change montré ;
« script du skill » : le script d'un skill de vérification de numéros CAS,
lancé pour de vrai après accord, son fichier écrit en carte ; l'accord montre
ses fichiers comparés à ceux qui ont été validés : leur code la première fois,
ce qui a changé si un fichier du skill est modifié depuis).

Page Agents : le vrai AgentRelayService (plan d'exécution, événements, une
exécution à la fois), avec un orchestrateur et un modèle scénarisés, qui ne
servent qu'un agent à la fois, comme Ollama avec qwen3.5 ; les agents
personnalisés sont une copie de data/custom_agents.json, les fils d'exécution
sont dans temp/demo_server/PORT/agent_runs.json. Scénarios (mot dans la tâche) :
  « erreur »     chaque agent échoue après quelques lignes
  « lent »       agents lents (2,5 fragments par seconde), pour Arrêter et la
                 notification de fin (plus de 8 s)
  « long »       réponse Markdown d'environ 5 000 jetons (mesures de perf.mjs)
  code fourni    un fichier de code joint, ou un bloc de code dans la tâche :
                 CodeAgent, DebugAgent, OptimizerAgent et SecurityAgent en rendent
                 une version modifiée (diff dans le fil)
  autre          réponse propre à chaque agent, au rythme du streaming
Les débats sont scénarisés de la même façon (un argument par tour). Le moniteur
de ressources est simulé (valeurs plausibles qui varient). Les tâches planifiées
sont une copie de data/scheduled_tasks.json, sur le vrai SchedulerService (sans
notification du système, rapports dans temp/demo_server/PORT/outputs/scheduled/) ;
« Exécuter même l'appli fermée » ne touche pas au Planificateur de Windows. La
notification du système de fin d'un fil long devient une notification de la
fenêtre (« Notification du système (démo) : … »). Une exécution « venue du
téléphone » se lance par POST /api/demo/mobile-run {task, agent | agent_a,
agent_b, rounds}, jeton compris.

Page Code : la vraie conversation (relay/code_hub.py, dans
temp/demo_server/PORT/code_conversation.json), avec une boucle agentique
scénarisée (DemoCodeExecutor) et une extension VS Code simulée, connectée trois
secondes après le démarrage du Relay simulé (Ctrl+R) : elle exécute les outils,
et une écriture ou une commande demandée par la page attend son approbation.
Son workspace est un vrai dossier (temp/demo_server/PORT/demo-api) : les
fichiers que citent les réponses s'ouvrent dans le volet d'aperçu de la page.
Le mot « aperçu » donne une réponse qui cite des fichiers du workspace, nomme
les pièces jointes et montre une page HTML (bouton « Aperçu »). Le mot
« skill » crée un skill par l'outil du PC (carte sous la réponse) ;
« modifie le skill » et « supprime le skill » changent le premier, après accord
sur la carte (ce qui change au-dessus des boutons) ; « script du skill » lance
celui du skill de vérification de numéros CAS, après accord sur la carte (ses
fichiers comparés à ceux qui ont été validés au-dessus des boutons).
"""

import argparse
import asyncio
import base64
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

# pylint: disable=wrong-import-position,wrong-import-order,import-error
from fastapi import Request  # noqa: E402
from core.chat_service import ChatService  # noqa: E402
from core.code_memory import CodeMemory  # noqa: E402
from core.skill_tools import run_for_chat as run_skill_for_chat  # noqa: E402
from core.skills import library as skill_library  # noqa: E402
from core.i18n import tr  # noqa: E402
from core.knowledge_base_manager import (  # noqa: E402
    SCOPE_CHAT, SCOPE_CODE, SCOPE_PROJECT, KnowledgeBaseManager, fact_scope, same_project)
from core.memory_store import MemoryStore, document_key  # noqa: E402
from core.prompt_library import PromptLibrary  # noqa: E402
from core.scheduler import SchedulerService  # noqa: E402
from relay.agent_relay import AgentRelayService  # noqa: E402
from relay.code_hub import CodeHub  # noqa: E402
from relay.relay_server import _ROUTER_PAGE_URL  # noqa: E402
from interfaces.desktop.agents import AgentsService  # noqa: E402
from interfaces.desktop.code import CodeService  # noqa: E402
from interfaces.desktop.lifecycle import DesktopApp, DesktopState  # noqa: E402
from interfaces.desktop.previews import PreviewStore  # noqa: E402
from interfaces.desktop.model_setup import OllamaSetup  # noqa: E402
from interfaces.desktop.resources import ResourcesService  # noqa: E402
from interfaces.desktop.schedule import ScheduleService  # noqa: E402
from interfaces.desktop.voice import VoiceService  # noqa: E402
from core.command_history import CommandHistory  # noqa: E402
from interfaces.desktop.memory_files import ORIGINALS_DIRNAME, OriginalFiles  # noqa: E402
from test_chat_service import FakeEngine, FakeFileProcessor, FakeRLHF  # noqa: E402

LONG_SECTION = """## Section {n} : architecture du service

Le service **{n}** reçoit les requêtes, les valide puis les range dans une file. Chaque
requête porte un identifiant, une priorité et une *échéance*. Voici les étapes :

1. lecture de la requête et contrôle du jeton ;
2. validation du schéma (`pydantic`) ;
3. mise en file, avec un délai maximal de `{n}` secondes ;
4. traitement, puis réponse au client.

```python
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass(order=True)
class Requete:
    priorite: int
    echeance: datetime = field(compare=False)
    contenu: dict = field(default_factory=dict, compare=False)

    def en_retard(self, maintenant: datetime) -> bool:
        \"\"\"Vrai si l'échéance est dépassée.\"\"\"
        return maintenant > self.echeance + timedelta(seconds={n})
```

| Étape | Durée moyenne | Écart type |
|---|---|---|
| Lecture | 0,{n} ms | 0,02 ms |
| Validation | 1,{n} ms | 0,10 ms |
| Traitement | {n}2 ms | 4 ms |

La charge suit une loi de Poisson : la probabilité de $k$ arrivées vaut
$P(k) = \\frac{{\\lambda^k e^{{-\\lambda}}}}{{k!}}$, et le coût total coûte entre 5 $ et 10 $ par mois.

> Remarque : un service saturé doit refuser tôt plutôt que d'accumuler du retard.

"""


def long_answer() -> str:
    """Réponse d'environ 21 000 caractères (5 000 jetons)."""
    text = "# Rapport détaillé\n\nVoici une analyse complète, section par section.\n\n"
    n = 1
    while len(text) < 21_000:
        text += LONG_SECTION.format(n=n)
        n += 1
    return text + "## Conclusion\n\nLe service tient la charge prévue. 🚀\n"


SHORT = """Voici un exemple **simple** :

```js
const somme = (a, b) => a + b;
console.log(somme(2, 3)); // 5
```

La formule $E = mc^2$ relie masse et énergie. Plus d'informations sur [MDN](https://developer.mozilla.org/).
"""


ARTIFACT = """Voici une petite page interactive, et un logo :

```html
<!doctype html>
<html lang="fr">
<head><meta charset="utf-8"><title>Compteur</title>
<style>
  body { font-family: system-ui, sans-serif; background: #1a1a1a; color: #fff;
         display: grid; place-items: center; height: 100vh; margin: 0; }
  button { background: #ff6b47; color: #fff; border: 0; border-radius: 8px;
           padding: 10px 18px; font-size: 16px; cursor: pointer; }
</style></head>
<body>
  <div>
    <h1>Compteur</h1>
    <p>Clics : <strong id="n">0</strong></p>
    <button onclick="document.getElementById('n').textContent++">Cliquer</button>
    <p id="api"></p>
    <p id="memo"></p>
  </div>
  <script>
    // L'artefact ne peut pas joindre l'API de l'appli (iframe isolée)
    fetch('/api/status').then(r => r.status).catch(() => 'bloqué')
      .then(s => { document.getElementById('api').textContent = 'API : ' + s; });
    // Mais il garde son état : stockage en mémoire de l'aperçu (origine opaque)
    localStorage.setItem('visites', String(Number(localStorage.getItem('visites') || 0) + 1));
    document.getElementById('memo').textContent = 'Stockage : ' + localStorage.getItem('visites');
  </script>
</body>
</html>
```

```svg
<svg xmlns="http://www.w3.org/2000/svg" width="160" height="160" viewBox="0 0 160 160">
  <circle cx="80" cy="80" r="70" fill="#ff6b47"/>
  <text x="80" y="92" font-size="36" text-anchor="middle" fill="#fff">AI</text>
</svg>
```
"""


def chunks(text: str, size: int = 4):
    """Découpe en « jetons » d'environ 4 caractères."""
    return [text[i:i + size] for i in range(0, len(text), size)]


def burn(seconds: float = 12.0) -> None:
    """Calcul en Python pur qui tient le GIL (indexation lourde simulée)."""
    end = time.time() + seconds
    x = 0
    while time.time() < end:
        for i in range(20000):
            x = (x * 31 + i) % 1000003


class DemoImageGenerator:
    """Générateur d'image simulé : progression, puis un PNG dans outputs/."""

    def __init__(self, outputs: Path):
        self.outputs = outputs

    @staticmethod
    def is_available():
        """Toujours disponible."""
        return True

    def generate(self, prompt, on_progress, is_interrupted):
        """Dix étapes de diffusion, puis un dégradé à l'orange de l'appli."""
        from PIL import Image  # pylint: disable=import-outside-toplevel

        for step in range(1, 11):
            if is_interrupted():
                return SimpleNamespace(interrupted=True, success=False, image_path=None,
                                       message="⏹️ Génération de l'image interrompue.")
            on_progress(step / 10, f"Diffusion {step * 10} %")
            time.sleep(0.25)
        image = Image.new("RGB", (768, 512))
        pixels = image.load()
        for x in range(768):
            for y in range(512):
                pixels[x, y] = (255, max(0, 107 - x // 12), min(255, 71 + y // 4))
        target = self.outputs / f"image_{int(time.time())}.png"
        image.save(target)
        return SimpleNamespace(interrupted=False, success=True, image_path=str(target),
                               message=f"🎨 Image générée : « {prompt} »")


class DemoSearch:
    """Recherche globale par mots exacts dans les sessions copiées (sans embeddings)."""

    def __init__(self, sessions):
        self.sessions = sessions

    @staticmethod
    def is_available():
        """Toujours disponible."""
        return True

    def _messages(self):
        for workspace in self.sessions.list_workspaces():
            state = self.sessions.load_workspace(workspace["id"]) or {}
            for index, message in enumerate(state.get("conversation_history", [])):
                text = (message.get("text") or "").strip()
                if text:
                    yield workspace, index, message, text

    def search(self, query, n_results=10):
        """Messages qui contiennent tous les mots de la requête."""
        words = [word.lower() for word in query.split() if len(word) >= 2]
        results = []
        for workspace, index, message, text in self._messages():
            if words and all(word in text.lower() for word in words):
                results.append({
                    "workspace_id": workspace["id"], "workspace_name": workspace.get("name"),
                    "message_index": index,
                    "role": "user" if message.get("is_user") else "assistant",
                    "timestamp": str(message.get("timestamp", "")), "excerpt": text,
                })
        return results[:n_results]

    def reindex(self, force=False):
        """Compte les messages, comme une réindexation."""
        del force
        return {"indexed": 0, "messages": sum(1 for _ in self._messages()), "removed": 0}


class DemoIndexer:
    """Indexation des dossiers projet simulée : compte les fichiers, 20 ms chacun."""

    def __init__(self):
        self.manifest = {}

    @staticmethod
    def is_available():
        """Toujours disponible."""
        return True

    def index_folder(self, workspace_id, folder_path, force=False, progress_cb=None):
        """Parcourt le dossier (300 fichiers au plus) en publiant la progression."""
        del force
        files = []
        for root, _dirs, names in os.walk(folder_path):
            files.extend(os.path.join(root, name) for name in names)
            if len(files) >= 300:
                break
        files = files[:300]
        for done, path in enumerate(files, 1):
            time.sleep(0.02)
            if progress_cb:
                progress_cb(done, len(files), os.path.relpath(path, folder_path))
        self.manifest.setdefault(workspace_id, {})[folder_path] = len(files)
        return {"status": "success", "folder": folder_path, "total_files": len(files),
                "chunks": len(files) * 3}

    def get_status(self, workspace_id):
        """Dossiers indexés de la session."""
        return {"folders": [{"path": path, "file_count": count, "chunks": count * 3,
                             "indexed_at": time.strftime("%Y-%m-%d")}
                            for path, count in self.manifest.get(workspace_id, {}).items()]}

    def remove_folder(self, workspace_id, folder_path):
        """Détache un dossier."""
        return self.manifest.get(workspace_id, {}).pop(folder_path, None) is not None


DEMO_FACTS = [
    ("preference", "Préfère des réponses concises, en français"),
    ("preference", "Aime les exemples de code commentés, en Python de préférence"),
    ("preference", "Thème sombre partout, police de code Cascadia Code"),
    ("decision", "Interface de bureau : React et FastAPI dans une fenêtre WebView2"),
    ("decision", "Les prompts ne sont jamais commités dans le dépôt"),
    ("decision", "Revue de code obligatoire avant toute fusion sur main"),
    ("person", "Camille : responsable produit, relit les comptes rendus du vendredi"),
    ("person", "Hugo : développeur backend, référent pour la base SQLite"),
    ("person", "Léa : designer, prépare les maquettes du tableau de bord"),
    ("procedure", "Pour publier : tests, build du frontend, puis commit de dist/"),
    ("procedure", "Sauvegarde hebdomadaire du dossier data/ sur le disque externe"),
    ("procedure", "Nouveau modèle : ollama pull, puis Réglages > Appliquer"),
    ("technical", "Carte graphique : RTX 3060, 12 Go de mémoire vidéo"),
    ("technical", "Python 3.11, Node 22, Windows 11"),
    ("technical", "Le serveur local écoute sur 127.0.0.1, port choisi au lancement"),
    ("technical", "ChromaDB stocke les embeddings dans data/vector_store"),
    ("general", "Le projet My_AI tourne en local avec Ollama"),
    ("general", "Réunion d'équipe le lundi à 10 h"),
    ("general", "Le rapport trimestriel est attendu pour le 15 du mois"),
    ("general", "Objectif du trimestre : une version web de l'interface"),
    ("general", "Le dossier temp/ ne contient que des fichiers jetables"),
    ("preference", "Notifications discrètes, sans son"),
    ("technical", "Les tests se lancent avec pytest depuis la racine du dépôt\n"
                  "Les tests du frontend avec npm run test"),
]

DEMO_DOCUMENTS = [
    ("rapport_trimestriel.pdf", "Rapport trimestriel. Le chiffre d'affaires progresse de 12 % "
                                "sur le trimestre, porté par les abonnements."),
    ("rapport_trimestriel.pdf", "La marge brute atteint 31 %, contre 28 % au trimestre "
                                "précédent. Les coûts d'hébergement baissent de 8 %."),
    ("rapport_trimestriel.pdf", "Perspectives : lancement de la version web au prochain "
                                "trimestre, recrutement de deux développeurs."),
    ("note_projet.docx", "Note de projet. L'interface Tk est remplacée par une interface "
                         "web servie localement, dans une fenêtre native."),
    ("note_projet.docx", "Calendrier : maquettes en juin, chat et barre latérale en "
                         "juillet, panneaux en septembre."),
]

# Dossier déposé sur l'onglet Documents : ses fichiers, rangés sous son nom
# Skill que crée le scénario « skill » (chat et page Code) : nom, description, instructions
DEMO_SKILL = (
    "redaction-mail-pro",
    "Rédige des e-mails professionnels clairs. À utiliser quand l'utilisateur demande "
    "d'écrire, de reformuler ou de relire un mail.",
    "# Rédaction d'un mail professionnel\n\n- Un objet court et précis\n"
    "- Salue la personne par son nom\n- Une idée par paragraphe, la demande en premier\n"
    "- Termine par une formule de politesse et ta signature",
)
# Skill à script du scénario « script » : nom, description, instructions, script
SCRIPT_SKILL = (
    "verif-cas",
    "Vérifie la clé de contrôle d'un numéro CAS. À utiliser quand l'utilisateur demande "
    "si un numéro CAS est valide.",
    "# Vérification d'un numéro CAS\n\nLance `python scripts/verifier.py <numéro CAS>`, "
    "puis réponds avec ce qu'il affiche.",
    "import sys\nfrom pathlib import Path\n\ncas = sys.argv[1]\n"
    "digits = cas.replace('-', '')\n"
    "total = sum((i + 1) * int(d) for i, d in enumerate(reversed(digits[:-1])))\n"
    "valid = total % 10 == int(digits[-1])\n"
    "print(f\"{cas} : clé {'valide' if valid else 'invalide'}\")\n"
    "Path('rapport.txt').write_text(f'{cas};{valid}\\n', encoding='utf-8')\n",
)

DEMO_FOLDER = ("site_vitrine", [
    ("README.md", "Site vitrine de l'association : pages statiques servies par un simple "
                  "serveur, formulaire de contact relayé par courriel."),
    ("src/index.html", "<main> : présentation, agenda des ateliers, plan d'accès et "
                       "formulaire de contact (nom, courriel, message)."),
    ("src/style.css", ":root { --accent: #f97316; } Mise en page en grille, deux colonnes "
                      "au-delà de 900 px, une seule sur téléphone."),
])


def demo_files(folder: Path) -> dict:
    """Vrais fichiers des documents de la démonstration : le rapport en PDF (deux
    pages), la note en Word, un classeur Excel et une présentation PowerPoint
    (aperçus PDF et Office). Créés une fois par lancement ; nom → chemin."""
    # pylint: disable=import-outside-toplevel
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    report = folder / "rapport_trimestriel.pdf"
    pdf = canvas.Canvas(str(report), pagesize=A4)
    pages = [[content for name, content in DEMO_DOCUMENTS if name == report.name][:2],
             [content for name, content in DEMO_DOCUMENTS if name == report.name][2:]]
    for number, paragraphs in enumerate(pages, start=1):
        pdf.setFont("Helvetica-Bold", 20)
        pdf.drawString(60, 780, "Rapport trimestriel" if number == 1 else "Perspectives")
        pdf.setFont("Helvetica", 11)
        y = 740
        for paragraph in paragraphs:
            for start in range(0, len(paragraph), 90):
                pdf.drawString(60, y, paragraph[start:start + 90])
                y -= 18
            y -= 12
        pdf.setFont("Helvetica-Oblique", 9)
        pdf.drawString(60, 40, f"Page {number} / {len(pages)}")
        pdf.showPage()
    pdf.save()
    files[report.name] = report

    note = folder / "note_projet.docx"
    document = Document()
    document.add_heading("Note de projet", level=1)
    for name, content in DEMO_DOCUMENTS:
        if name == note.name:
            document.add_paragraph(content)
    document.add_paragraph("Jalons : maquettes, chat, panneaux.", style="List Bullet")
    document.save(str(note))
    files[note.name] = note

    budget = folder / "budget.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Budget"
    sheet.append(["Poste", "T1", "T2", "T3", "T4"])
    for row in (["Hébergement", 1200, 1150, 1100, 1050], ["Licences", 800, 800, 820, 820],
                ["Matériel", 2500, 0, 600, 0]):
        sheet.append(row)
    sheet.append(["Total", "=SUM(B2:B4)", "=SUM(C2:C4)", "=SUM(D2:D4)", "=SUM(E2:E4)"])
    workbook.save(str(budget))
    files[budget.name] = budget

    slides = folder / "presentation.pptx"
    deck = Presentation()
    title = deck.slides.add_slide(deck.slide_layouts[0])
    title.shapes.title.text = "My_AI : bilan du trimestre"
    title.placeholders[1].text = "Démonstration de l'aperçu PowerPoint"
    bullets = deck.slides.add_slide(deck.slide_layouts[1])
    bullets.shapes.title.text = "Chiffres clés"
    body = bullets.placeholders[1].text_frame
    body.text = "Chiffre d'affaires : +12 %"
    body.add_paragraph().text = "Marge brute : 31 %"
    deck.save(str(slides))
    files[slides.name] = slides
    return files


def _where_matches(metadata, where):
    """Filtre de métadonnées à la ChromaDB : égalité, $ne, $in et $and."""
    for key, condition in where.items():
        if key == "$and":
            if not all(_where_matches(metadata, part) for part in condition):
                return False
        elif isinstance(condition, dict) and "$ne" in condition:
            if metadata.get(key) == condition["$ne"]:
                return False
        elif isinstance(condition, dict) and "$in" in condition:
            if metadata.get(key) not in condition["$in"]:
                return False
        elif metadata.get(key) != condition:
            return False
    return True


def _demo_describe_image(image_base64, prompt="", **options):
    """Description d'une image ajoutée à la Mémoire : fixe, au bout de 4 s (vision simulée)."""
    del image_base64, prompt, options
    time.sleep(4)
    return ("Image de démonstration : un graphique en barres sur quatre trimestres, "
            "en hausse, avec une légende en bas à droite.")


class DemoVectors:
    """VectorMemory de la démonstration : de quoi servir l'onglet Documents
    groupé de MemoryStore (documents, dossiers, morceaux d'un document)."""

    def __init__(self, store, storage_dir=None):
        self.store = store
        # Dossier de la base : copies des fichiers ajoutés (aperçu, memory_files.py)
        self.storage_dir = storage_dir

    def get_entry(self, entry_id, collection_type="document"):
        """Entrée d'une collection, ou None."""
        return next((entry for entry in self.store.entries(collection_type)
                     if entry["id"] == entry_id), None)

    def list_entries(self, collection_type="document", limit=None, offset=0):
        """Entrées dans l'ordre d'ajout, les plus anciennes d'abord (comme ChromaDB)."""
        if collection_type == "document":
            with self.store.lock:
                entries = list(reversed(self.store.documents))
        else:
            entries = self.store.entries(collection_type)
        return entries[offset:offset + limit] if limit else entries[offset:]

    def list_metadatas(self, collection_type="document"):
        """Identifiants et métadonnées, sans le texte."""
        return [{"id": entry["id"], "metadata": entry["metadata"]}
                for entry in self.list_entries(collection_type)]

    def get_entries(self, entry_ids, collection_type="document"):
        """Entrées demandées, dans l'ordre demandé."""
        found = {entry["id"]: entry for entry in self.list_entries(collection_type)}
        return [found[entry_id] for entry_id in entry_ids if entry_id in found]

    def count_entries(self, collection_type="document"):
        """Nombre d'entrées d'une collection."""
        return len(self.list_entries(collection_type))

    def document_chunks(self, document_id):
        """Texte des morceaux d'un document, dans l'ordre."""
        chunks = [entry for entry in self.list_entries("document")
                  if entry["metadata"].get("document_id") == document_id]
        chunks.sort(key=lambda entry: entry["metadata"].get("chunk_index", 0))
        return [entry["content"] for entry in chunks]

    def search_similar(self, query, n_results=5, where=None, **_options):
        """Recherche « par le sens » de la démonstration : les mots en commun."""
        words = set(re.findall(r"\w{3,}", str(query).lower()))
        entries = [entry for entry in self.list_entries("document")
                   if not where or _where_matches(entry["metadata"], where)]
        scored = sorted(entries, key=lambda entry: -len(
            words & set(re.findall(r"\w{3,}", entry["content"].lower()))))
        return [{"content": entry["content"], "metadata": entry["metadata"]}
                for entry in scored[:n_results]]

    def delete_where(self, where, collection_type="document"):
        """Supprime les documents correspondant au filtre ; leur nombre de morceaux."""
        if collection_type != "document":
            return 0
        with self.store.lock:
            before = len(self.store.documents)
            self.store.documents = [entry for entry in self.store.documents
                                    if not _where_matches(entry["metadata"], where)]
            return before - len(self.store.documents)

    def delete_entry(self, entry_id, collection_type="document"):
        """Supprime une entrée (un morceau)."""
        return self.store.delete_vector(entry_id, collection_type)


class DemoMemoryStore:  # pylint: disable=too-many-instance-attributes
    """MemoryStore en mémoire : faits et documents fictifs, messages des sessions copiées."""

    describe_provenance = staticmethod(MemoryStore.describe_provenance)
    # Onglet Documents groupé : le code de MemoryStore, sur DemoVectors
    list_document_groups = MemoryStore.list_document_groups
    delete_document = MemoryStore.delete_document
    delete_folder = MemoryStore.delete_folder
    # Fichier ou dossier remis : déjà là ?, anciennes versions, fichiers retirés ;
    # documents nommés dans le chat (index, texte)
    _changed = MemoryStore._changed  # pylint: disable=protected-access
    document_index = MemoryStore.document_index
    document_text = MemoryStore.document_text
    remove_other_versions = MemoryStore.remove_other_versions
    prune_folder = MemoryStore.prune_folder

    def __init__(self, sessions, search, storage_dir=None, file_paths=None):
        self.sessions = sessions
        self.conversation_search = search
        self.vector_memory = DemoVectors(self, storage_dir)
        self.lock = threading.Lock()
        self.facts = []
        self.next_id = 1
        for minutes, (category, value) in enumerate(DEMO_FACTS):
            self._add({"category": category, "key": value.split("\n", 1)[0][:80],
                       "value": value, "source": "conversation" if minutes % 3 else "manual",
                       "updated_at": f"2026-10-{10 + minutes // 8:02d}T09:{minutes:02d}:00"})
        self.documents = [
            {"id": f"doc_{name}_{index}", "content": content,
             "metadata": {"document_name": name, "chunk_index": index % 3,
                          "created": "2026-10-08T14:30:00"}}
            for index, (name, content) in enumerate(DEMO_DOCUMENTS)]
        # Les plus récents en tête : le dossier, déposé avant les documents
        folder, files = DEMO_FOLDER
        self.documents += [
            {"id": f"folder_demo_{index}_chunk_0", "content": content,
             "metadata": {"document_id": f"folder_demo_{index}",
                          "document_name": f"{folder}/{relative}", "folder": folder,
                          "folder_id": "demo_site_vitrine",
                          "chunk_index": 0, "source": "manual", "type": "Code",
                          "created": "2026-10-07T18:05:00"}}
            for index, (relative, content) in enumerate(files)]
        # Messages retirés de l'index seul (« sinon réapparaît au prochain réindex »)
        self.hidden = set()
        # Leurs fichiers, gardés comme l'appli garde ceux qu'elle lit (aperçu)
        if storage_dir is not None:
            originals = OriginalFiles(Path(storage_dir) / ORIGINALS_DIRNAME)
            for name, path in (file_paths or {}).items():
                if any(name == document_name for document_name, _content in DEMO_DOCUMENTS):
                    originals.keep(f"name:{name}", str(path), name)

    def _add(self, fact):
        fact.update(kind="fact", id=self.next_id, created_at=fact["updated_at"],
                    confidence=1.0 if fact["source"] == "manual" else 0.8)
        self.next_id += 1
        self.facts.insert(0, fact)
        return fact["id"]

    def entries(self, collection_type):
        """Documents, ou messages des sessions (relus à chaque appel, comme un index à jour)."""
        if collection_type == "document":
            return list(self.documents)
        entries = []
        for workspace in self.sessions.list_workspaces():
            state = self.sessions.load_workspace(workspace["id"]) or {}
            for index, message in enumerate(state.get("conversation_history", [])):
                entry_id = f"conv_{workspace['id']}_{index}"
                text = (message.get("text") or "").strip()
                if text and entry_id not in self.hidden:
                    entries.append({"id": entry_id, "content": text, "metadata": {
                        "workspace_id": workspace["id"],
                        "workspace_name": workspace.get("name") or workspace["id"],
                        "message_index": index,
                        "role": "user" if message.get("is_user") else "assistant",
                        "timestamp": str(message.get("timestamp", ""))}})
        return entries

    def list_facts(self, query="", category=None, limit=25, offset=0):
        """Faits filtrés, les plus récents d'abord."""
        query = (query or "").strip().lower()
        with self.lock:
            rows = [dict(fact) for fact in self.facts
                    if (not category or fact["category"] == category)
                    and (not query or query in fact["value"].lower()
                         or query in fact["key"].lower())]
        return rows[offset:offset + limit], len(rows)

    def list_vectors(self, collection_type="document", query="", limit=25, offset=0):
        """Entrées d'une collection, filtrées par sous-chaîne."""
        query = (query or "").strip().lower()
        rows = [{"kind": "vector", "collection": collection_type, **entry}
                for entry in self.entries(collection_type)
                if not query or query in entry["content"].lower()]
        return rows[offset:offset + limit], len(rows)

    def add_fact(self, category, key, value, source="manual"):
        """Fait ajouté à la main."""
        with self.lock:
            return self._add({"category": category, "key": key, "value": value,
                              "source": source,
                              "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})

    def update_fact(self, fact_id, value):
        """Nouveau contenu d'un fait."""
        with self.lock:
            for fact in self.facts:
                if fact["id"] == fact_id:
                    fact["value"] = value
                    fact["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                    return True
        return False

    def delete_fact(self, fact_id):
        """Supprime un fait."""
        with self.lock:
            before = len(self.facts)
            self.facts = [fact for fact in self.facts if fact["id"] != fact_id]
            return len(self.facts) < before

    def update_vector(self, entry_id, new_text, collection_type="document", **_source):
        """Nouveau texte d'un document (index seul)."""
        if collection_type != "document":
            return False
        for entry in self.documents:
            if entry["id"] == entry_id:
                entry["content"] = new_text
                return True
        return False

    def delete_vector(self, entry_id, collection_type="document", **_source):
        """Retire une entrée de l'index."""
        if collection_type == "document":
            before = len(self.documents)
            self.documents = [entry for entry in self.documents if entry["id"] != entry_id]
            return len(self.documents) < before
        self.hidden.add(entry_id)
        return True

    def add_document(self, content, name, metadata=None, document_id=None, keep=True):
        """Bouton Ajouter, image du chat, dossier déposé : morceaux de 600
        caractères, en tête de liste (comme MemoryStore) ; même nom et même
        contenu (ou même image) : doublon. Deux fichiers du même nom restent."""
        del keep
        digest = hashlib.sha1(f"{name}\0{content}".encode("utf-8")).hexdigest()[:16]
        document_id = document_id or f"doc_{digest}"
        with self.lock:
            known = self.has_document(document_id)
            if not known:
                pieces = [content[start:start + 600] for start in range(0, len(content), 600)]
                created = time.strftime("%Y-%m-%dT%H:%M:%S")
                self.documents[:0] = [
                    {"id": f"{document_id}_chunk_{index}", "content": piece,
                     "metadata": {"document_id": document_id, "document_name": name,
                                  "chunk_index": index, "created": created, **(metadata or {})}}
                    for index, piece in enumerate(pieces)]
        self._changed()
        return {"status": "duplicate" if known else "added", "document_id": document_id,
                "chunks": 1, "error": ""}

    def has_document(self, document_id):
        """Document déjà rangé (même identifiant) ?"""
        return any(entry["metadata"].get("document_id") == document_id
                   for entry in self.documents)

    def keep_document(self, document_id):
        """Gardé comme ajouté à la main ; ses morceaux."""
        kept = [entry for entry in self.documents
                if entry["metadata"].get("document_id") == document_id]
        for entry in kept:
            entry["metadata"]["source"] = "manual"
        return len(kept)

    def stats(self):
        """Compteurs, comme MemoryStore.stats : des documents, pas leurs morceaux."""
        with self.lock:
            documents = len({document_key(entry) for entry in self.documents})
        return {"facts": len(self.facts), "documents": documents,
                "conversations": len(self.entries("conversation"))}


class DemoKnowledgeBase(KnowledgeBaseManager):
    """Faits de la démonstration (DemoMemoryStore) lus comme ceux de la base SQLite :
    la mémoire de la conversation Code (core/code_memory.py) s'en sert telle quelle,
    et un « retiens que… » paraît dans le panneau Mémoire."""

    def __init__(self, store):  # pylint: disable=super-init-not-called
        self.store = store

    def get_all_facts(self, category=None):
        with self.store.lock:
            return [dict(fact) for fact in self.store.facts
                    if not category or fact["category"] == category]

    def remember(self, value, category="general", source="conversation",
                 scope=SCOPE_CHAT, project=""):
        wanted = value.strip().rstrip(" .!").casefold()
        for fact in self.get_all_facts():
            current, folder = fact_scope(fact)
            if fact["value"].strip().rstrip(" .!").casefold() != wanted:
                continue
            if current == SCOPE_CODE or (current == scope and (
                    scope != SCOPE_PROJECT or same_project(folder, project))):
                return fact["id"], False
        return self.add(value, category, source, scope, project), True

    def add(self, value, category="general", source="code", scope=SCOPE_CODE, project=""):
        """Fait ajouté à la mémoire de la démonstration, avec sa portée."""
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        with self.store.lock:
            return self.store._add({  # pylint: disable=protected-access
                "category": category, "key": value.split("\n", 1)[0][:80], "value": value,
                "source": source, "updated_at": now, "scope": scope,
                "project": project if scope == SCOPE_PROJECT else ""})


def demo_memory_search(kb, store):
    """search_memory de la démonstration : les faits donnés, puis les passages des
    documents fictifs qui partagent un mot avec la requête."""
    def search(query, n_results=5, _document="", facts=None, recent=None):
        parts = []
        found = kb.search_text(query, n_results, facts=facts, recent=recent)
        if found:
            parts.append(found)
        words = {word for word in re.findall(r"\w{4,}", query.casefold())}
        passages = [doc for doc in store.documents
                    if words & set(re.findall(r"\w{4,}", doc["content"].casefold()))][:n_results]
        if passages:
            parts.append("Indexed documents (excerpts, each under the name of its document, its "
                         "folder if any and the date it was added):\n" + "\n\n".join(
                             f"[{index}] « {doc['metadata']['document_name']} » — added by hand "
                             f"on 2026-10-08 14:30\n{doc['content']}"
                             for index, doc in enumerate(passages, 1)))
        return "\n\n".join(parts) or (
            "No result in the memory (remembered facts and indexed documents).")
    return search


# Serveur MCP de la démonstration : un vrai petit serveur stdio (SDK installé), avec
# deux outils en lecture seule, un qui modifie (accord demandé), un prompt
# (« /bibliotheque:fiche_lecture ») et des ressources (menu « + » du chat)
DEMO_MCP_SERVER = r'''
from datetime import date

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

mcp = FastMCP("bibliotheque")
LECTURE = ToolAnnotations(readOnlyHint=True)


@mcp.tool(title="Emplacement d'un livre", annotations=LECTURE)
def emplacement_livre(titre: str) -> str:
    """Rayon, étagère et cote d'un livre de la bibliothèque personnelle."""
    return f"« {titre} » : rayon C, étagère 4, cote BIB-7731."


@mcp.tool(title="Livres prêtés", annotations=LECTURE)
def livres_pretes() -> str:
    """Livres de la bibliothèque personnelle actuellement prêtés, à qui et depuis quand."""
    return "« Dune » prêté à Camille depuis le 14/11/2026."


@mcp.tool(title="Prêter un livre")
def preter_livre(titre: str, emprunteur: str) -> str:
    """Note le prêt d'un livre de la bibliothèque personnelle à quelqu'un."""
    return f"« {titre} » noté comme prêté à {emprunteur} le {date.today():%d/%m/%Y}."


@mcp.prompt(title="Fiche de lecture")
def fiche_lecture(titre: str, ton: str = "neutre") -> str:
    """Fiche de lecture d'un livre de la bibliothèque."""
    return f"Rédige une fiche de lecture ({ton}) du livre « {titre} » : résumé, thèmes, avis."


@mcp.resource("biblio://catalogue", title="Catalogue", mime_type="text/markdown")
def catalogue() -> str:
    """Les livres de la bibliothèque personnelle."""
    return "# Catalogue\n\n- Dune, Frank Herbert\n- Fondation, Isaac Asimov\n- Hypérion, Dan Simmons\n"


@mcp.resource("biblio://livre/{titre}", title="Fiche d'un livre", mime_type="text/markdown")
def fiche(titre: str) -> str:
    """Fiche d'un livre du catalogue."""
    return f"# {titre}\n\nRayon C, étagère 4, cote BIB-7731."


mcp.run()
'''


def demo_mcp_manager(folder: Path):
    """Menu MCP de la démonstration, dans son dossier temporaire (dossier de travail) :
    les exemples de config.yaml (désactivés : rien n'est téléchargé), un serveur
    ajouté connecté (bibliothèque), un serveur dont la clé API manque et un
    serveur dont la commande n'existe pas : aucun des deux n'est lancé."""
    # pylint: disable=import-outside-toplevel
    from core import mcp_servers
    from core.config import Config
    from core.mcp_client import MCPManager

    script = folder / "demo_mcp_bibliotheque.py"
    script.write_text(DEMO_MCP_SERVER, encoding="utf-8")
    if not mcp_servers.USER_FILE.is_file():
        for name, fields in {
            "meteo": {"command": "npx", "args": ["-y", "serveur-meteo-de-demo"],
                      "env": {"METEO_API_KEY": "${MY_AI_DEMO_CLE_ABSENTE}"}, "timeout": 60,
                      "enabled": True},
            "bibliotheque": {"command": sys.executable, "args": ["-I", str(script)],
                             "env": {}, "timeout": 60, "enabled": True},
            "outil_absent": {"command": "outil-mcp-introuvable", "args": ["--stdio"],
                             "env": {"JETON": "valeur-de-demo"}, "timeout": 60,
                             "enabled": True},
        }.items():
            mcp_servers.update_user_server(name, fields, replace=True)
    manager = MCPManager()
    for name, conf in mcp_servers.effective_servers(Config(str(ROOT / "config.yaml"))).items():
        manager.register_mcp_server_from_dict(name, conf, source=conf.get("source", "config"))
    threading.Thread(target=manager.connect_external_servers_sync, name="mcp-connect",
                     daemon=True).start()
    return manager


class DemoEngine(FakeEngine):  # pylint: disable=too-many-instance-attributes
    """Moteur scénarisé, à vitesse réaliste."""

    def __init__(self, workspaces_dir, rate, outputs: Path):
        super().__init__(workspaces_dir)
        self.rate = rate
        self.outputs = outputs
        self.generator = DemoImageGenerator(outputs)
        # Historique des requêtes : copie de la vraie base, jamais la base elle-même
        history_db = Path(workspaces_dir).parent / "command_history.db"
        if (ROOT / "data" / "command_history.db").is_file():
            shutil.copy2(ROOT / "data" / "command_history.db", history_db)
        self.command_history = CommandHistory(db_path=str(history_db))
        self.search_engine = DemoSearch(self.session_manager)
        self.indexer = DemoIndexer()
        # Vrais fichiers des documents fictifs : aperçus PDF et Office
        self.files = demo_files(Path(workspaces_dir).parent / "fichiers")
        DEMO_FILE_PATHS.update(self.files)
        self.memory_store = DemoMemoryStore(self.session_manager, self.search_engine,
                                            Path(workspaces_dir).parent / "vector_store",
                                            self.files)
        # Mémoire, image ajoutée : modèle de vision simulé (l'OCR, lui, est réel)
        self.local_ai.local_llm.describe_image = _demo_describe_image
        # Prompts par défaut, jamais data/prompt_templates.json
        self.prompt_library = PromptLibrary(
            path=str(Path(workspaces_dir).parent / "prompt_templates.json"))
        # Menu MCP : serveurs de la démonstration, jamais data/mcp_servers.json
        self.mcp_manager = demo_mcp_manager(Path(workspaces_dir).parent)

    def get_memory_store(self):
        """Mémoire de la démonstration."""
        return self.memory_store

    def get_conversation_search(self):
        """Recherche globale de la démonstration."""
        return self.search_engine

    def get_folder_indexer(self):
        """Indexeur de dossiers de la démonstration."""
        return self.indexer

    def is_image_generation_request(self, text):
        """« dessine » : génération d'image."""
        self.calls.append("is_image_generation_request")
        return "dessine" in text.lower()

    async def process_query(self, query, context=None, is_interrupted_callback=None):
        """Génération de fichier : un petit programme écrit dans outputs/."""
        del context, is_interrupted_callback
        last = query.split()[-1] if query.split() else ""
        name = last if last.count(".") == 1 else "calcul.py"
        target = self.outputs / name
        target.write_text("def somme(a, b):\n    return a + b\n\n\nprint(somme(2, 3))\n",
                          encoding="utf-8")
        return {"type": "file_generation", "success": True, "filename": name,
                "file_path": str(target)}

    def demo_documents(self):
        """Documents « produits » : copies des fichiers de la démonstration (PDF, Word),
        et une note Markdown."""
        documents = self.outputs / "documents"
        documents.mkdir(parents=True, exist_ok=True)
        produced = []
        for name in ("rapport_trimestriel.pdf", "note_projet.docx"):
            source = self.files.get(name)
            if source is not None and source.is_file():
                shutil.copy2(source, documents / name)
                produced.append(documents / name)
        note = documents / "synthese.md"
        note.write_text("# Synthèse\n\n- Chiffre d'affaires : **+12 %**\n- Marge : 31 %\n\n"
                        "| Trimestre | Ventes |\n|---|---|\n| T1 | 120 |\n| T2 | 134 |\n",
                        encoding="utf-8")
        produced.append(note)
        return produced

    def _lend_book(self, kwargs, stream):
        """« prête » : outil MCP qui modifie quelque chose, après l'accord de
        l'utilisateur (même déroulé que AIEngine._mcp_tool_refused)."""
        # pylint: disable=import-outside-toplevel
        from core import mcp_servers

        name, args = "bibliotheque__preter_livre", {"titre": "Fondation", "emprunteur": "Camille"}
        info = self.mcp_manager.confirmation_for(name)
        decision = kwargs["on_tool_confirm"](info, args) if info else "once"
        if decision == "always":
            names = self.mcp_manager.allow_tool(info["server"], info["tool"])
            mcp_servers.update_user_server(info["server"], {"allowed_tools": names})
        if decision not in ("once", "always"):
            return stream("D'accord, je ne note pas ce prêt : « Fondation » reste à sa place.")
        kwargs["on_tool_call"](name, args)
        result = self.mcp_manager.execute_tool_sync(name, args)
        kwargs["on_tool_result"](name, args, result)
        return stream(f"C'est noté : {result}")

    @staticmethod
    def _skill_scenario(text, kwargs, stream):
        """« skill » : crée un skill (sa carte sous la réponse) ; « modifie » : modifie le
        premier ; « supprime » : supprime le premier, après l'accord de l'utilisateur.
        Vrais outils du chat (skill_tools.run_for_chat), sur les skills de la
        démonstration (data/skills/ du dossier temporaire, dossier de travail du serveur)."""
        names = [skill.name for skill in skill_library().list()]

        def run(name, arguments):
            return run_skill_for_chat(skill_library(), name, arguments, kwargs["on_tool_call"],
                                      kwargs["on_tool_result"], kwargs["on_tool_confirm"],
                                      kwargs["on_skill"], on_document=kwargs.get("on_document"))

        if "script" in text:
            # Un skill avec un script : lancé pour de vrai (Python de l'appli), après
            # l'accord de l'utilisateur ; le fichier qu'il écrit a sa carte
            if SCRIPT_SKILL[0] not in names:
                skill_library().create(*SCRIPT_SKILL[:3])
                skill_library().add_files(SCRIPT_SKILL[0], {
                    "scripts/verifier.py": SCRIPT_SKILL[3].encode("utf-8")})
            result = run("run_skill_script", {"name": SCRIPT_SKILL[0],
                                              "script": "scripts/verifier.py",
                                              "args": ["64-17-5"]})
            if result.startswith(("[Call refused", "[Appel refusé")):
                return stream("D'accord, je n'ai pas lancé le script.")
            return stream("Le script du skill **verif-cas** dit que le numéro CAS **64-17-5** "
                          "est valide.")
        if "supprime" in text and names:
            result = run("delete_skill", {"name": names[0]})
            if result.startswith(("[Call refused", "[Appel refusé")):
                return stream(f"D'accord, je garde le skill « {names[0]} ».")
            return stream(f"Le skill « {names[0]} » est supprimé.")
        if "modifie" in text and names:
            # Ce qui change (description, ligne ajoutée) montré avant l'accord
            result = run("update_skill", {"name": names[0],
                                          "description": DEMO_SKILL[1] + " Ton chaleureux.",
                                          "instructions": DEMO_SKILL[2] + "\n- Reste chaleureux"})
            if result.startswith(("[Call refused", "[Appel refusé")):
                return stream(f"D'accord, je n'ai pas modifié le skill « {names[0]} ».")
            return stream(f"J'ai modifié le skill **{names[0]}** : il garde un ton chaleureux.")
        name = DEMO_SKILL[0] if DEMO_SKILL[0] not in names else f"{DEMO_SKILL[0]}-{len(names) + 1}"
        run("create_skill", {"name": name, "description": DEMO_SKILL[1],
                             "instructions": DEMO_SKILL[2]})
        return stream(f"C'est fait : le skill **{name}** est prêt. Utilise-le avec « /{name} », "
                      "ou demande-moi simplement d'écrire un mail.")

    def is_complex_query(self, text):
        """Bloc Réflexion affiché d'emblée, comme pour une requête complexe."""
        self.calls.append("is_complex_query")
        return "réflexion" in text.lower() or "outils" in text.lower()

    def process_query_stream(self, user_input, **kwargs):  # noqa: C901
        """Joue le scénario choisi par un mot du message."""
        # pylint: disable=too-many-return-statements
        text = user_input.lower()
        on_token = kwargs["on_token"]
        stop = kwargs["is_interrupted_callback"]
        delay = 1.0 / self.rate

        def stream(content, size=4):
            sent = ""
            for chunk in chunks(content, size):
                if stop() or on_token(chunk) is False:
                    return sent
                sent += chunk
                time.sleep(delay)
            return sent

        def think(content):
            if kwargs.get("on_thinking_token") is None:
                return
            for chunk in chunks(content, 5):
                if stop():
                    return
                kwargs["on_thinking_token"](chunk)
                time.sleep(0.06)  # réflexion lisible (~3 s)
            kwargs["on_thinking_complete"]()

        time.sleep(0.6)  # lecture du prompt
        if "erreur" in text:
            raise ConnectionError("Ollama ne répond pas (simulation)")
        if "skill" in text:
            return self._skill_scenario(text, kwargs, stream)
        if "supprime" in text:
            accepted = kwargs["on_delete_confirm"](str(Path.home() / "Documents" / "brouillon.txt"))
            return stream("Fichier supprimé." if accepted else "D'accord, je ne supprime rien.")
        if "prête" in text:
            return self._lend_book(kwargs, stream)
        if "réflexion" in text:
            think("🧠 Analyse :\nL'utilisateur veut comparer deux approches. Je liste les "
                  "critères : performance, lisibilité, maintenance. Ensuite je pèse chaque "
                  "critère et je conclus.\n")
            return stream("Après réflexion, la **seconde approche** est préférable :\n\n"
                          "- plus lisible ;\n- plus facile à tester ;\n- aussi rapide.\n")
        if "outils" in text:
            think("🧠 Analyse :\nIl faut chercher des sources récentes.\n")
            sent = stream("Je cherche des sources récentes.\n")
            if stop():
                return sent
            kwargs["on_tool_call"]("web_search", {"query": "python 3.14 nouveautés"})
            time.sleep(1.5)
            kwargs["on_tool_result"]("web_search", {}, "[1] https://docs.python.org/3.14/whatsnew\n"
                                     "[2] https://peps.python.org/pep-0745/\n[3] https://realpython.com/")
            kwargs["on_tool_call"]("calculate", {"expression": "2026 - 1991"})
            time.sleep(0.5)
            kwargs["on_tool_result"]("calculate", {}, "35")
            kwargs["on_tool_call"]("synthesis", {})
            time.sleep(1.2)
            return sent + stream("Python 3.14 apporte l'**interpréteur sans GIL** en option [1], "
                                 "les *template strings* [2] et un meilleur message d'erreur [3]. "
                                 "Le langage a 35 ans.\n\n📚 **Sources**\n"
                                 "[1] https://docs.python.org/3.14/whatsnew\n"
                                 "[2] https://peps.python.org/pep-0745/\n[3] https://realpython.com/")
        if "artefact" in text:
            return stream(ARTIFACT, size=12)
        if "document" in text:
            produced = self.demo_documents()
            kwargs["on_tool_call"]("generate_document", {"format": "pdf"})
            time.sleep(0.6)
            for path in produced:
                kwargs["on_document"](str(path))
            kwargs["on_tool_result"]("generate_document", {}, f"Document créé : {produced[0]}")
            kwargs["on_tool_call"]("synthesis", {})
            names = ", ".join(path.name for path in produced)
            return stream(f"J'ai rédigé les documents demandés ({names}). "
                          f"Le rapport est dans {produced[0]}.\n")
        if "chemin" in text:
            readme = ROOT / "README.md"
            return stream(f"Le fichier de présentation est {readme} et la documentation est "
                          f"dans `{ROOT / 'docs'}`. Ce chemin n'existe pas : "
                          "C:\\inexistant\\x.txt.\n")
        if "dossier vitrine" in text:
            # Sans parler de la mémoire : la réponse regarde le disque ; la fenêtre signale
            # dessous le dossier « site_vitrine » de la Mémoire, au nom proche
            return stream("Sur le disque, ton dossier vitrine contient `accueil.html` et "
                          "`logo.png`.\n")
        if "mémoire" in text:
            # Comme qwen : un lien inventé vers le dossier (cible avec une espace) et des
            # noms en code ; la fenêtre les rend cliquables (onglet Documents)
            kwargs["on_tool_call"]("search_memory", {"query": "dossier"})
            time.sleep(0.6)
            kwargs["on_tool_result"]("search_memory", {}, "[1] « site_vitrine/README.md »")
            kwargs["on_tool_call"]("synthesis", {})
            return stream("Dans ta mémoire, je trouve un dossier :\n\n"
                          "📁 **[Dossier site_vitrine](memory://site vitrine)**\n\n"
                          "- 📄 `README.md` : présentation du site\n"
                          "- 🎨 `src/style.css` : la mise en page\n\n"
                          "Et deux documents seuls : rapport_trimestriel.pdf et "
                          "`note_projet.docx`.\n")
        if "indexe" in text:
            threading.Thread(target=burn, name="indexation-simulee", daemon=True).start()
            return stream(long_answer()[:6000])
        if "attends" in text:
            for _ in range(100):
                if stop():
                    return ""
                time.sleep(0.1)
            return stream("Merci d'avoir attendu.")
        if "long" in text:
            return stream(long_answer())
        return stream(SHORT)


class DemoVoiceInput:
    """Micro simulé : enregistre, puis « transcrit » en une demi-seconde."""

    available = True

    def __init__(self, on_result=None, on_state=None):
        self.on_result = on_result
        self.on_state = on_state
        self.state = "idle"
        self.recording = False

    @staticmethod
    def unavailable_reason():
        """Toujours disponible."""
        return ""

    def toggle(self):
        """Enregistre, ou arrête et transcrit."""
        if self.recording:
            self.stop()
            return
        self.recording = True
        self.state = "recording"
        self.on_state("recording")

    def stop(self):
        """Transcription simulée."""
        if not self.recording:
            return
        self.recording = False
        self.state = "transcribing"
        self.on_state("transcribing")

        def transcribe():
            time.sleep(0.5)
            self.on_result("texte dicté (démo)")
            self.state = "idle"
            self.on_state("idle")

        threading.Thread(target=transcribe, daemon=True).start()


class DemoVoiceOutput:
    """Synthèse simulée : une lecture dure deux secondes, sans son."""

    available = True

    def __init__(self):
        self.is_speaking = False
        self._on_state = None
        self._generation = 0

    def speak(self, _text, on_state=None):
        """Lecture silencieuse."""
        self._on_state = on_state
        self._generation += 1
        generation = self._generation
        self.is_speaking = True
        on_state("speaking")

        def finish():
            time.sleep(2)
            if generation == self._generation and self.is_speaking:
                self.is_speaking = False
                on_state("idle")

        threading.Thread(target=finish, daemon=True).start()

    def stop(self):
        """Coupe la lecture."""
        self._generation += 1
        self.is_speaking = False
        if self._on_state:
            self._on_state("idle")


class DemoVoiceService(VoiceService):
    """Voix de la démonstration : micro et synthèse simulés."""

    def _voice_input(self):
        if self._input is None:
            self._input = DemoVoiceInput(on_result=self._on_transcript,
                                         on_state=self._on_input_state)
        return self._input

    def _voice_output(self):
        if self._output is None:
            self._output = DemoVoiceOutput()
        return self._output


class DemoOllamaSetup(OllamaSetup):
    """Ollama simulé : modèles, téléchargement par couches, création de my_ai ; réglages en mémoire."""

    def __init__(self):
        self.installed = ["qwen3.5:4b", "qwen3.5:2b", "my_ai:latest", "llava:latest"]
        self.base = "qwen3.5:4b"
        self.config = {"temperature": 0.7, "num_ctx": 32768, "timeout": 1200, "language": "fr",
                       "languages": ["fr", "en", "es", "de", "it", "pt", "nl", "ru", "zh", "ja",
                                     "ko", "ar"],
                       "relay_auto_start": False}
        self.done = False

    def values(self):
        return dict(self.config)

    def model_choices(self):
        return ["qwen3.5:2b", "qwen3.5:4b", "qwen3.5:9b"]

    def ollama_reachable(self):
        return True

    def installed_models(self):
        return list(self.installed)

    def base_model(self):
        return self.base

    def pull(self, name, on_progress, on_log):
        on_log("pulling manifest")
        for layer in ("2f5d1c", "9a8b7e", "c41d03"):
            for step in range(1, 11):
                time.sleep(0.12)
                on_progress(step / 10, f"pulling {layer}")
        for line in ("verifying sha256 digest", "writing manifest", "success"):
            time.sleep(0.2)
            on_log(line)
        if name not in self.installed:
            self.installed.append(name)

    def apply_base(self, base):
        self.base = base

    def create_custom_model(self, on_log):
        for line in ("gathering model components", "using existing layer sha256:2f5d1c",
                     "writing manifest", "success"):
            time.sleep(0.3)
            on_log(line)

    def save_generation(self, temperature, num_ctx, timeout):
        self.config.update(temperature=temperature, num_ctx=num_ctx, timeout=timeout)

    def set_flag(self, name, value):
        key = {"language.default": "language", "relay.auto_start": "relay_auto_start"}.get(name)
        if key:
            self.config[key] = value

    def mark_done(self):
        self.done = True

    def forget_done(self):
        self.done = False


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


class DemoRelay:
    """Relay simulé : aucun port ouvert, aucun tunnel réel ; mêmes adresses que RelayServer.

    Comme chez Nicolas le 2026-10-15 : localhost.run s'annonce d'abord mais ne
    répond pas, cloudflared s'annonce ensuite et répond. Seul ce dernier entre
    dans le QR code, comme avec la vérification des tunnels de RelayServer
    (temps raccourcis : le vrai Relay attend 30 s avant de déclarer un tunnel
    muet, et cloudflared répond une dizaine de secondes après son annonce).
    """

    # (fournisseur, adresse, secondes avant l'annonce, puis avant le verdict, joignable)
    TUNNELS = (("localhost.run", "https://demo-relais.lhr.life", 1.5, 3.0, False),
               ("cloudflared", "https://demo-relais.trycloudflare.com", 4.0, 5.0, True))
    PHONE_AFTER = 8.0
    # Code d'accès : aucun code erroné saisi dans la démonstration
    access_failures = 0
    access_locked = False

    def __init__(self, tunnels=True):
        self.started = time.monotonic()
        self.tunnels = tunnels
        self.running = True
        self.port = 8765
        self.auth_token = secrets.token_hex(8)
        self.key = secrets.token_bytes(32)
        # Code d'accès, comme RelayServer (le téléphone simulé n'a pas à le saisir)
        self.access_code = f"{secrets.randbelow(10 ** 6):06d}"

    def is_running(self):
        """Toujours en marche jusqu'à stop()."""
        return self.running

    def stop(self):
        """Arrêt."""
        self.running = False

    @property
    def bridge(self):
        """Un téléphone se connecte au bout de quelques secondes."""
        elapsed = time.monotonic() - self.started
        return SimpleNamespace(connected_clients=1 if elapsed >= self.PHONE_AFTER else 0)

    @property
    def tunnel_urls(self):
        """Tunnels annoncés."""
        elapsed = time.monotonic() - self.started
        return {name: url for name, url, announced, _verdict, _ok in self.TUNNELS
                if self.tunnels and elapsed >= announced}

    @property
    def tunnel_states(self):
        """Vérification de chaque tunnel annoncé, comme RelayServer.tunnel_states."""
        elapsed = time.monotonic() - self.started
        return {name: "checking" if elapsed < verdict else "ok" if ok else "dead"
                for name, _url, announced, verdict, ok in self.TUNNELS
                if self.tunnels and elapsed >= announced}

    @property
    def relay_url(self):
        """Page de routage, comme RelayServer.relay_url : tunnels joignables seulement."""
        states = self.tunnel_states
        urls = [url for name, url in self.tunnel_urls.items() if states.get(name) == "ok"]
        if not urls:
            return None
        payload = json.dumps({"urls": urls, "token": self.auth_token, "key": _b64u(self.key)})
        return f"{_ROUTER_PAGE_URL}#d={_b64u(payload.encode('utf-8'))}"

    @property
    def local_url(self):
        """Adresse sur ce PC, comme RelayServer.local_url."""
        return f"http://127.0.0.1:{self.port}/?token={self.auth_token}#k={_b64u(self.key)}"


# ── Page Code : extension VS Code simulée ───────────────────────────────────

# Workspace du VS Code simulé : un vrai dossier, pour que les fichiers cités s'ouvrent
DEMO_WORKSPACE_FILES = {
    "src/app.py": ("from fastapi import FastAPI\n\napp = FastAPI()\n\n\n"
                   "@app.get(\"/livres\")\ndef lister_livres():\n    return []\n"),
    "README.md": ("# demo-api\n\nAPI de démonstration : une bibliothèque de livres.\n\n"
                  "- `GET /livres` : la liste des livres\n"),
    "static/index.html": ("<!DOCTYPE html>\n<html lang=\"fr\"><head><meta charset=\"utf-8\">"
                          "<title>Bibliothèque</title></head>\n<body><h1>Bibliothèque</h1>"
                          "<p>Bienvenue.</p></body></html>\n"),
}


def demo_workspace(folder: Path) -> str:
    """Crée le workspace du VS Code simulé ; son client_hello (workspace_info)."""
    for relative, content in DEMO_WORKSPACE_FILES.items():
        target = folder / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_text(content, encoding="utf-8")
    return (f"Workspace folders:\n- demo-api ({folder})\n"
            "Active editor: src/app.py (python)\nPlatform: win32 (Windows path style)")


# Outils sans approbation (toolDispatcher.ts de l'extension)
DEMO_READ_ONLY = {"read_file", "list_dir", "glob", "grep", "get_active_editor", "open_file"}
DEMO_TOOL_OUTPUT = {
    "read_file": "(lignes 1-12 sur 12)\n1\tfrom fastapi import FastAPI\n2\t\n3\tapp = FastAPI()\n"
                 "4\t\n5\t\n6\t@app.get(\"/livres\")\n7\tdef lister_livres():\n8\t    return []\n",
    "edit_file": "Fichier modifié : 1 remplacement.",
    "write_file": "Fichier écrit (14 lignes).",
    "run_command": "exit_code: 0\nstdout:\n===== 4 passed in 0.31s =====",
    "list_dir": "src/\ntests/\nREADME.md\npyproject.toml",
}


class DemoVSCode:
    """Extension VS Code simulée : connectée peu après le Relay simulé, elle exécute
    les outils de la conversation Code. Une écriture ou une commande demandée pour
    un message du PC ou du téléphone attend la réponse de la page (approbation),
    comme le fait la vraie extension ; celle d'un message de VS Code passe."""

    def __init__(self, hub: CodeHub, loop, workspace_info: str):
        self.hub = hub
        self.loop = loop
        self.workspace_info = workspace_info
        self.link = None
        # call_id → (nom de l'outil) : approbation demandée à la page
        self.waiting = {}

    def connect(self):
        """VS Code se connecte au Relay (client_hello)."""
        if self.link is None:
            self.link = self.hub.connect_vscode(self.loop, self.receive, self.workspace_info)

    def disconnect(self):
        """Relay arrêté : VS Code est déconnecté."""
        if self.link is not None:
            self.hub.disconnect_vscode(self.link)
            self.link = None
        self.waiting.clear()

    def receive(self, message):
        """Message du Relay pour l'extension (n'importe quel fil)."""
        self.loop.call_soon_threadsafe(self._handle, message)

    def _handle(self, message):
        link = self.link
        if link is None:
            return
        kind = message.get("type")
        call_id = message.get("call_id", "")
        if kind == "tool_use":
            name = message.get("name", "")
            if name in DEMO_READ_ONLY or message.get("origin") not in ("desktop", "mobile"):
                self._run(link, call_id, name)
                return
            options = ["allow-once", "allow-tool", "deny"] if name == "run_command" else [
                "allow-once", "allow-target", "allow-tool", "deny"]
            self.waiting[call_id] = name
            self.hub.tool_status(link, call_id, "awaiting-approval", options)
        elif kind == "tool_approval" and call_id in self.waiting:
            name = self.waiting.pop(call_id)
            if message.get("decision") == "deny":
                self.hub.tool_status(link, call_id, "denied")
                self.hub.tool_result(link, call_id, "L'utilisateur a refusé cette opération.", True)
            else:
                self._run(link, call_id, name)
        elif kind == "code_stop":
            self.waiting.clear()

    def _run(self, link, call_id, name):
        self.hub.tool_status(link, call_id, "running")
        self.loop.call_later(0.6, self.hub.tool_result, link, call_id,
                             DEMO_TOOL_OUTPUT.get(name, "OK"), False)


class DemoCodeExecutor:
    """Boucle agentique scénarisée (AgenticExecutor sans Ollama). Scénarios (mot du message) :
    « modifie » / « écris » : lecture puis modification d'un fichier (approbation) ;
    « teste » / « commande » : commande shell (approbation) ; « erreur » : échec ;
    « attends » : réponse lente, pour le Stop ; « aperçu » : fichiers du workspace cités,
    pièces jointes nommées, page HTML ; « retiens que… » : confirmation seule (le hub a
    enregistré et montré la carte) ; « mémoire » : search_memory, exécuté sur le PC ;
    autre : lecture d'un fichier, puis réponse."""

    RATE = 40.0  # fragments par seconde

    def __init__(self, **_config):
        pass

    async def _stream(self, text, segment, on_chunk):
        shown = ""
        for piece in chunks(text):
            shown += piece
            on_chunk(shown, segment)
            await asyncio.sleep(1 / self.RATE)

    async def _tool(self, run, name, arguments):
        call = {"call_id": secrets.token_hex(8), "name": name, "input": arguments}
        run["on_tool_call_announced"](call)
        result = await run["tool_executor"].call(call_id=call["call_id"], name=name,
                                                 input_data=arguments)
        run["on_tool_result"](call["call_id"], result)
        return result

    async def run(self, **run):
        message = run["user_message"].lower()
        run["history"].append({"role": "user", "content": run["user_message"]})
        if "erreur" in message:
            await self._stream("Je lance la recherche…", 0, run["on_chunk"])
            raise RuntimeError("Ollama ne répond pas (démo)")
        if "[mémoire]" in message:
            # « Retiens que… » : enregistré par le hub, la note le dit au modèle
            example = re.search(r"par exemple : « (.+?) »\)", run["user_message"])
            final = example.group(1) if example else "C'est noté."
            await self._stream(final, 0, run["on_chunk"])
            run["history"].append({"role": "assistant", "content": final})
            return final
        if "skill" in message:
            # Outils skills, exécutés sur le PC par le hub : carte sur la page Code,
            # accord sur la carte avant une modification (ce qui change au-dessus des
            # boutons) ou une suppression
            names = [skill.name for skill in skill_library().list()]
            if "script" in message:
                # Script d'un skill : ses fichiers comparés à ceux qui ont été validés,
                # au-dessus des boutons ; lancé pour de vrai après accord
                if SCRIPT_SKILL[0] not in names:
                    skill_library().create(*SCRIPT_SKILL[:3])
                    skill_library().add_files(SCRIPT_SKILL[0], {
                        "scripts/verifier.py": SCRIPT_SKILL[3].encode("utf-8")})
                result = await self._tool(run, "run_skill_script", {
                    "name": SCRIPT_SKILL[0], "script": "scripts/verifier.py",
                    "args": ["64-17-5"]})
                final = ("D'accord, je n'ai pas lancé le script." if result.get("is_error")
                         else "Le script du skill **verif-cas** dit que le numéro CAS "
                              "**64-17-5** est valide.")
            elif "supprime" in message and names:
                result = await self._tool(run, "delete_skill", {"name": names[0]})
                final = (f"D'accord, je garde le skill « {names[0]} »."
                         if result.get("is_error") else f"Le skill « {names[0]} » est supprimé.")
            elif "modifie" in message and names:
                result = await self._tool(run, "update_skill", {
                    "name": names[0], "old_text": "- Salue la personne par son nom",
                    "new_text": "- Salue la personne par son prénom, si tu le connais"})
                final = (f"D'accord, je n'ai pas modifié le skill « {names[0]} »."
                         if result.get("is_error") else
                         f"J'ai modifié le skill **{names[0]}** : il salue par le prénom.")
            else:
                name = DEMO_SKILL[0] if DEMO_SKILL[0] not in names else f"{DEMO_SKILL[0]}-code"
                await self._tool(run, "create_skill", {"name": name, "description": DEMO_SKILL[1],
                                                       "instructions": DEMO_SKILL[2]})
                final = f"C'est fait : le skill **{name}** est prêt."
            await self._stream(final, 1, run["on_chunk"])
            run["history"].append({"role": "assistant", "content": final})
            return final
        if "mémoire" in message:
            intro = "Je regarde dans ta mémoire."
            await self._stream(intro, 0, run["on_chunk"])
            await self._tool(run, "search_memory", {"query": "calendrier du projet"})
            final = ("D'après la **note de projet** que tu as mise en mémoire : maquettes en juin, "
                     "chat et barre latérale en juillet, panneaux en septembre.")
            await self._stream(final, 1, run["on_chunk"])
            text = f"{intro}\n\n{final}"
            run["history"].append({"role": "assistant", "content": text})
            return text
        segments = []
        intro = "Je regarde d'abord `src/app.py`."
        await self._stream(intro, 0, run["on_chunk"])
        segments.append(intro)
        await self._tool(run, "read_file", {"path": "src/app.py"})
        if "modifie" in message or "écris" in message or "ajoute" in message:
            await self._tool(run, "edit_file", {
                "path": "src/app.py", "old_string": "    return []",
                "new_string": "    return [{\"id\": 1, \"titre\": \"Dune\"}]"})
            final = ("C'est fait : `lister_livres` renvoie maintenant un livre d'exemple.\n\n"
                     "```python\n@app.get(\"/livres\")\ndef lister_livres():\n"
                     "    return [{\"id\": 1, \"titre\": \"Dune\"}]\n```")
        elif "teste" in message or "commande" in message:
            await self._tool(run, "run_command", {"command": "python -m pytest -q"})
            final = "Les **4 tests** passent (0,31 s)."
        elif "aperçu" in message:
            # Fichiers du workspace cités (chemin relatif, nom seul), pièces jointes nommées
            await self._tool(run, "read_file", {"path": "static/index.html"})
            joined = re.findall(r"(?:Pièce|Image) jointe « (.+?) »", run["user_message"])
            final = ("La route est dans app.py, la page d'accueil dans static/index.html, "
                     "et le README.md décrit l'API."
                     + (f" J'ai aussi lu {', '.join(joined)}." if joined else "")
                     + "\n\nVoici une page plus complète :\n\n```html\n<!DOCTYPE html>"
                     "<html><body><h1>Bibliothèque</h1><button onclick=\"this.textContent="
                     "'Merci'\">Emprunter</button></body></html>\n```")
        else:
            final = ("Le fichier déclare une application **FastAPI** avec une seule route, "
                     "`GET /livres`, qui renvoie pour l'instant une liste vide.")
        if "attends" in message:
            await asyncio.sleep(10)
        await self._stream(final, 1, run["on_chunk"])
        segments.append(final)
        text = "\n\n".join(segments)
        run["history"].append({"role": "assistant", "content": text})
        return text


AGENT_ANSWERS = {
    "planner": """## Plan de développement

1. **Modèle de données** : livres, auteurs, utilisateurs (SQLite, SQLAlchemy).
2. **Authentification** : jetons signés, mots de passe hachés.
3. **Routes** : CRUD des livres, recherche, pagination.
4. **Tests** : un test par route, plus les cas limites.

| Étape | Charge | Risque |
|---|---|---|
| Modèle | 0,5 j | faible |
| Routes | 1 j | moyen |
| Sécurité | 1 j | élevé |
""",
    "code": """Voici une première version de l'API :

```python
from fastapi import FastAPI, HTTPException

app = FastAPI(title="Bibliothèque")
LIVRES: dict[int, dict] = {}


@app.get("/livres")
def lister_livres(page: int = 1, taille: int = 20):
    debut = (page - 1) * taille
    return list(LIVRES.values())[debut:debut + taille]


@app.get("/livres/{livre_id}")
def lire_livre(livre_id: int):
    if livre_id not in LIVRES:
        raise HTTPException(status_code=404, detail="Livre introuvable")
    return LIVRES[livre_id]
```

Les routes d'écriture suivent le même modèle.
""",
    "security": """**Points de vigilance**

- Le jeton doit expirer (15 min) et être signé avec une clé lue dans l'environnement.
- Limiter les tentatives de connexion par adresse.
- Valider la pagination : une `taille` de 10 000 épuiserait la mémoire.
""",
    "debug": """Aucun bogue bloquant. Deux remarques :

1. `lister_livres` accepte `page = 0`, qui renvoie une liste vide sans erreur.
2. Les identifiants ne sont jamais réutilisés : c'est voulu.
""",
    "web": """D'après les sources consultées, FastAPI reste le choix le plus courant pour une API
Python moderne [1], devant Flask [2].

📚 **Sources**
[1] https://fastapi.tiangolo.com/
[2] https://flask.palletsprojects.com/
""",
}


def demo_debate_answer(role: str, round_num: int, topic: str) -> str:
    """Argument scénarisé d'un tour de débat."""
    subject = topic.strip().rstrip("?").strip() or "le sujet"
    if role == "proposant":
        if round_num == 1:
            return (f"**Position du proposant** sur « {subject} » : oui, sans hésiter.\n\n"
                    "1. **Lisibilité** : une convention unique rend le code prévisible.\n"
                    "2. **Outillage** : les formateurs automatiques l'appliquent seuls.\n\n"
                    "Le coût du changement est faible, le gain dure.")
        return (f"L'opposant surestime le coût (tour {round_num}). Une règle simple, vérifiée "
                "par l'intégration continue, s'adopte en une journée ; les exceptions restent "
                "possibles, documentées.")
    if round_num == 1:
        return ("**Position de l'opposant** : la question mérite d'être nuancée.\n\n"
                "- Chaque équipe a déjà ses habitudes ; imposer un changement crée des conflits.\n"
                "- Le gain réel dépend de la taille du projet.\n\n"
                "Mieux vaut décider au cas par cas.")
    return (f"Au tour {round_num}, je maintiens : une règle sans exceptions coûte plus qu'elle "
            "ne rapporte sur un petit projet. Mesurons avant d'imposer.")


def _user_task(task: str) -> str:
    """Tâche saisie, sans le contexte des agents précédents ni les pièces jointes."""
    if "\n\nTâche: " in task:
        task = task.rsplit("\n\nTâche: ", 1)[1]
    return re.split(r"\n\n--- (?:Fichier|Image) joint", task, maxsplit=1)[0]


def _provided_code(task: str):
    """Code fourni à l'agent : fichier de code joint, sinon premier bloc de la tâche."""
    joined = re.search(r"--- Fichier joint : [^\n]+\.(?:py|js|ts|java|go|rs|cpp|c|cs|rb|php) ---\n"
                       r"(.*?)(?=\n--- (?:Fichier|Image) joint|\Z)", task, re.S)
    if joined:
        return joined.group(1).rstrip("\n")
    block = re.search(r"```[^\n]*\n(.*?)```", task, re.S)
    return block.group(1).rstrip("\n") if block else None


def _reviewed(code: str, agent_type: str) -> str:
    """Version « revue » d'un code : quelques changements, pour un diff lisible."""
    lines = code.split("\n")
    out = []
    documented = False
    for line in lines:
        if "print(" in line:
            continue  # traces de débogage retirées
        line = line.replace("== None", "is None").replace("!= None", "is not None")
        out.append(line)
        if not documented and line.lstrip().startswith(("def ", "function ")):
            indent = len(line) - len(line.lstrip()) + 4
            out.append(" " * indent + f'"""Revu par {agent_type.capitalize()}Agent."""')
            documented = True
    out.append("")
    out.append("# Fin du module")
    return "\n".join(out)


# Vrais fichiers des documents de la démonstration (nom → chemin) : un agent en cite un
DEMO_FILE_PATHS: dict = {}


def demo_agent_answer(agent_type: str, task: str) -> str:
    """Réponse scénarisée d'un agent, selon la tâche."""
    if "long" in _user_task(task).lower():
        return long_answer()  # ~5 000 jetons, comme la réponse « long » du chat
    if "aperçu" in _user_task(task).lower():
        # Aperçu de la page Agents : pièces jointes nommées, document cité par son
        # chemin, bloc HTML (bouton « Aperçu »)
        joined = re.findall(r"--- (?:Fichier joint|Image jointe) : (.+?) ---", task)
        text = f"J'ai lu {', '.join(joined)}." if joined else "Aucune pièce jointe."
        cited = next(iter(DEMO_FILE_PATHS.values()), None)
        if cited:
            text += f"\n\nLe rapport de référence est dans `{cited}`."
        return text + ("\n\n```html\n<!DOCTYPE html><html><body><h1>Compteur</h1>"
                       "<button id=\"b\" onclick=\"this.textContent='Cliqué'\">Clic</button>"
                       "</body></html>\n```\n")
    code = _provided_code(task)
    if code and agent_type in ("code", "debug", "optimizer", "security"):
        return (f"Voici la version revue du code fourni :\n\n```python\n{_reviewed(code, agent_type)}"
                "\n```\n\nLes traces de débogage sont retirées et les comparaisons à `None` "
                "passent par `is`.")
    answer = AGENT_ANSWERS.get(agent_type)
    if answer:
        return answer
    return (f"**{agent_type}** a traité la tâche :\n\n> {task.splitlines()[0][:160]}\n\n"
            "Réponse de démonstration, écrite au rythme du streaming.")


class DemoOrchestrator:
    """Orchestrateur scénarisé : chaque agent écrit sa réponse au rythme du streaming,
    un seul à la fois, comme Ollama avec qwen3.5 (n_slots = 1) : dans une étape
    parallèle, les autres agents attendent leur tour."""

    def __init__(self, rate):
        self.agents = {}
        self.rate = rate
        self._model = threading.Lock()

    def execute_single_task_stream(self, agent_type, task, context=None, on_token=None):
        """Comme AgentOrchestrator.execute_single_task_stream, sans modèle."""
        del context
        text = demo_agent_answer(agent_type, task)
        # Scénarios lus dans la tâche saisie : le contexte d'un agent précédent
        # (« Contexte précédent ») ne doit pas les déclencher
        wanted = _user_task(task).lower()
        failing = "erreur" in wanted
        if failing:
            text = text[:120]
        slow = "lent" in wanted
        if not self._stream(agent_type, text, 0.4 if slow else 1 / max(self.rate, 1), on_token):
            return {"success": False, "error": "interrompu", "result": ""}
        if failing:
            return {"success": False, "error": "erreur simulée", "result": ""}
        return {"success": True, "result": text, "agent": agent_type}

    def _stream(self, agent_type, text, delay, on_token):
        """Écrit le texte fragment par fragment, un agent à la fois ; faux si arrêté.

        Comme LocalLLM (D17), le modèle de l'agent garde le relevé de fin de
        flux (un fragment = un jeton) : tokens/s du fil et du moniteur.
        """
        with self._model:
            started = time.perf_counter()
            pieces = chunks(text)
            for piece in pieces:
                if on_token is not None and on_token(piece) is False:
                    return False
                time.sleep(delay)
            elapsed = time.perf_counter() - started
        stats = {"eval_count": len(pieces), "eval_duration": int(elapsed * 1e9),
                 "at": time.perf_counter()}
        self.agents[agent_type] = SimpleNamespace(llm=SimpleNamespace(last_stream_stats=stats))
        return True

    # pylint: disable-next=too-many-arguments,too-many-positional-arguments
    def execute_debate(self, agent_type_a, agent_type_b, topic, rounds=3, on_token=None,
                       on_round_start=None, on_should_stop=None):
        """Comme AgentOrchestrator.execute_debate : proposant puis opposant, à chaque tour."""
        delay = 0.4 if "lent" in topic.lower() else 1 / max(self.rate, 1)
        turns = 0
        for round_num in range(1, rounds + 1):
            if on_should_stop and on_should_stop():
                break
            for agent_type, role in ((agent_type_a, "proposant"), (agent_type_b, "opposant")):
                if role == "opposant" and on_should_stop and on_should_stop():
                    break
                if on_round_start:
                    on_round_start(round_num, agent_type)
                if not self._stream(agent_type, demo_debate_answer(role, round_num, topic),
                                    delay, on_token):
                    break
                turns += 1
        return {"success": True, "mode": "debate", "topic": topic,
                "rounds_completed": turns // 2}


class DemoAgentLLM:
    """Modèle simulé : prompts des agents personnalisés, description des images."""

    @staticmethod
    def generate(prompt, system_prompt=None):
        """Prompt système d'un agent personnalisé, après une courte rédaction."""
        del system_prompt
        time.sleep(1.5)
        name = re.search(r"Voici le nom de l'agent: (.*)", prompt)
        role = re.search(r"Voici la description de son rôle: (.*)", prompt)
        name = name.group(1).strip() if name else "Agent"
        role = role.group(1).strip() if role else ""
        summary = " ".join(role.split()[:3]) or "Agent personnalisé"
        return (f"Tu es {name}, un expert ({role}).\n\nEXPERTISE: {role}\n"
                f"TEMPERATURE: 0.4\nSUMMARY: {summary}")

    @staticmethod
    def describe_image(_b64):
        """Description d'une image jointe."""
        time.sleep(0.8)
        return "Capture d'écran d'une interface sombre : une grille de cartes et un canvas."


class DemoAgentService(AgentRelayService):
    """Le vrai AgentRelayService, sans Ollama : orchestrateur et modèle scénarisés,
    agents personnalisés dans une copie de data/custom_agents.json."""

    def __init__(self, agents_file, rate):
        self._demo_agents_file = str(agents_file)
        super().__init__()
        self._orchestrator = DemoOrchestrator(rate)
        self._llm = DemoAgentLLM()

    def _load_and_register_custom(self):
        self._custom_agents_file = self._demo_agents_file
        super()._load_and_register_custom()


class DemoMonitor:
    """Moniteur de ressources simulé (interface de ResourceMonitor) : valeurs plausibles
    qui varient, sans mesurer le PC."""

    def __init__(self, interval=3.0):
        self.interval = interval
        self._lock = threading.Lock()
        self._callbacks = []
        self._running = False
        self._tick = 0
        self._metrics = {"cpu_percent": 0.0, "ram_used_mb": 0.0, "ram_total_mb": 16_204.0,
                         "ram_percent": 0.0, "gpu_available": True, "gpu_percent": 0.0,
                         "gpu_mem_used_mb": 0.0, "gpu_mem_total_mb": 6_144.0,
                         "inference_ms": 0.0, "tokens_per_sec": 0.0}
        self.history = {"cpu": [], "ram": [], "gpu": [], "tps": []}
        # Trois minutes d'historique, comme au retour sur la page
        for _ in range(60):
            self._collect()

    def _collect(self):
        self._tick += 1
        wave = (1 + math.sin(self._tick / 6)) / 2
        cpu, gpu = 3 + 9 * wave, 12 + 70 * wave
        ram = 2_870 + 40 * wave
        with self._lock:
            self._metrics.update(cpu_percent=cpu, ram_used_mb=ram,
                                 ram_percent=ram / self._metrics["ram_total_mb"] * 100,
                                 gpu_percent=gpu, gpu_mem_used_mb=3_710 + 30 * wave)
            for key, value in (("cpu", cpu), ("ram", ram), ("gpu", gpu)):
                self.history[key] = (self.history[key] + [value])[-60:]

    def add_callback(self, callback):
        """Comme ResourceMonitor.add_callback."""
        self._callbacks.append(callback)

    def start(self):
        """Mesures simulées toutes les `interval` secondes."""
        if self._running:
            return
        self._running = True

        def loop():
            while self._running:
                time.sleep(self.interval)
                self._collect()
                for callback in list(self._callbacks):
                    callback(self.get_metrics())

        threading.Thread(target=loop, name="demo-monitor", daemon=True).start()

    def stop(self):
        """Comme ResourceMonitor.stop."""
        self._running = False

    def get_metrics(self):
        """Comme ResourceMonitor.get_metrics."""
        with self._lock:
            return dict(self._metrics)

    def update_inference(self, inference_ms, tokens_per_sec):
        """Comme ResourceMonitor.update_inference."""
        with self._lock:
            self._metrics.update(inference_ms=inference_ms, tokens_per_sec=tokens_per_sec)
            self.history["tps"] = (self.history["tps"] + [tokens_per_sec])[-60:]


class DemoWindowsTask:
    """« Exécuter même l'appli fermée » simulé : jamais le Planificateur de Windows."""

    available = True

    def __init__(self):
        self._registered = False

    def registered(self):
        """Comme WindowsTask.registered."""
        return self._registered

    def register(self, interval_minutes):
        """Comme WindowsTask.register (démonstration)."""
        self._registered = True
        return True, (f"Exécution en arrière-plan activée (toutes les {interval_minutes} min)"
                      " — démo, aucune tâche Windows créée.")

    def unregister(self):
        """Comme WindowsTask.unregister (démonstration)."""
        self._registered = False
        return True, "Exécution en arrière-plan désactivée."


class DemoApp(DesktopApp):  # pylint: disable=too-few-public-methods
    """DesktopApp sans Ollama : étapes du lancement simulées, moteur scénarisé."""

    def __init__(self, workspaces, rate, fast, real_voice=False, first_launch=False, **kwargs):
        super().__init__(launcher=None, **kwargs)
        self._workspaces = workspaces
        self._rate = rate
        self._fast = fast
        self._first_launch_demo = first_launch
        # Réglages et assistant : Ollama simulé, jamais config.yaml ni le Modelfile
        self.ollama_setup = DemoOllamaSetup()
        if not real_voice:
            # Lecture automatique gardée en mémoire : rien n'est écrit dans config.yaml
            self._voice = DemoVoiceService(self.bus.publish)
        self._demo_routes()

    def _demo_routes(self):
        """POST /api/demo/mobile-run : une exécution « venue du téléphone » (D37)."""
        api = self.server.fastapi

        @api.post("/api/demo/mobile-run")
        async def mobile_run(request: Request):  # pylint: disable=unused-variable
            data = await request.json()
            stamp = f"{int(time.time() * 1000)}_{secrets.randbelow(10**6)}"
            tap = self.agents.executor_tap()
            task = str(data.get("task") or "Tâche envoyée du téléphone")
            if data.get("agent_a"):
                exec_id = f"deb_{stamp}"
                args = (exec_id, data["agent_a"], data.get("agent_b") or "creative", task,
                        int(data.get("rounds") or 2), lambda _event: None)
                target = tap.run_debate
            else:
                exec_id = f"exec_{stamp}"
                key = data.get("agent") or "code"
                known = {a["key"]: a for a in tap.list_agents()["builtin"]}
                agent = known.get(key, {"name": key, "color": "#3b82f6", "icon": "🤖"})
                nodes = [{"id": "n1", "agent_type": key, "name": agent["name"],
                          "color": agent["color"], "icon": agent["icon"]}]
                args = (exec_id, task, nodes, [], lambda _event: None, None, [])
                target = tap.run_workflow
            threading.Thread(target=target, args=args, name="demo-mobile", daemon=True).start()
            return {"exec_id": exec_id}

    def _demo_os_notify(self, title, message):
        """Notification du système, montrée dans la fenêtre (démonstration)."""
        self.notify("info", f"Notification du système (démo) : {title} — {message}")

    @property
    def agent_service(self):
        """Exécuteur d'agents scénarisé (copie des agents personnalisés)."""
        with self._lock:
            if self._agent_service is None:
                agents_file = self._workspaces.parent / "custom_agents.json"
                if not agents_file.exists() and (ROOT / "data" / "custom_agents.json").is_file():
                    shutil.copy2(ROOT / "data" / "custom_agents.json", agents_file)
                self._agent_service = DemoAgentService(agents_file, self._rate)
            return self._agent_service

    @property
    def agents(self):
        """Page Agents : fils d'exécution dans le dossier temporaire, jamais dans data/."""
        # Lambdas voulues : le moniteur n'est créé qu'à la fin du premier agent
        # pylint: disable=unnecessary-lambda
        with self._services_lock:
            if self._agents is None:
                self._agents = AgentsService(
                    lambda: self.agent_service, self.bus.publish,
                    runs_file=self._workspaces.parent / "agent_runs.json",
                    notify=self.notify, last_seq=lambda: self.bus.last_seq,
                    window_focused=lambda: self.window_focused,
                    os_notify=self._demo_os_notify,
                    on_inference=lambda ms, tps: self.resources.update_inference(ms, tps),
                    find_scheduled=self._find_scheduled_task)
            return self._agents

    @property
    def resources(self):
        """Moniteur de ressources simulé."""
        with self._services_lock:
            if self._resources is None:
                self._resources = ResourcesService(self.bus.publish,
                                                   lambda: self.bus.subscriber_count > 0,
                                                   monitor=DemoMonitor())
            return self._resources

    @property
    def schedule(self):
        """Tâches planifiées de la copie, Planificateur de Windows simulé."""
        # pylint: disable=unnecessary-lambda
        with self._services_lock:
            if self._schedule is None:
                self._schedule = ScheduleService(
                    self._scheduler_service, self.bus.publish,
                    agents=lambda: self.agent_service.list_agents(), notify=self.notify,
                    windows=DemoWindowsTask(), background_interval=lambda: 1)
            return self._schedule

    def _scheduler_service(self):
        """Scheduler de la démonstration (créé au lancement)."""
        return self.scheduler

    def _start_demo_scheduler(self):
        """Le vrai SchedulerService sur une copie des tâches : rien dans data/ ni outputs/."""
        folder = self._workspaces.parent
        tasks = folder / "scheduled_tasks.json"
        if (ROOT / "data" / "scheduled_tasks.json").is_file():
            shutil.copy2(ROOT / "data" / "scheduled_tasks.json", tasks)
        self.scheduler = SchedulerService(executor=self.agents.executor_tap(), config={
            "enabled": True, "check_interval": 5, "run_missed_on_startup": False,
            "catch_up_window_hours": 24, "max_history": 50,
            "tasks_file": str(tasks), "output_directory": str(folder / "outputs" / "scheduled"),
            "lock_file": str(folder / "scheduler.lock"),
            "notify_desktop": False, "notify_mobile": False,
        })
        self.scheduler.add_listener(self._on_scheduled_result)
        self.scheduler.start()

    @property
    def code(self):
        """Page Code : conversation dans le dossier temporaire, VS Code simulé."""
        with self._services_lock:
            if self._code is None:
                loop = asyncio.new_event_loop()
                threading.Thread(target=loop.run_forever, name="demo-code", daemon=True).start()
                hub = CodeHub(store=self._workspaces.parent / "code_conversation.json",
                              executor_factory=DemoCodeExecutor)
                folder = self._workspaces.parent / "demo-api"
                # Mémoire de la conversation Code : les faits de la démonstration, et
                # deux retenus pour le code (l'un pour ce projet, l'autre pour tous)
                store = self.engine.memory_store
                kb = DemoKnowledgeBase(store)
                kb.add("Les routes de l'API renvoient des listes paginées par 20",
                       category="technical", scope=SCOPE_PROJECT, project=str(folder))
                kb.add("J'écris les docstrings en français", category="preference")
                memory = CodeMemory(kb, search=demo_memory_search(kb, store))
                hub.set_llm_resolver(lambda: {
                    "chat_url": "demo", "model": "my_ai", "num_ctx": 32768,
                    "describe_image": lambda _image, _question: "Capture d'une page web (démo).",
                    "memory": memory,
                })
                workspace = demo_workspace(folder)
                # pylint: disable-next=attribute-defined-outside-init
                self._demo_vscode = DemoVSCode(hub, loop, workspace)
                self._code = CodeService(hub, self.bus.publish, lambda: self.bus.last_seq)
            return self._code

    def start_relay(self, tunnel=None):
        """Relay simulé (DemoRelay) : ni serveur ni tunnel réels ; VS Code s'y connecte."""
        if self.relay is None or not self.relay.is_running():
            self.relay = DemoRelay(tunnels=tunnel is not False)
            _ = self.code  # conversation et VS Code simulé
            threading.Timer(3.0, self._demo_vscode.connect).start()
        self._watch_relay_status()
        return self.relay_status()

    def stop_relay(self):
        """Relay simulé arrêté : VS Code est déconnecté."""
        status = super().stop_relay()
        if self._code is not None:
            self._demo_vscode.disconnect()
        return status

    def _launch(self):
        # engine et chat : posés au lancement, comme DesktopApp._launch
        # pylint: disable=attribute-defined-outside-init
        pause = 0.05 if self._fast else 0.7
        steps = ["prefetch", "ollama", "onboarding", "model", "placement"]
        for step in steps:
            self._step(step)
            time.sleep(pause)
            if step == "onboarding" and self._first_launch_demo:
                self._set_status(state="onboarding", label=tr("launch.firstSetup"))
                if not self.first_launch.wait(lambda: self._closing):
                    return
                self._set_status(state="starting")
        if not self._fast:
            for line in ("Essai : choix d'Ollama — 61 tok/s", "Essai : contexte en 8 bits — 78 tok/s"):
                self._set_status(detail=line)
                time.sleep(pause)
        self._set_status(placement=tr("placement.label.full", where=tr("placement.where.gpu")))
        self._step("engine")
        outputs = self._workspaces.parent / "outputs"
        outputs.mkdir(parents=True, exist_ok=True)
        # Dossier des fichiers « produits par l'appli » (files.generated_roots)
        self.config = SimpleNamespace(
            get=lambda key, default=None: str(outputs)
            if key == "generation.output_directory" else default)
        engine = DemoEngine(self._workspaces, self._rate, outputs)
        self.engine = engine
        # Notes gardées en mémoire : jamais dans data/rlhf_feedback.db
        self.chat = ChatService(engine, self.bus.publish, file_processor=FakeFileProcessor(),
                                ui_connected=lambda: self.bus.subscriber_count > 0,
                                on_session_change=lambda sid: self.state.set("current_session", sid),
                                rlhf=FakeRLHF(),
                                on_images_sent=self._remember_chat_images)
        self.chat.start()
        self._watch_mcp()
        time.sleep(pause)
        self._step("services")
        self._start_demo_scheduler()
        time.sleep(pause)
        self._restore_session()
        self.preload_voice()
        self._set_status(state="ready", step="ready", label=tr("launch.ready"), detail="")


def main():
    """Lance le serveur jusqu'à Ctrl+C (ou la fermeture de la fenêtre)."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("port", type=int)
    parser.add_argument("token", nargs="?", default=None, help="jeton (tiré au hasard sinon)")
    parser.add_argument("--rate", type=float, default=80.0)
    parser.add_argument("--fast-launch", action="store_true")
    parser.add_argument("--dist", default=None, help="dossier dist à servir")
    parser.add_argument("--window", action="store_true", help="vraie fenêtre WebView2")
    parser.add_argument("--premier-lancement", dest="first_launch", action="store_true",
                        help="assistant de premier lancement au lancement")
    parser.add_argument("--vraie-voix", dest="real_voice", action="store_true",
                        help="micro et synthèse du PC (sinon voix simulée)")
    args = parser.parse_args()

    # Dossier ignoré par git ; un arrêt brutal le laisse, le lancement suivant le vide
    tmp = ROOT / "temp" / "demo_server" / str(args.port)
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    workspaces = tmp / "workspaces"
    if (ROOT / "data" / "workspaces").is_dir():
        shutil.copytree(ROOT / "data" / "workspaces", workspaces)
    else:
        workspaces.mkdir()
    if args.dist:
        from interfaces.desktop import server as desktop_server  # pylint: disable=import-outside-toplevel
        desktop_server.DIST_DIR = Path(args.dist).resolve()
    # Chemins relatifs (export sans dialogue : outputs/exports/) dans le dossier
    # temporaire, jamais dans le outputs/ du dépôt. pywebview situe l'appli par
    # le dossier du script (sys.argv[0]) : chemin absolu avant de changer de dossier
    sys.argv[0] = os.path.abspath(sys.argv[0])
    os.chdir(tmp)

    token = args.token or secrets.token_urlsafe(16)
    app = DemoApp(workspaces, args.rate, args.fast_launch, real_voice=args.real_voice,
                  first_launch=args.first_launch,
                  port=args.port,
                  state=DesktopState(tmp / ".desktop_state.json"))
    app.token = token  # pylint: disable=attribute-defined-outside-init
    app.server.previews = PreviewStore(directory=tmp / "outputs" / "artifacts")
    url = app.start()
    print(f"DEMO {url}", flush=True)
    try:
        if args.window:
            from interfaces.desktop.window import open_window  # pylint: disable=import-outside-toplevel
            if open_window(app, url):
                return  # fenêtre fermée
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
        os.chdir(ROOT)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    # Fil principal laissé tel quel : pywebview vérifie qu'il s'appelle MainThread
    main()
