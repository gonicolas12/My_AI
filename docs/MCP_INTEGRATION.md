# 🔌 Intégration MCP (Model Context Protocol)

## 📋 Vue d'Ensemble

Le **Model Context Protocol (MCP)** est un standard ouvert pour brancher des outils sur un modèle d'IA. Dans My_AI, des **serveurs MCP externes** (fichiers, Git, pages web, recherche, un service en ligne, ou un serveur à vous) ajoutent leurs outils à ceux du chat : le modèle les appelle de lui-même quand une question en a besoin, dans la fenêtre comme depuis le téléphone. Un serveur tourne sur ce PC, lancé par sa commande, ou se joint par internet (serveur distant, avec un jeton ou une connexion à votre compte). Ses **prompts** deviennent des commandes `/serveur:prompt` du chat, et ses **ressources** se joignent à un message comme un fichier.

Avant un outil qui peut modifier quelque chose, le chat **demande votre accord** (voir « Accord avant un outil » plus bas).

Le menu **Connecteurs MCP** de la fenêtre (icône de prise, troisième bouton en bas de la barre latérale, après Réglages et la lecture automatique) les active ou les coupe **sans relancer l'appli**, montre l'état et les outils de chacun, et en ajoute à partir de la configuration JSON donnée par leur documentation.

## 🏗️ Architecture MCP dans My_AI

L'intégration repose sur `core/mcp_client.py` (`MCPManager`), le pont entre Ollama et les outils.

### 1. Outils intégrés (LocalTools)

Ce sont des fonctions Python de My_AI, proposées au modèle avec un schéma JSON comme le sont les outils MCP, mais sans passer par le protocole : elles tournent dans le processus de l'application et sont toujours là.

L'IA a un accès direct encadré à votre PC pour travailler selon ses plans :
- `write_local_file` : Crée ou écrit dans un fichier sur votre ordinateur.
- `move_local_file` : Renomme ou déplace un fichier (conserve les dossiers parents grâce à Mkdir intégré).
- `create_directory` : Crée de nouveaux dossiers de travail.
- `list_directory` : Liste un dossier, avec la taille et les dates de création et de modification de chaque élément, du plus récent au plus ancien. Son paramètre `period` ne garde que ce qui a été créé ou modifié pendant une période (`today`, `yesterday`, `week`, `last_week`, `month`, `3d`, un mois, un jour, `since 20/11`, une plage…) : « Qu'est-ce que j'ai téléchargé aujourd'hui ? ».
- `search_local_files` : Explore la racine de votre PC par glob pattern (ex: `*.py`) ; chaque fichier trouvé vient avec sa taille et ses dates.
- `read_local_file` : Analyse et relit le contenu de n'importe quel de vos fichiers locaux.
- `delete_local_file` : Supprime un fichier **avec confirmation utilisateur**.
- `search_memory` : cherche dans la mémoire de My_AI (faits retenus, documents du panneau Mémoire). Retenir ne passe par aucun outil : My_AI lit dans vos messages ce qu'il faut retenir (voir [MEMORY.md](MEMORY.md#-mémoriser-depuis-le-chat)).
- `use_skill`, `create_skill`, `update_skill`, `delete_skill` : lisent, créent, modifient et suppriment les **skills** (savoir-faire au format SKILL.md). Ils ne sont offerts que quand des skills existent ou que le message en parle ; `update_skill` (avec ce qui change) et `delete_skill` demandent votre accord. `run_skill_script` lance un script d'un skill, avec votre accord à chaque lancement, quand un skill activé en a un. Voir [SKILLS.md](SKILLS.md).
- Et bien d'autres outils (recherche web, génération de documents, calcul…).

### 2. Serveurs MCP externes

Un serveur **local** est un processus lancé en **stdio** par sa commande (`npx` pour Node.js, `uvx` ou `python` pour Python). Un serveur **distant** se joint à son adresse en **Streamable HTTP**, ou en **SSE**, l'ancien transport, pour ceux qui n'ont que lui ; il reçoit ses en-têtes HTTP (une clé, un jeton) ou passe par une connexion à votre compte (OAuth). Les outils de l'un comme de l'autre rejoignent ceux du chat sous le nom **`serveur__outil`** (par exemple `git__git_status`) ; la ligne d'outil de la fenêtre affiche « 🔌 git : git_status… », ou le titre que le serveur donne à son outil.

Les sessions vivent dans une boucle asyncio dédiée (fil `mcp-servers`), d'un appel d'outil à l'autre, jusqu'à la fermeture de l'appli, qui arrête les serveurs : aucun processus ne reste derrière elle.

Où servent-ils : le chat de la fenêtre et du téléphone (même service). Pas la page Code ni l'extension VS Code (voir plus bas), ni les agents de la page Agents.

## 🚀 Comment ça marche ?

1. **Lancement** : au démarrage, les serveurs activés sont lancés en arrière-plan, sans retarder l'appli ; le menu MCP en lance ou en arrête à chaud.
2. **Exposition** : à chaque message, les outils intégrés et ceux des serveurs légers ; d'un gros serveur, seulement ceux qui servent ce message (voir « Quels outils l'IA reçoit »). Quand l'ensemble change, le prompt du chat est relu d'avance, pour que le message suivant n'attende pas cette lecture.
3. **Décision** : le modèle choisit seul s'il appelle un outil. Mesuré le 02/12/2026 avec `my_ai` (qwen3.5:4b) et un serveur de test : le bon outil externe et la bonne réponse 8 fois sur 8, et aucun appel pour une question sans rapport.
4. **Accord** : un outil qui peut modifier quelque chose attend votre réponse (voir « Accord avant un outil »).
5. **Exécution** : l'appel part au serveur ; son résultat revient au modèle (voir « Résultats » plus bas).
6. **Synthèse** : le modèle rédige la réponse à partir du résultat.

## 🧭 Quels outils l'IA reçoit

`my_ai` lit au plus `num_ctx` tokens (32 768) : prompt système, outils, historique, résultats d'outils et réponse s'y partagent. Avant le 03/12/2026, tous les outils de tous les serveurs entraient à chaque message ; ceux de Notion (77 outils, ≈ 64 000 tokens, surtout leurs schémas de paramètres) n'y tenaient pas : Ollama refusait chaque requête du chat, même sans rapport avec Notion, et la réponse de repli inventait des pages. `core/mcp_routing.py` choisit désormais, message par message :

- **Serveur léger** (ses outils tiennent en 3 000 tokens) : offert en entier, comme avant ; le modèle décide seul s'il s'en sert.
- **Gros serveur** (Notion, par exemple) : offert quand le message le **nomme** (« Dans mon Notion, … ») ou quand la **conversation s'en sert déjà** (ses trois messages suivants : « et la deuxième page ? »). Viennent alors ses outils d'entrée (`search`, `fetch`, la convention de nombreux serveurs), ceux que la conversation vient d'appeler, puis les plus proches du message, six au plus.
- **Sans être nommé**, un gros serveur n'offre que ses outils **en lecture seule** très proches de la demande (similarité ≥ 0,75 avec le modèle d'embeddings Granite), trois au plus : « Quelles sont mes pages récentes ? » appelle `list-recent-pages`. La similarité seule ne sait pas dire si un message concerne un serveur : mesurée sur 31 messages, elle allait de 0,64 à 0,80 pour des messages qui concernaient Notion sans le nommer, et de 0,53 à 0,77 pour des messages sans rapport (« Crée un document Word qui résume la réunion » à 0,77 sur `create-meeting-note`).
- **Budget** : un quart du contexte pour l'ensemble des outils externes (8 192 tokens). Un outil plus gros que le budget n'est jamais offert (`notion-query-data-sources`, ≈ 8 500 tokens). Le poids d'un outil est estimé à « caractères de sa définition / 3,3 + 12 » tokens : mesuré sur les 77 outils de Notion, aucun n'est sous-estimé.
- **Proposé à l'IA** : chaque outil a son interrupteur dans le menu MCP ; un outil retiré n'est jamais offert (champ `disabled_tools`).
- **Filet** : si Ollama refuse encore la requête (prompt plus long que le contexte), le message est refait sans les outils des gros serveurs, et le modèle est prévenu ; une réponse sans aucun outil ne prétend plus avoir consulté un service. Un serveur nommé mais pas connecté (désactivé, en erreur, connexion requise) est signalé au modèle, qui le dit au lieu de répondre à sa place.

La sélection de chaque message est écrite dans le journal : `🧭 [MCP] Outils externes offerts : notion (6)`.

Vérifié le 03/12/2026 avec le vrai serveur Notion et `my_ai` : « Quelle est la capitale de l'Australie ? » sans aucun outil Notion (8 s), une recherche internet par `web_search` seul, « Dans mon Notion, quelles pages parlent de Scénario ? » par `notion-search` (les 3 vraies pages), la question suivante sans nommer Notion par `notion-fetch` et un résumé de la vraie page, « Quelles sont mes pages récentes ? » par `notion-list-recent-pages` seul. Une connexion Notion vaut pour un espace de travail, choisi sur la page de connexion de Notion : pour en changer, « Se déconnecter » puis « Se connecter ».

## 🖱️ Le menu Connecteurs MCP

Chaque serveur y montre :
- une **pastille** : gris désactivé, accent qui pulse pendant la connexion, vert connecté, rouge en erreur ;
- sa **commande** et ses arguments ou, pour un serveur distant, son **adresse** et un badge HTTP ou SSE ;
- son **état** : « Connecté · 16 outils », ou la cause d'une erreur (commande introuvable, variable d'environnement absente, pas de réponse au lancement, serveur arrêté, serveur injoignable, connexion requise…) avec les dernières lignes de sa sortie d'erreur ;
- les **noms** de ses variables d'environnement et de ses en-têtes (jamais leurs valeurs) ;
- son **compte**, pour un serveur en connexion par compte : « Se connecter », « Connexion en attente dans le navigateur… », ou « Compte connecté » et « Se déconnecter » ;
- pour un gros serveur, la ligne « Beaucoup d'outils (≈ … tokens) » : l'IA ne reçoit que ceux qui servent le message (voir plus haut) ;
- ses **outils**, dépliables, avec leur description, les indications du serveur (« lecture seule », « peut supprimer ou écraser »), ceux qui demandent votre accord, ceux « toujours autorisés », que « retirer » remet sous confirmation, et l'interrupteur **Proposé à l'IA** de chacun (« trop volumineux pour le modèle » quand il dépasse la place des outils) ;
- ses **prompts**, avec leur commande `/serveur:prompt` et leurs arguments (`?` marque un argument facultatif), et ses **ressources**.

Actions : **interrupteur** (connexion ou arrêt immédiat), **Relancer**, **Modifier**, **Supprimer** (serveurs ajoutés depuis le menu ; un exemple de `config.yaml` se désactive mais ne se supprime pas).

**Ajouter un serveur** : collez la configuration JSON de sa documentation, le formulaire se remplit. Formats lus : `{"mcpServers": {…}}` (le plus répandu), `{"servers": {…}}` (VS Code), l'entrée seule `"nom": {…}` copiée sans accolades, ou un serveur sans nom. Un serveur distant se reconnaît à son `url` (ou son `serverUrl` ; `"type": "sse"` pour l'ancien transport). Une clé demandée par VS Code (`${input:…}`) reste à remplir dans le formulaire ; entourée de texte, son modèle s'affiche à sa place (« Bearer … ») et la valeur tapée s'y insère : on tape le jeton seul. Plusieurs serveurs dans le même JSON s'ajoutent d'un coup.

Le formulaire règle aussi le **type** (local, distant en HTTP, distant en SSE), la **connexion par compte (OAuth)** d'un serveur distant, et quand **demander avant d'utiliser un outil**.

À la modification, une valeur de variable ou d'en-tête laissée vide garde celle enregistrée : une clé API ou un jeton n'est jamais renvoyé à la fenêtre.

## ⚙️ Configuration

Deux sources, fusionnées au démarrage :

1. la section `mcp.servers` de `config.yaml` : les **exemples** livrés avec My_AI, tous désactivés ;
2. `data/mcp_servers.json` : ce que vous changez dans le menu (activer un exemple, ajouter, modifier, supprimer, outils toujours autorisés). Ce fichier est **ignoré par git** : une clé API tapée dans le menu ne finit pas dans le dépôt, et `config.yaml` reste tel qu'il est livré. Pour un même nom, ses champs l'emportent.

Les jetons des connexions par compte sont gardés à part, dans `data/mcp_oauth.json`, ignoré par git lui aussi.

```yaml
mcp:
  servers:
    filesystem:           # Node.js
      enabled: false
      command: "npx"
      args: ["-y", "@modelcontextprotocol/server-filesystem", "./"]

    git:                  # uv (uvx) : le serveur est en Python
      enabled: false
      command: "uvx"
      args: ["mcp-server-git", "--repository", "."]

    fetch:                # uv (uvx)
      enabled: false
      command: "uvx"
      args: ["mcp-server-fetch"]

    sequential_thinking:  # Node.js
      enabled: false
      command: "npx"
      args: ["-y", "@modelcontextprotocol/server-sequential-thinking"]

    brave_search:         # Node.js et une clé API Brave
      enabled: false
      command: "npx"
      args: ["-y", "@brave/brave-search-mcp-server", "--transport", "stdio"]
      env:
        BRAVE_API_KEY: "${BRAVE_API_KEY}"
```

Un serveur distant s'écrit avec son adresse (exemples à adapter) :

```yaml
    mon_service:          # distant : jeton dans un en-tête
      enabled: true
      url: "https://mcp.example.com/mcp"
      headers:
        Authorization: "Bearer ${MON_SERVICE_TOKEN}"
      confirm: always     # demander avant chacun de ses outils

    mon_compte:           # distant : connexion à votre compte (OAuth)
      enabled: true
      url: "https://mcp.example.com/mcp"
      auth: oauth
```

Champs d'un serveur :

| Champ | Rôle |
|---|---|
| `command`, `args` | Programme lancé et ses arguments (serveur local) |
| `env` | Variables d'environnement. `"${NOM}"` (ou `"${env:NOM}"`, forme de VS Code) est remplacé par la variable de l'environnement de My_AI ; si elle manque, le serveur n'est pas lancé et le menu le dit |
| `cwd` | Dossier de lancement (celui de My_AI sinon) |
| `url` | Adresse d'un serveur distant (`http://` ou `https://`) |
| `type` | `http` (Streamable HTTP, le défaut avec une `url`), `sse` (ancien transport) ou `stdio` |
| `headers` | En-têtes HTTP d'un serveur distant (clé, jeton) ; `"${NOM}"` y est remplacé comme dans `env` |
| `auth` | `oauth` : connexion à votre compte du service, depuis le menu MCP |
| `confirm` | Quand demander votre accord avant un outil : `auto` (par défaut), `always` ou `never` |
| `allowed_tools` | Outils « toujours autorisés », par leur nom sans le préfixe du serveur |
| `disabled_tools` | Outils retirés (« Proposé à l'IA » décoché) : jamais offerts au modèle |
| `timeout` | Secondes accordées à un appel d'outil (60 par défaut, de 1 à 3 600) |
| `enabled` | `true` pour le lancer |

Le nom d'un serveur préfixe ses outils : lettres, chiffres, `-` et `_`, 32 caractères au plus, sans `__`.

Un serveur ne reçoit que quelques variables de My_AI (`PATH`, `APPDATA`, `USERPROFILE`…, choisies par le SDK), celles de son `env`, et les réglages réseau s'ils existent (`HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE`) : un serveur qui va sur internet passe ainsi par le proxy du PC.

Les exemples `git` et `fetch` demandent [uv](https://docs.astral.sh/uv/) (`uvx`) ; `filesystem` doublonne en partie les outils de fichiers intégrés, qui ont déjà accès à tout le disque.

Le serveur `git` est à ne pointer que vers un dépôt de confiance ; depuis sa version 2026.12.11, le serveur ne se défend plus contre un dépôt hostile. Comme `git` lui-même, il lance les programmes que nomment la configuration et les hooks du dépôt (section « Security model » de son README), et `--repository` ne fait que limiter le dépôt qu'un appel d'outil peut viser.

## 🌐 Serveurs distants

- **Transport** : Streamable HTTP, celui des serveurs actuels ; SSE pour les anciens (`type: sse`, adresse finissant souvent par `/sse`).
- **Jeton** : dans les en-têtes (`Authorization: Bearer …`), gardé dans `data/mcp_servers.json` et jamais renvoyé à la fenêtre. Un accès refusé (HTTP 401 ou 403) s'affiche « Connexion requise ».
- **Connexion par compte (OAuth)** : au démarrage, aucune page ne s'ouvre ; le serveur attend « Se connecter » dans le menu MCP. My_AI ouvre alors la page de connexion du service dans votre navigateur (le menu permet de la rouvrir), le service revient sur `http://127.0.0.1:33418/callback`, et les jetons sont gardés dans `data/mcp_oauth.json` : les lancements suivants n'ouvrent plus rien, et le SDK MCP renouvelle les jetons expirés. « Se déconnecter » les oublie. La page a 5 minutes pour aboutir ; si le port 33418 est déjà pris, le menu le dit. La page de retour, aux couleurs de My_AI (logo en favicon, police Inter), dit le résultat et, après un échec, sa cause.
- **Connexion proposée par le serveur** : un serveur ajouté sans OAuth qui refuse l'accès en annonçant sa connexion par compte (en-tête `WWW-Authenticate` avec `resource_metadata`, comme le prévoit la spécification MCP) affiche directement « Se connecter », qui active OAuth pour lui.
- **Serveur injoignable** : adresse fausse, service arrêté ou réseau coupé ; « Relancer » réessaie.

## 🪪 Comment My_AI se présente aux services

My_AI donne son identité à chaque serveur (`core/mcp_identity.py`) :

- **À la connexion** (poignée de main MCP, `clientInfo`) : le nom **My_AI**, sa version (`ai.version` de `config.yaml`), l'adresse du dépôt GitHub et son logo (`interfaces/desktop/assets/my_ai.png`, PNG 256 × 256, servi par le dépôt public). Avant le 03/12/2026, le SDK le présentait comme « mcp 0.1.0 », sans site ni logo.
- **À l'inscription OAuth** d'un serveur distant : `client_name`, `client_uri` et `logo_uri`, que la page d'accord du service peut montrer. Notion les accepte et les garde. Une inscription déjà gardée dans `data/mcp_oauth.json` les prend à la prochaine connexion (« Se déconnecter » puis « Se connecter »).

Chaque service décide ensuite de ce qu'il montre :

- **Notion** : la modification est faite avec votre compte, et Notion la marque d'un badge « IA » à côté de « Dernière modification ». Son historique (outil `notion-get-version-changes`) note `source: "mcp"` et, pour un outil qu'il ne reconnaît pas, `source_name: "MCP"`, quelle que soit l'identité envoyée : vérifié le 03/12/2026 sur une page test, avec l'ancienne puis la nouvelle identité. Un client qu'il reconnaît y est nommé par son nom.
- **Jira et Confluence** (serveur MCP d'Atlassian) : d'après la documentation d'Atlassian, l'action est faite avec le compte de l'utilisateur, et chaque appel d'outil entre dans le journal d'audit de l'organisation, que voient les administrateurs ; le ticket ou la page n'en porte pas de marque.
- **Lecture** : elle ne laisse pas de trace visible pour les autres utilisateurs.

## 💬 Prompts et ressources

**Prompts** : chaque prompt d'un serveur connecté devient une commande du chat, `/serveur:prompt`, proposée avec celles de la bibliothèque de prompts et les skills quand vous tapez « / » (marquée MCP), dans la fenêtre comme sur le téléphone. La conversation Code la déroule aussi (VS Code, dont le menu « / » la propose, page Code et téléphone). Ses arguments se donnent en `nom=valeur` (entre guillemets s'il y a des espaces) ; le reste du texte va au premier argument requis encore vide :

```
/notes:resume ton=sec Le texte à résumer…
```

À l'envoi, My_AI demande le prompt au serveur et envoie au modèle le texte qui revient. Un argument requis manquant est signalé, sans rien envoyer.

**Ressources** : fichiers, notes ou pages qu'un serveur met à disposition. Dans la fenêtre, le menu « + » du chat propose **Ressource MCP…** dès qu'un serveur connecté en a : la liste réunit les ressources de tous les serveurs, avec une recherche, et leurs modèles d'adresse (`note://{nom}`), dont vous remplissez les variables. La ressource choisie est lue sur son serveur et jointe au prochain message comme un fichier (texte en `.md` ou `.txt`, image ou PDF avec leur extension).

## 🧪 Comportements

- **Délai** : un appel sans réponse au bout de son `timeout` rend « [Erreur serveur MCP '…'] pas de réponse en 60 s » au modèle. Le lancement, lui, a 120 s (le premier `npx` ou `uvx` télécharge le serveur) ; une connexion par compte y ajoute 5 minutes, le temps de remplir la page.
- **Stop** : un appel en cours est abandonné dès que vous cliquez Stop.
- **Erreurs** : une erreur signalée par le serveur (`isError`) commence par « [Erreur serveur MCP '…'] » : la ligne d'outil de la fenêtre et la boucle d'outils la comptent comme un échec.
- **Résultats** : le texte est gardé, coupé au-delà de 24 000 caractères ; une image, un son ou un fichier sont enregistrés dans `outputs/mcp/` et le modèle reçoit leur chemin, cliquable dans la réponse. Envoyée telle quelle, une image de 400 × 300 faisait 480 700 caractères de base64, plus que tout le contexte du modèle.
- **Balises du modèle dans un résultat** (`im_start`, `im_end`, `think`…) : elles sont coupées et le résultat est cité ligne par ligne avec « | », avant la limite de 24 000 caractères ([détails](ARCHITECTURE.md#texte-lu-et-balises-de-contrôle)). Un faux message en simple prose n'est pas détecté.
- **Serveur arrêté en cours de route** : repéré par un ping toutes les 15 s, ou dès qu'un appel échoue. Ses outils ne sont plus proposés au modèle, le menu passe au rouge avec la cause, et il est relancé une fois s'il avait tenu au moins 30 s.
- **Sortie d'erreur** de chaque serveur local : `logs/mcp/<nom>.log`, vidé à chaque lancement ; ses dernières lignes s'affichent dans le menu en cas d'erreur.

## 🛠️ Dépendances

L'intégration MCP utilise le SDK officiel `mcp` pour Python, en **version 1.x à partir de la 1.30.0** (`mcp>=1.30.0,<2` dans `requirements.txt`) :
- la 1.30.0 corrige GHSA-rwrf-2pqf-9j8j (le client suivait les URL `$ref` choisies par le serveur pour valider les résultats d'outils) et trois autres avis de sécurité ;
- la 2.x, que `pip install mcp` installe par défaut depuis juillet 2026, change l'API : attributs en snake_case (`tool.input_schema`), `call_tool` qui lève une exception sur une erreur JSON-RPC. `core/mcp_client.py` lit le schéma d'un outil sous ses deux noms, ce qui suffit pour se connecter avec l'une ou l'autre version, mais la borne `<2` reste en place tant que le client n'est pas migré, comme le conseille le guide de migration du SDK. La 1.x reçoit encore les correctifs de sécurité.

Une installation qui a déjà la 2.x repasse en 1.x au lancement suivant (`utils/requirements_sync.py` réinstalle les lignes de `requirements.txt` non satisfaites).

Si le SDK n'est pas installé, My_AI continue de fonctionner avec ses outils intégrés, et le menu MCP l'indique.

```bash
pip install "mcp>=1.30.0,<2"
```

## ✋ Accord avant un outil

Un serveur MCP peut déclarer qu'un outil ne fait que lire (`readOnlyHint`) ou qu'il peut détruire (`destructiveHint`). Avant d'appeler un outil qui n'est pas déclaré en lecture seule, le chat attend votre accord : la fenêtre ouvre une demande avec le nom de l'outil, son serveur, le premier paragraphe de sa description (300 caractères au plus), les arguments de l'appel en JSON (les longues chaînes coupées), et un avertissement s'il peut supprimer ou écraser des données.

- **Autoriser** : cet appel seulement ;
- **Toujours autoriser** : cet outil ne demande plus rien (champ `allowed_tools` ; « retirer », dans le menu MCP, annule) ;
- **Refuser**, Échap ou la fermeture de la demande : le modèle reçoit « [Appel refusé par l'utilisateur] … », ne rappelle pas l'outil et dit que l'action n'a pas été faite.

Pour un message envoyé du téléphone, la même demande s'affiche sur le téléphone, en carte dans la conversation, et dans la fenêtre : la première réponse l'emporte. Sans réponse au bout de 5 minutes, sans fenêtre ni téléphone pour répondre, ou après Stop, c'est un refus.

Le champ `confirm` de chaque serveur règle ce comportement (menu MCP, Modifier, « Demander avant d'utiliser un outil ») :

| `confirm` | Accord demandé |
|---|---|
| `auto` (par défaut) | avant un outil qui n'est pas déclaré en lecture seule |
| `always` | avant chaque outil du serveur |
| `never` | jamais : à réserver aux serveurs de confiance, d'autant que le téléphone, par le Relay, a accès aux mêmes outils |

Les outils intégrés de My_AI ne passent pas par là ; `delete_local_file` a sa propre confirmation. `update_skill` (modifier un skill), `delete_skill` (supprimer un skill) et `run_skill_script` (lancer un script d'un skill) empruntent la même demande d'accord que les outils MCP, sous leur propre forme : « Modifier le skill « … » ? » (avec les lignes retirées et ajoutées), « Supprimer le skill « … » ? », « Lancer le script « … » ? » (avec le skill, les arguments et les fichiers du skill comparés à ceux que vous avez validés : leur code la première fois, ce qui a changé ensuite), sans « Toujours autoriser », dans la fenêtre et sur le téléphone.

## ⚠️ Confirmation de Suppression

Quand l'IA décide d'utiliser l'outil `delete_local_file` pour supprimer un fichier, une **fenêtre de confirmation modale** s'affiche dans l'interface graphique :

- **Icône ⚠️** et titre "Confirmation de suppression"
- **Chemin complet** du fichier affiché clairement
- **Bouton "Oui, supprimer"** (orange) et **"Non, annuler"** (sombre)
- La suppression est **bloquée** tant que l'utilisateur n'a pas cliqué sur un bouton
- Si l'utilisateur refuse, l'IA reçoit un message indiquant que la suppression a été annulée

## 🌟 Avantages

- **Autonomie** : L'IA décide elle-même quand et comment utiliser les outils.
- **Sécurité** : Confirmation utilisateur avant toute suppression de fichier et avant un outil MCP qui peut modifier quelque chose ; clés API et jetons hors de git.
- **Extensibilité** : un serveur MCP de plus se branche depuis le menu, sans code ni redémarrage.
- **Standardisation** : Utilisation d'un protocole ouvert adopté par l'industrie.

## 🧩 Note sur l'extension VS Code

Depuis la **v1.1.0** de l'extension VS Code, un client connecté depuis VS Code n'utilise **PAS** les MCP locaux décrits ci-dessus. À la place, le Relay aiguille la conversation vers un mode agentique dédié (`core/agentic_executor.py`) qui expose un **set d'outils distinct** (`read_file`, `write_file`, `edit_file`, `list_dir`, `glob`, `grep`, `run_command`, `get_active_editor`, `open_file`) dont l'**exécution est déléguée à l'extension** côté client. Exceptions, exécutées sur le PC : `search_memory`, qui lit la **mémoire de My_AI** (faits retenus, documents du panneau Mémoire), jamais le disque, et les outils des **skills** (`use_skill`, `create_skill`, `update_skill`, `delete_skill`, `run_skill_script` ; une modification, une suppression ou un script attend l'accord sur la carte de l'outil). Voir [SKILLS.md](SKILLS.md).

Cette séparation est intentionnelle : elle garantit que l'utilisateur de l'extension ne voit que son **workspace VS Code** et la mémoire de My_AI, et pas l'intégralité du PC hôte (auquel le GUI desktop et le mobile ont accès via les MCP). C'est aussi pour ça que les outils VS Code sont sandboxés au workspace par défaut, avec un modal d'approbation obligatoire pour toute sortie de ce périmètre. La mémoire y est cloisonnée par portée : voir [MEMORY.md](MEMORY.md#-dans-la-conversation-code-vs-code-page-code-téléphone).

Le mobile et le GUI desktop continuent d'utiliser les MCP locaux décrits dans cette page, sans changement.
