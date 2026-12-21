# 📖 Guide d'Installation - My Personal AI

## 🎯 Vue d'Ensemble

My Personal AI est une **IA 100% locale** avec un système de contexte de **10 Millions de tokens RÉEL** fonctionnant entièrement sur votre machine sans dépendances cloud obligatoires. Cette installation vous guide pour mettre en place votre IA privée et sécurisée.

## ⚡ Installation Rapide (5 minutes)

### 1. Prérequis Système

**Configuration minimale:**
- **Python 3.11 à 3.14** (3.12 au plus sur Mac Intel, voir ci-dessous)
- **4 GB RAM** (8 GB recommandé, 16 GB idéal pour 10M tokens)
- **500 MB d'espace disque** (1 GB recommandé pour cache et documents)
- **Windows/Linux/macOS** supportés

> ⚠️ **Mac Intel (x86_64) : Python 3.12 maximum.** PyTorch ne publie plus de
> build x86_64 au-delà de la version 2.2.2, dont les wheels s'arrêtent à
> Python 3.12 (idem numpy 1.26.4). Sous Python 3.13+, `pip install` échoue.
> `launch.sh` vérifie ce point et s'arrête avec un message explicite.
> Apple Silicon, Windows et Linux ne sont pas concernés.
>
> D'autres paquets ne publient plus de wheel macOS x86_64 dans leurs dernières
> versions : sur Mac Intel, `requirements.txt` les garde sur la dernière qui en
> a une, sans quoi pip tenterait de compiler leurs sources. PyMuPDF reste en
> 1.x, cryptography en 48.0.1, et bcrypt, tiré par chromadb (la mémoire), en
> 5.0.0 : sa 5.1.0 du 1er décembre 2026 ne s'y installe qu'avec Rust 1.85 ou
> plus.

> ⚠️ **Python 3.10 et 3.15 : non pris en charge.** Python 3.10 est en fin de
> vie depuis le 1er octobre 2026 : Pillow 13, websockets 17, PyMuPDF 2 et
> torch 2.15, qui corrigent des failles, ne s'y installent plus. Python 3.15
> n'a pas encore de version d'onnxruntime (tiré par chromadb et
> faster-whisper) : `pip install -r requirements.txt` y échoue. Les lanceurs
> (`launch.bat`, `launch.sh`, `launch_unified.py`, `main.py`) s'arrêtent hors
> de 3.11 à 3.14 avec un message qui donne la version à installer.

> 🔒 **Correctif de sécurité de Python du 25 octobre 2026.** Des clés de
> l'autorité de certification intermédiaire eMudhra ont été compromises le
> 20 octobre 2026. Python 3.14.10, 3.13.18, 3.12.16 et 3.11.18 les refusent dans
> le module `ssl` (CVE-2026-115557), même pour pip et pour les connexions qui
> utilisent les autorités de certifi. Avec une version antérieure de sa
> branche, My_AI démarre quand même, mais avertit au lancement (dans la
> console, ou par une notification quand il est lancé depuis l'épingle de la
> barre des tâches) : ses connexions HTTPS, dont les installations
> automatiques de pip, sont moins protégées contre une interception.
> - **Windows et Mac Apple Silicon** : installez Python 3.14.10 ou plus récent
>   depuis python.org, seule branche qui a encore des installeurs. Avec un
>   dossier `venv/`, recréez-le avec ce Python, puis
>   `pip install -r requirements.txt`.
> - **Linux et Mac Intel** : installez le Python corrigé de votre distribution
>   ou de votre gestionnaire de paquets (Homebrew, MacPorts, pyenv…) ; les
>   branches 3.11 à 3.13 ne publient plus que leurs sources. Un correctif
>   rétroporté sans changement de numéro de version est reconnu : My_AI
>   cherche les clés refusées dans le module `_ssl` de Python.
- **Connexion internet** (installation uniquement, optionnelle ensuite pour recherche web)

**Configuration recommandée:**
- Python 3.14.10 ou plus récent
- 16 GB RAM
- 2 GB d'espace disque
- Processeur multi-core (pour opérations parallèles)
- GPU (optionnel, pour accélération PyTorch)
- **Ollama** (optionnel mais recommandé pour des réponses de qualité LLM)

### 2. Installation Complète

```bash
# 1. Cloner ou télécharger le projet
cd My_AI

# 2. Créer un environnement virtuel (recommandé)
python -m venv venv

# Activer l'environnement virtuel:
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# 3. Installer toutes les dépendances
pip install -r requirements.txt

# 4. Vérifier l'installation
python -c "import webview, fastapi; print('Installation réussie!')"
```

### 3. Installation Ollama (Optionnel mais Recommandé)

Ollama permet d'avoir des réponses générées par un vrai LLM local.

> 💡 **Le plus simple : laissez l'assistant de configuration faire.** Après avoir installé Ollama (Étape 1 ci-dessous), lancez My_AI : au **tout premier démarrage**, un assistant détecte votre matériel (RAM, cœurs CPU, VRAM GPU), **recommande, télécharge et configure** le modèle automatiquement (création de `my_ai` incluse). Les Étapes 2 et 3 ci-dessous ne servent que pour une installation manuelle. Vous pourrez changer de modèle à tout moment via le **panneau Réglages** (en bas de la barre latérale, ou Ctrl+virgule).

**Étape 1 : Installer Ollama**
```bash
# Télécharger depuis https://ollama.com/download
# Installer selon votre OS (Windows, macOS, Linux)
```

**Étape 2 : Télécharger un modèle**
```bash
# Modèle recommandé pour 16 GB RAM
ollama pull qwen3.5:9b

# OU modèle plus léger pour 8 GB RAM
ollama pull qwen3.5:4b
```

**Étape 2b : Analyse d'images (rien à installer avec qwen3.5)**

qwen3.5 voit les images : `my_ai`, qui en part, répond lui-même aux questions sur une image jointe, sans second modèle à télécharger ni à garder en mémoire.

Un modèle vision dédié ne sert que si le `Modelfile` part d'un modèle qui ne voit pas les images (mistral, llama3.2…) :
```bash
ollama pull minicpm-v            # Bonne qualité (5.5 GB)
ollama pull llama3.2-vision      # Haute qualité mais lourd (7.9 GB)
ollama pull llava:13b            # Plus performant mais plus lourd
ollama pull bakllava             # Alternative
ollama pull moondream            # Plus léger
```

> **Note :** My_AI prend le modèle de chat s'il voit les images ; sinon le premier installé parmi qwen3.5, minicpm-v, llama3.2-vision, llava, bakllava et moondream, puis tout autre modèle qu'Ollama déclare capable de voir. Le modèle dédié décrit l'image, puis `my_ai` rédige la réponse.

**Étape 3 : Créer le modèle personnalisé**
```bash
# Dans le répertoire My_AI
.\create_custom_model.bat
```

**Vérifier l'installation :**
```bash
ollama list  # Voir les modèles installés
ollama run qwen3.5:4b "Bonjour"  # Tester
```

> **Note:** Si Ollama n'est pas installé, l'IA utilisera automatiquement le mode fallback (CustomAIModel avec patterns).

### 3.5. Génération d'Images (Optionnel — texte → image)

**Rien à installer dans la plupart des cas.** À la première demande de génération d'image (« génère une image de… »), si aucun backend n'est détecté, My_AI **télécharge et lance automatiquement ComfyUI portable** (Windows/NVIDIA, Python+CUDA embarqués — n'altère pas votre environnement) ainsi qu'un modèle par défaut. La progression s'affiche dans le chat.

- **Aucune dépendance Python** ajoutée pour les backends HTTP (ComfyUI / AUTOMATIC1111-Forge) : My_AI leur parle en localhost.
- Pour **désactiver** l'auto-installation : `config.yaml` → `image_generation.auto_setup: false`.
- Pour **choisir un autre backend** (Forge recommandé sur petite VRAM, ou `diffusers` 100% pip tous GPU/CPU) et les compromis VRAM : voir **[IMAGE_GENERATION.md](IMAGE_GENERATION.md)**.

> **Non-Windows / non-NVIDIA :** l'auto-installation du portable n'est pas disponible — installez ComfyUI ou AUTOMATIC1111/Forge manuellement (procédure dans [IMAGE_GENERATION.md](IMAGE_GENERATION.md)).

### 4. Lancement Rapide

```bash
# Via le lanceur (menu interactif)
.\launch.bat            # Windows
./launch.sh             # macOS / Linux

# Lancement direct de la fenêtre (recommandé)
python launch_unified.py

# OU via main.py (fenêtre seule, avec l'Ollama déjà lancé)
python main.py --mode gui

# Lancement CLI
python main.py
```

La fenêtre s'ouvre tout de suite sur un écran de chargement qui nomme chaque étape
(Ollama, modèle `my_ai`, placement, moteur), puis passe au Chat.

### 5. Mises à jour (`git pull`)

```bash
git pull
.\launch.bat            # ou ./launch.sh, python launch_unified.py, python main.py
```

Inutile de relancer `pip install -r requirements.txt` : au démarrage, My_AI
installe les paquets de `requirements.txt` qui manquent ou dont la version ne
convient plus (par exemple `rapidocr` pour l'OCR), sans toucher aux autres.

- La vérification n'est refaite que si `requirements.txt` a changé depuis le
  dernier lancement où tout était en place : un lancement ordinaire n'est pas ralenti.
- Un paquet dont l'installation échoue est signalé avec la commande qui affiche
  l'erreur, et n'est retenté qu'au prochain changement du fichier.
- Pour désactiver : variable d'environnement `MY_AI_SKIP_DEPS_SYNC=1`.

**Modèles téléchargés au premier lancement** (une seule fois, dans le cache
Hugging Face) :

| Modèle | Taille | Usage |
|---|---|---|
| `granite-embedding-107m-multilingual` (IBM, Apache 2.0) | 228 Mo | Mémoire et recherche sémantique, passages des longs documents : une question trouve la réponse même dans une autre langue |
| `all-MiniLM-L6-v2` | 90 Mo | Repli de la mémoire si Granite manque (déjà en cache sur les installations plus anciennes) |
| `mmarco-mMiniLMv2-L12-H384-v1` (Apache 2.0) | 470 Mo | Reranking multilingue de la mémoire avec Granite, téléchargé en arrière-plan la première fois |

Granite se télécharge au premier lancement. Sur une installation mise à jour
qui ne l'a pas encore, il se télécharge en arrière-plan : l'app reste utilisable
pendant ce temps (mémoire sur MiniLM, passages choisis par mots-clés), puis la
mémoire passe à Granite au lancement suivant et se réindexe en arrière-plan
(voir [MEMORY.md](MEMORY.md#-recherche-multilingue)). Un téléchargement
interrompu par la fermeture de l'app reprend au lancement suivant. Pour s'en
passer et garder MiniLM :

```yaml
# config.yaml
optimization:
  rag:
    embedding_model: "sentence-transformers/all-MiniLM-L6-v2"
    multilingual_passages: false
```

## 📦 Dépendances Principales

### Core Dependencies (Requis)
```
click>=8.0.0              # CLI interface
aiohttp>=3.14.4           # Async HTTP (3.14.4 : 8 avis de sécurité corrigés)
requests>=2.31.0          # HTTP requests
urllib3>=2.8.1            # Moteur de requests (2.8.1 : page web piégée, GHSA-3964-798m-7ccq)
certifi>=2026.11.20       # Autorités de certification de requests (hygiène : 49 racines retirées depuis la 2024.2.2)
beautifulsoup4>=4.12.0    # Web scraping
soupsieve>=4.1.4          # Sélecteurs CSS de beautifulsoup4 (4.1.4 : avis jusqu'au 01/12/2026 ; Python 3.11.5+)
pyyaml>=6.0.5             # Configuration (6.0.5 : CVE-2026-142207)
python-dotenv>=1.0.0      # Environment variables
```

### Document Processing (Requis)
```
PyMuPDF>=1.24.3          # PDF processing (primaire ; <2 sur Mac Intel, sans wheel 2.x)
pypdf>=7.4.2             # PDF processing (fallback ; remplace PyPDF2, arrêté en 2022)
rapidocr>=3.9.2          # OCR des PDF scannés (hors ligne)
python-docx>=0.8.11      # DOCX processing + génération
openpyxl>=3.1.0          # Excel files (lecture + génération)
python-pptx>=0.6.21      # PowerPoint files (lecture + génération)
reportlab>=4.0.0         # PDF generation
arabic-reshaper>=3.0.0   # Arabe des PDF : lettres liées
python-bidi>=0.4.2       # Arabe des PDF : ordre de droite à gauche
```

> Au lancement, `utils/requirements_sync.py` installe les lignes de
> `requirements.txt` ajoutées depuis la dernière fois (un `git pull` suffit).

> L'aperçu **natif** des documents Word, PowerPoint et Excel dans le volet
> latéral passe par `comtypes`, installé sous Windows avec `pyttsx3` (lecture
> vocale). Sans visionneuse native (pas d'Office, macOS, Linux), et sur le
> téléphone ou dans VS Code, l'aperçu montre les pages du PDF qu'en tire Office
> ou, à défaut, **LibreOffice** (facultatif : `soffice` dans le PATH, ou installé
> à son emplacement habituel sous Windows et macOS). Sans l'un ni l'autre, il
> retombe sur un rendu HTML.

### Interface graphique (Requis pour la fenêtre)
```
pywebview>=6.2           # Fenêtre native (WebView2 sous Windows, GTK ou Qt ailleurs)
pythonnet>=3.1           # Pont .NET de pywebview, Windows (3.1 ou plus pour Python 3.14)
fastapi>=0.165.2         # Serveur local de la fenêtre (127.0.0.1) ; 0.163.2 : GHSA-f56c-v883-vx8r ; 0.165.2 : OpenTelemetry 1.46
opentelemetry-sdk>=1.44.0  # Relevé avec FastAPI pour chromadb (voir requirements.txt)
uvicorn>=0.23.0          # Serveur ASGI
pillow>=13.0.0           # Image processing (13.0.0 : une quarantaine d'avis corrigés)
websockets>=17.4         # WebSocket du Relay, via uvicorn
```

> L'interface (React + TypeScript) est livrée **déjà construite** dans `frontend/dist/` :
> Node n'est pas nécessaire pour lancer l'appli, seulement pour la modifier
> (`npm install` puis `npm run dev` dans `frontend/`).
>
> - **Windows** : la fenêtre utilise WebView2, fourni avec Windows 10 et 11.
> - **macOS** : WebKit du système, piloté par pyobjc (installé avec pywebview).
> - **Linux** : GTK (PyGObject et WebKit2GTK) ou Qt (`pip install "pywebview[qt]"`).
>
> Sans fenêtre possible (pywebview ou WebView2 absents), l'interface s'ouvre dans le
> navigateur par défaut.

### Machine Learning (Requis)
```
torch>=2.6.0             # PyTorch (2.6 : minimum de transformers 5 ; 2.2.2 sur Mac Intel)
transformers>=5.10.0     # Modèles (5.10.0 : six avis de la 4.x corrigés ; 4.x sur Mac Intel)
scikit-learn>=1.3.0      # ML algorithms
sentence-transformers>=5.6.0  # Embeddings (5.6.0 : GHSA-jhr6-gm9c-rqjv)
rapidfuzz                # Fuzzy matching
tiktoken                 # Token counting (compatible Llama 3 / cl100k_base)
```

> transformers 5 tire huggingface-hub 2.x, qui télécharge les modèles avec
> httpx2 et hf-xet au lieu de requests. Une installation existante y passe
> d'elle-même au premier lancement qui suit la mise à jour (synchronisation des
> dépendances).
>
> **Mac Intel** : PyTorch s'y arrête à 2.2.2, trop ancien pour transformers 5.
> La pile y reste en transformers 4.57, qui garde six avis de sécurité corrigés
> seulement en 5.x, surtout du code exécuté depuis un modèle piégé. My_AI ne
> charge que des modèles connus : MiniLM, ms-marco et mmarco (révision figée)
> pour le reranking, Granite à révision figée et Whisper.

### Saisie Vocale / Voice Mode (Requis pour la dictée dans le GUI)

```
faster-whisper>=1.0.0    # Transcription locale (Whisper, multi-langue)
sounddevice>=0.4.6       # Capture micro cross-platform
```

> Le modèle Whisper `small` (~150 Mo) est téléchargé **automatiquement au premier clic sur le bouton micro** (cache HuggingFace dans `~/.cache/huggingface/hub/`). Pas de pré-téléchargement nécessaire.
>
> **Linux / macOS** : `sounddevice` requiert `portaudio` installé au niveau système :
> - Debian/Ubuntu : `sudo apt install libportaudio2`
> - macOS : `brew install portaudio`
> - Windows : aucune action — la lib est embarquée dans le wheel `sounddevice`.

### Sortie Vocale / Text-to-Speech (Requis pour la lecture des réponses)

```
pyttsx3>=2.90            # Synthèse vocale locale via le moteur de l'OS
```

> **100% local, aucun téléchargement** : pyttsx3 pilote le moteur de synthèse de l'OS.
> - **Windows** : SAPI5 (installe automatiquement `pywin32` / `comtypes`)
> - **macOS** : NSSpeechSynthesizer (intégré)
> - **Linux** : nécessite `espeak-ng` (`sudo apt install espeak-ng`)

> ⏱️ **macOS — temps d'installation.** `pyttsx3` déclare une dépendance sur le
> paquet parapluie `pyobjc`, qui installe ~200 bindings de frameworks Apple
> (AVKit, CallKit, ShazamKit, PencilKit…) alors que la synthèse vocale n'utilise
> que Foundation et AppKit. C'est le principal poste de temps à l'installation
> sur Mac. La dépendance est déclarée par pyttsx3 lui-même, à toutes ses
> versions : l'épingler n'y change rien.
>
> Si ce coût vous gêne et que vous n'avez pas besoin de la lecture vocale,
> installez sans elle — le bouton 🔊 affichera simplement « indisponible », sans
> rien casser :
> ```bash
> grep -v '^pyttsx3' requirements.txt > /tmp/req-sans-tts.txt
> pip install -r /tmp/req-sans-tts.txt
> ```
>
> La voix est **choisie selon la langue détectée** de la réponse (via `langdetect`). Utilisation : bouton de lecture sous chaque réponse, ou bouton **« Lecture automatique »** en bas de la barre latérale.

### Monitoring GPU (Optionnel)

Le monitoring GPU dans l'onglet Agents détecte automatiquement votre carte graphique. Installez **uniquement le package correspondant à votre GPU** :

```bash
# NVIDIA (nécessite les drivers NVIDIA)
pip install pynvml GPUtil

# AMD (nécessite ROCm ou drivers AMDGPU + Microsoft C++ Build Tools pour compiler)
pip install pyamdgpuinfo

# Windows — tout GPU (infos basiques : nom et VRAM totale, pas d'usage en temps réel)
pip install wmi
```

**Ordre de détection automatique :** NVIDIA (pynvml) → NVIDIA (GPUtil) → AMD (pyamdgpuinfo) → AMD (rocm-smi CLI) → Windows WMI

> **Sans ces packages**, l'application fonctionne normalement. GPU et VRAM ne sont simplement pas mesurés dans la page Agents.

### Modules v7.0.0 (Optionnel — dégradation gracieuse si absents)
```
fastapi>=0.165.2         # API REST locale
uvicorn>=0.23.0          # Serveur ASGI pour FastAPI
langdetect>=1.0.9        # Détection automatique de langue
diskcache>=5.6.0         # Cache web persistant
reportlab>=4.0.0         # Export PDF des conversations
```

### My_AI Relay (Optionnel — accès mobile)
```
fastapi>=0.165.2         # Serveur WebSocket Relay (partagé avec l'API REST) ; envois bornés avant lecture
starlette>=1.11.2        # Base de FastAPI (1.11.0 : formulaire piégé, GHSA-g2cf-gvmv-xqv6)
uvicorn>=0.23.0          # Serveur ASGI (partagé avec l'API REST)
qrcode[svg]>=7.4.2       # Génération du QR code d'accès
requests>=2.31.0         # Téléchargement automatique de cloudflared
python-multipart>=0.0.37 # Parsing multipart pour POST /api/upload (pièces jointes mobiles)
```

> **cloudflared** (tunnel HTTPS) est téléchargé automatiquement par My_AI au premier démarrage du Relay. Vous pouvez aussi le placer manuellement dans `tools/cloudflared.exe` (Windows) ou `tools/cloudflared` (Linux/macOS).
>
> Le tunnel **localhost.run** (et serveo, s'il est activé) passe par le client `ssh`, intégré à Windows 10+, macOS et Linux : sans lui, le Relay ne lance que cloudflared.
>
> `fastapi` et `uvicorn` sont aussi requis par la fenêtre de l'appli (son serveur local).

### Extension VS Code (Optionnel — assistant agentique pour développeurs)

L'extension **My_AI Relay** est publiée sur le **Marketplace VS Code** sous l'identifiant `gonicolas12.my-ai`. Depuis sa **v1.1.0**, elle expose un mode **agentique** : le LLM local côté hôte peut lire, modifier, créer des fichiers, lancer des commandes shell et chercher dans le workspace VS Code, via 9 outils délégués au client, consulter la mémoire de My_AI (`search_memory`, exécuté sur le PC) et lire, créer, modifier ou supprimer des skills (outils exécutés sur le PC aussi). Les opérations destructives demandent l'approbation de l'utilisateur, et les chemins sont sandboxés au workspace ouvert par défaut. Depuis la **v1.7.2**, les cartes de la mémoire (« Retenu », « Recherche dans la mémoire ») s'affichent aussi dans la vue de l'extension.

**Installation côté utilisateur** (aucune dépendance Python supplémentaire) :

```bash
# Depuis VS Code : Extensions (Ctrl+Shift+X) → recherche "My_AI Relay" → Install
# OU en ligne de commande :
code --install-extension gonicolas12.my-ai
```

Puis : démarrez le Relay sur votre PC hôte (**Relay** en haut de la barre latérale, ou Ctrl+R) → dès qu'un tunnel répond, cliquez sur **Copier** dans le panneau (la chaîne de connexion est le lien du QR code) → collez la chaîne dans VS Code via la commande *My_AI Relay : Se connecter* → saisissez le **code d'accès** affiché sous le QR code (6 chiffres, nouveau à chaque démarrage du Relay). À la première connexion l'extension envoie un `client_hello { client_kind: "vscode" }` chiffré au Relay, qui bascule la session en mode agentique.

> 💡 **Recommandation modèle.** Le mode agentique fonctionne avec n'importe quel modèle Ollama (le format `<tool_use>{...}</tool_use>` est parsé côté hôte sans dépendre de l'API tools native). Pour des refactors multi-fichiers ou du scaffolding de projets, un modèle 4B ou plus (`qwen3.5:4b`, `qwen3.5:7b`...) est recommandé ; les 2B suffisent pour des éditions ponctuelles.

> 🔧 **Optionnel — installer ripgrep** (`rg`) sur le PATH du PC qui exécute l'extension : l'outil `grep` l'utilisera pour des recherches plus rapides. Sinon un fallback JS est utilisé automatiquement.

**Build local de l'extension** (uniquement si vous voulez modifier le code) :

```bash
cd vscode_extension
npm install              # ~170 packages, Node 22+
npm run build            # esbuild → dist/extension.js
npm run package          # → my-ai-X.Y.Z.vsix
code --install-extension my-ai-X.Y.Z.vsix --force
```

> Node 22 ou plus récent : `@vscode/vsce` 4.1, qui empaquette l'extension, l'exige.
> Prenez au moins la 22.24.0, la 24.24.0 ou la 26.15.1 : les deux premières sont
> les versions de sécurité du 09/12/2026, et la 26.15.1 (17/12/2026) corrige une
> faille critique de `JSON.parse` propre à Node 26.

> Voir [`vscode_extension/README.md`](../vscode_extension/README.md) (EN) ou [`vscode_extension/README.fr.md`](../vscode_extension/README.fr.md) (FR) pour la documentation complète, la liste exhaustive des outils, et les détails du flux d'approbation.

### Advanced Features (Optionnel)
```
faiss-cpu>=1.7.4         # Semantic search
peft>=0.4.0              # LoRA fine-tuning
bitsandbytes>=0.40.0     # Quantization (hors macOS : aucune wheel publiée)
sqlalchemy>=2.0.0        # Database ORM
cryptography>=50.0.0     # Encryption (50.0.0 : trois avis corrigés ; 48.0.1 sur Mac Intel, sans wheel 49+)
```

### Development Tools (Optionnel)
```
pytest>=7.0.0            # Testing
black>=23.0.0            # Code formatting
flake8>=5.5.0            # Linting
isort>=5.12.0            # Import sorting
```

## 🏗️ Structure Projet Post-Installation

Après le premier lancement, ces répertoires seront créés automatiquement:

```
My_AI/
├── core/                  # Modules core système
├── models/                # Modèles IA
├── processors/            # Processeurs documents
├── generators/            # Générateurs contenu
├── interfaces/            # Interfaces utilisateur
├── tools/                 # Outils spécialisés
├── utils/                 # Utilitaires
├── data/                  # Données
│   ├── context_storage/   # Storage contexte 10M tokens (créé auto)
│   ├── outputs/           # Documents générés (créé auto)
│   ├── temp/              # Fichiers temporaires (créé auto)
│   ├── backups/           # Sauvegardes (créé auto)
│   └── logs/              # Logs application (créé auto)
├── docs/                  # Documentation
├── examples/              # Exemples utilisation
├── tests/                 # Tests unitaires
├── config.yaml            # Configuration (créé auto si absent)
├── .env                   # Variables environnement (optionnel)
├── requirements.txt       # Dépendances Python
├── launch_unified.py      # Launcher principal
├── launch.bat             # Lanceur Windows
├── launch.sh              # Lanceur macOS / Linux
└── main.py               # Entry point CLI
```

## ⚙️ Configuration

### Fichier config.yaml (Optionnel)

Un fichier `config.yaml` sera créé automatiquement au premier lancement avec les valeurs par défaut. Vous pouvez le personnaliser:

```yaml
# config.yaml - Configuration My Personal AI

# Configuration IA
ai:
  name: "My Personal AI"
  version: "9.4.0"
  max_tokens: 10485760      # 10M tokens (capacité VectorMemory)
  temperature: 0.7
  conversation_history_limit: 10

# Types fichiers supportés
file_processing:
  supported_types:
    - ".pdf"
    - ".docx"
    - ".txt"
    - ".py"
    - ".js"
    - ".md"
    - ".json"
    - ".csv"
  max_file_size_mb: 100

# Configuration UI
ui:
  cli:
    prompt: "💬 Vous> "
    ai_prompt: "🤖 IA> "
  gui:
    theme: "dark"
    font_family: "Segoe UI"
    font_size: 11

# Répertoires
directories:
  output: "data/outputs"
  temp: "data/temp"
  logs: "data/logs"
  backups: "data/backups"
  context_storage: "data/context_storage"

# ── Modules v7.0.0 ──────────────────────────

# API REST locale
api:
  enabled: false               # Activer le serveur REST
  host: "127.0.0.1"
  port: 8000
  cors_origins: ["http://localhost:*"]

# Workspaces / Sessions
workspaces:
  directory: "data/workspaces"
  auto_save: true
  auto_save_interval: 300      # secondes
  max_workspaces: 50

# Base de connaissances structurée
knowledge_base:
  directory: "data/knowledge_base"
  auto_extract: true
  max_facts: 10000

# Historique des commandes
command_history:
  enabled: true
  max_entries: 5000
  db_path: "data/command_history.db"

# Export conversations
export:
  output_directory: "outputs/exports"
  default_format: "markdown"   # markdown | html | pdf
  include_metadata: true

# Langue (⚙️ Réglages → Langue)
language:
  auto_detect: true
  default: "fr"                # interface, et réponses aux messages courts ou ambigus
  supported: ["fr", "en", "es", "de", "it", "pt", "nl", "ru", "zh", "ja", "ko", "ar"]

# Cache web
web_cache:
  enabled: true
  ttl_seconds: 3600            # 1 heure
  max_entries: 1000
  directory: "data/web_cache"
```

### Variables d'Environnement (.env)

Pour des configurations sensibles ou spécifiques, créez un fichier `.env`:

```bash
# .env - Variables environnement

# GitHub token pour code generation (optionnel)
GITHUB_TOKEN=your_github_personal_access_token

# Debug mode
DEBUG=false

# Chemins personnalisés (optionnel)
DATA_DIR=./data
OUTPUT_DIR=./data/outputs
```

**Note:** Le token GitHub est optionnel. Il améliore les capacités de recherche de code mais n'est pas requis pour le fonctionnement de base.

### Configuration Ollama (Modelfile)

Le fichier `Modelfile` à la racine du projet configure le modèle personnalisé. Après une modification (à la main ou par un `git pull`), `my_ai` est recréé automatiquement au lancement suivant :

```dockerfile
# Modelfile pour My_AI
FROM qwen3.5:4b

# Paramètres
PARAMETER temperature 0.7
PARAMETER num_ctx 32768   # Fenêtre de contexte (même valeur que config.yaml)

# System prompt personnalisé
SYSTEM """
Tu es My_AI, un assistant IA personnel expert et bienveillant.
Réponds dans la langue de l'utilisateur (français par défaut).
"""
```

La langue des réponses ne dépend pas que du `Modelfile` : à chaque message,
My_AI ajoute la consigne de la langue détectée, ou celle de la langue choisie
dans les Réglages (`language.default`) pour un message court ou ambigu.

**Fenêtre de contexte (`num_ctx`)** : 32 768 tokens par défaut, la même valeur dans `config.yaml` (`llm.local.num_ctx`) et dans le `Modelfile` ; le panneau Réglages écrit les deux. Elle coûte peu de mémoire aux modèles qwen3.5 (≈ 0,4 Go pour le 2b, 1 Go pour le 4b et le 9b), deux fois moins quand le lanceur passe le contexte en 8 bits sur une carte graphique trop petite pour tout le modèle. Une fenêtre plus petite (8k, 16k) oblige à résumer la conversation plus tôt ; 64k ne vaut la peine qu'avec une carte graphique confortable et de longs documents.

## 🚀 Options de Lancement

### 1. Fenêtre de l'appli (Recommandé)

Interface web (React + TypeScript) dans une fenêtre native, thème sombre :

```bash
# Lancement direct (redémarre Ollama avec le placement retenu)
python launch_unified.py

# OU via main.py (fenêtre seule, avec l'Ollama déjà lancé)
python main.py --mode gui

# Développement : interface servie par Vite, rechargement à chaud (Node requis)
python launch_unified.py --dev
```

**Features:**
- Chat en streaming fluide, réflexion repliable, appels d'outils
- Markdown complet, code coloré avec bouton Copier, formules
- Glisser-déposer de fichiers et de dossiers, collage d'images
- Page Agents : canvas de workflow, fils d'exécution, débat, tâches planifiées
- Palette de commandes (Ctrl+K), aide (F1), panneaux Réglages, Mémoire, Prompts, Skills, Relay
- Export de la conversation (Markdown, HTML, PDF) en haut à droite de celle-ci

### 2. CLI Enhanced

Interface ligne de commande améliorée:

```bash
# Mode interactif
python main.py

# OU explicitement
python main.py --mode cli
```

**Commandes disponibles:**
- Requêtes normales → envoyées à l'IA
- `aide` ou `help` → afficher commandes
- `quitter` ou `exit` → fermer
- `statut` ou `status` → état système
- `historique` ou `history` → voir conversations
- `fichier <path>` → traiter fichier
- `generer <type> <desc>` → générer contenu

### 3. Direct Queries

Requêtes directes sans mode interactif:

```bash
# Chat direct
python main.py chat "Bonjour, comment ça va?"

# Analyser fichier
python main.py file analyze path/to/document.pdf

# Générer code
python main.py generate code "fonction pour trier une liste"

# Afficher statut
python main.py status
```

## 🔧 Configuration Avancée

### Installation GPU (CUDA) - Optionnel

Pour accélérer les opérations PyTorch avec GPU NVIDIA:

```bash
# Désinstaller torch CPU
pip uninstall torch torchvision torchaudio

# Installer torch GPU (CUDA 11.8)
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118

# Vérifier installation GPU
python -c "import torch; print(f'CUDA disponible: {torch.cuda.is_available()}')"
```

**Note:** CUDA doit être installé sur votre système. Visitez https://developer.nvidia.com/cuda-downloads

### Optimisation Mémoire

#### Pour machines 4-8 GB RAM:
```yaml
# Dans config.yaml
ai:
  max_tokens: 2048
  conversation_history_limit: 5
  ultra_max_tokens: 524288  # 512K au lieu de 1M
```

#### Pour machines 16+ GB RAM:
```yaml
# Dans config.yaml
ai:
  max_tokens: 10485760       # Full 10M tokens
  conversation_history_limit: 20
```

## 🧪 Vérification Installation

### Test Basique

```bash
# Test imports
python -c "from core.ai_engine import AIEngine; print('Core OK')"
python -c "from models.custom_ai_model import CustomAIModel; print('Models OK')"
python -c "from interfaces.desktop.lifecycle import run_desktop; print('Fenêtre OK')"

# Test complet
python tests/test_imports.py
```

### Test Fonctionnel

```bash
# Test requête simple
python main.py chat "Bonjour"

# Test traitement fichier (créer un test.txt d'abord)
echo "Contenu test" > test.txt
python main.py file analyze test.txt

# Test génération code
python main.py generate code "fonction addition"

# Test statut système
python main.py status
```

### Test Contexte 10M Tokens

```bash
# Test capacité contexte
python tests/test_real_1m_tokens.py

# Benchmark performance
python tests/benchmark_10m_tokens.py

# Demo interactive
python tests/demo_1m_tokens.py
```

## 🐛 Résolution Problèmes

### Problème: ModuleNotFoundError

**Erreur:** `ModuleNotFoundError: No module named 'webview'`

**Solutions:**
```bash
# Vérifier environnement virtuel activé
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Réinstaller dépendances
pip install -r requirements.txt

# Installer module spécifique
pip install pywebview
```

### Problème: Installation interrompue (environnement à moitié vidé)

**Symptômes:** après un `pip install` coupé en cours de route, les erreurs
n'ont aucun rapport visible avec la cause. pip désinstalle avant de réinstaller,
donc une interruption laisse des paquets réduits à leur seul `__pycache__` et
des dossiers `.dist-info` vidés de leur `METADATA`.

Le message typique ne désigne rien d'utile :
```
ValueError: Unable to compare versions for regex!=2019.12.17:
            need=2019.12.17 found=None
```
Il signifie qu'un ancien `regex-<vieille>.dist-info` sans `METADATA` subsiste à
côté du dossier neuf, et que `importlib.metadata` ne peut plus lire sa version.

**Solutions:**
```bash
# 1. Inventorier les .dist-info corrompus (ne supprime rien)
python tools/clean_broken_dist_info.py

# 2. Les supprimer
python tools/clean_broken_dist_info.py --delete

# 3. Réinstaller
pip install -r requirements.txt
```

Si le dossier `venv/` existe mais que `venv/bin/activate` a disparu, c'est un
venv incomplet et non une absence de venv — `launch.sh` le détecte et s'arrête.
Recréez-le :
```bash
rm -rf venv && python3 -m venv venv
. venv/bin/activate && pip install -r requirements.txt
```

### Problème: l'interface s'ouvre dans le navigateur au lieu de sa fenêtre

**Cause:** pywebview n'a pas pu créer la fenêtre ; la console l'indique
(« Fenêtre indisponible (pywebview) : interface ouverte dans le navigateur »).

**Solutions:**
- **Windows:** vérifier que le runtime WebView2 est installé (il l'est avec Windows 10 et 11 ;
  sinon, installer « WebView2 Runtime » de Microsoft) ; sous Python 3.14, il faut
  `pythonnet` 3.1 ou plus (`pip install -U pythonnet`)
- **Ubuntu/Debian:** `pip install "pywebview[qt]"`, ou `sudo apt install python3-gi gir1.2-webkit2-4.1`
- **Fallback:** l'interface reste utilisable dans le navigateur ; sinon, mode CLI → `python main.py --mode cli`

### Problème: PyMuPDF installation failed

**Erreur:** Problème compilation PyMuPDF

**Solutions:**
```bash
# Essayer version spécifique
pip install PyMuPDF==1.28.2

# OU utiliser wheel pre-compilé
pip install --upgrade pip
pip install --upgrade PyMuPDF

# En dernier recours, pypdf sera utilisé en fallback
pip install "pypdf>=7.4.2"
```

### Problème: Mémoire insuffisante

**Erreur:** `MemoryError` ou application lente

**Solutions:**
1. Réduire `max_tokens` dans config.yaml
2. Limiter `conversation_history_limit`
3. Fermer applications gourmandes en RAM
4. Utiliser mode CLI au lieu de GUI (moins de RAM)
5. Redémarrer l'application régulièrement

### Problème: Erreurs CUDA/GPU

**Erreur:** CUDA errors ou GPU non détecté

**Solutions:**
```bash
# Vérifier version CUDA
nvcc --version

# Réinstaller torch pour CPU seulement
pip uninstall torch torchvision torchaudio
pip install torch torchvision torchaudio

# L'IA fonctionnera sur CPU (plus lent mais stable)
```

### Problème: Permission denied (Linux/macOS)

**Erreur:** `Permission denied` lors de l'écriture

**Solutions:**
```bash
# Donner permissions sur répertoires
chmod -R u+w data/
chmod +x launch.sh
chmod +x launch_unified.py
chmod +x main.py

# OU utiliser sudo (non recommandé)
sudo python main.py
```

### Problème: Port déjà utilisé

**Erreur:** Si intégration web future - port occupé

**Solutions:**
```bash
# Trouver processus sur port
# Windows:
netstat -ano | findstr :8000
# Linux/macOS:
lsof -i :8000

# Tuer processus ou changer port dans config
```

## 📊 Test Installation Complète

Script de test automatique:

```bash
# Créer test_installation.py
cat > test_installation.py << 'EOF'
#!/usr/bin/env python3
"""Test complet installation My Personal AI"""

def test_imports():
    print("🧪 Test imports modules...")
    try:
        from core.ai_engine import AIEngine
        from models.custom_ai_model import CustomAIModel
        from processors.pdf_processor import PDFProcessor
        from interfaces.cli import EnhancedCLI
        print("✅ Imports OK")
        return True
    except Exception as e:
        print(f"❌ Erreur imports: {e}")
        return False

def test_gpu():
    print("\n🧪 Test GPU disponibilité...")
    try:
        import torch
        cuda_available = torch.cuda.is_available()
        if cuda_available:
            print(f"✅ GPU disponible: {torch.cuda.get_device_name(0)}")
        else:
            print("⚠️  GPU non disponible (CPU sera utilisé)")
        return True
    except:
        print("⚠️  PyTorch non installé")
        return True

def test_directories():
    print("\n🧪 Test création répertoires...")
    from pathlib import Path
    dirs = ["data/outputs", "data/temp", "data/logs", "data/backups"]
    for dir_path in dirs:
        Path(dir_path).mkdir(parents=True, exist_ok=True)
    print("✅ Répertoires OK")
    return True

if __name__ == "__main__":
    print("=" * 50)
    print("  TEST INSTALLATION MY PERSONAL AI v9.4.0")
    print("=" * 50)

    tests = [test_imports(), test_gpu(), test_directories()]

    print("\n" + "=" * 50)
    if all(tests):
        print("✅ Installation complète et fonctionnelle!")
    else:
        print("⚠️  Problèmes détectés, voir détails ci-dessus")
    print("=" * 50)
EOF

# Exécuter test
python test_installation.py
```

## 🔄 Mise à Jour

### Mise à jour dépendances

```bash
# Appliquer requirements.txt (recommandé)
pip install -r requirements.txt

# Mettre à jour un package spécifique
pip install --upgrade pywebview
```

> ⚠️ **Évitez `--upgrade` sur tout le fichier.** Sans ce drapeau, pip laisse
> intactes les dépendances qui satisfont déjà les contraintes et n'installe que
> ce qui manque. Avec `--upgrade`, il re-résout **l'intégralité** de la pile vers
> les dernières versions disponibles ce jour-là : sur un retour de terrain,
> 344 paquets réinstallés pour quelques versions de patch. Au-delà du temps
> perdu, cela allonge la fenêtre pendant laquelle une interruption laisse
> l'environnement inutilisable.

### Reproduire une pile identique

`requirements.txt` exprime des **bornes** (`>=`), pas des versions figées : deux
installations à quelques semaines d'écart ne donnent donc pas exactement la même
pile. Pour figer la vôtre :

```bash
# Enregistrer l'état validé
pip freeze > requirements.lock.txt

# Le rejouer à l'identique ailleurs
pip install -r requirements.lock.txt
```

> Un tel fichier est **spécifique à un OS et à une version de Python** : la pile
> macOS Intel est plafonnée (torch 2.2.2, numpy 1.x, transformers 4.x) là où
> Windows, Linux et Apple Silicon utilisent des versions bien plus récentes. Un
> lock généré sur une machine n'est pas transposable telle quelle sur une
> autre — générez-en un par plateforme cible.

### Mise à jour projet

```bash
# Si Git repository
git pull origin main

# Réinstaller dépendances si requirements.txt changé
pip install -r requirements.txt --upgrade
```

## 🎯 Optimisation Performances

### Pour Performances Maximales

1. **Utiliser GPU si disponible:**
```bash
pip install torch --index-url https://download.pytorch.org/whl/cu118
```

2. **Augmenter limites config:**
```yaml
ai:
  max_tokens: 8192
  conversation_history_limit: 20
```

3. **Activer cache:**
```yaml
performance:
  enable_cache: true
  cache_size_mb: 1000
```

### Pour Machines Limitées

1. **Réduire consommation mémoire:**
```yaml
ai:
  max_tokens: 2048
  conversation_history_limit: 5
```

2. **Utiliser CLI au lieu de GUI:**
```bash
python main.py --mode cli
```

3. **Désactiver features avancées:**
```yaml
features:
  enable_internet_search: false
  enable_advanced_code_gen: false
```

## 🌐 Configuration Réseau (Optionnel)

La recherche internet (DuckDuckGo, Yahoo, Wikipédia, météo Open-Meteo) ne demande ni clé ni configuration. Derrière un proxy d'entreprise, renseignez la section `network` :

```yaml
# Dans config.yaml
network:
  proxy_url: "http://proxy.entreprise.fr:8080"
  ca_bundle: ""                 # certificat racine du proxy, s'il n'est pas dans le magasin du système
  use_system_truststore: true   # magasin de certificats du système (paquet truststore)
  allow_insecure_ssl: false     # dernier recours uniquement
```

La même section vaut pour le téléchargement des modèles Hugging Face
(embeddings, reranking, Whisper) : proxy, `ca_bundle` et `allow_insecure_ssl`
s'y appliquent. Hors Mac Intel, ces téléchargements vérifient les certificats
avec le magasin du système : la racine d'un proxy d'entreprise qui y est
installée suffit, sans `ca_bundle`.

**Note:** La recherche internet est optionnelle. L'IA fonctionne 100% localement sans connexion. Voir [INTERNET_SEARCH.md](INTERNET_SEARCH.md).

## 🎉 Installation Terminée!

Une fois l'installation complète, vous pouvez:

1. **Lancer l'IA:**
   ```bash
   python launch_unified.py  # Fenêtre
   python main.py            # CLI
   ```

2. **Tester les capacités:**
   - Poser des questions générales
   - Traiter des documents PDF/DOCX/PowerPoint/Excel
   - Générer des documents Word/PDF/PowerPoint/Excel
   - Générer du code
   - Rechercher sur internet
   - Utiliser la mémoire 10M tokens

3. **Explorer les exemples:**
   ```bash
   cd examples
   python basic_usage.py
   python file_processing.py
   ```

4. **Consulter la documentation:**
   - `docs/USAGE.md` - Guide utilisation
   - `docs/ARCHITECTURE.md` - Détails architecture
   - `docs/OPTIMIZATION.md` - Optimisations
   - `docs/FAQ.md` - Questions fréquentes

## 📞 Support

Si vous rencontrez des problèmes:

1. **Vérifier les logs:** `data/logs/`
2. **Mode verbose:** `python main.py --verbose`
3. **Tests diagnostiques:** `python tests/test_imports.py`
4. **Consulter FAQ:** `docs/FAQ.md`
5. **Exemples:** Voir `examples/` pour patterns d'utilisation

---

**Bon codage avec My Personal AI! 🚀**

*Version: 9.4.0 | Architecture: 100% locale | Capacité: 10M tokens*
