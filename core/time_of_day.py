"""
Heure du PC pour le modèle, qui ne la connaît pas.

La date du jour est dans le prompt système (core/modelfile.today_note), qui ne
change ainsi qu'une fois par jour. L'heure, elle, change chaque minute : au même
endroit, elle ferait relire à Ollama le prompt système et tout l'historique à
chaque message, et dans chaque contexte du tour (AIEngine._turn_context), qui
reste sinon à sa place tant qu'il ne change pas, le bloc mémoire à chaque fois.

Elle n'accompagne donc que les messages qui en dépendent (about_time) : « Quelle
heure est-il ? », « Il me reste combien de temps avant 18h30 ? », « Je mange quoi
ce soir ? ». Les mots cherchés sont larges : un message retenu à tort ne coûte
qu'une ligne et la relecture de son contexte, un message manqué laisse le modèle
sans l'heure.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from .modelfile import long_date

# Salutations : « Good evening! » ou « 早上好 » ne demandent pas l'heure
_GREETINGS_RE = re.compile(
    r"\bgood (?:morning|afternoon|evening|night)\b|\bbonne (?:nuit|soir[ée]e|matin[ée]e)\b"
    r"|\bbuen[oa]s (?:d[ií]as|tardes|noches)\b|\bgute[nr]? (?:morgen|tag|abend|nacht)\b"
    r"|\bbuona (?:sera|notte|giornata)\b|\bbo[am] (?:dia|tarde|noite)\b"
    r"|\bgoede(?:n|morgen|middag|navond)?[ -]?(?:morgen|middag|avond|nacht)?\b"
    r"|\bдобр\w+ (?:утро|день|вечер|ночи)\b|\bспокойной ночи\b"
    r"|(?:早上|上午|中午|下午|晚上)好|晚安|صباح الخير|مساء الخير|تصبح على خير",
    re.IGNORECASE)

# Heure écrite en chiffres : « 15h », « 18h30 », « 15:30 », « 3 pm », « 9 Uhr »
_CLOCK = r"\b\d{1,2} ?h(?: ?\d{2})?\b|\b\d{1,2}:\d{2}\b|\b\d{1,2} ?[ap]\.?m\b"

# Mots de l'heure et des moments de la journée, dans les douze langues de My_AI.
# « plus tard », « later », « más tarde »… parlent d'un ordre, pas de l'heure.
_TIME_WORDS = (
    # Français
    r"\bheures?\b|\bhoraires?\b|\bmidi\b|\bminuit\b|\bmatin(?:[ée]e)?s?\b|\bsoir(?:[ée]e)?s?\b"
    r"|\bnuits?\b|\bapr[èe]s[- ]midi\b|\baprem\b|(?<!plus )\bt(?:ard|[ôo]t)\b"
    r"|\bfuseaux? horaires?\b|\bencore (?:le|du) temps\b"
    r"|\bcombien de temps (?:avant|jusqu|reste|me reste|il (?:me )?reste)",
    # Anglais
    r"\bwhat(?:'s|’s| is) the time\b|\bwhat time\b|\btime is it\b|\bthe time (?:now|in|is)\b"
    r"|\b(?:current|local) time\b|\btime ?zones?\b|\bo['’]?clock\b|\bhours?\b|\bnoon\b"
    r"|\bmidday\b|\bmidnight\b|\bmorning\b|\bafternoon\b|\bevening\b|\b(?:to)?night\b"
    r"|\b(?:too|so|this|how|getting|running) late\b|\bi['’]?m late\b|\b(?:too|so|this) early\b"
    r"|\b(?:still|enough) time\b|\btime left\b|\bhow long (?:until|till|before)\b",
    # Espagnol (« tarde » vaut aussi pour le portugais)
    r"\bhoras?\b|\bmediod[ií]a\b|\bmedianoche\b|\b(?:esta|por la|de la) ma[ñn]ana\b"
    r"|(?<!más )(?<!mas )(?<!mais )\btardes?\b|\bnoches?\b|\btemprano\b|\bhusos? horarios?\b",
    # Allemand
    r"\buhr(?:zeit)?\b|\bwie sp[äa]t\b|\bzu (?:sp[äa]t|fr[üu]h)\b|\bstunden?\b|\bmittags?\b"
    r"|\bmitternachts?\b|\bheute (?:morgen|fr[üu]h|abend|nacht)\b|\b(?:vor|nach)mittags?\b"
    r"|\babends?\b|\bnachts?\b|\bmorgens\b|\bzeitzonen?\b",
    # Italien
    r"\bche or[ae]\b|\bl['’]ora\b|\bun['’]ora\b|\bore\b|\bmezzogiorno\b|\bmezzanotte\b"
    r"|\b(?:sta)?mattin[ao]\b|\bpomeriggio\b|\b(?:sta)?sera\b|\b(?:sta)?notte\b"
    r"|(?<!più )(?<!piu )\btardi\b|\bfus[oi] orari[oi]?\b",
    # Portugais
    r"\bmeio[- ]dia\b|\bmeia[- ]noite\b|\bmanh[ãa]\b|\bnoites?\b|\bcedo\b"
    r"|\bmadrugada\b|\bfusos? hor[áa]rios?\b",
    # Néerlandais
    r"\bhoe laat\b|\b(?:te|zo|al) laat\b|\buur\b|\buren\b|\b(?:na|van)?middag\b"
    r"|\bmiddernacht\b|\b(?:van)?ochtend\b|\b(?:van)?avond\b|\b(?:van)?nacht\b|\btijdzones?\b",
    # Russe
    r"\bкоторый час\b|\bвремени\b|\bчас(?:а|ов|у|ы|ам|ах)?\b|\bпол(?:день|ночь|удня|уночи)\b"
    r"|\bутр(?:о|а|ом|у)\b|\bвечер(?:а|ом|у)?\b|\bноч(?:ь|и|ью)\b|\bпоздно\b|\bрано\b"
    r"|\bчасов\w+ пояс\w*",
    # Chinois
    r"几点|点钟|几时|时间(?!复杂)|早上|上午|中午|下午|晚上|今晚|今早|半夜|午夜|凌晨|小时|时区|\d ?点",
    # Japonais
    r"何時|時刻|時間|今朝|朝|昼|正午|午前|午後|夕方|今晩|今夜|夜|\d ?時",
    # Coréen
    r"몇 ?시|시간|시각|아침|오전|정오|오후|저녁|오늘 ?밤|자정|새벽|\d ?시",
    # Arabe
    r"ساعة|ساعات|الوقت|صباح|مساء|الظهر|منتصف الليل|الليلة|الليل|متأخر|مبكر",
)
_TIME_RE = re.compile("|".join((_CLOCK, *_TIME_WORDS)), re.IGNORECASE)

# « Maintenant » : l'heure dans une question (« Les magasins sont ouverts
# maintenant ? »), mais pas dans « Maintenant, corrige la fonction. »
_NOW_RE = re.compile(
    r"\bmaintenant\b|\ben ce moment\b|^et l[àa]\b|\bnow\b|\bahora\b|\bjetzt\b|\badesso\b"
    r"|\bagora\b|\bnu\b|\bсейчас\b|现在|今(?:は|から|、)|지금|الآن", re.IGNORECASE)
_QUESTION_RE = re.compile(r"[?？؟]")


def about_time(message: Optional[str]) -> bool:
    """Le message parle de l'heure ou d'un moment de la journée (voir le module)."""
    text = _GREETINGS_RE.sub(" ", str(message or "").strip())
    if _TIME_RE.search(text):
        return True
    return bool(_NOW_RE.search(text) and _QUESTION_RE.search(text))


def time_note(now: Optional[datetime] = None) -> str:
    """
    Heure du PC et son décalage avec UTC, pour le modèle.

    Le décalage lui donne l'heure d'une autre ville. La date est répétée : passé
    minuit, « ce soir » et « demain » se lisent avec l'heure. La dernière phrase
    l'empêche de donner l'heure du PC pour celle d'un rendez-vous ou d'un document.
    """
    now = (now or datetime.now()).astimezone()
    offset = now.strftime("%z")
    return (
        f"CURRENT TIME: it is {now:%H:%M} on {long_date(now.date())}, by the clock of the "
        f"user's computer (UTC{offset[:3]}:{offset[3:5]}). You do know the time: use it when "
        "the request depends on it, without a tool, and do not mention it otherwise. It is "
        "only the time now, not that of an appointment, an event or a document."
    )


def turn_time_note(message: Optional[str], now: Optional[datetime] = None) -> str:
    """Note de l'heure pour un message qui en dépend, « » sinon."""
    return time_note(now) if about_time(message) else ""
