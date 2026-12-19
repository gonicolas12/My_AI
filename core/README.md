## Dossier core/

Ce dossier contient les composants centraux (backend) de l'assistant IA local. Les modules sont conçus pour fonctionner en mode local (sans dépendance obligatoire à des services externes) et exposent souvent une interface CLI via une fonction `main()`.

Contenu principal
-----------------

### Orchestration & Moteur IA

- `ai_engine.py` — Moteur principal. Orchestration de tous les composants (mémoire de conversation, processeurs de fichiers, générateurs, gestion des requêtes, routage vers recherche web ou génération de code). Expose `process_text`, `process_message`, `process_query_stream` et plusieurs helpers privés. Délègue le tool-calling à `ChatOrchestrator`.
- `chat_orchestrator.py` — `ChatOrchestrator` : boucle agentique avancée pour la page Chat, appelée par `AIEngine.process_query_stream()`. Implémente trois design patterns :
  - **ReAct** (Reasoning + Acting) : boucle `Réfléchis → Agis → Observe` à chaque tour.
  - **Plan & Execute** : génération d'un plan structuré en étapes pour les requêtes > 55 caractères.
  - **Scratchpad persistant** : état interne (objectif, plan, étape, faits collectés, tours restants) injecté dans le system prompt sous forme de bloc XML.
  - Sécurités intégrées : limite de tours (`MAX_TOURS = 15`), `LoopDetector` (boucle immédiate + boucle élargie), élagage sélectif du contexte (`MAX_HISTORY_MESSAGES = 40`), validation des arguments outils, synthèse forcée après `MAX_TOOL_USES = 5`, début de synthèse validé avant affichage (`SYNTHESIS_HEAD_CHARS = 160`), budget de synthèse réflexion comprise (`SYNTHESIS_NUM_PREDICT = 4096`) ; une synthèse vide est refaite sans réflexion.
  - **Synthèse** : son prompt remplace celui de la boucle mais repart du SYSTEM du Modelfile (`with_modelfile`, sans la section « ## Outils »), puis reprend `answer_context` (faits mémorisés, dossier projet) transmis par `run()`.
- `modelfile.py` — Lit le bloc SYSTEM du `Modelfile` (identité, format, règles de My_AI). `with_modelfile(consignes, tools=True)` construit le prompt système d'une réponse : le Modelfile d'abord, puis les consignes de l'appel ; `tools=False` retire la section « ## Outils » quand l'appel n'offre aucun outil, et `drop_tools_section()` fait de même sur un prompt déjà construit.
- `agent_orchestrator.py` — `AgentOrchestrator` : coordonne les agents IA spécialisés (page Agents). Gère la création à la demande des agents (`get_or_create_agent`), l'historique des tâches et l'exécution de workflows multi-agents. **Distinct** de `ChatOrchestrator` (usage exclusif page Agents).
- `file_intent.py` — « génère/crée un fichier… » : fichier de code ou document. Un fichier dans un format de document (« un fichier PDF », « rapport.docx », « au format Excel ») part vers la génération de documents ; « calcul.py » ou « un fichier python » restent du code. Utilisé par `chat_service.py` et `ai_engine.py`.
- `agentic_executor.py` — Boucle agentique de la conversation Code (extension VS Code, page Code de la fenêtre, vue Code du téléphone, par `relay/code_hub.py`) : le modèle lit, modifie et crée des fichiers, lance des commandes et cherche dans le workspace, avec des outils qui s'exécutent dans l'extension ; ceux de la mémoire (`search_memory`) et des skills s'exécutent sur le PC. Sans effet sur le chat.
- `directory_listing.py` — Outil `list_directory` : le contenu d'un dossier avec les tailles et les dates de création et de modification, le plus récent d'abord, filtré par période (`period`) au besoin.
- `platform_paths.py` — Exemples de chemins absolus selon le système (Windows, macOS, Linux), pour les descriptions d'outils et les prompts.

### Connecteurs MCP

- `mcp_client.py` — Client MCP (Model Context Protocol). Expose les outils locaux au format MCP et connecte les serveurs externes, locaux (`stdio`) ou distants (Streamable HTTP, SSE) avec un jeton ou une connexion OAuth : état de chaque serveur, menu MCP à chaud, accord avant un outil qui peut modifier quelque chose, prompts et ressources. Utilisé par `AIEngine` pour étendre les capacités d'Ollama.
- `mcp_servers.py` — Serveurs MCP du chat : les exemples de `config.yaml`, puis les choix du menu dans `data/mcp_servers.json`, ignoré par git (clés et jetons compris).
- `mcp_oauth.py` — Connexion OAuth des serveurs distants : inscription de My_AI, page de connexion dans le navigateur, retour sur `127.0.0.1:33418`, jetons dans `data/mcp_oauth.json`, page de retour aux couleurs de My_AI.
- `mcp_routing.py` — Outils MCP offerts au modèle, message par message : un serveur léger en entier, un gros serveur (Notion) quand le message le nomme ou que la conversation s'en sert, le tout dans un quart du contexte.
- `mcp_identity.py` — Identité de My_AI auprès des services : son nom, sa version, son site et son logo, à la connexion (`clientInfo`) comme à l'inscription OAuth.

### Langue

- `i18n.py` — Langue de l'interface (12 langues) et `tr()` : les textes que le serveur envoie à la fenêtre et à la page mobile (étapes du lancement, notifications, erreurs, outils, agents, tâches planifiées, exports, mentions des documents générés), un catalogue JSON par langue dans `locales/`. Changement à chaud par `set_language()` ; `is_rtl()` pour l'arabe.
- `language_detector.py` — Langue d'un message et consigne de langue des réponses : l'écriture d'abord (kana, idéogrammes, hangul, arabe, cyrillique ; un nom latin comme « OneDrive » n'y change rien), puis, en alphabet latin, les mots-outils de chaque langue et `langdetect` limité aux sept langues latines ; cache LRU. Un message sans indice (« ok ») ou dans une langue hors des 12 prend la langue par défaut des Réglages.
- `image_intent.py` — Demandes d'image dans les 11 autres langues (« generate an image of… ») ; le français reste dans `ai_engine.py`.

### Configuration & Données

- `config.py` — Configuration par défaut (dictionnaires `AI_CONFIG`, `FILE_CONFIG`, `UI_CONFIG`) et la classe `Config` pour charger/sauvegarder `config.yaml`. La clé `llm.local.default_model` est la **source unique** du nom de modèle.
- `shared.py` — Module anti-import-circulaire. Contient le **moteur d'embeddings partagé** (voir `embedding_engine.py`) chargé une seule fois au démarrage (stratégie offline-first puis online) pour éviter de l'instancier plusieurs fois dans les différents modules.
- `embedding_engine.py` — Moteur d'embeddings de la mémoire et du RAG : modèle de `optimization.rag.embedding_model` (Granite Embedding 107M multilingue par défaut, même instance que `passage_embeddings.py`), repli sur `all-MiniLM-L6-v2` tant qu'il manque, `encode()` plus `encode_query()` / `encode_document()`, et nom de la collection ChromaDB de chaque modèle (`collection_name`).
- `reranker.py` — Choix du CrossEncoder de la mémoire (`optimization.rag.reranker_model`) : `mmarco-mMiniLMv2` multilingue avec Granite (version figée, téléchargé une fois en arrière-plan, fichier par fichier), `ms-marco-MiniLM-L-6-v2` avec MiniLM, ou aucun.
- `network.py` — Réseau au lancement : proxys standards et interception TLS d'entreprise (bundle CA personnalisé), sans couper la vérification SSL.
- `web_cache.py` — Cache disque des recherches web, avec durée de vie et nettoyage (`data/web_cache/`).
- `validation.py` — Validation Pydantic de toutes les entrées utilisateur. `UserQueryInput` vérifie longueur, caractères dangereux (injections `eval`, `exec`, `os.system`, etc.) et contexte additionnel. `ToolArgumentsInput` valide les arguments des appels d'outils.

### Mémoire

- `knowledge_base_manager.py` — Faits retenus et éditables (noms, décisions, préférences, procédures), dans `data/knowledge_base/facts.db`. Chaque fait a une portée (chat, code, projet) : la conversation de cette portée le reçoit dans son prompt, les autres le trouvent avec l'outil `search_memory`. Lit les demandes de mémoire en français et en anglais.
- `memory_languages.py` — Demandes de mémoire (retenir, oublier) dans les dix autres langues de My_AI.
- `chat_memory.py` — Mémoire dans le chat (fenêtre et téléphone) : ce qu'un message demande de retenir, de remplacer ou d'oublier, ou ce qu'il dit de durable, que la réponse confirme.
- `code_memory.py` — Mémoire de la conversation Code : les faits du code et du projet ouvert vont dans le prompt système, ceux du chat restent à la demande.
- `memory_store.py` — Accès unifié à la mémoire (lire, modifier, supprimer) : les faits et la mémoire vectorielle ChromaDB (documents et conversations).
- `memory_documents.py` — Documents de l'onglet Documents pour le modèle : lequel lire selon la demande, sans confondre deux fichiers du même nom.
- `document_memory.py` — Lecture d'un fichier ajouté à l'onglet Documents, par les mêmes processeurs qu'une pièce jointe ; une image est décrite par le modèle de vision.
- `document_passages.py` — Passages d'un long document les plus proches de la question (BM25 insensible aux accents), quand le document ne tient pas dans le prompt.

### Gestion du Contexte & Conversation

- `conversation.py` — `ConversationManager` : historique des échanges, sessions, sérialisation, et formatage du contexte pour les LLM.
- `session_manager.py` — Workspaces (`data/workspaces/`) : la conversation, les documents, les agents et les réglages d'une session, sauvegardés sous un nom ; dossiers où les ranger.
- `conversation_search.py` — Recherche globale dans toutes les conversations sauvegardées, sémantique, sur l'index ChromaDB « conversations » mis à jour au fil de l'eau.
- `conversation_exporter.py` — Export d'une conversation en Markdown, HTML ou PDF (`outputs/exports/`).
- `command_history.py` — Historique des requêtes (`data/command_history.db`) : suivi, recherche et rejeu ; section « Mes requêtes » de la barre latérale.
- `folder_indexer.py` — Dossier entier (code ou documents) rattaché à un workspace et indexé au fil de ses changements : l'IA le garde sous la main pour toutes les questions du workspace.
- `prompt_library.py` — Bibliothèque de prompts réutilisables et de commandes `/`, avec leurs champs `{nom}` (`data/prompt_templates.json`).
- `skills.py` — Skills : savoir-faire au format ouvert SKILL.md des Agent Skills, un dossier par skill dans `data/skills/` ; création, modification, fichiers joints ou retirés (documents lus), activation, suppression, import (`.md`, `.zip`, `.skill`, dossiers ; conflits de noms) et export (`.zip`, `.skill`, SKILL.md seul).
- `skill_tools.py` — Outils skills du modèle (`use_skill`, `create_skill`, `update_skill`, `delete_skill`, `run_skill_script`), pour le chat et la conversation Code : quand les offrir, liste des skills activés, instructions et fichiers d'un skill nommé dans le message, recherche dans un fichier, fichiers joints rangés dans le skill, commande `/nom-du-skill`, accord avant une modification (avec ce qu'elle change), une suppression ou le lancement d'un script.
- `skill_scripts.py` — Scripts des skills : lancés (après l'accord de l'utilisateur) dans le dossier de travail du skill, `outputs/skills/<nom>/`, avec l'interpréteur de leur extension, un délai maximal, la sortie rendue au modèle et les fichiers produits listés. Empreinte SHA-256 de chaque fichier du skill, comparée à la dernière validation (`review`) : l'accord montre le code à lire ou ce qui a changé, et rien ne tourne qui ne soit exactement ce qui a été validé.

### Tâches planifiées

- `scheduler.py` — Exécution récurrente d'un agent, d'un workflow ou d'un débat (« chaque matin à 8 h », « tous les lundis »…), tâches définies dans `data/scheduled_tasks.json`.
- `scheduler_runner.py` — Un passage du scheduler, lancé par le Planificateur de tâches Windows pour les tâches dues quand l'appli est fermée ; il ne fait rien quand l'appli tient le verrou `data/scheduler.lock`.

### Apprentissage & RLHF

- `rlhf_manager.py` — `RLHFManager` : collecte automatique du feedback utilisateur (scores 0-5), détection de patterns succès/échec, statistiques de satisfaction, export des données d'entraînement JSONL. Singleton partagé via `get_rlhf_manager()`.
- `training_manager.py` — `TrainingManager` : gestion de l'entraînement et du fine-tuning de modèles locaux avec monitoring en temps réel (checkpoints, métriques, export).

### Monitoring & Évaluation

- `compression_monitor.py` — `CompressionMonitor` : analyse l'efficacité du chunking et de la compression en temps réel. Calcule les ratios de compression par type de contenu, maintient un historique et génère des rapports.

### Pipeline d'entraînement (réservé à un usage futur)

Ces modules sont présents dans le dossier mais **ne sont pas encore câblés** dans le flux applicatif. Ils sont conservés pour un futur pipeline d'entraînement local complet.

- `training_pipeline.py` — Pipeline d'entraînement/fine-tuning local (chargement dataset, boucles d'entraînement, checkpoints, sauvegarde).
- `data_preprocessing.py` — Fonctions de nettoyage et pipeline de prétraitement pour datasets (`clean_text`, `load_dataset`, `preprocess_dataset`) pour JSONL et CSV.
- `evaluation.py` — Outils et CLI pour évaluer un modèle local sur un jeu de tests (exact match, precision, recall, F1).
- `error_analysis.py` — Scripts utilitaires pour analyser erreurs, générer rapports d'évaluation et produire un JSON de rapport.
- `optimization.py` — Outils CLI pour optimiser des modèles locaux (quantization, pruning, etc.) et loader générique de modèles.

### API REST (réservé à un usage futur)

- `api_server.py` — Serveur FastAPI local exposant l'IA via HTTP/REST. Présent mais **pas encore lancé** par l'application.

### Infrastructure

- `__init__.py` — Initialisation du package `core`.

Exécution / exemples rapides
---------------------------

La plupart des fichiers exposent une interface CLI via `if __name__ == '__main__': main()`.
Exemples (depuis la racine du projet) :

```powershell
# Prétraitement
python .\core\data_preprocessing.py --input data/train.jsonl --output data/train_clean.jsonl

# Entraînement
python .\core\training_pipeline.py --model models/my_model.py --trainset data/train_clean.jsonl --epochs 3

# Évaluation
python .\core\evaluation.py --model models/my_model.py --testset data/test.jsonl --save_metrics outputs/metrics.json
```

Dépendances
-----------

Certains modules utilisent des bibliothèques externes (ex: `yaml` dans `config.py`, `pydantic` dans `validation.py`). Installez les dépendances du projet :

```powershell
pip install -r requirements.txt
```

Notes et bonnes pratiques
------------------------

- **Point d'entrée principal** : `AIEngine` orchestre tous les modules. Tout tool-calling passe par `ChatOrchestrator` (page Chat) ou `AgentOrchestrator` (page Agents) — ces deux orchestrateurs sont **indépendants** et ne se partagent pas.
- **Modèle partagé** : `shared.py` expose le moteur d'embeddings (Granite multilingue, repli MiniLM) via `get_shared_embedding_model()` pour éviter de le charger plusieurs fois (important pour les performances de démarrage).
- **Source unique du modèle LLM** : Seul `config.yaml` (clé `llm.local.default_model`) définit le modèle Ollama. Ne pas le dupliquer dans d'autres fichiers.
- **Identité du Modelfile** : Ollama n'applique le SYSTEM du modèle `my_ai` que si la requête ne contient aucun message « system ». Tout prompt système d'une réponse affichée à l'utilisateur doit donc passer par `with_modelfile()` (`modelfile.py`) : sinon il remplace l'identité et le format de My_AI.
- **Sécurité des entrées** : utiliser `validation.py` (Pydantic) pour valider toutes les entrées utilisateur et les arguments d'outils avant de les transmettre au LLM.
- Le dossier `outputs/` est utilisé par défaut pour sauvegarder les résultats (voir `config.py` pour les chemins configurables).
- Le code privilégie le fonctionnement 100% local (mode `local_mode` dans `config.py`).

Besoin d'une mise à jour ?
-------------------------
Si vous ajoutez ou modifiez des modules dans `core/`, mettez à jour ce README pour garder la documentation synchronisée.
