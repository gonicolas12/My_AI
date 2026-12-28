# 🔍 Guide de la Recherche Internet - My Personal AI

## 📋 Vue d'ensemble

La recherche internet donne à l'IA des informations récentes : actualités, prix, classements, documentation technique, météo. Le modèle appelle l'outil `web_search` quand une question le demande. La recherche renvoie des **sources numérotées** (titre, lien, extrait du moteur, passages lus sur les pages) ; le modèle rédige sa réponse à partir d'elles et termine par les liens des sources, cliquables.

La recherche n'appelle jamais le modèle elle-même : elle collecte, le modèle de la conversation rédige.

## 🚀 Fonctionnalités

### 🔍 Recherche web
- **DuckDuckGo** (version HTML sans JavaScript) en premier, **Yahoo** en secours, **Wikipédia** en dernier recours — et seulement pour des articles qui reprennent au moins la moitié des mots de la requête.
- **Lecture des pages** : les 4 premiers résultats sont ouverts en parallèle. Leur texte principal est extrait sans menus, bandeaux de cookies, publicités ni pieds de page, et le modèle reçoit le début de la page puis le passage qui répond le mieux à la requête (1 500 caractères par page). Une page illisible (accès refusé, contenu en JavaScript) garde l'extrait du moteur.
- **Région** : requête en français → résultats France (DuckDuckGo `fr-fr`, `fr.search.yahoo.com`, Wikipédia FR) ; requête en anglais → résultats mondiaux.
- **Une URL dans la requête** : la page est lue directement (« résume https://… »).

### 🌤️ Météo
- **Open-Meteo** : sans clé, données des services météo nationaux (Météo-France pour la France), géocodage multilingue (« Londres », « Saint-Étienne », « São Paulo »).
- Conditions actuelles (température, ressenti, humidité, vent et sa direction, précipitations) et **prévisions sur 7 jours**, les deux premières marquées « aujourd'hui » et « demain » selon la date du lieu, qui peut différer de celle du PC (le modèle connaît celle-ci par son prompt système).
- Reconnue dans les **12 langues de l'interface** (« Wetter Berlin morgen », « погода в Казани », « 東京 天気 »), y compris avec la date et les mots de la question que le modèle ajoute (`models/weather_query.py`). « Combien de temps dure… », « temps de cuisson » ou « cuánto tiempo dura… » ne sont pas la météo.
- Un lieu écrit en russe, en arabe, en chinois, en japonais ou en coréen est aussi cherché sous son nom anglais, donné par Wikipédia : « 东京 » (Tokyo) est un village chinois pour Open-Meteo.
- Lieu inconnu d'Open-Meteo (un quartier, une adresse) : recherche web à la place, plutôt qu'un homonyme à l'autre bout du monde.

### 🔗 Sources cliquables
- Chaque résultat se termine par un bloc `📚 **Sources**` (`[n] [Titre](URL)`). La réponse cite ses sources avec les marqueurs `[n]`, cliquables, et se termine par ce bloc, réduit aux sources citées (voir le flux plus bas).
- Dans la fenêtre (chat et page **Agents**), ce bloc n'est pas affiché dans le texte : il devient le bouton **Sources**, à droite de la vitesse de la réponse, précédé des icônes des trois premières sources. Un clic ouvre la liste de toutes, chacune avec l'icône de son site et son titre en lien. Le texte gardé (copie, historique, exports) contient toujours le bloc, et le **mobile** (Relay) l'affiche en fin de réponse ; ses marqueurs `[n]`, dans le texte comme dans le bloc, y sont aussi des liens vers leurs sources (`linkCitations`, `relay/static/app.js`).
- Construit avec `utils/citations.py` (`parse_citation_map`, `extract_sources`) ; dans la fenêtre, marqueurs `[n]` rendus cliquables par `frontend/src/features/chat/markdown/links.ts` (`parseCitationMap`), bloc lu par `markdown/sources.ts` (`splitSources`) pour `SourcesButton.tsx`.
- Les icônes passent par le serveur local (`GET /api/favicon`, `favicon()` de `models/internet_search.py`) : la page ne charge aucune image d'ailleurs. Elles viennent du service d'icônes de DuckDuckGo, déjà le moteur de recherche, jamais d'une adresse lue dans une réponse, et sont gardées pour la session ; un site sans icône a un globe.
- Les renvois de notes recopiés des wikis (`[1]`, `[réf. nécessaire]`) sont retirés du texte des pages : dans la réponse, ils seraient devenus de faux liens vers nos sources.

## 🛡️ Réseau et sécurité

Le trafic de la recherche est celui d'un client ordinaire :

- **HTTPS vérifié** : les certificats sont contrôlés avec le magasin du système (paquet `truststore`), celui où un réseau d'entreprise installe la racine de son proxy d'inspection TLS. L'ancienne version désactivait toute vérification.
- **User-Agent honnête** : `Mozilla/5.0 (compatible; My_AI/9.4.0; +https://github.com/gonicolas12/My_AI)` (version lue dans `config.yaml`), sans rotation d'identité.
- **Aucun contournement anti-robot** : plus de `cloudscraper`, plus d'instances SearXNG publiques (domaines exotiques souvent classés « anonymiseurs » par les pare-feu), plus de scraping de Google ni de Brave. La poignée de main TLS est celle du Python installé, jamais retouchée pour passer un filtre : Yahoo refuse le plus souvent celle de Python 3.11 et 3.12 (voir Dépannage).
- **Peu de requêtes** : un moteur à la fois. Un moteur qui renvoie sa page anti-robot est mis en pause 15 minutes au lieu d'être relancé à chaque recherche (1 minute s'il est injoignable). Une recherche déjà faite reste en cache 30 minutes.
- **Une recherche typique** : 1 page de résultats + 4 pages lues. La météo : 2 à 4 appels à Open-Meteo, quelques-uns de plus et un à Wikipédia pour un lieu écrit dans une autre écriture que la nôtre.

### Configuration réseau (`config.yaml`, section `network`)

| Clé | Effet sur la recherche |
|-----|------------------------|
| `proxy_url`, `http_proxy`, `https_proxy` | Proxy utilisé (équivalent des variables `HTTP_PROXY` / `HTTPS_PROXY`) |
| `ca_bundle` | Bundle CA à utiliser à la place du magasin du système |
| `use_system_truststore` | `true` (défaut) : magasin de certificats du système |
| `allow_insecure_ssl` | `true` : certificats non vérifiés. Dernier recours, à éviter |

## 💬 Comment Utiliser

### Recherches générales
```
🤖 "Cherche sur internet les meilleures marques de voiture, fais un tableau"
🤖 "Quelles sont les nouveautés de Python 3.14 ?"
🤖 "Prix du bitcoin aujourd'hui"
🤖 "Dernières actualités sur Tesla"
```

### Météo
```
🤖 "Quelle est la météo à Toulouse ?"
🤖 "Quel temps fera-t-il à Saint-Étienne ce week-end ?"
🤖 "Weather in New York tomorrow"
```

### Lire une page
```
🤖 "Résume cette page : https://docs.python.org/3/whatsnew/3.14.html"
```

## 🛠️ Architecture Technique

### Flux
1. Le modèle appelle `web_search(query)` depuis la boucle d'outils (`AIEngine` → `ChatOrchestrator`).
2. `clean_query()` prépare **sa** requête : première ligne seulement, sans « cherche sur internet », sans les années récentes que le modèle ajoute de lui-même (2024, 2025… : celles de son apprentissage, qu'il ajoute même en connaissant la date du jour) quand l'utilisateur ne les a pas écrites. Une année ancienne (« construction tour Eiffel 1889 ») ou donnée par l'utilisateur reste.
3. `search_and_summarize()` : URL → lecture directe ; météo → Open-Meteo ; sinon moteurs puis lecture des pages.
4. Le résultat revient au modèle. Quand il est assez fourni, l'orchestrateur passe directement à la synthèse streamée.
5. Le modèle termine par le bloc `📚 **Sources**` qu'on lui demande de recopier : le flux est coupé à son début, et l'orchestrateur écrit lui-même ce bloc sous la réponse, réduit aux sources qu'elle cite, numéros gardés, ou entier si elle n'en cite aucune (`sources_tail`, `utils/citations.py`). Avec plusieurs recherches, chacune numérotée à partir de [1], le modèle garde sa liste. La coupure est faite sur le texte de la réponse (`_cut_at_stop`) et non par l'option `stop` d'Ollama, qui s'applique aussi à la réflexion native : un brouillon du bloc dans la réflexion l'aurait arrêtée avant toute réponse.

Les autres chemins utilisent le même moteur : `CustomAIModel` (`models/mixins/internet_search.py`, qui ajoute lui-même sous la réponse le bloc des sources qu'elle cite) et le **WebAgent** de la page Agents (`models/ai_agents.py`, `WebSearchAgent`). Celui-ci fait d'abord écrire sa requête par le modèle, hors historique et sans les consignes de forme (« tableau », « sources »), puis synthétise en respectant la forme demandée. Comme dans le chat, il écrit lui-même le bloc des sources citées ; sa synthèse, sans réflexion native, est arrêtée par Ollama au début du bloc (`SOURCES_STOP`). Son historique garde la question et la réponse avec ce bloc, pas les résultats bruts.

### Module `models/internet_search.py`

| Élément | Rôle |
|---------|------|
| `EnhancedInternetSearchEngine` (alias `InternetSearchEngine`) | `search_and_summarize(query)` (texte pour le modèle, ne lève jamais d'exception), `search(query)` (résultats structurés), `summarize_url(url)` ; `search_best_source_context` est le même que `search_and_summarize` |
| `search_engines(query)` | DuckDuckGo → Yahoo → Wikipédia, pauses partagées par toutes les instances |
| `read_pages(results, query)` | Lecture parallèle des pages, une session HTTP par thread |
| `page_blocks(html)` / `select_passages(blocks, terms, budget)` | Texte principal de la page / passages transmis au modèle |
| `weather(query)` | Météo Open-Meteo, ou `None` pour laisser la recherche web répondre |
| `weather_language(query)` / `place_names(query, language)` (`models/weather_query.py`) | Langue d'une requête météo / noms à essayer pour son lieu (« Le Havre », puis « Havre ») |
| `clean_query(query, user_message)` | Requête du modèle prête pour le moteur |
| `reset_state()` | Oublie les pauses et le cache |

### Format du résultat de l'outil
```
Résultats de recherche web pour « meilleures marques de voitures classement » (DuckDuckGo, 8 octobre 2026) :

[1] Quelle est la meilleure marque de voiture 2026 - autohero.com
Lien : https://www.autohero.com/fr/conseil/choisir/meilleure-voiture/meilleure-marque-de-voiture/
Extrait : Découvrez notre top 10 des meilleures marques de voitures les plus fiables…
Contenu de la page :
Quelle marque de voiture est la plus fiable en 2026 ?
Voici le classement des marques de voitures les plus fiables :
Toyota : Icône japonaise d'ingéniosité et de robustesse…

[2] …

Pour répondre : appuie-toi uniquement sur ces sources, sans ajouter de chiffre, de note ou de rang qu'elles ne donnent pas, place le marqueur [n] après chaque information qui en vient, et termine ta réponse par ce bloc, recopié tel quel, sans autre liste de sources :

📚 **Sources**
[1] [Quelle est la meilleure marque de voiture 2026 - autohero.com](https://www.autohero.com/fr/conseil/choisir/meilleure-voiture/meilleure-marque-de-voiture/)
[2] …
```

## 📊 Performances

Mesures du 8 octobre 2026 sur le PC de développement :
- Page de résultats DuckDuckGo : ~1 s
- Lecture de 4 pages en parallèle : ~2 s
- Météo (géocodage + prévisions) : ~0,5 s

Le reste du temps de réponse est celui du modèle : choisir l'outil, puis rédiger la synthèse à partir des sources.

## 🐛 Dépannage

### « Aucun résultat trouvé pour … »
Le message donne l'état de chaque moteur :
- `DuckDuckGo bloqué (HTTP 202)` : page anti-robot (trop de recherches depuis cette adresse IP). Pause de 15 minutes, Yahoo prend le relais.
- `Yahoo bloqué (HTTP 500 INKApi Error)` : la passerelle de Yahoo refuse l'empreinte TLS (la poignée de main HTTPS) de clients Python courants, quel que soit le User-Agent : le plus souvent avec OpenSSL 1.1.1 ou 3.0 (Python 3.11 et 3.12 de python.org sous Windows, ou un Python lié à l'OpenSSL 3.0 du système ; presque toujours sur `fr.search.yahoo.com`), le plus souvent aussi avec `network.ca_bundle` (réglages TLS par défaut de requests, refusés même sous Python 3.14, sauf derrière un proxy d'inspection TLS), rarement avec OpenSSL 3.5 (Python 3.13 et 3.14). Pause de 15 minutes, Wikipédia prend le relais ; My_AI ne maquille pas sa poignée de main pour passer. Version d'OpenSSL de votre Python : `python -c "import ssl; print(ssl.OPENSSL_VERSION)"`.
- `… injoignable` : délai dépassé, DNS ou proxy. Vérifiez la connexion et la section `network` de `config.yaml`.
- `Wikipédia sans résultat` : aucun article ne reprend assez de mots de la requête.

Les pauses et le cache s'oublient au redémarrage de l'application (ou avec `models.internet_search.reset_state()`).

### Erreur de certificat (`SSLError`, `CERTIFICATE_VERIFY_FAILED`)
Réseau d'entreprise dont le certificat racine n'est pas dans le magasin du système : indiquez-le dans `network.ca_bundle`. `allow_insecure_ssl: true` en tout dernier recours seulement.

### Alerte de sécurité réseau (« script Python », « reverse SSH »)
L'ancienne recherche (avant octobre 2026) en déclenchait : contournement anti-robot avec `cloudscraper`, User-Agent de navigateur changé à chaque requête par un script Python, vérification des certificats coupée, requêtes en rafale vers des instances SearXNG aux domaines inconnus. La recherche actuelle n'a plus aucun de ces comportements : des requêtes HTTPS vérifiées vers des moteurs courants et les pages de leurs résultats, avec un User-Agent qui dit qui les fait. Si une alerte revient, notez le domaine ou l'adresse IP qu'elle cite.

À savoir aussi : le **Relay mobile**, quand il démarre avec son tunnel, ouvre un tunnel SSH (`ssh -R`) vers `localhost.run` (et vers `serveo.net` si vous l'activez) ; `relay.tunnel_providers: ["cloudflared"]` les évite.

### Météo absente
Si le lieu est inconnu d'Open-Meteo ou si le service ne répond pas, la recherche web répond à la place (sites météo). Nommez la ville : « météo Toulouse » plutôt que « météo ».

---

**Amusez-vous bien avec la recherche internet ! 🔍✨**
