"""
Requête météo : la reconnaître, trouver sa langue et son lieu, dans les 12 langues.

Le modèle écrit ses recherches dans la langue de l'utilisateur, et y ajoute la date du
jour, lue dans ses instructions, et des mots de la question (relevé sur my_ai le
28/12/2026) : « météo Marseille mardi 29 décembre 2026 pluie », « Wetter Lyon morgen
29. Dezember 2026 », « 北京 12月30日 天气 预测 ». Le lieu est ce qui reste une fois ces mots
retirés. Seuls le français et l'anglais étaient lus : les autres langues partaient en
recherche web.

Un article ou une préposition n'est retiré qu'au bord du lieu, et le nom entier est
essayé d'abord : « météo Le Havre » cherchait « Havre », dans le Montana.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, FrozenSet, List, Optional

from utils.text_fold import fold


def _sets(words: Dict[str, str]) -> Dict[str, FrozenSet[str]]:
    return {language: frozenset(fold(text).split()) for language, text in words.items()}


# ── Mots qui ne sont pas le lieu ─────────────────────────────────────────────
# Météo et question. Sans « snow » ni « wind » : Snow Hill, Wind Gap sont des lieux
_WEATHER = _sets({
    "fr": """météo temps prévision prévisions bulletin température températures pluie pleuvoir
        pleut pleuvra neige vent soleil orage orages quel quelle quels quelles fait fera va
        faire sera t il est c ce cet cette ces s qu que qui donne moi dis""",
    "en": """weather forecast forecasts temperature temperatures rain raining rainy what how is
        it like will be going s there tell give show me""",
    "de": """wetter wettervorhersage wetterbericht wetterprognose wetteraussichten vorhersage
        prognose temperatur temperaturen regen regnen regnet schnee wie wird ist das es sag
        mir gib""",
    "es": """tiempo clima pronóstico predicción previsión meteorológico meteorológica
        temperatura temperaturas lluvia lluvias llover lloverá qué cuál cómo hace hará va está
        estará hacer dime""",
    "it": """meteo tempo clima previsioni previsione temperatura temperature pioggia piogge
        pioverà piovere che come com è fa farà sarà dimmi""",
    "pt": """tempo clima previsão previsões meteorologia temperatura temperaturas chuva chover
        choverá como qual que está estará vai estar fazer fará diz me""",
    "nl": """weer weerbericht weersverwachting weersvoorspelling voorspelling temperatuur
        temperaturen regen regenen wat voor wordt is het geef mij me""",
    "ru": """погода погоду погоды погоде погодой прогноз температура температуры дождь дожди
        дождя осадки снег какая какой какую будет ли что скажи года г""",
    "ar": """طقس الطقس الجو حالة توقعات درجة درجات الحرارة أمطار الأمطار مطر المطر ستمطر كيف ما
        هو سيكون هل أعطني""",
    "ko": "비 비가 눈 눈이 올까 올까요 와 와요 어때 어때요 어떨까 알려줘 알려 줘",
})
# Moments : ils confirment aussi un mot à deux sens (_WEAK)
_TIME = _sets({
    "fr": """aujourd hui demain après lendemain matin matinée midi soir soirée nuit week end
        weekend fin semaine jour jours journée heure heures maintenant actuel actuelle
        actuellement prochain prochaine prochains prochaines mois lundi mardi mercredi jeudi
        vendredi samedi dimanche""",
    "en": """today tomorrow tonight now current currently this next week weekend end day days
        daily hour hours hourly month morning afternoon evening night monday tuesday wednesday
        thursday friday saturday sunday""",
    "de": """heute morgen übermorgen früh vormittag mittag nachmittag abend nacht jetzt aktuell
        aktuelle aktuelles wochenende woche nächste nächsten nächster nächstes diese diesen
        dieser dieses tag tage tagen stunden montag dienstag mittwoch donnerstag freitag samstag
        sonnabend sonntag""",
    "es": """hoy mañana pasado tarde noche ahora actual fin semana próximo próxima próximos este
        esta estos día días horas lunes martes miércoles jueves viernes sábado domingo""",
    "it": """oggi domani dopodomani mattina pomeriggio sera stasera notte adesso ora attuale
        attuali fine settimana weekend prossimo prossima prossimi questo questa questi giorno
        giorni ore lunedì martedì mercoledì giovedì venerdì sabato domenica""",
    "pt": """hoje amanhã depois manhã tarde noite agora atual fim semana próximo próxima próximos
        este esta neste nesta deste dia dias horas segunda terça quarta quinta sexta sábado
        domingo""",
    "nl": """vandaag morgen overmorgen morgenochtend ochtend middag avond vanavond nacht vannacht
        nu actueel actuele weekend week komende volgende deze dit dag dagen uur maandag dinsdag
        woensdag donderdag vrijdag zaterdag zondag""",
    "ru": """сегодня завтра послезавтра сейчас утро утром день дня дней днём вечер вечером ночь
        ночью выходные выходных неделя неделю неделе недели следующий следующую следующие
        ближайшие эти этих этой часов понедельник вторник среда среду четверг пятница пятницу
        суббота субботу воскресенье""",
    "ar": """اليوم غدا الغد بعد الليلة صباح صباحا مساء الآن نهاية عطلة هذا هذه أسبوع الأسبوع
        القادم القادمة المقبل يوم أيام الاثنين الإثنين الثلاثاء الأربعاء الخميس الجمعة السبت
        الأحد""",
})
# « terça-feira » : bruit dans ce mot seulement, pas dans Feira de Santana
_COMPOUND_ONLY = frozenset({"feira"})
# Lieux qui contiennent un de ces mots
_KEPT_RE = re.compile(r"\bsanto domingo\b|\b(?:punta|ciudad) del este\b", re.IGNORECASE)

# Prépositions et articles : retirés au bord du lieu, gardés dedans (Rio de Janeiro).
# Un article peut appartenir au nom même écrit en minuscules (« la rochelle »)
_LINKS = _sets({
    "fr": "à a au aux en pour sur dans de du d' et vers chez par",
    "en": "in at for of on from to near around and",
    "de": "in im am an für von bei zu und auf der die dem",
    "es": "en de del para a y por",
    "it": "a ad al in di del della dell' all' nell' da per e su nel nella il lo i gli",
    "pt": "em no na nos nas de do da para a e o os as",
    "nl": "in op te voor van en om",
    "ru": "в во на для по и",
    "ar": "في من إلى على و ل",
})
_ARTICLES = _sets({
    "fr": "le la les l' des", "en": "the", "es": "el la los las", "it": "la le l'", "nl": "de den",
})
# « au Havre », « aux Sables-d'Olonne » : Le Havre, Les Sables-d'Olonne
_CONTRACTED = {"au": "Le", "du": "Le", "aux": "Les", "des": "Les"}
_ELISION_RE = re.compile(r"\b(l|d|dell|all|nell)['’](?=\w)", re.IGNORECASE)

# Chinois, japonais, coréen : mots sans espaces entre eux, retirés dans le texte
_CJK_WORDS = {
    "zh": """天气预报 天气预测 天氣預報 天气 天氣 气温 氣溫 温度 预报 预测 預報 降雨 下雨 今天 明天 后天 後天
        今晚 现在 這個 这个 本周末 周末 週末 本周 下周 星期一 星期二 星期三 星期四 星期五 星期六 星期日 星期天
        周一 周二 周三 周四 周五 周六 周日 怎么样 怎麼樣 如何 告诉我 告訴我 吗 嗎""",
    "ja": """天気予報 天気 気温 予報 降水確率 降水 雨 今日 明日 明後日 今晩 今夜 現在 今週末 週末 今週 来週
        月曜日 火曜日 水曜日 木曜日 金曜日 土曜日 日曜日 どうですか どう 教えてください 教えて 降りますか""",
    "ko": """일기예보 날씨 기온 온도 강우량 강우 강수 예보 오늘 내일 모레 지금 이번 다음 주말 월요일 화요일 수요일
        목요일 금요일 토요일 일요일""",
}
_CJK_RE = {
    language: re.compile("|".join(sorted(words.split(), key=len, reverse=True)))
    for language, words in _CJK_WORDS.items()
}
# Particules collées au lieu : « リヨンの », « 上海的 », « 서울에 »
_CJK_EDGES_RE = {
    "zh": re.compile(r"^[在的]+|[的会會有]+$"),
    "ja": re.compile(r"^[のはをでにが]+|[のはをでにが]+$"),
    "ko": re.compile(r"^(?:은|는|의|에|이|가)$|(?<=..)(?:에서|에|의)$"),
}
_CJK_DATE_RE = re.compile(
    r"(?:\d{2,4}\s*[年년]\s*)?\d{1,2}\s*[月월](?:\s*\d{1,2}\s*[日号號일])?|\d{1,4}\s*[年년日号號일]"
)

# ── Date ─────────────────────────────────────────────────────────────────────
# Un mois n'est retiré qu'à côté d'un jour ou d'une année : seul, ce peut être le lieu
# (Mars, May, Août). Sans l'abrégé « mar » (Del Mar)
_MONTHS = """
    janvier janv février févr fév mars avril avr mai juin juillet juil août septembre sept
    octobre oct novembre nov décembre déc january jan february feb march april apr may june jun
    july jul august aug september sep october november december dec januar februar märz juni juli
    oktober okt dezember dez enero ene febrero marzo abril abr mayo junio julio agosto ago
    septiembre octubre noviembre diciembre dic gennaio gen febbraio aprile maggio mag giugno giu
    luglio lug settembre set ottobre ott dicembre janeiro fevereiro fev março maio junho julho
    setembro outubro out novembro dezembro januari februari maart mrt mei augustus
    январь января янв февраль февраля фев март марта апрель апреля апр май мая июнь июня июль
    июля август августа авг сентябрь сентября сент октябрь октября окт ноябрь ноября декабрь
    декабря дек يناير فبراير مارس أبريل ابريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر اكتوبر نوفمبر
    ديسمبر
""".split()
_MONTH_NAME = "(?:" + "|".join(sorted(
    {re.escape(month) for name in _MONTHS for month in (name, fold(name))}, key=len, reverse=True
)) + ")"
_MONTH_DAY = r"\d{1,2}(?:er|st|nd|rd|th|e|º|ª)?"
_MONTH_DAYS = rf"{_MONTH_DAY}(?:\s*(?:[-–]|au|et|to|and|bis|und|al|y|e|a|en|tot)\s*{_MONTH_DAY})?"
_SEPARATOR = r"(?:[.,]{0,2}\s+|-)"
_OF = r"(?:(?:of|de|del)\s+)?"
_YEAR = r"(?:19|20)\d{2}"
# « 2026 », « 14h30 », « 3pm »
_NUMBER_RE = re.compile(r"\d+(?:[a-z]{1,3}\d*)?")
_UNITS = (r"(?:jours?|j|days?|heures?|hours?|h|tagen?|tage|stunden|d[ií]as?|horas|giorni|ore|dagen|"
          r"uur|дн\w+|часов|أيام)")
_DATE_RE = re.compile(
    # « 2026-12-29 »
    rf"\b{_YEAR}-\d{{2}}-\d{{2}}\b"
    # « 29 décembre 2026 », « 1er janvier », « 29th of December », « 29 de dezembro de 2026 »
    rf"|\b{_MONTH_DAYS}{_SEPARATOR}{_OF}{_MONTH_NAME}(?:{_SEPARATOR}{_OF}{_YEAR})?(?![\w-])"
    # « December 29, 2026 », mais pas « Mars 7 jours » ni « Mars 29 décembre »
    rf"|(?<![\w-]){_MONTH_NAME}{_SEPARATOR}{_MONTH_DAYS}(?![:/-]?\w)"
    rf"(?!\s+(?:{_MONTH_NAME}|{_UNITS})\b)(?:{_SEPARATOR}{_YEAR}\b)?"
    # « décembre 2026 »
    rf"|(?<![\w-]){_MONTH_NAME}{_SEPARATOR}{_OF}{_YEAR}(?![\w-])",
    re.IGNORECASE,
)

# ── Langue ───────────────────────────────────────────────────────────────────
# Écritures propres à une langue (texte tel quel), puis alphabet latin (texte replié)
_SCRIPTS = (
    ("ja", re.compile("天気|気温|降水確率")),
    ("zh", re.compile("天气|天氣|气温|氣溫")),
    ("ko", re.compile("날씨|기온|강우|강수|일기예보")),
    ("ar", re.compile("طقس")),
    ("ru", re.compile(r"\bпогод[аеуоы]", re.IGNORECASE)),
)
# « temps » seul n'est pas la météo : « combien de temps dure… », « temps de cuisson »
_STRONG = {
    "fr": re.compile(r"\bmeteo\b|\bquel\s+temps\b"),
    "en": re.compile(r"\b(?:weather|forecast)\b"),
    "de": re.compile(r"\bwetter(?:vorhersage|bericht|prognose|aussichten)?\b"),
    "es": re.compile(r"\b(?:pronostico|prediccion|prevision)\s+(?:del\s+tiempo|meteorologic)"
                     r"|\bque\s+tiempo\s+(?:hace|hara|va)\b"),
    "it": re.compile(r"\bmeteo\b|\bche\s+tempo\s+(?:fa|fara)\b|\bprevisioni\s+del\s+tempo\b"),
    "pt": re.compile(r"\bprevis(?:ao|oes)\s+(?:do\s+tempo|meteorologic)"),
    "nl": re.compile(r"\bweer(?:bericht|sverwachting|svoorspelling)\b"),
}
# Mots à deux sens (« tiempo » : temps qui passe ; « weer » : encore) : il faut aussi un
# moment (« tiempo Sevilla mañana ») ou une date
_WEAK = {
    "es": re.compile(r"(?<!cuanto )\b(?:tiempo|clima)\b(?!\s+(?:real|libre|completo|parcial))"),
    "it": re.compile(r"(?<!quanto )\b(?:tempo|clima)\b(?!\s+(?:reale|libero|pieno|parziale))"),
    "pt": re.compile(r"(?<!quanto )\b(?:tempo|clima)\b(?!\s+(?:real|livre|integral|parcial))"),
    "nl": re.compile(r"\bweer\b"),
}
_ARABIC_MARKS_RE = re.compile(r"[\u0640\u064b-\u0652]")


def _clean(query: str) -> str:
    """Accents recomposés ; voyelles arabes retirées (elles coupaient les mots)."""
    return _ARABIC_MARKS_RE.sub("", unicodedata.normalize("NFC", query or ""))


def weather_language(query: str) -> Optional[str]:
    """Langue d'une vraie requête météo, ou None si ce n'en est pas une."""
    text = _clean(query)
    for language, pattern in _SCRIPTS:
        if pattern.search(text):
            return language
    folded = fold(text)
    words = set(re.findall(r"\w+", folded))
    dated = bool(_DATE_RE.search(text))
    found = [
        language for language, strong in _STRONG.items()
        if strong.search(folded)
        or (language in _WEAK and _WEAK[language].search(folded) and (dated or words & _TIME[language]))
    ]
    # « meteo » est français et italien, « tempo » italien et portugais : la langue dont
    # la requête contient le plus de mots, le français d'abord à égalité
    return max(found, key=lambda lang: len(words & (_WEATHER[lang] | _TIME[lang] | _LINKS[lang])),
               default=None)


def place_names(query: str, language: str) -> List[str]:
    """
    Noms à essayer pour le lieu d'une requête météo, le plus complet d'abord ; aucun
    sans lieu. « à La Rochelle » : « La Rochelle », puis « Rochelle ».
    """
    text = _clean(query)
    if language in _CJK_RE:
        text = _CJK_RE[language].sub(" ", _CJK_DATE_RE.sub(" ", text))
    text = _ELISION_RE.sub(r"\1' ", _DATE_RE.sub(" ", text))
    # Le modèle mêle souvent du français ou de l'anglais aux autres langues
    languages = ("fr", "en", language)
    none: FrozenSet[str] = frozenset()
    noise = none.union(*(words.get(lang, none) for lang in languages for words in (_WEATHER, _TIME)))
    articles = none.union(*(_ARTICLES.get(lang, none) for lang in languages))
    links = articles.union(*(_LINKS.get(lang, none) for lang in languages))
    kept_spans = [match.span() for match in _KEPT_RE.finditer(text)]

    # Suites de mots entre deux mots de la météo ou de la date
    runs: List[List[str]] = [[]]
    for match in re.finditer(r"[\w'’-]+", text):
        token = match.group(0).strip("’-")
        if not token.startswith("'s-"):  # « 's-Hertogenbosch »
            token = token.lstrip("'")
        if language in _CJK_EDGES_RE:
            token = _CJK_EDGES_RE[language].sub("", token)
        folded = fold(token).replace("’", "'")
        parts = [part for part in re.split(r"['-]", folded) if part]
        in_name = any(start <= match.start() < end for start, end in kept_spans)
        if not in_name and (
            not parts or folded in noise or _NUMBER_RE.fullmatch(folded)
            or (len(parts) > 1 and all(part in noise | links | _COMPOUND_ONLY for part in parts))
        ):
            runs.append([])
        else:
            runs[-1].append(token)

    kept: List[str] = []
    dropped = ""  # dernier article ou dernière préposition retirés devant le lieu
    for run in runs:
        start, end = 0, len(run)
        while start < end and fold(run[start]) in links:
            start += 1
        while end > start and fold(run[end - 1]) in links:
            end -= 1
        if start < end:
            if not kept and start:
                dropped = run[start - 1]
            kept += run[start:end]
    if not kept:
        return []
    name = " ".join(kept).replace("' ", "'")
    names = [name]
    if language == "fr":
        dropped = _CONTRACTED.get(fold(dropped), dropped)
    if dropped and (dropped[0].isupper() or fold(dropped) in articles):
        names.insert(0, f"{dropped} {name}".replace("' ", "'"))
    if language == "ru" and fold(dropped) in ("в", "во", "на"):
        # « в Казани », « в Лионе » : Open-Meteo ne connaît que « Казань », « Лион »
        names += [name[:-1] + end for end in {"е": ("", "а"), "и": ("ь", "я")}.get(name[-1], ())]
    return names
