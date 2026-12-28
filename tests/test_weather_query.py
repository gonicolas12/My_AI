"""
Tests de la lecture d'une requête météo (models/weather_query.py) : langue et lieu.

Les requêtes marquées « my_ai » sont celles que le modèle a écrites le 28/12/2026 pour
des questions posées dans les 12 langues : il y ajoute la date et des mots de la question.
"""

import pytest

from models.weather_query import place_names, weather_language


def _place(query):
    """Lieu lu dans la requête, le nom le plus complet ; « » sans lieu."""
    language = weather_language(query)
    assert language, "pas reconnue comme une requête météo"
    return (place_names(query, language) or [""])[0]


@pytest.mark.parametrize("query,place", [
    ("météo Toulouse", "Toulouse"),
    ("Quel temps fait-il à Saint-Étienne ce week-end ?", "Saint-Étienne"),
    ("weather in New York tomorrow", "New York"),
    ("prévisions météo Bordeaux 7 jours", "Bordeaux"),
    ("météo Marseille 14h", "Marseille"),
])
def test_requete_meteo_et_lieu(query, place):
    assert _place(query) == place


@pytest.mark.parametrize("query,place", [
    # Requêtes de my_ai, qui y ajoute la date du jour lue dans ses instructions
    ("météo Lyon demain 29 décembre 2026", "Lyon"),
    ("météo Lyon demain 1er décembre 2026", "Lyon"),
    ("prévisions météo Lyon 8 déc 2026", "Lyon"),
    ("météo Lyon décembre 2026 prévisions", "Lyon"),
    # Autres écritures d'une date
    ("quel temps à Marseille le 3 mars", "Marseille"),
    ("meteo Lyon mardi 3 fevrier", "Lyon"),
    ("météo Lyon du 29 décembre au 3 janvier", "Lyon"),
    ("prévisions météo d'août 2026 à Lyon", "Lyon"),
    ("météo Lyon 2026-12-29", "Lyon"),
    ("weather in Paris tomorrow December 29", "Paris"),
    ("weather in New York on Tuesday, December 29, 2026", "New York"),
    ("weather Paris 29th of December", "Paris"),
    ("weather in Paris from December 29 to January 3", "Paris"),
    ("weather Paris Dec 29-31", "Paris"),
])
def test_lieu_meteo_sans_la_date(query, place):
    # « Lyon décembre » : inconnu du géocodage, donc pas de météo
    assert _place(query) == place


@pytest.mark.parametrize("query,place", [
    ("météo Mars", "Mars"),
    ("météo Mars demain 29 décembre 2026", "Mars"),
    ("météo Mars 29 décembre", "Mars"),
    ("météo Mars 7 jours", "Mars"),
    ("météo Août", "Août"),
    ("weather May", "May"),
    ("weather May 5 days", "May"),
    ("weather Del Mar 29 December", "Del Mar"),
    ("météo Saint-Mars-la-Jaille 3 mars", "Saint-Mars-la-Jaille"),
    ("weather Stoke on Trent December 29", "Stoke on Trent"),
    # Une date sans lieu : la recherche web, pas la météo d'un village « Mars »
    ("météo 3 mars", ""),
])
def test_lieu_meteo_qui_porte_un_nom_de_mois(query, place):
    assert _place(query) == place


@pytest.mark.parametrize("query,language,place", [
    # my_ai
    ("météo Marseille mardi 29 décembre 2026 pluie", "fr", "Marseille"),
    ("météo Lille week-end 28 décembre 2026", "fr", "Lille"),
    ("London weather forecast Tuesday December 2026", "en", "London"),
    ("weather New York weekend December 29 30 31 2026", "en", "New York"),
    ("Dubai weather end of week December 2026 forecast", "en", "Dubai"),
    ("predicción del tiempo Madrid martes 30 diciembre 2026", "es", "Madrid"),
    ("tiempo Sevilla fin de semana 29 30 diciembre 2026", "es", "Sevilla"),
    ("Wetter Lyon morgen 29. Dezember 2026", "de", "Lyon"),
    ("Wetter Berlin Dienstag 28 Dezember 2026 Regen", "de", "Berlin"),
    ("Wetter München Samstag Sonntag Dezember 2026", "de", "München"),
    ("pioverà milano martedì 30 dicembre 2026 previsioni meteo", "it", "milano"),
    ("meteo Roma fine settimana 29 dicembre 2026 30 dicembre 2026", "it", "Roma"),
    ("previsão do tempo Lisboa terça-feira 29 de dezembro 2026", "pt", "Lisboa"),
    ("previsão do tempo Porto fim de semana 29 30 dezembro 2026", "pt", "Porto"),
    ("weer Lyon morgen 29 december 2026", "nl", "Lyon"),
    ("weer Utrecht zaterdag zondag 28 december 2026", "nl", "Utrecht"),
    ("погода Москва вторник 29 декабря 2026 дождь", "ru", "Москва"),
    ("北京 12月30日 天气 预测", "zh", "北京"),
    ("上海 本周末 天气 12月30日 31日", "zh", "上海"),
    ("リヨン 天気 明日 2026年12月29日", "ja", "リヨン"),
    ("東京 火曜日 天気 予報", "ja", "東京"),
    ("京都 天気 今週末 12月29日 30日", "ja", "京都"),
    ("기온 Lyon 내일 tomorrow weather", "ko", "Lyon"),
    ("서울 화요일 강우 예보 2026년 12월", "ko", "서울"),
    ("부산 주말 날씨 2026년 12월 28일", "ko", "부산"),
    ("طقس ليون غدا Monday December 29 2026", "ar", "ليون"),
    ("طقس القاهرة يوم الثلاثاء 28 ديسمبر 2026 أمطار", "ar", "القاهرة"),
    # Questions des utilisateurs, telles quelles
    ("Dime el tiempo en Sevilla este fin de semana", "es", "Sevilla"),
    ("Wie wird das Wetter morgen in Lyon?", "de", "Lyon"),
    ("Che tempo farà domani a Lione?", "it", "Lione"),
    ("Como vai estar o tempo em Lyon amanhã?", "pt", "Lyon"),
    ("Wat voor weer wordt het morgen in Lyon?", "nl", "Lyon"),
    ("里昂明天天气怎么样？", "zh", "里昂"),
    ("今週末の京都の天気を教えて", "ja", "京都"),
    ("이번 주말 부산 날씨 알려줘", "ko", "부산"),
    ("كيف سيكون الطقس غدًا في ليون؟", "ar", "ليون"),
])
def test_langue_et_lieu(query, language, place):
    assert weather_language(query) == language
    assert _place(query) == place


@pytest.mark.parametrize("query,names", [
    # L'article fait partie du nom, même en minuscules ou contracté
    ("météo Le Havre", ["Le Havre", "Havre"]),
    ("météo au Havre demain", ["Le Havre", "Havre"]),
    ("météo aux Sables-d'Olonne", ["Les Sables-d'Olonne", "Sables-d'Olonne"]),
    ("météo la rochelle", ["la rochelle", "rochelle"]),
    ("meteo L'Aquila domani", ["L'Aquila", "Aquila"]),
    ("weer Den Haag morgen", ["Den Haag", "Haag"]),
    ("weersverwachting 's-Hertogenbosch", ["'s-Hertogenbosch"]),
    # Un mot de liaison n'est retiré qu'au bord du nom
    ("météo Rio de Janeiro", ["Rio de Janeiro"]),
    ("Wetter in Frankfurt am Main morgen", ["Frankfurt am Main"]),
    ("tiempo Santo Domingo mañana", ["Santo Domingo"]),
    ("previsão do tempo Feira de Santana amanhã", ["Feira de Santana"]),
    ("météo en Corse samedi", ["Corse"]),
    # Russe : le nom est décliné après « в »
    ("погода в Казани завтра", ["Казани", "Казань", "Казаня"]),
    ("погода в Лионе", ["Лионе", "Лион", "Лиона"]),
])
def test_noms_a_essayer(query, names):
    assert place_names(query, weather_language(query)) == names


@pytest.mark.parametrize("query", ["météo", "weather tomorrow", "Wetter morgen", "погода завтра", "天气", "날씨"])
def test_meteo_sans_lieu(query):
    assert _place(query) == ""


@pytest.mark.parametrize("query", [
    "combien de temps dure un vol Paris Tokyo",
    "temps de cuisson des pâtes",
    "changement climatique effets",
    # Le même mot dit le temps qui passe, ou « encore » en néerlandais
    "cuánto tiempo dura el vuelo Madrid Lima mañana",
    "tiempo real tráfico Madrid hoy",
    "tiempo de cocción arroz",
    "quanto tempo dura il volo Roma Milano domani",
    "em quanto tempo chega o pacote amanhã",
    "wanneer is de winkel weer open",
    "clima laboral empresas Madrid",
    "北京 时间",
    "сколько времени в Москве",
])
def test_temps_ou_climat_ne_sont_pas_la_meteo(query):
    assert weather_language(query) is None
