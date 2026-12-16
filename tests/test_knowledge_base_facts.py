"""
Tests des faits de la base de connaissances (core/knowledge_base_manager.py) :
choix des faits envoyés au modèle, enregistrement depuis le chat et
reconnaissance des demandes « retiens que… ».

Régressions observées en usage réel :
  - la recherche des faits pertinents cherchait la question ENTIÈRE dans les
    faits (« LIKE '%Comment s'appelle mon chat ?%' ») et ne trouvait jamais
    rien ; le repli prenait les 6 premiers faits triés par catégorie
    alphabétique. Au-delà de 6 faits, celui que la question visait, ou le
    plus récent, pouvait ne jamais être envoyé ;
  - « retiens que… » n'enregistrait rien : aucun code n'écrivait dans la base.
"""

import pytest

from core.knowledge_base_manager import (
    MAX_REMEMBERED_CHARS,
    KnowledgeBaseManager,
    content_words,
    extract_remember_request,
    fact_for_prompt,
    gives_their_name,
    gives_their_russian_name,
    is_assistant_fact,
    is_only_remember_request,
    memorization_confirmation,
    name_to_call_them,
    remember_block,
    reply_language,
    russian_name_to_call_them,
    spoken_to_user,
    user_fact_for_prompt,
    wants_vous,
)


@pytest.fixture(name="kb")
def _kb(tmp_path):
    kb = KnowledgeBaseManager(db_path=str(tmp_path / "facts.db"))
    yield kb
    kb.close()


def _add(kb, category, value, day, key=None, confidence=1.0):
    """Ajoute un fait daté du jour donné (ordre chronologique déterministe)."""
    fact_id = kb.add_fact(category, key=key or value[:80], value=value, confidence=confidence)
    conn = kb._get_connection()
    conn.execute(
        "UPDATE facts SET updated_at = ? WHERE id = ?",
        (f"2026-09-{day:02d}T10:00:00", fact_id),
    )
    conn.commit()
    return fact_id


def _values(facts):
    return [fact["value"] for fact in facts]


# ── Choix des faits envoyés au modèle ───────────────────────────────────────


def test_question_reaches_its_fact_among_many(kb):
    """Le fait visé passe en tête, même noyé parmi des faits plus récents."""
    _add(kb, "general", "Mon chat s'appelle Félix", day=1)
    for day in range(2, 22):
        _add(kb, "general", f"Note numéro {day}", day=day)

    facts = kb.select_facts("Comment s'appelle mon chat ?")

    assert facts[0]["value"] == "Mon chat s'appelle Félix"


def test_more_shared_words_rank_first(kb):
    _add(kb, "general", "Mon chien s'appelle Rex", day=2)
    _add(kb, "general", "Mon chat s'appelle Félix", day=1)

    facts = kb.select_facts("Comment s'appelle mon chat ?")

    assert _values(facts)[:2] == ["Mon chat s'appelle Félix", "Mon chien s'appelle Rex"]


def test_recent_facts_follow_by_date_not_by_category(kb):
    """Le plus récent passe d'abord, quelle que soit sa catégorie."""
    for day in range(1, 7):
        _add(kb, "decision", f"Décision numéro {day}", day=day)
    _add(kb, "technical", "Le serveur de prod est 10.0.0.5", day=7)

    facts = kb.select_facts("bonjour")

    assert facts[0]["value"] == "Le serveur de prod est 10.0.0.5"
    assert len(facts) == 7


def test_matching_ignores_case_accents_and_plural(kb):
    _add(kb, "general", "Mes CHATS s'appellent Félix et Tom", day=1)
    for day in range(2, 20):
        _add(kb, "general", f"Note numéro {day}", day=day)

    facts = kb.select_facts("le chat felix", max_facts=1)

    assert _values(facts) == ["Mes CHATS s'appellent Félix et Tom"]


def test_matching_ignores_the_oe_ligature(kb):
    """« sœur » était coupé en « s » et « ur », trop courts pour compter : ni « sœur »
    ni « soeur » (tapé sans la ligature) ne retrouvaient le fait."""
    _add(kb, "general", "Ma sœur s'appelle Léa", day=1)
    for day in range(2, 20):
        _add(kb, "general", f"Note numéro {day}", day=day)

    assert content_words("j'ai une sœur") == ["soeur"]
    for query in ("ma sœur", "ma soeur", "SŒUR"):
        assert _values(kb.select_facts(query, max_facts=1)) == ["Ma sœur s'appelle Léa"]


def test_the_oe_ligature_does_not_make_a_duplicate(kb):
    first, created = kb.remember("ma sœur s'appelle Léa")
    again, created_again = kb.remember("ma soeur s'appelle Léa")

    assert created and not created_again and again == first
    assert len(kb.get_all_facts()) == 1


def test_selection_respects_the_character_budget(kb):
    for day in range(1, 11):
        _add(kb, "procedure", f"Procédure {day} : " + "étape " * 80, day=day)

    facts = kb.select_facts("bonjour", max_chars=1500)
    lines = kb.format_facts(facts)

    assert 1 <= len(facts) < 10
    assert sum(len(line) for line in lines) <= 1500


def test_relevant_only_without_recent_facts(kb):
    _add(kb, "general", "Mon chat s'appelle Félix", day=1)

    assert kb.select_facts("quelle heure est-il", include_recent=False) == []
    assert kb.get_context_for_prompt("quelle heure est-il") == ""
    assert "Félix" in kb.get_context_for_prompt("le nom de mon chat")


# ── Mise en forme ───────────────────────────────────────────────────────────


def test_key_repeating_the_value_is_not_shown_twice(kb):
    """Clé tirée de la valeur (fenêtre Mémoire, chat) : « clé: valeur » la
    répétait mot pour mot dans le prompt."""
    _add(kb, "general", "Le chat de l'utilisateur s'appelle Félix", day=1)

    assert kb.format_facts(kb.get_all_facts()) == [
        "- [general] Le chat de l'utilisateur s'appelle Félix"
    ]


def test_first_person_fact_is_shown_in_the_third_person(kb):
    """Nu dans le prompt système, « je suis nicolas gouy » faisait répondre
    « Je suis Nicolas Gouy. » à « qui je suis ? » ; même cité comme ses mots,
    « je m'appelle Nicolas » donnait encore « Je m'appelle Nicolas. » à « qui
    suis-je ? » : le modèle recopiait la phrase."""
    _add(kb, "general", "je m'appelle Nicolas", day=1)

    assert kb.format_facts(kb.get_all_facts()) == ["- [general] L'utilisateur s'appelle Nicolas"]


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("je suis nicolas gouy", "L'utilisateur est nicolas gouy"),
        ("J'habite à Toulouse", "L'utilisateur habite à Toulouse"),
        ("Mon chat s'appelle Félix", "L'utilisateur : son chat s'appelle Félix"),
        ("je ne suis pas allergique", "L'utilisateur n'est pas allergique"),
        ("je me suis inscrit au club", "L'utilisateur s'est inscrit au club"),
        ("j'ai deux enfants et ma fille s'appelle Léa",
         "L'utilisateur a deux enfants et sa fille s'appelle Léa"),
        ("je ne m'appelle pas Paul", "L'utilisateur ne s'appelle pas Paul"),
        ("je peux venir lundi", "L'utilisateur peut venir lundi"),
        ("je prends le train", "L'utilisateur prend le train"),
        ("je fais du vélo", "L'utilisateur fait du vélo"),
        ("j'y vais demain", "L'utilisateur y va demain"),
        ("je serai à Paris lundi", "L'utilisateur sera à Paris lundi"),
        ("je l'adore", "L'utilisateur l'adore"),
        ("Moi, je préfère le thé", "L'utilisateur préfère le thé"),
        ("pour moi le thé est meilleur", "Pour l'utilisateur le thé est meilleur"),
        ("I'm a developer", "The user is a developer"),
        ("my car is red", "The user's car is red"),
        # Forme non reconnue : cité comme ses mots plutôt que mal converti
        ("il m'a dit bonjour", "The user told you: « il m'a dit bonjour »"),
        ("I like tea", "The user told you: « I like tea »"),
        # Déjà à la troisième personne : inchangé
        ("Le chat de l'utilisateur s'appelle Félix",
         "Le chat de l'utilisateur s'appelle Félix"),
        # Dans les dix autres langues : toujours cité, ses mots. Nu, le vrai modèle le
        # reprenait à la première personne (« Моего сына зовут Артём ») ; « ma » le
        # faisait convertir par les règles du français (« sa sorella… »)
        ("Моего сына зовут Артём, ему семь лет",
         "The user told you: « Моего сына зовут Артём, ему семь лет »"),
        ("我儿子叫小龙，今年七岁", "The user told you: « 我儿子叫小龙，今年七岁 »"),
        ("اسم ابني يوسف", "The user told you: « اسم ابني يوسف »"),
        ("제 아들 이름은 민준이에요", "The user told you: « 제 아들 이름은 민준이에요 »"),
        ("Mijn zoon heet Daan en is zeven jaar",
         "The user told you: « Mijn zoon heet Daan en is zeven jaar »"),
        ("Ma sorella si chiama Giulia", "The user told you: « Ma sorella si chiama Giulia »"),
        ("El mes pasado me mudé a Valencia",
         "The user told you: « El mes pasado me mudé a Valencia »"),
        # Le français et l'anglais gardent leur conversion
        ("j'adore la paella", "L'utilisateur adore la paella"),
    ],
)
def test_user_fact_for_prompt(value, shown):
    assert user_fact_for_prompt(value) == shown


@pytest.mark.parametrize(
    ("value", "for_assistant"),
    [
        ("tu t'appelles Jarvis", True),
        ("tu dois toujours me répondre en anglais", True),
        ("ton nom est Jarvis", True),
        ("you must always answer in English", True),
        # « je » vient d'abord : un fait (ou un souhait) de l'utilisateur
        ("je veux que tu me tutoies", False),
        ("je t'ai dit que je préfère le thé", False),
        ("je m'appelle Nicolas", False),
        ("Mon chat s'appelle Félix", False),
        ("Le chat de l'utilisateur s'appelle Félix", False),
        # Une consigne à l'impératif, sans « tu » : « Tutoie-moi désormais » était
        # rangé avec les faits sur lui, réécrit « Tutoie-l'utilisateur désormais »
        ("Tutoie-moi désormais.", True),
        ("Désormais, vouvoie-moi.", True),
        ("Réponds-moi toujours en une seule phrase.", True),
        ("Ne me tutoie pas.", True),
        ("Write to me in English from now on.", True),
        ("Always answer me in one sentence.", True),
        ("Don't call me Nick.", True),
        ("Arrête de me vouvoyer, tutoie-moi.", True),
        ("Cesse de m'appeler Nicolas.", True),
        ("Stop calling me Nick.", True),
        # Sauf le nom qu'il veut qu'on lui donne, et ce qui ne demande rien
        ("Appelle-moi Nico désormais.", False),
        ("Call me Nico from now on.", False),
        ("Ma mère m'appelle Nico.", False),
        ("chez moi il fait froid", False),
        ("Siempre me llaman Nico.", False),
    ],
)
def test_facts_about_the_assistant_are_recognized(value, for_assistant):
    assert is_assistant_fact(value) is for_assistant


@pytest.mark.parametrize(
    ("value", "language", "for_assistant"),
    [
        # Dans les dix autres langues : « tu » avant « je », comme en français
        ("Du heißt Jarvis", None, True),
        ("Ich heiße Camille", None, False),
        ("Ti chiami Jarvis", None, True),
        ("Mi chiamo Camille", None, False),
        ("O teu nome é Jarvis", None, True),
        ("Тебя зовут Джарвис", None, True),
        ("你叫Jarvis", None, True),
        ("我叫卡米尔", None, False),
        ("あなたの名前はJarvisです", None, True),
        ("네 이름은 Jarvis야", None, True),
        ("اسمك جارفيس", None, True),
        # Fait trop court pour que sa langue soit reconnue : celle du tour le range
        ("Te llamas Jarvis", "es", True),
        ("Te llamas Jarvis", None, False),
        ("Me llamo Camille", "es", False),
        # La langue du tour ne change rien à un fait en français
        ("Mon chat te ressemble", "es", False),
        ("Je m'appelle Camille", "es", False),
        ("Tu t'appelles Jarvis", "es", True),
        # Une consigne à l'impératif, sans « tú » ni « du » : gardée dans ses mots, elle
        # passait pour un fait sur lui
        ("Rispondimi sempre in inglese", None, True),
        ("Nenn mich ab jetzt Nico", None, True),
        ("Noem mij vanaf nu Sam", None, True),
        ("Seja sempre breve nas respostas", None, True),
        ("Всегда называй меня Саша", None, True),
        ("以后叫我小李", None, True),
        ("これからは英語で答えてください", None, True),
        ("앞으로 나를 민수라고 불러 줘", None, True),
        ("ناديني دائما باسم سامي", None, True),
        ("Chiamami Giulia", "it", True),
        # Ce qu'un autre lui dit, ce qu'il fait dans une langue : des faits sur lui
        ("Mi madre siempre me habla en inglés", None, False),
        ("Mio marito mi chiama sempre Giuli", None, False),
        ("Ich spreche mit meinen Kindern immer Englisch", None, False),
        ("Я всегда говорю с мамой по-русски", None, False),
        ("我每天用英语工作", None, False),
        ("私は毎日英語で仕事をしています", None, False),
    ],
)
def test_facts_about_the_assistant_in_the_other_languages(value, language, for_assistant):
    """« Te llamas Jarvis » était rangé avec les faits sur l'utilisateur :
    « ¿Cómo te llamas? » recevait « My_AI »."""
    assert is_assistant_fact(value, language) is for_assistant


def test_is_about_assistant_forwards_the_language_of_the_turn():
    fact = {"category": "general", "key": "Te llamas Jarvis", "value": "Te llamas Jarvis"}

    assert KnowledgeBaseManager.is_about_assistant(fact, "es") is True
    assert KnowledgeBaseManager.is_about_assistant(fact) is False


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        # Consigne pour l'IA : à la deuxième personne, comme le reste du prompt
        ("tu t'appelles Jarvis", "Tu t'appelles Jarvis"),
        ("ton nom est Jarvis", "Ton nom est Jarvis"),
        # Elle parle aussi de l'utilisateur (« me ») : citée comme sa demande
        ("tu dois toujours me répondre en anglais",
         "The user asked you: « tu dois toujours me répondre en anglais »"),
        # Fait sur l'utilisateur : à la troisième personne
        ("je m'appelle Nicolas", "L'utilisateur s'appelle Nicolas"),
        # Dans les dix autres langues, une consigne dans ses mots est citée comme sa
        # demande, à la première personne : nue, « mich » ne renvoyait plus à lui
        ("Nenn mich ab jetzt Nico",
         "The user asked you, speaking of themselves in the first person: «"
         " Nenn mich ab jetzt Nico »"),
        ("Rispondimi sempre in inglese",
         "The user asked you, speaking of themselves in the first person: «"
         " Rispondimi sempre in inglese »"),
        ("以后叫我小李",
         "The user asked you, speaking of themselves in the first person: «"
         " 以后叫我小李 »"),
        # Le nom qu'il veut qu'on lui donne : « Appelle-moi Nico désormais » devenait
        # « Appelle-l'utilisateur Nico désormais »
        ("Appelle-moi Nico désormais.", "L'utilisateur veut que tu l'appelles Nico"),
        ("désormais, appelle-moi Nico", "L'utilisateur veut que tu l'appelles Nico"),
        ("Call me Nico from now on.", "The user wants you to call them Nico"),
        # Une autre consigne à l'impératif est citée comme sa demande : « Tutoie-moi
        # désormais » devenait « Tutoie-l'utilisateur désormais »
        ("Tutoie-moi désormais.", "The user asked you: « Tutoie-moi désormais. »"),
        ("Réponds-moi toujours en une seule phrase.",
         "The user asked you: « Réponds-moi toujours en une seule phrase. »"),
        ("Ne me tutoie pas.", "The user asked you: « Ne me tutoie pas. »"),
        ("Arrête de me tutoyer.", "The user asked you: « Arrête de me tutoyer. »"),
        ("Write to me in English from now on.",
         "The user asked you: « Write to me in English from now on. »"),
        # Ce qui ne demande rien reste comme avant
        ("Ma mère m'appelle Nico.", "The user told you: « Ma mère m'appelle Nico. »"),
        ("Du heißt Jarvis", "Du heißt Jarvis"),
        ("Mi madre siempre me habla en inglés",
         "The user told you: « Mi madre siempre me habla en inglés »"),
    ],
)
def test_fact_for_prompt(value, shown):
    """« Retiens que tu t'appelles Jarvis » était confirmé par « C'est noté :
    tu t'appelles Jarvis », présenté comme un fait sur l'utilisateur."""
    assert fact_for_prompt(value) == shown


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("appelle-moi Nico", "L'utilisateur veut que tu l'appelles Nico"),
        # Court, « call me Nico » passait pour de l'italien et restait cité
        ("call me Nico", "The user wants you to call them Nico"),
        ("À partir de maintenant, appelle-moi Monsieur Dupont",
         "L'utilisateur veut que tu l'appelles Monsieur Dupont"),
        # Ce qui suit le nom sans rien en dire est laissé : le « désormais » gardé, la
        # réponse juste à « Comment je m'appelle ? » revenait moins souvent
        ("appelle-moi Jean-Pierre désormais.", "L'utilisateur veut que tu l'appelles Jean-Pierre"),
        ("call me Nico from now on, please!", "The user wants you to call them Nico"),
        # Un nom a sa majuscule : ce n'en est pas un
        ("appelle-moi demain", None),
        ("call me back", None),
        ("Appelle-moi Nico et tutoie-moi", None),
        ("je m'appelle Nico", None),
    ],
)
def test_name_to_call_them(value, shown):
    assert name_to_call_them(value) == shown


@pytest.mark.parametrize(
    ("value", "their_name"),
    [
        ("je m'appelle Nico", True),
        ("Je m'appelle Nicolas et j'habite à Lyon.", True),
        ("Mon prénom est Nico", True),
        ("mon nom c'est Nico", True),
        ("My name is Nico.", True),
        ("I'm called Nico", True),
        ("Appelle-moi Nico désormais.", True),
        # « Moi c'est Nico » se lisait comme un fait sans son nom : « Comment je m'appelle ? »
        # recevait « Je ne connais pas ton nom » ou « Je m'appelle My_AI »
        ("Moi c'est Nico.", True),
        ("Moi, c'est Nico.", True),
        ("On m'appelle Nico.", True),
        ("Tout le monde m'appelle Nico.", True),
        ("Je me nomme Nicolas.", True),
        ("Je me prénomme Nicolas.", True),
        ("Mon surnom est Nico.", True),
        ("Mon nom de famille est Gouy.", True),
        ("Mon prénom, c'est Nico.", True),
        ("My first name is Nicolas.", True),
        ("My nickname is Nico.", True),
        ("Everyone calls me Nico.", True),
        # Sans un nom après, avec sa majuscule
        ("Moi c'est pareil.", False),
        ("moi c'est le foot qui me plaît", False),
        ("On m'appelle demain pour le devis.", False),
        ("Tout le monde m'appelle quand il y a un souci.", False),
        ("je ne m'appelle pas Nico", False),
        ("Ma mère m'appelle Nico.", False),
        ("Mon fils s'appelle Paul.", False),
        ("appelle-moi demain", False),
        ("tu t'appelles Jarvis", False),
        ("j'habite à Lyon", False),
    ],
)
def test_gives_their_name(value, their_name):
    """L'exemple « 'comment je m'appelle ?' → 'Tu t'appelles...' » vient avec son nom."""
    assert gives_their_name(value) is their_name


@pytest.mark.parametrize(
    ("value", "their_name"),
    [
        ("Меня зовут Саша", True),
        ("Меня зовут Саша, я живу в Казани.", True),
        ("Моё имя — Саша.", True),
        ("мое имя Саша", True),
        ("Меня не зовут Саша", False),
        ("Моего сына зовут Артём.", False),
        ("Друзья зовут меня Шурой.", False),
        # Comment l'appeler : son nom (russian_name_to_call_them)
        ("Всегда называй меня Саша.", True),
        ("Называй меня Саша и говори со мной на ты", False),
        ("je m'appelle Nico", False),
    ],
)
def test_gives_their_russian_name(value, their_name):
    """L'exemple « 'Как меня зовут?' → 'Тебя зовут...' » vient avec son nom en russe."""
    assert gives_their_russian_name(value) is their_name


@pytest.mark.parametrize(
    "value, name",
    [
        ("Всегда называй меня Саша.", "Саша"),
        ("Зови меня Сашей", "Сашей"),
        ("Отныне зови меня просто Саша!", "Саша"),
        ("Называй меня Саша, пожалуйста.", "Саша"),
        ("С этого момента называй меня Саша", "Саша"),
        ("Называйте меня по имени Александр Сергеевич.", "Александр Сергеевич"),
        # Autre chose qu'un nom, ou en plus
        ("Называй меня Саша и говори со мной на ты", None),
        ("Называй меня на ты", None),
        ("Не называй меня Сашей", None),
        ("Меня зовут Саша", None),
        ("Всегда отвечай мне по-русски.", None),
        ("Appelle-moi Nico", None),
    ],
)
def test_russian_name_to_call_them(value, name):
    """Le nom qu'il demande en russe qu'on lui donne (« Всегда называй меня Саша »)."""
    assert russian_name_to_call_them(value) == name


def test_russian_name_to_call_them_is_a_fact_about_them():
    """Son nom, avec les faits sur lui, et ses mots cités ; la lecture de la mémoire la
    tient toujours pour une consigne (is_assistant_fact)."""
    fact = {"value": "Всегда называй меня Саша.", "key": "", "category": "general"}

    assert fact_for_prompt("Всегда называй меня Саша.") == (
        "The user's name is Саша: they told you « Всегда называй меня Саша. »")
    assert not KnowledgeBaseManager.is_about_assistant(fact)
    assert KnowledgeBaseManager.gives_their_russian_name(fact)
    assert is_assistant_fact("Всегда называй меня Саша.")
    # Une autre consigne russe, ou une consigne de nom dans une autre langue : inchangées
    assert fact_for_prompt("Отвечай мне кратко.") == (
        "The user asked you, speaking of themselves in the first person: « Отвечай мне кратко. »")
    assert fact_for_prompt("Nenn mich ab jetzt Nico.") == (
        "The user asked you, speaking of themselves in the first person: "
        "« Nenn mich ab jetzt Nico. »")


@pytest.mark.parametrize(
    ("value", "vous"),
    [
        ("Vouvoie-moi désormais.", True),
        ("Ne me tutoie pas.", True),
        ("Ne me tutoie plus.", True),
        ("tu dois toujours me vouvoyer", True),
        ("Pas de tutoiement.", True),
        ("Je n'aime pas qu'on me tutoie.", True),
        ("Tutoie-moi désormais.", False),
        ("Ne me vouvoie pas.", False),
        ("Arrête de me vouvoyer, tutoie-moi.", False),
        ("Tu peux me tutoyer.", False),
        # Dans le doute, rien : les exemples restent au tutoiement
        ("Avant tu me vouvoyais, tutoie-moi.", None),
        ("Vouvoie-moi au lieu de me tutoyer.", None),
        ("J'habite à Lyon.", None),
        ("tu t'appelles Jarvis", None),
    ],
)
def test_wants_vous(value, vous):
    """Le vouvoiement voulu fait passer les exemples des règles au « vous »."""
    assert wants_vous(value) is vous


@pytest.mark.parametrize(
    ("value", "language"),
    [
        ("tu dois toujours me répondre en anglais", "en"),
        ("you must always answer in English", "en"),
        ("je préfère qu'on parle en espagnol", "es"),
        ("réponds-moi en allemand", "de"),
        # L'utilisateur parle de lui, pas à l'IA
        ("je parle en anglais au travail", None),
        ("j'habite en France", None),
        ("tu dois me répondre en détail", None),
        ("tu t'appelles Jarvis", None),
        # Dans les dix autres langues, la consigne gardée dans ses mots
        ("Rispondimi sempre in inglese", "en"),
        ("Escríbeme siempre en inglés", "en"),
        ("Antworte mir ab jetzt immer auf Deutsch", "de"),
        ("Responda-me sempre em português", "pt"),
        ("Spreek voortaan Frans met mij", "fr"),
        ("Отныне отвечай мне только на русском", "ru"),
        ("从现在开始，请用中文回答我", "zh"),
        ("これからは英語で答えてください", "en"),
        ("앞으로는 영어로 대답해 줘", "en"),
        ("أجبني دائما بالإنجليزية", "en"),
        # Ce qu'il fait lui-même dans une langue, ou ce qu'un autre lui dit
        ("Mi madre siempre me habla en inglés", None),
        ("Respondo sempre aos clientes em inglês", None),
        ("我每天用英语工作", None),
        ("Llámame Nico de ahora en adelante", None),
    ],
)
def test_reply_language_instructions_are_recognized(value, language):
    assert reply_language(value) == language


@pytest.mark.parametrize(
    ("value", "spoken"),
    [
        ("tu t'appelles Jarvis", "je m'appelle Jarvis"),
        ("tu dois toujours me répondre en anglais", "je dois toujours te répondre en anglais"),
        ("tu dois toujours terminer tes réponses par « Bonne journée ! »",
         "je dois toujours terminer mes réponses par « Bonne journée ! »"),
        ("ton nom est Jarvis", "mon nom est Jarvis"),
        ("tu es mon assistant de cuisine", "je suis ton assistant de cuisine"),
        ("tu as le droit de me tutoyer", "j'ai le droit de te tutoyer"),
        ("tu ne m'as pas répondu", "je ne t'ai pas répondu"),
        ("tu t'es trompé hier", "je me suis trompé hier"),
        ("tu seras mon coach", "je serai ton coach"),
        # Les citations restent telles quelles
        ("tu dois me dire « tu as raison » quand c'est vrai",
         "je dois te dire « tu as raison » quand c'est vrai"),
        # Fait sur l'utilisateur : « je » devient « tu »
        ("je m'appelle Sophie", "tu t'appelles Sophie"),
        ("je ne suis pas allergique", "tu n'es pas allergique"),
        ("je me suis inscrit au club", "tu t'es inscrit au club"),
        ("j'ai deux enfants et ma fille s'appelle Léa",
         "tu as deux enfants et ta fille s'appelle Léa"),
        ("je veux que tu me tutoies", "tu veux que je te tutoie"),
        ("je serai à Paris lundi", "tu seras à Paris lundi"),
        # « je » sans verbe reconnu : aucune phrase plutôt qu'une phrase fausse
        ("je, Sophie, suis développeuse", None),
        # Ni l'un ni l'autre : rien à inverser
        ("La réunion d'équipe est le mardi", None),
        # Anglais : you ↔ I, your ↔ my, me → you ; seul « be » change de forme
        ("you must always answer in English", "I must always answer in English"),
        ("your name is Jarvis", "my name is Jarvis"),
        ("You are my cooking assistant", "I am your cooking assistant"),
        ("you're not allowed to use emojis", "I'm not allowed to use emojis"),
        ("You aren't my friend", "I'm not your friend"),
        ("you should always call me Nico", "I should always call you Nico"),
        ("you must tell me when I am wrong", "I must tell you when you are wrong"),
        ("you'll help me every Monday", "I'll help you every Monday"),
        ('you must always end your answers with "Have a nice day"',
         'I must always end my answers with "Have a nice day"'),
        ("you must always say thank you", "I must always say thank you"),
        ("I'm a developer", "you're a developer"),
    ],
)
def test_spoken_to_user(value, spoken):
    """La confirmation recopiait l'exemple à trous de la consigne : « Noté :
    je ferai X pour toutes mes futures réponses. »"""
    assert spoken_to_user(value) == spoken


@pytest.mark.parametrize(
    ("value", "confirmation"),
    [
        ("tu t'appelles Friday", "C'est noté : je m'appelle Friday."),
        ("Je suis Sophie Martin", "C'est noté : tu es Sophie Martin."),
        ("your name is Friday", "Noted: my name is Friday."),
        # « me » existe dans les deux langues : c'est bien de l'anglais
        ("you must always call me Nico", "Noted: I must always call you Nico."),
        ("La réunion d'équipe est le mardi", None),
        # Une consigne à l'impératif n'a pas de confirmation sûre : « C'est noté :
        # appelle-toi Nico. », « C'est noté : call te Nico. »
        ("appelle-moi Nico", None),
        ("call me Nico", None),
        # « C'est noté : Write to te in English from now on.. », « C'est noté : Ne te
        # tutoie pas.. », « C'est noté : Arrête de te tutoyer.. »
        ("Write to me in English from now on.", None),
        ("Talk to me like a friend.", None),
        ("Ne me tutoie pas.", None),
        ("Arrête de me tutoyer.", None),
    ],
)
def test_memorization_confirmation_in_the_language_of_the_fact(value, confirmation):
    assert memorization_confirmation(value) == confirmation


def test_memorization_confirmation_only_in_the_language_of_the_answer():
    """« C'est noté : je dois toujours te répondre en anglais. », recopié, répondait
    en français à la consigne même de répondre en anglais."""
    consigne = "tu dois toujours me répondre en anglais"

    assert memorization_confirmation(consigne, "en") is None
    assert memorization_confirmation(consigne, "fr") == (
        "C'est noté : je dois toujours te répondre en anglais."
    )
    assert memorization_confirmation("your name is Friday", "en") == "Noted: my name is Friday."
    assert memorization_confirmation("your name is Friday", "fr") is None


def test_informative_key_and_low_confidence_are_kept(kb):
    _add(kb, "person", "Paul Martin", day=1, key="manager")
    _add(kb, "preference", "VS Code", day=2, key="préférence: VS Code", confidence=0.7)

    lines = kb.format_facts(kb.select_facts("bonjour"))

    assert "- [preference] VS Code (confidence: 70%)" in lines
    assert "- [person] manager: Paul Martin" in lines


# ── Enregistrement depuis le chat ───────────────────────────────────────────


def test_remember_creates_a_conversation_fact(kb):
    fact_id, created = kb.remember("mon chat s'appelle Félix")

    fact = kb.get_all_facts()[0]
    assert created is True
    assert fact["id"] == fact_id
    assert fact["value"] == "mon chat s'appelle Félix"
    assert fact["source"] == "conversation"
    assert fact["category"] == "general"


def test_remember_twice_refreshes_instead_of_duplicating(kb):
    fact_id = _add(kb, "general", "Mon chat s'appelle Félix", day=1)

    same_id, created = kb.remember("mon chat s'appelle felix.")

    facts = kb.get_all_facts()
    assert (same_id, created) == (fact_id, False)
    assert len(facts) == 1
    assert facts[0]["updated_at"] > "2026-09-01T10:00:00"


def test_remember_unknown_category_falls_back_to_general(kb):
    kb.remember("Je travaille le mardi", category="personnel")

    assert kb.get_all_facts()[0]["category"] == "general"


def test_remember_refuses_an_empty_value(kb):
    with pytest.raises(ValueError):
        kb.remember("   ")


# ── Reconnaissance des demandes « retiens que… » ────────────────────────────


@pytest.mark.parametrize(
    ("message", "fact"),
    [
        ("Retiens que mon chat s'appelle Félix", "mon chat s'appelle Félix"),
        ("Retiens que mon chat s'appelle Félix. Quel temps fait-il ?", "mon chat s'appelle Félix"),
        ("Retiens que je débute en Python. Explique-moi les closures.", "je débute en Python"),
        # Les verbes du code ouvrent aussi une autre demande (la tâche entière était retenue)
        ("Retiens que j'utilise des f-strings. Ensuite, ajoute une fonction bonjour(nom).",
         "j'utilise des f-strings"),
        ("Retiens que les tests sont dans tests/. Lance-les avant de commiter.",
         "les tests sont dans tests/"),
        ("Remember that I use tabs. Then add a docstring to main().", "I use tabs"),
        # Un bloc « ceci : » garde ses consignes : il décrit souvent une procédure
        ("Retiens ceci : lance build.bat. Vérifie ensuite les logs.",
         "lance build.bat. Vérifie ensuite les logs"),
        ("Salut ! Retiens que je m'appelle Nicolas.", "je m'appelle Nicolas"),
        ("Salut, retiens que je m'appelle Nicolas", "je m'appelle Nicolas"),
        ("Merci, retiens que je préfère les réponses courtes !",
         "je préfère les réponses courtes"),
        ("Au fait, souviens-toi que je suis allergique aux arachides",
         "je suis allergique aux arachides"),
        ("N'oublie pas que ma fille s'appelle Léa, stp", "ma fille s'appelle Léa"),
        ("n’oublie pas qu'on se voit lundi à 14h", "on se voit lundi à 14h"),
        ("Mémorise ceci : le serveur de prod est srv-prod-01",
         "le serveur de prod est srv-prod-01"),
        ("Retiens ceci :\n- le port est 8080\n- l'utilisateur est admin",
         "- le port est 8080\n- l'utilisateur est admin"),
        ("Retiens : la réunion d'équipe est le mardi", "la réunion d'équipe est le mardi"),
        ("Retiens mon prénom : Nicolas", "mon prénom : Nicolas"),
        ("Tu peux retenir que je travaille chez Gaches Chimie ?",
         "je travaille chez Gaches Chimie"),
        ("Est-ce que tu peux retenir que je préfère le thé ?", "je préfère le thé"),
        ("Garde bien en tête que je code en Python", "je code en Python"),
        ("Prends note que mon manager s'appelle Paul", "mon manager s'appelle Paul"),
        ("Souviens-toi de ceci : mon numéro client est 4567", "mon numéro client est 4567"),
        ("Retiens que je préfère le thé, ok ?", "je préfère le thé"),
        # Une citation finale garde ses guillemets (le fait était tronqué
        # en « … par « Bonne journée »)
        ("Retiens que tu dois toujours terminer tes réponses par « Bonne journée ! »",
         "tu dois toujours terminer tes réponses par « Bonne journée ! »"),
        ("Retiens : « je suis Nicolas »", "je suis Nicolas"),
        ("Remember that my favourite colour is blue", "my favourite colour is blue"),
        ("Please keep in mind that I work remotely on Fridays", "I work remotely on Fridays"),
        # Un mot interrogatif sans « ? » : une procédure, un proverbe
        ("Retiens ceci : comment faire un café : moudre, filtrer, servir",
         "comment faire un café : moudre, filtrer, servir"),
        ("Retiens que qui dort dîne", "qui dort dîne"),
        # Un fait qui en remplace un autre
        ("Non, retiens plutôt que j'habite à Nantes", "j'habite à Nantes"),
        ("Remember instead that I live in Paris", "I live in Paris"),
    ],
)
def test_explicit_requests_are_recognized(message, fact):
    assert extract_remember_request(message) == fact


@pytest.mark.parametrize(
    "message",
    [
        "Je retiens que le projet est en retard",
        "Tu te souviens comment s'appelle mon chat ?",
        "Tu retiens tout ce que je dis ?",
        "Rappelle-moi ce qu'on a dit hier",
        "Retiens-le",
        "Retiens ça",
        "Retiens ce que je t'ai dit hier",
        # Consigne pour la tâche en cours, pas une information à garder
        "Écris une fonction de tri, et n'oublie pas que la liste peut être vide.",
        "Mémorise le contenu du fichier joint",
        "Do you remember that day?",
        "N'oublie pas de me rappeler demain",
        "Ne retiens pas ça",
        # Questions : se souvenir, pas retenir (« où j'habite » devenait un fait)
        "Souviens-toi : comment s'appelle mon chat ?",
        "Rappelle-toi : où j'habite ?",
        "Retiens ceci : quel est le code du portail ?",
        "",
    ],
)
def test_other_messages_are_not_requests(message):
    assert extract_remember_request(message) is None


def test_pasted_text_is_not_a_fact():
    assert extract_remember_request("Retiens ceci : " + "mot " * MAX_REMEMBERED_CHARS) is None


@pytest.mark.parametrize(
    ("message", "block"),
    [
        # Le bloc entier, consignes comprises : le modèle qui lit la demande le
        # découpait ou le reformulait
        ("Retiens ceci : lance build.bat. Vérifie ensuite les logs.",
         "lance build.bat. Vérifie ensuite les logs"),
        ("Mémorise : le serveur de prod est srv-prod-01, on déploie le jeudi",
         "le serveur de prod est srv-prod-01, on déploie le jeudi"),
        ("Au fait, retiens ceci : je suis végétarien. Tu as une recette ?",
         "je suis végétarien"),
        ("Remember this: my build command is make all", "my build command is make all"),
        # « que… » (le modèle lit quoi retenir), un renvoi, une question
        ("Retiens que mon chat s'appelle Félix", None),
        ("Retiens ça.", None),
        ("Retiens ça pour plus tard", None),
        ("Retiens ceci : quel est le code du portail ?", None),
        ("Je retiens ceci : rien", None),
        ("", None),
    ],
)
def test_remember_block(message, block):
    assert remember_block(message) == block


@pytest.mark.parametrize(
    ("message", "alone"),
    [
        ("Retiens que mon chat s'appelle Félix", True),
        ("Salut ! Retiens que je m'appelle Nicolas.", True),
        ("Tu peux retenir que je travaille chez Gaches Chimie ?", True),
        ("Retiens que je préfère le thé, ok ?", True),
        ("Retiens que mon chat s'appelle Félix. Merci !", True),
        ("Retiens ceci :\n- le port est 8080\n- l'utilisateur est admin", True),
        ("Retiens que mon chat s'appelle Félix. Quel temps fait-il ?", False),
        ("Retiens que je débute en Python. Explique-moi les closures.", False),
        ("Peux-tu m'expliquer les closures ? Retiens que je débute.", False),
        ("Explique-moi les closures. Retiens que je débute en Python.", False),
    ],
)
def test_message_that_only_asks_to_remember(message, alone):
    """Seule la demande de mémorisation : elle se confirme sans outils."""
    assert is_only_remember_request(message, extract_remember_request(message)) is alone
