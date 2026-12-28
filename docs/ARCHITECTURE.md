# 🏗️ Architecture - My Personal AI

## 📋 Vue d'Ensemble de l'Architecture

My Personal AI est une **IA locale 100%** avec un système de **Mémoire Vectorielle**, **Météo en temps réel**, une **boucle agentique avancée (ChatOrchestrator)** et des **modules intelligents**, basée sur les principes suivants:

- **Mémoire Vectorielle Intelligente** : ChromaDB + embeddings sémantiques (10M tokens réel)
- **Tokenization Précise** : tiktoken cl100k_base (compatible Llama 3, précision maximale vs 70% approximation)
- **Recherche Sémantique** : Granite Embedding 107M multilingue via sentence-transformers (384 dimensions, similarité cosinus) : une question trouve la réponse dans une autre langue
- **Météo Temps Réel** : Open-Meteo intégré (gratuit, sans clé, prévisions sur 7 jours)
- **ChatOrchestrator** : Boucle agentique ReAct + Plan & Execute + Scratchpad persistant pour le tool-calling
- **Architecture 100% Locale** : Aucune dépendance cloud obligatoire, persistance locale
- **API REST Locale** : Serveur FastAPI pour intégrations externes (chat, modèles, stats)
- **Base de Connaissances Structurée** : Faits retenus depuis le chat ou la conversation Code (« retiens que… ») ou ajoutés à la main ; chacun a une portée (chat, code de tous les projets, un projet) et va d'office dans le prompt de la conversation qui la porte, les autres le trouvant à la demande (`search_memory`)
- **Skills** : Savoir-faire réutilisables au format ouvert SKILL.md des Agent Skills, un dossier par skill dans `data/skills/` (`core/skills.py`) ; le modèle les lit, les crée, les modifie et les supprime par ses outils (`core/skill_tools.py`), dans le chat comme dans la conversation Code, offerts seulement quand des skills existent ou que le message en parle ; import et export `.md`, `.zip`, `.skill`
- **Multi-Workspaces** : Sessions isolées avec sauvegarde automatique et persistance JSON
- **Export Multi-Format** : Conversations exportables en Markdown, HTML et PDF
- **Détection de Langue** : 12 langues détectées automatiquement, réponse adaptée
- **Interface en 12 langues** : fenêtre et page mobile traduites (catalogues JSON de `core/locales/`, `frontend/src/i18n/locales/` et `relay/static/locales/`), langue changée à chaud, arabe de droite à gauche ; exports et documents générés dans toutes les écritures (`utils/pdf_text.py`)
- **Cache Web Persistant** : Cache disque avec TTL pour les recherches internet
- **Historique des Commandes** : Suivi complet avec favoris, recherche et statistiques
- **Reconnaissance d'intentions avancée** : Analyse linguistique multi-niveaux
- **Intégration MCP (Model Context Protocol)** : Connexion standardisée aux outils locaux et serveurs externes
- **Multi-sources d'information** : Code (StackOverflow, GitHub), web (DuckDuckGo, puis Yahoo et Wikipédia en secours)
- **RLHF intégré** : Pipeline complet d'amélioration continue
- **Scheduler proactif** : Exécution récurrente d'agents/workflows (type cron) via `core/scheduler.py` — tourne tant que l'appli ou le Relay est lancé, ou **même appli fermée** via le Planificateur de tâches Windows (`core/scheduler_runner.py`). Réutilise `AgentRelayService` (aucune réimplémentation de l'exécution), persistance JSON, verrou inter-processus.
- **Interface desktop web** : React + TypeScript (`frontend/`) dans une fenêtre native pywebview (WebView2 sous Windows), reliée au moteur par un serveur FastAPI local (`interfaces/desktop/`, 127.0.0.1, jeton par lancement : REST + WebSocket). Le chat passe par `core/chat_service.py`, sans interface, partagé avec le mobile ; la fenêtre reste fluide pendant que le moteur calcule.
- **Aperçu Artifacts** : Rendu live du HTML/CSS/SVG généré par l'IA et des documents produits — `<iframe sandbox>` sans `allow-same-origin` dans la fenêtre comme sur le mobile, lecteur PDF de WebView2, visionneuses natives Word/PowerPoint/Excel posées dans le volet d'aperçu (fenêtre enfant DPI par écran). Ouverture automatique en fin de réponse. Détection partagée dans `interfaces/artifacts.py`.
- **Génération de documents** : outils MCP `generate_document` / `edit_document` — le LLM rédige en Markdown, `generators/markdown_document.py` le découpe en blocs, un backend par format produit le docx, pdf, pptx ou xlsx dans `outputs/documents/`. Les pièces jointes sont modifiées sur une copie, jamais en place.
- **Extension VS Code agentique** : Client TypeScript publié sur le Marketplace VS Code. Branchée sur le Relay via le même tunnel chiffré E2EE (AES-256-GCM) que le mobile, mais avec un **mode agentique** : à la connexion, l'extension s'identifie comme `client_kind: "vscode"` et le Relay aiguille la conversation vers une boucle de raisonnement (`core/agentic_executor.py`) qui appelle Ollama directement. Le LLM peut émettre des appels d'outils (lecture/écriture/édition de fichiers, ripgrep, commandes shell, etc.) qui sont **exécutés côté extension**, sandboxés au workspace VS Code par défaut, avec approbation utilisateur pour les opérations destructives ; seuls `search_memory`, qui lit la mémoire de My_AI, et les outils des skills s'exécutent sur le PC. Cette **conversation Code** (`relay/code_hub.py`) est partagée avec la page **Code** de la fenêtre desktop et la vue **Code** du téléphone : un message tapé là part à l'extension, la réponse arrive partout en streaming, et une approbation se donne de n'importe laquelle des trois. Le chat classique (téléphone + fenêtre) en est isolé dans les deux sens ; tous deux partagent seulement la mémoire de My_AI, cloisonnée par portée (`core/code_memory.py`, voir [MEMORY.md](MEMORY.md#-dans-la-conversation-code-vs-code-page-code-téléphone)). L'extension parle les 12 langues de My_AI, dans la langue choisie dans My_AI.
- **Modularité complète** : Composants indépendants avec fallbacks robustes

## 🚀 Architecture Système Complète

```
┌────────────────────────────────────────────────────────────────────────┐
│                         INTERFACES UTILISATEUR                         │
├────────────────────────────────────────────────────────────────────────┤
│  Fenêtre desktop (web)      │  CLI Enhanced    │  VSCode Extension     │
│  • React + TypeScript       │  • Commandes     │  • Mode agentique     │
│  • Fenêtre pywebview        │  • Historique    │  • 9 outils + mémoire │
│  • Serveur local FastAPI    │  • Stats         │  • Sandbox + approval │
├─────────────────────────────┴──────────────────┴───────────────────────┤
│  Page Agents (même fenêtre)                                            │
│  • Canvas de workflow (React Flow), liens animés pendant l'exécution   │
│  • Fils d'exécution rouvrables, diff du code modifié                   │
│  • Monitoring ressources temps réel (ResourceMonitor)                  │
│  • Exécution DAG / parallèle / séquentielle (AgentRelayService)        │
├────────────────────────────────────────────────────────────────────────┤
│  My_AI Relay (relay/)                                                  │
│  • Interface mobile PWA (iOS/Android) via WebSocket — onglets          │
│    Chat / Agents (comme la fenêtre du PC)                              │
│  • Tunnels HTTPS (cloudflared, localhost.run), vérifiés depuis le PC   │
│  • Authentification : lien du QR code (jeton) + code d'accès           │
│  • RelayBridge (singleton) : chat mobile → ChatService, fenêtre        │
│    ouverte ou non                                                      │
│  • AgentRelayService : exécuteur partagé (fenêtre, mobile, scheduler)  │
│    — workflow/débat/CRUD streamés                                      │
│  • Routage par client_kind : "mobile" → ChatService, "vscode" →        │
│    AgenticExecutor (boucle LLM ↔ outils, exécution côté extension)     │
└────────────────────────────────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                          MOTEUR IA CENTRAL                             │
├────────────────────────────────────────────────────────────────────────┤
│ AIEngine (core/ai_engine.py)                                           │
│  • Orchestration de tous les modules                                   │
│  • Routage intelligent selon intentions                                │
│  • Gestion de session et contexte                                      │
│  • Intégration processeurs, générateurs, outils                        │
│  • Client MCP (Model Context Protocol) pour outils externes            │
├────────────────────────────────────────────────────────────────────────┤
│ ChatOrchestrator (core/chat_orchestrator.py)                           │
│  • Boucle agentique ReAct (Reasoning + Acting)                         │
│  • Plan & Execute avec scratchpad XML persistant                       │
│  • Limite de tours (MAX_TOURS=15), LoopDetector, élagage contexte      │
│  • Utilisé par AIEngine pour tout tool-calling de la page Chat         │
├────────────────────────────────────────────────────────────────────────┤
│ ChatService (core/chat_service.py)                                     │
│  • Pipeline du chat sans interface, pour la fenêtre et le mobile       │
│  • File d'attente commune, sessions, branches d'édition                │
│  • Mêmes appels au moteur que l'ancienne interface (reprise du prompt) │
├────────────────────────────────────────────────────────────────────────┤
│ Modules (initialisés par AIEngine._init_v7_modules())                  │
│  • APIServer         — Serveur REST FastAPI (localhost:8000)           │
│  • CommandHistory     — Historique commandes SQLite + favoris          │
│  • ConversationExporter — Export MD / HTML / PDF                       │
│  • KnowledgeBaseManager — Faits structurés + extraction automatique    │
│  • LanguageDetector   — Détection de 12 langues + suffix prompt        │
│  • SessionManager     — Multi-workspaces avec persistance JSON         │
│  • WebCache           — Cache disque (diskcache) avec TTL              │
└────────────────────────────────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                       MODÈLES IA ET INTELLIGENCE                       │
├────────────────────────────────────────────────────────────────────────┤
│  Ollama (Prioritaire)       │  CustomAIModel (Fallback)                │
│  • LLM local (qwen3.5:4b)   │  • Détection intentions                  │
│  • Réponses naturelles      │  • Réponses contextuelles                │
│  • 100% confidentiel        │  • Patterns et règles                    │
├─────────────────────────────┴──────────────────────────────────────────┤
│  VectorMemory (10M tokens)  │  LocalLLM (Gestionnaire Ollama)          │
│  • Mémoire vectorielle      │  • Vérification disponibilité            │
│  • Ultra-large context      │  • Fallback automatique                  │
│  • Processeurs avancés      │  • Modèle personnalisable (Modelfile)    │
└────────────────────────────────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                    GESTION DU CONTEXTE ET MÉMOIRE                      │
├─────────────────────────┬──────────────────────────────────────────────┤
│ VectorMemory            │ ConversationMemory                           │
│ • ChromaDB vectoriel    │ • Conversations persistantes                 │
│ • tiktoken cl100k_base  │ • Documents stockés                          │
│ • Sentence-transformers │ • Préférences utilisateur                    │
│ • 10M tokens contexte   │ • Cache contexte récent                      │
│ • Recherche sémantique  │ • Format JSON enrichi                        │
│ • AES-256 chiffrement   │                                              │
│ • Similarité cosinus    │                                              │
└─────────────────────────┴──────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                 RECONNAISSANCE ET ANALYSE LINGUISTIQUE                 │
├────────────────────────────────────────────────────────────────────────┤
│ LinguisticPatterns                                                     │
│ • Détection salutations                                                │
│ • Mots-clés code                                                       │
│ • Questions types                                                      │
│ • Tolérance typos                                                      │
├────────────────────────────────────────────────────────────────────────┤
│ KnowledgeBase                                                          │
│ • Programmation (Python, web, data)                                    │
│ • Web dev (frontend, backend)                                          │
│ • Mathématiques / Sciences                                             │
│ • Connaissances générales                                              │
└────────────────────────────────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                       PROCESSEURS DE DOCUMENTS                         │
├─────────────────────────┬──────────────────────────────────────────────┤
│ PDFProcessor            │ DOCXProcessor                                │
│ • PyMuPDF (primaire)    │ • python-docx                                │
│ • pypdf (fallback)      │ • Extraction paragraphes                     │
│ • Extraction metadata   │ • Tables                                     │
│ • Images                │ • Chunking intelligent                       │
│ • Chunking pages        │                                              │
├─────────────────────────┼──────────────────────────────────────────────┤
│ ExcelProcessor          │ CodeProcessor                                │
│ • openpyxl (.xlsx)      │ • Détection langage                          │
│ • xlrd (.xls legacy)    │ • Analyse structure (classes, fonctions)     │
│ • stdlib csv (.csv)     │ • Extraction commentaires                    │
│ • Multi-feuilles        │ • Analyse sémantique                         │
│ • Formatage tableau     │                                              │
│ • Encodage automatique  │                                              │
├─────────────────────────┼──────────────────────────────────────────────┤
│ PPTXProcessor           │ path_resolution                              │
│ • python-pptx           │ • Chemins OneDrive, partagé DOCX / PPTX      │
│ • Titres, puces, niveaux│                                              │
│ • Tableaux, notes       │                                              │
│ • Modèles .potx         │                                              │
└─────────────────────────┴──────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                        GÉNÉRATEURS DE CONTENU                          │
├─────────────────────────┬──────────────────────────────────────────────┤
│ AdvancedCodeGenerator   │ DocumentGenerator                            │
│ • StackOverflow API     │ • docx / pdf / pptx / xlsx (+ md, csv…)      │
│ • GitHub search         │ • Rédaction Markdown par le LLM              │
│ • Web scraping          │ • markdown_document : Markdown → blocs       │
│ • Templates fallback    │ • DocumentEditor : modification sur copie    │
│ • Semantic ranking      │ • Outils MCP generate_ / edit_document       │
└────────────────────────────────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                        OUTILS ET RECHERCHE WEB                         │
├─────────────────────────┬──────────────────────────────────────────────┤
│ InternetSearchEngine    │ SmartWebSearcher                             │
│ • DuckDuckGo (HTML)     │ • Code search                                │
│ • Yahoo, Wikipédia      │ • GitHub integration                         │
│   en secours            │ • Real-time patterns                         │
│ • Lecture des pages     │                                              │
│   (4 en parallèle)      │                                              │
│ • Météo Open-Meteo      │                                              │
│   (7 jours, sans clé)   │                                              │
│ • Sources numérotées    │                                              │
│   et cliquables         │                                              │
│ • HTTPS vérifié         │                                              │
│   (truststore)          │                                              │
│ • Pause si anti-robot   │                                              │
│ • Cache 30 min          │                                              │
├─────────────────────────┴──────────────────────────────────────────────┤
│ Local Tools: local_math, local_search, extract_emails, extract_dates   │
└────────────────────────────────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                     RLHF ET AMÉLIORATION CONTINUE                      │
├─────────────────────────┬──────────────────────────────────────────────┤
│ RLHF Pipeline           │ Feedback Integration                         │
│ • Dataset loading       │ • Merge feedback to training data            │
│ • Human feedback (0-5)  │ • Rating incorporation                       │
│ • Training loop         │ • Iterative retraining                       │
│ • Model export          │ • Quality metrics                            │
└────────────────────────────────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                       OPTIMISATION ET ÉVALUATION                       │
├─────────────────────────┬──────────────────────────────────────────────┤
│ Optimization Module     │ Evaluation & Error Analysis                  │
│ • Quantization          │ • Metrics (P/R/F1/EM)                        │
│ • Pruning               │ • Error tracking                             │
│ • Model export          │ • Performance analysis                       │
└────────────────────────────────────────────────────────────────────────┘
                                   │
┌────────────────────────────────────────────────────────────────────────┐
│                              UTILITAIRES                               │
├────────────────────────────────────────────────────────────────────────┤
│  FileManager │ Logger │ Validators │ Config │ FileProcessor            │
└────────────────────────────────────────────────────────────────────────┘
```

## 📦 Structure Détaillée des Modules

### 🧠 Core - Cœur du Système

**`core/ai_engine.py`** - Orchestrateur central
```python
Responsabilités:
├─ Initialisation de tous les modules
├─ Routage des requêtes selon intentions
├─ Gestion de session (documents, code, historique)
├─ Texte des documents chargés dans le prompt : budget = 25 % de num_ctx
│  (≈ 24 500 caractères pour 32 768 tokens), partagé entre documents ;
│  au-delà, début du document + passages liés à la question par les mots et
│  le sens (core/document_passages.py), sélection signalée au modèle
├─ Garde-fou des réponses sur pièces jointes (_stream_document_answer) : le
│  modèle demande parfois le fichier qu'il a déjà (≈ 1 réponse sur 30) ; un
│  début en forme de refus est retenu jusqu'à la fin de sa première phrase ;
│  un refus est coupé sans être affiché et la réponse redemandée une fois par
│  un message de rappel, qui prolonge la conversation : Ollama reprend le
│  prompt déjà calculé (quelques secondes au lieu de ≈ 2 min sur CPU)
├─ Outils d'une conversation avec pièce jointe (_offer_with_documents) : ceux que
│  demande le message, et eux seuls peuvent s'exécuter (core/attachment_tools.py)
├─ Coordination processeurs/générateurs
├─ Délégation tool-calling → ChatOrchestrator
└─ Point d'entrée unique pour toutes les opérations
```

**`core/chat_orchestrator.py`** - Boucle agentique Chat
```python
Architecture:
├─ LoopDetector     : détecte boucles immédiates et élargies
├─ Scratchpad       : état cognitif persistant entre les tours
│   ├─ OBJECTIF     : début et fin de la demande (300 caractères, en entier
│   │                 plus haut)
│   ├─ PLAN         : étapes numérotées, ✓ faite, ✗ outil sans résultat ;
│   │                 relancer cet outil retente l'étape, sans cocher la suivante
│   ├─ FAITS        : résultats d'outils (tronqués 400 chars)
│   ├─ TOURS REST.  : urgence < 3 tours
│   └─ Placement    : état complet après la question ou le 1er outil, puis
│                     objectif et avancement après chaque outil ; rien n'est
│                     retiré ni modifié en amont (chaque tour prolonge le précédent)
└─ ChatOrchestrator : boucle agentique principale
    ├─ run()         : interface publique unique
    ├─ MAX_TOURS=15  : limite absolue de tours
    ├─ MAX_TOOL_USES=5 : synthèse forcée après N outils ; seul l'outil de
    │                  document reste offert tant que le document demandé
    │                  n'existe pas
    ├─ Action demandée : après une recherche web fructueuse, synthèse, sauf si
    │                  l'utilisateur demande aussi une action (_asks_for_action)
    │                  ou un document (_wants_document). Mots entiers, questions
    │                  écartées (_QUESTION_RE) : « opening days », « à quelle
    │                  heure va ouvrir… », « comment supprimer… » ; refus aussi
    │                  (_REFUSED_RE) : « ne supprime rien ». Sans document trouvé
    │                  par les mots, le modèle lit la phrase et peut écarter une
    │                  action (_Request, core/request_judge.py)
    ├─ Refus         : modification, suppression d'un skill ou script refusés
    │                  par l'utilisateur → synthèse tout de suite, sans autre
    │                  outil (_SKILL_APPROVED_TOOLS)
    ├─ PLAN_MIN_QUERY_LEN=55 : seuil déclenchement planification
    ├─ Synthèse      : dans la foulée de la boucle (même prompt, mêmes outils,
    │                  consignes en dernier message) ; repli sur une synthèse à
    │                  part si son début est rejeté ou cite la boucle, ou si,
    │                  après une simple recherche dans la mémoire, il dit avoir
    │                  enregistré ce que rien n'a retenu (_NOT_MEMORIZED_NOTE)
    └─ Patterns : ReAct + Plan & Execute

Sécurités:
├─ Limite de tours avec message forcé avant coupure
├─ Détection de boucle (immédiate + élargie)
├─ Élagage sélectif contexte (MAX_HISTORY_MESSAGES=40)
├─ Validation légère des arguments avant exécution
├─ Document demandé mais pas créé : une relance avant de conclure, avec ou
│  sans outils déjà utilisés
├─ Recherches web vides (MAX_EMPTY_SEARCHES=2) et document demandé : le
│  créer avec les connaissances du modèle, au lieu de reformuler encore
├─ Document demandé créé, sans autre action demandée (« puis déplace-le »…) :
│  synthèse aussitôt, sans tour de plus
├─ Appel à Ollama en échec, document demandé pas encore créé : refait une
│  fois ; le corps des erreurs HTTP est journalisé
├─ Information donnée en passant (ni question ni demande) et rien n'en est
│  retenu : une réponse directe qui dit l'avoir notée n'est pas affichée (son
│  début est jugé dans le tampon du premier tour, screen) et elle est refaite
│  sans outils, la note _NOT_MEMORIZED_USER_NOTE après le message
└─ Détection d'hallucinations dans la réponse finale
```

**`core/agent_orchestrator.py`** - Coordonnateur Agents
```python
Responsabilités:
├─ Crée et réutilise les agents IA (page Agents)
├─ Historique des tâches multi-agents
└─ Distinct de ChatOrchestrator (usage exclusif page Agents)
```

**`core/mcp_client.py`** - Client MCP
```python
Capacités:
├─ Exposition outils locaux au format MCP
├─ Connexion serveurs MCP externes : locaux (stdio) ou distants (Streamable HTTP,
│  SSE) avec en-têtes ou OAuth (core/mcp_oauth.py : jetons dans
│  data/mcp_oauth.json, retour navigateur sur 127.0.0.1:33418), SDK mcp 1.30+
│  (<2) ; schéma des outils lu en 1.x (inputSchema) comme en 2.x (input_schema)
├─ Identité de My_AI (core/mcp_identity.py) : clientInfo à chaque connexion (nom,
│  version de config.yaml, site, logo) ; client_name, client_uri et logo_uri à
│  l'inscription OAuth
├─ Accord avant un outil qui n'est pas en lecture seule (confirm auto/always/
│  never, allowed_tools) : confirmation_for → AIEngine._mcp_tool_refused →
│  ChatService._confirm_tool (fenêtre confirm.request, téléphone par le bridge)
├─ Prompts → commandes « /serveur:prompt » (expand_prompt) ; ressources et
│  modèles d'adresse → pièces jointes (api_mcp : /api/mcp/resources/attach)
├─ Outils offerts par message (core/mcp_routing.py, tools_for_turn) : serveurs
│  légers en entier, gros serveurs nommés ou actifs dans la conversation (outils
│  search/fetch + les plus proches, Granite), budget = 25 % du num_ctx ;
│  AIEngine._offered_tools, nouvel essai sans eux si le prompt déborde
├─ Sessions gardées dans une boucle asyncio dédiée (fil « mcp-servers ») : une
│  tâche par serveur ouvre et referme sa session (exigence d'anyio) ; les
│  wrappers synchrones y envoient les appels (run_coroutine_threadsafe)
├─ Serveurs arrêtés à la fermeture (ChatService.close → disconnect_all_sync)
├─ État par serveur (disabled, connecting, connected, error + cause), on_change →
│  événement mcp.status (DesktopApp._watch_mcp) ; menu MCP à chaud
│  (interfaces/desktop/api_mcp.py) : activer, relancer, ajouter, supprimer
├─ Serveurs de config.yaml (exemples) puis de data/mcp_servers.json (choix du
│  menu, hors git) : core/mcp_servers.py ; ${VAR} lu dans l'environnement
├─ Appel : délai par serveur (60 s), Stop (interruptible), isError → échec,
│  image ou fichier enregistrés dans outputs/mcp/, texte coupé à 24 000 caractères
├─ Serveur arrêté repéré (ping 15 s ou appel en échec) : outils retirés, une
│  relance s'il avait tenu 30 s
└─ Dégradation gracieuse si SDK mcp absent
```

**`core/api_server.py`** - Serveur API REST
```python
Architecture:
├─ FastAPI + Uvicorn en thread daemon
├─ Endpoints : health, chat, models, conversations, stats
├─ CORS configurable pour intégrations externes
└─ Arrêt gracieux via stop()
```

**`core/agentic_executor.py`** - Boucle agentique de la conversation Code
```python
Utilisé exclusivement par la conversation Code (relay/code_hub.py) : celle
de l'extension VS Code (client_kind: "vscode"), que la page Code de la
fenêtre et la vue Code du téléphone partagent. Les outils s'exécutent dans
l'extension, sauf ceux de la mémoire de My_AI (MEMORY_TOOLS) et des skills
(core/skill_tools.CODE_TOOLS), exécutés sur le PC par relay/code_hub.py.
Le chat classique (mobile et fenêtre) n'utilise jamais ce module.

Architecture:
├─ AGENT_TOOLS              # Schéma déclaratif des 9 outils workspace
│                           #   (read_file, write_file, edit_file,
│                           #    list_dir, glob, grep, run_command,
│                           #    get_active_editor, open_file)
├─ MEMORY_TOOLS             # search_memory (faits et documents de la
│                           #   mémoire), offert quand l'appli en a une
├─ skills=…                 # section « Skills » du prompt (skills activés),
│                           #   avec use_skill, create_skill, update_skill,
│                           #   delete_skill : seulement quand des skills
│                           #   existent ou que le message en parle ;
│                           #   run_skill_script quand un skill activé a
│                           #   un script
├─ build_system_prompt(...)  # Prompt système avec doc des outils, format
│                           #   <tool_use>{...}</tool_use> et section
│                           #   « Mémoire » (CodeMemory.prompt_block)
├─ parse_tool_blocks(...)   # Appels des blocs <tool_use> du texte LLM, et
│                           #   les blocs illisibles. Réparé quand c'est sûr :
│                           #   code-fence ```json, retours à la ligne réels,
│                           #   échappements invalides, fermetures oubliées,
│                           #   plusieurs objets ; dernier bloc sans
│                           #   </tool_use> lu s'il finit hors d'une chaîne.
│                           #   Un chemin (path, cwd) garde ses « \ ».
│                           #   parse_tool_calls : les appels seuls
├─ RemoteToolExecutor       # Pont WS : envoie tool_use, await tool_result
│                           #   via asyncio.Future indexées par call_id
└─ AgenticExecutor.run()    # Boucle :
                            #   1. appel Ollama /api/chat en streaming
                            #   2. callback on_chunk pour broadcast WS
                            #   3. parse les tool_use éventuels ; un bloc
                            #      illisible ou coupé : <tool_error> au
                            #      modèle, qui le réécrit (2 passes de
                            #      suite au plus, puis message ⚠️)
                            #   4. dispatche en parallèle (asyncio.gather)
                            #   5. réinjecte les résultats au LLM
                            #   6. répète jusqu'à plus de tool_use
                            #      (max 25 itérations) ou réponse finale
                            # Garde-fou anti-boucle : la même action (même
                            #   outil, même chemin) est recadrée à 3, coupée à 5
                            # STOP : la tâche est annulée et le thread de
                            #   streaming coupe la connexion Ollama (la
                            #   génération est abandonnée, le slot libéré)

L'historique de conversation est passé par référence (mutation in-place)
pour permettre la continuité entre messages d'une même session WS.

Format LLM-agnostique : les outils sont transmis via des balises texte
(non via l'API tools native d'Ollama) → marche avec n'importe quel modèle.
```

**`core/command_history.py`** - Historique des commandes
```python
Fonctionnalités:
├─ SQLite WAL thread-safe
├─ Recherche plein texte (COLLATE NOCASE)
├─ Système de favoris avec toggle
├─ Auto-purge des entrées anciennes (préserve favoris)
└─ Statistiques : total, favoris, répartition agents, plage dates
```

**`core/conversation_exporter.py`** - Export conversations
```python
Formats:
├─ Markdown (.md) avec métadonnées header
├─ HTML (.html) avec thème sombre CSS embarqué, lang et dir de l'interface,
│  chaque message dans le sens de son texte (dir="auto")
├─ PDF (.pdf) via ReportLab avec styles par rôle ; police de chaque écriture,
│  arabe lié et de droite à gauche (utils/pdf_text.py)
├─ Libellés (date, modèle, rôles, pied de page) dans la langue de l'interface
└─ Blocs de code préservés dans tous les formats
```

**`core/knowledge_base_manager.py`** - Base de connaissances
```python
Architecture:
├─ SQLite avec 6 catégories de faits
├─ Score de confiance (0.0-1.0)
├─ Extraction automatique (patrons linguistiques FR)
│   ├─ Préférences, Décisions, Personnes
│   ├─ Procédures, Techniques
│   └─ Confiance auto : 0.7
├─ Portée de chaque fait (colonnes scope, project) : chat, code (tous les
│   projets) ou project (un dossier ouvert dans VS Code) ; une base d'avant
│   les portées les reçoit à l'ouverture, ses faits restent au chat
├─ Mémorisation depuis le chat et la conversation Code : extract_remember_request
│   (« retiens que… », règles de repli) + remember(portée) sans doublon (un
│   fait de tous les projets vaut pour chacun ; retenu pour tous, un fait de
│   projet s'étend) ; remember_block : le bloc d'un « retiens ceci : … »,
│   retenu en entier ; asks_to_remember / asks_to_forget : le message
│   demande-t-il de retenir (« retiens-le » compris) ou d'oublier
├─ chat_facts() / code_facts(dossiers) : ceux que chaque conversation reçoit
├─ select_facts : mots communs avec la requête (pour un fait du code, « code »
│   et le nom de son projet en sont), puis les plus récents (parmi ceux du
│   chat par défaut)
├─ search_text : faits de l'outil search_memory, chacun avec sa portée
├─ Injection contexte dans le prompt IA (et dans la synthèse après outils)
└─ CRUD complet avec recherche plein texte
```

**`core/code_memory.py`** - Mémoire dans la conversation Code
```python
CodeMemory (relay/code_hub.py la reçoit du Relay, avec le modèle) :
├─ prompt_block(dossiers) : section « Mémoire » du prompt système, les
│   faits du code (tous les projets, puis les dossiers ouverts), jamais ceux
│   du chat (nom, famille… que le modèle glissait dans les fichiers)
├─ update(message, dossiers, échanges, modèle) : ce qu'un message change
│   dans la mémoire du code. Le modèle de la conversation le lit
│   (MemoryReader : un appel court à Ollama, JSON contraint, avec les faits
│   déjà retenus, numérotés) : à retenir, et numéros à oublier, chacun
│   confirmé par un second appel (confirm : le message le vise-t-il ?). Demande
│   (asks : « retiens… », « oublie… », « retiens plutôt que… », en tête de
│   phrase, pas une question) : il doit agir, avec les derniers échanges, et
│   les règles de remember_request le remplacent s'il échoue. Sans demande :
│   il peut retenir une préférence durable, au besoin à la place d'un fait
│   qu'elle contredit, jamais rien supprimer d'autre. Ce qu'il retient doit
│   venir de ce que l'utilisateur a écrit (_grounded) ; les mots du message
│   disent pour quels projets (« pour ce projet » ne retire que ceux du
│   projet) ; rien à retenir ou à oublier : une note pour le modèle, sans carte
└─ search(...) : outil search_memory, exécuté sur le PC : faits du chat, du
    code et des dossiers ouverts, puis documents (AIEngine.search_memory) ;
    faute de fait correspondant, seuls ceux du code sont proposés
apply_reading(...) : ce que le modèle a lu, vérifié puis écrit (partagé
    avec le chat, core/chat_memory.py). Un fait déjà retenu n'est repris que
    si le message ou les échanges en parlent ; un renvoi (« retiens ça ») dont
    rien n'a pu être gardé, ou dont le fait commence à la deuxième personne
    (« ton code… », les mots de la réponse), est relu sur les seuls messages de
    l'utilisateur (reread) : une réponse qui disait l'information déjà
    enregistrée faisait recopier au modèle toute la liste des faits. Sans
    demande, un fait que le message dit avec d'autres mots (said_otherwise :
    une consigne dans la tournure du modèle) est gardé comme s'il les reprenait
```

**`core/chat_memory.py`** - Mémoire dans le chat (fenêtre et téléphone)
```python
ChatMemory (AIEngine.process_query_stream) : la même lecture que la
conversation Code (ChatMemoryReader, le modèle du chat, ses propres consignes) :
├─ Demande (« retiens… », « oublie… », « retiens plutôt que… ») : avant la
│   réponse, avec les derniers échanges et tous les faits (une demande d'oubli
│   vise aussi ceux du code) ; le bloc MÉMORISATION du prompt la confirme, les
│   indicateurs remember_fact / forget_fact la montrent
├─ Sans demande : ce que l'utilisateur dit de durable sur lui ou sur la façon
│   dont il veut qu'on lui réponde (pas un code ni un mot de passe), lu dans
│   un fil pendant la réponse (_read_memory_later), signalé à la fin ; au
│   besoin à la place d'un fait du chat qu'il contredit, jamais rien supprimer
│   d'autre. Ses exemples sont des échanges avant le message
│   (SPONTANEOUS_EXAMPLES) : écrits dans la consigne, ils se confondaient avec
│   la liste des faits connus. Un fait que le modèle écrit à la deuxième
│   personne (« tu travailles de nuit ») quand le message le dit à la première
│   est repris des mots du message (_in_own_words) : sinon, il passait pour une
│   consigne pour l'IA. Une consigne tirée d'une demande du moment (une
│   question, ou une tâche : « présente-moi Victor Hugo en anglais »), que le
│   message ne dit pas durable (« toujours », « désormais »…), n'est pas
│   retenue (_for_now) ; dans les dix autres langues, une consigne écrite comme
│   telle (« tu dois… »), avec leurs mots durables (says_lasting). Une
│   consigne que le modèle écrit dans sa tournure (« tu dois toujours me
│   répondre en anglais », même d'un message anglais) n'avait pas assez de mots
│   du message (_grounded) : elle est gardée si le message s'adresse à l'IA et
│   en dit chaque mot, à sa forme près ou par un mot de même sens dans la façon
│   de répondre (_instruction_said) ; une consigne courte dite durable
│   (« Vouvoie-moi désormais ») est lue. S'il n'a
│   tiré d'une question que la demande du moment (« tu dois me donner des
│   conseils pour dormir »), le message est relu sans sa question
│   (_said_of_himself). Un message qui parle d'un skill (« crée
│   un skill qui m'aide à… ») n'est pas lu (names_a_skill) : ce qu'il demande
│   va dans le skill. Ce qui vient de ce
│   qu'il cherche (« je cherche un roman en espagnol pour ma sœur ») n'est
│   pas retenu, même sans « ? » (_from_a_search). Un message qui ne fait que
│   remercier, complimenter ou acquiescer (« merci, c'était très clair »,
│   « Obrigado, foi muito claro! ») n'est pas lu (_only_thanks,
│   memory_languages.says_thanks), et ce qui vient d'un remerciement n'est
│   pas retenu (_from_thanks). Dans les dix autres langues
│   (message_language), deux mots suffisent, et ce qui est retenu est repris
│   des parties du message qui disent (memory_languages.message_parts : ni sa
│   question, ni une autre demande, ni ce qu'il cherche, ni un remerciement),
│   la seule (une politesse à côté ne compte pas : « Obrigado! Moro em
│   Lisboa. ») ou celles
│   que le modèle désigne (ChatMemoryReader.parts) : aux consignes françaises,
│   il traduisait le fait, qui ne venait plus de l'utilisateur (_in_his_words).
│   Une consigne qu'une phrase dit durable y compte comme ce qu'il dit, même
│   ouverte ou fermée comme une demande (« Nenn mich ab jetzt Nico »,
│   « これからは英語で答えてください ») ; gardée dans ses mots, elle est lue
│   comme une consigne pour l'IA (memory_languages.gives_an_instruction,
│   dans is_assistant_fact) et sa langue de réponse est imposée
│   (instruction_language, dans reply_language).
│   La synthèse qui suit une recherche dans la mémoire attend cette lecture
│   (memory_kept)
└─ Seul son message compte (memory_text : rien pour une commande « /… »
    déroulée) : le modèle du chat n'a pas d'outil pour écrire dans la mémoire
```

**`core/memory_store.py`** - Accès CRUD unifié à la mémoire
```python
Rôle:
├─ Façade homogène sur les 2 stores (faits SQLite + vecteurs ChromaDB)
├─ Lister / paginer / filtrer / éditer / supprimer faits ET entrées vectorielles
├─ Conversations : suppression/édition « à la source » (workspace + réindex) → durable
└─ Exposé via AIEngine.get_memory_store() (paresseux) ; testable sans GUI
```

**`core/language_detector.py`** - Détection de langue
```python
Capacités:
├─ 12 langues : fr, en, es, de, it, pt, nl, ru, zh, ja, ko, ar
├─ Écriture d'abord (kana, idéogrammes, hangul, arabe, cyrillique), même
│  pour un message de quelques caractères ; un nom latin (« OneDrive ») n'y
│  change rien
├─ Alphabet latin : mots-outils de chaque langue, puis langdetect limité aux
│  sept langues latines (sans lui, l'écriture et les mots-outils seuls)
├─ Message sans indice (« ok ») ou langue hors des 12 → langue des Réglages
├─ Cache LRU (128 entrées)
└─ Génération automatique suffix prompt système
```

**`core/i18n.py`** - Langue de l'interface
```python
├─ 12 langues (language.supported de config.yaml), la langue choisie dans
│  language.default ; premier lancement : celle du système, l'anglais sinon
├─ tr(clé, **params) : un catalogue JSON par langue (core/locales/), clés à
│  points, {paramètres}, pluriels CLDR ({count}), repli anglais puis français
├─ set_language() à chaud (Réglages, assistant) : fenêtre et mobile suivent
└─ is_rtl() : arabe de droite à gauche (fenêtre, page mobile, exports)
```

**`core/image_intent.py`** - Demandes d'image dans les autres langues
```python
├─ is_image_request(texte) : « generate an image of… », « 猫の画像を生成して »…
│  dans les 11 autres langues (le français reste à AIEngine._IMAGE_GEN_RE)
├─ Un verbe de création suivi d'un nom d'image : « create an image resizer »
│  reste du code, « draw me a diagram » un schéma
└─ strip_image_request(texte) : le sujet de l'image, sans la demande
```

**`core/request_judge.py`** - Fichier, action ou réponse : le modèle lit la demande

```
judge_request(message, llm) → FILE, MOVE, TEXT ("" si le modèle ne répond pas)
├─ Appelé par ChatOrchestrator (_Request) après un outil ou une annonce sans fichier
│  (« Creo subito il documento »), une fois par demande au plus, quand ses règles
│  (mots français et anglais) ne trouvent pas de document à créer : « Il me faut un
│  PDF sur les baleines », « Mi serve una relazione in Word »
├─ Une action trouvée par les règles est relue : TEXT l'écarte (« écris-moi un poème »)
├─ Une lettre, un e-mail ou un poème se lit dans le chat, sauf format nommé (_FORMAT_RE)
├─ Un mot écrit, le message seul : ni la page ni le fichier lus n'y sont
└─ « Comment déplacer… ? » dans les 12 langues : jamais un ordre (_HOW_RE)

judge_with_attachment(message, llm) → {ANSWER}, {WEB}, {FILE}, {WEB, FILE}, {PC} ou
│                                     {MEMORY} (vide si le modèle ne répond pas)
└─ Un fichier est joint : ce qu'il faut pour répondre. Le message seul est lu, jamais
   le fichier : un ordre caché dans son texte ne peut pas faire offrir un outil
```

**`core/attachment_tools.py`** - Outils offerts quand un fichier est joint à la conversation

Le texte du fichier est dans le prompt de chaque message ; le message dit quels outils
l'accompagnent :

| Le message demande | Outils offerts | Texte du fichier |
|---|---|---|
| une réponse (question, résumé, traduction…) | aucun | dans le prompt |
| internet | `web_search` | dans le prompt |
| un document à créer ou à modifier | `generate_document`, `edit_document` | dans le prompt |
| la Mémoire | `search_memory` | dans le prompt |
| un serveur MCP connecté, par son nom | les siens (accord avant une modification) | dans le prompt |
| les fichiers de l'ordinateur | les outils habituels, sauf `search_memory` | **écarté** |

```
├─ Écrire ou déplacer un fichier ne demande aucun accord : ces outils et le texte
│  d'une pièce jointe ne sont jamais réunis. read_local_file ne le rend pas non plus
│  (HIDDEN_TEXT), ni le plan d'un document créé dans ce tour
├─ Un outil non offert ne s'exécute pas, même appelé (NOT_OFFERED), y compris au
│  nouvel essai sans les gros serveurs MCP
├─ web_search et serveurs MCP : une adresse web doit venir du message, du fichier ou d'un
│  résultat du tour (unknown_address), pour que le texte ne parte pas dans une adresse
├─ generate_document : le rédacteur, un appel à part sans outil, reçoit le texte du fichier
└─ Le modèle ne répond pas : quelques mots sûrs, sinon aucun outil
```

**`core/file_intent.py`** - « génère un fichier… » : code ou document
```python
├─ requested_document(texte) : format (pdf, docx, xlsx, pptx, md, csv, txt) et
│  nom d'un fichier demandé dans un format de document — extension du nom
│  (« rapport.pdf »), mot après « fichier » (« un fichier Word », « au format
│  Excel »), ou plus loin (« … en PDF ») sauf pour un programme
├─ is_code_file_request(texte) : le reste, la génération de fichier de code
│  (« calcul.py », « un fichier python qui… »)
└─ ChatService : un document suit la réponse normale (outil generate_document) ;
   AIEngine.process_query : idem, puis _analyze_query_type → document_generation
```

**`core/session_manager.py`** - Workspaces
```python
Fonctionnalités:
├─ Multi-workspaces isolés avec identifiants slug
├─ Persistance JSON atomique (temp file + rename)
├─ État complet : historique, documents, agents, paramètres
├─ Dossiers de conversations : folders.json (id, nom) et folder_id dans le
│  metadata.json du workspace ; un dossier supprimé laisse ses workspaces
├─ Auto-save configurable (défaut 300s)
└─ Limite 50 workspaces (configurable)
```

**`core/conversation_search.py`** - Recherche globale cross-conversations
```python
Rôle:
├─ Recherche sémantique sur TOUS les workspaces à la fois
├─ Réutilise l'index ChromaDB « conversations » + embedding partagé (aucun 2e pipeline)
├─ Indexation incrémentale (manifeste last_modified + schéma de version)
├─ Hybride : voisins sémantiques + filet lexical mot-exact + filtre (distance
│  Granite ≤ 0,32, ou score ms-marco avec MiniLM) + tri par le reranker
└─ Filtres rôle / mot-clé / date ; exposé via AIEngine.get_conversation_search()
```

**`core/document_passages.py`** - Passages d'un long document selon la question
```python
Rôle:
├─ select_passages(text, query, limit, similarity) : appelé par AIEngine quand
│  un document chargé dépasse sa part du prompt
├─ Passages d'≈ 1 000 caractères coupés sur les fins de ligne
├─ Score des mots : BM25 sans accents ni ligatures, racine des mots (5 lettres), mots vides
│  FR/EN, bonus pour deux mots de la question qui se suivent (« section 15 »),
│  « rubrique » / « chapitre » = « section » (FDS françaises)
├─ Score de sens (core/passage_embeddings.py) : relie une question et un
│  passage de langues différentes (« gants » → « gloves ») ; les deux scores,
│  ramenés entre 0 et 1, comptent à poids égal (mots seuls tant que le modèle
│  n'est pas téléchargé)
├─ Début du document + 3 meilleurs passages + leurs voisins + autres passages
│  contenant des mots de la question, dans l'ordre du texte ; budget restant
│  laissé vide (prompt plus court)
├─ Aucun mot trouvé (« résume ce document ») → extraits répartis sur tout le texte
└─ Mesuré sur 27 questions (FDS anglaise + FAQ française, petit budget) :
   réponse dans les extraits 20/27 avec les mots seuls, 25/27 avec le sens
```

**`core/passage_embeddings.py`** - Modèle multilingue de la sélection des passages
```python
Modèle:
├─ ibm-granite/granite-embedding-107m-multilingual (IBM, Apache 2.0), version
│  figée (REVISION) ; 9 fichiers, 228 Mo (le dépôt contient aussi ONNX/PyTorch)
├─ Choisi face à multilingual-e5-small (493 Mo) : même précision sur nos
│  questions, 2 fois plus léger, 1,6 fois plus rapide sur CPU ;
│  paraphrase-multilingual-MiniLM écarté (coupe à 128 tokens)
Téléchargement:
├─ prefetch_in_background() : thread démon lancé par launch_unified.py et
│  main.py (modes interactifs) s'il manque un fichier dans le cache Hugging Face
├─ hf_hub_download fichier par fichier, sans pool de threads : fermer l'app ne
│  fige pas le terminal (reprise au lancement suivant), pas de WinError 1314
│  (Windows sans droit de lien symbolique)
├─ Échec réseau → message + aide proxy (core.network), nouvel essai au lancement suivant
├─ Désactivation : optimization.rag.multilingual_passages: false (config.yaml)
└─ Téléchargé quand même s'il est le modèle de la mémoire vectorielle
   (core/embedding_engine.py), qui partage la même instance et son verrou
Utilisation:
├─ similarities(query, passages) → cosinus ou None (absent, désactivé, inutilisable)
├─ Chargement au premier long document (≈ 1 s, ≈ 430 Mo de RAM)
└─ Vecteurs des passages en cache (4 096) : les questions suivantes sur le même
   document n'encodent que la question
```

**`core/folder_indexer.py`** - Contexte projet « @codebase »
```python
Rôle:
├─ Attache et indexe un DOSSIER entier rattaché à un workspace (RAG persistant)
├─ Collection ChromaDB dédiée « codebase » ; chunks étiquetés workspace_id/folder/file
├─ Réutilise FileProcessor + VectorMemory.split_into_chunks (aucun 2e pipeline)
├─ Incrémental : manifeste mtime+taille+hash par fichier ; purge des supprimés
├─ Respecte .gitignore (pathspec ou matcher intégré) + exclusions (node_modules…)
└─ search(workspace_id, query) : filtre par workspace + rerank CrossEncoder
   exposé via AIEngine.get_folder_indexer() ; outil MCP « search_codebase »
```

**`core/prompt_library.py`** - Bibliothèque de prompts / slash commands
```python
Rôle:
├─ Templates persistés en JSON (data/prompt_templates.json, atomique, gitignored)
├─ 6 commandes par défaut seedées au 1er lancement (/code, /résume, /traduis…)
├─ expand("/cmd args") : slash command → prompt détaillé (placeholder {arguments})
├─ render(tpl, args) : substitution {arguments} (ou ajout en suffixe)
└─ _sync_builtins() : migration de format des builtins, sans toucher au custom
   exposé via AIEngine.prompt_library ; endpoint Relay GET /api/prompts (E2EE)
```

**`core/skills.py`** - Skills (savoir-faire au format SKILL.md)
```python
Rôle:
├─ data/skills/<nom>/SKILL.md : en-tête YAML (name, description, autres champs
│    gardés : license, metadata…) + instructions ; autres fichiers du skill à côté
├─ data/skills/.skills.json : identifiant stable, activé, dates, origine
│    (manual, import, chat, code) ; le dossier fait foi (copie à la main lue)
├─ SkillLibrary : list / get (id, nom, nom écrit autrement) / create / update
│    (renommage : dossier, identifiant et fichiers gardés) / set_enabled / delete
├─ import_paths / import_drafts : .md, .zip, .skill (un ou plusieurs SKILL.md),
│    dossiers ; archives piégées écartées (« .. », absolus, __MACOSX) ; tailles
│    bornées ; nom déjà pris : SkillConflict (ask), replace ou keep (nom-2)
├─ export / export_all : .zip et .skill (dossier du skill), .md (SKILL.md seul)
├─ add_files / add_paths / remove_files : fichiers joints (formulaire, chat, Code)
│    ou retirés, limites d'un import, jamais de SKILL.md ; read_file : texte d'un
│    fichier, documents extraits (processors/attachments.py, gardés en cache) ;
│    Skill.find_file : chemin relatif, complet, inventé ou nom seul → son fichier
├─ add_listener : chaque changement, d'où qu'il vienne → skills.changed (fenêtre)
└─ library() : une bibliothèque par processus (moteur, fenêtre, Relay, Code)
```

**`core/skill_tools.py`** - Outils skills du modèle
```python
Rôle:
├─ CHAT_TOOLS (schémas Ollama) / CODE_TOOLS (format <tool_use>) :
│    use_skill, create_skill, update_skill, delete_skill, run_skill_script
│    (celui-ci seulement quand un skill activé a un script : wants_script_tool)
├─ wants_skill_tools : offerts si des skills existent ou si le message en parle
│    (mots des 12 langues) ; sinon outils et prompt d'avant, à l'octet près
├─ prompt_block : skills activés (« - `nom` : description »), 30 au plus
├─ named_skills / named_block : instructions d'un skill nommé dans le message
├─ files_block : fichiers du skill (liste, texte des courts que les instructions
│    citent) avec ses instructions ; use_skill file / part / query (search_text)
├─ expand_command : « /nom demande » → « Avec le skill nom : demande » (skill nommé) ;
│    « /skill:nom » aussi : commands le propose ainsi dans le menu « / » quand un
│    prompt de la bibliothèque porte son nom
├─ plan_update / change_preview / apply_update : update_skill calculé sans rien
│    écrire, ce qu'il change (lignes same / del / add / gap, nom, description,
│    fichiers), puis écrit après l'accord, le skill d'avant gardé
│    (SkillLibrary.keep_previous : data/skills/.history/<id>/, restore_previous)
└─ call_skill_tool / run_for_chat : exécution, fichiers joints au message rangés
   dans le skill (Attachments), accord avant une modification (avec son
   aperçu), une suppression ou un script (confirm.request update_skill,
   delete_skill, run_skill_script), on_skill → carte de la réponse,
   on_document → cartes des fichiers qu'un script a produits
```

**`core/skill_scripts.py`** - Scripts des skills
```python
Rôle:
├─ interpreter : Python de My_AI (.py, -X utf8 ; python.exe à côté de
│    pythonw.exe), node, bash (Git, jamais celui de WSL), PowerShell, cmd
├─ resolve : skill, script (Skill.find_file) et commande ; SkillError avant
│    tout accord (script inconnu, pas un script, interpréteur absent)
├─ review / approve : empreinte SHA-256 de chaque fichier du skill comparée à
│    la dernière validation (data/skills/.approved/<id>.json, avec le texte
│    des scripts lus) ; l'accord valide la revue montrée
└─ run : dans outputs/skills/<nom>/ (copie du skill sans SKILL.md, refaite pour
   ce qui a changé, comparée par le contenu, et rien ne tourne si elle n'est
   pas exactement les fichiers validés ; fichiers joints ; fichiers texte du modèle), sans console,
   au plus RUN_TIMEOUT (300 s), arrêt de l'arbre de processus (taskkill /T,
   killpg) sur délai ou arrêt de la réponse ; ScriptRun.for_model : sortie et
   erreurs (12 000 caractères), code de sortie, module Python manquant,
   fichiers créés ou modifiés. Pas de bac à sable : l'accord est la garde
```

**`core/web_cache.py`** - Cache web
```python
Architecture:
├─ diskcache pour stockage thread-safe
├─ TTL configurable (défaut 3600s)
├─ Clé SHA256 stable par URL
├─ Éviction automatique (max_entries)
└─ Statistiques hits/misses
```

**`core/shared.py`** - Module partagé
```python
Contenu:
├─ Moteur d'embeddings partagé (core/embedding_engine.py : Granite 107M
│  multilingue par défaut, repli all-MiniLM-L6-v2 s'il manque)
├─ Offline-first : chargé depuis le dossier du cache, sans aucune requête au
│  Hub ; téléchargé seulement s'il n'y est pas (premier lancement)
└─ Évite de charger sentence_transformers 3× au démarrage
```

**`core/embedding_engine.py`** - Moteur d'embeddings de la mémoire et du RAG
```python
Modèle:
├─ optimization.rag.embedding_model (config.yaml) : Granite 107M multilingue
│  par défaut, même instance que core/passage_embeddings.py
├─ Mesuré le 10/11/2026 (29 questions en 9 langues, doc de My_AI) : 3 bons
│  passages retrouvés 76 % du temps contre 28 % avec all-MiniLM-L6-v2,
│  à vitesse égale ; EmbeddingGemma 2 (Ollama) 76 à 79 %, 10× plus lent
Repli:
├─ Modèle choisi absent du cache → MiniLM pour la session (index MiniLM),
│  téléchargement en arrière-plan, utilisé au lancement suivant
└─ Rien en cache (premier lancement) → téléchargement direct du modèle choisi
Interface:
├─ encode() comme sentence-transformers, encode_query() / encode_document()
│  (prompts du modèle s'il en a) ; calculs sérialisés entre threads
└─ collection_name(base, modèle, dimension) : une collection ChromaDB par
   modèle et dimension (MiniLM garde documents / conversations / codebase)
```

**`core/validation.py`** - Validation Pydantic
```python
Modèles:
├─ UserQueryInput  : query (1-10000 chars), context optionnel
├─ ToolArgumentsInput : validation args appels outils
└─ Sanitization : bloque exec/eval/os.system/subprocess
```

**`core/compression_monitor.py`** - Monitoring compression
```python
Fonctionnalités:
├─ Ratios compression en temps réel
├─ Stats par type de contenu
├─ Historique et rapports
└─ Indicateurs qualité chunking
```

**`core/config.py`** - Configuration globale
```python
AI_CONFIG:
├─ Modèles par défaut
├─ Limites tokens (32768 standard, 10M ultra)
├─ Types de fichiers supportés
└─ Répertoires de travail

FILE_CONFIG:
├─ Taille maximale fichiers
├─ Répertoires temporaires/backups
└─ Extensions autorisées

UI_CONFIG:
├─ Thèmes CLI/GUI
└─ Prompts et messages
```

**`core/conversation.py`** - Gestion conversations
```python
ConversationManager:
├─ Historique dialogues (max 10 échanges)
├─ Sessions avec timestamps
├─ Synchronisation ConversationMemory
└─ Format échanges (input + response)
```

**RLHF et Training**
```python
core/rlhf_manager.py:
├─ Collecte feedback humain (0-5) via get_rlhf_manager()
├─ Détection patterns succès/échec
├─ Statistiques satisfaction
└─ Export données entraînement JSONL

core/training_manager.py:
├─ Fine-tuning modèles locaux
├─ Monitoring temps réel (métriques, checkpoints)
└─ Export modèles optimisés

core/training_pipeline.py:
├─ Chargement données diverses
├─ Préprocessing
└─ Pipeline d'entraînement

core/optimization.py:
├─ Quantization support
├─ Pruning
└─ Export optimisé

core/evaluation.py + error_analysis.py:
├─ Métriques (P/R/F1/exact match)
├─ Tracking erreurs
└─ Analyse qualité
```

### 📡 Relay — Accès Mobile

**`relay/relay_server.py`** - Serveur FastAPI + WebSocket
```python
Architecture:
├─ FastAPI app en thread daemon (non-bloquant)
├─ WebSocket /ws : chat temps réel (auth → messages → réponse)
│   ├─ Jeton + session du code d'accès exigés (sans session : accepté puis
│   │   fermé en 4003, le client redemande le code)
│   ├─ Protocole : {"e": "<base64url>"} encapsulant {type, ...}
│   ├─ chat (mobile) : armé via bridge, attente DÉTACHÉE en tâche pour
│   │   garder la boucle libre de lire stop_generation pendant la génération ;
│   │   sa diffusion (chunk, response, image, document) ne va qu'aux
│   │   téléphones, jamais à l'extension VS Code
│   ├─ chat (vscode), code_chat / code_stop / code_clear / code_approve
│   │   (vue Code du téléphone) → conversation Code (relay/code_hub.py)
│   ├─ stop_generation : mobile → bridge.request_interrupt() → interrupt_ai()
│   │   côté GUI ; vscode → arrête la réponse Code en cours (flux Ollama coupé),
│   │   sinon renvoie la réponse « interrompue » qui libère le bouton
│   ├─ File d'envoi ordonnée par WS (outbox) : agents, conversation Code,
│   │   tool_use ; un tool_use ne double jamais le texte qui le précède
│   └─ Messages page Agents (agents_list, agent_create/edit/delete,
│       agent_execute, agent_debate, agent_stop) → AgentRelayService,
│       streamés via une file unique drainée par une seule coroutine
│       (évite l'entrelacement des envois pendant les étapes parallèles)
├─ REST :
│   ├─ GET / (jeton exigé, sinon page « scannez le QR code »), GET /api/health (clair)
│   ├─ POST /api/unlock : code d'accès chiffré E2EE → session (réponse E2EE)
│   ├─ GET /api/history, GET /api/pending (réponse E2EE, session exigée)
│   └─ POST /api/upload : multipart binaire chiffré → fichier temp + file_id
│       ├─ Wire body : nonce(12) || aes_gcm_ct(N+16)
│       ├─ Clair : "MYAI" || u16_be(filename_len) || filename || content
│       ├─ Allowlist extensions (images + PDF/DOCX/XLSX/CSV/code)
│       ├─ Plafond 25 Mo de clair (413 + cleanup si dépassement)
│       └─ Registre Dict[file_id, meta] sous threading.Lock
├─ Authentification : jeton secrets.token_urlsafe(12), tiré à chaque
│   démarrage, dans le lien du QR code
├─ Code d'accès : 6 chiffres tirés à chaque démarrage, affichés sous le QR
│   code mais absents du lien ; 5 codes erronés → plus aucun accepté
│   jusqu'au redémarrage (les sessions ouvertes restent valables)
├─ Chiffrement E2EE : AES-256-GCM, clé éphémère 32 octets régénérée à
│   chaque démarrage. Diffusion de la clé : exclusivement via le
│   fragment du QR code (jamais émis sur le réseau).
├─ Multi-tunnel parallèle : cloudflared + localhost.run (serveo en option,
│   son nom de tunnel contient l'IP publique du réseau)
│   ├─ Tunnels → 127.0.0.1 (le Relay n'écoute qu'en IPv4 ; « localhost »
│   │   donnait ::1, que l'OpenSSH de Windows ne sait pas abandonner)
│   ├─ Vérification depuis le PC (_watch_tunnels, même test que la page de
│   │   routage : GET /api/health) : seuls les joignables entrent dans le
│   │   QR code ; si aucun ne répond en 30 s, ils y entrent tous
│   ├─ cloudflared testé via les serveurs DNS faisant autorité de
│   │   trycloudflare.com (pas de « nom inexistant » gardé en cache)
│   ├─ cloudflared lancé en « --protocol auto » : QUIC, puis HTTP/2 si
│   │   l'UDP sortant est bloqué (≈ 2 min ; sans lui, QUIC seul jusqu'à
│   │   cloudflared 2026.11.0)
│   ├─ Liste des tunnels jamais servie sans token
│   └─ Téléchargement auto cloudflared si absent (GitHub releases)
├─ QR Code SVG via qrcode.image.svg, encode {urls, token, key, lang} :
│   lang, la langue de My_AI, est celle de la page de routage
│   (docs/router.html, textes des 12 langues dans la page)
│   en base64url dans le fragment d'une URL GitHub Pages
└─ Interface login HTML embarquée (servie si token absent)
```

**`relay/code_hub.py`** - Conversation Code (VS Code, page Code, vue Code du téléphone)
```python
Un hub par processus (get_code_hub), qui survit aux redémarrages du Relay :
├─ Transcription (questions, réponses découpées en passes du modèle et
│   appels d'outils) et historique du modèle, gardés dans
│   data/code_conversation.json ; l'historique est borné à la fenêtre de
│   contexte, et son prompt système ne change qu'avec les dossiers ouverts,
│   la langue, le jour ou un fait du code modifié ailleurs (cache d'Ollama)
├─ send(texte, origine) : une réponse à la fois ; la boucle agentique tourne
│   sur la boucle asyncio du Relay, ses outils dans l'extension la plus
│   récemment active (RemoteToolExecutor, avec l'origine du message), ceux
│   de la mémoire et des skills sur le PC (_HubTools)
├─ « /commande … » déroulée comme dans le chat : la bibliothèque de prompts
│   (_library_command), puis les skills, puis les prompts des serveurs MCP
│   (_mcp_command, argument requis absent : réponse en erreur) ; la
│   conversation garde ce qui a été tapé, la mémoire ne lit pas le texte
│   déroulé. Jusqu'ici, seuls les skills l'étaient : le menu « / » de VS Code
│   proposait les autres, que le modèle recevait tels quels
├─ Skills (core/skill_tools.py, _skills_for) : outils offerts quand des skills
│   existent ou que le message en parle (section « Skills » du prompt
│   système, refaite quand les skills changent) ; « /nom demande » déroulé,
│   skill nommé joint au message (instructions et fichiers) ; fichiers joints
│   au message rangés dans le skill créé ou modifié (run.attachments) ; un
│   read_file / open_file introuvable dans le projet se lit dans un skill de
│   la réponse (_HubTools._skill_file) ; un skill créé ou modifié laisse sa carte
│   (champ skill de l'appel : page Code de la fenêtre) ; update_skill (son
│   aperçu dans le champ preview de l'appel), delete_skill et
│   run_skill_script (vérifié avant : skill_scripts.resolve ; ses fichiers
│   comparés à ceux validés dans le champ review de l'appel) attendent
│   l'accord sur leur carte (_host_approval : allow-once / deny, depuis les
│   trois surfaces, refus sans réponse en 5 min) ; un script s'arrête avec la
│   réponse
├─ Mémoire (core/code_memory.py, quand l'appli en a une) : une demande
│   (« retiens que… », « oublie que… ») est faite avant la réponse (le modèle
│   lit quoi, avec les derniers échanges affichés, _recent_exchanges), avec
│   ses cartes remember_fact / forget_fact et une note [Mémoire] pour le
│   modèle ; un message sans demande est lu pendant la réponse, sans la
│   retarder (_read_memory), et ses cartes viennent à la fin. La section
│   « Mémoire » du prompt système reste telle quelle (_memory_view : faits
│   ajoutés et retirés, gardée avec la conversation), et revient refaite
│   quand le début de l'historique part ; une note [Mémoire] recopiée par
│   le modèle est retirée de sa réponse (_without_note)
├─ Approbations : l'extension rapporte awaiting-approval (avec les réponses
│   possibles hors de VS Code, pour un message du PC ou du téléphone),
│   running, denied ; approve() transmet la réponse ; pas de délai pendant
│   l'attente
├─ stop(), clear() : depuis n'importe quelle surface ; clear arrête la
│   réponse en cours et efface tout, partout
├─ reply_links(message_id) : fichiers qu'une réponse cite ou nomme
│   (relay/code_links.py : chemins absolus, chemins relatifs au workspace,
│   dont les dossiers sont gardés avec la réponse, noms des fichiers de ses
│   outils et des pièces jointes) ; la page Code de la fenêtre en fait des
│   liens vers son volet d'aperçu, la vue Code du téléphone vers sa fenêtre
│   d'aperçu
└─ Événements (snapshot, state, user, chunk, tool, done, cleared) traduits
    par vscode_view (protocole de l'extension : ack, chunk, response… ; des
    outils, seuls ceux exécutés sur le PC, en code_tool),
    mobile_view (code_* ; RelayServer.code_mobile_view y ajoute les liens
    des réponses terminées, dont le Relay montre alors l'aperçu) et
    interfaces/desktop/code.py (bus « code.* » ; pièces jointes avec leur
    type, réponses terminées avec leurs liens)
```

**`relay/relay_bridge.py`** - Pont appli ↔ mobile (Singleton)
```python
Architecture:
├─ Singleton thread-safe (threading.Lock sur __new__)
├─ deque(maxlen=500) côté GUI et côté WebSocket
├─ Callbacks : on_gui_message() / on_ws_message() (enregistrables)
├─ Réponse asynchrone :
│   ├─ wait_for_ai_response(timeout=relay.response_timeout) — asyncio + run_in_executor
│   └─ submit_ai_response(text)          — appelé par le ChatService ; ses
│       memory_notes (ce que la réponse a retenu ou oublié) vont avec elle,
│       gardées dans l'historique (response_extras)
├─ Interruption (bouton Stop du chat mobile) :
│   ├─ request_interrupt()               — posé par le handler WS
│   └─ consume_interrupt_request()       — sondé par le ChatService (core/chat_service.py)
├─ Historique session : List[RelayMessage] avec to_dict()
└─ Propriétés : active, connected_clients, history

RelayMessage (dataclass):
├─ text, is_user, timestamp, source ("relay"/"local"), message_id
├─ image_path: Optional[str]     — image consommée par le modèle vision
├─ file_paths: List[str]         — documents ajoutés au contexte vectoriel
├─ memory_notes: List[str]       — ce que la réponse a retenu ou oublié
└─ message_id auto : "{source}_{timestamp_ms}"
```

**`relay/static/`** - Interface Mobile PWA
```
├─ index.html  — Shell PWA (injecte %%RELAY_TOKEN%% côté serveur)
│                ├─ Barre d'onglets Chat / Agents (largeur égale → séparation
│                │   centrée), vues #viewChat / #viewAgents
│                ├─ bouton + et chip container (Chat ET page Agents)
│                └─ Page Agents : grille, canvas workflow (#wfCanvas/#wfWorld
│                    + SVG liens), zone résultats, modales Créer/Débat
├─ style.css   — Thème sombre, layout mobile-first, scrollbar custom
│                styles onglets, cartes agents, nœuds/ports/liens du canvas,
│                sections de sortie, modales, bouton Stop (.stopmode), liens
├─ markdown.js — Markdown des réponses (chat, vue Code, Agents) : blocs
│                (titres, listes imbriquées, code, tableaux, citations…) puis
│                en ligne, texte du modèle toujours échappé ; curseur du
│                streaming ; partagé avec vscode_extension/media/
├─ turn.js     — Réponse de la conversation Code : une bulle, son texte et ses
│                appels d'outils (une ligne chacun, approbations), mise à jour
│                sans être refaite ; partagé avec vscode_extension/media/
├─ thread.css  — Styles de markdown.js et turn.js, communs au téléphone et à
│                l'extension VS Code (tests/test_web_assets.py : copies égales)
├─ code.js     — Vue Code (window.CodeUI) : conversation de l'extension VS Code ;
│                aperçu des pièces jointes, des fichiers cités (links du
│                Relay) et des blocs HTML/SVG, comme dans le chat
├─ app.js      — WebSocket client + couche E2EE :
│                ├─ Import clé AES-GCM depuis location.hash (#k=<b64u>)
│                ├─ encryptObject() / decryptEnvelope() (Web Crypto)
│                ├─ wsSendEncrypted() pour tous les envois WS
│                ├─ uploadEncryptedFile() partagé (Chat + Agents via RelayCore)
│                ├─ renderMarkdown() : markdown.js, bouton Copier des blocs
│                │    de code (chat, vue Code, Agents)
│                ├─ Bouton d'envoi ⇄ Stop pendant la génération
│                │    (stop_generation), routage des messages agent_*
│                ├─ /api/history et /api/pending : déchiffrement enveloppe
│                ├─ Indicateur de frappe, reconnexion auto, resume
│                └─ window.RelayCore : pont exposé à agents.js
└─ agents.js   — Page Agents (window.AgentsUI) :
                 ├─ Grille d'agents (built-in + custom), tap → ajout au workflow
                 ├─ Canvas n8n tactile : drag (pointer events), connexion par
                 │    tap sur les ports, courbes de Bézier SVG, statuts de nœud
                 ├─ Modales Créer/Modifier agent + Mode Débat
                 ├─ Exécution : sections dépliables remplies en streaming
                 ├─ Pièces jointes (via RelayCore.uploadEncryptedFile)
                 └─ Save/Load (localStorage) + Export (téléchargement JSON)
```

**`relay/agent_relay.py`** - Service Agents serveur (AgentRelayService)
```python
Architecture:
├─ Exécuteur partagé de la page Agents (fenêtre, mobile, scheduler), sans
│   interface, comme le mode VS Code : orchestrateur d'agents + Ollama local,
│   jamais le bridge
├─ list_agents()            — 9 built-in + custom (rechargés depuis
│                             data/custom_agents.json, partagé avec la fenêtre)
├─ create/edit/delete_agent — CRUD ; génération du system prompt via le LLM
│                             local (prompt repris de l'ancienne page Agents)
├─ compute_execution_plan() — port de WorkflowCanvas.get_execution_plan
│                             (tri topologique → single/sequential/parallel/dag)
├─ run_workflow()           — exécute le plan, streame chaque section via un
│                             callback emit ; injecte les pièces jointes
│                             (_augment_task_with_files : PDF/DOCX/Excel + vision)
├─ run_debate()             — execute_debate de l'orchestrateur, streamé
├─ Gate d'exécution unique + drapeaux d'interruption par exec_id
└─ Émission : callback thread-safe → file asyncio → drainer → WS chiffré
```

**Pipeline du chat mobile** — `core/chat_service.py`
```python
Message du mobile (RelayBridge.on_gui_message → ChatService), fenêtre ouverte ou non :
├─ Entre dans la file d'attente commune au PC et au mobile (un message à la fois)
├─ Requête par défaut si pas de texte + fichier présent
│   (« Décris cette image en détail. » / « Analyse ce fichier et résume-le. »)
├─ Chaque document est lu comme une pièce jointe du PC
│   (custom_ai.add_file_to_context), puis jamais oublié
├─ Image : encodée pour le modèle vision
└─ Même pipeline que le PC → jetons et réponse renvoyés par submit_ai_* ;
   la fenêtre, si elle est ouverte, montre l'échange en direct (badge « Mobile ») ;
   les indicateurs « 🧠 Mémorisé » / « 🧠 Oublié » du tour suivent la réponse
   (memory_notes), au bas de sa bulle
```

### 🤖 Models - Intelligence Artificielle

**`models/custom_ai_model.py`** - Modèle IA principal
```python
Architecture:
├─ LinguisticPatterns (détection intentions)
├─ KnowledgeBase (domaines expertise)
├─ AdvancedCodeGenerator (multi-sources)
├─ ConversationMemory (persistance)
├─ InternetSearchEngine (DuckDuckGo/Yahoo/Wikipédia + Météo)
├─ Processors (PDF, DOCX, Code)
└─ VectorMemory (ChromaDB + embeddings)

Capacités clés:
├─ Détection intentions avec confiance
├─ Tracking contexte session
├─ Mémoire vectorielle sémantique
├─ Météo temps réel (Open-Meteo)
├─ Mode ultra 10M tokens
└─ Intégration processeurs avancés
```

**`memory/vector_memory.py`** - Mémoire Vectorielle
```python
Architecture ML:
├─ tiktoken (cl100k_base, compatible Llama 3)
│   └─ Comptage précis (vocabulaire aligné avec le LLM)
├─ Moteur d'embeddings partagé (core/embedding_engine.py)
│   └─ Granite 107M multilingue, 384 dimensions (repli all-MiniLM-L6-v2)
├─ CrossEncoder de reranking (core/reranker.py) : mmarco-mMiniLMv2
│   multilingue avec Granite (version figée, 30 candidats au plus),
│   ms-marco-MiniLM-L-6-v2 avec MiniLM
│   └─ Chargé une fois depuis le cache, sans requête au Hub, et partagé
│      par toutes les instances (predict sérialisé entre threads)
├─ ChromaDB PersistentClient
│   ├─ Collections: documents, conversations, codebase, une par modèle
│   │  d'embeddings (memory/embedding_reindex.py recalcule l'ancienne en
│   │  arrière-plan au changement de modèle, puis la supprime)
│   ├─ Backend: SQLite + Parquet
│   └─ Index: HNSW (similarité cosinus)
└─ Chiffrement AES-256 (optionnel)

Capacités:
├─ Max 10M tokens stockage
├─ Chunks 256 tokens (overlap 32, optimization.rag ; meilleur rappel qu'à 512)
├─ Recherche sémantique ultra-rapide (0.02s)
├─ Déduplication automatique
├─ Cleanup intelligent (capacité atteinte)
├─ Statistiques détaillées
└─ Persistance (memory/vector_store/chroma_db/)

Méthodes principales:
├─ add_document(content, name, metadata) → Dict
├─ search_similar(query, n_results, type) → List[Dict]
├─ count_tokens(text) → int (tiktoken précis)
├─ split_into_chunks(text) → List[str]
├─ get_stats() → Dict
├─ clear_all() → void
├─ list_entries / get_entry / count_entries(type) → inspection par entrée
├─ update_entry(id, text, type) → bool — ré-embarque le texte modifié
└─ delete_entry(id, type) → bool — vraie suppression ChromaDB

Avantages vs ancien système:
✅ Tokenization précise tiktoken (cl100k_base, compatible Llama 3) vs 70% (mots)
✅ Recherche sémantique (comprend synonymes) vs mots-clés
✅ Vitesse 100x (vectoriel) vs linéaire
✅ Persistance totale (ChromaDB) vs perdu au redémarrage
✅ Capacité stable 1M+ tokens vs dégradation
```

**`models/conversation_memory.py`** - Mémoire avancée
```python
Structure données:
{
  "conversations": [
    {
      "timestamp": float,
      "user_message": str,
      "ai_response": str,
      "intent": str,
      "confidence": float,
      "context": Dict
    }
  ],
  "stored_documents": {filename: content},
  "document_order": [chronological],
  "user_preferences": Dict,
  "context_cache": {topics, keywords}
}

Features:
├─ Tracking conversations persistant
├─ Mémoire documents avec ordre
├─ Cache contexte pour optimisation
├─ Apprentissage préférences utilisateur
└─ Extraction keywords
```

**`models/linguistic_patterns.py`** - Reconnaissance patterns
```python
Détection:
├─ Variations salutations (bonjour, bjr, salut, slt)
├─ Keywords programmation
├─ Marqueurs politesse
├─ Triggers génération code
├─ Types questions
└─ Dictionnaire tolérance typos
```

**`models/knowledge_base.py`** - Base connaissances
```python
Organisation:
├─ Programmation
│   ├─ Python (basics, avancé, librairies)
│   ├─ Web dev (frontend, backend)
│   └─ Data science
├─ Mathématiques (constantes, formules)
├─ Sciences (physique, chimie, bio)
└─ Connaissances générales
```

**`models/local_llm.py`** - Gestionnaire Ollama
```python
Architecture:
├─ Connexion Ollama (http://127.0.0.1:11434 ; « localhost » perdait ≈ 2 s
│  par requête sous Windows, qui essaie d'abord l'IPv6)
├─ Vérification disponibilité serveur
├─ Détection modèle (my_ai → llama3 fallback)
├─ Génération de réponses via API
└─ Fallback automatique si Ollama indisponible

Configuration Modelfile:
├─ Modèle de base: qwen3.5:4b (ou autre selon choix)
├─ Temperature: 0.7
├─ Context window: 32768 tokens
├─ System prompt personnalisé français
├─ + date du jour (core/modelfile.today_note, au jour près pour le cache
│  d'Ollama) : chat, réflexion, agents, conversation Code
└─ + heure du PC (core/time_of_day.py), hors du prompt système : jointe aux
   seuls messages qui en dépendent (« quelle heure », « ce soir », « 18h30 »…,
   12 langues), sinon Ollama relirait le contexte à chaque minute
```

**`models/image_generation.py`** - Génération d'images (texte → image)
```python
ImageGenerator (sortie multimodale, miroir de la vision en entrée) :
├─ Backend configurable (config.yaml → image_generation:)
│   ├─ automatic1111 : API A1111/Forge (/sdapi/v1/txt2img)
│   ├─ comfyui       : API ComfyUI (/api/prompt + /api/history)
│   ├─ diffusers     : pipeline en process (tous GPU + CPU)
│   └─ auto          : essaie a1111 → comfyui → diffusers
├─ resolve_backend() : détection HTTP + cache (calque LocalLLM)
├─ Dégradation propre si aucun backend (message clair, pas de crash)
├─ Progression (/sdapi/v1/progress, polling /api/history) + interruption
│   (/api/interrupt, ImageGenResult.interrupted, _GenerationInterrupted)
└─ Sauvegarde outputs/img_AAAAMMJJ_HHMMSS_<slug>.png

Routage : core/ai_engine.is_image_generation_request() / extract_image_prompt()
          (+ core/image_intent.py pour les 11 autres langues)
          → court-circuit prioritaire sur MCP, callbacks on_image / on_image_progress
          → « tableau » seul = tableau de données : il ne déclenche l'image
            qu'avec un style pictural (impressionniste, à l'huile…)
```

**`models/comfyui_manager.py`** - Auto-installation ComfyUI portable
```python
ComfyUIManager (zéro config, déclenché au 1er usage si auto_setup) :
├─ Détecte le GPU (Win32_VideoController) et télécharge le build ComfyUI
│   portable qui va avec : nvidia, amd ou intel (Arc) ; sans GPU reconnu,
│   nvidia sur le CPU. Python+torch embarqués dans tools/ — n'altère pas
│   l'environnement Python de My_AI. Un build qui ne correspond pas au GPU
│   est remplacé, modèles gardés
├─ Extraction .7z via 7-Zip (7zr.exe auto-téléchargé, gère le filtre BCJ2)
├─ Télécharge un modèle par défaut (SD-Turbo) si aucun checkpoint
├─ Lance ComfyUI en sous-processus + health-check (localhost:8188) ; arrêt
│   au démarrage sur le GPU → relance sur le CPU ; sortie dans logs/comfyui.log
├─ Arrêté avec l'appli (ChatService.close)
└─ Progression + interruption propagées à l'UI (même esprit que cloudflared)
```

**`models/internet_search.py`** - Moteur recherche
```python
EnhancedInternetSearchEngine :          # aucun appel au modèle
├─ search_and_summarize(query)          # résultat de l'outil web_search
│   ├─ URL dans la requête → lecture directe de la page
│   ├─ Météo → Open-Meteo (géocodage + 7 jours, sans clé)
│   └─ Sinon moteurs, puis lecture des pages
├─ Moteurs (le premier qui répond) :
│   1. DuckDuckGo (html.duckduckgo.com, sans JavaScript)
│   2. Yahoo (secours)
│   3. Wikipédia (dernier recours, articles pertinents seulement)
├─ Lecture des 4 premières pages en parallèle :
│   ├─ Texte principal sans menus, bandeaux ni publicités
│   └─ Début de page + passage le plus proche de la requête
├─ Sources numérotées [n] + bloc 📚 Sources (bouton « Sources » dans la fenêtre)
├─ clean_query() : requête du modèle sans les années qu'il ajoute
├─ HTTPS vérifié (truststore / network.ca_bundle), User-Agent du projet
├─ Moteur bloqué (page anti-robot) : pause de 15 min
└─ Cache des recherches : 30 min
```

**`models/advanced_code_generator.py`** - Génération code avancée
```python
Sources intégrées:
├─ StackOverflow code extractor
├─ GitHub code searcher
├─ RealWebCodeGenerator
└─ Templates fallback

Processing:
├─ Semantic embedding matching (SentenceTransformer)
├─ Détection langage/complexité
├─ Filtrage par requirements
└─ Extraction direct answers
```

**Autres modules models/**
```python
web_code_searcher.py, smart_code_searcher.py, real_web_code_generator.py:
├─ Agrégation multi-sources
├─ Web scraping exemples code
├─ GitHub API (token requis)
└─ Pattern matching temps réel

base_ai.py:
├─ Interface abstraite modèles
├─ Format réponse standard
└─ Hooks extensibilité
```

### ⚙️ Processors - Traitement Documents

**`processors/pdf_processor.py`**
```python
Librairies:
├─ PyMuPDF (pymupdf) - Primaire (recommandé)
└─ pypdf - Fallback (successeur de PyPDF2)

Processing:
├─ Extraction texte page par page
├─ OCR des pages sans couche texte (processors/ocr.py)
├─ Extraction metadata
├─ Extraction images
├─ Chunking documents larges
└─ Error handling + fallback

Output:
{
  "text": complete_document_text,
  "pages": [page_contents],
  "metadata": pdf_metadata,
  "page_count": int,
  "chunks": [smart_chunks]
}
```

**`processors/docx_processor.py`**
```python
Features:
├─ python-docx integration
├─ Extraction paragraphes et tables
├─ Préservation formatage
└─ Chunking pour optimisation contexte
```

**`processors/pptx_processor.py`**
```python
Librairie: python-pptx (.pptx et modèles .potx ; .ppt binaire non lisible)

Processing:
├─ Une entrée par diapositive : titre, puces avec leur niveau, tableaux, notes
├─ Représentation texte pour le contexte (« --- Diapositive N --- »)
├─ .potx : type de contenu remplacé en mémoire (python-pptx le refuse)
└─ Chemins OneDrive via processors/path_resolution.py (partagé avec DOCX)

Output:
{
  "success": True,
  "content": {"text": str, "slides": [...], "properties": {...}},
  "file_info": {"original_path": str, "resolved_path": str, "size": int}
}
```

**`processors/excel_processor.py`**
```python
Librairies:
├─ openpyxl  - Fichiers .xlsx (format moderne)
├─ xlrd      - Fichiers .xls (ancien format)
└─ csv       - Fichiers .csv (stdlib Python, via utils/csv_table.py)

Processing:
├─ Lecture multi-feuilles (.xlsx, .xls)
├─ CSV : encodage, séparateur et guillemets détectés (utils/csv_table.py)
├─ Texte pour le modèle : tableau Markdown, cellules entières, 200 000
│  caractères au plus
├─ Fallback openpyxl → xlrd pour .xls
└─ Error handling par format

Output:
{
  "success": True,
  "content": formatted_text,          # Tableau(x) textuels
  "sheets": {sheet_name: [rows]},     # Données brutes
  "sheet_names": [str],
  "total_rows": int,
  "processor": "openpyxl|xlrd|csv-stdlib"
}
```

**`processors/attachments.py`**
```python
Pièces jointes des agents (page Agents de la fenêtre + Relay mobile):
├─ read_attachment_text(file_path, file_type="") → texte
├─ PDF → PDFProcessor, DOCX → DOCXProcessor, PPTX/POTX → PPTXProcessor
├─ XLSX/XLS/CSV → ExcelProcessor
├─ Autres fichiers (code, texte, markdown) → lecture directe (200 000 caractères max)
└─ Document illisible ou PDF sans texte reconnu → ValueError (jamais d'octets bruts dans le prompt)
```

**`processors/ocr.py`**
```python
OCR des pages PDF scannées (PDF d'images, sans couche texte):
├─ RapidOCR : modèles ONNX inclus dans le paquet, hors ligne, accents français
├─ ocr_page(page) : page PyMuPDF rendue à 200 dpi puis reconnue
├─ Appelé par PDFProcessor pour chaque page sans texte (chat, agents, indexation RAG)
├─ Cache par fichier + date de modification + page (le chat lit chaque PDF deux fois)
├─ interruptible(cancel) : dans ce bloc et ce thread, OcrInterrupted avant la page
│  suivante dès que cancel est levé (pièce jointe retirée pendant sa lecture) ;
│  PDFProcessor la laisse remonter, sans repli sur pypdf ni pdfplumber
└─ rapidocr absent → MISSING_OCR_HINT au lieu de « vide ou illisible »
```

**`processors/code_processor.py`**
```python
Capacités:
├─ Syntax highlighting compatible
├─ Détection langage
├─ Analyse structure (classes, fonctions)
├─ Analyse sémantique
└─ Extraction commentaires
```

### 🏭 Generators - Génération Contenu

**`generators/code_generator.py`**
```python
Templates disponibles:
├─ Python: class, function, script
├─ HTML: page, component
├─ JavaScript: function, component
└─ CSS: stylesheet

Features:
├─ Templates paramétrés
├─ Formatage spécifique langage
├─ Génération documentation
└─ Injection exemples
```

**`generators/document_generator.py`** - Documents bureautiques
```python
generate_document(brief, fmt, title, content, filename, research)
├─ Rédaction du corps en Markdown par le LLM (sauf content fourni),
│  enrichie des résultats de recherche du tour (research)
├─ markdown_document.parse_markdown() → blocs (Heading, ListBlock, Table…)
├─ Un backend par format :
│   ├─ docx : python-docx (listes imbriquées, tableaux, sommaire TOC)
│   ├─ pdf  : reportlab platypus (styles, tableaux, numérotation), police de
│   │         chaque écriture, arabe de droite à gauche (utils/pdf_text.py)
│   ├─ pptx : python-pptx (une diapo par section, découpe > 9 puces)
│   ├─ xlsx : openpyxl (un onglet par tableau, filtre, vrais nombres)
│   └─ md / txt / csv / html
├─ Mentions fixes (Généré le, Sommaire, Page, feuilles) dans la langue du
│  document : écriture propre à une langue, sinon langdetect (≥ 200 lettres),
│  sinon la langue de l'interface ; arabe de droite à gauche dans Word,
│  PowerPoint et Excel aussi
└─ outputs/documents/ → {success, file_path, format, title, size, outline}

Exposé au chat par l'outil MCP generate_document (AIEngine._setup_local_tools)
```

**`generators/document_editor.py`** - Modification de documents
```python
DocumentEditor.edit(path, operations, output_name) — toujours sur une copie
├─ replace_text · append_markdown · replace_section · delete_paragraph
├─ set_cell · append_row (xlsx) · append_slide (pptx)
├─ Remplacement run par run : la mise en forme de l'occurrence est conservée
├─ PDF : texte extrait, puis nouveau PDF régénéré
└─ outputs/documents/<nom>_modifie.<ext> (compteur si la copie existe)

Exposé au chat par l'outil MCP edit_document
```

**`generators/markdown_document.py`** - Parseur Markdown → blocs, socle commun
des backends de rendu et de l'aperçu HTML des documents. Détails :
[DOCUMENT_GENERATION.md](DOCUMENT_GENERATION.md).

### 🖥️ Interfaces - UI

**Fenêtre desktop** — interface web (`frontend/`) servie par un serveur local (`interfaces/desktop/`)
```
Architecture:
├─ frontend/ : React 19 + TypeScript strict (Vite), Tailwind CSS v4 branché sur
│  les jetons de src/styles/tokens.css, état Zustand ; build versionné dans
│  frontend/dist/ (les utilisateurs n'ont pas besoin de Node)
├─ window.py : fenêtre pywebview (WebView2, le Chromium d'Edge, sous Windows ;
│  GTK ou Qt ailleurs) ; sans pywebview, l'interface s'ouvre dans le navigateur
├─ server.py : FastAPI sur 127.0.0.1 seulement, port libre, REST + un WebSocket ;
│  jeton tiré à chaque lancement (passé dans le fragment de l'URL), Origin et
│  Host vérifiés ; distinct du serveur Relay, jamais exposé par les tunnels
├─ lifecycle.py : la fenêtre s'ouvre tout de suite sur l'écran de chargement ;
│  un fil enchaîne les étapes du lanceur (modèle des longs documents, Ollama,
│  assistant de premier lancement, my_ai, placement), puis moteur, chat,
│  Relay et scheduler. Rien n'appelle Ollama avant la fin du placement
└─ shell_api.py : seul pont entre la page et la fenêtre (dialogues de fichiers,
   ouvrir un fichier ou un lien, visionneuses Office) ; lib/shell.ts côté page

Sécurité:
├─ Liens externes ouverts dans le navigateur du système : la fenêtre ne quitte
│  jamais l'appli (navigation annulée, nouvelles fenêtres refusées)
├─ Markdown des réponses rendu sans HTML brut ; URL non web neutralisées
├─ Artifacts HTML/SVG dans une <iframe sandbox> sans allow-same-origin : ni
│  l'API ni la page de l'appli ne leur sont accessibles
└─ Fichiers locaux servis par liens signés (HMAC), seulement pour les chemins
   que le serveur connaît ; un chemin cité dans une réponse se montre dans
   l'Explorateur, jamais exécuté (utils/path_links.py)
```

**Protocole** — `interfaces/desktop/events.py` (Pydantic) ↔ `frontend/src/lib/events.ts`
```
Chaque événement : type, conversation_id, message_id, seq (croissant), payload
├─ Chat : message.user (source desktop ou mobile), assistant.start / token /
│  thinking / thinking_done / done / error / interrupted
├─ Outils et fichiers : tool.call, tool.result, confirm.request (delete_file,
│  mcp_tool, delete_skill, run_skill_script et sa review, update_skill et son preview), document.created, skill.saved (cartes des skills
│  créés ou modifiés par la réponse), image.progress, image.created. tool.call porte « at », sa
│  place dans le texte en caractères (len() de Python), que la page convertit
│  en indice JavaScript, un emoji y comptant pour deux (parts.ts, textIndex)
├─ Appli : engine.status, relay.status, scheduler.result, resources.sample,
│  voice.*, skills.changed (le panneau Skills ouvert se relit), notification
├─ Agents : agents.* (événements d'AgentRelayService, texte des sections en suite)
└─ Client → serveur (WebSocket) : chat.send, chat.stop, chat.cancel,
   confirm.response ; agents, voix et panneaux passent par l'API REST
Reconnexion : la page relit l'état complet (REST), puis reprend le flux (seq).
```

**`core/chat_service.py`** - Service de chat sans interface
```python
Rôle: Pipeline du chat, pour la fenêtre et pour le mobile (fenêtre ouverte ou non)
├─ Mêmes appels au moteur que l'ancienne interface, dans le même ordre : slash
│  commands, documents visibles, génération de fichier ou d'image, puis
│  process_query_stream. Ollama reprend ainsi le prompt déjà lu (OPTIMIZATION.md)
├─ Génération de fichier : un fichier de code seulement ; « crée un fichier
│  PDF… » passe par process_query_stream et l'outil generate_document
│  (core/file_intent.py)
├─ File d'attente commune desktop / mobile : un message à la fois, Stop arrête
│  le message en cours
├─ Pièces jointes lues en arrière-plan ; envoi refusé tant qu'une lecture dure
├─ Sessions au format data/workspaces/ (conversation_history, turn_branches),
│  sauvegardées après chaque tour, rouvertes au lancement
└─ Branches d'édition ‹ k/n › : modifier et régénérer gardent les variantes
```

**Rendu du chat** (`frontend/src/features/chat/`)
```
├─ Liste virtualisée (react-virtuoso) ; défilement collé en bas, sauf si
│  l'utilisateur est remonté (bouton « ↓ ») ; un message envoyé ramène en bas
├─ Jetons regroupés à chaque image affichée ; seul le dernier bloc Markdown
│  est re-rendu (react-markdown + remark-gfm, blocs terminés mémoïsés)
├─ Coloration du code par Shiki dans un Web Worker ; formules KaTeX chargées à
│  la demande
└─ Réflexion repliable, appels d'outils en lignes compactes, citations [n] et
   chemins de fichiers cliquables ; sous la réponse, les cartes des fichiers
   produits et des skills créés ou modifiés (SkillCard.tsx, aussi sur la page
   Code, jamais sur le téléphone ni dans VS Code)
```

**Panneaux** — dialogues internes à la fenêtre
```
├─ Réglages (settings.py, model_setup.py) : modèles Ollama (téléchargement,
│  application qui recrée my_ai), température, num_ctx, timeout, langue,
│  lecture automatique, Relay au lancement ; config.yaml garde ses commentaires
├─ Mémoire (memory.py, via core/memory_store.py) : Faits (SQLite), Documents et
│  Conversations (ChromaDB), recherche, filtre, pagination, provenance,
│  édition et suppression confirmée (« supprimer aussi le message d'origine »)
├─ Prompts (prompts.py, via core/prompt_library.py) : templates et commandes /xxx
├─ Skills (skills.py, api_skills.py, via core/skills.py) : liste, volet du skill
│  (instructions rendues, fichiers cliquables → fenêtre d'aperçu, autres
│  champs), formulaire (fichiers joints ou retirés : /api/skills/{id}/files…),
│  activation, import (dialogue, glisser-déposer, navigateur :
│  /api/skills/upload) avec la question des noms pris, export .zip / .skill /
│  .md ; ouvert sur un skill par la carte d'une réponse (stores/skills.ts)
├─ Relay : démarrage (Ctrl+R), état de chaque tunnel, QR code (qr.py), URL et
│  chaîne de connexion VS Code
├─ Aide (F1) et palette de commandes (Ctrl+K, cmdk)
└─ Assistant de premier lancement (model_setup.py, fonctions de
   interfaces/onboarding.py), affiché à son étape du lancement
```

**Volet d'aperçu** — `previews.py`, `native_viewer.py`, `preview_handler.py`, `dpi_host.py`
```
├─ Artifacts HTML/SVG : page /preview/<id> dans l'iframe sandbox, onglets
│  Aperçu et Code, ouverture dans le navigateur, ouverture automatique
├─ PDF : lecteur natif de WebView2, dans la page
├─ Word, Excel, PowerPoint : visionneuses de Windows (IPreviewHandler, COM,
│  thread STA dédié) dans une fenêtre enfant posée au-dessus de WebView2 sur la
│  place que la page réserve (position et taille en pixels physiques) ; masquée
│  sous les menus, dialogues et notifications ; hôte « popup » DPI par écran
│  (dpi_host.py) en repli si la fenêtre n'est pas DPI par écran
├─ CSV : visionneuse d'Excel, par une copie .xlsx (csv_workbook.py ; lu par
│  utils/csv_table.py : encodage, séparateur, guillemets) ; onglet Code : son texte
├─ Word, Excel, PowerPoint sans visionneuse (pas d'Office, ou en échec) : le PDF
│  qu'en tire Office ou LibreOffice (interfaces/office_pdf.py), dans le lecteur PDF
└─ Ailleurs, ou sans visionneuse : aperçu HTML (interfaces/document_preview.py)
```

**Page Agents** — `agents.py`, `schedule.py`, `resources.py` ; `frontend/src/features/agents/`
```
├─ Un seul exécuteur partagé (relay/agent_relay.py, AgentRelayService) : page
│  Agents, mobile et scheduler (ces deux derniers à travers SharedExecutor)
├─ Chaque exécution (agent, workflow, débat) devient un fil, gardé dans
│  data/agent_runs.json (les 50 derniers), statut en direct, Arrêter ;
│  une sortie qui modifie un code joint s'ouvre en diff
├─ Canvas de workflow React Flow (@xyflow/react) : glisser un agent, relier les
│  ports, zoom, grille, minimap, liens animés pendant l'exécution ; fichiers au
│  format JSON de l'ancien canvas ({"nodes": {...}, "connections": [...]})
├─ Débat entre deux agents, statistiques, moniteur de ressources
│  (interfaces/resource_monitor.py, une mesure toutes les 3 s)
└─ Tâches planifiées (core/scheduler.py) et notification de fin d'un fil long
```

**Voix** — `voice.py`, `voice_input.py`, `voice_output.py`
```
├─ Saisie : faster-whisper (modèle small, int8, CPU) et sounddevice, capture et
│  transcription côté Python ; la page ne fait que démarrer, arrêter, afficher
└─ Lecture : pyttsx3 (SAPI5, NSSpeechSynthesizer, espeak), voix par langue,
   lecture automatique (ui.tts_autoread)
```

**`interfaces/desktop/_whisper_worker.py`** - Transcription isolée (process séparé)
```python
Rôle: Exécuter faster-whisper hors du process applicatif sur macOS
├─ Problème : ctranslate2, torch et scikit-learn embarquent chacun un runtime
│  OpenMP ; leur cohabitation segfaulte le pool de threads de ctranslate2
│  (EXC_BAD_ACCESS dans __kmp_fork_barrier, sans « OMP: Error #15 » car
│  sklearn/threadpoolctl posent KMP_DUPLICATE_LIB_OK=True)
├─ torch est inévitable : ctranslate2 l'importe lui-même. Le worker exclut
│  scikit-learn, qui apporte le troisième runtime (libomp, LLVM)
├─ Process persistant : modèle chargé une fois, protocole JSON + float32 brut
│  sur stdin/stdout
└─ ⚠️ Lancé PAR CHEMIN, jamais par « -m » : le __init__.py d'un package
   pourrait importer toute la pile applicative dans le worker

Déclenchement (voice_input.py) :
├─ _openmp_runtimes() : inventaire via _dyld_image_count (macOS seulement)
├─ > 1 runtime -> process isolé ; sinon en interne (Windows/Linux inchangés)
├─ Forçage manuel : MY_AI_WHISPER_WORKER=1 / =0
└─ Repli si le worker échoue : en interne avec cpu_threads=1 (~1.8x plus lent)
```

**Développement**
```
├─ launch_unified.py --dev : fenêtre sur le serveur Vite (rechargement à chaud,
│  devserver.py) ; « npm run dev » dans frontend/
├─ launch_unified.py --headless : serveur et moteur sans fenêtre (tests)
├─ tools/interface_web/demo_server.py : serveur de démonstration sans Ollama
└─ frontend/scripts/ : vérifications Playwright (captures, mesures, vraie fenêtre)
```

**`interfaces/document_preview.py`** - Rendu HTML des documents
```python
build_document_preview(path) -> str : docx, xlsx, pptx, md, csv, txt, pdf (texte)
├─ Rendu de repli du volet (sans visionneuse native) et contenu de la modale mobile
├─ Réutilise les processeurs de lecture (DOCX, Excel, PPTX, PDF)
└─ docx, xlsx, pptx : pages en images d'un PDF exporté par Word, Excel, PowerPoint
   ou LibreOffice (interfaces/office_pdf.py ; Excel réduit à ses tableaux, toucher
   une page l'agrandit), sinon texte, tableaux et cartes de diapositives
```

**`interfaces/html_page.py`** - Page web d'un fichier, pour son aperçu
```python
page_with_assets(source, page_path) -> str : la page, ses fichiers voisins dedans
├─ <link rel="stylesheet">, <script src>, <img src>, url(…) : ceux de son dossier
│   et en dessous seulement (data: ou <style>/<script>), defer/async en fin de page
└─ « page » de POST /api/files/text (fenêtre) et de relay/file_preview (téléphone,
   VS Code pour un fichier du PC) ; l'onglet Code garde la source
```

Détails de l'aperçu : [ARTIFACTS_PREVIEW.md](ARTIFACTS_PREVIEW.md).

**`interfaces/cli.py`** - CLI améliorée
```python
Commandes:
├─ Requêtes normales → AI
├─ Commandes spéciales:
│   ├─ aide/help: afficher commandes
│   ├─ quitter/exit: fermer
│   ├─ statut/status: état système
│   ├─ historique/history: conversations
│   ├─ fichier: traiter fichiers
│   └─ generer: générer contenu

Features:
├─ Boucle interactive
├─ Processing async
├─ Récupération erreurs
└─ Système aide détaillé
```

**`vscode_extension/`** - Extension VS Code (client Relay distant + agent codant)
```
vscode_extension/
├─ package.json             # Manifest, commandes, vues, settings
├─ src/
│  ├─ extension.ts          # Entrée : commandes, status bar, activation
│  ├─ connectionManager.ts  # SecretStorage, état, health-check, hello vscode,
│  │                        #   forward des tool_use → ToolDispatcher
│  ├─ relayClient.ts        # WebSocket E2EE, multi-tunnel failover, upload,
│  │                        #   client_hello, sendToolResult
│  ├─ chatViewProvider.ts   # WebviewView (sidebar) + bridge postMessage
│  ├─ workspaceBridge.ts    # Auto-attach, send selection, insert at cursor
│  ├─ agentTools.ts         # 9 outils workspace (read/write/edit/list/glob/
│  │                        #   grep/run_command/get_active_editor/open_file)
│  │                        #   avec sandbox path-resolution
│  ├─ toolDispatcher.ts     # Politique d'approbation (auto pour read-only,
│  │                        #   modal pour les opérations destructives,
│  │                        #   options "session"/"par fichier")
│  ├─ connectionString.ts   # Parse router.html#d=<base64(json)>
│  ├─ crypto.ts             # AES-256-GCM (Node webcrypto)
│  └─ types.ts
├─ media/                   # Webview UI (HTML/CSS/JS, no bundling)
│  ├─ chat.html
│  ├─ chat.css              # Adapté de relay/static/style.css
│  ├─ chat.js               # Messages, saisie ; une réponse = une bulle (turn.js)
│  ├─ markdown.js, turn.js, thread.css  # Copies de relay/static/ : même rendu
│  │                        #   des réponses que la vue Code du téléphone
│  └─ icon-activitybar.svg
└─ README.md                # Doc Marketplace

Architecture : l'extension est un *client Relay* (au même titre que la PWA mobile),
mais à la connexion elle envoie un message chiffré
`client_hello { client_kind: "vscode" }` qui fait basculer le Relay côté hôte
vers la boucle agentique (`core/agentic_executor.py`). Cette boucle appelle
Ollama directement, parse les balises `<tool_use>{...}</tool_use>` du modèle,
et envoie chaque outil au client via WebSocket (`tool_use` chiffré). Le
client exécute l'outil dans son `ToolDispatcher` (avec sandbox + approbation)
puis renvoie le résultat via `tool_result`. Le LLM continue ses itérations
jusqu'à produire une réponse finale. Les outils de la mémoire de My_AI
(`search_memory`, et la carte d'un « retiens que… ») et ceux des skills sont
exécutés sur le PC : l'extension n'en reçoit que les cartes (`code_tool`,
`media/chat.js`) ; la réponse à un accord demandé par le PC (suppression d'un
skill) repart par `code_approve`. Le mobile n'envoie pas de
`client_hello` → il reste sur le pipeline historique (bridge → service de chat
de l'appli, avec MCP locaux complets), et ses réponses ne sont jamais
diffusées à l'extension. La conversation de l'extension est celle de
`relay/code_hub.py` : elle reçoit aussi les messages de la page Code du PC
et de la vue Code du téléphone (`code_user`), son état (`code_state`,
`code_snapshot`) et l'effacement (`code_cleared`). La langue de l'interface
vient de My_AI (`hello_ack`, message `language`), `src/i18n.ts` et les
catalogues `l10n/<langue>.json`.
```

**`interfaces/resource_monitor.py`** - Monitoring ressources système
```python
Architecture: thread daemon avec collecte périodique (3s)

Sources:
├─ psutil: CPU% et RAM d'Ollama et des processus qu'il lance (llama-server)
├─ pynvml (optionnel): GPU% et VRAM NVIDIA
├─ GPUtil (optionnel): fallback GPU
└─ Chronomètre interne: inference_ms et tokens_per_sec

Features:
├─ Historique 60 points par métrique (sparklines)
├─ Thread-safe (lock)
├─ Callbacks pour mise à jour UI
└─ Dégradation gracieuse si GPU packages absents
```

### 🛠️ Tools - Outils Spécialisés

```python
tools/local_tools.py — outils locaux (fonctions, exposées via le client MCP):
├─ local_math(expr)           : évaluation d'expressions / calculatrice
├─ local_search(pattern,      : recherche récursive de fichiers par motif
│    folder=".")
├─ extract_emails(text)       : extraction d'adresses e-mail
└─ extract_dates(text)        : extraction de dates
```

### 🔧 Utils - Utilitaires

```python
utils/file_manager.py:
├─ Lecture/écriture fichiers
├─ Gestion répertoires
├─ Handling chemins
└─ Validation fichiers

utils/file_processor.py:
├─ Détection format
├─ Routage processing
└─ Error handling

utils/logger.py:
├─ Setup logging configuré
├─ Niveaux multiples
└─ Output fichier + console

utils/requirements_sync.py:
├─ sync_requirements() : appelé tout en haut de launch_unified.py et main.py,
│  avant les imports qui ont besoin des paquets (bibliothèque standard + packaging)
├─ Installe avec pip les lignes de requirements.txt non satisfaites (paquet
│  absent ou version hors bornes, marqueurs de plateforme évalués) : les
│  dépendances ajoutées par un git pull arrivent au lancement suivant
├─ Vérification refaite seulement si requirements.txt a changé (empreinte
│  SHA-256 par interpréteur dans data/.requirements_sync.json) : 0,4 ms sinon
├─ Une ligne qui échoue n'empêche pas les autres (nouvel essai ligne par ligne)
│  et n'est retentée qu'au prochain changement du fichier
├─ .dist-info vidés par une installation interrompue ignorés
└─ Désactivation : MY_AI_SKIP_DEPS_SYNC=1 ; ignoré dans un exécutable figé

utils/python_version.py:
├─ check_python_version() : appelé avant sync_requirements() dans
│  launch_unified.py et main.py ; bibliothèque standard seule
├─ Python 3.11 à 3.14 (3.12 au plus sur Mac Intel) : en 3.10, Pillow 13,
│  websockets 17 et PyMuPDF 2 ne s'installent plus ; en 3.15, onnxruntime
│  (chromadb, faster-whisper) n'a pas encore de wheel
└─ Hors de l'intervalle : message launch.pythonUnsupported / pythonInstall
   (12 langues), puis arrêt ; launch.bat et launch.sh font le même contrôle

utils/text_fold.py:
└─ fold(text) : minuscules sans accents ni ligatures (« Sœur » → « soeur »),
   pour comparer des mots : faits de la mémoire (content_words), passages
   des documents, résultats web, commandes de la bibliothèque de prompts.
   NFKD laisse « œ » et « æ » entiers, et [a-z0-9] coupait « sœur » en deux

utils/control_tokens.py:
├─ quote_marked_text(text) : texte lu (page, document, résultat d'outil) qui
│  contient une balise de contrôle du modèle (im_start, im_end, think…), même
│  abîmée : balise coupée, chaque ligne citée avec « | ». Sans balise : le
│  même texte, à l'octet près. À appeler à la source, avant toute limite de taille
├─ cut_request(payload) : dernier passage avant Ollama, balises seulement
│  coupées (messages, réponses rejouées, arguments et descriptions d'outils)
└─ unquoted(text) : texte d'origine, pour la ligne d'outil de la fenêtre

utils/path_links.py:
├─ find_existing_paths(text) : plus long préfixe qui existe sur le disque
│  (les chemins Windows contiennent des espaces)
├─ Lecteurs locaux seulement : un lecteur réseau déconnecté figerait l'UI
└─ reveal_in_file_manager(path) : explorateur, fichier sélectionné

utils/pdf_text.py (export des conversations et documents générés) :
├─ pdf_fonts(texte) : Helvetica (latin), police CID d'Adobe (chinois, japonais),
│  police du système intégrée (coréen, cyrillique, grec, arabe, hébreu)
├─ word_wrap() : lignes du chinois et du japonais coupées entre deux caractères
├─ paragraph_markup() / runs_markup() : arabe et hébreu coupés en lignes dans
│  l'ordre de lecture, façonnés (arabic-reshaper) puis mis dans l'ordre
│  d'affichage (python-bidi, algorithme Python : parenthèses retournées),
│  gras, italique, liens et code suivant leurs mots
└─ aligned() / rtl_style() : paragraphe de droite à gauche aligné à droite

utils/intelligent_calculator.py:
├─ Évaluation expressions
├─ Opérations mathématiques
└─ Conversion unités
```

## 🔄 Flux de Traitement Complets

### 1. Flux Requête Utilisateur Standard

```
User Input
    ↓
Ollama Check (LocalLLM.is_ollama_available)
    ├─ Ollama disponible?
    │   ├─ OUI → AIEngine.process_query_stream()
    │   │        ├─ Tool-calling détecté?
    │   │        │   ├─ OUI → ChatOrchestrator.run()
    │   │        │   │        ├─ 1. Planification (scratchpad)
    │   │        │   │        ├─ 2. Boucle ReAct (max 15 tours)
    │   │        │   │        │   ├─ Reasoning → Tool call
    │   │        │   │        │   ├─ LoopDetector (anti-boucle)
    │   │        │   │        │   └─ Observation → mise à jour scratchpad
    │   │        │   │        └─ 3. Synthèse streamée
    │   │        │   └─ NON  → Génération directe Ollama
    │   └─ NON → Fallback CustomAIModel
    │            ↓
    │        Intent Detection (LinguisticPatterns)
    │            ├─ greeting? → greeting_response()
    │            ├─ code_generation? → code_generator.generate()
    │            ├─ document_analysis? → pdf/docx_processor.process()
    │            ├─ internet_search? → internet_search_engine.search()
    │            └─ general? → custom_ai_model.respond()
    ↓
Response Generation + Confidence Scoring
    ↓
ConversationMemory Update
    ↓
Display (GUI/CLI)
```

### 2. Flux Traitement Document

```
File Upload
    ↓
Format Detection
    ├─ .pdf         → PDFProcessor
    ├─ .docx        → DOCXProcessor
    ├─ .pptx/.potx  → PPTXProcessor
    ├─ .xlsx/.xls   → ExcelProcessor (openpyxl / xlrd)
    ├─ .csv         → ExcelProcessor (utils/csv_table.py)
    └─ .py/.js/...  → CodeProcessor
    ↓
Content Extraction
    ↓
Chunking (256 tokens)
    ↓
Store in ConversationMemory
    ↓
Add to VectorMemory
    ↓
User can query: "résume ce document"
```

### 3. Flux Génération de Document

```
"génère un pdf sur les dauphins"
    ↓
ChatOrchestrator.run() (boucle d'outils MCP)
    ├─ Réponse texte qui annonce le document sans outil ? → une relance
    ├─ Recherche éventuelle → résultats mémorisés (_remember_research)
    ↓
Outil generate_document → DocumentGenerator.generate_document()
    ├─ Rédaction Markdown (LLM) → parse_markdown() → backend du format
    └─ outputs/documents/<titre>.pdf
    ↓
on_document(path) → bouton « 🔍 Aperçu » + ouverture automatique du volet
    │               (Relay : événement ai_document chiffré)
    ↓
Synthèse streamée : présentation du document d'après son plan
```

### 4. Flux Génération Code

```
"Génère du code pour: [description]"
    ↓
Query StackOverflow API
    ├─ Extract top solutions
    └─ Rank by votes/relevance
    ↓
Query GitHub (web scraping)
    ├─ Search by language
    └─ Extract examples
    ↓
Semantic similarity matching
    ├─ Match to description
    └─ Filter by complexity
    ↓
Format best solution
    ├─ With explanation
    ├─ Alternative approaches
    └─ Source attribution
```

### 5. Flux RLHF Training

```
Initial Model State
    ↓
Load Training Dataset (JSONL/CSV)
    ↓
Generate Predictions
    ↓
Collect Human Feedback (0-5 ratings)
    ↓
Merge Feedback into Dataset
    ↓
Train with Feedback Signal
    ├─ Adjust loss based on ratings
    └─ Update model weights
    ↓
Evaluate Improvements
    ↓
Export Improved Model
```

### 6. Flux Recherche Internet

```
Le modèle appelle web_search(query)
    ↓
clean_query : sa requête, sans les années qu'il a ajoutées
    ↓
DuckDuckGo → Yahoo → Wikipédia (le premier qui répond)
    ↓
8 sources max, 2 par site ; 4 pages lues en parallèle
    ↓
Passages pertinents de chaque page
    ↓
Sources numérotées + bloc 📚 Sources → le modèle
    ↓
Synthèse streamée, coupée au début du bloc 📚 Sources
    ↓
Bloc des seules sources citées → bouton « Sources » sous la réponse
```

## 🎯 Patterns Architecturaux

### 1. Dependency Injection
```python
class AIEngine:
    def __init__(self, custom_ai=None, processors=None):
        self.custom_ai = custom_ai or CustomAIModel()
        self.processors = processors or self._init_processors()
```

### 2. Factory Pattern
```python
def create_processor(file_path: str) -> BaseProcessor:
    ext = Path(file_path).suffix.lower()
    processors = {
        '.pdf': PDFProcessor,
        '.docx': DOCXProcessor,
        '.py': CodeProcessor
    }
    return processors.get(ext, BaseProcessor)()
```

### 3. Strategy Pattern (Multi-backend)
```python
class CustomAIModel:
    def __init__(self):
        self.response_strategies = {
            'greeting': self._handle_greeting,
            'code_generation': self._handle_code_gen,
            'document': self._handle_document
        }
```

### 4. Observer Pattern (Logging/Analytics)
```python
class ConversationManager:
    def add_exchange(self, user, ai):
        for observer in self.observers:
            observer.on_exchange_added(user, ai)
```

## 📊 Données et Stockage

### Structure Data Directory
```
data/
├── knowledge_base/         # Base de faits (SQLite)
├── skills/                 # Skills : un dossier par skill (SKILL.md + fichiers), .skills.json
├── web_cache/              # Cache des recherches web
├── workspaces/             # Espaces de travail sauvegardés
├── outputs/                # Documents/code générés
└── logs/                   # Logs application

memory/
├── vector_store/           # Mémoire vectorielle
│   ├── chroma_db/         # ChromaDB persistant (ignoré Git)
│   │   ├── chroma.sqlite3 # Metadata
│   │   └── *.parquet      # Vecteurs
│   └── README.md          # Documentation système
└── vector_memory.py        # Gestionnaire mémoire
```

## 🚀 Points d'Entrée

### `launch_unified.py` - Launcher recommandé
```python
# Entry: main()
# Ouvre la fenêtre (pywebview) tout de suite, sur l'écran de chargement
# Étapes (interfaces/desktop/lifecycle.py) : modèle des longs documents,
#   redémarrage d'Ollama, assistant, my_ai, placement, puis moteur et services
# --dev : interface servie par Vite ; --headless : serveur et moteur sans fenêtre
# Sans pywebview : interface ouverte dans le navigateur
```

### `main.py` - Launcher complet CLI
```python
# Modes supportés:
python main.py                        # CLI interactif
python main.py --mode gui             # Fenêtre seule (Ollama tel qu'il tourne)
python main.py chat "query"           # Requête directe
python main.py status                 # État système
python main.py file analyze path      # Analyse fichier
python main.py generate code "desc"   # Génération code
```

### `launch.bat` - Script Windows
```batch
# Options interface
# Setup environnement
# S'arrête hors de Python 3.11 à 3.14 (message et version à installer)
# Récupération erreurs
```

### `launch.sh` - Script macOS / Linux
```bash
# Équivalent POSIX de launch.bat (même menu)
# Sous Linux, signale l'absence de GTK ou de Qt (fenêtre) : repli sur le navigateur
# S'arrête hors de Python 3.11 à 3.14, comme launch.bat
# Bloque Python 3.13+ sur Mac Intel (torch x86_64 plafonne à 2.2.2)
```

## ⚡ Performances et Caractéristiques

### Temps Réponse Typiques
```
Greeting response:        < 100ms
Simple conversation:      500ms - 2s
Météo Open-Meteo:         ~0,5s (API externe)
Code generation:          2-5s (web search inclus)
Document processing:      Variable (50MB PDF ≈ 10-20s)
Internet search:          2-5s (moteur + 4 pages)
Vector search (10M tokens): <20ms (ChromaDB HNSW)
```

### Utilisation Mémoire
```
Base AI engine:           ~500MB RAM
VectorMemory + models:    ~800MB (sentence-transformers)
Per document (chunked):   ~10MB par 1M tokens
ChromaDB persistent:      ~200MB disque (+ usage)
Conversation memory:      ~50KB par 1000 messages
Total typique:            1.3GB - 2.5GB RAM
```

### Token Efficiency
```
Tokenization précision:   tiktoken cl100k_base (compatible Llama 3) vs 70% (approximation mots)
Context window standard:  32768 tokens
Context ultra mode:       10,485,760 tokens (10M)
Chunk size VectorMemory:  256 tokens (meilleur rappel qu'à 512 avec Granite)
Chunk overlap:            32 tokens (~12%, contexte préservé)
Embedding dimensions:     384 (Granite 107M multilingue)
Search speed:             <20ms pour 10M tokens
```

## 🔒 Sécurité

### Points Forts
```
✅ 100% local (pas de cloud sauf recherche web optionnelle)
✅ Validation fichiers (extension, taille)
✅ Sandboxing génération code (pas d'exécution)
✅ Error handling robuste
```

### Considérations
```
⚠️ Web scraping peut violer certains TOS
⚠️ GitHub token en variable environnement
⚠️ Parsing PDF sources non fiables
⚠️ Pas de sanitization HTML/code input
```

### Texte lu et balises de contrôle

Ollama lit les balises `im_start`, `im_end` ou `tool_response`, écrites entre chevrons dans une page, un document ou le résultat d'un outil, comme les vraies balises du modèle : le texte pouvait fermer son résultat et ouvrir un faux message de l'utilisateur. `utils/control_tokens.py` neutralise ces balises, par du code :

- **texte lu** (recherche web, documents joints et de la Mémoire, `@codebase`, fichiers, serveurs MCP, scripts de skills, outils de la conversation Code) : s'il contient une balise, elle est coupée et chaque ligne du texte est citée avec « | » ;
- **vos messages, les réponses rejouées, les consignes d'un skill et les prompts d'un serveur MCP** : les balises sont seulement coupées, par une espace après le chevron ;
- **la fenêtre et l'historique** gardent le texte d'origine ; un texte sans balise part à l'identique.

Limites :

- un faux message écrit en simple prose, sans balise, n'est pas détecté : seules en protègent les consignes du prompt et, pour supprimer un fichier ou modifier quelque chose par un outil MCP, la demande d'accord ;
- un extrait de la Mémoire ou de `@codebase` est examiné seul : si la balise est dans un autre extrait du même document, il n'est pas cité ;
- une réponse qui recopie un contenu cité garde les « | » ;
- un document ou un code qui décrit ces balises est cité lui aussi. Dans la conversation Code, le modifier est moins sûr : un passage à remplacer recopié avec ses « | » est refusé, et le fichier reste intact.

Un nouvel outil qui rend du texte venu d'ailleurs l'enveloppe dans `quote_marked_text`, avant de le couper.

## 📈 Extensibilité

### Ajouter Nouveau Processeur
```python
# Créer dans processors/
class NewProcessor(BaseProcessor):
    def process(self, file_path: str) -> Dict:
        return {"content": ..., "metadata": ...}

# Enregistrer dans AIEngine.__init__()
self.new_processor = NewProcessor()
```

### Ajouter Nouvel Outil
```python
# Créer dans tools/
def new_tool(input: str) -> str:
    return processed_result

# Enregistrer dans AIEngine
```

### Custom Intent Detection
```python
# Ajouter à LinguisticPatterns._load_patterns()
self.patterns["new_intent"] = [variations_list]

# Handler dans CustomAIModel.respond()
elif intent == "new_intent":
    return self.new_intent_handler()
```

## 📚 Documentation Complémentaire

**Dans `docs/`:**
- `INSTALLATION.md` - Guide installation
- `USAGE.md` - Guide utilisation
- `OPTIMIZATION.md` - Optimisations performance
- `ULTRA_10M_TOKENS.md` - Détails contexte 10M
- `MEMORY.md` - Contrôle de la mémoire (voir/éditer/supprimer faits + vecteurs)
- `PROMPT_LIBRARY.md` - Bibliothèque de prompts et commandes `/`
- `SKILLS.md` - Skills (SKILL.md) : panneau, import/export, chat et conversation Code
- `CONVERSATION_SEARCH.md` - Recherche sémantique globale cross-conversations
- `INTERNET_SEARCH.md` - Fonctionnalités recherche
- `ARTIFACTS_PREVIEW.md` - Panneau « Artifacts » (aperçu live HTML/CSS/SVG + documents)
- `DOCUMENT_GENERATION.md` - Génération et modification de documents bureautiques
- `FAQ.md` - Questions fréquentes
- `CHANGELOG.md` - Historique versions

---

**Architecture**: Modulaire, extensible, 100% locale
**Capacité contexte**: 10,485,760 tokens avec recherche sémantique
**Interfaces**: fenêtre desktop (React + TypeScript, pywebview), CLI, Mobile PWA (Relay), Extension VS Code (TypeScript, Marketplace)
