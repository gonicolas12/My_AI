# ❓ FAQ - My Personal AI

## 🤖 Questions Générales

### Mon IA est-elle vraiment 100% locale ?
Oui ! Absolument aucune donnée n'est envoyée à l'extérieur. Votre IA fonctionne entièrement sur votre machine sans connexion internet après installation. Vos conversations, documents et code restent complètement privés.

### My_AI existe-t-il dans une autre langue que le français ?
Oui, en 12 langues : français, anglais, espagnol, allemand, italien, portugais (Brésil), néerlandais, russe, chinois (simplifié), japonais, coréen et arabe. Choisissez-la dans ⚙️ **Réglages → Langue**, la palette **Ctrl+K** (« Changer de langue ») ou l'assistant de premier lancement, qui part de la langue de Windows. La fenêtre et la page mobile du Relay changent tout de suite, sans redémarrage ; l'arabe s'affiche de droite à gauche. Exports et documents générés suivent aussi : voir [USAGE.md](USAGE.md), section « Langue de l'interface et des réponses ».

### Comment voir et supprimer ce que l'IA sait de moi ?
Cliquez sur **Mémoire** en bas de la barre latérale (ou palette Ctrl+K). Vous y trouvez **tout** ce que l'IA a mémorisé, réparti en 3 onglets : **Faits** (base SQLite), **Documents** et **Conversations** (mémoire vectorielle ChromaDB). Vous pouvez **chercher, filtrer, éditer en ligne et supprimer** chaque entrée — ce sont de **vraies** suppressions locales (rien n'est simulé). Pour une entrée de conversation, cochez « supprimer aussi le message d'origine » pour que la suppression soit **définitive**. Détails : [MEMORY.md](MEMORY.md).

### Comment retrouver un ancien échange dans toutes mes conversations ?
Barre latérale (**Ctrl+B**) → **Recherche globale**. La recherche est **sémantique** et porte sur **toutes** vos sessions à la fois (pas seulement la conversation ouverte). Un clic sur un résultat **ouvre la conversation source et surligne le passage**. Détails : [CONVERSATION_SEARCH.md](CONVERSATION_SEARCH.md).

### Comment utiliser des prompts réutilisables (slash commands) ?
Tapez **`/`** en début de saisie : un menu propose des commandes (`/code`, `/résume`, `/traduis`…). Vous tapez une **commande courte** (ex. `/code un jeu de morpion`) et l'IA reçoit un **prompt détaillé** — la bulle garde la commande courte. Gérez votre bibliothèque via le bouton **Prompts** en bas de la barre latérale. Ça marche aussi sur mobile et dans VS Code. Détails : [PROMPT_LIBRARY.md](PROMPT_LIBRARY.md).

### Qu'est-ce qu'un skill, et en quoi est-ce différent d'un prompt ?
Un **skill** est un savoir-faire réutilisable au format **SKILL.md** (celui de Claude et ChatGPT) : un nom, une description qui dit quand s'en servir, des instructions, et parfois des fichiers. Un prompt réécrit votre message quand vous tapez sa commande ; un skill, My_AI l'applique de lui-même quand votre demande correspond à sa description, quand vous le nommez, ou par `/nom-du-skill` (badge « Skill » dans le menu `/`). Panneau **Skills** (dernier bouton en bas de la barre latérale) : créer, modifier, activer, supprimer, importer (`.md`, `.zip`, `.skill`) et exporter. Vous pouvez aussi demander à My_AI, dans le chat ou la conversation Code, de créer, modifier ou supprimer un skill (il demande votre accord avant de supprimer). Détails : [SKILLS.md](SKILLS.md).

### Comment donner tout un dossier de code (ou de docs) à l'IA ?
Barre latérale (**Ctrl+B**) → section **Dossiers du projet** → **Attacher un dossier** (ou menu **« + » → Dossier (codebase)**). L'IA garde ce dossier en contexte pour **toutes** les questions du workspace (RAG persistant). L'indexation est **incrémentale et 100% locale**, respecte votre `.gitignore` et ignore `node_modules`/`.git`/`.venv`… Dans **VS Code**, tapez **`@`** pour attacher fichiers/dossiers. Détails : [CODEBASE.md](CODEBASE.md).

### Ai-je besoin d'Ollama, OpenAI ou autres services ?
**Ollama est optionnel mais recommandé !**

| Configuration | Qualité des réponses | Installation |
|---------------|---------------------|--------------|
| **Avec Ollama** | LLM complet - conversations naturelles | Télécharger depuis ollama.com |
| **Sans Ollama** | Mode patterns/règles - fonctionnel mais basique | Rien à installer |

L'IA fonctionne dans les deux cas, mais Ollama offre des réponses beaucoup plus intelligentes et naturelles. **Aucun compte OpenAI ou service cloud n'est requis.**

### Comment changer de modèle Ollama ?

**Le plus simple : le panneau Réglages** (en bas de la barre latérale, ou Ctrl+virgule) → section *Modèles Ollama* → choisir ou télécharger un modèle → **Appliquer** : le modèle custom `my_ai` est régénéré automatiquement (system prompt préservé), sans toucher au moindre fichier.

Manuellement, trois étapes, dans l'ordre :

**Étape 1 — `config.yaml`** (pilote tout le code Python) :
```yaml
llm:
  local:
    default_model: "qwen3.5:2b"  # ← nouvelle valeur
```

**Étape 2 — `Modelfile`** (doit correspondre à `config.yaml`) :
```
FROM qwen3.5:2b   # ← même valeur
```

**Étape 3 — Terminal** :
```bash
ollama pull qwen3.5:2b
```

Puis relancez My_AI : le `Modelfile` ayant changé, `my_ai` est recréé automatiquement au lancement.

> ⚠️ `config.yaml` et `Modelfile` doivent toujours avoir la **même valeur**. `config.yaml` contrôle le code Python, `Modelfile` contrôle la construction du modèle custom `my_ai` dans Ollama.

### J'ai modifié le Modelfile : dois-je recréer `my_ai` ?
Non. À chaque lancement, My_AI compare le `Modelfile` à celui dont `my_ai` a été créé et le recrée s'il a changé, que la modification vienne de vous, d'un `git pull` ou du panneau ⚙️ Réglages. `create_custom_model.bat` ne sert plus qu'à recréer le modèle sans relancer l'application.

### Comment installer Ollama ?
1. Téléchargez depuis **https://ollama.com/download**
2. Installez le modèle : `ollama pull qwen3.5:4b`
3. Créez le modèle personnalisé : `.\create_custom_model.bat`

L'application détecte automatiquement Ollama au démarrage.

### Quel modèle Ollama choisir selon mon matériel ?

L'**assistant de configuration** (premier lancement) et le panneau ⚙️ Réglages recommandent automatiquement, en **privilégiant la fluidité** :

**Avec un GPU dédié** (le modèle tourne en VRAM → rapide) :

| VRAM | Modèle |
|------|--------|
| 4–6 Go | qwen3.5:2b |
| 6–10 Go | qwen3.5:4b |
| ≥ 10 Go | qwen3.5:9b |

**Sans GPU dédié** (inférence CPU — la **vitesse du CPU** est le facteur limitant, pas la RAM) :

| CPU | Modèle |
|-----|--------|
| PC bureautique (< 8 cœurs) | qwen3.5:2b |
| Desktop costaud (≥ 8 cœurs **et** ≥ 16 Go RAM) | qwen3.5:4b |

> ⚠️ En CPU, on évite les gros modèles (9b/27b) : ils « rentrent » en RAM mais génèrent **trop lentement** pour un usage agréable. Un gros modèle n'a d'intérêt qu'avec un GPU disposant d'assez de VRAM.

### Le modèle tourne-t-il sur ma carte graphique ?
Oui, dès que c'est le plus rapide, sans rien régler. Ollama place déjà le modèle sur une **carte graphique dédiée** (en partie seulement si sa mémoire ne suffit pas, le reste sur le processeur), et sur le processeur sans carte graphique. Il écarte en revanche le **GPU intégré** au processeur (Intel Arc, AMD Radeon 780M…), qui selon la machine va bien plus vite que le processeur ou plus lentement. Au lancement par `launch.bat`, My_AI mesure donc les deux et garde le plus rapide. Ce choix vaut pour tous ses modèles : `my_ai` dans le chat comme le modèle des agents.

Quand le modèle déborde de la carte graphique (une RTX 3060 Laptop n'a que 6 Go : 77 % de `my_ai` y tenait), My_AI essaie aussi de stocker son **contexte en 8 bits** au lieu de 16 (`OLLAMA_KV_CACHE_TYPE=q8_0`). La fenêtre reste de 32 768 tokens mais prend deux fois moins de mémoire, et le modèle tient alors entièrement sur la carte : réponses 1,7× plus rapides sur cette RTX 3060. Ce réglage n'est gardé que s'il fait gagner du temps, et les réponses n'en souffrent pas : sur 25 questions comparées, dont 8 dans un document de 25 000 tokens, mêmes réponses justes qu'en 16 bits. Une variable `OLLAMA_KV_CACHE_TYPE` posée par vous-même est toujours respectée.

La mesure prend jusqu'à une minute, une seule fois. Elle est refaite après une mise à jour d'Ollama, un changement de modèle, de fenêtre de contexte, de carte graphique ou de pilote. Pour la refaire à la main, supprimez `data/.ollama_placement.json`. La console indique le placement retenu à chaque lancement (« modèle sur le GPU, contexte en 8 bits », par exemple), et `ollama ps` montre la répartition dans sa colonne PROCESSOR.

### Pourquoi `my_ai` occupe-t-il plus de mémoire depuis Ollama 0.40.15 ?
My_AI lance Ollama avec `OLLAMA_NUM_PARALLEL=4` : jusqu'à 4 requêtes avancent en même temps sur le même modèle, ce qui sert surtout aux agents en parallèle. Avant la 0.40.15, Ollama servait les modèles qwen3.5 une requête à la fois, quelle que soit la variable ; il leur donne maintenant 4 « slots », chacun avec son propre contexte. Avec la fenêtre de 32 768 tokens, `my_ai` passe ainsi de 3,9 à 7,0 Gio (`ollama ps`, colonne SIZE). En échange, 4 agents en parallèle finissent 2,2 à 3,3 fois plus vite ; une requête seule ne va pas plus vite, et la différence mesurée (génération 12 tok/s contre 15 avec un seul slot) reste dans le bruit des mesures. Le détail est dans [OPTIMIZATION.md](OPTIMIZATION.md#requêtes-simultanées-ollama_num_parallel).

Pour économiser cette mémoire, définissez vous-même `OLLAMA_NUM_PARALLEL=1` (ou `2`) dans vos variables d'environnement : My_AI respecte cette valeur. Il ne l'écrit plus pour tout le système ; les versions précédentes enregistraient `OLLAMA_NUM_PARALLEL=4` dans les variables de l'utilisateur (Windows) ou par `launchctl` (macOS). Si vous ne l'avez pas posée vous-même et que d'autres applis utilisent Ollama, vous pouvez la supprimer : sous Windows, `reg delete HKCU\Environment /v OLLAMA_NUM_PARALLEL /f`, puis relancez Ollama.

Ollama garde aussi en **mémoire centrale**, en plus du modèle, l'état des derniers prompts pour ne pas les relire : jusqu'à 8 Gio, quelle que soit la RAM du PC (`ollama ps` ne le compte pas). Sur un petit PC, My_AI baisse cette limite pour le serveur qu'il lance, avec la variable `LLAMA_ARG_CACHE_RAM` (en Mio) :

| RAM du PC | Limite du cache de prompts |
|---|---|
| 8 Go ou moins | 1 024 Mio |
| Plus de 8 Go, jusqu'à 16 Go | 2 048 Mio |
| Plus de 16 Go | 8 192 Mio (valeur par défaut, inchangée) |

Avec `qwen3.5:4b`, 2 048 Mio suffisent à une conversation de 12 tours : elle ne relit pas plus de texte qu'avec 8 192 Mio, pour 4,3 Gio de moins. À 1 024 Mio, elle est relue en entier à plusieurs tours : sur un PC de 8 Go, cette limite convient plutôt à `qwen3.5:2b`, dont les prompts gardés pèsent environ 2,6 fois moins (valeur calculée, pas mesurée). Une valeur que vous définissez vous-même dans vos variables d'environnement est toujours respectée (`0` : pas de cache, `-1` : sans limite). Quand My_AI pose la limite, la console l'indique au lancement : `✅ Ollama prêt (parallélisme: 4 requêtes simultanées, cache de prompts: 2048 Mio, …)`. Les mesures sont dans [OPTIMIZATION.md](OPTIMIZATION.md#ollama-04026-sur-larc-140t).

### Mes données restent-elles confidentielles avec Ollama ?
**Oui, 100% !** Ollama exécute le modèle **localement sur votre PC**. Aucune donnée n'est envoyée sur internet. C'est l'avantage principal par rapport à ChatGPT ou Claude.

### Quelle est la différence avec ChatGPT ou Claude ?

- **Confidentialité** : Vos données restent sur votre machine
- **Pas d'abonnement** : Gratuit une fois installé
- **Spécialisé** : Optimisé pour l'aide au développement et l'analyse de documents
- **Mémoire locale** : Se souvient de vos documents et conversations, mais stocke tout localement
- **Open source** : Le code est entièrement accessible, modifiable et vérifiable par tous

## 🔧 Installation et Configuration

### Quels sont les prérequis pour installer l'IA ?
 
- Python 3.11 à 3.14 (3.12 au plus sur un Mac Intel), 3.14.10 ou plus récent conseillé
- 4 GB RAM minimum (8 GB recommandé)
- ~100 MB d'espace disque
- Windows, macOS ou Linux

### L'installation est-elle compliquée ?
Non ! Installation en 3 commandes :
```bash
cd My_AI
pip install -r requirements.txt
.\launch.bat        # Windows
./launch.sh         # macOS / Linux
```

**Pour Ollama (optionnel mais recommandé) :**
```bash
# Télécharger depuis https://ollama.com/download
ollama pull qwen3.5:4b
.\create_custom_model.bat
```

### Que faire si l'installation échoue ?
Vérifiez :
1. Version de Python : `python --version` (entre 3.11 et 3.14 ; 3.12 au plus sur un Mac Intel)
2. Dépendances : `pip install -r requirements.txt`
3. Permissions : Exécutez en administrateur si nécessaire
4. Consultez les logs dans le dossier `logs/`

### Pourquoi Python 3.10 et Python 3.15 ne sont-ils pas pris en charge ?
- **Python 3.10** est en fin de vie depuis le 1er octobre 2026, et les versions
  qui corrigent des failles de Pillow, websockets ou PyMuPDF ne s'y installent
  plus.
- **Python 3.15** n'a pas encore de version d'onnxruntime, dont dépendent
  chromadb (mémoire) et faster-whisper (dictée) : `pip install -r
  requirements.txt` échoue.

Les lanceurs (`launch.bat`, `launch.sh`, `launch_unified.py`, `main.py`)
s'arrêtent alors avec un message qui dit quelle version installer. Avec un
dossier `venv/`, recréez-le avec le bon Python (`python -m venv venv`), puis
réinstallez les dépendances.

### Pourquoi My_AI dit-il que mon Python n'a pas le correctif de sécurité ?
Python 3.14.10, 3.13.18, 3.12.16 et 3.11.18 (25 octobre 2026) refusent les
clés de l'autorité de certification eMudhra compromises le 20 octobre 2026.
Avec une version antérieure de sa branche, les connexions HTTPS de My_AI, dont
les installations automatiques de pip au lancement, sont moins protégées
contre une interception. My_AI démarre quand même et l'indique une fois par
lancement (console, ou notification sans console). Installez Python 3.14.10 ou
plus récent depuis python.org (Windows, Mac Apple Silicon), ou le Python
corrigé de votre distribution ou de votre gestionnaire de paquets (Linux, Mac
Intel). Détails dans [INSTALLATION.md](INSTALLATION.md).

## 💬 Utilisation et Fonctionnalités

### Comment l'IA reconnaît-elle mes intentions ?
L'IA analyse vos messages et détecte automatiquement :
- **Salutations** : "slt", "bonjour", "bjr", "hello"
- **Questions techniques** : Code, programmation, debug
- **Questions sur documents** : Après traitement d'un PDF/DOCX
- **Conversation générale** : Discussion libre

### Comment traiter des documents PDF ou DOCX ?

1. **Interface graphique** : Glissez le fichier dans la zone de conversation
2. **Ligne de commande** : `python main.py process votre_document.pdf`
3. **Questions** : Ensuite, tapez "résume ce document" ou posez des questions spécifiques

Les présentations PowerPoint (`.pptx`, modèles `.potx`) et les classeurs Excel se
joignent de la même façon.

### L'IA peut-elle créer un document Word, PDF, PowerPoint ou Excel ?

Oui, en local : « *génère moi un docx sur les baleines* », « *fais-moi un PDF de
synthèse* », « *crée une présentation sur le cycle de l'eau* ». Le fichier est
écrit dans `outputs/documents/` et son aperçu s'ouvre à côté du chat. Voir
[DOCUMENT_GENERATION.md](DOCUMENT_GENERATION.md).

### Peut-elle modifier un document que je lui joins ?

Oui : joignez-le, puis demandez la modification (« *remplace X par Y* », « *ajoute
une diapo de conclusion* »). **Votre fichier d'origine n'est jamais modifié** :
la version modifiée est une copie, enregistrée dans `outputs/documents/`.

### L'IA se souvient-elle de ce que je lui dis ?
Oui ! L'IA garde en mémoire :
- Les documents que vous avez traités
- Le code que vous avez analysé
- Le contexte pour des réponses cohérentes

### Comment effacer l'historique et repartir à zéro ?
Ouvrez une nouvelle conversation (**Ctrl+N** ou **Ctrl+L**) : le modèle repart d'une conversation vide (historique et documents de la session oubliés), et l'ancienne reste enregistrée dans la barre latérale, d'où vous pouvez la supprimer. Les faits mémorisés se gèrent dans le panneau **Mémoire**.

## 🐛 Dépannage

### L'IA ne démarre pas, que faire ?

1. Vérifiez Python : `python --version`
2. Réinstallez les dépendances : `pip install -r requirements.txt`
3. Vérifiez les logs : dossier `logs/`
4. Essayez en mode debug : `python main.py --debug`

### Un PDF exporté ou généré montre des carrés, ou de l'arabe à l'envers

- **Carrés** (russe, arabe, grec…) : aucune police Unicode n'a été trouvée. Windows a Arial ; sous Linux, installez `fonts-dejavu` (matplotlib en fournit une aussi).
- **Arabe en lettres détachées ou à l'envers** : `arabic-reshaper` ou `python-bidi` manque. Relancez My_AI (il installe les dépendances ajoutées) ou `pip install -r requirements.txt`.

### Les fichiers PDF/DOCX ne se chargent pas

- Vérifiez que le fichier n'est pas corrompu
- Essayez en ayant votre fichier fermé
- Essayez avec un autre fichier
- Vérifiez l'espace disque disponible
- Redémarrez l'application

### L'IA donne des réponses étranges ou incohérentes

- Ouvrez une nouvelle conversation (Ctrl+N) pour repartir de zéro
- Vérifiez que votre question est claire
- Essayez de reformuler différemment
- **Si Ollama est installé** : Vérifiez qu'il tourne (`ollama list`)
- **Si mode fallback** : Les réponses sont basées sur des patterns, moins naturelles
- Consultez les logs pour diagnostic

### Ollama ne fonctionne pas, que faire ?

1. Vérifiez qu'Ollama est lancé : `ollama list`
2. Testez manuellement : `ollama run qwen3.5:4b "Bonjour"`
3. Vérifiez le port : `curl http://localhost:11434`
4. Redémarrez Ollama si nécessaire
5. L'application fonctionnera en mode fallback si Ollama est indisponible

### L'interface graphique ne s'affiche pas

- Si l'interface s'ouvre **dans le navigateur** au lieu de sa fenêtre, pywebview n'a pas pu créer
  la fenêtre (la console le dit) : vérifiez `pip install pywebview` ; sous Windows, le runtime
  WebView2 (fourni avec Windows 10 et 11) et, sous Python 3.14, `pythonnet` 3.1 ou plus ; sous
  Linux, GTK ou Qt (`pip install "pywebview[qt]"`)
- Si la fenêtre reste sur l'écran de chargement, il nomme l'étape en cours ; « Ollama n'a pas
  pu démarrer » : lancez l'application Ollama ou `ollama serve`
- En dernier recours, utilisez l'interface CLI : `python main.py --mode cli`

## 📚 Fonctionnalités Avancées

### L'IA peut-elle générer du code ?
Oui ! L'IA peut :
- Générer des fonctions Python
- Expliquer du code existant
- Suggérer des améliorations
- Détecter des problèmes
- Proposer des alternatives

### L'IA peut-elle générer des images ?
Oui, 100% en local (texte → image). Demandez simplement « génère une image de… », « dessine-moi… » ou « crée un logo… » : l'image apparaît dans le chat et est sauvegardée dans `outputs/`.

- **Zéro config :** au premier usage, si aucun backend n'est détecté, My_AI installe automatiquement **ComfyUI portable** (Windows/NVIDIA) + un modèle par défaut.
- **Autres options :** AUTOMATIC1111/Forge, ou `diffusers` (tous GPU + CPU). Voir [IMAGE_GENERATION.md](IMAGE_GENERATION.md).
- **Sans GPU :** ça fonctionne aussi sur CPU, mais comptez plusieurs minutes par image (préférez un modèle « Turbo »).
- À ne pas confondre avec l'**analyse** d'image (« décris cette image »), gérée par la vision Ollama.

### Puis-je utiliser l'IA en ligne de commande ?
Absolument ! 
```bash
# Mode interactif CLI
python main.py --cli

# Commande directe
python main.py chat "votre question"

# Traitement de fichier
python main.py process document.pdf
```

## 🔒 Sécurité et Confidentialité

### Mes données sont-elles vraiment sécurisées ?
Oui ! Garanties :
- **Pas de réseau** : Aucun envoi de données externes
- **Stockage local** : Tout reste sur votre machine
- **Code ouvert** : Architecture vérifiable
- **Pas de télémétrie** : Aucun tracking

### Puis-je utiliser l'IA pour des documents confidentiels ?
Absolument ! C'est même recommandé. Vos documents restent 100% sur votre machine, idéal pour :
- Documents d'entreprise confidentiels
- Code source propriétaire
- Données personnelles sensibles
- Informations légales ou médicales

### Si quelqu'un récupère le lien du QR code du Relay, peut-il accéder à mon IA ?
Non, pas avec le lien seul. Le lien peut fuiter sans que personne voie votre écran : historique du navigateur synchronisé, presse-papiers, appli de lecture de QR code, chaîne de connexion recopiée. Le Relay demande donc en plus un **code d'accès** à 6 chiffres, affiché sous le QR code mais absent du lien, avant de servir quoi que ce soit (chat, historique, agents, fichiers), sur le téléphone comme dans l'extension VS Code. Après 5 codes erronés, il n'en accepte plus aucun jusqu'à son redémarrage, et la fenêtre du PC signale chaque code erroné : si ce n'est pas vous, arrêtez le Relay, son lien a fuité. Le redémarrage change le lien et le code. Seule limite : une personne qui voit votre écran voit le QR code et le code côte à côte. Détails : [USAGE.md](USAGE.md#sécurité).

### Une page web ou un document peut-il donner des ordres à mon IA ?
My_AI rend cela plus difficile, sans pouvoir le garantir. Un texte lu (page, document, résultat d'un outil) qui contient les balises internes du modèle, avec lesquelles il pourrait imiter un message de votre part, est transmis au modèle comme une citation, chaque ligne précédée de « | ». Deux limites : un faux message en simple prose, sans balise, n'est pas détecté, et une réponse qui recopie un contenu cité garde les « | ». La suppression d'un fichier et les outils MCP qui modifient quelque chose demandent votre accord, sauf ceux que vous avez mis sur « Toujours autoriser » : réservez ce choix aux outils sans conséquence. Détails : [ARCHITECTURE.md](ARCHITECTURE.md#texte-lu-et-balises-de-contrôle).

### L'IA conserve-t-elle mes données après fermeture ?
Avec les **Workspaces v7.0.0**, oui ! Vos conversations sont sauvegardées automatiquement dans des espaces de travail isolés (`data/workspaces/`). Vous pouvez les charger à tout moment. Sans workspace, la mémoire de session est effacée à la fermeture.

### Quand My_AI agit dans Notion ou Jira, voit-on que c'est lui ?
En partie. My_AI agit avec **votre compte** : la page ou le ticket porte votre nom. Il se présente aux services sous son nom, avec sa version, son site et son logo, mais chaque service décide de ce qu'il en montre. **Notion** marque la modification d'un badge « IA » et note « MCP » dans l'historique de la page : il ne nomme que les outils qu'il reconnaît, comme Claude. **Jira et Confluence** ne marquent rien dans le ticket ou la page ; l'appel entre dans le journal d'audit de l'organisation, que voient les administrateurs. Une lecture ne laisse pas de trace visible. Détails dans [MCP_INTEGRATION.md](MCP_INTEGRATION.md).

## 🆕 Questions v7.0.0

### Comment utiliser l'API REST ?
Activez `api.enabled: true` dans `config.yaml`, puis accédez à `http://localhost:8000/api/health` pour vérifier que le serveur tourne. Tous les endpoints sont documentés dans [USAGE.md](USAGE.md#-api-rest-locale).

### Comment exporter une conversation ?
Bouton **Exporter** en haut à droite de la conversation affichée, juste à gauche de l'Aide (c'est elle qui s'exporte), ou palette Ctrl+K. Les formats disponibles sont Markdown (.md), HTML (.html, avec thème sombre) et PDF (.pdf), produits par le module `ConversationExporter`. Les fichiers sont sauvegardés dans `outputs/exports/`. Les libellés suivent la langue de l'interface, et le PDF écrit toutes les langues : chinois, japonais, coréen, cyrillique, et l'arabe lié, de droite à gauche.

### Comment fonctionne la base de connaissances ?
Elle contient les faits que vous demandez à l'IA de retenir (« retiens que… », « n'oublie pas que… ») et ceux ajoutés à la main dans le panneau Mémoire. Ils sont stockés dans SQLite (`data/knowledge_base/facts.db`), chacun avec sa portée. À chaque réponse du chat, ses faits utiles à votre message (mots en commun, puis les plus récents) sont injectés dans le prompt du modèle. La conversation Code (VS Code, page Code, vue Code du téléphone) reçoit, elle, les faits retenus pour le code : ceux de tous vos projets et ceux du dossier ouvert dans VS Code ; le reste de la mémoire, elle le lit à la demande (`search_memory`). Détails : [MEMORY.md](MEMORY.md).

### L'IA peut-elle répondre dans une autre langue ?
Oui ! Le `LanguageDetector` détecte automatiquement la langue de votre message parmi 12 langues (français, anglais, espagnol, allemand, italien, portugais, néerlandais, russe, chinois, japonais, coréen, arabe) et génère un suffix de prompt système pour que l'IA réponde dans la même langue. Pour un message en anglais, la consigne est aussi rappelée à la fin du message : les instructions du modèle sont en français, et il répondait parfois en français. Une consigne de langue mémorisée (« retiens que tu dois toujours me répondre en anglais ») passe avant la langue détectée. Même court (« ¿Por qué? », « 你好吗？ »), un message est reconnu à son écriture ou à ses petits mots (articles, pronoms, mots interrogatifs) ; un message sans indice (« ok ») ou dans une langue hors des 12 reçoit une réponse dans la langue choisie dans ⚙️ Réglages → Langue.

### Comment attacher des fichiers aux agents ?
Cliquez sur le bouton **"+"** dans la zone de saisie de l'onglet Agents, sélectionnez vos fichiers, et ils seront automatiquement lus et injectés dans le prompt de l'agent. Dans un workflow multi-agents, tous les agents reçoivent les fichiers joints.

### L'IA demande-t-elle confirmation avant de supprimer un fichier ?
Oui ! Depuis la v7.0.0, quand l'IA utilise l'outil MCP `delete_local_file`, une fenêtre de confirmation s'affiche avec le chemin du fichier. Vous devez explicitement cliquer "Oui, supprimer" pour autoriser la suppression. Il en va de même pour un skill (`delete_skill`) : dans la fenêtre, sur le téléphone, ou sur la carte de l'outil dans la conversation Code.

### Les nouveaux modules v7.0.0 sont-ils obligatoires ?
Non ! Tous les modules v7.0.0 sont **optionnels** avec dégradation gracieuse. Si une dépendance est manquante (ex: `fastapi` pour l'API REST, `langdetect` pour la détection de langue), un warning est loggé et le module est désactivé. Le reste de l'application fonctionne normalement.

### Comment fonctionne le nouveau système de feedback par étoiles ?
Depuis la v7.0.0, les boutons 👍/👎 ont été remplacés par une **notation 1-5 étoiles** (☆☆☆☆☆). Après chaque réponse de l'IA, survole les étoiles pour un aperçu visuel, puis clique pour valider ta note. Le feedback est enregistré automatiquement dans `data/rlhf_feedback.db`. Pour en savoir plus : [GUI_RLHF_FEEDBACK.md](GUI_RLHF_FEEDBACK.md).

### Puis-je sauvegarder et réutiliser un workflow d'agents ?
Oui ! Dans l'onglet Agents, le canvas visuel dispose de boutons **Enregistrer** (JSON) et **Charger**. Tu peux construire un workflow complexe, l'enregistrer dans un fichier `.json`, et le recharger à n'importe quelle session pour le relancer immédiatement. Un bouton **Exporter** écrit aussi un fichier Markdown : la tâche, les agents, puis la réponse de chacun à la dernière exécution. Chaque exécution reste par ailleurs dans la liste des fils (les 50 dernières), rouvrable après un redémarrage.

## 🎙️ Saisie Vocale (Voice Mode)

### Comment dicter mes prompts au lieu de les taper ?
Depuis la **v7.4.0**, un bouton micro (🎙) est présent en haut-droite de chaque zone de saisie (chat accueil, chat conversation, onglet Agents). Toggle : clic = démarrer l'enregistrement (icône rouge avec pulsation), reclic = arrêter et lancer la transcription. Le texte transcrit s'insère au curseur de la zone active. La langue est auto-détectée (99+ langues), donc tu peux passer du français à l'anglais sans rien configurer.

### Ma voix est-elle envoyée quelque part ?
**Non**, tout est 100% local. La transcription utilise **faster-whisper** (une implémentation optimisée de Whisper d'OpenAI) qui tourne entièrement sur ton CPU. Aucune connexion réseau n'est faite pendant la dictée. Le seul cas où il y a une connexion : le **premier téléchargement** du modèle Whisper `small` (~150 Mo) depuis HuggingFace, qui se fait automatiquement au premier clic sur le micro. Ensuite, tout est en cache local.

### Pourquoi le premier usage est-il plus lent ?
La première dictée déclenche le chargement du modèle Whisper en mémoire (~5 secondes). Les transcriptions suivantes sont quasi-instantanées tant que l'application reste ouverte. Le modèle reste partagé entre tous les onglets (chat + agents) — pas de double chargement.

### Quel modèle Whisper est utilisé et puis-je le changer ?
Par défaut : `small` (~150 Mo, INT8 quantizé pour CPU). Bon compromis qualité/vitesse pour la majorité des cas. Si tu veux changer (par ex. `base` plus rapide ou `medium`/`large-v3` plus précis), édite la constante `MODEL_SIZE` dans `interfaces/desktop/voice_input.py`. Les modèles disponibles : `tiny`, `base`, `small`, `medium`, `large-v3`.

### Le bouton micro ne fait rien quand je clique
Trois causes possibles :
1. **Dépendances manquantes** : installe `pip install faster-whisper sounddevice` (déjà inclus dans `requirements.txt`). Une notification d'erreur apparaît dans la fenêtre si c'est le cas.
2. **Pas de micro détecté** : vérifie que ton OS reconnaît un micro par défaut (Paramètres → Son → Entrée).
3. **Durée trop courte** : les enregistrements de moins de 0,3 seconde sont ignorés (anti-clic accidentel).

### Le micro fonctionne sur Linux/macOS ?
Oui, mais `sounddevice` requiert la librairie système `portaudio` :
- **Debian/Ubuntu** : `sudo apt install libportaudio2`
- **macOS** : `brew install portaudio`
- **Windows** : rien à installer (embarqué dans le wheel)

### Sur macOS, l'application se ferme brutalement quand je dicte
C'était un conflit de runtimes OpenMP, **corrigé automatiquement** — aucune action
de votre part n'est nécessaire.

Le détail, si vous êtes curieux : `ctranslate2` (moteur de faster-whisper), `torch`
et `scikit-learn` embarquent chacun leur propre runtime OpenMP dans leurs `.dylibs`.
Quand plusieurs cohabitent, le pool de threads de ctranslate2 meurt sur un
`EXC_BAD_ACCESS`, **sans message d'erreur** : `scikit-learn` et `threadpoolctl`
posent `KMP_DUPLICATE_LIB_OK=True` à l'import, ce qui remplace l'avertissement
`OMP: Error #15` habituel par un crash muet.

My_AI détecte maintenant cette situation et exécute Whisper dans un **process
séparé**, qui ne charge pas `scikit-learn`. La transcription garde sa pleine
vitesse. Si ce process échoue, l'application se replie sur une transcription
mono-thread en interne — plus lente (environ 1,8x) mais stable.

Pour forcer un mode lors d'un diagnostic :
```bash
MY_AI_WHISPER_WORKER=1 ./launch.sh   # toujours le process séparé
MY_AI_WHISPER_WORKER=0 ./launch.sh   # toujours en interne
```

### Puis-je désactiver la saisie vocale ?
Le bouton micro est toujours présent mais purement opt-in : si tu ne cliques jamais dessus, aucune ressource n'est consommée (le modèle Whisper est chargé en lazy). Si tu veux le masquer complètement, retire le composant `<MicButton>` de `frontend/src/features/chat/Composer.tsx` (accueil et conversation) et de `frontend/src/features/agents/TaskZone.tsx`, puis reconstruis l'interface (`npm run build` dans `frontend/`).

### Puis-je faire lire les réponses à voix haute ?
Oui. Un bouton **« Lire à voix haute »** apparaît sous chaque réponse de l'IA (clic = lecture, reclic = stop), et le bouton **« Lecture automatique »** en bas de la barre latérale lit automatiquement chaque nouvelle réponse. C'est **100% local** via **pyttsx3** (moteur de synthèse de l'OS, aucun téléchargement). La voix est choisie selon la **langue détectée** de la réponse (pas d'accent anglais sur du français). Sous Linux, installe `espeak-ng` (`sudo apt install espeak-ng`) ; Windows et macOS fonctionnent d'origine.

## 🚀 Évolutions et Support

### L'IA va-t-elle s'améliorer avec le temps ?
Oui ! Évolutions prévues :
- Application web
- Intégrations API tierces
- Enrichissement de l'extension VS Code (intégration aux diagnostics VS Code, application de diffs visuels avant/après pour les éditions, terminaux dédiés pour `run_command`)

### Existe-t-il une extension VS Code ?
Oui, et elle est **agentique**. L'extension officielle **My_AI Relay** est publiée sur le **Marketplace VS Code** sous l'identifiant `gonicolas12.my-ai`. Elle se connecte à votre instance Relay via le même tunnel chiffré que l'interface mobile, mais avec un comportement très différent : à la connexion, elle s'identifie comme client `vscode` et active une **boucle de raisonnement** qui permet au LLM local de **lire, modifier, créer des fichiers, lancer des commandes shell et chercher dans le workspace VS Code**. Chaque appel d'outil s'affiche comme une carte pliable dans le chat, et les opérations destructives (écriture, édition, commande shell) demandent l'approbation de l'utilisateur. Le LLM est sandboxé au workspace par défaut — il ne voit pas le reste du PC hôte (à l'inverse de la fenêtre desktop ou du mobile, qui ont accès aux MCP locaux complets). Le chat classique avec attachements/auto-attache reste également disponible. Voir [`vscode_extension/README.fr.md`](../vscode_extension/README.fr.md) pour la doc complète.

### Le mode agentique de l'extension peut-il casser mon workspace ?
En théorie non : tous les chemins sont résolus par rapport à la racine du workspace VS Code ouvert ; toute tentative de sortie (lecture/écriture en dehors) déclenche un modal d'approbation par chemin. Les outils `write_file`, `edit_file` et `run_command` demandent toujours confirmation avant exécution la première fois. En pratique : utilisez git, c'est ce qu'on fait avec n'importe quel assistant de codage. Vous pouvez voir précisément ce que le LLM a fait via les appels d'outils affichés dans sa réponse (arguments + sortie capturés, au clic sur chaque ligne).

### Le mobile et la fenêtre desktop sont-ils impactés par le mode agentique ?
Non. Le routage côté Relay distingue les clients par leur message `client_hello` : seul un client qui s'annonce comme `client_kind: "vscode"` passe par la boucle agentique. Le mobile et la fenêtre desktop continuent d'utiliser le pipeline historique avec les MCP locaux complets (accès PC entier).

### Puis-je utiliser les agents IA depuis mon téléphone ?
Oui. L'interface mobile My_AI Relay propose une barre d'onglets **💬 Chat / 🤖 Agents** en haut. L'onglet Agents reprend toute la page Agents du PC en version tactile : grille des 9 agents spécialisés + vos agents personnalisés, **création/édition/suppression d'agents**, **workflow visuel n8n** (déplacer les nœuds au doigt, relier les ports), **Mode Débat** et exécution streamée. Les agents s'exécutent **côté PC** (orchestrateur + Ollama local) et le résultat est streamé au mobile dans le tunnel chiffré — rien ne part vers un cloud. Vous pouvez aussi joindre des fichiers/images à une tâche d'agent via le bouton **+**, comme sur le chat. Les agents personnalisés sont partagés avec la fenêtre desktop (même `data/custom_agents.json`), et une exécution lancée du téléphone apparaît dans ses fils d'exécution.

### Sur mobile, comment arrêter une réponse en cours de génération ?
Pendant la génération, le **bouton d'envoi du chat se transforme en bouton Stop** (carré noir sur fond blanc). Le toucher interrompt la génération : la demande remonte au PC qui arrête le streaming et renvoie la réponse partielle. Sur la page Agents, le bouton **▶ Exécuter** devient **■ Stop** pendant un workflow ou un débat.

### Puis-je contribuer au développement ?
Bien sûr ! Le projet est ouvert aux contributions :
- Rapporter des bugs
- Proposer des fonctionnalités
- Améliorer la documentation
- Ajouter des exemples d'usage

### Où trouver de l'aide supplémentaire ?

- **Documentation** : Dossier `docs/`
- **Exemples** : Dossier `examples/`
- **Logs** : Dossier `logs/` pour diagnostic
- **Code source** : Architecture complètement ouverte

---

💡 **Question non listée ?** Envoyez-moi un message sur mon **LinkedIn : [Nicolas Gouy](https://www.linkedin.com/in/nicolas-gouy/)**

🤖 **My Personal AI** - Votre assistant local intelligent et sécurisé
