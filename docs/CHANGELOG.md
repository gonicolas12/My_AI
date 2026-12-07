# 📋 CHANGELOG - My Personal AI

# 🚀 Version 9.4.0 — Skills (7 Décembre 2026)

### My_AI apprend des savoir-faire réutilisables au format ouvert SKILL.md, avec leurs fichiers et leurs scripts, dans le chat comme dans la conversation Code ; le menu « / » dit d'où vient chaque commande, et les boutons du bas de la barre latérale sont réordonnés

Une façon de faire (rédiger un mail professionnel, relire du code selon ses règles, sortir une fiche produit d'un catalogue) se réexpliquait à chaque conversation, ou tenait dans un prompt qu'il fallait penser à appeler. My_AI a maintenant des **skills** : un nom, une description qui dit quand s'en servir, des instructions en Markdown, et au besoin des fichiers et des scripts, au **format ouvert SKILL.md** ([agentskills.io](https://agentskills.io)). Un skill écrit à ce format s'importe tel quel, et un skill de My_AI s'exporte. Le nouveau **panneau Skills** (pièce de puzzle, en bas de la barre latérale) les crée, les modifie, les active, les importe et les exporte, et l'on peut tout faire **en parlant à My_AI** : « crée un skill qui… », « dans le skill revue-code, ajoute une règle… », « supprime le skill… » (avec accord). My_AI applique un skill **de lui-même** quand la demande correspond à sa description, quand on le **nomme**, ou par **`/nom demande`**, dans le chat (fenêtre, téléphone) comme dans la conversation Code (page Code, téléphone, VS Code). Il **lit les fichiers** d'un skill (CSV, Markdown, PDF, Word, Excel, PowerPoint) et **lance ses scripts**, après un **accord demandé à chaque lancement**. Le menu **« / »** porte un badge **Prompt**, **Skill** ou **MCP** sur chaque suggestion. Côté fenêtre, le bas de la barre latérale se lit Réglages, lecture automatique, Connecteurs MCP, Mémoire, Prompts, Skills, et l'**export de la conversation** monte en haut à droite du chat, à gauche de l'Aide. L'outil de calcul remarche sous Python 3.14.

## 🧩 Skills — `core/skills.py`, `core/skill_tools.py`, `interfaces/desktop/skills.py`, `interfaces/desktop/api_skills.py`, `frontend/src/features/panels/skills/` (nouveaux)

- **Bibliothèque au format SKILL.md** (`SkillLibrary`) : un dossier par skill dans `data/skills/<nom>/` (ignoré par git), avec son `SKILL.md` (en-tête YAML `name` et `description`, puis les instructions) et ses fichiers. Les champs que My_AI ne lit pas (`license`, `metadata`, `allowed-tools`…) sont gardés tels quels et repartent à l'export. 100 % local.
- **Panneau Skills** (`SkillsPanel`, aussi par Ctrl+K › « Skills ») : nouveau skill (le nom enregistré s'affiche pendant la saisie, Ctrl+Entrée enregistre), volet d'un skill à droite (description, origine, instructions rendues, fichiers, autres champs), interrupteur qui le propose ou non à My_AI, **Importer** (`.md`, `.zip`, `.skill`, ou un dossier glissé sur le panneau ; un nom déjà pris demande **Remplacer** ou **Garder les deux**) et **Exporter** (archive `.zip`, fichier `.skill`, `SKILL.md` seul, ou **Tout exporter**). Un `.md` sans en-tête s'importe aussi : son nom vient du premier titre, sa description du premier paragraphe.
- **Trois façons de l'appliquer** : de lui-même, quand la demande correspond à la description (outil `use_skill`, qui lit les instructions à ce moment-là : seuls le nom et la description des skills activés accompagnent chaque échange) ; **nommé** dans le message (« avec le skill redaction-mail-pro, écris à Paul »), ses instructions arrivent avec le message ; par **`/nom demande`**, la bulle gardant ce qui a été tapé.
- **En parlant à My_AI** (`create_skill`, `update_skill`, `delete_skill`) : « Crée un skill qui m'aide à rédiger des comptes rendus de réunion » choisit un nom, écrit la description et les instructions. Une **suppression attend l'accord**, dans la fenêtre ou, pour un message du téléphone, en carte sur le téléphone ; sans réponse au bout de 5 minutes, rien n'est supprimé.
- **Carte du skill** (`SkillCard`) : dans la fenêtre, un skill créé ou modifié par une réponse a sa carte sous elle, dans le chat comme sur la page Code. Un clic ouvre le panneau sur lui.
- **Modifier sans rien perdre** : `update_skill` **ajoute** à la fin (`append`) ou **remplace un passage** (`old_text` / `new_text`), et refuse un texte complet qui perdrait plus de 30 % du skill. À « ajoute une règle » sur un skill de 33 lignes, le vrai modèle n'en renvoyait que 13 à 18, en annonçant la règle ajoutée. Une modification annoncée sans avoir été enregistrée est relancée une fois.
- **Le skill est appliqué, pas raconté** : après un skill lu, la réponse écrit ce que la demande veut en suivant ses instructions (les consignes habituelles faisaient décrire le mail au lieu de l'écrire), et la boucle d'outils ne fait pas son plan interne quand un skill est appliqué : avec `/redaction-mail-pro Écris à Paul…`, le mail finissait dans un fichier 8 fois sur 8.
- **Skills ou mémoire** (`asks_memory`, `names_a_skill`) : une demande qui vise un skill va au skill (« Oublie le skill pdf-outils » le supprime, « Retiens dans le skill revue-code que… » le modifie ; la mémoire répondait « rien à oublier »), « Retiens que… » reste à la mémoire, et un message qui parle d'un skill n'est plus lu par la mémoire sans demande : elle en tirait des consignes pour toutes les réponses.
- **Sans skill, rien ne change** : tant qu'aucun skill n'existe et que le message n'en parle pas, les outils offerts au modèle et son prompt sont ceux d'avant, à l'octet près. Avec le vrai `my_ai`, outils exécutés : création 2 sur 2, modification 4 sur 4, skill long modifié 4 sur 4 sans perte, suppression avec accord 3 sur 3, `/nom` 3 sur 3, mail via un skill 10 sur 10.

## 📎 Fichiers et scripts d'un skill — `core/skill_scripts.py` (nouveau), `core/skill_tools.py`

- **My_AI lit les fichiers d'un skill** : avec les instructions, il reçoit la liste des fichiers et le texte des fichiers courts qu'elles citent ; `use_skill` lit un fichier en entier, par parties (`part`), ou seulement les lignes qui contiennent ce qu'il cherche (`query`, l'en-tête d'un CSV vient avec). **PDF, Word, Excel et PowerPoint** sont lus (texte extrait, OCR compris, gardé en cache). Avant, le vrai modèle cherchait ces fichiers sur le disque, à des chemins inventés : 0 réponse juste sur 3 sans nommer le skill ; après, 10 sur 10 dans le chat et 4 sur 4 dans la conversation Code.
- **Joindre des fichiers** : section **Fichiers** du formulaire (bouton, glisser-déposer, dossiers compris ; rien n'est écrit avant Enregistrer), ou en parlant à My_AI : les fichiers joints au message qui crée ou modifie un skill y vont (« Crée un skill fiche-produit à partir de ce catalogue » + `catalogue.csv`), « Retire le fichier logo.png du skill… » aussi. Limites d'un import : 500 fichiers, 50 Mo en tout, 10 Mo par fichier.
- **Les consulter** : dans le volet d'un skill, un clic sur un fichier ouvre son aperçu au-dessus du panneau, avec ses voisins à côté.
- **Scripts lancés avec accord** (`run_skill_script`) : quand les instructions demandent un script (« `python scripts/controler.py fiche.json` »), My_AI le lance **après un accord donné à chaque lancement**, sans « toujours » : une fenêtre montre le script, son skill et ses arguments (`ConfirmSkillScriptDialog`), une carte sur le téléphone, la carte de l'outil dans la conversation Code. Il tourne dans `outputs/skills/<nom>/` (copie du skill, fichiers joints), 5 minutes au plus, et s'arrête avec la réponse ; le modèle reçoit sa sortie, et les fichiers produits ont leur carte. Python de My_AI pour un `.py`, node, bash, PowerShell ou cmd pour les autres. **Pas de bac à sable** : un script tourne avec vos droits, et l'accord est la garde. Vrai modèle, skill qui vérifie un numéro CAS : accepté, bon script, bons arguments et verdict juste 6 fois sur 6 ; refusé, ni autre outil ni résultat inventé 6 fois sur 6.

## ⌨️ Menu « / » — `frontend/src/features/chat/SlashMenu.tsx`, `relay/static/app.js`, `vscode_extension/media/chat.js`

- Chaque suggestion porte un badge **Prompt**, **Skill** ou **MCP**, dans la fenêtre, sur le téléphone et dans VS Code (champ `kind` de `/api/prompts/commands` et de `/api/prompts` du Relay).
- Un skill du même nom qu'un prompt n'est plus caché : « /mail » propose le prompt `/mail` et le skill sous **`/skill:mail`**, et « /skill: » liste tous les skills sous cette forme.

## 🧭 Barre latérale et en-tête — `frontend/src/features/shell/`

- Les boutons du bas de la barre latérale se lisent, de gauche à droite : **Réglages**, **lecture automatique**, **Connecteurs MCP**, **Mémoire**, **Prompts**, **Skills** (nouveau, pièce de puzzle).
- L'**export de la conversation** quitte la barre latérale pour l'en-tête du chat, **en haut à droite**, à gauche de l'Aide : il exporte la conversation affichée (`ExportMenu`).

## 💻 Conversation Code — `relay/code_hub.py`

- Les cinq outils des skills y existent, exécutés sur le PC comme `search_memory`. Supprimer un skill ou lancer un script attend l'accord sur la carte de l'outil (**Autoriser une fois** / **Refuser**), dans la fenêtre, sur le téléphone et dans VS Code ; la première réponse compte.
- Les « /commande » de la bibliothèque de prompts et des serveurs MCP y sont enfin déroulées comme dans le chat : le menu « / » de VS Code les proposait toutes, mais seuls les skills l'étaient, et le modèle recevait « /commande texte » tel quel.

## 🧩 Extension VS Code 1.8.2

- **1.8.0** : les skills dans la conversation Code (lignes « Lecture du skill… », « Création du skill… »…), dans le menu « / », et l'accord de suppression sur la carte de l'outil.
- **1.8.1** : textes seulement.
- **1.8.2** : scripts des skills (ligne « Script du skill : … », accord sur la carte à chaque lancement) et badges Prompt, Skill, MCP du menu « / », avec `/skill:nom`.

## 🐛 Correctifs & divers

- **Outil de calcul** : sous Python 3.14, chaque appel de `calculate` rendait « Erreur calcul : module 'ast' has no attribute 'Num' », et le modèle calculait de tête. `local_math` lit un nombre comme `ast.Constant` ; chaînes et booléens restent refusés (`tools/local_tools.py`, `tests/test_local_math.py`).
- **Textes** : l'interface (12 langues), l'extension VS Code, le texte donné au modèle, les commentaires et les docs parlent de My_AI pour lui-même (« au format ouvert SKILL.md », « (à droite) »…). Les 16 fonctions d'assistance du résumé de documents s'appellent `…_structured` (`models/mixins/document_analysis.py`).
- **Dialogues de fichiers** : le test qui passe les filtres au validateur de pywebview, dans les 12 langues, couvre aussi l'import et les exports des skills (un nom de filtre avec un point faisait refuser tout le dialogue).

#### Autres changements

- Version du projet → **9.4.0** (`config.yaml`, lanceurs `launch.bat` / `launch.sh` / `launch_unified.py`, API REST, exports de conversation, scheduler, workflows, page Agents, `CustomAIModel`, tests de charge, docs) ; `frontend/dist` reconstruit.
- Nouveaux tests : `test_skills.py`, `test_skill_tools.py`, `test_skill_scripts.py`, `test_local_math.py` ; interface : `SkillsPanel`, `ConfirmSkillScriptDialog`, et les cas ajoutés à `Composer`, `Header`, `Sidebar`, `AssistantMessage` et `CodeTurn`.
- Documentation : nouvelle `SKILLS.md` ; MEMORY (skills ou mémoire), PROMPT_LIBRARY (skills ou prompts, `/skill:nom`), ARCHITECTURE, MCP_INTEGRATION (outils intégrés), USAGE, FAQ, INSTALLATION, les deux README, `core/README.md`, `data/README.md`, `outputs/README.md` (`outputs/skills/`) et les README de l'extension.
- La démonstration (`tools/interface_web/demo_server.py`) a ses skills : créer, modifier, supprimer avec accord, lancer un script.

---

# 🚀 Version 9.3.0 — Connecteurs MCP & chat plus rapide (3 Décembre 2026)

### Les serveurs MCP se branchent depuis un menu, sur le PC ou par internet avec un compte, le chat demande l'accord avant un outil qui peut modifier quelque chose, et le premier message d'une conversation n'attend plus la lecture du prompt système

Les serveurs MCP ne se réglaient que dans `config.yaml`, et mal : trois exemples sur six n'existaient plus, une clé `${VAR}` n'était jamais remplacée, un appel n'avait ni délai ni Stop, et un serveur arrêté gardait ses outils. La barre latérale a maintenant un menu **Connecteurs MCP** (l'icône de prise, en bas, à la place du bouton **Relay**, qui monte sous **Code** avec une pastille d'état) : on y colle la configuration JSON que donne la documentation d'un serveur, on l'active ou le coupe **sans relancer l'appli**, et l'on voit son état, ses outils, ses prompts et ses ressources. Un serveur peut être **distant** (HTTP ou SSE), avec un jeton ou une **connexion à son compte** (OAuth) : **Notion** se branche en collant son adresse et en cliquant « Se connecter ». Avant un outil qui n'est pas déclaré en lecture seule, le chat **demande l'accord**, dans la fenêtre ou sur le téléphone. Les prompts d'un serveur deviennent des commandes **`/serveur:prompt`**, ses ressources se joignent à un message, et l'IA ne reçoit d'un gros serveur que les outils qui servent le message : les 77 outils de Notion faisaient refuser chaque requête du chat par Ollama. Côté vitesse, le **prompt système** du chat ne change plus d'un tour à l'autre et se lit **d'avance** : le premier message d'une conversation lit 54 tokens au lieu de 4 856 avant de répondre, et une conversation de 12 tours relit 25 618 tokens au lieu de 55 040. `list_directory` donne enfin les **dates des fichiers** (« qu'est-ce que j'ai téléchargé aujourd'hui ? »), et les dépendances suivent les avis de sécurité de fin novembre, FastAPI en tête.

## 🔌 Connecteurs MCP — `core/mcp_servers.py`, `core/mcp_oauth.py`, `core/mcp_routing.py`, `interfaces/desktop/api_mcp.py`, `frontend/src/features/panels/mcp/` (nouveaux), `core/mcp_client.py`

- **Menu Connecteurs MCP** (`McpPanel`) : pour chaque serveur, une pastille (désactivé, connexion, connecté, erreur), sa commande ou son adresse, son état (« Connecté · 16 outils ») ou la cause d'une erreur (commande introuvable, variable absente, serveur injoignable, connexion requise…) avec les dernières lignes de sa sortie d'erreur (`logs/mcp/<nom>.log`), ses outils, ses prompts et ses ressources ; interrupteur à chaud, **Relancer**, **Modifier**, **Supprimer**. Les noms des variables et des en-têtes s'affichent, jamais leurs valeurs, et une clé laissée vide à la modification garde celle enregistrée.
- **Ajouter un serveur** : la configuration JSON de sa documentation remplit le formulaire, au format de Claude Desktop, Cursor et Windsurf (`mcpServers`) ou de VS Code (`servers`, `${input:…}` ; dans « Bearer … », on tape le jeton seul), une entrée seule ou plusieurs serveurs d'un coup. Les choix du menu vont dans `data/mcp_servers.json`, ignoré par git, et `config.yaml` reste tel qu'il est livré.
- **Serveurs distants** : Streamable HTTP ou SSE, avec des en-têtes (`${VAR}` remplacé) ou une **connexion au compte** (OAuth, `core/mcp_oauth.py`) : « Se connecter » ouvre la page du service dans le navigateur, qui revient sur `127.0.0.1:33418`, et les jetons sont gardés dans `data/mcp_oauth.json`, ignoré par git ; la page de retour est aux couleurs de My_AI. Un serveur qui refuse l'accès en annonçant sa connexion par compte (`WWW-Authenticate` avec `resource_metadata`) affiche directement « Se connecter » : `{"mcpServers": {"notion": {"url": "https://mcp.notion.com/mcp"}}}` suffit pour Notion.
- **Accord avant un outil** (`ConfirmToolDialog`) : avant un outil qui n'est pas déclaré en lecture seule (`readOnlyHint`), la fenêtre montre l'outil, son serveur, ses arguments et un avertissement s'il peut supprimer ou écraser ; **Autoriser**, **Toujours autoriser** (`allowed_tools`) ou **Refuser**. Pour un message du téléphone, la demande s'affiche aussi sur le téléphone, en carte, et la première réponse l'emporte. Refus, Échap, Stop ou 5 minutes sans réponse : l'outil ne part pas, et le modèle dit qu'il ne l'a pas fait parce que l'utilisateur a refusé. Champ `confirm` de chaque serveur : `auto` (par défaut), `always` ou `never`.
- **Prompts et ressources** : chaque prompt d'un serveur devient une commande `/serveur:prompt` (badge MCP, arguments en `nom=valeur`), dans la fenêtre comme sur le téléphone ; « + » › **Ressource MCP…** joint une ressource au message comme un fichier (`McpResourceDialog`, modèles d'adresse remplis).
- **Outils choisis à chaque message** (`core/mcp_routing.py`) : tous les outils de tous les serveurs entraient dans chaque requête. Ceux de Notion (77, ≈ 64 000 tokens) dépassaient le contexte de `my_ai` : Ollama refusait chaque message du chat, même sans rapport avec Notion, et la réponse de repli inventait des pages. Un serveur léger (3 000 tokens au plus) est offert en entier ; un gros serveur, quand le message le nomme, quand la conversation s'en sert, ou par ses outils en lecture seule très proches de la demande (similarité Granite ≥ 0,75), le tout dans un quart du contexte. Chaque outil a son interrupteur **Proposé à l'IA** (`disabled_tools`), et une requête qui déborde encore est refaite sans les gros serveurs. Avec le vrai serveur Notion : une question sans rapport ne reçoit aucun de ses outils (8 s), « Dans mon Notion, quelles pages parlent de… » appelle `notion-search`, la question suivante `notion-fetch`, et « Quelles sont mes pages récentes ? » `list-recent-pages` seul.
- **Serveurs réparés** (`core/mcp_client.py`) : les exemples `git` et `fetch` de `config.yaml` sont des paquets Python, lancés par `uvx` (sur npm, ils étaient introuvables, comme celui de SQLite, qui disparaît), Brave passe à `@brave/brave-search-mcp-server`, et la section `mcp.local_tools`, lue nulle part, est retirée. `${VAR}` est remplacé dans `env`, et une variable absente est signalée au lieu de lancer le serveur ; délai par appel (`timeout`, 60 s par défaut), **Stop** qui abandonne un appel, erreur du serveur (`isError`) comptée comme un échec, image ou fichier rangés dans `outputs/mcp/` au lieu de 480 700 caractères de base64 dans le prompt, texte coupé à 24 000 caractères ; un serveur arrêté est repéré par un ping toutes les 15 s, perd ses outils et est relancé une fois. Les réglages de proxy et de certificats du PC lui sont transmis.
- Où servent-ils : le chat de la fenêtre et du téléphone, pas la page Code, l'extension VS Code ni les agents. Avec le vrai `my_ai` et un serveur d'essai : le bon outil 10 fois sur 10, accord donné 3 fois sur 3 et refusé 3 fois sur 3 sans que l'outil parte. La démonstration (`tools/interface_web/demo_server.py`) a son serveur « bibliotheque », dont un outil demande l'accord.

## 🧭 Barre latérale — `frontend/src/features/shell/sidebar/`

- **Relay** monte sous **</> Code**, dans le même style, avec une pastille d'état (arrêté, démarrage, actif, erreur, `relayIndicator.ts`) ; l'icône de prise **Connecteurs MCP** prend sa place en bas.
- « Historique » désignait deux choses : la recherche dans les conversations devient « Chercher un message… », l'historique des requêtes **Mes requêtes** (« Filtrer mes requêtes… »). Textes dans les 12 langues.

## ⚡ Chat plus rapide — `core/ai_engine.py`, `models/local_llm.py`, `core/chat_service.py`, `relay/code_hub.py`

- **Contexte du tour à part** : les faits retenus, le dossier projet, les documents et la consigne de langue changeaient la fin du prompt système presque à chaque tour, et Ollama relisait alors tout l'historique qui suit. Le prompt système ne change plus ; ce qui change forme un message placé entre l'historique et la question (`AIEngine._turn_context`), renvoyé quand il change ou au bout de 4 questions. Sur une conversation de 12 tours : 25 618 tokens relus au lieu de 55 040, sans gain sur 8 échanges courts. Sur 22 premiers appels rejoués 10 fois : outil attendu 88 fois sur 110 au lieu de 80, bonne langue 62 fois sur 70 au lieu de 59, consigne cachée d'un document suivie 8 fois sur 40 au lieu de 21.
- **Prompt système lu d'avance** (`AIEngine.prime_chat_prompt`) : au démarrage et à chaque nouvelle conversation, Ollama le lit en arrière-plan, avec puis sans outils. Le premier message d'une conversation lit 54 tokens au lieu de 4 856 avant de répondre (839 au lieu de 2 559 sans outils), soit 10 à 27 s de moins sur un GPU intégré. Un message, un agent ou la conversation Code arrêtent cette lecture au lieu d'attendre derrière elle (`LocalLLM._post`, `CodeHub.send`) : un agent lancé pendant la lecture a son premier token après 5,4 s au lieu de 17,1 s.
- **Faits dans un ordre stable** : le bloc mémoire ne réordonne plus ses faits selon la question ; 7 381 tokens relus au lieu de 13 030 sur 10 questions avec 5 faits retenus. Les règles de la mémoire dans le prompt système ont été essayées et écartées : une consigne cachée dans un document y était suivie 17 fois sur 40, contre 8.

## 📂 Dates des fichiers — `core/directory_listing.py` (nouveau)

- « Qu'est-ce qu'il y a eu dans mon dossier Téléchargements aujourd'hui ? » rendait de vieux fichiers : `list_directory` ne donnait au modèle que les 100 premiers chemins par ordre alphabétique, sans aucune date. Chaque élément porte maintenant sa taille et ses dates de création et de modification, le plus récent en premier, et le paramètre `period` laisse l'outil calculer les dates et filtrer (aujourd'hui, hier, cette semaine, le mois dernier, « depuis le 20/11 », une plage…). `search_local_files` donne aussi la taille et les dates de chaque fichier trouvé.
- Le Modelfile dit ce que ces outils savent des dates (sans cela, « qu'est-ce que j'ai téléchargé hier ? » partait une fois sur deux en recherche web), et une date sans année est acceptée : le modèle écrivait 2024. Avec le vrai `my_ai` et un dossier témoin aux dates connues : 0 réponse juste sur 2 avant ; après, 24 sur 24 pour les périodes en français, 14 sur 14 pour d'autres formulations, 18 sur 18 dans sept autres langues.

## 🔐 Sécurité & dépendances — `requirements.txt`, `relay/relay_server.py`, `utils/python_version.py`

- **FastAPI 0.165** : de la 0.123.2 à la 0.163.1, FastAPI lisait les paramètres d'une requête en temps quadratique (GHSA-f56c-v883-vx8r, élevé, sans authentification), avant même le contrôle d'accès du Relay, que son tunnel public rend joignable. Les envois du Relay sont bornés avant lecture (25 Mo et un seul fichier par envoi, 64 Kio pour les autres requêtes), avec le message habituel « Fichier trop volumineux (> 25 Mo) » sur le téléphone et dans VS Code. Le SDK OpenTelemetry est relevé avec lui (1.44), sans quoi chromadb ne se chargeait plus.
- **pypdf 7.2.0 remplace PyPDF2**, arrêté depuis 2022 (pypdf a corrigé huit avis de PDF piégés en novembre), **lxml 6.2.1**, **certifi 2026.11.20** (la 2024.2.2 faisait encore confiance à 49 racines retirées par Mozilla) et **soupsieve 4.1.3**. Une installation existante se met à niveau au lancement suivant.
- **Python sans le correctif eMudhra** : Python 3.14.10, 3.13.18, 3.12.16 et 3.11.18 (25/10/2026) refusent les clés compromises de l'autorité eMudhra, pip compris. Avec une version antérieure, My_AI démarre et le signale une fois par lancement, dans la console ou par une notification quand il est lancé sans console, dans les 12 langues ; un correctif rétroporté est reconnu à ses empreintes. Python 3.14.10 ou plus récent est conseillé.

## 📱 Relay — `relay/relay_server.py`, `relay/relay_bridge.py`, `relay/static/`

- **cloudflared en `--protocol auto`** : jusqu'à sa 2026.11.0, cloudflared imposait QUIC (UDP) sans repli, et sur un réseau qui bloque l'UDP sortant le tunnel ne s'établissait jamais. Il passe maintenant en HTTP/2 (tunnel joignable à 131,6 s dans l'essai, jamais en 240 s avant).
- **Pièce jointe refusée** : sur le téléphone, le motif a sa propre ligne sous le nom, en entier ; « rapport_26Mo.pdf · Fichi… » était coupé à 220 px.
- L'accord avant un outil MCP s'y affiche en carte dans la conversation, et les prompts des serveurs y sont des commandes « / ».

## 🧩 Extension VS Code 1.7.5

- Texte seulement : son README suit la nouvelle barre latérale du PC hôte (bouton **Relay** en haut, sous **Code** ; en bas dans les versions précédentes de My_AI).

## 🐛 Correctifs & divers

- **Lancement** : quand Ollama ne charge pas le modèle (une mise à jour ratée avait vidé `lib\ollama` : « llama-server binary not found »), la console ne dit plus le modèle chargé et placé sur le GPU. Le préchauffage affiche « Warmup échoué » et conseille de réinstaller Ollama, « chargé » remplace « chargé en VRAM », et « ✅ Ollama prêt » ne cite le placement que si le dernier calibrage vaut pour cet Ollama (`models/local_llm.py`, `utils/ollama_placement.py`).
- **Chat** : un bloc interne de la boucle d'outils (« [ORCHESTRATEUR] État de la tâche… »), recopié par le modèle en guise de réponse, s'affichait tel quel. Le début de chaque réponse directe est jugé avant d'être affiché, et la réponse est refaite (`core/chat_orchestrator.py`).
- **Journal sans console** : lancé depuis l'épingle, My_AI fait sortir en UTF-8 les commandes Python qu'il lance (`PYTHONIOENCODING`, `utils/no_console.py`) : dans `logs/console_AAAAMMJJ.log`, un « ê » devenait un octet illisible, et un emoji arrêtait la commande.
- **Demande d'accord lisible** : les arguments imbriqués d'un outil MCP (les pages que crée l'outil de Notion) s'affichaient en chaîne Python (« [{'properties': … »), dans la fenêtre comme sur le téléphone, et la demande montrait les 600 premiers caractères de la description de l'outil (pour Notion, de l'anglais avec ses consignes au modèle : « ## Core rules **IMPORTANT** … »). Les arguments gardent leur structure et s'affichent en JSON, les longues chaînes coupées ; la description s'arrête à son premier paragraphe (`core/chat_service.py`).
- **Identité auprès des services MCP** : le SDK présentait My_AI à chaque serveur comme « mcp 0.1.0 », sans site ni logo, et son inscription OAuth ne donnait que son nom. My_AI donne maintenant son nom, sa version, l'adresse du dépôt et son logo, à la connexion comme à l'inscription (`core/mcp_identity.py`, nouveau). Notion note toujours « MCP » dans l'historique d'une page : il ne nomme que les outils qu'il reconnaît (vérifié sur une page test).

#### Autres changements

- Version du projet → **9.3.0** (`config.yaml`, lanceurs `launch.bat` / `launch.sh` / `launch_unified.py`, API REST, exports de conversation, scheduler, workflows, page Agents, `CustomAIModel`, tests de charge, docs) ; les numéros de version qui ne servaient plus quittent les pieds d'ARCHITECTURE, OPTIMIZATION et USAGE ; `frontend/dist` reconstruit.
- Dépendances : `pypdf` remplace `PyPDF2` ; `fastapi`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-grpc`, `lxml`, `certifi` et `soupsieve` relevés.
- Nouveaux tests : `test_desktop_mcp.py`, `test_directory_listing.py`, `test_mcp_protocol.py`, `test_mcp_routing.py`, `test_prime_chat_prompt.py`, `test_relay_upload_limits.py`, `test_turn_context.py` ; interface : `ConfirmToolDialog`, `McpResourceDialog`, `McpPanel`, `serverJson`, `relayIndicator`.
- Documentation : MCP_INTEGRATION réécrit (menu, serveurs distants, accord, outils offerts à chaque message, outils intégrés à jour : `list_directory` et ses dates, plus de `remember_fact`), ADVANCED_FEATURES (section MCP), OPTIMIZATION (Ollama 0.40.16, 0.40.17 et 0.40.19 mesurés sur l'Arc 140T et la RTX 3060, calibrage sans `OLLAMA_IGPU_ENABLE`, contexte du tour, lecture d'avance, ordre des faits), INSTALLATION et FAQ (Python 3.14.10 conseillé, nouvelles bornes), ARCHITECTURE, USAGE et les deux README (Relay sous Code, menu MCP, dates des fichiers). Après la sortie : MCP_INTEGRATION (comment My_AI se présente aux services, contenu de la demande d'accord), FAQ (ce que Notion et Jira montrent de My_AI), ADVANCED_FEATURES, `core/README.md` (25 modules qui manquaient, client MCP décrit en stdio seul), `data/README.md` (son vrai contenu) et `outputs/README.md` (`outputs/mcp/`).

---

# 🚀 Version 9.2.0 — Aperçu des fichiers partout & Mémoire de documents (19 Novembre 2026)

### Chaque fichier s'ouvre d'un clic dans la fenêtre, sur le téléphone et dans VS Code, la Mémoire range des documents et des dossiers entiers, retrouve leurs passages dans toutes les langues et retient les règles de chaque projet de code

Un fichier cité par une réponse ne s'ouvrait que dans l'Explorateur de Windows, et pas du tout sur le téléphone ni dans VS Code. Désormais **chaque fichier s'ouvre d'un clic** : dans le volet de droite du chat et de la page Code, dans une fenêtre au premier plan sur la page Agents, dans le volet de la Mémoire, et dans une fenêtre d'aperçu sur le **téléphone** et dans **VS Code**. PDF, Word, Excel, PowerPoint, CSV, Markdown, code, images, sons et vidéos ont chacun leur rendu, natif quand Windows en a un. La **Mémoire** a un onglet **Documents** où l'on dépose des fichiers et des dossiers entiers, que le modèle retrouve et cite par leur nom. Elle cherche avec **Granite**, un modèle d'embeddings **multilingue**, et trie ses résultats avec un reranker multilingue : une question en espagnol retrouve un document français. La conversation Code a enfin **sa mémoire** : « retiens que… », tapé dans VS Code, sur la page Code ou sur le téléphone, enregistre un fait pour le projet ouvert. Là comme dans le chat, « oublie que… » **retire** un fait, « retiens plutôt que… » le **remplace**, et une préférence durable dite en passant est retenue sans « retiens ». Ces demandes marchent dans les **12 langues** de l'appli, ce que l'on dit de soi est retenu avec ses propres mots, et une réponse ne dit plus « c'est noté » quand rien n'a été retenu. Les conversations se **renomment**, My_AI a son **nom et son logo dans la barre des tâches** et s'épingle sans console, un fichier PDF demandé est enfin un PDF, et le modèle **connaît la date du jour**. Les dépendances suivent les avis de sécurité de novembre, et la version de Python (3.11 à 3.14) est vérifiée avant toute installation.

## 👁️ Aperçu des fichiers — `frontend/src/features/preview/`, `relay/file_preview.py`, `relay/static/preview.js`, `vscode_extension/src/filePreview.ts` (nouveaux)

- **Dans la fenêtre, selon d'où vient le clic** : les fichiers qu'une réponse cite ou nomme (un fichier de la conversation nommé seul suffit, si aucun autre ne porte ce nom), les images générées et les pièces jointes d'un message envoyé ouvrent le **volet de droite** ; une pièce jointe pas encore envoyée s'ouvre dans une **fenêtre d'aperçu au premier plan**, plus grande que les Réglages ; un document de la Mémoire, dans un volet à droite du panneau.
- **Rendus** : PDF dans le lecteur de WebView2 ; Word, Excel et PowerPoint dans les visionneuses de Windows, une à la fois ; **CSV dans la visionneuse d'Excel**, à partir d'une copie en xlsx (en-tête figé, nombres convertis, `interfaces/desktop/csv_workbook.py`) ; un README avec son HTML (assaini, schéma de GitHub) et les images de son dossier ; une page HTML avec ses feuilles de style, ses scripts et ses images, pris dans son dossier seulement (`interfaces/html_page.py`) ; code, texte, images, sons et vidéos. Les blocs HTML et SVG d'une réponse ont un bouton **Aperçu** dans leur en-tête, à la place du bouton « Aperçu (n) » en bas des réponses.
- **Sans visionneuse native** (téléphone, VS Code, PC sans Office, macOS, Linux) : Word, Excel et PowerPoint montrent leurs pages en images, tirées du PDF qu'exporte Office (automatisation COM) ou, à défaut, LibreOffice (`interfaces/office_pdf.py`) ; les feuilles Excel sont rognées à leur contenu. Une présentation ne montrait que son texte.
- **Volet de droite** : la visionneuse suit la poignée en direct pendant un redimensionnement, au lieu de devenir noire jusqu'au lâcher.
- **Page Code** : le même volet, propre à chaque page. S'y ouvrent les pièces jointes envoyées (depuis VS Code et le téléphone compris), les fichiers que les réponses citent ou nomment et ceux que leurs outils ont lus ou écrits (liens calculés par le serveur, `relay/code_links.py`, valables VS Code fermé), et leurs blocs HTML. Pas d'ouverture automatique : du JSX passerait pour une page HTML.
- **Page Agents** : pas de volet, la fenêtre d'aperçu au premier plan, pour les pièces jointes d'un fil, les fichiers cités par un agent et les blocs HTML/SVG de ses résultats (`links` de chaque section, `relay/agent_relay.py`).
- **Clic droit** sur un fichier cité, dans le chat, la page Code et la page Agents : « Afficher dans l'Explorateur ». Le clic gauche reste l'aperçu, et un dossier s'ouvre toujours au clic. Sur macOS et Linux, ce menu et les boutons qui disaient « Explorateur » parlent du Finder ou du gestionnaire de fichiers (`frontend/src/lib/platform.ts`, 12 langues) ; sous Linux, le fichier est sélectionné dans son dossier (`org.freedesktop.FileManager1`).
- **Téléphone (Relay)** : une fenêtre d'aperçu par-dessus la vue (‹ k/n ›, onglets Aperçu et Code, Télécharger, Ouvrir dans le navigateur) ; liens de fichiers dans les réponses, pièces jointes cliquables avant et après l'envoi, cartes des documents produits, image générée en grand, PDF en images de ses pages, CSV en vrai tableau. Le bouton Retour ferme l'aperçu, et une réponse qui vient d'arriver ouvre le sien toute seule, comme dans la fenêtre. Pareil sur la page Agents du téléphone. Les fichiers envoyés gardent leur vrai nom sur le PC (`my_ai_relay_uploads/<id>/<nom>`).
- **Vue Code du téléphone** : les pièces jointes d'un message s'affichent en vignettes cliquables, qu'il vienne du téléphone, de la page Code du PC ou de VS Code, et une pièce jointe pas encore envoyée s'ouvre aussi. Les fichiers qu'une réponse cite ou nomme sont des liens, après un rechargement aussi (calculés comme pour la page Code du PC, `relay/code_links.link_transcript`), et les blocs HTML et SVG ont leur bouton **Aperçu**. Rien ne s'ouvre tout seul, comme sur la page Code du PC.
- **VS Code** (extension 1.7.4) : la même fenêtre d'aperçu ; les fichiers du projet sont lus par l'extension et le Markdown rendu par VS Code, les fichiers cités par une réponse sont retrouvés dans le projet, avec un bouton **Ouvrir dans l'éditeur** ; PDF et Office passent par le PC pour leur rendu. Un clic droit sur un fichier cité donne « Afficher dans l'Explorateur de fichiers », dans le menu de VS Code, et un dossier cité par son chemin s'ouvre dans le gestionnaire de fichiers.
- **Sécurité** : le Relay ne montre que les fichiers de ses conversations, avec les règles de la fenêtre, dans l'enveloppe chiffrée ; les pages affichées sont isolées (iframe `sandbox`) ; la vue de VS Code ignore les messages qu'elles lui envoient (sans ce garde, une page pouvait vider le chat).
- **La Mémoire garde une copie** de chaque fichier qu'elle lit, pour son aperçu (`memory/vector_store/originals/`, ignoré par Git) : la copie part avec le document, et rien n'est copié au-delà de 64 Mo ni quand la Mémoire est chiffrée.
- **Le modèle lit mieux les CSV et les classeurs** : encodage, séparateur et guillemets reconnus (`utils/csv_table.py`), tableau Markdown aux cellules entières, jusqu'à 200 000 caractères au lieu de 200 lignes (`processors/excel_processor.py`). Un CSV joint lui arrivait en une seule colonne aux cellules coupées.

## 🗂️ Mémoire : onglet Documents — `core/memory_documents.py`, `core/document_memory.py` (nouveaux)

- **Ajouter des fichiers et des dossiers** : bouton **Ajouter** (tous les formats pris en charge à la fois) ou dépôt sur le panneau, avec un halo orange pendant le glisser. PDF, Word, Excel, PowerPoint, code, images ou un dossier entier (sans fichiers cachés ni `node_modules`, `.git` et `dist`, 200 fichiers au plus) ; une file montre les lectures en cours, puis un bilan.
- **Un document par ligne**, avec sa date, au lieu de ses morceaux ; un dossier tient sur une ligne qui se déplie sur ses fichiers.
- **Même nom** : deux fichiers du même nom restent deux documents. En remettre un ouvre « Déjà en mémoire » : **Mettre à jour**, **Garder les deux** ou **Annuler** ; un contenu identique n'ajoute rien. Un dossier mis à jour ne relit pas ses fichiers inchangés, remplace les modifiés, ajoute les nouveaux et retire ceux qui n'y sont plus.
- **Images du chat** rangées dans l'onglet, décrites par le modèle de vision et lues par l'OCR une fois la réponse finie.
- **Le modèle sait quel fichier lire** : les documents qu'un message nomme (nom, chemin, ou « le rapport trimestriel ») vont dans le prompt avec leur origine et leur date ; des homonymes y sont numérotés, et il répond pour chacun, sauf si la question dit lequel. `search_memory` prend un argument `document`, et `read_local_file` lit le document de la Mémoire que désigne un chemin absent du disque.
- **Liens vers la Mémoire** dans les réponses : un document ou un dossier cité ouvre l'onglet Documents sur lui, son dossier déplié, le fichier en évidence ; un lien inventé par le modèle (`memory://…`) mène à ce qu'il désigne. Sous une réponse qui a regardé le disque, « Aussi dans la Mémoire : 📁 … » signale un dossier au nom proche. « Dossier » et « mémoire » sont reconnus dans les 12 langues.
- Une recherche qui ne trouve qu'une partie d'un dossier le dit : « 1 fichier sur 4 ».

## 🌍 Mémoire et RAG multilingues — `core/embedding_engine.py`, `core/reranker.py`, `memory/embedding_reindex.py` (nouveaux)

- **Granite Embedding 107M multilingue** (IBM, Apache 2.0) remplace all-MiniLM-L6-v2, entraîné pour l'anglais : une question dans une autre langue que le document retrouve ses passages. Sur 29 questions en 9 langues, le rappel des 3 bons passages passe de 0,28 à 0,76.
- **Reranker multilingue** `mmarco-mMiniLMv2` (14 langues) au lieu de ms-marco (anglais) : bons passages dans les 3 retenus, 0,86 au lieu de 0,60. Il se télécharge une fois, en arrière-plan (470 Mo), l'ordre de Granite servant en attendant ; `optimization.rag.reranker_model` le règle.
- **Recherche des conversations** filtrée par la distance de Granite (0,32) : un message pertinent dans les 5 premiers pour 17 questions sur 18, et plus aucun résultat pour 10 questions hors sujet (avant : 12 sur 18, et 2 sur 10).
- **Une collection ChromaDB par modèle** : au changement de modèle, la mémoire existante est recalculée en arrière-plan depuis le texte stocké (le chiffré reste chiffré), sans mélange de vecteurs, et la copie reprend au lancement suivant. `chunk_size` et `chunk_overlap` de `config.yaml` sont enfin lus.

## 🧠 Mémoire dans la conversation Code et le chat — `core/code_memory.py`, `core/chat_memory.py` (nouveaux), `relay/code_hub.py`, `core/ai_engine.py`, `core/knowledge_base_manager.py`

- **« Retiens que… »**, tapé dans la conversation Code (VS Code, page Code du PC, vue Code du téléphone), est enregistré pour le dossier ouvert dans VS Code ; « retiens pour tous mes projets que… », pour tous. Une carte « 🧠 Retenu » le montre sur les trois surfaces. Avant, rien n'était enregistré.
- **Le modèle lit ce qu'un message change** (`MemoryReader`) : quoi retenir et quoi oublier, en un appel court avant la réponse, avec les derniers échanges et les faits déjà retenus. « Retiens-le pour tous mes projets », juste après un « retiens que… », fait passer ce fait à tous ; la phrase n'enregistrait rien, et le modèle répondait quand même « c'est noté ». « Retiens que le port est 8000 et ajoute une route /health » retient le port, pas la tâche. Sans Ollama, des règles lisent les « retiens que… » comme avant.
- **Oublier, remplacer, retenir sans le dire** : « oublie que j'utilise unittest », « non, retiens plutôt que j'utilise pytest » ; une carte « 🧠 Oublié » montre chaque fait retiré, sur les trois surfaces. Chaque retrait est d'abord confirmé par un second appel court : seul, le modèle retirait des faits sans rapport (« oublie que j'ai un chien » retirait le prénom). Une préférence durable dite en passant (« j'utilise toujours black ») est retenue pendant la réponse, sans la retarder, et remplace celle qu'elle contredit ; une tâche ou une question n'est jamais retenue.
- **Chaque fait a sa portée** (colonnes `scope` et `project` ; les faits existants restent au chat) : ceux du code, de tous les projets et du dossier ouvert, vont d'office dans le prompt système de la conversation Code ; ceux du chat (nom, famille, consignes de ton) n'y vont pas, et ceux du code ne vont plus dans le chat.
- **Le reste de la mémoire se lit à la demande** : l'outil `search_memory`, exécuté sur le PC et non par l'extension, cherche dans les faits et les documents du panneau Mémoire, avec sa carte. Sur 24 vrais tours de my_ai, il n'est jamais appelé pour une demande de code ordinaire (7 sur 7), et il l'est quand la question vise la mémoire (6 sur 6).
- **Le panneau Mémoire montre la portée** en tête de la provenance : « 💻 Code : projet My_AI », « 💻 Code : tous les projets ».
- **Le chat fait de même**, dans la fenêtre et sur le téléphone (`core/chat_memory.py`) : il retient, remplace et oublie à partir de ce que l'on écrit, et garde ce que l'on dit de durable sur soi (« je suis végétarien »), avec les indicateurs « 🧠 Mémorisé » et « 🧠 Oublié », au bas de la réponse sur le téléphone, rechargement compris. Sa recherche `search_memory` trouve les faits du code par le nom de leur projet ou le mot « code ».
- **Sécurité** : seul le texte tapé par l'utilisateur écrit dans la mémoire, jamais un fichier du projet, une page web ni un résultat d'outil, et ce qui est retenu doit reprendre ses mots. Le modèle n'a pas d'outil d'écriture, dans le chat non plus : `remember_fact` disparaît (il donnait une carte « Mémorisé » vide), et le modèle ne dit « c'est noté » que lorsque My_AI a enregistré. Une phrase glissée dans un README ne devient pas une consigne permanente.

## 💬 Mémoire : 12 langues et faits plus justes — `core/memory_languages.py` (nouveau), `core/chat_memory.py`, `core/code_memory.py`, `core/chat_orchestrator.py`, `core/ai_engine.py`, `core/knowledge_base_manager.py`

- **Les 12 langues de l'appli** : seuls le français et l'anglais étaient reconnus, et « Olvida que vivo en Madrid » ne retirait rien, alors que la réponse pouvait dire l'avoir oublié. Dans les dix autres langues, « Recuerda que… », « Merk dir, dass… », « Запомни, что… », « 记住… », « …と覚えておいて », « تذكر أن… » retiennent, « Olvida que… », « Забудь, что… », « …は忘れて » oublient, avec leurs variantes courantes et les demandes polies ; en japonais et en coréen, la demande ferme la phrase. Une question (« ¿Recuerdas dónde vivo? »), un oubli constaté (« 我忘了… ») ou « Recuérdame que… » ne déclenchent rien. Le cyrillique et l'arabe se lisent en mots, le chinois, le japonais et le coréen en paires de caractères (`content_words`) : rien n'y pouvait être retenu. Dans ces dix langues, une demande seule reçoit une phrase toute faite (clés `chat.memory*` des 12 catalogues) ; suivie d'une autre demande, le modèle répond dans la langue du message. Avec le vrai my_ai, une conversation qui retient une ville, la remplace, l'oublie, puis oublie un chien jamais retenu, dans chacune de ces langues : 0 réponse juste sur 40 avant, 39 sur 40.
- **Sans demande, avec ses mots** : dans les dix autres langues, le lecteur, aux consignes en français, traduisait ce qu'il retenait (« ma sœur s'appelle Masha… », de « Мою сестру зовут Маша… »), et le fait, qui ne reprenait plus les mots de l'utilisateur, était écarté. Il décide toujours en français, mais ce qu'il retient est repris des parties du message qui le disent (`message_parts`, `_in_his_words`), désignées au besoin par un court second appel (`ChatMemoryReader.parts`). La question, une autre demande, une recherche, ce qui ne vaut que pour la journée et un salut ne comptent pas, et deux mots suffisent (« Я врач »). Informations durables retenues, sur deux lots de messages : 19 sur 64 et 12 sur 66 avant, 64 sur 64 et 66 sur 66 ; les messages sans rien à retenir restent sans rien (80 sur 80, 46 sur 46).
- **Réponses dans sa langue, à la bonne personne** : un fait écrit dans l'une des dix langues arrive au modèle comme ses mots (« L'utilisateur t'a dit : « Моего сына зовут Артём » », `user_fact_for_prompt`) ; le bloc mémoire finit par la langue de réponse, avec un exemple de ses mots passés à la deuxième personne (« моя машина » → « твоя машина »), et sa langue est rappelée à la fin du message quand des faits sont montrés. Le bloc, en français, faisait répondre en français (« Onde moro? » → « Tu vis à Lisboa »), et le fait revenait à la première personne. Sur 80 questions dans les dix langues : 51 réponses justes avant, 73 après (57 puis 64 sur un second lot) ; le français et l'anglais restent à 32 sur 32.
- **Mieux compris en passant** (chat) : les exemples du lecteur sans demande sont de vrais échanges placés avant le message (`MemoryReader.SPONTANEOUS_EXAMPLES`), que le modèle ne confond plus avec la liste des faits connus (informations durables retenues : 24 sur 96 avant, 74 sur 96). Un fait que le modèle écrit à la deuxième personne (« tu travailles de nuit ») est repris du message, à la première (`_in_own_words`), et un message dont la lecture n'a tiré que la demande du moment est relu sans sa question (`_said_of_himself`) : « Je travaille de nuit, tu as des conseils pour dormir ? » et « Je parle couramment espagnol… » passent de 0 à 16 sur 16. Ce que l'on cherche (« je cherche un roman pour ma sœur ») n'est pas retenu (`_from_a_search`), ce que l'on dit à côté l'est (« …pour ma sœur, qui vit à Madrid »). Sans demande, un code ou un mot de passe n'est pas retenu (« retiens ça » le garde), ni une consigne pour l'IA tirée d'une question.
- **Plus de faux « c'est noté »** (chat) : une réponse qui dit avoir enregistré ce que la lecture sans demande n'a pas retenu (`_claims_memory`) est refaite, et rappelle « retiens ça ». C'est le cas de la synthèse qui suit une simple recherche dans la mémoire (`_stream_synthesis`), et de la réponse directe, sans outil, à une information donnée sans rien demander : ses 120 premiers caractères sont jugés avant de s'afficher (`_redo_without_claim`). La lecture sans demande est attendue (30 s au plus) : quand elle a retenu, « c'est noté » est vrai et s'affiche. Cinq informations non retenues (digicode, horaire de train, code wifi…) étaient dites « notées » 16 fois sur 25, 1 fois après. Et « oublie que j'ai un chien », quand aucun chien n'est retenu, répond sans le modèle « Je n'avais rien retenu là-dessus : il n'y a rien à oublier. », dans la langue de la réponse (`_fixed_memory_answer`, clé `chat.nothingToForget`) : 3 réponses justes sur 12 avant, 15 sur 15.
- **« Retiens ça » et oublis plus sûrs** (chat et conversation Code, `apply_reading` et second appel communs) : après une réponse qui redisait l'information, « retiens ça » recopiait toute la liste des faits connus, ou la réponse elle-même. Un fait déjà retenu n'est repris que si le message ou les échanges en parlent, et un renvoi dont rien n'a pu être gardé, ou dont le fait vient de la réponse, est relu sur les seuls messages de l'utilisateur (`reread`) : 8 fois sur 8, contre 4 sur 9. « Oublie tout ce que tu as retenu pour ce projet » ne retire plus les faits retenus pour tous les projets (`CodeMemory.update`), ni « oublie que j'ai un chien », « mon chat s'appelle Félix ». Sans demande, le second appel reconnaît un changement (« maintenant », « désormais », « je suis passé à » : black → ruff, unittest → pytest) et garde ce qui reste vrai (« j'ai aussi un chien » ne retire pas « j'ai un chat ») : 54 paires sur 54 tranchées juste, contre 48.

## 📝 Documents générés — `core/file_intent.py` (nouveau), `generators/markdown_document.py`

- **Un fichier PDF demandé est un PDF** : « Crée un fichier PDF nommé… » produisait un script `.py`, la demande partant au générateur de code. Le format demandé est maintenant lu (extension, « un fichier Word », « au format Excel », « en PDF ») : PDF, Word, Excel, PowerPoint, Markdown, CSV et texte suivent la réponse normale et son outil `generate_document`, et « génère un fichier calcul.py » reste du code.
- **Retours à la ligne gardés** : les quatre vers d'un poème sortaient en un seul paragraphe. Un retour forcé (deux espaces ou `\`) comme une fin de ligne simple du modèle passent à la ligne dans chaque format (Word, PDF, PowerPoint, Excel, texte et Markdown, arabe et hébreu compris) ; un texte qui ne vient pas du modèle (PDF régénéré, aperçu d'un `.md`) garde la règle de CommonMark.
- Le texte qui suit une citation reste après elle, au lieu de sortir avant ; un saut de ligne lu dans un PowerPoint ne colle plus les mots (« Vers un,vers deux »).

## 🖥️ Fenêtre — `interfaces/desktop/app_identity.py`, `utils/no_console.py`, `utils/update_window.py` (nouveaux)

- **Renommer une conversation** : un crayon à gauche de la corbeille de chaque conversation de la barre latérale ; **Entrée** ou un clic ailleurs enregistre, **Échap** annule. Le nom change partout (recherche globale et Mémoire comprises), et la conversation garde sa place et sa date.
- **Barre des tâches** : le robot de My_AI au lieu du logo de Python, et un bouton nommé « My_AI » ; l'icône aussi dans le Dock de macOS et sous Linux. **My_AI épinglé se relance sans console** (`pythonw`) : ses sorties vont dans `logs/console_AAAAMMJJ.log`, les mises à jour des dépendances s'affichent dans une petite fenêtre et une erreur de lancement dans une boîte de dialogue. Lancé par `launch.bat`, il garde sa console.
- Quand le Modelfile a changé, l'écran de chargement dit « Mise à jour du modèle my_ai… », téléchargement au pour cent près.
- Plus de corbeille dans l'en-tête du chat : elle ne supprimait rien, elle démarrait une nouvelle conversation (Ctrl+L et la palette Ctrl+K restent).

## 📅 Date du jour

- Le prompt système du chat, de la réflexion, des agents (débat compris) et de la conversation Code donne la date du jour : un document du 19/10/2026 était dit « futur » le 18/11/2026. Au jour près, pour qu'Ollama ne relise le début d'une conversation qu'une fois par jour.

## 🔐 Sécurité & dépendances — `requirements.txt`, `utils/python_version.py` (nouveau)

- **Identifiants de session vérifiés** : un identifiant `..` désignait le dossier parent de `data/workspaces`, et `DELETE /api/sessions/..` effaçait tout `data/`. Un identifiant qui n'est pas un simple nom de dossier sous `data/workspaces` est refusé avant tout accès au disque (`core/session_manager.py`, `core/folder_indexer.py`).
- **Python 3.11 à 3.14** (3.12 au plus sur Mac Intel), vérifié par les quatre lanceurs avant toute installation, avec un message dans les 12 langues : la 3.10 est en fin de vie, et la 3.15 n'a pas encore de wheel d'onnxruntime.
- **Bornes de sécurité** : aiohttp 3.14.4, Pillow 13, websockets 17.4, sentence-transformers 5.6, **transformers 5.10** et torch 2.6 hors Mac Intel (six avis levés), mcp 1.30, cryptography 50 (48.0.1 sur Mac Intel, sans compilation), soupsieve 4.0 ; PyMuPDF reste en 1.x sur Mac Intel. Une installation existante se met à niveau toute seule au lancement suivant.
- `requirements.txt` déclare son encodage : le pip 24 de Python 3.11.9 s'arrêtait sur le « ⚠️ » d'un commentaire.
- **peft 0.18 au moins**, hors Mac Intel : jusqu'à la 0.17, peft importe `HybridCache`, que transformers 5 n'a plus, et transformers le charge dès qu'il le trouve. Une mise à jour qui gardait un ancien peft empêchait `sentence_transformers`, puis `AIEngine`, de se charger ; le lancement suivant le met à niveau.
- Interface : vite 8.3.8 pour le serveur de développement, qui n'écoute que sur 127.0.0.1.

## ⚡ Ollama, MCP & recherche web

- **OLLAMA_NUM_PARALLEL** : une valeur posée par l'utilisateur est respectée (`1` économise la mémoire), et My_AI ne l'écrit plus pour tout le système (registre, `launchctl`), où elle faisait réserver plusieurs contextes aux modèles des autres applis. 4 par défaut, mesuré sur un GPU intégré Arc 140T : un workflow de 4 agents en parallèle prend 45 s au lieu de 117 s avec 1, pour 7,0 Gio au lieu de 3,9.
- **Serveurs MCP externes** (`mcp.servers` de `config.yaml`) enfin utilisables : leur session se fermait sitôt ouverte, et chaque appel d'outil échouait. Chacun vit dans une boucle dédiée, avec le SDK 1.30 et plus ; sans serveur activé, plus de fil ni de boucle.
- **Recherche web** : le « 500 INKApi Error » de Yahoo est un refus de l'empreinte TLS de Python 3.11 et 3.12, pas une panne. Yahoo est mis en pause 15 minutes au lieu d'être relancé à chaque recherche, sans retouche TLS pour passer. Plus aucun combinateur CSS descendant n'est appliqué aux pages reçues.
- **Bundle CA** de la section `network` de nouveau appliqué avec huggingface_hub 1.x et 2.x (`core/network.py`), et premier téléchargement du reranker réparé avec transformers 5.

## 🧩 Extension VS Code 1.7.4

- **Aperçu des fichiers** : pièces jointes, fichiers cités ou nommés par une réponse (bouton **Ouvrir dans l'éditeur**), blocs HTML et SVG, dans une fenêtre d'aperçu par-dessus le chat, comme sur le téléphone (1.7.0).
- **Clic droit et dossiers** : « Afficher dans l'Explorateur de fichiers » sur un fichier cité (le Finder sur macOS, le dossier contenant sous Linux), liens vers les dossiers cités par leur chemin, pages HTML avec leurs styles ; un nom que portent deux fichiers reste du texte (1.7.1).
- **Cartes de la mémoire** : « Retenu » et la recherche dans la mémoire, dessinées en direct, et retrouvées avec leur libellé après un rechargement de la vue (1.7.2).
- **Page du Marketplace à jour**, sans changement de code : l'introduction du README cite la recherche dans la mémoire, et la note de la 1.7.2 donne la bonne version de My_AI (1.7.3).
- **Carte « Oublié »** : un fait retiré ou remplacé depuis la conversation Code a sa carte, en direct et après un rechargement de la vue ; une extension plus ancienne la montre sous son nom brut, `forget_fact` (1.7.4).
- **`ws` 8.22.2 puis 8.23.0**, seule dépendance de l'extension à l'exécution : deux avis élevés, dont des pings en rafale qui faisaient tomber l'hôte des extensions (1.6.2, 1.6.3). Construire l'extension demande Node 22.
- Publication par Trusted Publishing (`.github/workflows/publish-vscode-extension.yml`, lancé à la main). Détails dans `vscode_extension/CHANGELOG.md`.

## 🐛 Correctifs & divers

- **Appels d'outils de la conversation Code** : un bloc `<tool_use>` mal écrit par le modèle (accolade oubliée, bloc coupé avant `</tool_use>`, échappement invalide) est réparé quand c'est sûr, sinon redemandé au modèle, deux fois au plus. Il était jeté sans rien dire, et la réponse finissait sans son code. Un bloc coupé au milieu d'une chaîne n'est jamais exécuté, et un chemin Windows garde ses « \ » (`core/agentic_executor.py`). Sur 9 vrais tours de my_ai, 9 réussissent, contre 6 avant.
- **Recherche globale** : « Indexé : N messages » du bouton Réindexer s'efface au bout de 4 secondes, au lieu de rester affiché, faux, jusqu'à la recherche suivante.
- **Barre latérale** : l'anneau orange du crayon n'est plus rogné en haut de la liste.
- **Mémoire** : le lien d'un fichier d'un dossier ouvre tout le dossier, ce fichier en évidence, au lieu d'un dossier réduit à lui seul.
- **Langue des réponses** : un message court est lu à son écriture, puis à ses mots-outils ; « ¿Qué hay en mi carpeta…? » (lu comme du catalan) et une question en chinois (lue comme du norvégien) recevaient une réponse en français (`core/language_detector.py`).
- **Démarrage sous Python 3.11** : l'identifiant d'un dossier de l'onglet Documents (`core/document_memory.py`) mettait `b'\0'` dans une f-string, ce que Python n'accepte que depuis la 3.12 (PEP 701) : My_AI ne démarrait plus sous 3.11, et 14 fichiers de tests ne se chargeaient plus. L'identifiant reste le même, et un dossier déjà déposé n'est pas relu. `tests/test_python_version.py` vérifie maintenant que tout le code se lit sous 3.11 (compilé sous 3.11, f-strings lues avec `tokenize` au-delà).
- **Pages d'un classeur Excel** (aperçu du téléphone et de VS Code, `interfaces/office_pdf.py`) : quand l'imprimante par défaut est injoignable (une imprimante réseau partagée par un PC éteint), Excel attendait sa mise en page, puis ouvrait « Choix de l'imprimante » dans son instance cachée, et l'export en PDF n'aboutissait jamais. Une fois le classeur ouvert, l'instance de l'export imprime vers « Microsoft Print to PDF », sans changer l'imprimante de Windows, et une instance encore bloquée après le délai est fermée : retrouvée par sa fenêtre, jamais un Excel de l'utilisateur.
- **« sœur » et « soeur »** (`utils/text_fold.py`, nouveau) : pour comparer des mots, « œ » et « æ » deviennent « oe » et « ae » avant que les accents ne tombent ; « sœur » était coupé en « s » et « ur ». « J'ai une sœur » n'avait donc aucun mot qui compte et n'était jamais retenu sans demande, `search_memory` ne retrouvait « ma sœur s'appelle Léa » ni par « sœur » ni par « soeur », et « ma soeur… » faisait un doublon. Le même repli sert aux passages des documents, aux résultats web et à la bibliothèque de prompts (`/oeuvre` trouve `/œuvre`) ; le texte enregistré ne change pas.
- **Carte au milieu d'une réponse** (fenêtre, `frontend/src/features/chat/parts.ts`) : la carte « Mémorisé » d'un fait retenu sans demande tombait avant le dernier emoji de la réponse. Le serveur place chaque outil dans le texte en caractères de Python, la page coupait en unités UTF-16, où « 😊 » compte pour deux ; la position est maintenant convertie (`textIndex`).
- **Tests** : `pytest` sort en 5 s au lieu de 51 (pythonnet hors du processus des tests), et le test du Relay qui bloquait une fois sur huit n'a plus qu'une boucle asyncio et une attente bornée.

#### Autres changements

- Version du projet → **9.2.0** (`config.yaml`, lanceurs `launch.bat` / `launch.sh` / `launch_unified.py`, API REST, exports de conversation, scheduler, workflows, page Agents, `CustomAIModel`, tests de charge, docs) ; les numéros de version qui ne servaient à rien quittent les en-têtes (`clean_project.bat`, docstrings, titres des docs) ; `frontend/dist` reconstruit.
- Dépendances : `soupsieve` devient explicite ; interface : `rehype-raw` et `rehype-sanitize` (HTML des fichiers Markdown).
- Nouveaux tests : `test_agentic_tool_json.py`, `test_code_links.py`, `test_code_memory.py`, `test_csv_preview.py`, `test_desktop_app_identity.py`, `test_document_memory.py`, `test_embedding_engine.py`, `test_embedding_reindex.py`, `test_file_intent.py`, `test_html_page.py`, `test_language_detector.py`, `test_launch_without_console.py`, `test_mcp_client.py`, `test_memory_documents.py`, `test_memory_languages.py`, `test_network.py`, `test_no_console.py`, `test_office_pdf.py`, `test_python_version.py`, `test_relay_file_preview.py`, `test_requirements_security.py`, `test_reranker.py`, `test_session_manager.py`, `test_text_fold.py`, `test_update_window.py`.
- Documentation : ARTIFACTS_PREVIEW, MEMORY, OPTIMIZATION (mesures d'Ollama et du RAG), DOCUMENT_GENERATION, FILE_GENERATION, CONVERSATION_SEARCH, MCP_INTEGRATION, INSTALLATION (bornes, LibreOffice facultatif), USAGE, AGENTS_GUI, ADVANCED_FEATURES, ARCHITECTURE et FAQ à jour ; GIF du chat refait (question sur Python 3.15, sans la corbeille) ; un exemple de chemin portant le nom d'une vraie entreprise remplacé par l'entreprise fictive Contoso.

---

# 🚀 Version 9.1.0 — 12 langues & conversation Code partagée (28 Octobre 2026)

### My_AI parle 12 langues, la conversation de VS Code s'ouvre sur le PC et le téléphone, et qwen3.5 regarde lui-même les images

My_AI ne parlait que français. Il parle maintenant **12 langues**, dans la fenêtre, sur le téléphone, dans l'extension VS Code et dans les documents qu'il produit (arabe de droite à gauche compris). La conversation de l'**extension VS Code** n'est plus mêlée au chat du téléphone : elle a sa **page Code** sur le PC et sa **vue Code** sur le téléphone, d'où l'on peut faire agir My_AI dans le projet ouvert dans VS Code. Le modèle `my_ai` (qwen3.5) **répond lui-même aux questions sur une image**, sans second modèle. Le **Relay** demande un **code d'accès** en plus du lien du QR code, les réponses ne citent plus que leurs **sources utilisées**, et la **génération d'images** tourne sur le GPU de la machine, NVIDIA ou non.

## 🌍 12 langues — `core/i18n.py`, `core/locales/`, `frontend/src/i18n/`, `relay/static/locales/` (nouveaux)

- Français, anglais, espagnol, allemand, italien, portugais (Brésil), néerlandais, russe, chinois (simplifié), japonais, coréen et **arabe**, choisis dans ⚙️ Réglages, la palette **Ctrl+K** (« Changer de langue ») ou l'assistant de premier lancement, et **appliqués à chaud**, sans redémarrage. Au tout premier lancement, la langue du système (l'anglais si My_AI ne la parle pas).
- **Fenêtre** : tous les textes (chat, agents, panneaux, palette, assistant, écran de chargement), pluriels et dates au format de la langue ; en arabe, la page passe de droite à gauche et le volet d'aperçu glisse depuis la gauche.
- **Serveur** : étapes du lancement, notifications, erreurs, outils, agents, tâches planifiées, placement d'Ollama.
- **Téléphone** : la page du Relay prend la langue du PC et la suit à chaud ; la **page de routage du QR code** (`docs/router.html`) aussi, transmise par le lien, sinon celle du téléphone.
- **Réponses** dans la langue de chaque message (celle choisie pour un message court ou ambigu), agents dans la langue de la tâche ; commandes des prompts par défaut traduites (`/summarize`, `/translate`…), les noms français restant acceptés ; demandes d'image reconnues dans les 12 langues (`core/image_intent.py`).
- **Documents et exports** (`utils/pdf_text.py`, nouveau) : un PDF russe ou chinois ne montre plus des carrés, l'arabe n'y sort plus à l'envers en lettres détachées (police selon l'écriture, `arabic-reshaper` et `python-bidi`) ; Word, PowerPoint et Excel de droite à gauche en arabe ; « Généré le », sommaire, « Page N » et noms des feuilles dans la langue du document ; libellés des exports de conversation dans la langue de l'interface. Un document français en PDF reste identique au pixel près.

## 💻 Conversation Code : VS Code, PC et téléphone — `relay/code_hub.py`, `interfaces/desktop/code.py`, `frontend/src/features/code/`, `relay/static/code.js` (nouveaux)

- **Séparée du chat** : l'extension VS Code recevait les réponses du chat du téléphone (le Relay les envoyait à tous ses clients) et chargeait son historique, alors que ses propres échanges n'allaient nulle part ailleurs. Le chat (téléphone + PC) et la conversation Code ne voient plus rien l'un de l'autre.
- **Page Code du PC** : bouton **Code** en haut de la barre latérale, sous « Nouvelle conversation », avec une pastille verte quand VS Code est connecté. Interface du chat adaptée au code : cartes des appels d'outils de VS Code, dossier ouvert dans VS Code en pied de saisie, bandeau qui dit quoi faire quand VS Code n'est pas connecté. Les onglets Chat et Agents du haut y sont masqués.
- **Pièces jointes et saisie vocale** sur la page Code, comme dans le chat (menu **+**, Ctrl+V pour une image, fichiers ou dossier glissés, micro) : le modèle lit les documents et le code, le modèle vision décrit les images, et leur texte prend au plus la moitié de la fenêtre de contexte.
- **Vue Code du téléphone** : bouton `</>` orange tout à gauche de la barre d'onglets, même interface que le chat mobile. La réponse s'y écrit sans clignoter : la bulle en cours ne change que de contenu, une fois par image, au lieu d'être recréée (et son apparition rejouée) à chaque token.
- **Une réponse, une bulle**, dans VS Code comme sur le téléphone : le texte de chaque passe du modèle puis, à la suite, ses appels d'outils regroupés, une ligne chacun (« Lecture de src/app.py », icône de l'état ; arguments et résultat au clic), puis le texte suivant ; en bas, l'arrêt ou l'erreur, l'heure et la durée. Avant : une bulle, une pile de cartes d'outils, une nouvelle bulle. Les deux surfaces partagent le même rendu (`relay/static/turn.js`, `markdown.js`, `thread.css`, copiés dans `vscode_extension/media/`, `tests/test_web_assets.py` vérifie que les copies sont égales).
- Un message tapé à l'un des trois endroits part à l'extension, qui agit dans son workspace ; la réponse arrive **en streaming partout**, appels d'outils compris. **Stop** l'arrête d'où qu'elle vienne, **Effacer** commence une nouvelle conversation partout.
- **Approbations de partout** : pour un message du PC ou du téléphone, une écriture ou une commande attend une réponse donnée par les boutons sous son appel, dans VS Code, sur le PC ou sur le téléphone ; la première compte, sans limite de temps. Un message tapé dans VS Code garde la fenêtre de confirmation de VS Code.
- Conversation et contexte du modèle gardés dans `data/code_conversation.json` d'un lancement à l'autre ; au-delà de la fenêtre de contexte, les plus anciens échanges partent. Le prompt système ne change qu'avec les dossiers ouverts ou la langue : Ollama reprend la conversation déjà lue.

## 👁️ Vision : qwen3.5 répond lui-même — `models/local_llm.py`

- `my_ai` (FROM qwen3.5:4b) voit les images : l'image part **directement avec la question**, au lieu d'être décrite par minicpm-v puis réécrite. Un seul modèle en mémoire, plus d'erreurs de description dans la réponse. Le modèle de chat est choisi d'après les capacités qu'Ollama annonce (`/api/tags`) ; un Modelfile sur une base sans vision se replie sur qwen3.5, minicpm-v, llava…
- Images des agents, du Relay et de la conversation Code décrites avec la fenêtre de contexte du chat et sans réflexion : Ollama ne recharge pas `my_ai`.

## 🔐 Relay — `relay/relay_server.py`, `relay/static/`

- **Code d'accès à 6 chiffres**, tiré à chaque démarrage et affiché sous le QR code, demandé en plus du lien : le lien (jeton et clé E2EE) pouvait fuiter sans que l'écran soit vu (historique synchronisé, presse-papiers, appli de lecture de QR code). Le code voyage chiffré par la clé du lien ; après 5 codes erronés, plus aucun n'est accepté jusqu'au redémarrage, et la fenêtre signale chaque essai. La session est gardée par le navigateur tant que le Relay tourne.
- Retirés : le mot de passe du Relay (`relay.password`, page de connexion, `POST /auth`), la liste des tunnels sans jeton (`GET /api/tunnels`), le bouton « Copier pour l'extension VS Code » (même lien que « Copier », une ligne sous le lien le dit).
- **serveo n'est plus lancé par défaut** : son nom de tunnel contient l'adresse IP publique du réseau du PC, lisible dans le QR code.
- **QR code prêt en quelques secondes** : le nom d'un tunnel cloudflared est demandé aux serveurs de trycloudflare.com, sans passer par le DNS du PC qui gardait une minute un « nom inexistant » (1,4 à 7,6 s au lieu de 36 à 92 s) ; les tunnels ssh visent 127.0.0.1 (l'OpenSSH de Windows essayait ::1 et répondait 502 à tout) ; serveo est reconnu sur son nouveau domaine.
- **Barre d'onglets du téléphone** : **Chat** et **Agents** centrés, avec les icônes de la fenêtre du PC ; `</>` orange tout à gauche, **corbeille** orange tout à droite, à la place du bouton « Effacer » du header. La corbeille vide la page ouverte, et elle seule : le chat, la conversation Code (après confirmation) ou les résultats des agents. Elle est grisée tant que la page s'écrit encore, jusqu'à la fin de la réponse ou au **Stop**.
- **Markdown du téléphone réécrit** (`relay/static/markdown.js`, partagé avec l'extension VS Code), dans le chat, la vue Code et la page Agents : plus de ligne vide après un titre, listes imbriquées, numérotation gardée (une liste coupée par un bloc de code reprend à 2), citations en retrait, cases à cocher, texte barré, liens Markdown, tableaux alignés ; blocs de code avec leur langage et un bouton **Copier** ; curseur du streaming après le dernier caractère ; un message de plusieurs lignes garde ses retours à la ligne. Le texte du modèle reste échappé : seuls les liens http(s) et mailto deviennent des liens.
- Logo de My_AI sur la page de routage du QR code ; citations `[n]` cliquables et bloc Sources plus discret sur le téléphone.

## 📚 Sources — `utils/citations.py` (nouveau)

- Les réponses appuyées sur une recherche web ne listent plus que les **sources citées**, numéros gardés : le modèle s'arrête au début du bloc Sources et le code l'écrit.
- Dans la fenêtre, le bloc devient un bouton **Sources** (icônes des trois premières, liste de liens), dans le chat et la page Agents, où les `[n]` sont cliquables. Les icônes passent par le serveur local (`GET /api/favicon`) : la page ne charge aucune image d'ailleurs.
- WebAgent : plus de « Recherche terminée » en tête de sa sortie ; la page Agents affiche « L'agent cherche sur internet… » pendant l'attente.

## 🎨 Génération d'images — `models/image_generation.py`

- **Sur le GPU de la machine** : sur un PC sans carte NVIDIA, « dessine-moi… » répondait « Génération d'image indisponible ». L'installation automatique de ComfyUI prend maintenant le build du GPU (NVIDIA, AMD ou Intel Arc) et remplace un mauvais build en gardant ses modèles ; un démarrage raté sur le GPU repart sur le CPU. Environ 2 s par image sur un Intel Arc 140T, contre 30 s sur le processeur.
- **SD-Turbo en 4 étapes sans guidage** : il recevait les réglages d'un modèle classique (25 étapes, CFG 7), image brûlée en 337 s sur le CPU.
- La réponse donne la raison d'un échec (sortie de ComfyUI dans `logs/comfyui.log`), et ComfyUI s'arrête avec l'appli.

## 🧩 Extension VS Code 1.6.1

- **Conversation Code partagée** avec la page Code du PC et la vue Code du téléphone, approbations par boutons pour les messages venus d'ailleurs ; **Effacer** et **Stop** valent partout ; conversation gardée par l'hôte d'une reconnexion à l'autre (1.6.0).
- **12 langues** : l'extension parle la langue choisie dans My_AI, transmise par le Relay et retenue ; titres des commandes dans la langue d'affichage de VS Code (1.6.0).
- **Code d'accès du Relay** demandé après la chaîne de connexion, session gardée avec les identifiants (1.5.0) ; renvoi au bouton « Copier » du panneau Relay (1.5.1) ; mots-clés du Marketplace, dont `ollama` (1.5.2) ; README à jour (1.4.0).
- **Réponses plus propres** : une bulle par réponse, appels d'outils dedans, comme sur le téléphone ; boutons **Copier** et **Insérer** toujours visibles dans l'en-tête des blocs de code (1.6.1).
- Corrigé : fond gris derrière chaque ligne de code (styles par défaut des webviews de VS Code sur `<code>`) et Markdown mal rendu (ligne vide après les titres, listes imbriquées aplaties, numérotation qui repartait à 1) (1.6.1) ; les réponses du chat du téléphone s'affichaient dans VS Code ; la fin d'une réponse pouvait manquer ; Stop puis Clear écrivait la réponse arrêtée dans le chat vidé (1.3.9). Détails dans `vscode_extension/CHANGELOG.md`.

## 🐛 Correctifs & divers

- **Chat** : la recherche web échouait souvent, le premier tour de la boucle d'outils revenant vide (ligne des sources du Modelfile réécrite en même temps que les Sources, rétablie : 11 premiers tours vides sur 26, aucun sur 8 après) ; un premier tour vide est refait une fois, et le repli sans outils n'invente plus de sources (`core/chat_orchestrator.py`).
- **Vision** : une question envoyée avec une image porte toujours sur elle ; « Et dans celle-là ? » avec une deuxième image partait sans elle, et une liste de mots-clés français ratait « Explique-moi ce diagramme » (`core/ai_engine.py`, `models/custom_ai_model.py`).
- **Mode agentique** : Stop dans VS Code coupe vraiment le flux d'Ollama, qui générait jusqu'au bout en bloquant le message suivant (`core/agentic_executor.py`, `tests/test_agentic_stop.py`).
- **Relay** : le code d'accès n'est plus redemandé à chaque réouverture de Safari sur iOS ; sur le téléphone, le défilement suit de nouveau la réponse en streaming, dans le chat comme dans la vue Code, au lieu de décrocher dès qu'un morceau ajoutait un paragraphe (animation `scroll-behavior: smooth` relancée à chaque morceau, `relay/static/style.css`).

#### Autres changements

- Version du projet → **9.1.0** (`config.yaml`, lanceurs `launch.bat` / `launch.sh` / `launch_unified.py`, `clean_project.bat`, API REST, exports de conversation, scheduler, sessions, workflows, page Agents, `CustomAIModel`, tests de charge, en-têtes de docs) ; `frontend/dist` reconstruit.
- Dépendances : `arabic-reshaper` et `python-bidi`, installées au lancement suivant.
- Nouveaux tests : `test_i18n.py`, `test_pdf_text.py`, `test_image_intent.py`, `test_code_hub.py`, `test_vision.py`, `test_relay_access_code.py`, `test_agentic_stop.py`, `test_comfyui_manager.py`, `test_image_generation.py`, `test_web_assets.py`.
- Documentation : **README en anglais** (`README.md`), version française dans `README.fr.md`, captures refaites en anglais et en français sur le serveur de démonstration, GIF du chat, image de partage du dépôt ; USAGE, ARCHITECTURE, INSTALLATION, FAQ, IMAGE_GENERATION, INTERNET_SEARCH et les autres guides à jour. Le suivi de la migration de l'interface quitte le dépôt.

---

# 🚀 Version 9.0.0 — Nouvelle interface desktop & Ollama plus rapide (15 Octobre 2026)

### Une interface web locale dans une fenêtre native, un modèle placé au mieux sur la machine, une boucle d'outils qui ne fait plus tout relire à Ollama

Version **majeure**. L'interface Tkinter tournait dans le même processus Python que le moteur : dès que celui-ci calculait (torch, embeddings, ChromaDB), l'affichage gelait. Son moteur de rendu fait main (≈ 10 000 lignes) recalculait le Markdown pendant le streaming, l'appli ne gérait pas le DPI (texte flou à 125 %) et ≈ 1 100 lignes de contournements Win32 incrustaient Edge et les visionneuses Office. Elle est remplacée par une interface **React + TypeScript** affichée dans une **fenêtre native pywebview** (WebView2 sous Windows), reliée au moteur par un **serveur local** sur 127.0.0.1. Mêmes pages (Chat, Agents), mêmes couleurs, toutes les fonctionnalités conservées ; le **mobile Relay** et l'**extension VS Code** ne changent que de logo. Côté moteur : le lanceur **place le modèle** sur le GPU intégré quand il y va plus vite et passe son contexte **en 8 bits** quand il déborde de la carte, tous les appels partagent **une seule fenêtre de contexte**, la **boucle d'outils** ne fait plus relire toute la conversation à Ollama, la **recherche internet** est réécrite, « Retiens que… » **retient vraiment** et les **PDF scannés** se lisent par OCR.

## 🖥️ Fenêtre et serveur local — `frontend/` (nouveau), `interfaces/desktop/` (nouveau)

- La fenêtre s'ouvre tout de suite sur un **écran de chargement** qui nomme chaque étape (Ollama, assistant, `my_ai`, placement, moteur). Elle retient sa taille, sa position, la barre latérale et la largeur du volet. Sans pywebview, l'interface s'ouvre dans le navigateur.
- Serveur **FastAPI** sur 127.0.0.1, port libre, **jeton tiré à chaque lancement**, en-têtes `Origin` et `Host` vérifiés : REST + un WebSocket d'événements (`interfaces/desktop/events.py` ↔ `frontend/src/lib/events.ts`).
- Sécurité : liens externes ouverts dans le navigateur du système, Markdown sans HTML brut, artifacts dans une `<iframe sandbox>` sans `allow-same-origin`, fichiers locaux servis par liens signés seulement.
- Le processus gère le DPI par écran : Windows ne l'agrandit plus comme une image à 125 %. Barre de titre sombre, polices Inter et JetBrains Mono livrées avec l'appli.
- `frontend/dist/` est versionné : **Node n'est pas nécessaire** pour lancer l'appli. Pour développer : `launch_unified.py --dev` (Vite, rechargement à chaud) et `--headless`.

## 💬 Chat — `core/chat_service.py` (nouveau)

- Le pipeline du chat sort de l'interface, avec **les mêmes appels au moteur, dans le même ordre** : Ollama reprend le prompt déjà lu (vérifié sur le vrai Ollama).
- **File d'attente** commune au PC et au mobile : un message envoyé pendant une réponse attend son tour, et peut être retiré ; Stop et **Échap** arrêtent la réponse en cours.
- **Sessions** enregistrées après chaque tour et rouvertes au lancement ; historique du modèle reconstruit à la réouverture ; plus de troncature à 100 messages ; réflexion, appels d'outils, documents, image générée, source mobile et note gardés avec chaque message (format rétrocompatible) ; **Ctrl+L** ouvre une nouvelle conversation sans perdre l'ancienne.
- Streaming fluide : jetons regroupés par image affichée, blocs Markdown terminés figés, code coloré par Shiki avec bouton Copier, formules **KaTeX**, fil virtualisé ; tokens/s tirés des statistiques d'Ollama.
- **Régénérer** au survol d'une réponse (nouvelle variante ‹ k/n ›) ; revenir à une variante la rend entière (réflexion, outils, documents, image, note), là où Tk ne rendait que le texte. Actions au survol (copier, lire, modifier, noter) ; un dossier glissé dans la saisie joint ses fichiers ; un message envoyé ramène en bas du fil.
- **Pièces jointes** lues en arrière-plan, avec leur état ; l'envoi attend la fin de leur lecture. Retirée avant l'envoi, une pièce jointe arrête sa lecture, et son document est oublié partout (mémoire de la session, mémoire vectorielle, analyseur de documents), sauf s'il sert déjà à un message.
- Volet d'aperçu : artifacts (onglets Aperçu et Code), PDF dans la page, **visionneuses Word, Excel et PowerPoint de Windows posées dans la fenêtre** ; le Word caché des aperçus se ferme avec l'appli.
- Panneaux dans la fenêtre : Réglages, Mémoire, Prompts, Relay (QR code et état de chaque tunnel), Aide (F1), palette **Ctrl+K**, assistant de premier lancement.

## 🤖 Page Agents

- Chaque exécution (agent, workflow, débat) devient un **fil** rouvrable, au statut en direct ; les 50 derniers sont gardés (`data/agent_runs.json`).
- Une sortie qui modifie un code joint s'ouvre en **diff**.
- Canvas **React Flow** : mêmes gestes, liens animés pendant l'exécution, tout cycle refusé ; fichiers de workflow au format de l'ancien canvas. **Exporter** écrit un Markdown : la tâche, les agents, puis la réponse de chacun.
- Un seul exécuteur, partagé par la page, le mobile et le scheduler : les exécutions du **téléphone** et des **tâches planifiées** deviennent aussi des fils.
- Statistiques sur les fils gardés ; moniteur de ressources avec les **tokens/s** de chaque agent ; vue des tâches planifiées (prochaine exécution, dernier résultat, rapport) ; notification de fin d'un fil long, débats compris.

## ⚡ Ollama : placement, contexte, connexion — `utils/ollama_placement.py` (nouveau), `launch_unified.py`

- **Modèle placé selon la machine** : au lancement, le calibrage regarde où Ollama place le modèle. Resté sur le processeur, il est mesuré, puis Ollama est relancé avec le GPU intégré autorisé (`OLLAMA_IGPU_ENABLE`, `OLLAMA_VULKAN`), et le plus rapide est gardé. Sur un Core Ultra 7 255H (Arc 140T), le GPU intégré lit le prompt 4 fois plus vite ; requête type 1,9 fois plus rapide. Avec une carte dédiée, le GPU intégré n'est pas essayé.
- **Contexte en 8 bits** (`OLLAMA_KV_CACHE_TYPE=q8_0`) quand le modèle déborde du GPU, gardé seulement s'il va au moins 15 % plus vite : sur une RTX 3060 Laptop (6 Go), `my_ai` tient alors entier sur la carte et écrit à 78 tok/s au lieu de 45. Mêmes réponses qu'en 16 bits sur 25 questions de contrôle.
- Choix retenu dans `data/.ollama_placement.json`, remesuré après une mise à jour d'Ollama, un changement de modèle, de carte, de pilote ou de fenêtre de contexte ; les variables posées par l'utilisateur gardent la main. L'écran de chargement et la ligne « Ollama prêt » indiquent le placement.
- **Une seule fenêtre de contexte** (32 768 tokens, `llm.local.num_ctx`) pour tous les appels à `my_ai` : chaque étape demandait la sienne, et Ollama rechargeait le modèle à chaque changement (≈ 3,5 s sur un GPU intégré), en perdant la conversation déjà lue. Option 65 536 dans ⚙️ Réglages ; résumé glissant déclenché à la moitié de la fenêtre.
- **Ollama joint via 127.0.0.1** : sous Windows, « localhost » essayait d'abord l'IPv6, où Ollama n'écoute pas (≈ 2 s perdues par requête). Le reranker et le modèle d'embeddings se chargent depuis le cache, sans requête réseau.
- **Relance d'Ollama fiable** : le lanceur ferme aussi l'application bureau d'Ollama, qui relançait son propre serveur sans les variables du lanceur, et attend que le port soit rendu avant de lancer `ollama serve`.

## 🧭 Boucle d'outils — `core/chat_orchestrator.py`

- **Ollama ne relit plus toute la conversation à chaque tour** : l'état de la tâche (scratchpad) n'est plus réécrit dans le message système, chaque tour prolonge exactement le précédent, et l'objectif est abrégé à 300 caractères. Sur une vraie mission à deux outils (long ticket XML), les tours 2 et 3 relisaient tout le prompt (115 s et 138 s de lecture) ; ils n'en lisent plus que l'ajout (33 s et 14 s).
- **Synthèse dans la foulée** : la réponse finale prolonge le dernier tour (même message système, mêmes outils) au lieu de repartir d'un autre prompt : 73,6 s au lieu de 185,2 s sur une mission de 15 000 tokens, 41,4 s au lieu de 135,7 s pour une recherche web. Après une recherche suffisante, la synthèse suit directement l'outil, sans tour de rédaction jamais affiché (221 s au lieu de 375 s).
- **La boucle suit la demande** : une étape dont l'outil n'a rien donné est marquée ✗ et peut être retentée ; chaque bloc d'avancement rappelle l'objectif ; l'outil de document reste offert tant que le document demandé n'existe pas.
- **Document créé même sans résultats** : après deux recherches vides, le document demandé est rédigé avec les connaissances du modèle au lieu de reformuler sans fin ; un appel à Ollama en échec est refait une fois. Sur le banc de la boucle : document créé 61 fois sur 61 (27 sur 28 avant), en 14,5 s au lieu de 23 s.

## 🔍 Recherche internet — `models/internet_search.py` (réécrit)

- La recherche ne marchait presque plus (moteurs bloqués, instances SearXNG injoignables, articles Wikipédia sans rapport). Réécrite sans aucun appel au modèle (4 189 → 1 234 lignes) : **DuckDuckGo** (HTML), puis **Yahoo**, puis **Wikipédia** ; les 4 premières pages lues en parallèle, texte principal seulement ; sources numérotées et liens `[n]` cliquables.
- **Météo** par Open-Meteo, 7 jours, sans clé ; « aujourd'hui » et « demain » repérés d'après la date du lieu.
- **Trafic d'un client ordinaire** : HTTPS vérifié avec le magasin de certificats du système (`truststore`, utile derrière un proxy d'entreprise), User-Agent du projet, plus de contournement anti-robot (`cloudscraper` retiré) ; un moteur bloqué est mis en pause 15 min ; cache de 30 min.
- La requête écrite par le modèle est gardée, sans les années qu'il ajoute faute de connaître la date.
- **WebAgent** aligné sur la recherche du chat : il respecte la forme demandée (tableau, liste), cite ses sources, et son historique ne garde que la question et la réponse.

## 🧠 Mémoire

- **« Retiens que… » retient vraiment** : le modèle répondait « c'est noté » sans rien écrire. Un filet sûr à l'entrée du chat, du CLI et de l'API, plus l'outil `remember_fact` pour les autres formulations ; confirmation exacte (« C'est noté : tu t'appelles Sophie »), sans doublon ; une question n'est pas un fait.
- **Faits mémorisés dans toutes les réponses** : les plus proches du message, puis les plus récents, y compris après des outils et avec un document ou une image joints ; faits sur l'utilisateur distingués des consignes pour l'IA ; consigne de langue prioritaire.
- Fichiers et documents générés : les faits sur l'utilisateur seulement quand la demande parle de lui (« mon CV »).
- **Mémoire vectorielle** : un document ajouté deux fois est reconnu à coup sûr (identifiant tiré du contenu), et ses morceaux ne sont plus recopiés dans ChromaDB.

## 📄 Documents joints — `processors/ocr.py`, `processors/attachments.py`, `core/document_passages.py`, `core/passage_embeddings.py` (nouveaux)

- **PDF scannés lus par OCR** (RapidOCR, modèles ONNX fournis, hors ligne) : un scan n'est plus « vide ou illisible ».
- **Longs documents** : le texte n'est plus coupé à 8 000 caractères. Les documents joints disposent d'un quart de la fenêtre de contexte (≈ 8 000 tokens) ; au-delà, le modèle reçoit le début puis les passages les plus proches de la question (BM25 insensible aux accents, plus un score de sens multilingue, Granite Embedding 107M, téléchargé une fois en arrière-plan), et la sélection lui est signalée.
- **Réponse qui réclame le fichier** alors qu'il est dans le prompt (≈ 1 fois sur 30 avec qwen3.5:4b) : coupée avant affichage et redemandée une fois.
- **Pièces jointes des agents** (page Agents et Relay) : PDF, Word et Excel passent par le processeur de leur format ; un document illisible est signalé à l'agent au lieu de lui être envoyé en octets bruts.

## 🚀 Lancement — `utils/requirements_sync.py` (nouveau)

- **Dépendances d'un `git pull` installées au lancement** : les lignes de `requirements.txt` non satisfaites sont installées par pip, sans toucher au reste ; vérification refaite seulement quand le fichier change (`MY_AI_SKIP_DEPS_SYNC=1` la désactive).
- **`my_ai` recréé quand le Modelfile change** (à la main, par un `git pull` ou par ⚙️ Réglages) ; un modèle de base absent est d'abord téléchargé, avec une ligne de progression.

## 📱 Mobile Relay

- Le chat mobile **ne dépend plus de la fenêtre** : il passe par le service de chat, appli ouverte ou non, et s'affiche en direct dans la fenêtre avec un badge « Mobile ». Protocole et interface mobile inchangés.
- **QR code fiable** : chaque tunnel annoncé est vérifié depuis le PC, et seuls les joignables entrent dans le QR code (localhost.run annonçait une adresse muette).
- Les tunnels ssh n'écrivent plus de fichier `nul` dans le dossier de lancement.
- **Logo de l'appli** : le robot orange de la fenêtre remplace l'emoji 🤖 en haut à gauche, sur l'écran d'accueil et devant chaque réponse.

## 🔔 Notifications

- La notification du système et le toast d'une tâche planifiée montrent son résumé en **texte brut**, sans le Markdown de la sortie de l'agent.

## 🧩 Extension VS Code 1.3.8

- **Logo de l'appli** : le robot orange de la fenêtre remplace l'emoji 🤖 en haut à gauche du panneau, sur l'écran d'accueil et devant chaque réponse, et devient l'icône du Marketplace (1.3.8).
- Le mode agentique se présente comme My_AI seulement, sans comparaison à un autre outil, dans son prompt comme dans les docs (1.3.7).
- Rien ne change dans le fonctionnement ; détails dans `vscode_extension/CHANGELOG.md`.

## 🐛 Corrections

- **Deux réponses dans la même bulle** quand une synthèse était rejetée : le début de la synthèse est maintenant validé avant d'être affiché.
- **Identité et format de My_AI perdus** : plusieurs appels envoyaient leur propre prompt système, qui remplaçait le `SYSTEM` du Modelfile au lieu de le compléter (`core/modelfile.py`).
- **Tâches planifiées** : deux schedulers (fenêtre ou Relay, et runner Windows) pouvaient exécuter la même tâche ; le verrou n'est plus recréé après sa libération (`core/scheduler.py`).
- **Débat** : la fin de chaque tour, sauf le dernier, n'était jamais envoyée, téléphone compris (`relay/agent_relay.py`).
- **Moniteur de ressources** : depuis Ollama 0.40, le modèle tourne dans `llama-server`, dont le CPU et la RAM échappaient au moniteur (`interfaces/resource_monitor.py`).

## 🗑️ Retiré

- L'interface Tk : `interfaces/gui/`, `interfaces/agents/`, `gui_modern.py`, `agents_interface.py`, `workflow_canvas.py`, `modern_styles.py` et l'assistant Tk (≈ 30 700 lignes). Les fonctions de `interfaces/onboarding.py` restent.
- `launch_unified.py --ui tk` (`--ui web` reste accepté).

#### Autres changements

- Version du projet → **9.0.0** (`config.yaml`, lanceurs `launch.bat` / `launch.sh` / `launch_unified.py`, `clean_project.bat`, API REST, exports de conversation, scheduler, workflows, `CustomAIModel`, en-têtes de docs).
- Dépendances : ajoutées `pywebview`, `pythonnet` (Windows), `truststore` et `rapidocr` ; retirées `customtkinter`, `tkinterdnd2`, `tkinterweb`, `pygments`, `cloudscraper` et `streamlit`, que rien n'importait ; `PyMuPDF` 1.24.3 au moins. Les nouvelles s'installent au lancement suivant.
- `main.py --mode gui` ouvre la fenêtre web, sans configurer Ollama, comme avant ; `launch.sh` n'exige plus tkinter.
- Tests : `test_advanced_features.py`, qui ne pouvait pas échouer et écrivait dans les vraies données de l'appli, est remplacé par `test_rlhf_manager.py` et `test_compression_monitor.py` (`test_features.bat` supprimé). Nouveaux : chat (`test_chat_service.py`, `test_chat_synthesis.py`, `test_scratchpad.py`, `test_context_window.py`, `test_stream_stats.py`), Ollama (`test_ollama_placement.py`, `test_ollama_restart.py`, `test_modelfile_sync.py`, `test_modelfile_prompt.py`), documents (`test_ocr.py`, `test_pdf_processor.py`, `test_document_passages.py`, `test_passage_embeddings.py`, `test_document_context.py`, `test_attachment_refusal.py`, `test_document_forgetting.py`, `test_agent_attachments.py`), mémoire (`test_memory_chat.py`, `test_knowledge_base_facts.py`, `test_generation_memory.py`), recherche (`test_internet_search.py`, `test_web_agent.py`), fenêtre (`test_desktop_*.py`, `test_main_gui.py`), `test_relay_tunnels.py`, `test_requirements_sync.py` ; Vitest pour l'interface. Les tests de Tk sont retirés, ce qu'ils vérifiaient d'utile est porté.
- Documentation : README, ARCHITECTURE, AGENTS_GUI, ARTIFACTS_PREVIEW, INSTALLATION, USAGE, FAQ, CODEBASE, GUI_RLHF_FEEDBACK, INTERNET_SEARCH, OPTIMIZATION, AGENTS, MEMORY et les autres guides.
- Outils de développement : `frontend/scripts/` (Playwright) et `tools/interface_web/` (serveur de démonstration sans Ollama).

---

# 🚀 Version 8.1.0 — Génération de documents & aperçu natif (25 Septembre 2026)

### Des documents Word, PDF, PowerPoint et Excel produits en local, modifiables, et affichés à côté du chat

Jusqu'ici, « génère moi un docx sur les baleines » ne produisait aucun fichier : aucun outil n'exposait le générateur de documents au chat, et celui-ci écrivait la requête brute. Le modèle local rédige désormais le contenu, quatre backends le mettent en forme, les pièces jointes se modifient sur une copie, et l'aperçu s'ouvre au format natif dans le volet latéral — sur le **GUI desktop** comme sur le **mobile Relay**.

## 📝 Génération de documents — `generators/document_generator.py` (réécrit), `generators/markdown_document.py` (nouveau)

- Outil MCP **`generate_document`** : le LLM rédige le corps en Markdown dans un appel dédié ; un parseur maison le découpe en blocs (titres, listes imbriquées, tableaux, code, citations) ; un backend par format le rend.
- **docx** (python-docx) : titres, listes, tableaux stylés, code tramé, pied de page numéroté, sommaire `TOC` dès 3 titres. **pdf** (reportlab) : styles, tableaux à en-tête coloré, numérotation. **pptx** (python-pptx) : couverture, une diapo par section, tableaux natifs, découpe au-delà de 9 puces. **xlsx** (openpyxl) : un onglet par tableau, en-tête figé et filtre, nombres convertis. Plus md, txt, csv et html.
- **Markdown dans les cellules** : gras, italique et code sont restitués dans tous les formats ; les `**` n'apparaissent plus dans les tableaux.
- Sortie dans `outputs/documents/`. Chemin non streamé (`_handle_document_generation()`) corrigé : un `await` manquant renvoyait une coroutine jamais exécutée.

## ✏️ Modification des pièces jointes — `generators/document_editor.py` (nouveau)

- Outil MCP **`edit_document`** : `replace_text`, `append_markdown`, `replace_section`, `delete_paragraph`, `set_cell`, `append_row`, `append_slide`. Noms d'actions et de champs normalisés (les synonymes des petits modèles sont acceptés).
- **Le fichier d'origine n'est jamais touché** : la copie est écrite dans `outputs/documents/<nom>_modifie.<ext>`, avec un compteur si elle existe déjà.
- Remplacement **run par run** : la mise en forme d'une occurrence est conservée. Un PDF, non modifiable en place, est régénéré, et la réponse le dit.

## 📽 PowerPoint en lecture — `processors/pptx_processor.py` (nouveau)

- Extraction par diapositive : titre, puces avec leur niveau, tableaux, notes du présentateur. Les modèles `.potx` sont lus aussi (type de contenu corrigé en mémoire).
- Branché partout où les autres documents le sont : glisser-déposer, menu 📎 (entrée « 📽 PowerPoint »), contexte du modèle, page Agents, indexation `@codebase`, Relay et extension VS Code (1.3.6).
- Résolution des chemins OneDrive extraite dans `processors/path_resolution.py`, partagée avec `DOCXProcessor`.

## 🧭 Routage & orchestration — `core/chat_orchestrator.py`, `core/ai_engine.py`

- **Recherche puis document** : après une recherche, la synthèse forcée ne coupe plus le plan quand un document est demandé (`_wants_document()`), et les résultats sont transmis au rédacteur (`_remember_research()`).
- **Synthèse naturelle conservée** : `generate_document` renvoie le plan du document, que le modèle résume sans l'inventer ; une confirmation de secours n'apparaît que si la synthèse échoue.
- **Document annoncé sans être créé** : quand le modèle répond « Je vais créer le document… » sans appeler l'outil, l'orchestrateur le relance une fois (`_announces_without_acting()`), sans doubler le texte déjà affiché. Le prompt système demande d'appeler l'outil sans annonce préalable.
- **« Tableau » n'est plus une image** : « génère moi un tableau excel » partait en génération d'image. Seul, le mot désigne un tableau de données ; il ne vaut peinture qu'avec un style pictural (« impressionniste », « à l'huile »…). Même règle dans le classifieur de repli (`models/linguistic_patterns.py`).

## 🎨 Aperçu des documents — `interfaces/gui/artifacts_panel.py`, `interfaces/artifacts.py`, `interfaces/document_preview.py` (nouveau)

- Les documents produits deviennent des artifacts : bouton **« 🔍 Aperçu »** sous la réponse, bouton **📂** pour ouvrir le fichier dans son application.
- **Ouverture automatique** du volet à la fin d'une réponse qui produit un document ou un artifact HTML ; jamais au rechargement d'une conversation.
- **Format natif** : docx, pptx et xlsx dans les visionneuses de l'Explorateur Windows (`IPreviewHandler`, `interfaces/gui/_preview_handler.py`, thread STA dédié pour ne pas figer l'interface) ; PDF dans le lecteur d'Edge. Rendu HTML de repli sans Office ni Edge.
- **Écran à 125 %** : l'aperçu apparaissait décalé et rogné. La racine Tk n'étant pas DPI-aware, Windows imposait à la fenêtre embarquée un DPI virtualisé ; elle est désormais accueillie dans une fenêtre hôte DPI par écran (`interfaces/gui/_dpi_host.py`).
- **Edge embarqué** (`interfaces/gui/_edge_embed.py`) : le `msedge.exe` lancé n'est qu'un lanceur ; l'instance est maintenant identifiée par son profil. Fin des processus Edge qui survivaient à la fermeture et des fenêtres d'autres applications Chromium capturées dans le volet.

## 🔗 Chemins cliquables — `utils/path_links.py` (nouveau), `interfaces/gui/markdown_formatting.py`

- Les chemins de fichiers et de dossiers des réponses s'affichent en gras, bleu, souligné ; un clic ouvre leur emplacement dans l'explorateur, fichier sélectionné. Seuls les chemins qui existent sur le disque deviennent cliquables, et les lecteurs réseau ne sont jamais sondés.

## 📱 Mobile Relay

- Événement WebSocket **`ai_document`** chiffré (AES-256-GCM, comme `ai_image`) : aperçu ouvert automatiquement dans la modale et bouton **💾** de téléchargement. Même ouverture automatique pour les artifacts HTML.

## 🧩 Extension VS Code 1.3.6

- Les fichiers PowerPoint (`.pptx`, modèles `.potx`) se joignent avec le bouton **+** — ils manquaient au sélecteur de fichiers — ou comme fichier actif. Nécessite My_AI 8.1.0 côté hôte : les versions antérieures refusent l'upload.
- Extension **bumpée 1.3.5 → 1.3.6** ; détails dans `vscode_extension/CHANGELOG.md`.

#### Autres changements

- Version du projet → **8.1.0** (`config.yaml`, lanceurs `launch.bat` / `launch.sh` / `launch_unified.py`, `clean_project.bat`, API REST, exports de conversation, scheduler, workflows, en-têtes de docs).
- Nouveaux tests : `tests/test_markdown_document.py`, `test_document_generator.py`, `test_document_editor.py`, `test_document_routing.py`, `test_pptx_processor.py`, `test_document_preview.py`, `test_native_preview.py`, `test_edge_embed.py`, `test_path_links.py`.
- Nouvelle doc : [docs/DOCUMENT_GENERATION.md](DOCUMENT_GENERATION.md). Mises à jour : README, ARTIFACTS_PREVIEW, ARCHITECTURE, USAGE, FAQ, INSTALLATION, IMAGE_GENERATION, CODEBASE, AGENTS_GUI, FILE_GENERATION.
- Aucune nouvelle dépendance : python-docx, reportlab, python-pptx et openpyxl étaient déjà requis ; `comtypes` (aperçu natif) est installé sous Windows avec `pyttsx3`.

---

# 🚀 Version 8.0.0 — Slash commands & contexte @codebase (26 Juin 2026)

### Des prompts réutilisables, un dossier projet toujours en tête, et une foule de confort au quotidien

Version **majeure**. Deux grandes nouveautés structurantes : une **bibliothèque de prompts** avec des **slash commands** (une commande courte `/code …` se transforme en prompt détaillé à l'envoi), et l'**attache d'un dossier entier en `@codebase`** — l'IA garde ce contexte projet **en permanence** pour toutes les questions du workspace (RAG persistant). S'y ajoutent une **command palette `Ctrl+K`**, l'**édition + regénération de message avec branchement**, des **citations web cliquables**, des **notifications desktop**, et une grosse passe sur l'**extension VS Code** (menu `@`, bouton STOP, garde-fou agentique). Le tout **100% local**, sur les trois surfaces (**GUI desktop · mobile Relay · extension VS Code**).

## ⚡ Slash commands — bibliothèque de prompts

Tapez une **commande courte** (`/code un jeu de morpion`) ; l'IA reçoit un **prompt d'ingénierie complet**. Les slash commands ne sont plus du simple texte pré-rempli : ce sont des **wrappers de prompt engineering** dont le contenu détaillé est substitué **à l'envoi**, tandis que la bulle de chat continue d'afficher la commande courte.

#### 🧩 Modèle & expansion — `core/prompt_library.py`

- **`PromptLibrary`** : modèle de templates persistés en JSON (`data/prompt_templates.json`, écriture atomique), seedé au 1ᵉʳ lancement avec **6 commandes par défaut** : `/code`, `/résume`, `/traduis`, `/explique`, `/corrige`, `/reformule`.
- **Placeholder `{arguments}`** : `expand("/code un jeu de morpion")` repère la commande, injecte le texte saisi à la place de `{arguments}` dans le `content` du template (ou l'ajoute à la suite si le template n'a pas ce placeholder) et renvoie le **prompt détaillé** envoyé au modèle. Texte sans commande connue → renvoyé tel quel.
- **`_sync_builtins()`** : migre en douceur le contenu des commandes **builtin** existantes vers la dernière version du code (ex. ancien format `{texte}` → wrapper `{arguments}`) **sans toucher** aux templates personnalisés ni aux commandes supprimées/éditées par l'utilisateur.
- Couvert par `tests/test_prompt_library.py`.

#### 🖥️ Autocomplétion & gestion (GUI) — `interfaces/gui/slash_commands.py`, `interfaces/gui/prompts_panel.py` (nouveaux)

- **Autocomplétion « / »** : taper `/` en **tout début** de saisie ouvre un menu déroulant des slash commands (`Toplevel(overrideredirect)` non focusable, mêmes fondations que les menus « + »). Navigation **clavier** (↑/↓, Entrée/Tab, Échap) ou souris ; sélection = insertion de `/commande ` (vous tapez ensuite votre texte). Actif sur les **deux** zones de saisie (chat principal **et** écran d'accueil).
- **Expansion à l'envoi** : au `send`, le texte est passé par `PromptLibrary.expand()` → l'IA reçoit le prompt détaillé, la bulle garde la commande courte.
- **Fenêtre « 📚 Prompts »** (`prompts_panel.py`) : créer, nommer, éditer et supprimer ses templates (CRUD complet, même pattern éprouvé que `memory_panel`/`settings_panel`). Bouton **📚 Prompts** ajouté à la sidebar.

#### 📱 Mobile (Relay) & 🧩 VS Code

- **Relay** — nouvel endpoint **`GET /api/prompts`** (chiffré E2EE) ; `relay/static/app.js` + `style.css` ajoutent l'**autocomplétion slash** sur mobile, avec **expansion côté hôte** à l'envoi.
- **VS Code** — autocomplétion `/` dans le chat de l'extension (templates récupérés via le canal Relay chiffré) **et** expansion à l'envoi côté hôte (la bulle garde la commande courte). Voir `vscode_extension/CHANGELOG.md` (1.3.0 → 1.3.1).
- `.gitignore` : `data/prompt_templates.json` (données locales par utilisateur).

> Détails : [docs/PROMPT_LIBRARY.md](PROMPT_LIBRARY.md).

## 📁 Attache de dossier « @codebase » — contexte projet persistant (RAG)

Attachez un **dossier entier** (codebase ou dossier de docs) à un workspace : l'IA le garde **disponible en permanence** comme contexte, sans re-glisser les fichiers à chaque question. Façon **`@codebase`**.

#### 🗂️ Indexeur incrémental — `core/folder_indexer.py` (nouveau)

- **`FolderIndexer`** : indexe un dossier dans la collection dédiée **`codebase`** de `VectorMemory`, chaque chunk étiqueté `workspace_id` / `folder_path` / `file_path` → **filtrable et purgeable** par dossier ou par workspace.
- **100% local, zéro nouveau pipeline** : réutilise les **processeurs de fichiers existants** (PDF/DOCX/Excel/code/texte) et `VectorMemory.split_into_chunks` + l'embedding partagé.
- **Indexation incrémentale** : un **manifeste par workspace** (`folder_index.json`) garde `mtime`+`taille`+`hash` de chaque fichier ; au réindex, seuls les fichiers **nouveaux/modifiés** sont retraités, les **supprimés** sont purgés (et un saut de version de schéma force un réindex complet). Chemin rapide mtime/taille, repli sur le hash (évite un ré-embedding après un simple `git checkout`).
- **Respecte `.gitignore`** (via `pathspec` si dispo, sinon un matcher `.gitignore` intégré) et **exclut** d'office `node_modules/`, `.git/`, `__pycache__/`, `.venv/`, `dist/`, `build/`… ; saute les fichiers > 2 Mo (binaires/dumps).
- **Recherche filtrée par `workspace_id`** (réutilise le reranking **CrossEncoder** de `VectorMemory`) : changer de workspace change le contexte projet actif. `index_single_file` permet d'attacher **un** fichier ciblé sans indexer tout son dossier.

#### 🔌 Branchement sur le chat — `core/ai_engine.py`

- **`get_folder_indexer()`** (paresseux) + outil MCP **`search_codebase`** exposé au LLM.
- **`_inject_codebase_context()`** : **RAG au moment de la question** — les passages pertinents du dossier attaché sont injectés dans le system prompt avant génération.
- **`_try_codebase_direct_answer()`** : **court-circuit déterministe** pour les questions *sur* le dossier (chemin, liste de fichiers…) → réponse fiable sans dépendre d'un appel d'outil.

#### 🖥️ GUI · 📱 Mobile · 🧩 VS Code

- **GUI desktop** — section repliable **« 📁 Dossiers du projet »** dans la sidebar (`interfaces/gui/sidebar.py`) : **attacher / réindexer / détacher** un dossier avec **barre de progression** ; entrée **« 📁 Dossier (codebase) »** ajoutée au menu **« + »** (`interfaces/gui/base.py`).
- **VS Code** — menu **`@`** (fichiers/dossiers du workspace, cf. ci-dessous), commandes *Attach Folder as @codebase* / *Re-index @codebase Folder* (palette + clic droit sur un dossier de l'Explorateur). Un **seul contexte `@codebase` partagé par projet VS Code** (clé = racine du workspace).
- **Relay** — `handle_codebase_message()` (attache/réindex/détache/statut) + `_resolve_vscode_workspace()` côté serveur, sur le canal WebSocket chiffré.
- Couvert par `tests/test_folder_indexer.py`.

> Détails : [docs/CODEBASE.md](CODEBASE.md).

## 🎹 Command palette (Ctrl+K) & raccourcis clavier — `interfaces/gui/command_palette.py` (nouveau)

- **`Ctrl+K`** ouvre une **palette de commandes** (recherche filtrante au clavier) listant les actions principales : nouveau chat, effacer, sauvegarder, barre latérale, navigation d'onglets, Relay, Réglages, Mémoire, Prompts, exports (MD/HTML/PDF), Aide.
- **Raccourcis globaux** bindés sur la fenêtre racine : `Ctrl+N` (nouveau chat), `Ctrl+L` (effacer), `Ctrl+S` (sauver), `Ctrl+B` (sidebar), `Ctrl+R` (Relay), `Ctrl+,` (Réglages), `F1` (Aide)…
- **Mixin autonome** : chaque action est résolue via `getattr` → une action absente est simplement masquée, jamais d'erreur.
- **Correctif** : survol qui clignotait et clic sans effet (gestion du focus/hover du menu) corrigés.

## ✏️ Édition & regénération de message avec branchement — `interfaces/gui/message_editing.py` (nouveau)

- Sous chaque **message envoyé**, un bouton **« Modifier »** permet de réécrire la demande puis de **regénérer** la réponse.
- **Branchement façon ChatGPT** : l'ancienne version est **conservée**, navigation **‹ k/n ›** entre les variantes d'un même tour. Éditer un message en milieu de conversation **tronque/remplace** l'aval (l'utilisateur est prévenu avant).
- Modèle de données léger (`_turn_branches`) ; rendu reconstruit via `add_message_bubble(..., instant=True)` (même chemin que le chargement de session).

## 🔗 Citations inline numérotées et cliquables (web & RAG) — `utils/citations.py` (nouveau)

- Après une **recherche web**, les sources sont **numérotées** (`[1]`, `[2]`, …) et le modèle place des **marqueurs `[n]` inline** après les affirmations issues d'une source (system prompt mis à jour dans `models/mixins/internet_search.py`, avec garde-fou « n'invente jamais de numéro »).
- `utils/citations.py` : `extract_sources` (liens Markdown + URLs nues, dédupliqués), `build_numbered_sources` (bloc cliquable), `parse_citation_map` (`{n: url}`).
- **Desktop** — `_apply_inline_citations()` (`interfaces/gui/markdown_formatting.py`) tague chaque `[n]` (corps **et** liste de sources) en lien cliquable bleu souligné ; **mobile** — même rendu cliquable dans `relay/static/app.js`. Dégradation propre sans bloc de sources.

## 🔔 Notifications desktop (fin de tâche agent) — `utils/desktop_notify.py` (nouveau)

- `notify_desktop()` : notification **système native** (backends **winotify** puis **plyer**, 100% local, jamais d'exception — repli `False` → notification in-app).
- Émise à la **fin d'une tâche agent longue** (`interfaces/agents/execution.py`) : l'utilisateur est prévenu même s'il a basculé sur une autre fenêtre.

## 🧩 Extension VS Code — menu « @ », bouton STOP, garde-fou agentique

- **Menu `@`** (1.3.4 → 1.3.5) : taper `@` liste les **fichiers/dossiers du workspace** (façon Copilot/Claude). Sélectionner un **fichier** l'attache au prochain message ; un **dossier** l'attache en **`@codebase` persistant** (indexé côté hôte). **Navigation dans les dossiers**, attache de fichier **fiable** (canal d'indexation au lieu d'un upload HTTP → fin des erreurs `fetch failed`), **contexte unifié** par projet. Dossiers lourds exclus (`node_modules`, `.git`, `dist`, `.venv`…).
- **Bouton STOP** (1.3.2) : pendant une génération, le bouton d'envoi devient un **Stop** (identique au mobile) ; un clic interrompt **tout** le tour côté hôte — génération LLM **et** boucle d'outils agentique (appels en attente compris).
- **Garde-fou anti-boucle agentique** (`fix(agentic)`) : détection des **réécritures répétées du même fichier** pour éviter qu'un agent ne tourne en rond. Couvert par `tests/test_agentic_loop_guard.py`.
- **Correctif libellés** : le dialogue natif d'ouverture de fichier (« + ») n'affiche plus de clés brutes (`openDialog.openLabel`…) mais les libellés **localisés** (FR/EN).
- Extension **bumpée 1.3.0 → 1.3.5** ; détails dans `vscode_extension/CHANGELOG.md`, `vscode_extension/README.md` / `README.fr.md`.

## 🐛 Correctifs & divers

- **Relay** : **arrêt propre** à la fermeture de l'application — plus de fenêtre de terminal figée (`relay/relay_server.py`, couvert par `tests/test_relay_shutdown.py`).
- **GUI** : la section sidebar **« Dossiers du projet »** se déplie/replie désormais correctement.
- **Aide** : le bouton **Aide** ouvre maintenant une **popup d'aide projet** structurée (Chat, Éditer & regénérer, Pièces jointes, Recherche web & citations, Agents, Autres fonctions) **au lieu** d'une bulle de chat.

#### Autres changements

- Version du projet → **8.0.0** (`config.yaml`, `launch_unified.py`, en-têtes de docs).
- Nouveaux tests : `tests/test_prompt_library.py`, `tests/test_folder_indexer.py`, `tests/test_agentic_loop_guard.py`, `tests/test_relay_shutdown.py`.
- Nouvelles docs : [docs/PROMPT_LIBRARY.md](PROMPT_LIBRARY.md), [docs/CODEBASE.md](CODEBASE.md).

---

# 🧠 Version 7.9.0 — Mémoire & Recherche globale (24 Juin 2026)

### Retrouver n'importe quel échange passé, et reprendre le contrôle total sur ce que l'IA sait de vous

Deux grandes nouveautés, **100% locales** : une **recherche sémantique globale** qui fouille *toutes* vos conversations d'un coup, et une fenêtre **🧠 Mémoire** qui vous laisse **voir, éditer et supprimer** ce que l'IA a mémorisé de vous — les faits structurés (SQLite) **et** les entrées vectorielles (ChromaDB). Aucune donnée ne quitte votre machine ; vous décidez de ce qui reste.

## 🔎 Recherche globale cross-conversations — `core/conversation_search.py` (nouveau)

Jusqu'ici la recherche de l'historique se limitait à la conversation courante. Désormais, une **recherche sémantique** balaie **l'ensemble de vos workspaces/sessions** d'un seul coup, et vous emmène directement au bon message.

- **Couche de recherche dédiée** `ConversationSearch` : interroge **toutes** les conversations sauvegardées en réutilisant l'**index ChromaDB existant** (collection `conversations`) et l'**embedding partagé** (`core/shared.py`) — **aucun second pipeline d'embedding** n'est créé.
- **Indexation incrémentale** : un manifeste `memory/vector_store/conversation_index.json` mémorise le `last_modified` de chaque workspace déjà indexé. À chaque réindex, seuls les workspaces **nouveaux ou modifiés** sont retraités, et les workspaces **supprimés** sont purgés de l'index. Un numéro de schéma force une réindexation complète quand la logique d'indexation évolue.
- **Indexe chaque message non vide** — utilisateur **et** assistant, **sans aucune limite de longueur** — pour ne jamais brider une recherche (les types techniques comme les placeholders d'image sont ignorés).
- **Recherche hybride** : plus proches voisins sémantiques **+ reranking CrossEncoder** (si dispo) pour la finesse, **+ filet lexical mot-exact sur tout le corpus** qui garantit qu'un message contenant littéralement les mots cherchés n'est **jamais manqué** (insensible à la casse, toutes langues), **+ seuil de pertinence** qui élimine le bruit hors-sujet.
- **Post-filtres** optionnels : par **rôle** (utilisateur / assistant), par **mot-clé exact**, par **date** (`since`).
- **Section « 🔎 Recherche globale » dans la sidebar** (`interfaces/gui/sidebar.py`) : barre de recherche, bouton **🔄 Réindexer**, liste de résultats (icône rôle + nom de session + extrait). Recherche lancée en arrière-plan (thread) pour ne pas figer l'UI.
- **Ouverture + surlignage** : un clic sur un résultat **ouvre la conversation source** et **surligne le passage trouvé** (mots de la requête, ou message entier en recherche purement sémantique), avec défilement automatique jusqu'au passage. Le surlignage **disparaît au clic**, comme une vraie sélection.
- **Câblage** : exposée via `AIEngine.get_conversation_search()` (paresseux), réutilise le `SessionManager` et la `VectorMemory` partagés. Couverte par `tests/test_conversation_search.py`.

## 🧠 Mémoire — voir / éditer / supprimer ce que l'IA sait (argument confidentialité)

L'IA mémorise des choses sur vous dans **deux** stores locaux : des **faits structurés** (`core/knowledge_base_manager.py`, SQLite) et une **mémoire vectorielle** (`memory/vector_memory.py`, ChromaDB — collections `documents` et `conversations`). Cette version ajoute une **fenêtre dédiée** pour en reprendre le **contrôle total**, avec de **vraies** opérations CRUD (aucun mock, aucune suppression simulée).

#### 🗂️ CRUD bas niveau sur la mémoire vectorielle — `memory/vector_memory.py`

- Nouvelles méthodes génériques par collection (`document` / `conversation`) : `list_entries` / `get_entry` / `count_entries` (pagination native ChromaDB), `update_entry` (**ré-embarque** le texte modifié), `delete_entry` (**vraie suppression** `collection.delete`). Interroge **directement ChromaDB** (le dictionnaire en mémoire n'est pas persistant) et **déchiffre** les entrées si le chiffrement AES-256 est actif.

#### 🔗 Couche d'accès unifiée — `core/memory_store.py` (nouveau)

- `MemoryStore` : une **façade homogène** au-dessus des deux stores (testable sans GUI), exposée par `AIEngine.get_memory_store()` (paresseux). Lister / paginer / filtrer / éditer / supprimer faits **et** vecteurs via une seule API.
- **Suppression durable des entrées de conversation** : la collection `conversations` étant **reconstruite** depuis les workspaces, une suppression directe réapparaîtrait au réindex. En mode **« à la source »**, `MemoryStore` supprime/édite le **message d'origine** dans le workspace **puis relance un réindex incrémental** → la modification est **définitive**.

#### 🖥️ Fenêtre « 🧠 Mémoire » — `interfaces/gui/memory_panel.py` (nouveau)

- **3 onglets** : **Faits** (SQLite) · **Documents** (chunks vectoriels) · **Conversations** (index de recherche).
- **Recherche** + **filtre par catégorie** (faits), **pagination**, **provenance** affichée par entrée (source/confiance pour les faits ; session · rôle · horodatage pour les conversations ; nom de document · chunk pour les documents).
- **Édition inline** (✏️) et **suppression** (🗑️) avec **dialogue de confirmation** stylé comme la confirmation MCP existante. Pour les conversations, une case **« Supprimer aussi le message d'origine »** pilote la suppression durable.
- **Remplace** l'ancienne mini-section « Connaissances » de la sidebar par un bouton **« 🧠 Mémoire »** : un seul endroit, plus complet (faits **et** vecteurs), zéro doublon.
- Chargements ChromaDB et réindex exécutés en **thread** (UI non bloquée). Couvert par `tests/test_memory_store.py` (vrais SQLite + ChromaDB) ; le CRUD bas niveau est couvert par `tests/test_vector_memory.py`.

> Détails : [docs/CONVERSATION_SEARCH.md](CONVERSATION_SEARCH.md) et [docs/MEMORY.md](MEMORY.md).

---

# 🎨 Version 7.8.0 — Génération d'images locale (19 Juin 2026)

### La symétrie multimodale est complète : l'IA *voit* ET *dessine*

My_AI gérait déjà l'**entrée vision** (décrire une image via Ollama `minicpm-v`/`llava`). Cette version ajoute la **sortie image** : demandez « *génère une image de…* » et l'IA produit l'image, l'affiche dans le chat (desktop **et** mobile) et la sauvegarde dans `outputs/`. Le tout **100% local**.

## 🖼️ Backend Stable Diffusion local — `models/image_generation.py` (nouveau)

- **Backend configurable** (`config.yaml` → `image_generation:`) calqué sur le pattern Ollama de `LocalLLM` : on parle à un service Stable Diffusion **local en HTTP**.
  - **`automatic1111`** (défaut, recommandé) : API AUTOMATIC1111 / **Forge** WebUI (`/sdapi/v1/txt2img`), démarrée avec `--api`. Forge + `--medvram` conseillé sur **6 Go VRAM** ; coexiste avec Ollama via services séparés.
  - **`comfyui`** : API ComfyUI (workflow txt2img par graphe, `/prompt` + `/history`).
  - **`diffusers`** : pipeline Python en process (optionnel) — détection automatique de device **tous GPU** : NVIDIA/AMD (CUDA/ROCm), **Apple Silicon** (MPS), **Intel Arc** (XPU), **DirectML** (Windows), repli **CPU** universel.
  - **`auto`** : essaie `automatic1111` puis `comfyui` puis `diffusers`.
- **Dégradation propre** : si aucun backend n'est joignable, message clair expliquant comment en lancer un (exactement comme le fallback Ollama existant) — **aucun crash**.
- **Indicateur de progression** : poll `/sdapi/v1/progress` (A1111) / `/history` (ComfyUI) → barre d'avancement dans l'UI (génération = opération lourde).
- **Aucune dépendance ajoutée** au socle : les backends HTTP n'utilisent que `requests` (déjà présent) ; `diffusers` reste optionnel.

## 🎯 Détection d'intention & routage

- Nouvelle intention **`image_generation`** dans `models/linguistic_patterns.py` (« génère/dessine/crée une image/illustration/logo… »), **distincte** de la génération de code et de l'**analyse** d'image (vision) qui reste intacte.
- Routage dans `core/ai_engine.py` (`process_query_stream` et `process_query`) : court-circuit prioritaire sur MCP, extraction du prompt pictural, callbacks `on_image` / `on_image_progress`.

## 🖥️ Affichage desktop & 📱 mobile (E2EE)

- **Desktop** — l'image générée s'affiche **dans la même bulle** que le texte « Voici l'image générée… » (une seule icône 🎨), avec aperçu **cliquable** (ouverture en taille réelle). Le rendu **`**gras**`** du message est interprété dans la bulle.
- **Contexte LLM** — la génération est inscrite dans l'historique du modèle local : si on demande ensuite « de quoi on a parlé ? », l'IA **sait** qu'elle a généré une image.
- **Mobile (Relay)** — l'image transite **chiffrée AES-256-GCM** : `relay/relay_server.py` `_broadcast_image()` l'envoie dans un événement WS `ai_image` via `encrypt_json()` (même enveloppe E2EE que les pièces jointes) ; `relay/static/app.js` l'affiche en `data:` URI (**jamais en clair sur le réseau**).

## ⚙️ Installation automatique (zéro config) — `models/comfyui_manager.py` (nouveau)

Par défaut (`image_generation.auto_setup: true`), **rien à installer manuellement** : à la **première** demande d'image sans backend détecté, My_AI télécharge et lance automatiquement **ComfyUI portable** (Windows/NVIDIA, **Python + CUDA embarqués** — n'altère pas l'environnement de My_AI), récupère un **modèle par défaut** (SD-Turbo) et bascule dessus. Même esprit que le téléchargement auto de cloudflared pour le tunnel.

## ✨ Expérience de génération (animation, STOP, annulation)

- **Animation « 🎨 Génération de l'image en cours… »** dans une bulle dédiée (points + **% de progression**, et **% de téléchargement** pendant l'auto-installation).
- Le **bouton STOP reste actif** pendant toute la génération (comme un message en cours d'écriture) ; le message **se finalise** seulement à la fin, puis l'**image s'affiche** directement dans le chat.
- **Annulation conjointe** : un clic sur STOP arrête le **message ET la génération** (interruption propagée au backend : `/sdapi/v1/interrupt` A1111, `/interrupt` ComfyUI, `_interrupt` diffusers) — y compris pendant le téléchargement de l'auto-installation.

> Détails, installation des backends et compromis VRAM : [docs/IMAGE_GENERATION.md](IMAGE_GENERATION.md).

---

# 🎨 Version 7.7.0 — Artifacts live & Scheduler proactif (18 Juin 2026)

### Voir le rendu en direct, et laisser l'IA travailler toute seule

Deux grandes nouveautés : un **panneau Artifacts** qui affiche le rendu **live** du HTML/CSS/SVG généré par l'IA (façon *Claude Artifacts*), et un **scheduler proactif** qui exécute vos agents et workflows **automatiquement, de façon récurrente** (type cron). Le tout **100% local**.

## 🎨 Aperçu Artifacts (HTML / CSS / SVG)

Quand l'IA produit du HTML/CSS/SVG, un volet de **prévisualisation live** s'ouvre à côté du chat — sur le **GUI desktop** et sur le **mobile Relay**.

#### Desktop — `interfaces/gui/artifacts_panel.py`, `interfaces/gui/_edge_embed.py` (nouveaux)

- Bouton **« 🔍 Aperçu »** sous chaque réponse IA contenant un artifact rendable.
- **Rendu Chromium EXACT via Edge `--app` embarqué** : la fenêtre Edge est ré-parentée dans un volet redimensionnable (Win32 `SetParent`, barre de titre masquée) — **sans aucune dépendance Python supplémentaire** (réutilise Edge/WebView2 déjà installés).
- **Replis automatiques** : `tkinterweb` (pur Python, rendu approximatif) puis code source + bouton 🌐. L'embarquement exact est Windows-only.
- Bulles IA **responsives** : hauteur recalculée au redimensionnement du volet.

#### Mobile (Relay) — `relay/static/app.js`

- Aperçu via **`<iframe sandbox>`** (`srcdoc`, sans `allow-same-origin`) : isolation forte, **aucune requête réseau** ; bouton **« 🌐 »** pour ouvrir dans un onglet via un `Blob` local.

#### Détection partagée — `interfaces/artifacts.py` (nouveau)

- Réutilise les blocs de code Markdown : rend `html` / `svg` (ou contenu ressemblant à du HTML/SVG), ignore JSON/Python/etc. La logique JS du mobile est un miroir exact.

> Détails et compromis du moteur : [docs/ARTIFACTS_PREVIEW.md](ARTIFACTS_PREVIEW.md).

## 📅 Scheduler proactif (tâches planifiées)

Jusqu'ici l'assistant était **réactif** : vous lanciez chaque agent, workflow ou débat à la main. Cette version ajoute un **planificateur** (type cron) qui exécute vos agents **automatiquement et de façon récurrente**, puis vous notifie du résultat — sans réimplémenter l'exécution (elle est déléguée à l'`AgentRelayService` existant).

> Exemples : « chaque matin à 8h, WebAgent sur l'actu IA et résume », « tous les lundis, audit sécurité du dossier X », « toutes les heures, surveille … ».

#### 🧠 SchedulerService — `core/scheduler.py` (nouveau)

- **Boucle de thread maison** (daemon) qui vit tant que le **GUI** ou le **Relay** est lancé — 100% local, **aucun service système**.
- **Délègue l'exécution** à `relay/agent_relay.py` (`run_workflow` / `run_debate`) : single / séquentiel / parallèle / DAG / débat, via un *emit-collector* qui reconstruit le rapport final.
- **Persistance JSON** `data/scheduled_tasks.json` (écriture atomique, cohérent avec `data/custom_agents.json`) ; rapports `.md` dans `outputs/scheduled/`.
- **Plannings** : quotidien (`HH:MM`), hebdomadaire (jours + `HH:MM`), intervalle, **cron** (via `croniter`, optionnel — les presets fonctionnent sans).
- **Tâches manquées** (app fermée à l'heure prévue) : exécutées une fois au prochain démarrage si dans la fenêtre `catch_up_window_hours` et si `run_if_missed`.
- **Défer-on-busy** : si l'exécuteur est occupé (workflow lancé par l'utilisateur ou le mobile), l'exécution planifiée est différée au tick suivant → pas de double charge LLM concurrente sur Ollama.
- Singleton `get_scheduler()` (modèle `get_config()`), partage de l'exécuteur du Relay via `set_executor`.

#### 🖥️ Exécution en arrière-plan (appli fermée) — `core/scheduler_runner.py` (nouveau)

- Intégration optionnelle au **Planificateur de tâches Windows** : un **runner headless** s'exécute toutes les N minutes (`SchedulerService.run_once()`) et lance les tâches dues **même l'application fermée**, tant que la session Windows est ouverte — **sans droits admin ni mot de passe stocké**.
- Activable d'un clic depuis la page Agents (**« 🖥️ Exécuter même l'appli fermée »**) ou en CLI (`python core/scheduler_runner.py --register [N]`).
- **Verrou inter-processus** `data/scheduler.lock` (avec heartbeat) : le scheduler in-process (GUI/Relay) et le runner Windows ne lancent **jamais** la même tâche deux fois.
- Limite physique : ne couvre pas un PC **éteint / en veille** (les tâches manquées sont alors rattrapées au retour).

#### 🔌 Démarrage & notifications

- **GUI** (`interfaces/gui/base.py`) : démarrage au lancement + **toast in-app** non-bloquant (auto-effacé, clic = ouvre le rapport) — affiché seulement si l'OS n'a pas déjà montré de notification native.
- **Relay** (`relay/relay_server.py`) : démarrage dans `start()` en **partageant** son `AgentRelayService` (même gate `_busy` que le mobile) + **broadcast WebSocket** chiffré `scheduled_task_result` aux mobiles connectés. Le scheduler tourne donc aussi en **Relay standalone**.
- **Notification OS** native optionnelle via `winotify` / `plyer` (import optionnel, fallback in-app).

#### 🖥️ UI de gestion — `interfaces/agents/scheduler_ui.py` (nouveau)

- Section **📅 Tâches planifiées** en bas de la page **Agents** : liste (planning lisible, prochaine/dernière exécution, statut coloré), **activer/désactiver**, **▶ exécuter maintenant**, **📝 éditer**, **✕ supprimer**.
- **Dialogue créer/éditer** : source = *agent seul* / *workflow du canvas* (`WorkflowCanvas.to_dict()`) / *débat* ; prompt ; planning à paramètres dynamiques ; option *rattraper si manquée*.

#### Autres changements

- `config.yaml` : nouvelle section **`scheduler:`**.
- `requirements.txt` : `croniter>=2.0.0` (cron) et `winotify` (toast Windows, notifications appli fermée) ; `tkinterweb` (repli artifacts) et `plyer` en option.
- `tests/test_scheduler.py` : 24 tests (exécuteur factice, sans LLM ; incl. verrou + runner).
- `.gitignore` : `data/scheduled_tasks.json` + `data/scheduler.lock` (données locales).
- Documentation : `docs/ARTIFACTS_PREVIEW.md`, `docs/SCHEDULER.md`.
- Version du projet → **7.7.0**.

---

# 🎙️ Version 7.6.0 — Sortie vocale, Assistant de configuration & Panneau Réglages (16 Juin 2026)

### Trois nouveautés pour une expérience plus fluide

Cette version **complète la boucle vocale** (l'IA peut désormais **parler**, pas seulement écouter), ajoute un **assistant de premier lancement** qui configure le modèle automatiquement, et un **panneau Réglages** complet qui remplace l'édition manuelle de `config.yaml` / `Modelfile` / `.bat`.

#### 🔊 Sortie vocale (Text-to-Speech) — `interfaces/gui/voice_output.py` (nouveau)

- **`VoiceOutput`** : lecture vocale des réponses, **100% locale** via **pyttsx3** (moteur de l'OS — SAPI5 sur Windows, NSSpeechSynthesizer sur macOS, espeak-ng sur Linux) → aucun téléchargement de modèle.
- **Bouton 🔊 par message** (sous chaque réponse IA, à côté des étoiles RLHF) : 1ᵉʳ clic = lecture, 2ᵉ clic = stop (icône ⏹ pendant la lecture).
- **Toggle « 🔊 Lecture auto »** dans la sidebar : lit automatiquement chaque nouvelle réponse de l'IA.
- **Sélection de voix automatique selon la langue détectée** (`langdetect`) — évite de lire du français avec une voix anglaise ; bascule FR↔EN↔… selon le contenu.
- **`clean_for_speech()`** : retire blocs de code, markdown, URLs, emojis et pipes de tableaux avant lecture (prose naturelle).
- **Worker thread + file d'attente**, callbacks marshalés vers Tk via `after()` (même architecture que la saisie vocale 7.4.0). Dégradation propre si `pyttsx3` absent.
- **Correctif important** : `pyttsx3.init()` met le moteur en cache (WeakValueDictionary) et un moteur SAPI5 réutilisé **ne lit qu'une seule fois** ; on construit donc un `Engine` neuf à chaque lecture (`_new_engine`) → corrige l'impossibilité de réécouter un message.

#### 🧭 Assistant de premier lancement — `interfaces/onboarding.py` (nouveau)

- Au **tout premier démarrage** : vérifie qu'Ollama est joignable → détecte le **matériel** → recommande un modèle → le **télécharge** (progression streamée via `/api/pull`) → met à jour `Modelfile` (FROM) + `config.yaml` (`llm.local.default_model`) → crée le modèle personnalisé **`my_ai`**.
- **Recommandation matérielle (priorité à la fluidité)** :
  - **GPU dédié** (VRAM ≥ 4 Go, détecté via `nvidia-smi` → `pynvml` → `GPUtil` → `pyamdgpuinfo`) → dimensionné sur la **VRAM** (2b / 4b / 9b ≈ 4 / 6 / 10 Go).
  - **CPU seul** → `qwen3.5:2b` par défaut ; `4b` uniquement si CPU ≥ 8 cœurs physiques **et** RAM ≥ 16 Go ; **jamais `9b` en CPU** (génération trop lente pour un usage agréable sur PC bureautique).
- S'affiche **une seule fois** (marqueur `data/.onboarding_done`), et **jamais** si le modèle `my_ai` existe déjà (utilisateurs existants non dérangés). Échec **non bloquant** : l'app démarre quand même.
- Branché dans `launch_unified.py` après le démarrage d'Ollama. Helpers réutilisables (pull, création modèle, édition config en **préservant les commentaires**) partagés avec le panneau Réglages.

#### ⚙️ Panneau Réglages + gestionnaire de modèles — `interfaces/gui/settings_panel.py` (nouveau)

- Bouton **⚙️ Réglages** dans la sidebar → fenêtre complète :
  - **Modèles Ollama** : liste des modèles installés, choix du modèle de base, **pull** d'un nouveau modèle (barre de progression), **Appliquer** = régénère proprement `my_ai` (**system prompt du Modelfile préservé** → résout le problème de la 7.4.0 qui avait forcé le retrait du sélecteur de modèle inline).
  - **Paramètres** : température, `num_ctx`, timeout — écrits dans `config.yaml` + `Modelfile` (**commentaires préservés**) et **appliqués en live** à l'instance `LocalLLM` en cours, sans redémarrage.
  - **Autres réglages** : langue par défaut, lecture vocale auto, Relay auto-start, et **relance de l'assistant de configuration**.
- Toute écriture dans `config.yaml` passe par un **remplacement de ligne ancré** (jamais `yaml.dump`, qui détruirait commentaires et mise en forme).

#### Autres changements

- `config.yaml` : nouvelles clés `llm.local.temperature` / `num_ctx` / `timeout` (réglables via ⚙️ Réglages).
- `requirements.txt` : ajout de `pyttsx3>=2.90`.
- `.gitignore` : `data/.onboarding_done` ignoré (marqueur d'état local).
- Version du projet → **7.6.0**.

---

# 📱 Version 7.5.0 — Page Agents sur My_AI Relay (Mobile) (10 Juin 2026)

### 🤖 L'interface mobile gagne une page Agents complète

My_AI Relay (l'interface mobile, **pas** l'extension VS Code) affiche désormais une barre d'onglets **💬 Chat / 🤖 Agents** en haut, à la manière du GUI desktop. L'onglet Agents reprend **toutes les fonctionnalités de la page Agents du PC** en version tactile : grille des 9 agents spécialisés + agents personnalisés, création/édition/suppression d'agents, **workflow visuel n8n** (canvas tactile, nœuds reliables par les ports), **Mode Débat**, et exécution streamée avec sections dépliables et statuts de nœud.

Tout s'exécute **côté serveur Relay** (orchestrateur d'agents + modèle Ollama local) — comme le mode agentique VS Code, et **sans** passer par le `RelayBridge`/GUI. Le contenu ne quitte jamais l'enveloppe E2EE AES-256-GCM.

#### `relay/agent_relay.py` — Nouveau service `AgentRelayService`

- `list_agents()` — 9 built-in + agents personnalisés, rechargés depuis **`data/custom_agents.json` (fichier partagé avec le GUI desktop)** → synchro bidirectionnelle
- `create_agent()` / `edit_agent()` / `delete_agent()` — CRUD ; génération du *system prompt* + température via le LLM local (même prompt que `interfaces/agents/custom_agents.py`)
- `compute_execution_plan()` — port de `WorkflowCanvas.get_execution_plan` (tri topologique de Kahn → `single` / `sequential` / `parallel` / `dag`)
- `run_workflow()` — exécute le plan, streame chaque section via un callback `emit` ; étapes parallèles en threads ; respect de l'interruption (`on_token → False`)
- `run_debate()` — `execute_debate` de l'orchestrateur, streamé tour par tour
- `_augment_task_with_files()` — injecte le contenu des pièces jointes (PDF/DOCX/Excel/code via processeurs, images via modèle vision `describe_image`) dans la tâche
- Gate d'exécution unique + drapeaux d'interruption par `exec_id`

#### `relay/relay_server.py` — Dispatch Agents + corrections chat

- Nouveaux messages WS : `agents_list`, `agent_create`, `agent_edit`, `agent_delete`, `agent_execute`, `agent_debate`, `agent_stop` → `_handle_agent_message`
- **File d'émission unique drainée par une seule coroutine** : évite l'entrelacement de `send_text` concurrents pendant les étapes parallèles d'un workflow
- **Correction bouton Stop du chat** : l'attente de la réponse mobile (`wait_for_ai_response`) est désormais **détachée dans une tâche** — auparavant elle bloquait la boucle `receive_text()`, si bien qu'un `stop_generation` envoyé pendant la génération n'était jamais lu (le bouton Stop ne faisait rien)
- Nouveau message `stop_generation` → `bridge.request_interrupt()`
- `agent_execute` résout les `file_ids` via `consume_upload_ids` (même mécanisme d'upload chiffré que le chat)

#### `relay/relay_bridge.py` — Canal d'interruption

- `request_interrupt()` / `consume_interrupt_request()` (one-shot, thread-safe) : posé par le handler WS, consommé par la boucle de polling du GUI (`interrupt_ai()` renvoie la réponse partielle marquée « interrompue »)

#### `relay/static/` — Front-end mobile

- **`index.html`** — barre d'onglets (largeur égale → séparation centrée), vue Agents (grille, canvas `#wfCanvas`/`#wfWorld` + SVG liens, zone résultats, barre d'action, bouton + pièces jointes), modales Créer agent / Mode Débat
- **`agents.js`** (nouveau, `window.AgentsUI`) — grille, **canvas n8n tactile** (drag via *pointer events*, connexion par tap sur les ports, courbes de Bézier SVG, statuts de nœud), modales, exécution streamée, pièces jointes, Save/Load (localStorage) + Export (JSON)
- **`app.js`** — refactor de l'upload chiffré en `uploadEncryptedFile()` partagé ; pont `window.RelayCore` exposé à `agents.js` ; **rendu des liens** dans `renderMarkdown` (`[titre](url)` et URLs nues → `<a>` bleu cliquable) ; **bouton d'envoi ⇄ Stop** pendant la génération
- **`style.css`** — onglets, cartes (hauteur/largeur uniformes), canvas, sections, modales, bouton Stop (`.stopmode`), liens bleus soulignés ; barre d'action Agents compactée

#### `interfaces/gui/base.py`

- La boucle `_poll_relay_messages` consomme la demande d'interruption mobile et appelle `interrupt_ai()` (sur le thread Tk)

---

# 🎙️ Version 7.4.0 — Saisie vocale (Voice Mode) (13 Mai 2026)

### 🎤 Nouvelle fonctionnalité : dictée vocale dans toutes les zones de saisie

Un **bouton micro** remplace l'ancien sélecteur de modèle inline dans la zone de saisie du chat (écran d'accueil + mode conversation) et est également ajouté à la zone de saisie de l'onglet **Agents**. En toggle : un clic démarre l'enregistrement, un second clic l'arrête et lance la transcription locale. Le texte transcrit est inséré au curseur de la zone de saisie active. Tout fonctionne **100% localement** via **faster-whisper** — la voix ne quitte jamais la machine.

#### `interfaces/gui/voice_input.py` — Nouveau module

- **`VoiceInput`** : classe encapsulant capture audio + transcription
  - **Capture micro** via `sounddevice` (cross-platform, 16 kHz mono, float32)
  - **Transcription** via `faster-whisper` (modèle `small` ~150 Mo, `compute_type="int8"` CPU)
  - **Langue auto-détectée** (`language=None` passé au modèle) — supporte 99+ langues
  - **VAD intégré** (Voice Activity Detection de Whisper) pour ignorer les silences
  - **Lazy-loading** du modèle Whisper : pas chargé au démarrage, première transcription = ~5 s (téléchargement HuggingFace si pas en cache), suivantes instantanées
  - **Singleton de classe** `VoiceInput.get_shared(tk_root)` : une seule instance Whisper dans toute l'app, partagée entre chat & agents
  - **Thread-safe** : enregistrement dans un thread audio, transcription dans un thread séparé, callbacks marshalés vers le thread Tk via `root.after(0, ...)`
  - **Dégradation propre** : si `sounddevice` ou `faster-whisper` ne sont pas installés, `VoiceInput.available == False` et le bouton affiche une notification d'erreur sans crash
- **`attach_mic_button(parent, tk_root, target_getter, colors, show_notification)`** : factory du bouton micro overlay
  - Position : haut-droite du parent via `.place(relx=1.0, rely=0.0, anchor="ne")`
  - 3 états visuels : 🎙 gris (idle) / ● rouge avec pulsation 500 ms (recording) / ⏳ orange (transcribing)
  - **Insertion robuste au curseur** : détection automatique du placeholder par couleur (`cget("text_color")` ou `cget("fg")`), nettoyage manuel si présent, puis insertion différée de 50 ms via `tk_root.after()` pour laisser le binding `<FocusIn>` natif s'exécuter sans wiper le texte fraîchement inséré
  - **Préfixe espace automatique** si le caractère précédent le curseur n'est pas un blanc
  - **`target_getter` lazy** : résout le widget cible au moment du clic, ce qui permet à un bouton de cibler différents widgets selon l'écran/onglet actif

#### Suppression du sélecteur de modèle inline

L'ancien sélecteur (dropdown discret en haut-droite affichant `my_ai:latest`) est entièrement retiré :

- **`_create_inline_model_selector`** (~125 lignes), `_populate_model_selector`, `_update_model_selector`, `_on_model_selected` supprimés dans [`interfaces/gui/layout.py`](../interfaces/gui/layout.py)
- Variables `_model_selector_var`, `_model_list`, `_inline_model_selector`, `_home_inline_model_selector` retirées
- **Motivation** : non utilisé en pratique, et le changement de modèle à chaud bypassait le `system_prompt` du `Modelfile` → comportement incohérent. La procédure officielle reste documentée (modifier `config.yaml` + `Modelfile` + `create_custom_model.bat`)

#### Intégrations dans les deux interfaces

- **[`interfaces/gui/layout.py`](../interfaces/gui/layout.py)** (mode conversation chat) : `attach_mic_button(target_getter=lambda: self.input_text, ...)` dans `create_modern_input_area`
- **[`interfaces/gui/base.py`](../interfaces/gui/base.py)** (écran d'accueil chat) : `attach_mic_button(target_getter=lambda: self._home_input, ...)` dans le `home_screen`
- **[`interfaces/agents/task_input.py`](../interfaces/agents/task_input.py)** (onglet Agents) : `attach_mic_button(target_getter=lambda: self.task_entry, ...)` après création de `task_wrapper`. Récupération du `tk_root` via `self.parent.winfo_toplevel()` car `AgentsInterface` n'est pas un mixin du GUI principal

#### Nouvelles dépendances (`requirements.txt`)

```
faster-whisper>=1.0.0   # transcription locale, multi-langue
sounddevice>=0.4.6      # capture micro cross-platform
```

> Sur Linux/macOS, `sounddevice` requiert `portaudio` (souvent déjà présent — sinon `apt install libportaudio2` ou `brew install portaudio`).

#### Comportement détaillé

- **Toggle** : 1er clic = start, 2ème clic = stop + transcription async
- **Durée minimale** : enregistrements < 300 ms ignorés (évite les clics fantômes)
- **Modèle Whisper `small`** : ~150 Mo, compromis qualité/poids ; téléchargé au premier usage dans le cache HuggingFace (`~/.cache/huggingface/hub/`)
- **`int8` quantization** : ~3× plus rapide que `float32` sur CPU, perte de qualité négligeable
- **Logs console** : `🎙️ [VOICE] fr (98%) en 1.2s : 'Salut ça va'` après chaque transcription

---

# 🧩 Version 7.3.0 — Extension VS Code (7 Mai 2026)

### 🤖 Mise à jour : Mode Agentique (Extension VS Code v1.1.0)

L'extension VS Code passe d'un simple client de chat à un **assistant agentique**, tournant sur le LLM local du PC hôte. À la connexion, l'extension s'identifie comme `client_kind: "vscode"` et le Relay aiguille la conversation vers une boucle de raisonnement dédiée qui appelle Ollama directement avec un prompt système outillé. Le LLM peut désormais lire, modifier et créer des fichiers, lancer des commandes shell et chercher dans le workspace VS Code — chaque appel d'outil est exécuté **côté extension**, sandboxé au workspace par défaut, et affiché dans le chat sous forme de carte pliable. **Le mobile et le GUI desktop ne sont absolument pas impactés** : sans `client_hello` un client reste en mode legacy et passe par le pipeline GUI/MCP local complet.

#### `core/agentic_executor.py` — Boucle agentique (nouveau module)

- **9 outils workspace** déclarés dans `AGENT_TOOLS` :
  - Lecture (auto-approuvée) : `read_file`, `list_dir`, `glob`, `grep`, `get_active_editor`, `open_file`
  - Modification (approbation utilisateur requise côté client) : `write_file`, `edit_file`, `run_command`
- **Format LLM-agnostique** : les outils sont décrits en texte brut dans le prompt système, et invoqués via des balises `<tool_use>{"name":...,"input":{...}}</tool_use>` parsées côté hôte. Aucune dépendance à l'API tools native d'Ollama → fonctionne avec n'importe quel modèle (qwen3.5:2b/4b/7b, llama, mistral...)
- **Streaming** : chaque token de la réponse Ollama est broadcast au client via `chunk` (avec retrait à la volée des blocs `<tool_use>` pour ne pas exposer le JSON brut à l'utilisateur)
- **Boucle multi-itérations** : LLM → parse `<tool_use>` → dispatch en parallèle (`asyncio.gather`) → réinjection des résultats → répétition jusqu'à plus de tool_use ou max 25 itérations
- **`RemoteToolExecutor`** : pont WS → extension via `asyncio.Future` indexées par `call_id`, avec timeout de 120 s par appel
- **Mémoire de session** : l'historique de conversation est passé par référence au `run()` et muté en place pour conserver le contexte d'un message au suivant

#### `relay/relay_server.py` — Routage par client_kind (modif chirurgicale)

- **Per-WS state** : `client_kind` (défaut `"mobile"` → 100% backward compat), `pending_tool_calls`, `vscode_history`, `workspace_info`
- **3 nouveaux types WS** dispatchés AVANT le handler `chat` legacy :
  - `client_hello { client_kind, workspace_info }` → bascule la session en mode VS Code, répond `hello_ack`
  - `tool_use` (sortant) → envoyé par la boucle agentique pour demander l'exécution d'un outil au client
  - `tool_result { call_id, content, is_error }` (entrant) → résout la `Future` correspondante
- **Branche `chat` agentique** : si `client_kind == "vscode"` → délègue à `_handle_vscode_chat` (qui crée un `AgenticExecutor` + `RemoteToolExecutor` et orchestre la boucle). **Le branche `chat` mobile est strictement intacte** (toujours `bridge.send_to_gui` → GUI desktop avec MCP locaux complets → `submit_ai_response`)
- Le seul changement structurel dans le branche `chat` mobile est la lecture de `msg_data.get("type")` une fois dans une variable locale `msg_type` — aucun changement de comportement

#### `vscode_extension/src/` — Modules ajoutés

- **`agentTools.ts`** : implémentation des 9 outils avec sandbox par construction
  - `resolveWorkspacePath` : résolution case-insensitive sur Windows, rejet par défaut hors workspace
  - `read_file` / `write_file` / `edit_file` : I/O via `vscode.workspace.fs`, création auto des dossiers parents, plafond 500 Ko par lecture
  - `glob` : `vscode.workspace.findFiles` avec cap 500 résultats
  - `grep` : appel `rg` (ripgrep) externe avec fallback JS quand absent du PATH
  - `run_command` : `cp.spawn` dans le workspace, `cmd.exe /d /s /c` sur Windows / `/bin/sh -c` ailleurs, output capé à 200 Ko, timeout configurable (1-600 s)
  - `get_active_editor` / `open_file` : intégration `vscode.window.activeTextEditor` / `showTextDocument`
- **`toolDispatcher.ts`** : politique d'approbation
  - Auto-approuve les outils en lecture seule
  - Modal pour les opérations destructives, avec 3 niveaux d'autorisation : *Une fois* / *Pour ce fichier (mémorisé pour la session)* / *Tout autoriser pour cet outil dans la session*
  - Modal séparé et **non-mémorisable** pour les chemins hors workspace
  - Émet des événements (`requested`, `awaiting-approval`, `running`, `completed`, `failed`, `denied`) consommés par le webview pour piloter les cartes
  - Réinitialisé à chaque reconnexion
- **Modifications de `relayClient.ts` et `connectionManager.ts`** :
  - Envoi du `client_hello` à l'ouverture du WebSocket
  - Construction de `workspace_info` à partir de `vscode.workspace.workspaceFolders`
  - Interception des `tool_use` (jamais affichés comme texte) → dispatch local → renvoi du `tool_result`
  - Forward des événements dispatcher au `ChatViewProvider` qui les transmet au webview

#### `vscode_extension/media/` — UI cartes d'outils

- **`chat.js`** : nouveau handler `applyToolEvent` qui crée/met à jour des cartes par `call_id`. La carte est insérée AVANT la bulle de streaming en cours pour respecter l'ordre d'arrivée
- **`chat.css`** : style des cartes pliables (header cliquable, bordure gauche colorée selon l'état, sections input/output en `<pre>` scrollables)

#### Bilingue (FR/EN)

- Nouvelles strings localisées pour les modaux d'approbation : `Allow once`, `Allow for this file`, `Allow all {0} this session`, `Default: deny`, et 5 messages de prompt (`My_AI wants to WRITE/EDIT/run shell command/access outside workspace/use tool`)

#### Garanties d'isolation

- **Sandbox** par défaut : tous les chemins résolus contre le workspace root, sortie hors workspace = modal explicite par chemin (jamais auto-approuvable)
- **Aucun accès aux MCP locaux** depuis le mode agentique VS Code : le LLM ne voit que ce que les 9 outils workspace lui donnent
- **Mode mobile/GUI** : strictement intact (le routage `client_kind` est défensif, défaut `mobile`)

#### Distribution

- **Extension v1.1.0** : bump dans `vscode_extension/package.json`, descriptions Marketplace mises à jour (FR + EN) pour refléter le mode agentique

---

### 💻 Nouveau Module : Extension VS Code (`vscode_extension/`)

L'extension VS Code **My_AI Relay** est un client distant officiel publié sur le Marketplace VS Code. Elle se connecte à une instance Relay déjà active sur un PC hôte (votre PC perso, votre serveur, etc.) via le même tunnel chiffré et le même protocole WebSocket que l'interface mobile. Toute l'inférence, les processeurs de fichiers et l'historique restent côté hôte — VS Code ne transporte que des prompts/réponses chiffrés. Bénéfice principal : faire tourner le LLM sur une grosse machine fixe et s'y connecter depuis n'importe quel laptop.

#### Architecture

- **Réutilise intégralement** l'infrastructure Relay existante (WebSocket `/ws`, endpoints REST `/api/health`, `/api/history`, `/api/pending`, `/api/upload`) — aucun nouveau composant côté serveur
- **Chiffrement AES-256-GCM** identique à l'interface mobile (Node `webcrypto`)
- **Failover multi-tunnel** côté client : ping de chaque URL, sélection du premier joignable, reconnexion automatique
- **Identifiants persistants** dans le `SecretStorage` de VS Code (chiffré par le keychain de l'OS)
- **Auto-déconnexion** quand le Relay hôte s'arrête, **auto-reconnexion** au redémarrage

#### Fichiers et structure

```
vscode_extension/
├─ package.json                # Manifest + 8 commandes + setting "openInSecondarySidebar"
├─ src/
│  ├─ extension.ts             # activate, status bar, prompts, déplacement secondary sidebar
│  ├─ connectionManager.ts     # SecretStorage + état + health-check polling (3 échecs → déco)
│  ├─ relayClient.ts           # WebSocket + AES-GCM + multi-tunnel failover + upload + history
│  ├─ chatViewProvider.ts      # WebviewView (sidebar) + bridge postMessage + bundle l10n webview
│  ├─ workspaceBridge.ts       # auto-attach, send selection, send active file, insert at cursor
│  ├─ connectionString.ts      # Parse `router.html#d=<base64(json)>` (mêmes données que le QR)
│  ├─ crypto.ts                # AES-256-GCM via Node `webcrypto`
│  └─ types.ts
├─ media/                      # Webview UI (HTML/CSS/JS, adaptée de relay/static/)
│  ├─ chat.html chat.css chat.js
│  ├─ extension_logo.png       # Icône Marketplace
│  └─ icon-activitybar.svg
├─ l10n/                       # Bundles runtime FR/EN pour `vscode.l10n.t()`
│  ├─ bundle.l10n.json         # Source EN (fallback)
│  └─ bundle.l10n.fr.json      # Traductions FR
├─ package.nls.json            # Strings du manifest (EN, défaut Marketplace)
├─ package.nls.fr.json         # Strings du manifest (FR)
├─ README.md  README.fr.md     # Doc Marketplace bilingue (sélecteur en tête)
├─ CHANGELOG.md  LICENSE
├─ tsconfig.json esbuild.js    # Build TypeScript → bundle CommonJS
└─ .vscodeignore .gitignore
```

#### Bouton GUI hôte (`interfaces/gui/base.py`)

- Nouveau bouton **🧩 Copier pour l'extension VS Code** dans la popup Relay (`_show_relay_info_popup`), copie l'URL `router.html#d=<base64>` (même payload que le QR mobile)
- Désactivé tant qu'aucun tunnel n'est actif, message contextuel "Tunnel non prêt"

#### Commandes VS Code (palette + menus contextuels)

| Commande | Description |
|---|---|
| `My_AI Relay : Se connecter` | Coller la chaîne de connexion |
| `My_AI Relay : Se déconnecter` | Fermer la session (garde les credentials) |
| `My_AI Relay : Oublier la connexion enregistrée` | Supprime du SecretStorage |
| `My_AI Relay : Envoyer la sélection à My_AI` | Envoie la sélection avec fence langage (clic droit éditeur) |
| `My_AI Relay : Envoyer le fichier actif à My_AI` | Upload + envoi du fichier courant |
| `My_AI Relay : Activer / désactiver l'attache automatique du fichier actif` | Toggle |
| `My_AI Relay : Ouvrir le chat` | Affiche le panneau |
| `My_AI Relay : Déplacer le chat vers la barre latérale secondaire (droite)` | Déclenche le picker "Move View" |

#### UI webview (`media/`)

- **Adaptation desktop** de `relay/static/` (HTML/CSS/JS) avec densité plus compacte
- **Header enrichi** : bouton toggle "Auto-attach", bouton "Nouvelle connexion" (toujours visible — récupération sans se retrouver bloqué si le token a changé), bouton "Effacer"
- **Boutons par bloc de code** (au survol) : **Insérer** (au curseur de l'éditeur actif) et **Copier** (presse-papiers)
- **Reprise de stream** identique à l'interface mobile (chunks cumulatifs, déduplication par `message_id`)
- **Strings localisées injectées** depuis l'extension via `postMessage init-strings` au démarrage — la webview rend tout dans la langue active de VS Code

#### Bilingue intégral (FR / EN)

- **Manifest** : strings dans `package.nls.json` (EN, affiché par défaut sur le Marketplace) et `package.nls.fr.json` (FR, affiché aux utilisateurs FR)
- **Runtime extension** : tous les `vscode.window.show*Message`, prompts, status bar, openDialog passent par `vscode.l10n.t('English source string')` avec bundle FR dans `l10n/bundle.l10n.fr.json`
- **Webview** : bundle de strings localisées envoyé par l'extension à la webview au démarrage
- **README bilingue** (`README.md` + `README.fr.md`) avec sélecteur de langue en tête

#### Sécurité

- La chaîne de connexion (URL + token + clé AES) ne quitte **jamais** le PC hôte sauf saisie manuelle de l'utilisateur
- Stockée chiffrée dans le `SecretStorage` de VS Code (keychain OS)
- Aucun token / credential n'est embarqué dans le code source publié sur GitHub ou le Marketplace

#### Distribution

- **Marketplace VS Code** : publiée sous l'identifiant `gonicolas12.my-ai`
- **VSIX local** : `npm run package` génère un `.vsix` installable hors-ligne (`code --install-extension`)
- **Open source** : tout le code de l'extension est dans le dossier `vscode_extension/` du dépôt principal

### 📂 Documentation

- `vscode_extension/README.md` (EN) et `vscode_extension/README.fr.md` (FR) — doc Marketplace complète
- `vscode_extension/CHANGELOG.md` — historique des versions de l'extension (0.1.0 → 0.1.5)
- Mise à jour `docs/ARCHITECTURE.md` (section dédiée à l'extension)
- Mise à jour `README.md` racine (mention dans les Points Forts, lien dans la documentation)

### 🗑️ Suppressions

- `interfaces/vscode_extension.py` (ancien stub Python stdin/stdout, jamais finalisé) — remplacé par la vraie extension TypeScript dans `vscode_extension/`

---

# 📡 Version 7.2.0 — My_AI Relay : Accès Mobile (16 Avril 2026)

### 📱 Nouveau Module : My_AI Relay

My_AI Relay permet d'accéder à votre IA locale depuis un smartphone, partout dans le monde, tant que l'application tourne sur votre PC. Les échanges sont synchronisés en temps réel entre le mobile et le GUI desktop, pièces jointes comprises (images et documents).

#### `relay/relay_server.py` — Serveur FastAPI + WebSocket

- **Serveur FastAPI** exposé sur le port 8765 (configurable dans `config.yaml`)
- **WebSocket temps réel** `/ws` pour le chat bidirectionnel
  - Protocole : `{type:'chat', message, file_ids:[...]}` — les `file_ids` sont résolus côté serveur ; le premier fichier image devient `image_path`, les autres rejoignent `file_paths`
- **Authentification sécurisée** :
  - Token aléatoire unique par session (si aucun mot de passe configuré)
  - Token dérivé du mot de passe via SHA-256 (reproductible entre sessions)
  - Vérification via query param (`?token=...`) ou endpoint `POST /auth`
- **Tunnel cloudflared** automatique pour l'accès HTTPS depuis l'extérieur :
  - Détection de cloudflared dans `$PATH` ou `tools/`
  - **Téléchargement automatique** au premier lancement (Windows, macOS, Linux)
  - Fallback réseau local (`http://localhost:8765`) si cloudflared indisponible
- **QR Code SVG** généré automatiquement pour scanner depuis le téléphone
- **Page de login HTML** embarquée (servie quand le token est absent)
- **Endpoints REST** :
  - `GET /` — Interface mobile (PWA) ou page de login
  - `POST /auth` — Authentification par mot de passe → retourne le token
  - `POST /api/upload` — Réception multipart des pièces jointes mobiles :
    - Allowlist d'extensions (images + PDF, DOCX, XLSX, CSV, code, txt/md)
    - Streaming 64 Ko vers `{tempdir}/my_ai_relay_uploads/` avec plafond **25 Mo** (réponse `413` + nettoyage du fichier partiel si dépassement)
    - Registre en mémoire `Dict[file_id, metadata]` protégé par `threading.Lock`, consommé une seule fois lors de l'envoi du message de chat
  - `GET /api/health` — Santé du serveur, uptime, nombre de clients connectés
  - `GET /api/history` — Historique de la session relay
  - `WebSocket /ws` — Chat temps réel (messages, pings, accusés de réception)

#### `relay/relay_bridge.py` — Pont GUI ↔ Mobile

- **Singleton thread-safe** : partage d'état entre le serveur asyncio et le GUI Tkinter
- **Files de messages bidirectionnelles** (`deque` maxlen 500) :
  - `send_to_gui()` — achemine les messages du mobile vers le GUI desktop
  - `send_to_ws()` — achemine les réponses du GUI vers le téléphone
- **Callbacks** enregistrables pour notification temps réel des deux côtés (`on_gui_message`, `on_ws_message`)
- **Mécanisme de réponse asynchrone** :
  - `wait_for_ai_response(timeout=relay.response_timeout)` — attend la réponse du GUI (async-safe via `run_in_executor`)
  - `submit_ai_response(text)` — le GUI soumet la réponse finale après streaming
- **Historique de session** : liste complète des `RelayMessage` (texte, source, timestamp, id, `image_path`, `file_paths`)
- **Cycle de vie** : `clear_history()`, `reset()`, propriétés `active` et `connected_clients`

#### `relay/static/` — Interface Mobile PWA

- **`index.html`** — Interface de chat mobile-first, Progressive Web App installable, bouton **+** d'attachement et conteneur de chips d'aperçu
- **`style.css`** — Thème sombre élégant, typographie et layout adaptés aux petits écrans, styles `.attach-btn` / `.attachments` / `.attachment-chip` (avec états `uploading` / `error`)
- **`app.js`** — Logique WebSocket : connexion, envoi/réception, indicateur de frappe, reconnexion automatique ; upload asynchrone via `XMLHttpRequest` vers `POST /api/upload?token=...`, bouton d'envoi désactivé tant qu'un upload est en cours, injection des `file_ids` dans le message de chat

#### 📎 Pièces jointes depuis le mobile

Le bouton **+** de l'interface mobile permet de joindre des fichiers qui sont traités **exactement comme sur le PC** :

- **Images** (PNG, JPG, JPEG, GIF, BMP, WebP, TIFF) → envoyées au **modèle vision** (encodage base64, même pipeline que le drag & drop PC)
- **Documents** (PDF, DOCX, DOC, XLSX, XLS, CSV) → extraits ajoutés au **contexte vectoriel** via les processeurs spécialisés (`custom_ai.add_file_to_context`)
- **Code & texte** (PY, JS, HTML, CSS, JSON, XML, MD, TXT) → chargés dans le contexte de la session
- **Image + documents combinés** : la première image part vers la vision, les autres fichiers rejoignent le contexte
- Si aucun texte n'accompagne le fichier, une requête par défaut est injectée (`"Décris cette image en détail."` ou `"Analyse ce fichier et résume-le."`)

#### GUI (`interfaces/gui/base.py`) — Pipeline de réception

- **`_display_relay_message`** construit une bulle enrichie avec préfixes 🖼️ / 📎 pour chaque pièce jointe
- **`_process_relay_attachments_then_ai`** (nouveau) : exécute `process_file_background` (documents) et `_process_image_file` (image) **de façon synchrone** dans un seul thread de travail avant d'appeler `quel_handle_message_with_id`, garantissant que le contexte est chargé avant l'inférence
- **Relance de l'animation « thinking »** sur le thread Tk entre la fin du traitement fichier et le démarrage de l'inférence (compense le `is_thinking = False` positionné par `process_file_background` qui arrêtait la boucle `animate_thinking`)

### 🎨 GUI desktop — Bouton Relay dans la barre latérale

- Le bouton **📡 Relay** est intégré à la **sidebar** (fichier `interfaces/gui/sidebar.py`) et **visible en permanence**, y compris sur l'écran d'accueil
- Bouton accent `#ff6b47`, placé entre le titre de la sidebar et la section Sessions

### ⚙️ Configuration (`config.yaml`)

Nouvelle section `relay` :

```yaml
relay:
  auto_start: false      # Démarrage automatique au lancement du GUI
  port: 8765             # Port du serveur WebSocket
  response_timeout: 500  # Délai max de réponse IA (secondes)
  password: ""           # Mot de passe (vide = token aléatoire par session)
  tunnel: true           # Activer le tunnel cloudflared
  host: "0.0.0.0"        # Adresse d'écoute (0.0.0.0 = toutes les interfaces)
```

### 📦 Dépendances (`requirements.txt`)

- Ajout de **`python-multipart>=0.0.9`** (requis par FastAPI pour le parsing `UploadFile` du nouvel endpoint `/api/upload`)

---

# 💾 Version 7.1.0 - Mémoire Vectorielle 10M Tokens (8 Avril 2026)

### 🧠 Capacité mémoire x10

- **`ai.max_tokens`** passé de **1 048 576** (1M) à **10 485 760** (**10M tokens**)
  dans `config.yaml`. Le `VectorMemory` peut désormais stocker ~40 000 chunks
  de 256 tokens avant éviction FIFO, contre ~4 000 auparavant.
- Empreinte réelle : ~15 Mo d'embeddings + ~30 Mo d'index HNSW au plafond —
  aucun impact perceptible sur la RAM ni la latence de recherche (<20 ms).
- Marge confortable (~10×) sur l'usage personnel réel tout en conservant
  le cleanup FIFO comme garde-fou fonctionnel.

### 🔧 Correction qualité des embeddings

- **Chunks réduits de 512 → 256 tokens** (`config.yaml` RAG + défauts
  `VectorMemory`) pour s'aligner sur la limite d'input réelle du modèle
  `sentence-transformers/all-MiniLM-L6-v2` (256 tokens).
- **Avant :** la seconde moitié de chaque chunk était silencieusement tronquée
  au moment du calcul de l'embedding — dégradation invisible de la qualité
  de recherche sémantique.
- **Après :** chaque chunk est intégralement vectorisé, la précision du
  RAG et du reranking CrossEncoder s'en trouve améliorée.
- `chunk_overlap` ajusté de 50 → 32 (~12%) pour garder une continuité
  sémantique cohérente avec la nouvelle taille de chunk.

### 📝 Fichiers modifiés

- `config.yaml` — `ai.max_tokens: 10485760`, `optimization.rag.chunk_size: 256`,
  `optimization.rag.chunk_overlap: 32`, bump version → `7.1.0`
- `memory/vector_memory.py` — défauts `chunk_size=256`, `chunk_overlap=32`
- `models/custom_ai_model.py` — alignement sur les nouveaux défauts
- `tests/test_vector_memory.py` — assertions mises à jour
- Documentation (`docs/`, `README.md` mémoire) — toutes les références
  à « 1M tokens » actualisées en « 10M tokens »

---

# 🚀 Version 7.0.0 - Modules Intelligents & API REST (24 Mars 2026)

### ✨ Nouveaux Modules (7 modules)

#### 🌐 Serveur API REST Local (`core/api_server.py`)
- **API HTTP complète** exposée sur `localhost:8000` via FastAPI + Uvicorn
- **Endpoints disponibles** :
  - `GET /api/health` — État du serveur (version, uptime, statut moteur)
  - `POST /api/chat` — Envoyer un message à l'IA avec system prompt optionnel
  - `GET /api/models` — Lister les modèles Ollama disponibles
  - `POST /api/models/switch` — Changer de modèle actif
  - `GET /api/conversations` — Récupérer l'historique complet
  - `DELETE /api/conversations` — Effacer l'historique
  - `GET /api/stats` — Statistiques système (contexte, mémoire, modèle, uptime)
- **CORS configurable** pour intégrations externes
- **Thread daemon** pour exécution non-bloquante

#### 📜 Historique des Commandes (`core/command_history.py`)
- **Base SQLite persistante** avec mode WAL pour accès concurrent
- **Recherche plein texte** dans les requêtes et réponses (COLLATE NOCASE)
- **Système de favoris** pour conserver les requêtes importantes
- **Statistiques** : total, favoris, répartition par agent, plage de dates
- **Nettoyage automatique** des entrées anciennes (préserve les favoris)
- **Limite configurable** (défaut : 5 000 entrées)

#### 📤 Export de Conversations (`core/conversation_exporter.py`)
- **3 formats d'export** : Markdown (.md), HTML (.html), PDF (.pdf)
- **Métadonnées** incluses : date, modèle, nom de session, nombre de messages
- **Thème sombre CSS** embarqué pour l'export HTML (inspiré Claude)
- **Blocs de code** préservés avec formatage dans tous les formats
- **PDF** via ReportLab avec styles par rôle (Utilisateur/Assistant/Système)
- **Noms de fichiers horodatés** automatiques ou personnalisés

#### 🧠 Base de Connaissances Structurée (`core/knowledge_base_manager.py`)
- **Stockage de faits éditables** dans SQLite avec catégorisation
- **6 catégories** : preference, decision, person, procedure, technical, general
- **Score de confiance** (0.0 à 1.0) pour chaque fait
- **Extraction automatique** depuis le texte libre (patrons linguistiques français) :
  - Préférences : "je préfère...", "j'aime mieux..."
  - Décisions : "on a décidé de...", "nous avons décidé..."
  - Personnes : "mon collègue s'appelle...", "mon manager est..."
  - Procédures : "la procédure est de...", "les étapes sont..."
  - Techniques : "le serveur est...", "l'url est...", "on utilise..."
- **Injection dans le prompt** : les faits pertinents sont automatiquement contextualisés
- **CRUD complet** : ajout, recherche, mise à jour, suppression

#### 🌍 Détection Automatique de Langue (`core/language_detector.py`)
- **12 langues supportées** : fr, en, es, de, it, pt, nl, ru, zh, ja, ko, ar
- **Détection automatique** via la bibliothèque `langdetect` (avec fallback)
- **Cache LRU** (128 entrées) pour cohérence et performance
- **Suffix de prompt système** généré automatiquement pour forcer la réponse dans la langue détectée
- **Seuil de longueur minimale** configurable (défaut : 10 caractères)

#### 💼 Gestionnaire de Sessions / Workspaces (`core/session_manager.py`)
- **Multi-workspaces** : créer, sauvegarder, charger, supprimer des espaces de travail isolés
- **Persistance JSON** sur disque avec écriture atomique (fichier temporaire + rename)
- **État complet** sauvegardé : historique, documents attachés, agents actifs, paramètres
- **Auto-save** configurable (défaut : toutes les 5 minutes)
- **Identifiants slug** URL-safe avec normalisation des accents
- **Limite configurable** (défaut : 50 workspaces)

#### 🗄️ Cache Web Persistant (`core/web_cache.py`)
- **Cache disque** via `diskcache` pour les réponses HTTP
- **TTL configurable** (défaut : 3 600 secondes = 1 heure)
- **Éviction automatique** des entrées expirées et limite d'entrées
- **Statistiques** : hits, misses, taille du cache
- **Clé SHA256** stable pour chaque URL
- **Context manager** pour nettoyage propre

### 🖥️ Améliorations Interface Graphique

#### 🏠 Écran d'Accueil (Home Screen)
- **Page d'accueil style Claude** affichée quand la conversation est vide
- **Logo My_AI central** avec message de bienvenue
- **Zone de saisie intégrée** avec preview de fichiers joints
- **Transition fluide** vers la conversation au premier message
- **Sauvegarde des fichiers joints** lors de la transition home → chat

#### 📎 Pièces Jointes aux Agents
- **Bouton "+" sur la page Agents** pour attacher des fichiers (PDF, DOCX, TXT, code, CSV...)
- **Preview visuelle** des fichiers joints dans la zone de saisie des agents
- **Contenu injecté dans le prompt** : les fichiers sont lus et leur contenu est ajouté au prompt de l'agent
- **Support multi-formats** : PDF (via PDFProcessor), DOCX (via DOCXProcessor), texte/code (lecture directe)
- **Propagation en multi-agents** : dans un workflow séquentiel, tous les agents reçoivent les fichiers joints + le contexte des agents précédents

#### ⭐ Système de Feedback 1-5 Étoiles (remplace 👍👎)
- **Notation par étoiles** : 5 étoiles cliquables (☆☆☆☆☆) remplacent les anciens boutons pouce haut/bas
- **Hover interactif** : Les étoiles se remplissent progressivement au survol pour un aperçu visuel
- **Désactivation après notation** : Impossible de noter deux fois la même réponse
- **Mapping automatique** : 4-5 ⭐ → feedback positif · 3 ⭐ → neutre · 1-2 ⭐ → négatif
- **Rétro-compatibilité** : L'ancienne API `on_thumbs_up/down` redirige vers le nouveau système

#### 💾 Sauvegarde / Chargement de Workflows en JSON
- **Bouton 💾 Sauvegarder** : Exporte le workflow actuel (nœuds + connexions) dans un fichier `.json` via boîte de dialogue
- **Bouton 📂 Charger** : Importe et restaure un workflow sauvegardé depuis un fichier `.json`
- **Bouton 📤 Export** : Exporte les résultats d'exécution en Markdown ou texte
- **Format JSON structuré** : `version`, liste des nœuds (id, agent, position, statut), liste des connexions
- **Notification toast** : Confirmation visuelle après sauvegarde/chargement réussi

#### ⚠️ Dialogue de Confirmation de Suppression MCP
- **Fenêtre modale stylisée** quand l'IA demande à supprimer un fichier via MCP (`delete_local_file`)
- **Affichage du chemin complet** du fichier à supprimer
- **Boutons Oui/Non** avec thème orange/noir cohérent
- **Synchronisation thread** via `threading.Event` entre le thread IA et le thread GUI

### ⚙️ Configuration

Nouvelles sections dans `config.yaml` :
- `api` — Serveur REST (host, port, CORS)
- `workspaces` — Sessions et workspaces (répertoire, auto-save, limite)
- `knowledge_base` — Base de connaissances (répertoire, auto-extract)
- `command_history` — Historique des commandes (max_entries, db_path)
- `export` — Export conversations (répertoire, format par défaut)
- `language` — Détection de langue (auto-detect, langues supportées)
- `web_cache` — Cache web (TTL, max_entries, répertoire)

### 📦 Nouvelles Dépendances
- `fastapi>=0.100.0` — Framework API REST
- `uvicorn>=0.23.0` — Serveur ASGI
- `langdetect>=1.0.9` — Détection de langue

---

# 🌟 Version 6.9.0 - Optimisations MCP & Stabilité Interface (19 Mars 2026)

### 🚀 Nouveautés et Optimisations

#### ⚙️ Optimisations des requêtes Ollama (ChatOrchestrator)
- **Pré-chargement du modèle (Keep Alloc)** : Ajout systématique du paramètre `keep_alive="1h"` pour conserver le modèle en VRAM vidéo tout au long des longues boucles de réflexion et de chaînage d'outils, éliminant les latences froides.
- **Allocation dynamique de contexte (`num_ctx`)** : Ajustement sur-mesure de la fenêtre de contexte (`16384` pour l'action pure, `8192` pour la synthèse) permettant d'éviter radicalement les erreurs Out-Of-Memory (OOM) et de contourner le "swapping" lourd de la RAM système sous Windows.
- **Ancrage du Prompt Système (`num_keep=-1`)** : Verrouillage du prompt système et du Scratchpad de réflexion dans le cache K/V (Key/Value) d'Ollama. Garantit une stricte adhésion aux règles sans recalcul de ce prompt lors du "Rolling Window Eviction".

#### 📂 Fiabilisation & Accès Locaux (Accès ROOT via MCP Local)
- **Accès à tout le PC (Root System)** : L'IA a désormais un accès complet et encadré à l'ensemble de vos disques durs. Elle peut écrire, rechercher des fichiers, lire leur contenu et organiser les espaces de travail par des créations de dossiers.
- **Chemins absolus stricts** : Renforcement drastique des directives orchestrant les outils pour forcer la réutilisation "à l'octet près" des chemins complets retournés. L'IA ne raccourcira plus jamais les longs chemins réseau ou de sauvegarde.
- **Correction des boucles `search_memory`** : Amende l'ordonnanceur de l'IA pour stopper la recherche vectorielle entêtée sur les événements locaux immédiats ou pour prévenir les boucles indéfinies en cas de recherche vide.

---

# 🖼️ Version 6.8.0 - Canvas Visuel Workflow & Monitoring Ressources (9 Mars 2026)

### 🚀 Nouveautés Principales

#### 🎨 Canvas Visuel de Workflow (style n8n)

Nouveau module `interfaces/workflow_canvas.py` — éditeur visuel interactif pour orchestrer des workflows d'agents :

- **Nœuds visuels** : Rectangles arrondis avec bandeau couleur, nom d'agent, indicateur de statut (idle/running/done/error), ports d'entrée/sortie
- **Connexions Bézier** : Courbes cubiques horizontales avec flèches, créées par drag du port de sortie vers le port d'entrée
- **Zoom & Pan** : Molette (0.3x à 3x), clic milieu/droit pour naviguer, toolbar avec boutons ⊕/⊖/⊙
- **Grille & Minimap** : Points de repère avec snap automatique, vue miniature du graphe complet
- **Sélection avancée** : Clic, Shift+clic, rectangle de sélection, touche Suppr pour suppression
- **Exécution DAG** : Tri topologique automatique — les nœuds sans dépendances mutuelles sont exécutés en parallèle (threads)
- **Passage de contexte** : Le résultat d'un nœud parent est injecté dans le contexte du nœud enfant
- **Statuts temps réel** : Chaque nœud change de couleur pendant l'exécution (gris → jaune → vert/rouge)

#### 📊 Monitoring Ressources Système

Nouveau module `interfaces/resource_monitor.py` — collecte et affichage des métriques système :

- **CPU & RAM** : Utilisation spécifique aux processus Ollama (via psutil)
- **GPU & VRAM** : Monitoring NVIDIA (via pynvml/GPUtil, optionnel)
- **Inférence** : Temps d'exécution en ms et vitesse de génération en tokens/s
- **Barres de progression colorées** : Vert (0-60%) → Jaune (60-85%) → Rouge (85-100%)
- **Sparklines** : Mini-graphiques des 60 dernières mesures (~3 min d'historique)
- **Thread daemon** : Collecte toutes les 3 secondes sans bloquer l'UI

---

# 🏗️ Version 6.7.0 - ChatOrchestrator & Migration Qwen3.5 (4 Mars 2026)

### 🚀 Nouveautés Principales

#### 🧠 ChatOrchestrator — Boucle Agentique Avancée

Nouveau module `core/chat_orchestrator.py` (1 161 lignes) qui remplace l'appel direct à `LocalLLM.generate_with_tools_stream()` dans `AIEngine.process_query_stream()`. Il implémente trois design patterns issus de l'architecture moderne des agents IA :

- **Pattern ReAct** (Reasoning + Acting) : boucle `Réfléchis → Agis → Observe` à chaque tour — le modèle raisonne avant d'appeler un outil et met à jour son état après chaque résultat
- **Pattern Plan & Execute** : pour les requêtes longues (> 55 caractères), le modèle génère un plan structuré en étapes avant d'agir, puis coche chaque étape à mesure qu'elle est complétée
- **Scratchpad persistant** : état interne maintenu entre les tours, injecté dans le system prompt sous forme de bloc XML structuré :
  - `OBJECTIF` : la demande originale de l'utilisateur
  - `PLAN` : étapes numérotées avec marqueur ✓ sur les complétées
  - `ÉTAPE ACTUELLE` : numéro de l'étape en cours
  - `FAITS COLLECTÉS` : résultats d'outils résumés (tronqués à 400 chars)
  - `TOURS RESTANTS` : indicateur d'urgence quand < 3 tours disponibles
  - `PROCHAINE ACTION` : intention du prochain tour

### 🦙 Migration vers Qwen3.5 — Modèles Légers et Rapides

#### 🔄 Remplacement de llama3.2 par Qwen3.5

- **Modèle principal** : `qwen3.5:4b` (ou `qwen3.5:2b` selon la config) remplace `llama3.2`
- **`Modelfile`** mis à jour : `FROM qwen3.5:4b` — modèle léger, rapide, avec thinking natif
- **`config.yaml`** : `llm.local.default_model` est désormais la **source unique** pour le nom du modèle

#### 🧠 Mode thinking natif utilisé

- **Qwen3.5** ayant une capacité de **raisonnement intégrée**, le mode **thinking** est désormais **natif** et plus fluide
- La logique de déclenchement du mode **thinking** est conservée (longueur, complexité, mots-clés), mais la réflexion est plus rapide et mieux intégrée
- Le prompt de **system prompt** a été ajusté pour tirer parti des capacités de **reasoning** de **Qwen3.5**

#### 👁️ Modèle de Vision

- **`minicpm-v`** ajouté en priorité #1 dans `_get_vision_model()` — meilleur ratio qualité/vitesse (3 Go)
- `llava` reste en fallback
- `qwen3.5` n'ayant pas de capacité vision, le routage vers un modèle dédié est obligatoire

### 📄 Procédure de Changement de Modèle

Pour changer de modèle LLM à l'avenir, modifier **3 fichiers uniquement** :

- `Étape 1:` `config.yaml` → champ `llm.local.default_model`
- `Étape 2:` `Modelfile` → directive `FROM`
- `Étape 3:` Terminal → `ollama pull <nouveau-modele>` puis `.\create_custom_model.bat`

---

# 🧠 Version 6.6.0 - Mode Thinking & Refonte Interface (24 Février 2026)

### 🚀 Nouveautés Principales

#### 🧠 Mode Thinking — Raisonnement en Deux Passes

- **Détection automatique de complexité** : Le moteur IA analyse chaque requête et déclenche le mode thinking pour les questions complexes (longueur > 150 caractères, mots-clés analytiques, requêtes multi-questions, blocs de code, etc.)
- **Première passe de raisonnement** : Avant de répondre, l'IA effectue une réflexion interne étape par étape via `generate_thinking_stream()` — sans ajouter ce raisonnement à l'historique de conversation
- **Streaming temps réel** : Chaque token de raisonnement s'affiche instantanément dans un widget dépliable animé dans le chat
- **Widget "Raisonnement" animé** :
  - Titre cycling animé : `Raisonnement.` → `Raisonnement..` → `Raisonnement...` (toutes les 400 ms)
  - Bouton ▼/▶ pour déplier/replier le contenu
  - État final : `Raisonnement ✓` quand la réflexion est terminée
- **Réponse enrichie** : La réponse finale intègre le contexte du raisonnement préalable pour une qualité accrue
- **Interruption propre** : La passe thinking respecte le bouton STOP et s'arrête immédiatement

#### 🎯 Écran d'Accueil (Home Screen)

- **Nouvelle page d'accueil** : Au lancement, l'interface affiche un écran d'accueil centré avec emoji robot, titre "My_AI" et zone de saisie intégrée
- **Saisie directe depuis l'accueil** : Taper un message dans l'écran d'accueil et appuyer sur Entrée lance directement la conversation
- **Transition fluide** : L'écran d'accueil disparaît proprement et le message est transmis au chat

#### 🎨 Refonte du Header

- **Header épuré** : Suppression du logo robot, du titre "My Personal AI" et du sous-titre "Assistant IA Local" en haut à gauche — interface plus minimaliste
- **Boutons d'onglets parfaitement centrés** : `💬 Chat` et `🤖 Agents` sont maintenant positionnés via `place(relx=0.5)` pour un centrage absolu garanti, indépendant des autres éléments

---

# 🔌 Version 6.5.0 - Intégration MCP (Model Context Protocol) (20 Février 2026)

### 🚀 Nouveautés Principales

#### 🔌 Support du Model Context Protocol (MCP)
- **Client MCP Intégré** : Nouveau module `core/mcp_client.py` permettant à Ollama d'interagir avec des outils locaux et des serveurs MCP externes.
- **Outils Locaux (LocalTools)** : Encapsulation des capacités existantes (recherche web, analyse de fichiers) au format standardisé MCP.
- **Serveurs MCP Externes** : Possibilité de se connecter à des serveurs MCP externes via le transport `stdio` pour étendre les capacités de l'IA (fichiers, git, bases de données, etc.).
- **Dégradation Gracieuse** : Le système continue de fonctionner parfaitement même si le SDK `mcp` n'est pas installé.
- **Autonomie de l'IA** : Ollama décide désormais intelligemment quand et comment utiliser les outils mis à sa disposition.

#### 🌐 Amélioration de la Recherche Web
- **Correction du Scraper Brave Search** : Résolution d'un problème de décodage HTML (Brotli) qui empêchait la récupération des résultats.
- **Extraction de Données en Temps Réel** : Optimisation du prompt Ollama pour prioriser les "Extraits de recherche" (snippets) plutôt que le contenu complet de la page, garantissant des informations à jour (ex: prix du Bitcoin).
- **Détection d'Intentions Étendue** : Ajout de mots-clés liés aux lieux (café, restaurant, proche, adresse, etc.) pour forcer la recherche web sur les requêtes locales.

# 🤖 Version 6.4.0 - Création d'Agents Personnalisés (11 Février 2026)

### 🚀 Nouveautés Principales

#### 🎨 Création d'Agents Personnalisés avec IA
- **Bouton "➕ Créer Agent"** : Interface modale pour créer vos propres agents
- **Génération automatique de system prompts** : Ollama génère le system prompt optimisé selon votre description
- **Température intelligente** : L'IA choisit automatiquement la température idéale (0.2-0.8) selon le rôle
- **Description courte automatique** : Génération d'un résumé de 3-4 mots pour l'affichage sur la carte
- **Couleurs aléatoires vibrantes** : Chaque agent personnalisé a une couleur unique et attrayante
- **Gestion complète** : Édition (📝) et suppression (✖) des agents personnalisés
- **Persistance JSON** : Sauvegarde automatique dans `data/custom_agents.json`

#### 🎯 Fonctionnalités d'Édition
- **Édition du nom et de la description** : Modifiez vos agents personnalisés à tout moment
- **Régénération intelligente du prompt** : Si vous changez la description, le system prompt est automatiquement régénéré
- **Édition rapide du nom** : Changement de nom instantané sans régénération
- **Interface modale réutilisable** : Même interface élégante pour création et édition

#### 🔧 Intégration Workflow
- **Drag & Drop** : Les agents personnalisés sont draggables comme les agents par défaut
- **Workflows mixtes** : Combinez agents par défaut et agents personnalisés dans vos workflows
- **Affichage en grille** : Les agents personnalisés apparaissent après les 9 agents par défaut
- **Icône unique** : Chaque agent personnalisé utilise l'emoji 🤖

### 📊 Format des Agents Personnalisés

Structure JSON d'un agent personnalisé :
```json
{
  "custom_AgentName_1234567890": {
    "name": "AgentName",
    "desc": "Description complète du rôle et des capacités de l'agent",
    "short_desc": "Résumé 3-4 mots",
    "color": "#3b82f6",
    "system_prompt": "System prompt généré par Ollama...",
    "temperature": 0.5
  }
}
```

### 💡 Exemples d'Agents Personnalisés

#### Agent Traducteur
- **Nom** : TranslatorAgent
- **Rôle** : Expert en traduction multilingue avec adaptation culturelle
- **Temperature** : 0.4 (précis mais naturel)

#### Agent SEO
- **Nom** : SEOAgent
- **Rôle** : Spécialiste en référencement naturel, optimisation de contenu et stratégie SEO
- **Temperature** : 0.6 (créatif mais structuré)

#### Agent DevOps
- **Nom** : DevOpsAgent
- **Rôle** : Expert en CI/CD, containerisation, Kubernetes et automatisation d'infrastructure
- **Temperature** : 0.3 (technique et précis)

---

# 🤖 Version 6.3.0 - Drag & Drop Agents, Workflows Personnalisés et Nouveaux Agents (9 Février 2026)

### 🚀 Nouveautés Principales

#### 🆕 3 Nouveaux Agents Spécialisés
- **SecurityAgent** 🛡️ : Cybersécurité, audit de sécurité, détection de vulnérabilités (temp: 0.2)
- **OptimizerAgent** ⚡ : Optimisation de performance, refactoring, profiling (temp: 0.3)
- **DataScienceAgent** 🧬 : Data science, machine learning, analyse prédictive (temp: 0.4)

#### 🎯 Drag & Drop pour création de Workflows
- **Glisser-déposer** les agents depuis leur carte vers la zone de workflow
- **Pipeline visuel** avec noms d'agents colorés et flèches (→) entre les étapes
- **Workflows personnalisés** : Construisez votre propre chaîne d'agents sans limite
- **Exécution séquentielle** : Chaque agent reçoit le résultat du précédent

#### ⏹️ Bouton Stop pendant la génération
- **Bouton Exécuter se transforme en bouton Stop** (■ blanc sur fond blanc) pendant la génération
- **Interruption immédiate** : Arrête le streaming et toutes les étapes du workflow
- **Restauration automatique** du bouton à son état original après l'arrêt
- Comportement identique au bouton Stop de l'onglet Chat

#### 🗑️ Suppression des Workflows pré-configurés
- Section "Workflows Multi-Agents" supprimée (redondante avec le drag & drop)
- Les workflows Développement Complet, Recherche & Doc, Debug Assisté sont remplacés par le système de drag & drop plus flexible

### 🎨 Améliorations UI

#### Refonte de la zone de saisie
- **Bouton Exécuter** : Plus grand (160px), s'adapte automatiquement à la hauteur de la zone de texte
- **Bouton Clear Workflow** : Rouge (#dc2626), permet de vider le workflow en un clic
- **Alignement parfait** : Les boutons s'étirent pour s'aligner avec le bas de la zone de texte
- **Cartes agents** : Description agrandie (police 13 bold), indication de drag & drop

#### Drag & Drop
- **Indicateur flottant** lors du glissement d'un agent
- **Zone de drop visuelle** avec bordure et feedback
- **Badges colorés** dans le pipeline avec la couleur de chaque agent
- **Suppression individuelle** d'agents du workflow (clic sur le badge)

### 🔧 Architecture Technique

#### Modifications
- **`models/ai_agents.py`** : 3 nouvelles factories (SecurityAgent, OptimizerAgent, DataScienceAgent), 9 agents au total
- **`interfaces/agents_interface.py`** : Réécriture complète — drag & drop, pipeline display, bouton stop, suppression workflows pré-configurés
- **`core/agent_orchestrator.py`** : Ajout du paramètre `on_should_stop` pour interruption inter-étapes

---

# 🤖 Version 6.2.0 - Système Multi-Agents IA (22 Janvier 2026)

### 🚀 Nouveautés Principales

#### 🤖 Système d'Agents IA Spécialisés
- **6 agents spécialisés** basés sur Ollama pour des tâches ciblées :
  - **CodeAgent** 💻 : Génération et débogage de code
  - **ResearchAgent** 🔍 : Recherche et documentation
  - **AnalystAgent** 📊 : Analyse de données et insights
  - **CreativeAgent** ✨ : Contenu créatif et rédaction
  - **DebugAgent** 🐛 : Débogage et correction d'erreurs
  - **PlannerAgent** 📋 : Planification et architecture de projets

#### 🎭 Interface Graphique Agents
- **Nouvelle interface avec onglets** : Chat et Agents séparés
- **Sélection visuelle d'agents** : Cartes cliquables avec descriptions
- **Workflows pré-configurés** :
  - 🔧 **Dev** : Planification → Génération de code → Débogage
  - 📚 **Research** : Recherche → Analyse → Documentation
  - 🐛 **Debug** : Analyse d'erreur → Correction
- **Affichage en streaming** : Résultats affichés progressivement token par token
- **Statistiques en temps réel** : Tâches exécutées, agents actifs, taux de succès

#### ⚡ Orchestration Multi-Agents
- **Tâches simples** : Un agent pour une tâche spécifique
- **Workflows séquentiels** : Plusieurs agents travaillent en chaîne
- **Exécution parallèle** : Plusieurs agents sur différents aspects en simultané
- **Transmission de contexte** : Les résultats d'un agent alimentent le suivant
- **Mémoire d'agent** : Chaque agent garde l'historique de ses tâches

#### 🎨 Interface Moderne
- **Boutons Chat/Agents centrés** dans la barre supérieure
- **Zone de résultats en lecture seule** : Protection contre les modifications accidentelles
- **Design cohérent** : Style Claude maintenu sur tous les onglets
- **Navigation fluide** : Basculement instantané entre Chat et Agents

#### 🛠️ Intégration CLI
Nouvelles commandes dans l'interface en ligne de commande :
```bash
agent <type> <tâche>          # Exécuter un agent spécifique
workflow <type> <description>  # Lancer un workflow multi-agents
agents                        # Lister tous les agents disponibles
```

### 📚 Documentation

#### Nouveaux Guides
- **`docs/AGENTS.md`** : Documentation complète du système d'agents
- **`docs/AGENTS_GUI.md`** : Guide d'utilisation de l'interface graphique

### 🎯 Exemples d'Usage

#### Interface Graphique
1. **Cliquer sur l'onglet "Agents"** en haut au centre
2. **Sélectionner un agent** (ex: CodeAgent)
3. **Décrire la tâche** : "Crée une fonction de tri rapide en Python"
4. **Cliquer sur "Exécuter"**
5. **Voir le résultat** apparaître progressivement en streaming

#### Workflows Multi-Agents
```bash
# Workflow de développement complet
1. PlannerAgent → Architecture du projet
2. CodeAgent → Génération du code
3. DebugAgent → Vérification et correction
   
# Résultat : Projet complet et testé
```

#### Ligne de Commande
```bash
# Agent simple
agent code "Crée une classe Python pour gérer une liste de tâches"

# Workflow
workflow research "Intelligence artificielle dans la santé"

# Lister les agents
agents
```

### 🔧 Architecture Technique

#### Nouveaux Modules
- **`models/ai_agents.py`** (521 lignes)
  - Classe `AIAgent` : Base pour tous les agents
  - `AgentFactory` : Création d'agents pré-configurés
  - Système de prompts spécialisés par agent
  - Historique des tâches par agent

- **`core/agent_orchestrator.py`** (406 lignes)
  - `AgentOrchestrator` : Coordination des agents
  - `WorkflowTemplates` : Templates de workflows pré-configurés
  - Exécution simple, multi-agents, et parallèle
  - Streaming des résultats avec callbacks

- **`interfaces/agents_interface.py`** (916 lignes)
  - Interface graphique complète pour les agents
  - Gestion du threading pour exécution non-bloquante
  - Affichage en streaming des résultats
  - Suivi des statistiques en temps réel

#### Améliorations du Code
- **Streaming complet** : `execute_task_stream()` et `execute_multi_agent_task_stream()`
- **Callbacks** : `on_step_start`, `on_token`, `on_step_complete`
- **Zone de sortie protégée** : Mode readonly avec déblocage temporaire pour l'écriture
- **Interface à onglets** : Navigation centralisée entre Chat et Agents

### 🚦 Performances

- **Streaming temps réel** : Latence minimale, affichage progressif
- **Threading** : Exécution non-bloquante, interface toujours réactive
- **Mémoire optimisée** : Chaque agent a sa propre mémoire isolée
- **Réutilisation** : Les agents créés sont mis en cache et réutilisés

### 💡 Cas d'Usage

#### Développement
- Architecture de projet → Génération de code → Tests et débogage
- Code review automatisé avec DebugAgent
- Documentation automatique du code

#### Recherche
- Recherche de documentation → Analyse → Synthèse structurée
- Veille technologique multi-sources
- Création de rapports détaillés

#### Création de Contenu
- Brainstorming → Rédaction → Analyse qualité
- Articles de blog structurés
- Documentation technique accessible

---

# 🎨 Version 6.1.0 - Génération de Fichiers avec Ollama (14 Janvier 2026)

### 🚀 Nouveautés Principales

#### 📝 Génération de Fichiers Dynamique
- **Génération intelligente de code** : Ollama génère des fichiers complets et fonctionnels
- **Détection automatique** : Reconnaissance des commandes "génère moi un fichier..."
- **Support multi-langages** : Python, JavaScript, HTML, CSS, et plus encore
- **Code prêt à l'emploi** : Fichiers directement utilisables sans modification

#### 🧠 Intégration Contexte Ollama
- **Mémoire conversationnelle** : Ollama se souvient de toutes les générations de fichiers
- **Historique unifié** : LocalLLM partagé entre AIEngine et CustomAI
- **Contexte persistant** : Les générations de fichiers font partie de la conversation
- **Références croisées** : L'IA peut faire référence aux fichiers générés précédemment

### 🎯 Exemples d'Usage

#### Génération de Fichiers
```bash
🤖 "génère moi un fichier main.py qui me permet de jouer au morpion"
   → Génération d'un jeu de morpion complet avec interface console
   → Fichier téléchargeable directement via le nom cliquable

🤖 "crée moi un fichier index.html pour une page web moderne"
   → Génération HTML5 avec CSS moderne et responsive design
   → Prêt à ouvrir dans un navigateur

🤖 "génère un fichier calculator.py avec une calculatrice"
   → Calculatrice complète avec toutes les opérations de base
   → Code Python propre et commenté
```

#### Mémoire Contextuelle
```bash
# Jour 1
🤖 "génère moi un fichier main.py qui me permet de jouer au morpion"
   → ✅ Fichier généré

# Plus tard dans la conversation
🤖 "on a parlé de quoi aujourd'hui ?"
   → "Nous avons parlé de la génération d'un fichier main.py pour jouer au morpion..."

🤖 "peux-tu améliorer le fichier que tu m'as fait ?"
   → Ollama se souvient du fichier et peut le modifier
```

### 🔐 Sécurité et Stockage

#### Gestion des Fichiers
- **Sauvegarde automatique** : Copie dans `outputs/` pour historique
- **Téléchargement sécurisé** : Copie vers Downloads avec `shutil.copy2()`
- **Permissions préservées** : Métadonnées de fichier conservées
- **Nettoyage automatique** : Variables temporaires effacées après usage

---

# 🦙 Version 6.0.0 - Intégration Ollama & LLM Local (28 Novembre 2025)

### 🚀 Nouveautés Principales

#### 🦙 Intégration Ollama - LLM 100% Local
- **Support complet d'Ollama** : Exécution de modèles LLM directement sur votre machine
- **Architecture hybride intelligente** :
  - Si Ollama est disponible → Réponses générées par le LLM
  - Si Ollama est absent → Fallback automatique sur CustomAIModel (patterns)
- **Détection automatique** : Vérification au démarrage de la disponibilité d'Ollama
- **Modèle personnalisable** : Configuration via `Modelfile` à la racine du projet
- **100% confidentiel** : Aucune donnée n'est envoyée sur internet

#### 🔧 Nouveau Module LocalLLM
- **Fichier** : `models/local_llm.py`
- **Fonctionnalités** :
  - Connexion au serveur Ollama (`http://localhost:11434`)
  - Vérification de disponibilité du serveur
  - Détection des modèles installés (my_ai → llama3 fallback)
  - Génération de réponses via l'API Ollama
  - Injection de system prompt personnalisé
  - Gestion des timeouts et erreurs

#### 📄 Configuration Modelfile
```dockerfile
FROM llama3.1:8b
PARAMETER temperature 0.7
PARAMETER num_ctx 8192

SYSTEM """
Tu es My_AI, un assistant IA personnel expert et bienveillant.
Réponds toujours en français par défaut.
"""
```

### 🎯 Modes de Fonctionnement

| Mode | Condition | Qualité Réponses |
|------|-----------|------------------|
| **Ollama** | Ollama installé et lancé | LLM complet, conversations naturelles |
| **Fallback** | Ollama non disponible | Patterns, règles |

### 📊 Modèles Recommandés par RAM

| RAM | Modèle | num_ctx | Performance |
|-----|--------|---------|-------------|
| 8 GB | `llama3.2` (3B) | 4096 | Rapide |
| 16 GB | `llama3.1:8b` | 8192 | Équilibré ✅ |
| 32 GB | `llama3.1:70b` | 16384 | Maximum |

### 🛠️ Installation Ollama

```bash
# 1. Télécharger depuis https://ollama.com/download
# 2. Installer le modèle
ollama pull llama3.1:8b

# 3. Créer modèle personnalisé
.\create_custom_model.bat
```

### 📝 Messages au Démarrage

**Avec Ollama :**
```
✅ [LocalLLM] Ollama détecté et actif sur http://localhost:11434 (Modèle: my_ai)
```

**Sans Ollama :**
```
⚠️ [LocalLLM] Ollama non détecté. Le mode génératif avancé sera désactivé.
```

### 🔐 Sécurité & Confidentialité
- **100% local** : Tout reste sur votre machine
- **Aucune API cloud** : Pas de dépendance à OpenAI, Anthropic, etc.
- **Fonctionne hors-ligne** : Une fois Ollama et le modèle téléchargés
- **Données privées** : Vos conversations ne quittent jamais votre PC

### 📚 Documentation Mise à Jour
- **README.md** : Section Ollama ajoutée
- **ARCHITECTURE.md** : Flux avec Ollama en priorité
- **INSTALLATION.md** : Guide installation Ollama
- **OPTIMIZATION.md** : Configuration modèles par RAM
- **USAGE.md** : Modes de fonctionnement expliqués

---

# 🌤️ Version 5.7.0 - Météo Temps Réel & Mémoire Vectorielle (19 Novembre 2025)

### 🚀 Nouveautés Principales

#### 🌤️ Météo Temps Réel Intégrée
- **Service météo gratuit wttr.in** : Récupération des données météo sans clé API
- **Détection automatique** : L'IA reconnaît les questions météo et répond instantanément
- **Données en temps réel** :
  - Conditions météorologiques actuelles
  - Température et ressenti
  - Humidité et précipitations
  - Vitesse et direction du vent
  - Prévisions sur 3 jours
- **Support multi-villes** : Plus de 40 villes françaises reconnues automatiquement
- **Gestion d'erreurs intelligente** : Fallback vers liens Météo-France si service indisponible
- **Format convivial** : Réponses structurées avec emojis et liens cliquables

#### 🧠 Système de Mémoire Vectorielle (Vector Memory)
- **Architecture ML avancée** : Remplacement complet de l'ancien `million_token_context_manager`
- **Tokenization précise** : Utilisation de tiktoken cl100k_base (compatible Llama 3, vs 70% avant)
- **Recherche sémantique** : Embeddings sentence-transformers (384 dimensions)
  - Comprend le **sens** des questions, pas juste les mots
  - Trouve les synonymes et concepts similaires automatiquement
  - Similarité cosinus pour résultats ultra-pertinents
- **Base vectorielle ChromaDB** :
  - Stockage persistant sur disque (SQLite + Parquet)
  - Collections séparées (conversations, documents)
  - Recherche ultra-rapide (0.02s dans 1M tokens)
- **Capacités étendues** :
  - 1,000,000 tokens de contexte réel
  - Chunks de 512 tokens avec overlap de 50 tokens
  - Chiffrement AES-256 optionnel pour données sensibles
- **Persistance totale** : Toutes vos conversations et documents sauvegardés automatiquement

#### 🔍 Recherche Internet Optimisée
- **Réorganisation des moteurs** : DuckDuckGo API Instant en priorité #1
- **Performance améliorée** : 
  - Plus de timeouts Wikipedia grâce au nouvel ordre
  - Cloudscraper en fallback pour contourner les CAPTCHA
  - Gestion intelligente des erreurs réseau
- **Support étendu** : Détection automatique questions météo vs recherche classique

### 🛠️ Améliorations Techniques

#### 🗄️ Structure Memory/
```
memory/
├── vector_memory.py          # Gestionnaire mémoire vectorielle
├── vector_store/             # Stockage persistant (ignoré par Git)
│   ├── chroma_db/           # Base ChromaDB (SQLite + vecteurs)
│   └── README.md            # Documentation complète du système
└── __init__.py
```

#### 📊 Comparaison Performances

| Métrique | Ancien (v5.6) | Nouveau (v5.7) | Amélioration |
|----------|---------------|----------------|--------------|
| **Comptage tokens** | Mots (~70% précis) | tiktoken cl100k_base | Précision maximale |
| **Recherche** | Mots-clés exact | Sémantique | Comprend synonymes |
| **Vitesse recherche** | O(n) linéaire | O(log n) vectorielle | 100x plus rapide |
| **Persistance** | Perdu au redémarrage | ChromaDB permanent | ♾️ |
| **Capacité stable** | ~300K tokens | 1M+ tokens | +233% |
| **Météo** | ❌ Non disponible | ✅ Temps réel | Nouveau |

#### 🔐 Sécurité & Confidentialité
- **Données locales** : dossier `memory/vector_store/` exclu de Git (.gitignore)
- **Chiffrement optionnel** : AES-256 pour protéger conversations sensibles
- **Aucune API externe** : wttr.in gratuit, pas de clé requise
- **100% privé** : Tous vos documents restent sur votre machine

### 🎯 Exemples d'Usage Nouveaux

#### Météo
```bash
🤖 "Quelle est la météo à Toulouse ?"
   → Conditions actuelles + température + humidité + vent + prévisions 3 jours

🤖 "Quel temps fait-il à Paris aujourd'hui ?"
   → Données temps réel mises à jour automatiquement

🤖 "Température à Lyon ?"
   → Réponse instantanée avec toutes les infos météo
```

#### Mémoire Vectorielle
```bash
# Jour 1
🤖 "Crée une fonction Python pour parser du JSON"
   → Assistant crée le code et le sauvegarde dans vector_memory

# Jour 15 (2 semaines après)
🤖 "Comment je parse du JSON déjà ?"
   → Assistant retrouve la conversation du Jour 1 grâce à la recherche sémantique
   → "Voici le code que je t'ai donné il y a 2 semaines : ..."
```

### 🐛 Corrections Majeures

#### Recherche Internet
- ✅ **Ordre des moteurs corrigé** : API Instant prioritaire (était en 3ème)
- ✅ **Timeouts Wikipedia résolus** : Contournement proxy entreprise
- ✅ **DuckDuckGo Lite abandonnée** : Status 202 + CAPTCHA trop fréquents
- ✅ **Gestion erreurs améliorée** : Messages clairs au lieu de crash

#### Million Token Manager
- ✅ **Comptage tokens cassé** : Remplacé par tiktoken (cl100k_base)
- ✅ **Recherche inefficace** : Remplacée par recherche vectorielle
- ✅ **Perte de données** : ChromaDB sauvegarde tout automatiquement
- ✅ **Chunks mal coupés** : Overlap intelligent de 50 tokens

### 🔧 Configuration

#### Activer le Chiffrement
```python
from memory.vector_memory import VectorMemory

vm = VectorMemory(
    enable_encryption=True,
    encryption_key="votre-clé-32-caractères-ici"
)
```

#### Augmenter la Capacité Mémoire
```python
vm = VectorMemory(
    max_tokens=2_000_000,  # 2M tokens au lieu de 1M
    chunk_size=1024,       # Chunks plus grands
    chunk_overlap=100      # Plus de contexte
)
```

### 📚 Documentation Mise à Jour
- **memory/vector_store/README.md** : Guide complet du système vectoriel
- **.gitignore** : Exclusion données personnelles (chroma_db, *.sqlite3, etc.)

---

# ✨ Version 5.6.0 - Refonte PEP 8 & Résumé d'URL (28 Octobre 2025)

### 🚀 Nouveautés principales

#### 🔗 Résumé automatique d'URL
- **Fonctionnalité de résumé de pages web** : L'IA peut désormais visiter et résumer automatiquement le contenu de n'importe quelle URL
- **Détection intelligente d'URL** : Reconnaissance automatique des demandes de résumé avec patterns variés
  - "Résume cette page : [lien]"
  - "Résume ce lien : [lien]"
  - "Que contient cette page : [lien]"
  - "Résume ceci : [lien]"
- **Extraction de contenu avancée** :
  - Parsing HTML intelligent avec BeautifulSoup
  - Extraction du contenu principal (article, main, .content)
  - Nettoyage automatique des scripts, styles, nav, footer
  - Support multi-stratégies pour différents formats de sites
- **Résumés structurés** :
  - Titre de la page
  - URL source
  - Top 5 des phrases clés
  - Statistiques (nombre de mots, phrases)
  - Mots-clés principaux automatiquement extraits
- **Cache intelligent** : Mise en cache des résumés pour éviter les requêtes répétées (TTL: 1h)
- **Gestion d'erreurs complète** : Timeout, 404, 403, erreurs de connexion avec messages explicites

#### 🧹 Refonte PEP 8 & Qualité du code
- **Normalisation complète du code Python** selon les standards PEP 8
- **Organisation améliorée** : Tous les fichiers Python refactorisés pour une meilleure lisibilité
- **Cohérence des conventions** :
  - Noms de variables et fonctions en snake_case
  - Noms de classes en PascalCase
  - Constantes en MAJUSCULES
  - Documentation docstrings standardisée
- **Imports optimisés** : Ordre et organisation des imports selon PEP 8
- **Espacement et formatage** : Respect strict des règles de formatage Python

### 🎯 Exemples d'usage nouveaux
```bash
🤖 "Résume cette page : https://fr.wikipedia.org/wiki/Tour_Eiffel"
🤖 "Résume ce lien : https://www.python.org"
🤖 "Que contient cette page : https://github.com/anthropics"
🤖 "Résume ceci : https://www.example.com/article"
```

---

# 🟢 Version 5.5.0 - Génération de code par API & Simplification Architecture (29 Septembre 2025)

### 🚀 Nouveautés principales

#### 🌐 Génération de code par API
- Ajout de la génération de code automatisée via des APIs externes : GitHub, Stack Overflow, etc.
- Recherche et intégration de solutions de code en temps réel depuis des sources web spécialisées.

#### 🏗️ Simplification de l'architecture
- Refactoring et simplification des modules principaux pour une meilleure maintenabilité.
- Réduction de la complexité des imports et des dépendances internes.
- Documentation technique mise à jour pour refléter la nouvelle structure.

#### 🐞 Corrections et améliorations
- Optimisation des performances lors de la génération et de l'intégration de code externe.
- Correction de bugs mineurs liés à la gestion des API et à la modularité.

---

# 🚀 Version 5.0.0 - SYSTÈME 1 MILLION DE TOKENS RÉEL (3 Septembre 2025)

### 🎯 RÉVOLUTION ULTRA : 1,048,576 TOKENS DE CONTEXTE RÉEL

#### 💥 Capacités Ultra-Étendues
- **1,048,576 tokens de contexte RÉEL** (1M tokens, vs 4K-8K standards)
- **Architecture 100% locale** avec persistance SQLite optimisée
- **Compression intelligente multi-niveaux** : 2.4:1 à 52:1 selon le contenu
- **Gestion automatique de la mémoire** et auto-optimisation
- **Recherche sémantique ultra-rapide** avec TF-IDF et similarité cosinus

#### 🧠 Nouveaux Composants Ultra
- **UltraCustomAI** : Modèle principal avec contexte étendu
- **IntelligentContextManager** : Gestionnaire de contexte intelligent avec ML
- **MillionTokenContextManager** : Persistance et compression avancée
- **FileProcessor** : Processeur unifié pour tous types de fichiers
- **GUI Ultra Modern** : Interface optimisée pour le système 1M tokens

#### 🔧 Améliorations Techniques Majeures
- **Chunking intelligent** avec détection automatique de blocs logiques
- **Compression adaptative** : texte, code, documents selon leur nature
- **Base de données SQLite** avec indexation pour performances optimales
- **Système de fallback** pour toutes les dépendances optionnelles (sklearn, etc.)
- **Architecture modulaire** avec imports robustes et gestion d'erreurs

#### 🎨 Interface Utilisateur Ultra
- **Support des blocs de code Python** avec coloration syntaxique Pygments
- **Formatage Markdown avancé** avec gras, italique, liens cliquables
- **Animation de frappe** optimisée pour les réponses longues (1M tokens)
- **Hauteur adaptative** automatique selon le contenu des réponses
- **Nettoyage des messages de debug** pour une expérience utilisateur fluide

#### 🐛 Corrections et Stabilité
- **Résolution des erreurs d'import** : chemins corrigés, dépendances installées
- **Compatibility multiplateforme** avec fallbacks pour toutes les librairies
- **Gestion d'erreurs robuste** dans tous les composants critiques
- **Optimisation mémoire** pour éviter les débordements avec 1M tokens

#### 📊 Statistiques et Monitoring
- **Métriques en temps réel** : tokens utilisés, documents traités, chunks créés
- **Vérification système** automatique des composants Ultra
- **Logs optimisés** pour le débogage sans spam utilisateur

---

# 🧠 Version 4.0.0 - FAQ Thématique & Robustesse (25 Juillet 2025)

### ✨ Nouveautés Majeures

#### 📚 FAQ locale multi-fichiers thématiques
- Chargement automatique de tous les fichiers `enrichissement*.jsonl` du dossier `data/`
- Organisation possible par thèmes (culture, informatique, langues, sciences, synonymes, etc.)
- Ajout, modification ou suppression de fichiers sans redémarrage du code

#### 🧠 Matching FAQ prioritaire et ajustable
- La FAQ est toujours consultée en premier, même en mode asynchrone (GUI moderne)
- Seuils de tolérance aux fautes d’orthographe ajustables (TF-IDF et fuzzy)
- Matching exact, TF-IDF, puis fuzzy (rapide et robuste)

#### 🔧 Debug et logs simplifiés
- Suppression des logs verbeux (diffs, fuzzy, etc.)
- Logs clairs sur la normalisation et le matching

#### 🏗️ Robustesse et modularité
- Correction du routage asynchrone (FAQ prioritaire partout)
- Code plus modulaire pour l’enrichissement et la FAQ
- Support de l’enrichissement par thèmes pour une personnalisation maximale

### 📚 Documentation et guides mis à jour
- Tous les guides (README, QUICKSTART, etc.) expliquent le fonctionnement de la FAQ thématique
- Exemples d’organisation par thèmes et d’ajustement des seuils

---

## 🎨 Version 3.0.0 - INTERFACE GRAPHIQUE MODERNE (18 Juillet 2025)

### ✨ Révolution de l'Interface Utilisateur

#### 🎨 Interface Graphique Moderne Style Claude
- **Design moderne** : Interface sombre élégante inspirée de Claude
- **Bulles de chat optimisées** : 
  - Messages utilisateur avec bulles positionnées à droite
  - Messages IA sans bulle, texte simple et lisible
  - Hauteur adaptative automatique selon le contenu
  - Positionnement optimisé pour tous types d'écrans

#### 💬 Système de Messages Révolutionné
- **Formatage de texte avancé** : Support complet du texte en **gras** avec Unicode
- **Messages non-scrollables** : Remplacement des zones de texte par des labels simples
- **Animation de réponse** : Indicateurs visuels de réflexion et recherche internet
- **Timestamp automatique** : Horodatage discret pour chaque message

#### 🖱️ Fonctionnalités Interactives
- **Drag & Drop** : Glisser-déposer de fichiers PDF, DOCX et code directement
- **Raccourcis clavier** : 
  - Entrée : Envoyer message
  - Shift+Entrée : Nouvelle ligne
  - Ctrl+L : Effacer conversation
- **Boutons d'action** : Clear Chat, Aide, chargement de fichiers

#### 🎯 Design Responsive
- **Adaptation écran** : Optimisation automatique selon la taille d'écran
- **Polices adaptatives** : Tailles de police intelligentes par OS et résolution
- **Plein écran automatique** : Lancement en mode maximisé avec focus

### 🛠️ Architecture Technique Avancée

#### 📦 Nouvelles Dépendances UI
- `customtkinter>=5.2.0` : Framework UI moderne avec thèmes sombres
- `tkinterdnd2>=0.3.0` : Support drag & drop natif
- `pillow>=10.0.0` : Traitement d'images pour l'interface

#### 🎨 Système de Style Moderne
- **Couleurs modernes** : Palette sombre professionnelle avec accents colorés
- **Typographie adaptative** : Polices système optimisées (Segoe UI, SF Pro, Ubuntu)
- **Animations fluides** : Indicateurs de statut avec animations personnalisées

#### 🔧 Optimisations Performance
- **Rendu optimisé** : Labels au lieu de zones de texte pour de meilleures performances
- **Scroll intelligent** : Défilement automatique vers les nouveaux messages
- **Mémoire efficace** : Gestion optimisée de l'historique des conversations

### 📝 Fonctionnalités Texte Avancées
- **Unicode Bold** : Conversion automatique `**texte**` vers 𝐭𝐞𝐱𝐭𝐞 en gras Unicode
- **Formatage intelligent** : Préservation de la mise en forme dans les labels
- **Wrapping automatique** : Adaptation du texte à la largeur des bulles

### 🚀 Expérience Utilisateur
- **Interface intuitive** : Design inspiré des meilleures pratiques de Claude
- **Feedback visuel** : Animations de réflexion et recherche internet
- **Gestion d'erreurs** : Messages d'erreur élégants avec notifications temporaires
- **Message de bienvenue** : Introduction claire des fonctionnalités disponibles

---

## 🌐 Version 2.3.0 - RECHERCHE INTERNET (11 Juillet 2025)

### ✨ Nouvelles Fonctionnalités Majeures

#### 🌐 Recherche Internet Intelligente
- **Moteur de recherche intégré** : Accès en temps réel aux informations web
  - API DuckDuckGo pour recherches anonymes et rapides
  - Extraction automatique du contenu des pages web
  - Résumés intelligents des résultats de recherche
  - Support multilingue avec priorité au français

#### 🧠 IA Contextuelle Avancée
- **Reconnaissance d'intentions étendues** :
  - Nouveau pattern `internet_search` avec 15+ variations
  - Détection automatique du type de recherche (actualités, tutoriels, définitions)
  - Extraction intelligente des requêtes depuis le langage naturel
  - Adaptation des réponses selon le contexte de recherche

#### 🛠️ Architecture Technique
- **Nouveau module** : `models/internet_search.py`
  - Classe `InternetSearchEngine` complète et robuste
  - Gestion d'erreurs avancée avec retry automatique
  - Timeout adaptatif et headers anti-détection
  - Traitement parallèle de multiples sources web

### 🎯 Exemples d'Usage Nouveaux
```bash
🤖 "Cherche sur internet les actualités Python"
🤖 "Recherche des informations sur l'IA en 2025"  
🤖 "Trouve-moi comment faire du pain"
🤖 "Peux-tu chercher les dernières news sur Tesla ?"
🤖 "Informations sur le réchauffement climatique"
```

### 📦 Nouvelles Dépendances
- `requests>=2.31.0` : Requêtes HTTP robustes
- `beautifulsoup4>=4.12.0` : Extraction de contenu web
- `lxml>=4.9.0` : Parsing HTML haute performance

### 🔧 Améliorations Système
- **Interface utilisateur** : Aide mise à jour avec exemples de recherche
- **Documentation** : README et guides enrichis avec la recherche internet
- **Configuration** : Support des proxies et paramètres réseau
- **Logs** : Traçabilité complète des recherches internet

---

## 🚀 Version 2.2.0 - IA Locale Avancée (10 Juillet 2025)

### 🎯 Fonctionnalités Majeures

#### 🧠 Reconnaissance d'Intentions Avancée
- **Nouvelles intentions détectées** :
  - Salutations étendues : "slt", "bjr", "salut", "bonjour", "hello", etc.
  - Questions sur le code : Distinction automatique des questions techniques
  - Questions sur documents : Référencement intelligent aux documents traités
  - Conversations générales : Gestion adaptative des échanges libres

#### 💾 Mémoire Conversationnelle Intelligente
- **Stockage contextuel** : Documents et code traités restent en mémoire
- **Référencement croisé** : L'IA fait référence aux éléments précédents
- **Persistance de session** : Continuité des conversations
- **Clear intelligent** : Remise à zéro complète avec gestion d'état

#### 📄 Traitement de Documents Amélioré
- **Analyse universelle** : Support PDF et DOCX avec structure préservée
- **Mémorisation automatique** : Contenu immédiatement disponible pour questions
- **Résumés contextuels** : Format adaptatif selon le type de document
- **Extraction intelligente** : Points clés et thèmes automatiquement identifiés

### 🔧 Améliorations Techniques

#### Architecture 100% Locale
- **Suppression des dépendances externes** : Plus besoin d'Ollama, OpenAI, etc.
- **Moteur IA custom** : Logique de raisonnement développée spécialement
- **Patterns linguistiques locaux** : Reconnaissance d'intentions sans API
- **Base de connaissances intégrée** : Informations stockées localement

#### Interface Utilisateur
- **GUI moderne** : Interface Tkinter optimisée et intuitive
- **Bouton Clear Chat** : Remise à zéro complète avec confirmation
- **Gestion d'erreurs robuste** : Messages clairs et récupération gracieuse
- **Glisser-déposer** : Chargement direct de fichiers PDF/DOCX

#### Gestion des Réponses
- **Formatage adaptatif** : Réponses formatées selon le type de question
- **Extraction intelligente** : Gestion des réponses complexes et imbriquées
- **Cohérence contextuelle** : Références aux éléments précédemment traités
- **Prévention des doublons** : Évite les réponses répétitives

### 🐛 Corrections de Bugs

#### Détection d'Intentions
- **Faux positifs corrigés** : Questions d'identité/capacités vs questions sur documents
- **Patterns améliorés** : Structure des patterns linguistiques corrigée
- **Fallback intelligent** : Gestion améliorée des intentions non reconnues
- **Debug intégré** : Logs de débogage pour diagnostic facile

#### Mémoire et Stockage
- **Synchronisation** : Session context synchronisé avec la mémoire
- **Stockage de code** : Méthode `store_code_content` ajoutée
- **Gestion d'erreurs** : Récupération gracieuse en cas de problème de mémoire
- **Clear complet** : Effacement de toutes les données de session

#### Interface et UX
- **Message de bienvenue** : Réaffiché après clear chat
- **Formatage des réponses** : Gestion des dictionnaires et types complexes
- **Gestion des erreurs** : Messages d'erreur clairs et utiles
- **Navigation fluide** : Workflow utilisateur optimisé

### 📚 Documentation Mise à Jour

#### Documentation Complète
- **README.md** : Vue d'ensemble actualisée avec fonctionnalités 100% locales
- **ARCHITECTURE.md** : Structure technique mise à jour
- **USAGE.md** : Guide d'utilisation avec exemples d'intentions
- **INSTALLATION.md** : Installation simplifiée sans dépendances externes

#### Guides et Exemples
- **QUICKSTART_NEW.md** : Guide de démarrage rapide moderne
- **examples/intention_detection.py** : Démonstration des intentions
- **examples/workflow_examples.py** : Scénarios d'usage complets
- **README exemples mis à jour** : Nouveaux cas d'usage documentés

### 🔒 Sécurité et Confidentialité

#### Protection des Données
- **100% Local** : Aucune donnée n'est envoyée à l'extérieur
- **Stockage sécurisé** : Tous les fichiers restent sur votre machine
- **Mémoire privée** : Conversations et documents confidentiels
- **Pas de télémétrie** : Aucun tracking ou envoi de statistiques

#### Isolation Complète
- **Pas d'internet requis** : Fonctionnement hors ligne après installation
- **Pas d'API externes** : Indépendance totale des services cloud
- **Contrôle total** : Utilisateur maître de ses données
- **Audit transparent** : Code source ouvert et vérifiable

### 🚀 Performances

#### Optimisations
- **Démarrage rapide** : Initialisation optimisée de tous les composants
- **Mémoire efficace** : Gestion intelligente de la mémoire conversationnelle
- **Réponses rapides** : Traitement local sans latence réseau
- **Ressources minimales** : Fonctionnement optimal sur machines modestes

#### Stabilité
- **Gestion d'erreurs** : Récupération gracieuse en cas de problème
- **Tests robustes** : Validation de tous les workflows utilisateur
- **Logging intégré** : Suivi des opérations pour diagnostic
- **Fallbacks intelligents** : Alternatives en cas d'échec

### 🔮 Évolutions Futures Planifiées

#### Fonctionnalités à Venir
- **Extension VS Code** : Intégration directe dans l'éditeur
- **API REST locale** : Interface pour intégrations tierces
- **Support de langages** : Extension à d'autres langages de programmation
- **Interface web** : Version navigateur pour usage distant

#### Améliorations Techniques
- **Modèles LLM optionnels** : Support optionnel de modèles externes
- **Cache intelligent** : Mise en cache des résultats fréquents
- **Plugins système** : Architecture de plugins pour extensions
- **Synchronisation** : Sync optionnelle entre instances

---

## 📋 Versions Précédentes

### Version 2.1.0 - Interface Graphique
- Ajout de l'interface GUI Tkinter
- Traitement de fichiers PDF/DOCX
- Gestion de base des conversations

### Version 2.0.0 - Architecture Modulaire
- Refactorisation complète de l'architecture
- Séparation des responsabilités
- Modules spécialisés (processors, generators, etc.)

### Version 1.0.0 - Version Initiale
- IA de base avec Ollama
- Interface CLI simple
- Fonctionnalités basiques de conversation

---

🤖 **My Personal AI** - Votre IA locale évolutive et sécurisée !
