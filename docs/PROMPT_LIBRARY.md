# ⚡ Bibliothèque de prompts & Slash commands

My_AI intègre une **bibliothèque de prompts réutilisables**, accessibles via des **slash commands**. Vous tapez une **commande courte** (`/code un jeu de morpion`) et l'IA reçoit un **prompt d'ingénierie complet et détaillé**. La commande reste lisible dans le chat, mais le modèle, lui, travaille sur des instructions soignées. **100% local** — vos templates ne quittent jamais votre machine.

---

## 📍 Où la trouver

- **Autocomplétion** : tapez **`/`** en **tout début** d'une zone de saisie (chat principal, écran d'accueil, mobile, extension VS Code) → un menu déroulant liste les commandes disponibles, chacune avec un badge qui dit d'où elle vient : vos prompts (**Prompt**), les skills activés (**Skill**) et les prompts des serveurs MCP (**MCP**). Mêmes badges sur le téléphone et dans VS Code.
- **Gestion** : bouton **Prompts** en bas de la barre latérale → panneau de création/édition/suppression de vos templates.

> **Prompt ou skill ?** Un prompt réécrit votre message, seulement quand vous tapez sa commande. Un **skill** est un savoir-faire (format ouvert SKILL.md) que My_AI applique aussi de lui-même quand une demande y correspond ; il peut avoir des fichiers, et My_AI le crée ou le modifie en discutant. Un prompt et un skill du même nom : le menu propose les deux, `/nom` lance le prompt et `/skill:nom` le skill. Voir [SKILLS.md](SKILLS.md).

---

## ✨ Le principe : prompt engineering, pas du texte pré-rempli

Une slash command est un **wrapper de prompt engineering**. Elle a un `content` détaillé (le vrai prompt envoyé au modèle) qui contient un placeholder spécial **`{arguments}`** :

```
Vous tapez :   /code un jeu de morpion en Python
                      │
                      ▼  (expansion à l'envoi)
Le modèle reçoit :
   « Tu es un développeur logiciel expert. Écris un programme complet,
     fonctionnel et prêt à l'emploi pour répondre à la demande suivante :

     un jeu de morpion en Python

     Exigences :
     - Choisis le langage le plus adapté si rien n'est précisé…
     - Code clair, idiomatique et commenté.
     - Gère les cas limites et les erreurs éventuelles.
     - Termine par un court mode d'emploi. »
```

La **bulle de chat** continue d'afficher la commande courte (`/code un jeu de morpion en Python`) ; seule la requête envoyée au LLM est étendue. Une commande courte produit donc un prompt bien construit.

> Si le `content` d'un template ne contient **pas** `{arguments}`, le texte saisi après la commande est simplement **ajouté à la suite** du contenu.

---

## 📋 Commandes par défaut

Seedées au **premier lancement** (vous pouvez les éditer ou les supprimer ensuite) :

| Commande | Rôle |
|---|---|
| `/code` | Génère un programme complet, commenté et prêt à l'emploi |
| `/résume` | Résumé fidèle + points clés du texte ou du sujet fourni |
| `/traduis` | Traduit le texte (langue cible indiquée, sinon la langue de l'interface) |
| `/explique` | Explication simple et pédagogique, avec analogie et exemple |
| `/corrige` | Corrige orthographe/grammaire/ponctuation sans changer le sens |
| `/reformule` | Reformule pour plus de clarté + variante plus concise |

Dans une autre langue de l'interface (⚙️ Réglages → Langue), ces commandes et leurs prompts sont traduits : `/summarize`, `/translate`, `/explain`… en anglais, `/resume`, `/traduce`, `/explica`… en espagnol. Les noms français restent acceptés, et un prompt personnalisé garde sa commande quelle que soit la langue.

---

## 🖥️ Utilisation (fenêtre desktop)

1. Dans la zone de saisie, tapez **`/`** : le menu d'autocomplétion s'ouvre.
2. Naviguez au **clavier** (↑/↓), validez avec **Entrée** ou **Tab** (ou cliquez). La saisie devient `/commande `.
3. Tapez votre texte après la commande, puis envoyez normalement.

Le panneau **Prompts** (bouton en bas de la barre latérale) propose un **CRUD complet** : créer une commande, lui donner un titre/une description, écrire son `content` (avec `{arguments}` où vous voulez injecter le texte de l'utilisateur), et supprimer. Une commande créée apparaît aussitôt dans l'autocomplétion.

---

## 📱 Mobile (Relay) & 🧩 Extension VS Code

Le même système est disponible partout, via le canal **chiffré de bout en bout** :

- **Mobile** — l'autocomplétion `/` fonctionne dans le chat mobile ; les templates sont récupérés via l'endpoint **`GET /api/prompts`** (E2EE), et l'**expansion** est faite côté hôte à l'envoi.
- **VS Code** — l'extension propose l'autocomplétion `/` ; à l'envoi, le PC déroule la commande dans la conversation Code comme dans le chat : la bibliothèque d'abord, puis les skills, puis les prompts des serveurs MCP (la bulle garde la commande courte). Une commande tapée sur la page Code ou dans la vue Code du téléphone est déroulée de même. Jusqu'ici, la conversation Code ne déroulait que les skills : le modèle recevait « /relance Paul » tel quel. Voir [`vscode_extension/CHANGELOG.md`](../vscode_extension/CHANGELOG.md) (1.3.0 → 1.3.1).

---

## 🏗️ Sous le capot

```
core/prompt_library.py  ── PromptLibrary
   ├─ data/prompt_templates.json     # persistance (écriture atomique, gitignored)
   ├─ _DEFAULT_TEMPLATES             # 6 commandes seedées au 1er lancement
   ├─ expand("/cmd args") → str|None # repère la commande, injecte {arguments}
   ├─ render(tpl, args) → str        # substitution {arguments} (ou ajout en suffixe)
   ├─ find_by_command / search       # lookup + autocomplétion
   └─ _sync_builtins()               # migre le contenu des commandes builtin

frontend/src/features/chat/SlashMenu.tsx   # autocomplétion « / » de la fenêtre
frontend/src/features/panels/prompts/      # panneau « Prompts »
interfaces/desktop/prompts.py              # service du panneau (routes : api_prompts.py)
core/chat_service.py                       # expansion à l'envoi (la bulle garde la commande)
relay/code_hub.py                          # même expansion dans la conversation Code
relay/relay_server.py   ── GET /api/prompts  # mobile + VS Code (E2EE)
```

- **`expand()`** renvoie `None` si le texte n'est pas une slash command connue → l'appelant envoie le texte tel quel (aucune interférence avec un message normal qui commencerait par `/`).
- **`_sync_builtins()`** met à jour le contenu des commandes **builtin** vers la dernière version du code (migration de format), **sans toucher** à vos templates personnalisés ni aux commandes que vous avez supprimées ou éditées.
- Couvert par `tests/test_prompt_library.py`.

---

## ❓ FAQ

**Mes templates sont-ils synchronisés / envoyés quelque part ?**
Non. Ils vivent dans `data/prompt_templates.json` sur votre machine (fichier **gitignored**). Le mobile et VS Code les lisent via le tunnel **chiffré** du Relay.

**Puis-je créer mes propres commandes ?**
Oui, dans le panneau **Prompts**. Donnez une commande `/maCommande`, écrivez le `content` avec `{arguments}`, et elle apparaîtra dans l'autocomplétion partout.

**Une commande supprimée revient-elle après une mise à jour ?**
Non. La migration interne (`_sync_builtins`) ne ré-insère jamais une commande builtin que vous avez supprimée, et ne modifie pas vos templates personnalisés.

---

> Voir aussi : [SKILLS.md](SKILLS.md), [USAGE.md](USAGE.md), [CODEBASE.md](CODEBASE.md), [CHANGELOG.md](CHANGELOG.md).
