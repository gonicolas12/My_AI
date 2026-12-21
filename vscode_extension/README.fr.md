# My_AI Relay — Extension VS Code

[English](https://github.com/gonicolas12/My_AI/blob/main/vscode_extension/README.md) · **Français**

> Chat **agentique** avec votre **assistant [My_AI](https://github.com/gonicolas12/My_AI) auto-hébergé**
> depuis VS Code, via un tunnel chiffré bout-en-bout,
> sur le LLM local qui tourne sur votre propre machine.

L'extension est un client distant. Le LLM, l'historique et le traitement
des fichiers vivent sur le **PC qui héberge My_AI** ; l'extension exécute
les opérations sur le système de fichiers et le shell côté workspace,
limitées au workspace VS Code par défaut. Vous pouvez ainsi faire tourner
un gros LLM sur un desktop à la maison et l'utiliser depuis n'importe quel
laptop, n'importe où, et l'interface mobile existante continue de fonctionner
exactement comme avant.

---

## Points forts

- 🤖 **Mode agentique** — le modèle peut lire, modifier et créer des
  fichiers, lancer des commandes shell, et chercher dans le workspace via
  neuf outils intégrés, consulter la mémoire de My_AI (`search_memory`,
  exécuté sur le PC), et utiliser, créer, modifier ou supprimer les skills
  de My_AI (exécutés sur le PC aussi). Chaque réponse est **une seule bulle, dans
  l'ordre de narration** : son texte, puis les appels d'outils qu'elle
  fait (une ligne chacun, avec son état ; arguments et sortie au clic),
  puis le texte qui suit.
- 🛡️ **Sandbox du workspace** — tous les chemins sont résolus à partir du
  dossier workspace ouvert. Tout accès en dehors du workspace nécessite
  une approbation modale par chemin, jamais auto-approuvable.
- ✋ **Flux d'approbation** — les outils en lecture seule s'exécutent
  silencieusement ; `write_file`, `edit_file` et `run_command` demandent
  confirmation, avec des options pour autoriser une fois, autoriser le
  même fichier, ou autoriser l'outil pour le reste de la session.
- 🔁 **Une conversation, trois endroits** — le chat s'affiche aussi sur la
  page **Code** de My_AI sur le PC hôte et dans la vue **Code** de sa page
  mobile. Un message tapé là arrive ici et agit dans votre workspace, la
  réponse arrive en streaming partout, et une écriture ou une commande
  qu'elle demande s'approuve depuis n'importe lequel des trois. Le chat
  classique du téléphone n'apparaît jamais ici.
- 👁️ **Aperçu des fichiers** — les pièces jointes (avant et après l'envoi),
  les fichiers qu'une réponse cite ou nomme et ses blocs HTML ou SVG s'ouvrent
  dans un aperçu par-dessus le chat : le code et le Markdown du workspace sont
  lus ici (avec **Ouvrir dans l'éditeur**), les pages des PDF, Word, Excel et
  PowerPoint rendues par My_AI sur le PC hôte, et un CSV s'affiche en tableau.
  Clic droit sur un fichier cité : **Afficher dans l'Explorateur de fichiers**
  (**Afficher dans le Finder** sur macOS, **Ouvrir le dossier contenant** sur
  Linux) ; un dossier cité s'ouvre dans le gestionnaire de fichiers.
- ⏹️ **Stop et Effacer** — pendant la génération, d'où que vienne le
  message, le bouton d'envoi devient Stop : il arrête le modèle et les
  appels d'outils en attente, et le texte se fige aussitôt. **Effacer**
  commence une nouvelle conversation (dans VS Code, sur le PC et sur le
  téléphone) et arrête une réponse en cours.
- 🌍 **12 langues** — le chat, les notifications et les saisies parlent la
  langue choisie dans My_AI (français, anglais, espagnol, allemand,
  italien, portugais, néerlandais, russe, chinois, japonais, coréen,
  arabe, de droite à gauche), et la suivent quand elle change. Les titres
  des commandes et les réglages suivent la langue de VS Code.
- 🔐 **Chiffrement bout-en-bout** — AES-256-GCM par-dessus le tunnel
  public. Le serveur de tunnel (Cloudflare, localhost.run) ne voit que du
  ciphertext.
- 🔑 **Code d'accès** — à la connexion, l'extension demande le code à
  6 chiffres affiché sous le QR code, dans le panneau Relay de l'hôte. Il
  ne fait pas partie de la chaîne de connexion : une chaîne qui fuite ne
  suffit pas à se connecter. Cinq codes erronés verrouillent le Relay
  jusqu'à son redémarrage.
- 🌐 **Failover multi-tunnel** — cloudflared et localhost.run (plus serveo,
  s'il est activé) tournent en parallèle côté hôte ; l'extension choisit le
  premier joignable et bascule automatiquement si l'un tombe.
- 💾 **Connexion persistante** — les identifiants restent chiffrés dans le
  SecretStorage de VS Code. L'extension se reconnecte automatiquement
  quand le Relay hôte revient en ligne, et se déconnecte quand il
  s'arrête.
- 📎 **Mentions `@` & @codebase** — tapez `@` dans le chat pour attacher un
  **fichier** ou un **dossier** du workspace comme contexte **@codebase**
  persistant (indexé côté hôte, gardé disponible pour toutes les questions).
  Naviguez dans les dossiers, descendez via `@src/utils/`, ou retrouvez
  n'importe quel fichier en tapant son nom.
- 🧩 **Intégration espace de travail**
  - Attache automatique du fichier actif à chaque message (toggle).
  - « Envoyer la sélection à My_AI » (palette de commandes + menu
    contextuel de l'éditeur).
  - « Envoyer le fichier actif à My_AI ».
  - Boutons **Insérer au curseur** / **Copier** sur chaque bloc de code
    des réponses, en un clic.

## Prérequis

- **VS Code** ≥ 1.85.
- Un **PC hôte My_AI** où le Relay tourne (n'importe quelle machine
  capable de lancer My_AI). Le bouton Relay est en haut de la barre
  latérale du GUI, sous Code (en bas dans les versions précédentes de
  My_AI).
- Une **connexion Internet** des deux côtés (le tunnel chiffré passe par
  Cloudflare ou localhost.run).

## Démarrage rapide

### 1. Lancer le Relay sur le PC hôte

1. Lancez My_AI sur le PC qui fait tourner le modèle.
2. Cliquez sur **Relay** en haut de la barre latérale, sous **Code** (ou Ctrl+R).
3. Attendez qu'au moins un tunnel soit « actif » (statut vert).

### 2. Copier la chaîne de connexion

Dans le même panneau Relay, cliquez sur **Copier**, à côté du lien : la
chaîne de connexion est le lien du QR code, celui qu'ouvre le téléphone.
Tant qu'aucun tunnel ne répond, ce champ montre à la place l'adresse locale
du PC, que l'extension ne sait pas lire. La chaîne copiée ressemble à :

```
https://gonicolas12.github.io/My_AI/router.html#d=…
```

Elle contient la liste des tunnels publics, le token d'authentification
et la clé AES-256-GCM — le tout dans le fragment d'URL, donc rien ne
fuite vers le serveur de tunnel. **Traitez-la comme un mot de passe.**
Seule, elle ne suffit pourtant pas : l'extension demande aussi le code
d'accès affiché sous le QR code (étape 3).

### 3. Se connecter depuis VS Code

1. Installez l'extension **My_AI Relay**.
2. Ouvrez la vue **My_AI Relay** dans la barre d'activité (la petite icône
   d'assistant, par défaut à gauche). Au premier lancement, l'extension
   vous proposera de déplacer le chat dans la **barre latérale secondaire**
   (à droite) — acceptez et VS Code s'en
   souviendra.
3. Cliquez sur **Coller la chaîne de connexion…** (ou lancez la commande
   *My_AI Relay : Se connecter* depuis la palette de commandes) et
   collez la chaîne de l'étape 2.
4. Saisissez le **code d'accès** affiché sous le QR code, dans le panneau
   Relay de l'hôte (6 chiffres, nouveau à chaque démarrage du Relay).

Le chat est désormais actif. La même conversation est visible sur le GUI
hôte et sur tout mobile ayant scanné le QR code.

> **Astuce — déplacer le chat plus tard.** L'API d'extensions VS Code ne
> permet de contribuer des vues custom qu'à la barre d'activité ou au
> panneau ; la barre latérale secondaire est réservée aux déplacements
> manuels par l'utilisateur. Si vous avez raté la proposition initiale,
> lancez *My_AI Relay : Déplacer le chat vers la barre latérale
> secondaire* depuis la palette, ou faites clic droit sur l'icône My_AI
> Relay → « Déplacer vers » → « Barre latérale secondaire ».

## Mode agentique

À la connexion, l'extension s'identifie auprès du Relay comme client
VS Code. À partir de ce moment, chaque message passe par une boucle
agentique côté hôte : le LLM local peut émettre des appels d'outils,
l'extension les exécute dans votre workspace, et le résultat est renvoyé
au modèle jusqu'à ce qu'il produise une réponse finale.

### Outils disponibles

| Outil | Description |
| --- | --- |
| `read_file` | Lire un fichier du workspace (avec `offset` / `limit` pour les gros fichiers). |
| `write_file` | Créer ou écraser un fichier. Crée les dossiers parents automatiquement. ⚠ |
| `edit_file` | Remplacement par correspondance exacte dans un fichier existant (`replace_all` optionnel). ⚠ |
| `list_dir` | Lister le contenu d'un dossier du workspace. |
| `glob` | Trouver les fichiers correspondant à un glob (`**/*.ts`, `src/**/index.*`, …). |
| `grep` | Rechercher dans le contenu des fichiers via ripgrep, avec fallback JS si `rg` est absent. |
| `run_command` | Exécuter une commande shell dans le workspace. ⚠ |
| `get_active_editor` | Lire le fichier actuellement ouvert et la sélection utilisateur. |
| `open_file` | Ouvrir un fichier du workspace dans l'éditeur (et révéler une ligne optionnelle). |
| `search_memory` | Chercher dans la mémoire de My_AI (faits retenus, documents du panneau Mémoire). Exécuté sur le PC, pas par l'extension. |
| `use_skill` | Lire les instructions d'un skill (ou un de ses fichiers). Exécuté sur le PC. |
| `create_skill` | Créer un skill. Exécuté sur le PC. |
| `update_skill` | Modifier un skill ; la carte de l'outil montre ce qui change (lignes retirées et ajoutées, nom, description, fichiers). Exécuté sur le PC. ⚠ |
| `delete_skill` | Supprimer un skill. Exécuté sur le PC. ⚠ |
| `run_skill_script` | Lancer un script d'un skill (`scripts/…`), dans le dossier de travail du skill sur le PC, quand ses instructions le demandent. Exécuté sur le PC. ⚠ |

⚠ = demande l'approbation explicite de l'utilisateur (modal, ou boutons
dans la carte de l'outil pour un message tapé sur le PC ou le téléphone ;
pour `update_skill`, `delete_skill` et `run_skill_script`, boutons dans la
carte de l'outil, d'où que vienne le message, à chaque modification et à
chaque lancement d'un script ; pour un script, la carte montre les fichiers
du skill comparés à ceux que vous avez validés : leur code la première fois,
ce qui a changé ensuite).

**Skills** : les skills de My_AI (savoir-faire réutilisables au format
ouvert SKILL.md) marchent aussi dans cette vue. Le modèle
applique un skill de lui-même quand votre demande correspond à sa
description, quand vous le nommez, ou par `/nom-du-skill votre demande`.
Chaque suggestion du menu `/` dit d'où elle vient (Prompt, Skill ou MCP) ;
un skill du même nom qu'un de vos prompts y est `/skill:nom-du-skill`.
Demandez-lui d'en créer,
d'en modifier ou d'en supprimer un : il le fait sur le PC ; la vue montre
la ligne de l'outil, et la carte cliquable du skill ne paraît que dans
l'application desktop. Les outils des skills ne sont offerts que quand des
skills existent ou que votre message en parle. Voir docs/SKILLS.md du dépôt.

**Mémoire** : « retiens que… », tapé dans la vue, est enregistré par My_AI
pour le dossier ouvert (« retiens pour tous mes projets que… » : pour
tous), et une carte « Retenu » le montre. « Oublie que… » ou « retiens
plutôt que… » retire ou remplace un fait (une carte « Oublié »), et une
préférence durable donnée en passant (« j'utilise toujours black ») est
retenue d'elle-même. Ce qui est retenu pour le code revient dans chaque
conversation Code de ce dossier ; le reste de la mémoire, à la demande
(`search_memory`). Voir docs/MEMORY.md du dépôt.

### Sandbox & approbations

- **Limité au workspace par défaut.** Tous les chemins sont résolus à
  partir du premier dossier workspace. Un chemin qui sort du workspace
  déclenche un modal demandant une autorisation ponctuelle — il n'y a
  pas d'option « se souvenir » pour les accès hors workspace.
- **Outils en lecture seule** (`read_file`, `list_dir`, `glob`, `grep`,
  `get_active_editor`, `open_file`) : exécution silencieuse.
- **Outils modifiants** (`write_file`, `edit_file`, `run_command`) :
  modal d'approbation. La boîte de dialogue propose trois options en plus
  du refus :
  - *Autoriser une fois* — exception pour cet appel uniquement.
  - *Autoriser pour ce fichier* — auto-approuve les futurs appels du même
    outil sur le même chemin pour le reste de la session (indisponible
    pour `run_command`).
  - *Tout autoriser pour `<outil>` dans cette session* — auto-approuve
    l'outil partout jusqu'à la déconnexion.
- **Demandé là où vous êtes.** Pour un message tapé dans VS Code, le modal
  pose la question. Pour un message tapé sur la page **Code** de My_AI ou
  sur le téléphone, vous êtes peut-être loin de VS Code : les mêmes choix
  s'affichent en boutons sous l'appel de l'outil — dans ce chat, sur le
  PC et sur le téléphone — et la première réponse compte. D'ici là,
  l'outil attend sans délai d'expiration ; **Stop** l'annule.
- Les approbations sont réinitialisées à chaque reconnexion.

### Appels d'outils dans la réponse

Une réponse est une seule bulle : le texte de chaque passe du modèle et,
entre deux passes, les appels d'outils qu'il fait, regroupés, une ligne
chacun — *Lecture de src/app.py*, *Commande : npm test*… Leur icône dit
leur état :

- **Roue qui tourne** — en cours.
- **Cadenas** — en attente d'approbation (avec ses boutons pour un message
  tapé sur le PC ou le téléphone).
- **Icône de l'outil** — terminé.
- **Alerte rouge** — erreur.
- **Gris** — refusé ou arrêté.

Cliquez sur une ligne pour déplier ses arguments JSON et sa sortie
capturée (stdout/stderr pour les commandes shell, résultat d'une édition,
etc.). Le bas de la bulle dit si la réponse a été arrêtée ou a échoué,
avec son heure et sa durée. Les blocs de code montrent leur langage, avec
les boutons **Copier** et **Insérer** (au curseur de l'éditeur actif) dans
leur en-tête. La vue **Code** du téléphone dessine les réponses de la même
façon : les deux utilisent les mêmes fichiers (`turn.js`, `markdown.js`,
`thread.css`).

### Mémoire de conversation

La conversation vit sur l'hôte, partagée par VS Code, la page **Code** de
My_AI et le téléphone. Vous pouvez dire *« maintenant édite le fichier que
tu viens de lire »* et le modèle se souviendra des appels d'outils
précédents, même après une reconnexion ou un redémarrage de My_AI.
**Effacer** démarre une nouvelle conversation partout. Quand elle dépasse
la fenêtre de contexte du modèle, ses plus anciens échanges sont retirés.

## Fonctionnalités espace de travail

- **Attache automatique du fichier actif** — toggle dans le header du
  chat. Chaque message envoyé uploadera silencieusement le fichier
  actuellement actif dans l'éditeur. Pratique quand vous voulez que le
  modèle suive ce sur quoi vous travaillez.
- **Envoyer la sélection** — palette → *My_AI Relay : Envoyer la
  sélection à My_AI*, ou clic droit dans l'éditeur. Encadre la sélection
  avec le langage courant pour un rendu propre.
- **Envoyer le fichier actif** — palette → *My_AI Relay : Envoyer le
  fichier actif à My_AI*. Upload le fichier entier comme pièce jointe
  (PDF, DOCX, PowerPoint, code, image, etc.).
- **Insérer au curseur / Copier** — chaque bloc de code d'une réponse IA
  reçoit ces deux boutons au survol.
- **Mentions `@`** — tapez `@` dans la zone de saisie pour ouvrir un menu
  d'autocomplétion des fichiers et dossiers du workspace. **Choisir un dossier
  entre dedans** (sous-dossiers + fichiers) ; l'entrée **📎 attacher ce dossier**
  l'attache comme contexte **@codebase** persistant. **Choisir un fichier**
  indexe ce seul fichier dans le même contexte. Tapez `@src/utils/` pour
  descendre dans un chemin, ou un nom de fichier pour le retrouver n'importe où.
  L'indexation est incrémentale, respecte `.gitignore` et exclut les dossiers
  lourds (`node_modules`, …). Toutes les attaches d'un même projet VS Code
  partagent un seul contexte côté hôte.
- **Attacher un dossier en @codebase** — palette → *My_AI Relay : Attacher le
  dossier comme @codebase*, ou clic droit sur un dossier dans l'explorateur.
  *Ré-indexer le dossier @codebase* rafraîchit un dossier déjà attaché.

## Commandes

| Commande | Description |
| --- | --- |
| `My_AI Relay : Se connecter` | Coller une chaîne de connexion et démarrer une session. |
| `My_AI Relay : Se déconnecter` | Fermer la session courante (garde les identifiants). |
| `My_AI Relay : Oublier la connexion enregistrée` | Supprime les identifiants du SecretStorage. |
| `My_AI Relay : Envoyer la sélection à My_AI` | Envoie la sélection comme message. |
| `My_AI Relay : Envoyer le fichier actif à My_AI` | Upload et envoie le fichier courant. |
| `My_AI Relay : Attacher le dossier comme @codebase` | Indexe un dossier du workspace comme contexte RAG persistant. |
| `My_AI Relay : Ré-indexer le dossier @codebase` | Rafraîchit l'index d'un dossier attaché. |
| `My_AI Relay : Activer / désactiver l'attache automatique du fichier actif` | Bascule la fonctionnalité. |
| `My_AI Relay : Ouvrir le chat` | Affiche le panneau de chat. |
| `My_AI Relay : Déplacer le chat vers la barre latérale secondaire` | Ouvre le sélecteur « Déplacer la vue » de VS Code pré-positionné sur la vue chat. |

## Réglages

| Réglage | Défaut | Description |
| --- | --- | --- |
| `myaiRelay.openInSecondarySidebar` | `true` | Au premier lancement, propose de déplacer le chat dans la barre latérale secondaire. |
| `myaiRelay.healthCheckIntervalSeconds` | `10` | Intervalle de polling de la santé des tunnels (secondes). |
| `myaiRelay.autoReconnect` | `true` | Reconnecter automatiquement quand le Relay hôte redémarre. |
| `myaiRelay.requestTimeoutSeconds` | `15` | Timeout HTTP par requête. |

## Modèle de sécurité

- La chaîne de connexion contient la clé AES. Quiconque y a accès peut
  déchiffrer tous les messages de cette session Relay. **Ne la partagez
  pas.**
- **Code d'accès.** L'hôte ne sert qu'une session ouverte avec le code à
  6 chiffres affiché sous son QR code, que la chaîne de connexion ne
  contient pas. Le code voyage dans l'enveloppe AES-GCM. Après cinq codes
  erronés, le Relay n'en accepte plus aucun jusqu'à son redémarrage ; les
  sessions déjà ouvertes continuent de fonctionner. La session est
  enregistrée avec les identifiants : recharger VS Code ne redemande pas le
  code tant que le Relay tourne.
- Les identifiants sont persistés dans le
  [`SecretStorage`](https://code.visualstudio.com/api/references/vscode-api#SecretStorage)
  de VS Code — chiffrés par le keychain de l'OS, scopés par machine et
  utilisateur.
- Le serveur de tunnel (Cloudflare / localhost.run) ne voit que du
  ciphertext, et le nom des tunnels ne révèle pas l'adresse IP de votre PC
  hôte. serveo, désactivé par défaut, met l'adresse IP publique de votre
  réseau dans le nom de ses tunnels.
- Arrêter le Relay sur le PC hôte invalide la clé de chiffrement et les
  tunnels. L'extension le détecte sous ~30 s et passe en « hors ligne ».
- **Isolation du workspace.** Le mode agentique exécute ses outils de
  workspace côté client à l'intérieur de l'extension VS Code ; seuls la
  mémoire de My_AI (`search_memory`) et les outils des skills s'exécutent
  sur le PC, sans jamais toucher au disque hors des données de My_AI. L'accès complet au PC
  hôte (les MCP locaux utilisés par l'interface desktop GUI et l'UI
  mobile) **n'est pas** atteignable depuis le chat VS Code. Le modèle ne
  peut toucher qu'aux fichiers accessibles via les outils workspace,
  eux-mêmes bornés à la racine du workspace et protégés par le flux
  d'approbation.

## Dépannage

- **« Aucun tunnel joignable »** — le PC hôte est hors ligne, le Relay a
  été arrêté, ou votre réseau local bloque tous les providers. Essayez de
  relancer le Relay.
- **« Échec du déchiffrement E2EE »** — la chaîne de connexion vient
  d'une session Relay précédente (la clé AES est régénérée à chaque
  démarrage du Relay). Copiez une nouvelle chaîne et reconnectez-vous.
- **« Trop de codes d'accès erronés »** — cinq codes erronés ont verrouillé
  le Relay. Redémarrez-le sur le PC hôte, copiez la nouvelle chaîne de
  connexion et saisissez le nouveau code. Si vous n'avez pas tapé ces
  codes, quelqu'un d'autre a votre chaîne de connexion ou le lien du QR
  code : le redémarrage les rend inutilisables.
- **« Code d'accès requis »** — la connexion enregistrée n'a pas de session
  de code d'accès (enregistrée par une version antérieure à la 1.5.0).
  Cliquez sur **Nouvelle connexion**, collez la chaîne de connexion et
  saisissez le code.
- **Health check trop sensible** — augmentez
  `myaiRelay.healthCheckIntervalSeconds` si votre lien est instable.

## Développement

La construction demande Node.js 22 ou plus récent (exigé par `@vscode/vsce`
4.1). Prenez au moins la 22.24.0, la 24.24.0 ou la 26.15.1 : les deux
premières sont les versions de sécurité du 09/12/2026, et la 26.15.1
(17/12/2026) corrige une faille critique de `JSON.parse` propre à Node 26.

```bash
cd vscode_extension
npm install
npm run watch       # esbuild en mode watch
# Appuyez sur F5 dans VS Code pour lancer un host d'extension
```

Packager un VSIX :

```bash
npm run package
```

## Licence

[MIT](./LICENSE) © gonicolas12
