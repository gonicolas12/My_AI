# 🧩 Skills

Les **skills** sont des **savoir-faire réutilisables** que My_AI suit quand une demande y correspond : « rédiger un mail professionnel », « relire du code selon nos règles », « préparer un compte rendu de réunion »… Un skill a un **nom**, une **description** qui dit quand s'en servir, des **instructions** en Markdown, et parfois d'autres fichiers (références, modèles, scripts).

C'est le format ouvert **SKILL.md** des Agent Skills ([agentskills.io](https://agentskills.io)) : un skill écrit à ce format s'importe dans My_AI, d'où qu'il vienne, et un skill de My_AI s'exporte tel quel. **100 % local** : vos skills restent sur votre machine.

---

## 📍 Où les trouver

- **Panneau Skills** : dernier bouton en bas de la barre latérale (icône de pièce de puzzle), ou la palette **Ctrl+K** › « Skills ». On y crée, modifie, active, désactive, supprime, importe et exporte ses skills.
- **Menu `/`** : tapez **`/`** en tout début de message (fenêtre, téléphone, extension VS Code). Les skills activés y figurent à côté des prompts, et chaque suggestion porte un badge qui dit d'où elle vient : **Prompt**, **Skill** ou **MCP**.
- **Cartes sous les réponses** (fenêtre desktop) : un skill que My_AI vient de créer ou de modifier a sa carte sous la réponse, dans le chat comme sur la page Code. Un clic ouvre le panneau Skills sur lui.

---

## ✨ Le principe : un savoir-faire que My_AI applique

```
data/skills/redaction-mail-pro/
├── SKILL.md            ← en-tête YAML (name, description) + instructions
├── modeles/relance.md  ← fichiers facultatifs, lus à la demande
└── scripts/signature.py
```

```markdown
---
name: redaction-mail-pro
description: Rédige des e-mails professionnels clairs. À utiliser quand l'utilisateur
  demande d'écrire, de reformuler ou de relire un mail.
---

# Rédaction d'un mail professionnel

- Un objet court et précis
- Salue la personne par son nom
- Une idée par paragraphe, la demande en premier
- Termine par une formule de politesse
```

My_AI ne garde que le **nom et la description** des skills activés en tête de chaque échange. Il ne lit les **instructions** que quand il en a besoin (la « divulgation progressive »). Un skill s'applique de trois façons :

| Comment | Ce qui se passe |
|---|---|
| **Automatiquement** | Votre demande correspond à la description d'un skill (« écris un mail à mon responsable… ») : My_AI lit ses instructions (outil `use_skill`), puis les suit. |
| **En le nommant** | « Avec le skill `redaction-mail-pro`, écris à Paul » : ses instructions sont données à My_AI avec votre message, sans qu'il ait à les demander. Un nom d'un seul mot (`pdf`) se nomme avec le mot « skill » : « utilise le skill pdf ». |
| **Par `/`** | `/redaction-mail-pro Écris à Paul pour décaler la réunion` : le message envoyé au modèle devient les instructions du skill suivies de votre demande. La bulle garde ce que vous avez tapé. |

> Avec un petit modèle local, `/nom` et le nom du skill dans le message sont les moyens les plus sûrs de le faire suivre : ils ne dépendent pas de ce que le modèle décide.
>
> Mesuré avec le modèle par défaut (my_ai, 4B), quatre skills dans la bibliothèque, dont un à la description trop large exprès (« à utiliser quand l'utilisateur parle d'un PDF ») : les demandes **voisines** d'un skill, qui ne doivent en lire aucun (la différence entre CC et CCI dans un mail, une boîte Gmail dans Outlook, écrire une fonction, créer un PDF, un lecteur de PDF, des créneaux de réunion…), n'en lisent aucun, 64 fois sur 64. Les demandes qui en appellent un le lisent un peu plus d'une fois sur deux : un mail presque toujours, une revue de code le plus souvent, un compte rendu une fois sur deux, et presque jamais une demande qui donne le chemin d'un fichier (« extrais les tableaux de C:/…/rapport.pdf ») : le modèle lit alors le fichier lui-même. Le risque est donc qu'il saute un skill, pas qu'il en lise un de trop : nommez-le, ou passez par `/nom`.

Les **fichiers** d'un skill (références, modèles, scripts) arrivent avec ses instructions : leur liste, et le texte des fichiers courts que les instructions citent. My_AI lit les autres à la demande (voir « Les fichiers d'un skill »). Il **lance les scripts** quand les instructions le demandent, **après votre accord**, à chaque fois (voir « Les scripts d'un skill »).

---

## 📦 Format SKILL.md

| Champ | Règle |
|---|---|
| `name` | 64 caractères au plus, minuscules, chiffres et tirets (ni au début, ni à la fin, jamais deux de suite). C'est aussi le nom du dossier. Les accents des lettres latines tombent (« Rédaction mail » → `redaction-mail`) ; les autres écritures restent (`メール作成`, `написание-писем`). |
| `description` | Obligatoire, 1 024 caractères au plus. Elle dit **ce que fait le skill et quand s'en servir** : c'est elle que My_AI lit pour choisir. |
| Instructions | Le Markdown après l'en-tête : étapes, règles, exemples, renvois aux fichiers du skill. |
| Autres champs | `license`, `metadata`, `allowed-tools`, `compatibility`… sont **gardés tels quels** (le panneau les montre) et repartent à l'export. |

Les fichiers d'un skill vont dans son dossier, sous-dossiers compris (`references/`, `scripts/`, `assets/`…).

---

## 📎 Les fichiers d'un skill

Un skill peut s'accompagner de fichiers : un catalogue `.csv`, des règles en Markdown, un modèle à remplir, une procédure en PDF ou en Word, un tableau Excel, un logo, des scripts.

**Les joindre**

- **À la main** : dans le formulaire d'un skill (nouveau ou modifié), section **Fichiers** : bouton **Joindre des fichiers**, ou glissez-les sur le formulaire (un dossier aussi, dans la fenêtre de l'appli : il garde son nom et ce qu'il contient). Chaque fichier se retire d'un clic (**✕**), et un fichier du même nom qu'un fichier du skill le remplace. Rien n'est écrit avant **Enregistrer**.
- **En parlant à My_AI** : joignez les fichiers au message qui crée ou modifie le skill. « Crée un skill fiche-produit qui rédige la fiche d'un produit à partir de ce catalogue » + `catalogue.csv` : le fichier va dans le skill, et ses instructions le citent. « Ajoute ce fichier au skill fiche-produit », « Retire le fichier logo.png du skill fiche-produit » marchent aussi. Un fichier joint à un message précédent de la conversation s'ajoute quand vous le nommez. Dans la conversation Code, les fichiers joints au message vont de même dans le skill.
- **Par import** : un skill importé (`.zip`, `.skill`, dossier) garde tous ses fichiers.

**Les consulter** : dans le volet d'un skill, un clic sur un fichier ouvre son **aperçu**, au-dessus du panneau (texte, Markdown rendu, tableau, PDF, document Office, image…), avec ses voisins à côté (‹ k/n ›).

**Ce que My_AI en fait**

- Avec les instructions, My_AI reçoit **la liste des fichiers**, chacun avec sa taille et ce qu'il peut en faire, et **le texte des fichiers courts** (8 000 caractères au plus chacun, 12 000 en tout) : ceux que les instructions citent d'abord.
- Un fichier **plus long**, il le lit avec `use_skill` : en entier ou **par parties** (`part`), ou seulement **les lignes qui contiennent ce qu'il cherche** (`query`), comme une référence dans un catalogue de milliers de lignes : l'en-tête d'un CSV vient avec. Sans préciser de fichier, il cherche dans tout le skill.
- **PDF, Word, Excel, PowerPoint** : il en lit le texte (un PDF scanné passe par l'OCR, une seule fois tant que le fichier ne change pas). Une image ne se lit pas comme du texte.
- **Scripts** : il les lance quand les instructions le demandent, avec votre accord à chaque fois ; l'accord montre leur code la première fois, puis ce qui a changé depuis (voir « Les scripts d'un skill »).
- Les chemins des fichiers sont **relatifs au skill** (`references/regles.md`) : My_AI les cherchait d'abord sur le disque, à des chemins inventés. Une lecture de fichier (`read_local_file`) qui vise un fichier d'un skill en cours d'usage le trouve désormais dans le skill.
- Limites : celles d'un import (500 fichiers, 50 Mo en tout, 10 Mo par fichier). Un fichier nommé `SKILL.md` ne se joint pas : il ferait un second skill dans l'archive exportée ; importez-le comme skill.

---

## ⚙️ Les scripts d'un skill

Beaucoup de skills s'accompagnent de scripts que leurs instructions demandent de lancer : « `python scripts/controler.py fiche.json` ». My_AI les lance (outil `run_skill_script`), **avec votre accord à chaque lancement** :

- **L'accord** : une fenêtre montre le script, son skill, ses arguments et les fichiers du skill comparés à ceux que vous avez validés (voir « Empreintes »), avec **Refuser** et **Lancer** (pas de « toujours ») ; pour un message du téléphone, la même demande arrive sur le téléphone, et la première réponse compte. Dans la conversation Code, la carte de l'outil demande l'accord (**Autoriser une fois** / **Refuser**), dans la fenêtre, sur le téléphone et dans VS Code. Sans réponse au bout de 5 minutes, c'est un refus, et My_AI vous dit qu'il n'a rien lancé.
- **Attention** : un script tourne sur votre PC **avec vos droits**. Il peut lire, modifier ou supprimer vos fichiers, et accéder au réseau : acceptez seulement si vous faites confiance au skill (surtout s'il vient d'ailleurs).
- **Empreintes** : chaque fichier du skill (sauf `SKILL.md`) a son empreinte SHA-256. La première fois, l'accord montre le code des scripts ; accepté, My_AI retient les empreintes des fichiers tels que vous les avez vus. Ensuite, l'accord dit si rien n'a changé depuis (le code reste à un clic, replié), ou montre ce qui a changé, d'où que vienne le changement (nouvelle version importée, dossier synchronisé, modification à la main ou par un programme) : les lignes changées d'un script modifié, le code d'un script ajouté, les fichiers retirés. À la dixième demande, il n'y a donc rien à relire si rien n'a bougé, et seulement les lignes changées sinon. Un fichier qui change pendant que l'accord est affiché : rien ne tourne, ni l'ancienne version ni la nouvelle.
- **À l'import** : un skill qui apporte des scripts ouvre l'écran de ses fichiers, chacun avec son empreinte ; un clic ouvre un fichier, **Valider ces fichiers** retient leurs empreintes (**Plus tard** : l'accord du premier lancement le demandera). Le volet du skill, dans le panneau, dit où en est la validation et permet de valider à tout moment.
- **Où il tourne** : dans le dossier de travail du skill, `outputs/skills/<nom>/`. My_AI y copie les fichiers du skill (remis à jour avant chaque lancement) et les fichiers joints au message : les chemins des instructions (`scripts/x.py`, `references/y.csv`) y marchent, et le skill lui-même n'est jamais modifié. Ce que les scripts y écrivent reste là d'un lancement à l'autre (une extraction, puis son contrôle) ; dans le chat, les fichiers créés ou modifiés ont leur carte sous la réponse.
- **Avec quoi** : le Python de My_AI pour un `.py` (avec les bibliothèques installées dans My_AI), `node` pour un `.js`, bash pour un `.sh` (celui de Git sous Windows), PowerShell pour un `.ps1`, cmd pour un `.bat`. Un interpréteur absent : My_AI le dit, sans rien demander.
- **Ce que My_AI en reçoit** : la sortie et les erreurs du script (12 000 caractères au plus, le début et la fin d'une sortie trop longue), son code de sortie et les fichiers qu'il a créés ou modifiés. Une bibliothèque Python manquante est signalée telle quelle (« il manque le module… »), et My_AI n'invente aucun résultat.
- **Durée** : 5 minutes au plus ; **Arrêter** la réponse arrête aussi le script.

---

## 🖥️ Le panneau Skills

- **Nouveau skill** : nom (le nom enregistré s'affiche pendant la saisie), description, instructions en Markdown, fichiers (bouton **Joindre des fichiers**, ou glissés sur le formulaire). **Ctrl+Entrée** enregistre.
- **Un clic sur un skill** ouvre son volet, à droite : description, origine (créé ici, importé, créé dans le chat, créé dans la conversation Code), date, instructions rendues, fichiers, autres champs de l'en-tête. Pour un skill qui a des scripts, la section **Scripts** dit où en est leur validation (rien de validé, validés et inchangés, fichiers modifiés depuis), avec **Valider ces fichiers** ; chaque fichier montre le début de son empreinte (l'empreinte entière au survol), et son état s'il a changé. **Un clic sur un fichier** en ouvre l'aperçu, au-dessus du panneau. Le volet a ses boutons **Modifier**, **Exporter** et **Supprimer**.
- **L'interrupteur** d'une ligne active ou désactive le skill : désactivé, My_AI ne le voit plus et ne le propose plus dans `/`. Le skill reste, et vous pouvez toujours le nommer pour vous en servir.
- **Importer** : le dialogue du système, avec les fichiers `.md` (un SKILL.md), `.zip` et `.skill` (archives qui contiennent un ou plusieurs SKILL.md). Vous pouvez aussi **glisser** des fichiers, ou le dossier d'un skill, sur le panneau. Un skill dont le nom est déjà pris déclenche une question : **Remplacer** (le skill existant garde son identifiant et son état) ou **Garder les deux** (`nom-2`).
- **Exporter** un skill : **archive .zip** (son dossier entier, la forme habituelle d'un skill), **fichier .skill** (le même contenu) ou **SKILL.md seul**. **Tout exporter** : une archive .zip avec un dossier par skill, qui se réimporte d'un coup.
- Ce que le chat ou la conversation Code changent paraît aussitôt dans le panneau ouvert.

Un `.md` sans en-tête YAML s'importe aussi : son nom vient du premier titre (sinon du nom du fichier), sa description du premier paragraphe.

---

## 💬 Dans le chat (fenêtre et téléphone)

On peut tout faire en parlant à My_AI :

- **Créer** : « Crée un skill qui m'aide à rédiger des comptes rendus de réunion. » My_AI choisit un nom, écrit la description et les instructions (outil `create_skill`). Les fichiers joints au message vont dans le skill.
- **Utiliser** : automatiquement, en le nommant, ou par `/nom` (voir plus haut).
- **Modifier** : « Dans le skill revue-code, ajoute une règle : vérifier les noms de variables. » Nommé dans le message, le skill arrive avec ses instructions actuelles (outil `update_skill`). My_AI **ajoute** la règle à la fin, ou **remplace** le passage visé, sans réécrire le reste : sur un skill long, le modèle qui recopiait tout le texte en perdait la moitié. Un texte complet qui ferait perdre une bonne partie du skill est refusé, sauf si vous demandez de le réécrire en entier. Il ajoute aussi les fichiers joints au message, et retire ceux que vous nommez. **Avant d'écrire, My_AI vous montre ce qui change et attend votre accord** : les lignes retirées (en rouge, −) et ajoutées (en vert, +) avec deux lignes autour, le nom et la description avant/après s'ils changent, les fichiers ajoutés, remplacés ou retirés. Une consigne remplacée par une autre se voit donc avant d'être écrite. Une fenêtre dans l'appli, une carte sur le téléphone pour un message du téléphone : **Modifier** ou **Refuser**, sans « toujours » ; sans réponse au bout de 5 minutes, c'est un refus, et rien n'est écrit. **La version d'avant est gardée** : dans le panneau Skills, le volet du skill propose « Revenir à cette version », et la version qu'elle remplace est gardée à son tour (un second clic revient où vous étiez).
- **Supprimer** : « Supprime le skill pdf-outils. » My_AI **demande votre accord** avant (outil `delete_skill`) : une fenêtre dans l'appli et, pour un message du téléphone, une carte sur le téléphone. La première réponse compte ; sans réponse au bout de 5 minutes, c'est un refus.
- **Lancer un script** : quand les instructions d'un skill le demandent, My_AI lance le script, après votre accord (outil `run_skill_script`, voir « Les scripts d'un skill »).

**Carte du skill** : dans la fenêtre desktop, un skill créé ou modifié par la réponse a sa carte sous elle, comme un fichier généré. Un clic ouvre le panneau Skills sur lui. Un message envoyé du téléphone donne la même carte dans la fenêtre, puisque la conversation est la même. Le téléphone, lui, n'affiche que le texte de la réponse.

---

## 💻 Dans la conversation Code (VS Code, page Code, téléphone)

Les mêmes outils (`use_skill`, `create_skill`, `update_skill`, `delete_skill`, `run_skill_script`) existent dans la conversation Code. Ils s'exécutent **sur le PC**, comme `search_memory` : un skill est le même partout.

- **Page Code de la fenêtre** : la carte du skill créé ou modifié sous la réponse, cliquable.
- **VS Code et téléphone** : la ligne de l'outil (« Création du skill … »), sans carte : la réponse de My_AI suffit.
- **Modifier, supprimer, lancer un script** : la carte de l'outil demande l'accord (**Autoriser une fois** / **Refuser**) sur les trois surfaces, à chaque fois ; pour une modification, la carte montre ce qui change au-dessus des boutons, puis dans le détail de l'appel ; pour un script, les fichiers du skill comparés à ceux que vous avez validés (le code à lire, ou ce qui a changé) ; la première réponse compte. Le script tourne sur le PC, dans le dossier de travail du skill, pas dans le projet ouvert dans VS Code.
- `/nom` et un skill nommé dans le message marchent aussi, d'où que vienne le message.

---

## 🔀 Skills ou prompts ?

Les deux s'appellent par `/`, mais ce n'est pas la même chose :

| | Prompt | Skill |
|---|---|---|
| Ce que c'est | Un modèle de message, avec `{arguments}` | Un savoir-faire : instructions et description |
| Quand il sert | Seulement quand vous tapez sa commande | Aussi quand My_AI juge qu'une demande y correspond, ou quand vous le nommez |
| Fichiers | Non | Oui (références, modèles, scripts) |
| Format | Propre à My_AI | SKILL.md, format ouvert : s'importe et s'exporte |
| Géré par My_AI | Non | Oui : il les crée, les modifie et les supprime en discutant |

Un prompt et un skill du même nom, `mail` par exemple : taper `/mail` propose les deux, chacun avec son badge. `/mail` lance le prompt, `/skill:mail` le skill. `/skill:` liste tous les skills sous cette forme, et `/skill:nom` lance toujours le skill, qu'un prompt porte son nom ou non. Voir [PROMPT_LIBRARY.md](PROMPT_LIBRARY.md).

---

## 🧠 Skills ou mémoire ?

La [mémoire](MEMORY.md) garde ce que My_AI sait de vous (faits, préférences) ; un skill, une façon de faire. Les deux cohabitent, dans le chat comme dans la conversation Code :

- **« Retiens que… », « mémorise que… », « ajoute à ta mémoire… »** vont toujours à la mémoire, même quand l'information parle d'un skill ou pas de vous : « Retiens que le skill pdf-outils ne marche pas avec les PDF scannés » est retenu.
- **Une demande qui vise un skill va au skill** : « Oublie le skill pdf-outils » le supprime (avec votre accord), « Retiens dans le skill revue-code que les noms doivent être explicites » le modifie, « Mémorise ce skill : … » le crée. La mémoire les prenait pour elle : elle répondait « rien à oublier », et le skill restait. « Supprime de ta mémoire le skill pdf-outils » nomme la mémoire : c'est elle qui s'en charge. Aussi en anglais, espagnol, allemand, italien, portugais, néerlandais, russe et arabe (« Forget the pdf-outils skill », « Olvida el skill pdf-outils ») ; en chinois, en japonais et en coréen, où ce qui entoure le verbe est l'information elle-même, la demande reste à la mémoire.
- **Les deux dans un message** : « Oublie le skill pdf-outils et retiens que je préfère les PDF texte » retient la préférence, et My_AI s'occupe du skill.
- **Sans « retiens »** : un message qui parle d'un skill n'est pas lu par la mémoire. Ce que vous demandez au skill va dans le skill : « Crée un skill pour mes mails : toujours un objet court » ne devient pas une consigne pour toutes les réponses (le modèle en tirait « crée des objets d'emails courts », chaque fois), ni « Supprime le skill pdf-outils, je ne m'en sers plus » un fait « je ne m'en sers plus ». Pour garder autre chose du même message, dites-le : « Retiens que je suis infirmière de nuit, et crée un skill pour mes transmissions ».

---

## 🏗️ Sous le capot

```
core/skills.py        ── SkillLibrary (un exemplaire par processus : library())
   ├─ data/skills/<nom>/SKILL.md      # le dossier fait foi (gitignored)
   ├─ data/skills/.skills.json        # identifiant stable, activé, dates, origine
   ├─ create / update / set_enabled / delete
   ├─ add_files / add_paths / remove_files   # fichiers joints ou retirés (limites d'un import)
   ├─ read_file / Skill.find_file     # texte d'un fichier (documents extraits), chemin retrouvé
   ├─ script_approval / approve_scripts  # fichiers validés : data/skills/.approved/<identifiant>.json
   ├─ import_paths / import_drafts    # .md, .zip, .skill, dossiers ; conflits ask/replace/keep
   └─ export / export_all             # .zip, .skill, .md ; outputs/exports/skills/ sans dialogue
core/skill_tools.py   ── outils du modèle (chat : schémas Ollama ; Code : format <tool_use>)
   ├─ wants_skill_tools               # offerts si des skills existent ou si le message en parle
   ├─ prompt_block / named_block      # liste des skills activés, instructions d'un skill nommé
   ├─ files_block / search_text       # fichiers d'un skill pour le modèle, lignes cherchées
   ├─ expand_command                  # « /nom demande », « /skill:nom demande »
   ├─ commands                        # menu « / » : homonyme d'un prompt sous « skill:nom »
   ├─ wants_script_tool / tool_state  # run_skill_script offert si un skill activé a un script
   ├─ plan_update / change_preview    # modification calculée sans rien écrire, ce qu'elle change
   ├─ script_review_view              # revue des fichiers d'un skill avant un script (accord, panneau)
   └─ call_skill_tool / run_for_chat  # exécution, fichiers joints, accord avant une modification, une suppression ou un script
core/skill_scripts.py ── lancement des scripts (run_skill_script)
   ├─ interpreter / resolve           # Python de My_AI, node, bash, PowerShell, cmd ; vérifié avant l'accord
   ├─ review / approve                # empreintes SHA-256 comparées à celles validées ; ce qui a été montré, validé
   └─ run                             # outputs/skills/<nom>/ : copie vérifiée du skill, fichiers joints, délai, sortie
core/ai_engine.py      # outils enregistrés, filtrés par message, contexte du tour
core/chat_orchestrator.py  # après un skill lu seul, une réponse qui applique ses instructions
core/knowledge_base_manager.py  # asks_memory, names_a_skill : skills ou mémoire
core/chat_service.py   # « /nom », carte de la réponse (skill.saved), accord (confirm.request update_skill avec son aperçu, delete_skill, run_skill_script)
relay/code_hub.py      # outils sur le PC (_HubTools), section « Skills » du prompt, accord sur la carte
interfaces/desktop/skills.py, api_skills.py   # service et routes du panneau (/api/skills…, …/files)
interfaces/desktop/api_files.py               # aperçu d'un fichier de skill (dossier des skills permis)
frontend/src/features/panels/skills/          # panneau Skills, formulaire et ses fichiers
frontend/src/features/chat/SkillCard.tsx      # carte sous les réponses (chat, page Code)
frontend/src/features/chat/ConfirmDeleteDialog.tsx  # accords : modification, suppression d'un skill, lancement d'un script
frontend/src/features/chat/SkillChangeView.tsx     # ce que change une modification (boîte d'accord, carte Code)
frontend/src/features/chat/ScriptReviewView.tsx    # fichiers d'un skill avant un script (accord, carte Code, panneau, import)
```

- **Sans skill, rien ne change** : tant qu'aucun skill n'existe et que le message n'en parle pas, les outils offerts au modèle et son prompt sont ceux d'avant les skills, à l'octet près (cache d'Ollama, choix des outils). Dès qu'un skill existe, les quatre outils sont offerts à chaque message, toujours les mêmes : le début du prompt reste en cache. `run_skill_script`, le cinquième, seulement quand un skill activé a un script (`wants_script_tool`) : sans script, rien ne change non plus.
- **La liste des skills** (30 au plus, descriptions coupées à 300 caractères) va dans le contexte du tour du chat, entre l'historique et la question ; dans la conversation Code, dans une section « Skills » de son prompt système, refaite seulement quand les skills changent. Elle ne cite pas leurs fichiers : avec « (fichiers : catalogue.csv) », le vrai modèle cherchait le fichier sur le disque au lieu de lire le skill (lu d'abord 0 fois sur 3, contre 2 sur 3 sans).
- **Sélection automatique, mesurée** (premier tour du vrai chat, my_ai, quatre skills ; bancs dans `.claude/skills-voisines/` du dépôt local) : demandes voisines, aucun skill lu, 64 sur 64 ; demandes qui en appellent un, 49 sur 84 (mail 16 sur 19, revue de code 19 sur 23, compte rendu 11 sur 23, PDF dont la demande donne le chemin 3 sur 19 : `read_local_file` direct). Quand `use_skill` est appelé, c'est toujours le bon skill (111 appels). Essayé, pas gardé : une présélection par similarité (embeddings Granite, comme le routage MCP : bon skill des demandes qui en appellent un 0,58 à 0,75, meilleur skill des voisines 0,49 à 0,67, aucun seuil ne les sépare) ; une consigne qui dit de lire le skill d'abord, même pour une tâche faisable sans (30 sur 48 contre 27, du bruit ; voisines 24 sur 24 des deux côtés) ; les noms des skills en liste fermée (`enum`) dans `use_skill`, idée d'un lecteur (15 sur 24 contre 14, voisines 16 sur 16 des deux côtés ; les outils, en tête du prompt qu'Ollama garde en cache, changeraient à chaque skill ajouté, renommé ou désactivé). Gardé : un skill appelé comme un outil (« pdf-outils » au lieu de `use_skill`, 3 fois sur 144 essais) se lit avec `use_skill` (`AIEngine._skill_called_as_tool`, `_HubTools._skill_called_as_tool` dans la conversation Code), au lieu de revenir en « Unknown tool ».
- **Le premier skill créé, ou le dernier supprimé**, et le premier skill activé avec un script, ou le dernier, changent les outils offerts au chat : la fenêtre fait relire d'avance son prompt à Ollama (`prime_chat_prompt`, `tool_state`).
- **Taille** : un SKILL.md de 200 000 caractères au plus ; à l'import comme pour des fichiers joints, 500 fichiers et 50 Mo au plus (10 Mo par fichier). Le modèle reçoit au plus 24 000 caractères par lecture (la suite par `part`), 12 000 pour les instructions d'un skill nommé dans le message, et 12 000 de fichiers courts joints à ses instructions.
- **Fichiers pour le modèle** (`files_block`) : avec les instructions (`use_skill`, skill nommé), la liste des fichiers (60 au plus), et le texte de ceux qui tiennent (8 000 caractères chacun) : d'abord ceux que les instructions citent, dans leur ordre, puis les autres. Ni scripts, ni documents, ni images, ni binaires : listés avec ce que le modèle peut en faire. `use_skill` lit un fichier (`file`), par parties (`part`), ou ses lignes qui contiennent un texte (`query` : accents et casse ignorés ; à défaut, tous les mots, puis le plus de mots ; l'en-tête d'un CSV, les lignes voisines d'un autre texte). Sans `file`, `query` rend le skill entier, puis les lignes trouvées dans ses instructions et dans chacun de ses fichiers texte (les documents se cherchent un par un, leur texte s'extrait parfois par OCR) : le vrai modèle cherchait « REF-081 » dans le skill avant de l'avoir lu, ne recevait que les lignes des instructions (aucune), puis parcourait le disque. Avant, seule la liste suivait la lecture d'un skill, et rien un skill nommé : à « Rédige la fiche produit de la référence REF-081 », le vrai modèle cherchait les fichiers sur le disque avec `read_local_file` et `list_directory`, à des chemins inventés, et ne trouvait rien (0 réponse juste sur 3 ; nommé, 3 sur 3, mais en 2 à 4 minutes d'exploration). Sur les deux derniers passages, toutes justes : 10 sur 10 dans le chat (skill nommé ou non, 31 à 80 s), 4 sur 4 dans la conversation Code ; un skill créé en parlant, son catalogue joint au message, 3 sur 3.
- **Fichier inventé** : `use_skill` avec un fichier que le skill n'a pas (« REF-081.md » pour une fiche produit, demandé avant d'avoir lu le skill) rend ses instructions et ses fichiers, avec une note, plutôt qu'une erreur : le vrai modèle ne relisait pas le skill après l'erreur, et répondait sans ses règles.
- **`read_local_file`** sur un fichier d'un skill du tour (nommé dans le message, ou lu avec `use_skill`) : retrouvé dans le skill (`Skill.find_file` : chemin relatif, chemin complet, fin d'un chemin inventé, nom seul s'il est unique), avant le document joint qu'il rendait pour tout nom inconnu. Un fichier qui existe à ce chemin sur le disque est lu, lui.
- **Fichiers joints** : le service du chat déclare au moteur ceux du message et ceux de la conversation (`set_skill_attachments`), la conversation Code ceux du message ; `create_skill` et `update_skill` rangent ceux du message, ou ceux que le modèle nomme (`files`, un chemin relatif dit où), jamais d'autres fichiers du PC : un skill exporté les emporterait. Un document joint à la conversation vide les outils du tour (son texte est dans le prompt) : les outils skills restent pour un message qui crée, modifie ou nomme un skill, sans quoi « Crée un skill avec ce fichier » ne pouvait rien créer.
- **Modifier sans rien perdre** : `update_skill` prend `append` (ajouté à la fin des instructions, sans les lignes qui y sont déjà : le modèle y redonnait parfois tout le texte) et `old_text` / `new_text` (un passage). `instructions` remplace tout le texte : il est refusé s'il perd plus de 30 % des lignes du skill (et au moins 3), sauf avec `rewrite`. À « ajoute une règle » dans un skill de 33 lignes, le vrai modèle n'en renvoyait que 13 à 18, et annonçait la règle ajoutée.
- **Accord avec aperçu** : `update_skill` calcule d'abord la modification sans rien écrire (`plan_update` : nom normalisé, description, instructions, fichiers, mêmes refus qu'avant), puis son aperçu (`change_preview` : lignes `same` / `del` / `add` / `gap` par `difflib`, deux lignes de contexte, 80 lignes au plus et le nombre des autres). Il demande l'accord avec cet aperçu (`confirm.request` « update_skill », champ `preview` à part des arguments que la fenêtre raccourcit ; `_host_approval` avec `preview` sur la carte de la conversation Code), sans « toujours ». Refusé, le modèle reçoit `REFUSED_UPDATE` et répond tout de suite : après un refus (modification, suppression, script), l'orchestrateur ne lui offre plus d'outil. Avec la relance habituelle (« s'il reste une action, appelle un outil »), le vrai modèle (my_ai) continuait 2 refus sur 6 : une recherche web sur la façon de modifier le skill, deux nouvelles tentatives de modification. Sans outil après le refus : 6 sur 6 répondent tout de suite (en 22 à 31 s au lieu de 100 à 295 s), disent que vous avez refusé et demandent quoi changer. Accepté : 6 sur 6 (ajout d'une règle, remplacement d'une règle), skill modifié comme demandé et version d'avant gardée. Une demande qui ne change rien ne demande rien. Accepté, la modification est écrite seulement si le skill n'a pas changé entre-temps (panneau, autre conversation) ; sinon le modèle doit le relire.
- **Version gardée** : juste avant d'écrire, `SkillLibrary.keep_previous` copie le skill (SKILL.md et fichiers) dans `data/skills/.history/<identifiant>/`, avec `<identifiant>.json` (nom, date, `chat` ou `code`) : un dossier caché, que la liste ignore, une seule version par skill. `restore_previous` (route `POST /api/skills/{id}/restore`, bouton du volet) échange les deux dossiers par renommages : la version remplacée est gardée à son tour (`restore`), l'identifiant, l'état et la date de création restent. Supprimer le skill supprime sa version gardée.
- **Rien d'enregistré** : une demande qui change un skill (`asks_skill_change`) relance le modèle une fois s'il conclut sans avoir appelé `create_skill`, `update_skill` ou `delete_skill` : après avoir seulement lu le skill, il répondait parfois « l'ajout a bien été enregistré ».
- **Après un skill lu** : quand `use_skill` est le seul outil du tour, la dernière consigne demande d'écrire ce que la demande veut en suivant ses instructions. Les consignes habituelles (« résumer ce qui a été fait ») faisaient décrire le mail au lieu de l'écrire.
- **`/nom` et skill nommé** : « /nom demande » devient « Avec le skill nom : demande » : ses instructions viennent comme pour tout skill nommé, et la boucle d'outils ne fait pas son plan interne quand un skill est appliqué (`applies_skill`). Avec les instructions collées dans le message, le plan écrivait « Créer le fichier email_paul.txt », et le modèle mettait le mail dans un fichier ou un document au lieu de l'écrire (8 fois sur 8, puis 2 sur 3) ; nommé, il lit le skill et répond (12 sur 12).
- **Skill à créer ou à modifier** (`asks_skill_change`) : pas de plan interne non plus. Pour « Crée un skill… à partir de ce catalogue », il prévoyait « Écrire la fiche dans fiche-produit.txt » (2 fois sur 2), que le modèle recopiait dans les instructions du skill. La description demandée à `create_skill` finit par « À utiliser quand… » : sans elle, le vrai modèle ne pensait pas au skill qu'il venait de créer.
- **Scripts** (`core/skill_scripts.py`) : `run_skill_script` vérifie d'abord le script (fichier du skill, extension connue, interpréteur présent : sinon une erreur, sans rien demander), puis demande l'accord (`confirm.request` « run_skill_script » dans le chat ; `_host_approval` dans la conversation Code), sans « toujours ». Le script tourne dans `outputs/skills/<nom>/` (copie du skill sans SKILL.md, refaite pour ce qui a changé, plus les fichiers joints et les fichiers texte `files` du modèle), avec `PYTHONUTF8`, sans fenêtre de console, au plus 300 s, arrêté avec la réponse (`should_stop`) ; le modèle reçoit sa sortie et ses erreurs (12 000 caractères), son code de sortie et les fichiers créés ou modifiés, signalés au chat comme des documents produits (cartes, 8 au plus). Un lancement qui échoue commence par « ⚠️ » (appel en échec). Pas de bac à sable : l'accord demandé, avec le script, ses arguments et la revue des fichiers du skill, est la garde. Avec le vrai modèle (my_ai), sur un skill qui vérifie un numéro CAS par son script : accepté, le bon script avec les bons arguments et un verdict juste, 6 fois sur 6 (27 à 59 s) ; refusé, ni autre outil ni résultat inventé, 6 fois sur 6, et 5 fois il dit que vous avez refusé. Le message de refus lui demande de répondre sans autre outil : avant, il tentait d'écrire le résultat dans un fichier. Un skill à script dans la bibliothèque (`run_skill_script` offert à chaque message) ne change pas le premier outil des autres demandes (recherche web, fichier, mail, création, suppression : 15 sur 15, aucun tour vide) ; pour une modification, le modèle relit plus souvent le skill avant de l'enregistrer (3 premiers tours sur 3, contre 1 sur 3 sans script), et l'enregistre (3 sur 3).
- **Empreintes des scripts** (idée d'un lecteur : « à la dixième validation, personne ne relit un bash de 80 lignes ») : `skill_scripts.review` lit chaque fichier du skill sauf SKILL.md, son empreinte SHA-256 (sans cache sur la taille ou la date, qu'un programme peut remettre) et, pour un fichier texte, son texte (200 000 caractères au plus), puis les compare à la dernière validation (`SkillLibrary.script_approval`) : `new` (rien de validé), `approved` (rien n'a changé), `changed` (fichiers ajoutés, modifiés, retirés). La validation est gardée dans `data/skills/.approved/<identifiant>.json` (dossier caché, que la liste ignore) : les empreintes, et le texte des scripts tels que l'utilisateur les a lus, pour montrer ensuite leurs lignes changées ; elle suit un renommage (identifiant) et disparaît avec le skill. `script_review_view` en fait la revue montrée avec l'accord (`confirm.request` « run_skill_script », champ `review` ; `_host_approval` avec `review` sur la carte de la conversation Code) : chaque fichier avec son empreinte et son état, le code du script lancé et des scripts ajoutés (40 000 caractères chacun, et le nombre de lignes suivantes), tout le code des scripts quand rien n'est validé, les lignes changées d'un script modifié (`difflib` comme pour `update_skill`, 400 lignes au plus, une ligne coupée au-delà de 2 000 caractères, « … »), les fichiers retirés ; au-delà de 160 000 caractères pour toute la revue, un fichier est signalé (`unread` : il s'ouvre dans le panneau), jamais caché sans le dire. Accepté, c'est la revue montrée qui est validée (`approve` ; une validation dont rien n'a changé garde sa date), et `run` ne lance rien si la copie de travail n'est pas exactement ces fichiers-là (`skills.error.scriptsChanged`) ni sans validation (`skills.error.scriptsNotApproved`) : `_sync` compare les copies par leur contenu (une copie modifiée à taille et date égales est remise comme dans le skill) et n'écrit jamais au travers d'un lien. Le panneau valide par `POST /api/skills/{id}/scripts/approve` avec les empreintes qu'il a montrées, refusé si les fichiers ont changé depuis ; un import qui apporte des scripts non validés ouvre leur écran.
- **Conversation Code** : un `read_file` ou `open_file` que VS Code ne trouve pas dans le projet, sur un fichier d'un skill de la réponse (nommé dans le message, lu avec `use_skill`), se lit dans le skill (`_HubTools._skill_file`) ; un fichier du projet du même chemin reste celui du projet. Le vrai modèle ouvrait `assets/modele.md` d'un skill dans le projet, puis parcourait le projet et répondait sans rien.
- **Skills et mémoire** : `asks_memory` envoie au skill une demande de retenir ou d'oublier qui en vise un, et la mémoire ne lit pas sans demande un message qui parle d'un skill (`names_a_skill`, dans le chat comme dans la conversation Code). Voir « Skills ou mémoire ? ».
- Les messages d'erreur des outils sont rendus au modèle en français, comme ses autres consignes ; la fenêtre les montre dans votre langue.
- Couvert par `tests/test_skills.py`, `tests/test_skill_tools.py` et `tests/test_skill_scripts.py` (et, pour l'interface, `SkillsPanel.test.tsx`, `ConfirmSkillScriptDialog.test.tsx`, `CodeTurn.test.tsx`).

---

## ❓ FAQ

**Mes skills sont-ils envoyés quelque part ?**
Non. Ils vivent dans `data/skills/` (dossier **gitignored**). Le téléphone et VS Code passent par le PC, via le tunnel **chiffré** du Relay.

**Puis-je copier un skill à la main dans `data/skills/` ?**
Oui : un dossier qui contient un `SKILL.md` apparaît au prochain affichage du panneau. Son nom est celui du dossier.

**Un skill venu d'ailleurs marche-t-il tel quel ?**
Ses instructions et ses fichiers, oui : références, modèles, documents. À l'import, My_AI montre ses scripts, chacun avec son empreinte, pour que vous les lisiez et les validiez. Ses scripts tournent aussi, avec votre accord à chaque lancement, s'ils sont en Python (avec les bibliothèques installées dans My_AI), en JavaScript (node), en bash, en PowerShell ou en batch, et que l'interpréteur est sur le PC. Un script qui a besoin d'une bibliothèque absente, d'un service ou d'une base qu'il ne trouve pas échoue, et My_AI vous dit pourquoi.

**Où voir les fichiers d'un skill ?**
Dans son volet (panneau Skills) : un clic sur un fichier ouvre son aperçu. Le dossier lui-même est `data/skills/<nom>/`.

**My_AI peut-il supprimer ou modifier un skill sans me demander ?**
Non : chaque suppression et chaque modification demandées par le modèle attendent votre accord, dans la fenêtre, sur le téléphone ou sur la carte de la conversation Code. Pour une modification, vous voyez d'abord ce qui change. Sans personne pour répondre, rien n'est écrit.

**J'ai accepté une modification par erreur : comment revenir en arrière ?**
Dans le panneau Skills, ouvrez le skill : « Revenir à cette version » remet la version d'avant la dernière modification de My_AI, fichiers compris. La version remplacée est gardée à son tour : un second clic revient où vous étiez.

---

> Voir aussi : [PROMPT_LIBRARY.md](PROMPT_LIBRARY.md), [USAGE.md](USAGE.md), [MCP_INTEGRATION.md](MCP_INTEGRATION.md), [ARCHITECTURE.md](ARCHITECTURE.md).
