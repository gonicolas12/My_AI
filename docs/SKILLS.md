# 🧩 Skills

Les **skills** sont des **savoir-faire réutilisables** que My_AI suit quand une demande y correspond : « rédiger un mail professionnel », « relire du code selon nos règles », « préparer un compte rendu de réunion »… Un skill a un **nom**, une **description** qui dit quand s'en servir, des **instructions** en Markdown, et parfois d'autres fichiers (références, modèles, scripts).

C'est le format **SKILL.md** des Agent Skills, celui de **Claude**, de **ChatGPT** et de la norme ouverte [agentskills.io](https://agentskills.io) : un skill fait chez eux s'importe dans My_AI, et un skill de My_AI s'exporte chez eux. **100 % local** : vos skills restent sur votre machine.

---

## 📍 Où les trouver

- **Panneau Skills** : dernier bouton en bas de la barre latérale (icône de pièce de puzzle), ou la palette **Ctrl+K** › « Skills ». On y crée, modifie, active, désactive, supprime, importe et exporte ses skills.
- **Menu `/`** : tapez **`/`** en tout début de message (fenêtre, téléphone, extension VS Code). Les skills activés y figurent avec un badge « Skill » (🧩 sur le téléphone et dans VS Code), à côté des prompts.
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

My_AI ne garde que le **nom et la description** des skills activés en tête de chaque échange. Il ne lit les **instructions** que quand il en a besoin (la « divulgation progressive » de Claude). Un skill s'applique de trois façons :

| Comment | Ce qui se passe |
|---|---|
| **Automatiquement** | Votre demande correspond à la description d'un skill (« écris un mail à mon responsable… ») : My_AI lit ses instructions (outil `use_skill`), puis les suit. |
| **En le nommant** | « Avec le skill `redaction-mail-pro`, écris à Paul » : ses instructions sont données à My_AI avec votre message, sans qu'il ait à les demander. Un nom d'un seul mot (`pdf`) se nomme avec le mot « skill » : « utilise le skill pdf ». |
| **Par `/`** | `/redaction-mail-pro Écris à Paul pour décaler la réunion` : le message envoyé au modèle devient les instructions du skill suivies de votre demande. La bulle garde ce que vous avez tapé. |

> Avec un petit modèle local, `/nom` et le nom du skill dans le message sont les moyens les plus sûrs de le faire suivre : ils ne dépendent pas de ce que le modèle décide.

Les **fichiers** d'un skill (références, modèles, scripts) sont listés à My_AI quand il lit le skill. Il lit ceux que les instructions citent (`use_skill` avec un fichier). My_AI **n'exécute pas** les scripts d'un skill : il peut les lire, et vous les montrer.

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

## 🖥️ Le panneau Skills

- **Nouveau skill** : nom (le nom enregistré s'affiche pendant la saisie), description, instructions en Markdown. **Ctrl+Entrée** enregistre.
- **Un clic sur un skill** ouvre son volet, à droite : description, origine (créé ici, importé, créé dans le chat, créé dans la conversation Code), date, instructions rendues, fichiers, autres champs de l'en-tête. Le volet a ses boutons **Modifier**, **Exporter** et **Supprimer**.
- **L'interrupteur** d'une ligne active ou désactive le skill : désactivé, My_AI ne le voit plus et ne le propose plus dans `/`. Le skill reste, et vous pouvez toujours le nommer pour vous en servir.
- **Importer** : le dialogue du système, avec les fichiers `.md` (un SKILL.md), `.zip` et `.skill` (archives qui contiennent un ou plusieurs SKILL.md, comme celles de Claude). Vous pouvez aussi **glisser** des fichiers, ou le dossier d'un skill, sur le panneau. Un skill dont le nom est déjà pris déclenche une question : **Remplacer** (le skill existant garde son identifiant et son état) ou **Garder les deux** (`nom-2`).
- **Exporter** un skill : **archive .zip** (son dossier entier : le format que demandent Claude et ChatGPT), **fichier .skill** (le même contenu) ou **SKILL.md seul**. **Tout exporter** : une archive .zip avec un dossier par skill, qui se réimporte d'un coup.
- Ce que le chat ou la conversation Code changent paraît aussitôt dans le panneau ouvert.

Un `.md` sans en-tête YAML s'importe aussi : son nom vient du premier titre (sinon du nom du fichier), sa description du premier paragraphe.

---

## 💬 Dans le chat (fenêtre et téléphone)

On peut tout faire en parlant à My_AI :

- **Créer** : « Crée un skill qui m'aide à rédiger des comptes rendus de réunion. » My_AI choisit un nom, écrit la description et les instructions (outil `create_skill`).
- **Utiliser** : automatiquement, en le nommant, ou par `/nom` (voir plus haut).
- **Modifier** : « Dans le skill revue-code, ajoute une règle : vérifier les noms de variables. » Nommé dans le message, le skill arrive avec ses instructions actuelles (outil `update_skill`). My_AI **ajoute** la règle à la fin, ou **remplace** le passage visé, sans réécrire le reste : sur un skill long, le modèle qui recopiait tout le texte en perdait la moitié. Un texte complet qui ferait perdre une bonne partie du skill est refusé, sauf si vous demandez de le réécrire en entier.
- **Supprimer** : « Supprime le skill pdf-outils. » My_AI **demande votre accord** avant (outil `delete_skill`) : une fenêtre dans l'appli et, pour un message du téléphone, une carte sur le téléphone. La première réponse compte ; sans réponse au bout de 5 minutes, c'est un refus.

**Carte du skill** : dans la fenêtre desktop, un skill créé ou modifié par la réponse a sa carte sous elle, comme un fichier généré. Un clic ouvre le panneau Skills sur lui. Un message envoyé du téléphone donne la même carte dans la fenêtre, puisque la conversation est la même. Le téléphone, lui, n'affiche que le texte de la réponse.

---

## 💻 Dans la conversation Code (VS Code, page Code, téléphone)

Les mêmes outils (`use_skill`, `create_skill`, `update_skill`, `delete_skill`) existent dans la conversation Code. Ils s'exécutent **sur le PC**, comme `search_memory` : un skill est le même partout.

- **Page Code de la fenêtre** : la carte du skill créé ou modifié sous la réponse, cliquable.
- **VS Code et téléphone** : la ligne de l'outil (« Création du skill … »), sans carte : la réponse de My_AI suffit.
- **Supprimer** : la carte de l'outil demande l'accord (**Autoriser une fois** / **Refuser**) sur les trois surfaces ; la première réponse compte.
- `/nom` et un skill nommé dans le message marchent aussi, d'où que vienne le message.

---

## 🔀 Skills ou prompts ?

Les deux s'appellent par `/`, mais ce n'est pas la même chose :

| | Prompt | Skill |
|---|---|---|
| Ce que c'est | Un modèle de message, avec `{arguments}` | Un savoir-faire : instructions et description |
| Quand il sert | Seulement quand vous tapez sa commande | Aussi quand My_AI juge qu'une demande y correspond, ou quand vous le nommez |
| Fichiers | Non | Oui (références, modèles, scripts) |
| Format | Propre à My_AI | SKILL.md : s'échange avec Claude, ChatGPT… |
| Géré par My_AI | Non | Oui : il les crée, les modifie et les supprime en discutant |

Un prompt et un skill du même nom : `/nom` lance le prompt, et le skill n'est pas listé dans `/` (il reste utilisable en le nommant, ou automatiquement). Voir [PROMPT_LIBRARY.md](PROMPT_LIBRARY.md).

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
   ├─ import_paths / import_drafts    # .md, .zip, .skill, dossiers ; conflits ask/replace/keep
   └─ export / export_all             # .zip, .skill, .md ; outputs/exports/skills/ sans dialogue
core/skill_tools.py   ── outils du modèle (chat : schémas Ollama ; Code : format <tool_use>)
   ├─ wants_skill_tools               # offerts si des skills existent ou si le message en parle
   ├─ prompt_block / named_block      # liste des skills activés, instructions d'un skill nommé
   ├─ expand_command                  # « /nom demande »
   └─ call_skill_tool / run_for_chat  # exécution, accord avant une suppression, carte
core/ai_engine.py      # outils enregistrés, filtrés par message, contexte du tour
core/chat_orchestrator.py  # après un skill lu seul, une réponse qui applique ses instructions
core/knowledge_base_manager.py  # asks_memory, names_a_skill : skills ou mémoire
core/chat_service.py   # « /nom », carte de la réponse (skill.saved), accord (confirm.request delete_skill)
relay/code_hub.py      # outils sur le PC (_HubTools), section « Skills » du prompt, accord sur la carte
interfaces/desktop/skills.py, api_skills.py   # service et routes du panneau (/api/skills…)
frontend/src/features/panels/skills/          # panneau Skills
frontend/src/features/chat/SkillCard.tsx      # carte sous les réponses (chat, page Code)
```

- **Sans skill, rien ne change** : tant qu'aucun skill n'existe et que le message n'en parle pas, les outils offerts au modèle et son prompt sont ceux d'avant les skills, à l'octet près (cache d'Ollama, choix des outils). Dès qu'un skill existe, les quatre outils sont offerts à chaque message, toujours les mêmes : le début du prompt reste en cache.
- **La liste des skills** (30 au plus, descriptions coupées à 300 caractères) va dans le contexte du tour du chat, entre l'historique et la question ; dans la conversation Code, dans une section « Skills » de son prompt système, refaite seulement quand les skills changent.
- **Le premier skill créé, ou le dernier supprimé**, change les outils offerts au chat : la fenêtre fait relire d'avance son prompt à Ollama (`prime_chat_prompt`).
- **Taille** : un SKILL.md de 200 000 caractères au plus ; à l'import, 500 fichiers et 50 Mo au plus (10 Mo par fichier). Le modèle reçoit au plus 24 000 caractères par lecture, et 12 000 pour un skill nommé dans le message.
- **Modifier sans rien perdre** : `update_skill` prend `append` (ajouté à la fin des instructions, sans les lignes qui y sont déjà : le modèle y redonnait parfois tout le texte) et `old_text` / `new_text` (un passage). `instructions` remplace tout le texte : il est refusé s'il perd plus de 30 % des lignes du skill (et au moins 3), sauf avec `rewrite`. À « ajoute une règle » dans un skill de 33 lignes, le vrai modèle n'en renvoyait que 13 à 18, et annonçait la règle ajoutée.
- **Rien d'enregistré** : une demande qui change un skill (`asks_skill_change`) relance le modèle une fois s'il conclut sans avoir appelé `create_skill`, `update_skill` ou `delete_skill` : après avoir seulement lu le skill, il répondait parfois « l'ajout a bien été enregistré ».
- **Après un skill lu** : quand `use_skill` est le seul outil du tour, la dernière consigne demande d'écrire ce que la demande veut en suivant ses instructions. Les consignes habituelles (« résumer ce qui a été fait ») faisaient décrire le mail au lieu de l'écrire.
- **`/nom` et skill nommé** : « /nom demande » devient « Avec le skill nom : demande » : ses instructions viennent comme pour tout skill nommé, et la boucle d'outils ne fait pas son plan interne quand un skill est appliqué (`applies_skill`). Avec les instructions collées dans le message, le plan écrivait « Créer le fichier email_paul.txt », et le modèle mettait le mail dans un fichier ou un document au lieu de l'écrire (8 fois sur 8, puis 2 sur 3) ; nommé, il lit le skill et répond (12 sur 12).
- **Skills et mémoire** : `asks_memory` envoie au skill une demande de retenir ou d'oublier qui en vise un, et la mémoire ne lit pas sans demande un message qui parle d'un skill (`names_a_skill`, dans le chat comme dans la conversation Code). Voir « Skills ou mémoire ? ».
- Les messages d'erreur des outils sont rendus au modèle en français, comme ses autres consignes ; la fenêtre les montre dans votre langue.
- Couvert par `tests/test_skills.py` et `tests/test_skill_tools.py` (et, pour l'interface, `SkillsPanel.test.tsx`).

---

## ❓ FAQ

**Mes skills sont-ils envoyés quelque part ?**
Non. Ils vivent dans `data/skills/` (dossier **gitignored**). Le téléphone et VS Code passent par le PC, via le tunnel **chiffré** du Relay.

**Puis-je copier un skill à la main dans `data/skills/` ?**
Oui : un dossier qui contient un `SKILL.md` apparaît au prochain affichage du panneau. Son nom est celui du dossier.

**Un skill de Claude marche-t-il tel quel ?**
Ses instructions et ses fichiers, oui. My_AI n'exécute pas les scripts ; un skill qui en dépend se lit comme une procédure, que My_AI applique avec ses propres outils.

**My_AI peut-il supprimer un skill sans me demander ?**
Non : chaque suppression demandée par le modèle attend votre accord, dans la fenêtre, sur le téléphone ou sur la carte de la conversation Code. Sans personne pour répondre, rien n'est supprimé.

---

> Voir aussi : [PROMPT_LIBRARY.md](PROMPT_LIBRARY.md), [USAGE.md](USAGE.md), [MCP_INTEGRATION.md](MCP_INTEGRATION.md), [ARCHITECTURE.md](ARCHITECTURE.md).
