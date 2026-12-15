"""
Mémoire de My_AI dans le chat (fenêtre et téléphone : AIEngine.process_query_stream),
comme dans la conversation Code (core/code_memory.py) : le modèle du chat lit ce
qu'un message change dans la mémoire, retenir, remplacer ou oublier.

  - Demande (« retiens que… », « oublie que… », « retiens plutôt que… ») : faite
    avant la réponse, qui la confirme (bloc MEMORY UPDATE du prompt, AIEngine).
  - Sans demande : ce qu'il dit de durable sur lui ou sur la façon dont il veut
    qu'on lui réponde (« j'habite à Lyon », « réponds-moi plus court ») est retenu,
    lu pendant la réponse, sans la retarder ; pas la langue ni la forme qu'il veut
    pour cette seule réponse (« explique-le en anglais, en trois phrases »), ni un
    remerciement ou un compliment (« merci, c'était très clair »). Un fait qu'il
    contredit est remplacé ; rien d'autre n'est supprimé.
  - Seul son message compte, jamais une page web, un fichier lu ni un résultat
    d'outil : le modèle n'a plus d'outil pour écrire dans la mémoire.

Ce qui est retenu va au chat (portée « chat »). Une demande d'oubli vise aussi les
faits du code, que la fenêtre Mémoire montre de même.
"""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.code_memory import (
    MemoryReader,
    MemoryUpdate,
    Reading,
    _clean_fact,
    apply_reading,
    rereader,
)
from core.knowledge_base_manager import (
    SCOPE_CHAT,
    SCOPE_PROJECT,
    asks_memory,
    content_words,
    extract_remember_request,
    fact_scope,
    is_assistant_fact,
    is_english,
    message_language,
    names_a_skill,
    project_name,
)
from core.memory_languages import (Part, gives_an_instruction, is_request, message_parts,
                                   says_lasting, says_thanks, word_count)
from utils.text_fold import fold

logger = logging.getLogger(__name__)

# Faits montrés au modèle qui lit le message (les plus récents)
_MAX_KNOWN_FACTS = 40
# Sans demande : un message de moins de trois mots (« ok merci ») n'est pas lu, ni
# un long texte collé, qui parle rarement de lui (et un article qui dit « j'habite
# à Paris » n'est pas lui)
_MIN_SPONTANEOUS_WORDS = 3
# Dans les dix autres langues, deux mots suffisent : « Я врач », « أنا طبيب », « Soy
# médico » disent sans verbe « être » ou sans « je » ce que « je suis médecin » dit en
# trois
_MIN_SPONTANEOUS_WORDS_ELSEWHERE = 2
_MAX_SPONTANEOUS_CHARS = 1500
# Sans demande, une consigne pour l'IA (« tu dois… ») tirée d'une demande du moment
# (_for_now) qui ne la dit pas durable est cette demande : « Je travaille de nuit, tu
# as des conseils pour dormir ? » donnait « tu dois me donner des conseils pour
# dormir » ; « Présente-moi Victor Hugo en anglais, en cinq lignes maximum. », « tu
# dois me présenter Victor Hugo en anglais en cinq lignes maximum ». Ce qui la dit
# durable :
_LASTING_RE = re.compile(
    r"(?<![\w'’])(?:toujours|jamais|d[ée]sormais|dor[ée]navant"
    r"|[àa]\s+partir\s+(?:de\s+maintenant|d['’]aujourd['’]hui|de\s+demain)"
    r"|d[èe]s\s+(?:maintenant|[àa]\s+pr[ée]sent)|[àa]\s+l['’]avenir|chaque\s+fois"
    r"|par\s+d[ée]faut|(?:toutes|dans)\s+(?:tes|vos)\s+r[ée]ponses|n(?:e\s+|['’])\w+\s+plus"
    r"|always|never|from\s+now\s+on|from\s+today|going\s+forward|henceforth|by\s+default"
    r"|every\s+time|each\s+time|(?:all|in)\s+your\s+(?:answers|replies|responses)"
    r"|any\s?more|no\s+longer)(?![\w'’])",
    re.IGNORECASE,
)
# Les verbes d'une demande, à l'impératif, dans le texte replié (fold : sans casse ni
# accents)
_REQUEST_VERBS = (
    r"explique|presente|raconte|decris|resume|traduis|redige|ecris|donne|dis|fais|montre"
    r"|liste|cite|compare|definis|calcule|cherche|trouve|propose|suggere|recommande"
    r"|conseille|prepare|cree|genere|invente|imagine|compose|corrige|reformule|simplifie"
    r"|detaille|developpe|analyse|aide|enumere|convertis|organise|planifie|choisis|indique"
    r"|envoie|lis|ouvre|verifie|transforme|reecris|parle|reponds|mets|utilise|evite"
    r"|explain|describe|present|tell|summari[sz]e|translate|write|give|list|name|define"
    r"|calculate|find|search|suggest|recommend|create|generate|make|show|draft|rewrite"
    r"|rephrase|simplify|outline|help|read|check|answer|reply|respond|speak|talk|say|use"
    r"|avoid"
)
# Une demande qui ouvre une phrase ou une proposition : un verbe à l'impératif
# (« explique-moi… », « présente… », « summarize… ») ou une demande polie (« peux-tu… »,
# « j'aimerais… », « can you… »)
_REQUEST_OPENING_RE = re.compile(
    r"(?:^|[.!?;:,\n])\s*(?:(?:et|puis|ensuite|alors|maintenant|bon|ok|okay|stp|svp|now"
    r"|then|and|also|so|please)[\s,]+)*"
    r"(?P<request>(?:peux|pourrais|veux|voudrais)[- ]tu|tu\s+(?:peux|pourrais)"
    r"|est-ce\s+que\s+tu|j['’]aimerais|je\s+voudrais|je\s+veux|j['’]ai\s+besoin"
    r"|il\s+me\s+faut|merci\s+de|(?:can|could|would|will)\s+you|i['’]d\s+like"
    rf"|i\s+would\s+like|i\s+want|i\s+need|please|{_REQUEST_VERBS})(?![\w'’])"
)
# Un fait qui n'est que la demande recopiée (« donne-moi la recette des crêpes en
# version très courte ») ; pas « je veux apprendre le japonais », qu'il dit de lui
_REQUEST_FACT_RE = re.compile(rf"(?:{_REQUEST_VERBS})(?![\w'’])")
_SENTENCE_END_RE = re.compile(r"[.!?\n]")
# Les mots d'une demande qui ne disent que la façon de répondre : sa langue, sa
# longueur, sa forme, et les verbes d'une consigne ou d'une demande polie (« réponds »,
# « fais », « peux-tu »). « Réponds-moi en anglais », « Fais des réponses courtes »,
# « Tutoie-moi » n'ont qu'eux ; « Présente-moi Victor Hugo en anglais » a d'autres
# mots : une tâche (_asks_a_task)
_FORM_WORDS = frozenset(content_words(
    "réponds répondre réponde parle parler écris écrire écrive fais faire donne donner dis "
    "dire mets mettre utilise utiliser évite éviter arrête arrêter garde garder continue "
    "continuer emploie employer tutoie tutoyer vouvoie vouvoyer appelle appeler sois "
    "peux pourrais veux voudrais aimerais besoin faut merci plaît stp svp "
    "réponse court courte bref brève concis concise long longue phrase mot ligne point "
    "paragraphe puce liste simple simplement clair claire clairement précis précise "
    "détaillé détaillée formel formelle familier familière poli polie émoji smiley "
    "majuscule minuscule markdown tableau maximum minimum version façon manière style "
    "langue langage plus moins sans très trop assez peu bien mieux encore juste seulement "
    "uniquement fois chaque moment maintenant ici "
    "français française anglais anglaise espagnol espagnole allemand allemande italien "
    "italienne portugais portugaise néerlandais néerlandaise russe chinois chinoise "
    "japonais japonaise coréen coréenne arabe "
    "deux trois quatre cinq six sept huit neuf dix seul seule unique "
    "answer reply respond response speak talk write make give say use avoid stop keep call "
    "can could would will like want need please thank thanks "
    "short shorter brief briefly concise concisely long longer sentence word line bullet "
    "point paragraph list simple simply plain clear clearly detailed detail formal casual "
    "informal polite emoji caps uppercase lowercase table format style tone language "
    "english french spanish german italian portuguese dutch russian chinese japanese "
    "korean arabic one two three four five six seven eight nine ten single just only very "
    "more less now time here way also then too about with from into"
))
# Son nom ou celui de l'IA vaut d'office au-delà du message : « tu t'appelles Jarvis »,
# « ton nom est Jarvis », « tu dois m'appeler Nico » (sauf tiré d'une question :
# « comment tu t'appelles ? »). Pas « le nom de trois fleuves », d'une demande
_NAME_RE = re.compile(
    r"(?<![\w'’])(?:[mt]['’]appel\w*|appel\w*[- ]moi|(?:ton|mon|votre)\s+(?:nom|pr[ée]nom"
    r"|surnom)|(?:your|my)\s+(?:name|nickname)|call\s+(?:me|you)"
    r"|(?:you\s+are|you['’]re)\s+called)(?![\w'’])",
    re.IGNORECASE,
)
# Dans les dix autres langues, le modèle écrit en français ce qu'il retient, et ce qu'il
# dit de lui souvent à la deuxième personne (« tu travailles de nuit »), que ses mots
# remplacent ensuite (_in_his_words). Une consigne y prend ces tournures-là (« tu dois
# toujours me répondre en anglais », « tu veux que je t'explique… »), et la demande du
# moment celle-ci : « du me demandes des explications en anglais », de « Erkläre mir auf
# Englisch in drei Sätzen, was eine Vektordatenbank ist. » (le « du » de l'allemand)
_INSTRUCTION_RE = re.compile(
    r"^(?:tu\s+(?:dois|devras|devrais|veux\s+que\s+je|voudrais\s+que\s+je"
    r"|aimerais\s+que\s+je|pr[ée]f[èe]res\s+que\s+je)|(?:tu|du)\s+me\s+demandes?"
    r"|you\s+(?:must|should|have\s+to|want\s+me\s+to|(?:are\s+)?ask(?:ing)?\s+me))"
    r"(?![\w'’])",
    re.IGNORECASE,
)
# Sans demande, ni code ni mot de passe (« le code de mon casier est le 4815 ») : il
# dira « retiens ça » s'il veut qu'on les garde. Le lecteur retenait ceux d'un message
# sans autre fait connu (un casier, un digicode, le mot de passe du wifi) ; le lui
# interdire dans sa consigne déplaçait ses autres réponses (« tu dois me donner des
# conseils pour dormir », de « je travaille de nuit, tu as des conseils pour
# dormir ? »). « Je code en Python », « j'écris du code propre » et un code postal
# restent
_SECRET_RE = re.compile(
    r"(?<![\w'’])(?:mots?\s+de\s+passe|digicodes?|passwords?|passcodes?|pin"
    r"|(?:le|la|les|mon|ma|mes|ton|ta|tes|son|sa|ses|un|ce|cet|l['’])\s*codes?"
    r"(?!\s+postal)"
    # Les mots de passe des dix autres langues (core/memory_languages.py)
    r"|contrase[ñn]as?|passw[öo]rter|passwort|kennw[öo]rter|kennwort|senhas?"
    r"|wachtwoord(?:en)?|парол(?:ь|и|я|ем)|كلمة\s+(?:المرور|السر)|كلمات\s+المرور"
    r")(?![\w'’])"
    r"|密码|密碼|口令|パスワード|暗証番号|비밀번호|패스워드",
    re.IGNORECASE,
)
# Ce qu'il dit de lui, le modèle l'écrivait parfois à la deuxième personne, en
# reprenant le « tu » de sa question : « tu travailles de nuit » de « Je travaille de
# nuit, tu as des conseils pour dormir ? », « tu parles couramment espagnol » de « Je
# parle couramment espagnol. Tu me conseilles un roman en espagnol ? ». Le fait
# passait pour une consigne pour l'IA, écartée d'une question : il est repris de son
# message (_in_own_words). Sujet du fait, et ce qui lui répond dans le message
_PERSONS = (
    (re.compile(r"(?:tu\b|t['’])", re.IGNORECASE),
     re.compile(r"(?<![\w'’])(?:je\b|j['’])", re.IGNORECASE)),
    (re.compile(r"(?:ton|ta|tes)\b", re.IGNORECASE),
     re.compile(r"(?<![\w'’])(?:mon|ma|mes)\b", re.IGNORECASE)),
)
_SECOND_PERSON_WORD_RE = re.compile(r"(?<![\w'’])(?:(?:tu|te|toi|ton|ta|tes)\b|t['’])",
                                    re.IGNORECASE)
_CLAUSE_END_RE = re.compile(r"[.!?;:,()\[\]«»\"“”\n]+")
# Sans demande, ce qu'il cherche est sa demande du moment, même sans « ? » : de « Je
# cherche un roman en espagnol pour ma sœur. », le modèle retenait « je cherche un
# roman en espagnol pour ma sœur », ou en tirait « ma sœur aime les romans en
# espagnol ». Rien de ce qui vient de cette partie du message n'est retenu ; ce qu'il
# dit à côté (« …pour ma sœur, qui vit à Madrid ») reste (_from_a_search). « Je cherche
# à… » (j'essaie de) n'est pas une recherche. En anglais aussi, depuis que le modèle
# écrit en anglais ce qu'en dit un message anglais : « I'm looking for a birthday gift
# for my sister. » était retenu tel quel (4 fois sur 4)
_SEARCH_RE = re.compile(
    r"(?<![\w'’])(?:(?:je|on)\s+(?:re)?cherche|nous\s+(?:re)?cherchons)\b(?!\s+[àa]\s)"
    r"|(?<![\w'’])[àa]\s+la\s+recherche\s+d"
    r"|(?<![\w'’])(?:i['’]m|i\s+am|we['’]re|we\s+are)\s+(?:looking|searching|hunting)\s+for\b",
    re.IGNORECASE,
)
# De même, le besoin d'une chose, dit dans une demande du moment (_for_now), est cette
# demande : « I need a recipe for tonight's dinner. » était retenu tel quel (4 fois sur
# 4). Pas un besoin de faire (« I need to wear glasses to read », « j'ai besoin de porter
# des lunettes »). Dans le texte replié (fold)
_NEED_RE = re.compile(
    r"^(?:i\s+(?:really\s+|just\s+)?need|il\s+me\s+faut"
    r"|j['’]ai\s+(?:juste\s+|vraiment\s+)?besoin\s+(?:d['’]une?|du|des|de\s+la))"
    r"(?![\w'’])(?!\s+to(?![\w'’]))"
)
# Et ce qui ne vaut que pour l'instant (« je suis fatigué ce soir ») : « I am at the
# airport », de « I'm at the airport right now, what can I do for two hours? », était
# retenu (4 fois sur 4), comme « I am having a job interview today », de « Today I have a
# job interview, any last tips? ». Un fait tiré d'une partie du message qui le dit du
# moment (_for_the_moment), dans le texte replié. Pas « aujourd'hui », qui dit aussi « de
# nos jours » (« aujourd'hui, je suis à la retraite »)
_MOMENT_RE = re.compile(
    r"(?<![\w'’])(?:tonight|today|this\s+(?:morning|afternoon|evening)|right\s+now"
    r"|at\s+the\s+moment|ce\s+soir|ce\s+matin|cet\s+apres-midi|en\s+ce\s+moment)(?![\w'’])"
)
# Sans demande, un remerciement, un compliment ou un simple accusé de réception ne dit
# rien à retenir : « Merci beaucoup, c'était très clair ! », « C'est toujours un plaisir de
# discuter avec toi. », « Thanks, that helps a lot! ». Quand rien n'était encore retenu, le
# vrai modèle en recopiait le compliment (« c'est toujours un plaisir de discuter avec
# toi ») ou l'exemple de sa consigne (« tu dois toujours me tutoyer »). Une proposition
# faite de ces seuls mots (texte replié par fold) en est un (_thanks_part) ; pas un fait
# sur lui, qui a toujours un mot à lui (« Ma femme est super sympa »), ni une consigne
# (« Sois toujours aussi clair »). Les dix autres langues : memory_languages.says_thanks
_THANKS_WORDS = (
    # Remercier, saluer
    r"(?:un\s+grand\s+|mille\s+)?mercis?(?:\s+(?:beaucoup|bien|infiniment|encore|mille\s+fois"
    r"|a\s+toi|a\s+vous))*|je\s+te\s+remercie|je\s+vous\s+remercie"
    r"|(?:pour|de)\s+(?:ta|votre|ton|tes|vos|cette|ces|la|les|l')\s*(?:reponses?|aide"
    r"|explications?|conseils?|patience|temps|travail|precisions?|infos?|informations?|idees?)"
    r"|pour\s+(?:tout|ca|cela)|salut|bonjour|bonsoir"
    r"|thanks?(?:\s+(?:you|u|a\s+lot|a\s+bunch|a\s+ton|so\s+much|very\s+much|again))*"
    r"|many\s+thanks|thx|tysm|ty|cheers|much\s+appreciated|appreciated"
    r"|(?:i\s+)?(?:really\s+)?appreciate\s+(?:it|that|this|your\s+help|the\s+help)"
    r"|for\s+(?:the|your|this|that|all\s+the|all\s+your)\s+(?:help|answers?|explanations?"
    r"|replies|reply|time|tips?|advice|info|information|patience|effort|support)"
    r"|for\s+(?:everything|that|this)|hello|hi|hey"
    # Ce qu'il dit de la réponse, ou de l'IA
    r"|c'est|c'etait|c'etaient|ce\s+sont|ca|cela|tout|est|etait|sont|etaient|a\s+ete|ont\s+ete"
    r"|tres|vraiment|super|hyper|ultra|tellement|si|trop|toujours|bien|tout\s+a\s+fait"
    r"|absolument|franchement|carrement|encore|beaucoup|enormement|pile|exactement"
    r"|claire?s?|limpides?|parfaite?s?|parfaitement|geniale?s?|top|nickel|impec(?:cable)?s?"
    r"|excellente?s?|utiles?|pratiques?|interessante?s?|formidables?|extra|incroyables?|cool"
    r"|chouettes?|sympa|efficaces?|rapides?|precise?s?|complete?s?|bravo|magnifiques?"
    r"|superbes?|bien\s+(?:explique|vu|joue)|bonne?s?|belles?|beaux?|jolie?s?"
    r"|(?:ca|cela|tu|vous)\s+m'(?:aides?|aidez|a|as|avez)(?:\s+(?:bien|beaucoup|vraiment))*"
    r"(?:\s+(?:aide|servi|ete\s+utile|rendu\s+service))?|ca\s+aide"
    r"|tu\s+es|t'es|vous\s+etes|tu\s+as\s+ete|vous\s+avez\s+ete|le\s+meilleur|la\s+meilleure"
    r"|un\s+(?:genie|crack|chef|amour|ange)|(?:un|quel|que\s+du)\s+(?:plaisir|bonheur)|plaisir"
    r"|de\s+(?:discuter|parler|echanger)\s+avec\s+(?:toi|vous)"
    r"|(?:tes|ta|ton|vos|votre|une|des|cette)\s+(?:reponses?|explications?|conseils?|aide)"
    r"|reponses?|explications?|(?:exactement|pile)\s+ce\s+qu'il\s+(?:me\s+)?fallait"
    r"|ce\s+que\s+je\s+(?:voulais|cherchais)"
    r"|that's|that\s+is|that\s+was|it's|it\s+is|it\s+was|this\s+is|this\s+was|that|it|this"
    r"|is|was|were|are|everything|all|so|very|really|extremely|truly|totally|always|just"
    r"|quite|pretty|incredibly|again|indeed|definitely"
    r"|great|perfect|perfectly|awesome|amazing|excellent|brilliant|fantastic|wonderful|nice"
    r"|neat|helpful|useful|clear|crystal\s+clear|informative|interesting|insightful"
    r"|spot\s+on|exactly|good|fast|quick|thorough|superb|impressive|incredible|outstanding"
    r"|lovely|(?:helps|helped)(?:\s+(?:me|a\s+lot|so\s+much|a\s+ton|tons))*|a\s+lot|so\s+much"
    r"|a\s+ton|lots|you|you're|you\s+are|you've\s+been|you\s+have\s+been|the\s+best"
    r"|a\s+(?:lifesaver|star|genius|legend)|(?:give|gives|gave)(?:\s+me)?"
    r"|answers?|explanations?|responses?|replies"
    r"|(?:your|the|such|an?)\s+(?:answers?|explanations?|responses?|replies|help|advice|work"
    r"|job)|(?:good|great|nice)\s+(?:job|work)|well\s+(?:done|explained)|nicely\s+done"
    r"|(?:i\s+)?love\s+it|exactly\s+what\s+i\s+(?:needed|wanted|was\s+looking\s+for)"
    r"|(?:always\s+)?a\s+pleasure"
    # Accuser réception
    r"|ok|okay|d'accord|dac|compris|j'ai\s+compris|je\s+comprends|c'est\s+compris|entendu|vu"
    r"|je\s+vois|ah|oh|bon|ben|alors|eh\s+bien|oui|c'est\s+note|note|ca\s+marche|ca\s+roule"
    r"|ca\s+me\s+va|c'est\s+bon|(?:that\s+)?makes\s+sense|(?:i\s+)?got\s+it|i\s+see"
    r"|understood|i\s+understand|alright|all\s+right|sure|fine|noted|sounds\s+good|yes|yeah"
    r"|yep|wow|now|maintenant|mieux|explained"
)
_THANKS_RE = re.compile(rf"(?:(?:{_THANKS_WORDS})(?:\s+|$))+")
_THANKS_PUNCTUATION_RE = re.compile(r"[^\w'\s-]+")
# Les parties d'un message : ses propositions, et ce que relient « et », « mais »,
# « qui »…
_PART_RE = re.compile(r"[.!?;:,()\[\]«»\"“”\n]+|\s(?:et|mais|car|donc|qui|parce\s+que|puisque)\s",
                      re.IGNORECASE)
# Sans demande, une consigne pour l'IA, le modèle l'écrit dans la tournure que lui
# demande sa consigne (« tu dois toujours me répondre en anglais »), et en français
# même d'un message anglais : « Réponds-moi en anglais » n'en avait qu'un mot sur
# quatre, « Always answer me in English » aucun, et la moitié au moins devait venir du
# message (apply_reading). Une consigne n'en est pas moins dite (_instruction_said) si
# le message s'adresse à l'IA (_ADDRESSED_RE, _WISH_RE, _IMPERATIVE_RE) sans être une
# demande du moment (_for_now), et que chaque mot du fait, hors de cette tournure
# (_FRAME_WORDS), y est : le même mot à sa forme près (« tutoyer », « tutoie » :
# _same_root), ou le même sens dans la façon de répondre (_SAME_MEANING : « answer »,
# « répondre »). Un détail qu'il invente (« en français », ajouté à « réponses
# courtes ») ne passe pas, ni ce qu'il dit d'un autre (« Ma femme me parle toujours en
# italien »). Sur le vrai my_ai, deux listes de faits par message : 32 consignes
# durables gardées sur 32 (11 avant), 35 sur 40 dans des tournures écrites à part (15
# avant) ; demandes du moment, faits et messages sans rien à retenir comme avant
_FRAME_WORDS = frozenset(content_words(
    "dois doit devras devrais toujours jamais désormais dorénavant plus chaque fois "
    "maintenant partir aujourd'hui manière façon forme sous"))
# Ses tournures pour la même chose : « tu dois toujours me répondre en quelques mots »,
# de « Désormais, fais-moi des réponses courtes. »
_FRAME_IDIOMS = ((re.compile(r"(?<![\w'’])(?:en\s+quelques\s+mots|in\s+a\s+few\s+words)"
                             r"(?![\w'’])", re.IGNORECASE), "brièvement"),)
# Une négation, dans le fait comme dans le message (texte replié). Un fait négatif
# (« tu dois ne jamais utiliser d'émojis », « tu dois toujours éviter d'utiliser des
# émojis ») prend ses mots dans ce que le message nie (« Dorénavant, n'utilise plus
# d'émojis »), un fait affirmatif dans ce qu'il ne nie pas : pas « tu dois toujours me
# vouvoyer » de « Arrête de me vouvoyer, tutoie-moi. » (_POLARITY_PART_RE : ses parties)
_NEGATION_RE = re.compile(
    r"(?<![\w'’])(?:n(?:e\s+|['’])(?:[\w'’]+\s+){0,2}(?:plus|jamais|pas|aucune?|rien)|jamais"
    r"|pas|sans|arrete\w*|evite\w*|never|not|no|don['’]?t|stop\w*|without|avoid\w*)(?![\w'’])"
)
_POLARITY_PART_RE = re.compile(r"[.!?;:,()\[\]«»\"“”\n]+|\s(?:et|mais|ou|and|but|or)\s",
                               re.IGNORECASE)
# Le verbe d'un fait négatif, qu'aucun mot du message ne reprend : sa négation le dit
_AVOID_WORDS = frozenset(content_words("éviter avoid"))
# Les mots de même sens, en français et en anglais, dans la façon de répondre : ce
# qu'une consigne peut dire. Rien d'autre ne se traduit
_SAME_MEANING = tuple(tuple(content_words(group)) for group in (
    "répondre réponse answer reply replie respond response",
    "parler speak talk",
    "écrire write",
    "appeler appelle nom prénom surnom name nickname call called",
    "court courte bref brève brièvement concis concise concisement succinct short shorter "
    "brief briefly concisely",
    "long longue détaillé détaillée détail développé detailed detail longer",
    "émoji émoticône smiley emoji emoticon",
    "utiliser employer mettre mets use using",
    "éviter arrêter avoid stop",
    "phrase sentence",
    "mot word",
    "ligne line",
    "paragraphe paragraph",
    "puce bullet",
    "liste list",
    "moins maximum under less fewer",
    "tableau table",
    "simple simplement simply plain",
    "clair clairement clear clearly",
    "formel formelle poli polie formal polite",
    "familier familière casual informal",
    "deux two", "trois three", "quatre four", "cinq five", "sept seven", "huit eight",
    "neuf nine", "dix ten",
    "anglais anglaise english", "français française french", "espagnol espagnole spanish",
    "allemand allemande german", "italien italienne italian",
    "portugais portugaise portuguese", "néerlandais néerlandaise dutch", "russe russian",
    "chinois chinoise chinese", "japonais japonaise japanese", "coréen coréenne korean",
    "arabe arabic",
))
# Le message s'adresse à l'IA : la deuxième personne (« tu t'appelles », « ton nom »,
# « dans tes réponses », « your name »), « réponds-moi », « appelle-toi » ; un souhait
# (« je veux que… », « je préfère des réponses détaillées ») ; ou un impératif qui ouvre
# une proposition, après « désormais », « toujours », « ne »… (texte replié par fold)
_ADDRESSED_RE = re.compile(
    r"(?<![\w'’])(?:tu|te|toi|ton|ta|tes|vous|votre|vos|you|your|yours)(?![\w'’])"
    r"|(?<![\w'’])t['’]|\w-(?:moi|toi)(?![\w'’])",
    re.IGNORECASE,
)
_WISH_RE = re.compile(
    r"(?<![\w'’])(?:je\s+(?:veux|voudrais|prefere|souhaite|souhaiterais|aimerais)"
    r"|j['’]aimerais|i\s+(?:want|would\s+like|prefer)|i['’]d\s+(?:like|prefer))(?![\w'’])"
)
_IMPERATIVE_RE = re.compile(
    r"(?:^|[.!?;:,\n])\s*(?:(?:desormais|dorenavant|a\s+partir\s+(?:de\s+maintenant"
    r"|d['’]aujourd['’]hui|de\s+demain)|maintenant|toujours|jamais|alors|et|puis|stp|svp"
    r"|always|never|please|from\s+now\s+on|from\s+today|now|and|so|then|ne|n['’])[\s,]*)*"
    r"(?:reponds|parle|ecris|fais|sois|soyez|tutoie|vouvoie|appelle|arrete|garde|continue"
    r"|emploie|evite|mets|utilise|dis|donne|answer|reply|respond|speak|talk|write|call|keep"
    r"|use|avoid|stop|be|make|give|say)(?![\w'’])"
)

_CHAT_ASKED_SYSTEM = (
    "You keep the memory of My_AI, a personal assistant. The user's last message "
    "asks you to remember, replace or forget something: "
    "say what.\n"
    "\n"
    "Answer only with a JSON object: {\"remember\": [\"…\"], \"forget\": [numbers]}.\n"
    "\n"
    "remember: the pieces of information to remember, one sentence each.\n"
    "- If they refer to a piece of information from the « Already remembered » list, copy "
    "it exactly as it is written there.\n"
    "- If they refer to something else that comes before (« retiens ça », « garde ça en "
    "tête »), write it as they would say it. In the assistant's messages, « tu » means "
    "the user: write « je ».\n"
    "- Otherwise, keep their words and their grammatical person: « je… » when they talk "
    "about themselves, « tu… » for an instruction they give you (« tu dois me répondre en "
    "anglais »).\n"
    "- Never what they ask you to do now (« cherche la météo », « écris un "
    "poème »), even written as already done. Never answer in their place.\n"
    "\n"
    "forget: the numbers of the pieces of information in « Already remembered » that they "
    "ask to forget, or that their new information replaces (the new one then goes in "
    "remember). No other number.\n"
    "\n"
    "Empty lists if there is nothing to remember or to forget.\n"
    "\n"
    "Examples, with « 1. (chat) j'habite à Lyon » in « Already remembered »:\n"
    "- « non, retiens plutôt que j'habite à Nantes » → {\"remember\": [\"j'habite à "
    "Nantes\"], \"forget\": [1]}\n"
    "- « oublie où j'habite » → {\"remember\": [], \"forget\": [1]}\n"
    "- « retiens que mon frère s'appelle Paul et écris-lui un poème » → {\"remember\": "
    "[\"mon frère s'appelle Paul\"], \"forget\": []}"
)

_CHAT_SPONTANEOUS_SYSTEM = (
    "You keep the memory of My_AI, a personal assistant. Read the user's last "
    "message: do they say something lasting about themselves (their name, the people "
    "close to them, their job, where they live, their tastes, their habits) or about the "
    "way they want you to answer them from now on (language, tone, length, your name)? "
    "« je m'appelle Camille », « mon chat s'appelle Félix », « je suis végétarien », "
    "« réponds-moi toujours en anglais ».\n"
    "\n"
    "Answer only with a JSON object: {\"remember\": [\"…\"], \"forget\": [numbers]}.\n"
    "\n"
    "remember: these lasting pieces of information, one sentence each, written as they "
    "would say it: « je… », « mon… » when they talk about themselves; « tu dois… » for an "
    "instruction they give you for all your answers. Nothing else: neither what they ask "
    "you to do now (« cherche… », « écris… », « explique… »), nor the language, the length "
    "or the form they want for this answer only (« explique-le en anglais », « en trois "
    "phrases »), nor a question, nor what only holds for the moment (« je suis fatigué ce "
    "soir »), nor what a text they paste or a page they quote says, nor a general piece of "
    "information about the world. When in doubt, nothing.\n"
    "\n"
    "forget: the numbers of the pieces of information in « Already remembered » that "
    "their message contradicts and replaces; the new one then goes in remember. No other "
    "number.\n"
    "\n"
    "Most messages contain nothing to remember: {\"remember\": [], "
    "\"forget\": []}."
)
# Pour un message en anglais (is_english), ce qu'il dit de lui en anglais. Avec les seuls
# « je… », « mon… », le modèle l'écrivait en français (« ma femme s'appelle Sarah », de
# « My wife Sarah and I just moved to Boston. »), et la règle des mots du message
# (_grounded) l'écartait : rien n'était retenu. Même quand ce qui est déjà retenu est en
# français, que le modèle suivait sinon (« je suis allergique aux arachides », de « I'm
# allergic to peanuts… »). Sonde de 18 faits dits en anglais, 4 fois chacun : 20 retenus
# sur 72 avant, 72 ainsi ; « for a message in English » seul : 56 (« je suis
# végétarien », recopié de cette consigne). Un exemple anglais parmi les échanges : 31
# sur 52, et « Où j'habite ? » retenait « je habite à Lyon ». Donnée à tout message, elle
# faisait écrire « my dog is named Rex » de « J'ai un chien qui s'appelle Rex. », avec
# trois faits en anglais déjà retenus
_CHAT_ENGLISH_SYSTEM = _CHAT_SPONTANEOUS_SYSTEM.replace(
    "would say it: « je… », « mon… » when they talk about themselves;",
    "would say it, in English if their message is in English, even when « Already "
    "remembered » is in French: « je… », « mon… » when they talk about themselves "
    "(« I… », « my… » in English);")
# Ses exemples, lus comme des échanges (faits connus, message, réponse) avant le vrai
# message (MemoryReader.SPONTANEOUS_EXAMPLES). Écrits dans la consigne, sous « with
# « 1. (chat) j'habite à Lyon » in « Already remembered » », ils se confondaient avec la
# vraie liste : dès qu'un fait était connu, le modèle ne retenait presque plus rien
# (« je travaille de nuit », pourtant son premier exemple, avec « j'habite à
# Toulouse » retenu). Sonde de 72 cas tenus à l'écart des exemples, deux fois
# chacun, jugés après les filtres d'update et d'apply_reading : informations
# durables retenues 24 fois sur 96 avant, 74 avec, sans rien retenir des messages
# qui n'en donnent pas (38 sur 40 avant, 40 avec)
_CHAT_SPONTANEOUS_EXAMPLES = (
    ((("chat", "j'aime le jazz"),), "je suis kiné, tu connais des étirements pour le dos ?",
     {"remember": ["je suis kiné"], "forget": []}),
    # Une langue qu'il parle. Sans lui, dès qu'un fait était connu, le modèle n'en
    # retenait presque aucune (« je parle couramment espagnol » : 4 fois sur 16), ou
    # recopiait la consigne de l'exemple « réponds-moi en anglais ». Une adresse parmi les
    # faits connus : avec un seul fait (« j'ai deux enfants »), il proposait de retirer
    # « j'habite à Toulouse » chaque fois qu'il retenait autre chose
    ((("chat", "j'habite à Lille"), ("chat", "j'ai deux enfants")),
     "je parle couramment le russe, tu me conseilles un film russe ?",
     {"remember": ["je parle couramment le russe"], "forget": []}),
    ((("chat", "j'habite à Lyon"),), "j'ai déménagé à Nantes le mois dernier",
     {"remember": ["j'habite à Nantes"], "forget": [1]}),
    # Même sujet, rien de contredit : sans lui, le modèle proposait de retirer un fait
    # sans rapport pour 21 informations retenues sur 96, 13 avec
    ((("chat", "j'ai un chat qui s'appelle Moka"),), "j'ai aussi un chien, il s'appelle Rex",
     {"remember": ["j'ai un chien qui s'appelle Rex"], "forget": []}),
    # Une consigne dite durable, puis une langue et une longueur voulues pour une seule
    # réponse. L'exemple était « à partir de maintenant, réponds-moi en anglais » : le
    # modèle en recopiait la réponse dès qu'un message nommait une langue (« Explain in
    # English, in three sentences, what a vector database is. » : « tu dois toujours me
    # répondre en anglais » 10 fois sur 16 listes de faits connus, 4 ainsi ; demandes du
    # moment, toutes langues : une consigne proposée pour 26 sur 48, 17). Ce qu'il en
    # propose encore, _for_now l'écarte
    ((), "à partir de maintenant, tutoie-moi",
     {"remember": ["tu dois toujours me tutoyer"], "forget": []}),
    ((("chat", "je fais du piano"), ("chat", "ma fille s'appelle Inès")),
     "décris-moi les pyramides d'Égypte en espagnol, en deux phrases",
     {"remember": [], "forget": []}),
    ((("chat", "j'habite à Lyon"),), "quel temps fera-t-il à Nantes demain ?",
     {"remember": [], "forget": []}),
)


# Sans demande, dans les dix autres langues : ce qu'il a retenu, écrit en français, est
# repris des parties du message qui le disent (_in_his_words). Le modèle n'écrit que
# des numéros : les mots sont ceux du message
_CHAT_PARTS_SYSTEM = (
    "You keep the memory of My_AI, a personal assistant. Pieces of information were "
    "drawn from the user's message, written in another language, and were written in "
    "French. For each one, say which parts of their message say it.\n"
    "\n"
    "Answer only with a JSON object, one key per piece of information: {\"1\": [numbers], "
    "\"2\": [numbers]}. An empty list for a piece of information that none of these parts "
    "says."
)


def _parts_prompt(message: str, said: Sequence[str], facts: Sequence[str]) -> str:
    """Ce que le modèle lit pour dire quelles parties du message disent chaque fait."""
    if len(message) > 4000:
        message = message[:4000] + "…"
    lines = ["Their message:", message, "", "Its parts:"]
    lines.extend(f"{number}. {text}" for number, text in enumerate(said, 1))
    lines += ["", "Pieces of information drawn from their message:"]
    lines.extend(f"{number}. {fact}" for number, fact in enumerate(facts, 1))
    return "\n".join(lines)


def _chat_prompt(message: str, context: Sequence[Tuple[str, str]],
                 known: Sequence[Tuple[str, str]], _project: str = "") -> str:
    """Ce que le modèle lit : les faits retenus, numérotés, les échanges précédents
    (pour une demande), puis le message."""
    lines = ["Already remembered:" if known else "Already remembered: nothing"]
    lines.extend(f"{number}. ({where}) {value}"
                 for number, (where, value) in enumerate(known, 1))
    if context:
        lines += ["", "Previous exchanges:"]
        # « Utilisateur » : le nom que les échanges donnaient à l'utilisateur avant le
        # passage des consignes en anglais (AIEngine._recent_chat)
        lines.extend(f"{'User' if who == 'Utilisateur' else who}: {text}"
                     for who, text in context)
    if len(message) > 4000:
        message = message[:4000] + "…"
    lines += ["", "User's last message:", message]
    return "\n".join(lines)


class ChatMemoryReader(MemoryReader):
    """Ce qu'un message du chat change dans la mémoire, lu par le modèle du chat."""

    ASKED_SYSTEM = _CHAT_ASKED_SYSTEM
    SPONTANEOUS_SYSTEM = _CHAT_SPONTANEOUS_SYSTEM
    SPONTANEOUS_EXAMPLES = _CHAT_SPONTANEOUS_EXAMPLES

    @staticmethod
    def prompt(message: str, context: Sequence[Tuple[str, str]],
               known: Sequence[Tuple[str, str]], project: str) -> str:
        return _chat_prompt(message, context, known, project)

    def spontaneous_system(self, message: str) -> str:
        """En anglais, ce qu'il dit de lui est écrit en anglais (_CHAT_ENGLISH_SYSTEM)."""
        return _CHAT_ENGLISH_SYSTEM if is_english(message) else self.SPONTANEOUS_SYSTEM

    def parts(self, message: str, said: Sequence[str], facts: Sequence[str]) -> List[List[int]]:
        """
        Pour chaque fait (écrit en français), les numéros des parties said du message
        qui le disent (_in_his_words).

        Raises:
            requests.RequestException, ValueError: modèle injoignable, réponse illisible.
        """
        keys = [str(number) for number in range(1, len(facts) + 1)]
        schema = {"type": "object",
                  "properties": {key: {"type": "array", "items": {"type": "integer"}}
                                 for key in keys},
                  "required": keys}
        data = self._ask(_CHAT_PARTS_SYSTEM, _parts_prompt(message, said, facts), schema,
                         20 + 20 * len(keys))
        chosen = []
        for key in keys:
            numbers = []
            for item in data.get(key) or []:
                try:
                    numbers.append(int(item))
                except (TypeError, ValueError):
                    continue
            chosen.append(numbers)
        return chosen


def _known_lines(known: Sequence[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """Faits montrés au modèle, (d'où ils viennent, texte)."""
    lines = []
    for fact in known:
        scope, folder = fact_scope(fact)
        if scope == SCOPE_CHAT:
            where = "chat"
        elif scope == SCOPE_PROJECT:
            where = f"code, project {project_name(folder)}"
        else:
            where = "code, all their projects"
        lines.append((where, str(fact.get("value") or "")))
    return lines


def _in_own_words(fact: str, message: str) -> str:
    """
    fact, écrit à la deuxième personne (« tu travailles de nuit », « ton fils s'appelle
    Hugo »), tel que son message le dit à la première (« Je travaille de nuit, tu as des
    conseils pour dormir ? » → « je travaille de nuit ») : du sujet (« je », « mon »…)
    jusqu'au dernier des mots du fait qu'il y emploie, dans la même proposition et
    avant tout « tu » (« je veux que tu me répondes en anglais » reste une consigne).
    Il doit y employer les deux tiers au moins des mots qui comptent du fait. Sinon,
    fact tel quel.
    """
    for you_re, me_re in _PERSONS:
        if you_re.match(fact):
            break
    else:
        return fact
    # « tu es », « tu as » : des mots trop courts pour compter ; « tu vas », « je vais »
    wanted = {"vai" if word == "vas" else word for word in content_words(fact)}
    if not wanted:
        return fact
    for clause in _CLAUSE_END_RE.split(message):
        for subject in me_re.finditer(clause):
            said = clause[subject.start():]
            you = _SECOND_PERSON_WORD_RE.search(said)
            if you is not None:
                said = said[:you.start()]
            # Les deux tiers de ses mots au moins : il reformule parfois (« tu
            # travailles en télétravail » de « je suis en télétravail »)
            found = wanted & set(content_words(said))
            if 3 * len(found) < 2 * len(wanted):
                continue
            for word in re.finditer(r"\S+", said):
                words = said[:word.end()]
                if found <= set(content_words(words)):
                    return words[:1].lower() + words[1:]
    return fact


def _said_of_himself(message: str) -> str:
    """Ce que son message dit de lui, sans sa question : ses propositions qui commencent
    par « je » ou « mon, ma, mes », sans « tu » (« Je travaille de nuit, tu as des
    conseils pour dormir ? » → « Je travaille de nuit. »)."""
    said = [clause.strip() for clause in _CLAUSE_END_RE.split(message)]
    said = [clause for clause in said
            if any(me_re.match(clause) for _you_re, me_re in _PERSONS)
            and not _SECOND_PERSON_WORD_RE.search(clause) and not _SEARCH_RE.search(clause)]
    return " ".join(clause + "." for clause in said)


def _from_a_search(fact: str, message: str) -> bool:
    """
    Le fait vient-il de ce qu'il cherche (« je cherche un roman en espagnol pour ma
    sœur ») ? Oui si les parties du message qui ont le plus de ses mots le cherchent
    toutes : « ma sœur vit à Madrid », de « Je cherche un roman pour ma sœur, qui vit à
    Madrid », vient de « qui vit à Madrid ».
    """
    if not _SEARCH_RE.search(message):
        return False
    parts = _parts_saying(fact, message)
    return bool(parts) and all(_SEARCH_RE.search(part) for part in parts)


def _parts_saying(fact: str, message: str) -> List[str]:
    """Les parties du message (_PART_RE) qui ont le plus de mots du fait ; aucune quand
    il n'en a aucun."""
    wanted = set(content_words(fact))
    shares = [(len(wanted & set(content_words(part))), part)
              for part in _PART_RE.split(message) if part.strip()]
    best = max((shared for shared, _part in shares), default=0)
    return [part for shared, part in shares if shared == best] if best > 0 else []


def _for_the_moment(fact: str, message: str) -> bool:
    """Le fait vient-il d'une partie du message qui le dit du moment (_MOMENT_RE) ?
    « I am at the airport », de « I'm at the airport right now, what can I do for two
    hours? » ; pas « I work nights », de « I work nights, and tonight I'm off »."""
    parts = _parts_saying(fact, message)
    return bool(parts) and all(_MOMENT_RE.search(fold(part)) for part in parts)


def _invented_name(fact: str, message: str, known: Sequence[str]) -> str:
    """
    Le nom propre du fait (une majuscule hors début de phrase : « Nantes », « Félix »)
    que ni son message ni les faits déjà retenus ne disent, ou "".

    Sans demande, la moitié des mots d'un fait doit venir du message : avec « J'habite à
    Lyon » retenu, le vrai modèle lisait dans « Où j'habite ? » l'exemple de sa consigne
    (« j'habite à Nantes », qui remplace « j'habite à Lyon »), et « habite » le laissait
    passer. Lyon était oublié, et les réponses suivantes disaient Nantes.
    """
    said = set(re.findall(r"[^\W\d_]+", fold(" ".join([message, *known]))))
    for word in re.finditer(r"[^\W\d_]+", fact):
        before = fact[:word.start()].rstrip()
        if (word.group()[0].isupper() and word.group() != "I" and before
                and before[-1] not in ".!?…:" and fold(word.group()) not in said):
            return word.group()
    return ""


def _thanks_part(text: str) -> bool:
    """La proposition n'est-elle, en français ou en anglais, que remerciement, compliment
    ou accusé de réception (_THANKS_WORDS) : « merci beaucoup », « c'était très clair »,
    « that helps a lot », « you always give great answers » ? Pas une consigne à
    l'impératif ni un souhait (« sois toujours aussi clair », « give me great answers »)."""
    folded = " ".join(_THANKS_PUNCTUATION_RE.sub(" ", fold(text).replace("’", "'")).split())
    if not folded or _IMPERATIVE_RE.search(folded) or _WISH_RE.search(folded):
        return False
    return bool(_THANKS_RE.fullmatch(folded))


def _says_thanks(text: str) -> bool:
    """La proposition n'est-elle, dans l'une des douze langues, que remerciement,
    compliment ou accusé de réception (_thanks_part, memory_languages.says_thanks) ?"""
    return _thanks_part(text) or says_thanks(text)


def _worded_parts(message: str) -> List[str]:
    """Les propositions du message qui ont des mots (pas « 😊 » ni « !!! »)."""
    return [part.text for part in message_parts(message)
            if re.search(r"\w", _THANKS_PUNCTUATION_RE.sub(" ", part.text))]


def _only_thanks(message: str) -> bool:
    """Le message ne fait-il que remercier, complimenter ou accuser réception, chacune de
    ses propositions (« Merci beaucoup, c'était très clair ! », « Obrigado, foi muito
    claro! », « 谢谢，很清楚 ») ?"""
    parts = _worded_parts(message)
    return bool(parts) and all(map(_says_thanks, parts))


def _from_thanks(fact: str, message: str) -> bool:
    """
    Le fait vient-il d'un remerciement ou d'un compliment, dans un message qui dit aussi
    autre chose (« c'était très clair », de « Merci, c'était très clair ! Je pars vivre à
    Rome. ») ? Oui si les parties du message qui ont le plus de ses mots n'en sont que.
    """
    parts = _worded_parts(message)
    thanks = [_says_thanks(part) for part in parts]
    if not any(thanks):
        return False
    wanted = set(content_words(fact))
    shares = [len(wanted & set(content_words(part))) for part in parts]
    best = max(shares, default=0)
    return best > 0 and all(said for shared, said in zip(shares, thanks) if shared == best)


def _read(reader: Any, text: str, message: str, context: Sequence[Tuple[str, str]],
          lines: Sequence[Tuple[str, str]], asked: bool, how: str) -> Reading:
    """Ce que le modèle lit de text (le message, ou ce qu'il dit de lui), ce qu'il dit de
    lui repris des mots de message (_in_own_words) ; rien sans modèle, ou s'il échoue."""
    if reader is None:
        return Reading()
    try:
        reading = reader(text, list(context), lines, "", asked)
    except Exception as exc:  # pylint: disable=broad-except
        logger.warning("Chat : le modèle n'a pas lu la mémoire (%s)", exc)
        return Reading()
    logger.info("Chat : mémoire lue par le modèle (%s) : retenir %s, oublier %s", how,
                [fact[:60] for fact in reading.remember], reading.forget)
    for index, fact in enumerate(reading.remember):
        own = _in_own_words(fact, message)
        if own != fact:
            logger.info("Chat : « %s » repris de son message : « %s »", fact[:80], own[:80])
            reading.remember[index] = own
    return reading


def _asks_a_task(message: str) -> bool:
    """
    Une phrase du message (ou sa fin, après une virgule) demande-t-elle une tâche : elle
    s'ouvre sur une demande (_REQUEST_OPENING_RE) et nomme autre chose que la façon de
    répondre (_FORM_WORDS) ? « Présente-moi Victor Hugo en anglais » : oui. « Réponds-moi
    en anglais », « Fais des réponses courtes », « Tutoie-moi » : non, ce sont des
    consignes ; « Je travaille de nuit, tutoie-moi » non plus, ce qu'il dit de lui
    précède la demande.
    """
    text = fold(message)
    for match in _REQUEST_OPENING_RE.finditer(text):
        end = _SENTENCE_END_RE.search(text, match.end())
        asked = text[match.start("request"):end.start() if end else len(text)]
        if any(word not in _FORM_WORDS for word in content_words(asked)):
            return True
    return False


def _for_now(message: str, elsewhere: bool) -> str:
    """
    Sans demande, le message est-il une demande du moment, qui ne dit pas valoir au-delà
    de lui (« toujours », « désormais »… : _LASTING_RE ; says_lasting) ? « question »
    (« tu as des conseils pour dormir ? »), « tâche » (« présente-moi Victor Hugo en
    anglais » : _asks_a_task ; dans les dix autres langues, une demande : is_request),
    "" sinon.
    """
    if elsewhere:
        return "tâche" if is_request(message) and not says_lasting(message) else ""
    if _LASTING_RE.search(message):
        return ""
    if "?" in message:
        return "question"
    return "tâche" if _asks_a_task(message) else ""


def _instruction_for_now(fact: str, now: str, elsewhere: bool) -> bool:
    """
    Le fait tiré d'une demande du moment (now : _for_now) n'est-il que cette demande : une
    consigne pour l'IA (« tu dois me présenter Victor Hugo en anglais »), ou la demande
    recopiée (« donne-moi la recette des crêpes en version très courte ») ? Pas un nom
    tiré d'une tâche (« tu t'appelles Jarvis, et raconte-moi une blague »), qui vaut
    d'office au-delà du message. Dans les dix autres langues, seulement les tournures d'une
    consigne (_INSTRUCTION_RE), ou une consigne dans ses mots (gives_an_instruction :
    « respóndeme en inglés », recopié de « Respóndeme en inglés: ¿cuántos habitantes tiene
    Madrid? ») : ce qu'il dit de lui y est souvent écrit à la deuxième personne, et ses
    mots le reprennent ensuite (_in_his_words).
    """
    if now == "tâche" and _NAME_RE.search(fact):
        return False
    if _REQUEST_FACT_RE.match(fold(fact)) or (elsewhere and is_request(fact)):
        return True
    if elsewhere:
        return bool(_INSTRUCTION_RE.match(fact)) or gives_an_instruction(fact)
    return is_assistant_fact(fact)


def _same_root(first: str, second: str) -> bool:
    """Deux mots (content_words) à leur forme près : « tutoyer » et « tutoie »,
    « répondre » et « réponds », « faire » et « fais » (« fai »)."""
    shared = len(os.path.commonprefix([first, second]))
    return first == second or shared >= 4 or shared == min(len(first), len(second)) >= 3


def _in_meaning(word: str, group: Sequence[str]) -> bool:
    """word est-il l'un des mots du groupe de sens (_SAME_MEANING) ? Un mot court
    (« nom », « mot ») seulement tel quel."""
    return any(word == member or (len(member) >= 4 and _same_root(word, member))
               for member in group)


def _said_as(word: str, said: Sequence[str]) -> bool:
    """Le mot du fait est-il dans le message (ses mots, said) : à sa forme près, ou par
    un mot de même sens (_SAME_MEANING) ?"""
    if any(_same_root(word, other) for other in said):
        return True
    return any(_in_meaning(other, group) for group in _SAME_MEANING if _in_meaning(word, group)
               for other in said)


def _addresses_you(message: str) -> bool:
    """Le message s'adresse-t-il à l'IA (_ADDRESSED_RE, _WISH_RE, _IMPERATIVE_RE) ? Pas
    « Ma femme me parle toujours en italien », « Mon collègue s'appelle Jarvis »."""
    text = fold(message)
    return bool(_ADDRESSED_RE.search(text) or _WISH_RE.search(text)
                or _IMPERATIVE_RE.search(text))


def _instruction_said(fact: str, message: str) -> bool:
    """
    Sans demande, en français ou en anglais : le fait est-il une consigne pour l'IA que
    le message lui donne, écrite dans la tournure du modèle (voir _FRAME_WORDS) ? « tu
    dois toujours me répondre en anglais » de « Réponds-moi en anglais. » ou de « Always
    answer me in English. », « tu dois t'appeler Jarvis » de « Ton nom est Jarvis. ».
    """
    if not is_assistant_fact(fact) or _for_now(message, False) or not _addresses_you(message):
        return False
    for idiom, plain in _FRAME_IDIOMS:
        fact = idiom.sub(plain, fact)
    words = [word for word in content_words(fact) if word not in _FRAME_WORDS]
    negated = bool(_NEGATION_RE.search(fold(fact)))
    parts = [part for part in _POLARITY_PART_RE.split(message)
             if part.strip() and bool(_NEGATION_RE.search(fold(part))) == negated]
    said = [word for part in parts for word in content_words(part)]
    return bool(words) and bool(parts) and all(
        (negated and word in _AVOID_WORDS) or _said_as(word, said) for word in words)


def _drop_unwanted(reading: Reading, message: str, elsewhere: bool = False,
                   known: Sequence[str] = ()) -> List[str]:
    """
    Sans demande, retire de reading ce qui ne se retient pas : la consigne tirée d'une
    demande du moment qui ne la dit pas durable (_for_now, _instruction_for_now), ce qui
    vient de ce qu'il cherche ou d'un remerciement, en français et en anglais son besoin
    du moment (_NEED_RE) et ce qui ne vaut que pour l'instant (_for_the_moment), un code
    ou un mot de passe, un nom que ni le message ni les faits déjà retenus (known) ne
    disent. Renvoie ces consignes.

    elsewhere : le message est dans l'une des dix autres langues. Le vrai modèle y
    écrivait à la deuxième personne ce qu'il dit de lui (« tu travailles la nuit comme
    infirmier », de « Trabajo de noche como enfermero, ¿tienes consejos…? »), que la
    règle des consignes écartait, sans _in_own_words pour le reprendre de ses mots
    (français) : ce sont les parties de son message qui disent qui en décident
    (_in_his_words). Seule une consigne écrite comme telle y est écartée : de « Explícame
    en inglés, en tres frases, qué es una base de datos vectorial. », le modèle lisait
    « tu dois toujours me répondre en anglais », et ses parties en faisaient « en tres
    frases, qué es una base de datos vectorial », retenu.
    """
    now = _for_now(message, elsewhere)
    momentary = []
    for fact in list(reading.remember):
        if now and _instruction_for_now(fact, now, elsewhere):
            logger.info("Chat : « %s » est sa demande du moment (%s), pas une consigne : "
                        "pas retenu", fact[:80], now)
            reading.remember.remove(fact)
            momentary.append(fact)
        elif _from_a_search(fact, message):
            logger.info("Chat : « %s » vient de ce qu'il cherche, sa demande du moment : "
                        "pas retenu", fact[:80])
            reading.remember.remove(fact)
        elif _from_thanks(fact, message):
            logger.info("Chat : « %s » vient d'un remerciement ou d'un compliment : pas retenu",
                        fact[:80])
            reading.remember.remove(fact)
        elif not elsewhere and now and _NEED_RE.match(fold(fact)):
            logger.info("Chat : « %s » est son besoin du moment : pas retenu", fact[:80])
            reading.remember.remove(fact)
        elif not elsewhere and _for_the_moment(fact, message):
            logger.info("Chat : « %s » ne vaut que pour l'instant : pas retenu", fact[:80])
            reading.remember.remove(fact)
        elif _SECRET_RE.search(fact):
            logger.info("Chat : « %s » est un code, retenu seulement sur demande", fact[:80])
            reading.remember.remove(fact)
        elif not elsewhere and _invented_name(fact, message, known):
            # Pas dans les dix autres langues : le fait y est écrit en français (« Masha »,
            # de « Маша »), puis repris des parties du message (_in_his_words)
            logger.info("Chat : « %s » : « %s » ne vient ni du message ni de la mémoire, "
                        "pas retenu", fact[:80], _invented_name(fact, message, known))
            reading.remember.remove(fact)
    return momentary


def _squeezed(text: str) -> str:
    """text sans casse, accents, espaces ni ponctuation : « ich wohne in hamburg » se
    retrouve dans « Ich wohne in Hamburg. »."""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFC", fold(text)))


def _joined(message: str, parts: Sequence[Part], picked: Sequence[Part]) -> str:
    """Les parties picked du message, avec ses mots et sa ponctuation : celles qui se
    suivent d'un seul tenant (« Мою сестру зовут Маша, она живёт в Казани »)."""
    runs: List[List[int]] = []
    for part in picked:
        index = parts.index(part)
        if runs and runs[-1][1] == index - 1:
            runs[-1][1] = index
        else:
            runs.append([index, index])
    return " ".join(message[parts[first].start:parts[last].end] for first, last in runs)


def _in_his_words(reading: Reading, message: str, reader: Any) -> None:
    """
    Sans demande, dans les dix autres langues de My_AI : ce qui est retenu, ses mots.

    Ses consignes et ses exemples en français faisaient traduire le vrai modèle (« ma
    sœur s'appelle Masha et elle habite à Kazan », de « Мою сестру зовут Маша, она живёт
    в Казани ») ; ces mots ne venant pas de l'utilisateur, rien n'était retenu. Sonde
    de 90 messages dans les dix langues, deux fois chacun : informations durables
    retenues 19 fois sur 64, aucune en russe, chinois, arabe ni coréen. Lui nommer la
    langue du message les faisait retenir, mais il recopiait alors tout, la météo
    demandée comme le poème à écrire (rien à retenir : 15 messages sur 80, contre 77).

    Il décide donc comme avant ; ce qu'il retient est repris des parties du message qui
    le disent, sans ce qu'elles demandent (message_parts) : la seule (un remerciement à
    côté ne compte pas), ou celles qu'il désigne (ChatMemoryReader.parts). Un fait qu'il a déjà écrit avec ses mots reste.
    Mêmes messages : 64 sur 64, rien à retenir 80 sur 80 ; lot écrit ensuite, aux
    tournures nouvelles : 66 sur 66 (12 avant), rien à retenir 46 sur 46.
    """
    if not reading.remember:
        return
    parts = message_parts(message)
    said = [part for part in parts if part.says]
    runs = [_squeezed(_joined(message, parts, [part])) for part in said]
    runs.append(_squeezed(_joined(message, parts, said)))
    if said and all(_squeezed(fact) and any(_squeezed(fact) in run for run in runs)
                    for fact in reading.remember):
        return
    facts: List[str] = []
    if len(said) == 1 and all(part.says or _says_thanks(part.text) for part in parts):
        # Le message ne dit que cela : « Я врач », « 我吃素已经十年了 ». Un remerciement à
        # côté ne dit rien (« Obrigado, foi muito claro! Moro em Lisboa. ») : seule partie
        # proposée, le vrai modèle répondait qu'elle ne disait pas le fait qu'il avait mal
        # écrit (la mémoire recopiée, « je vis au Caire » de « أنا أعيش في الرباط »), et rien
        # n'était retenu
        facts = [said[0].text]
    elif said:
        chooser = getattr(reader, "parts", None)
        try:
            chosen = chooser(message, [part.text for part in said],
                             list(reading.remember)) if chooser else []
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Chat : parties du message non lues (%s)", exc)
            chosen = []
        for numbers in chosen:
            picked = [said[number - 1] for number in sorted(set(numbers))
                      if 1 <= number <= len(said)]
            text = _joined(message, parts, picked) if picked else ""
            if text and text not in facts:
                facts.append(text)
    kept = [fact for fact in (_clean_fact(text) for text in facts) if fact]
    logger.info("Chat : %s repris de ses mots : %s", [fact[:60] for fact in reading.remember],
                [fact[:60] for fact in kept])
    reading.remember = kept


def _kept_without_request(reader: Any, reading: Reading, message: str,
                          lines: Sequence[Tuple[str, str]], elsewhere: bool) -> Reading:
    """
    Sans demande, ce que la lecture garde : sans ce qui ne se retient pas
    (_drop_unwanted), relue sans sa question s'il le faut ; dans les dix autres langues
    (elsewhere), avec ses mots (_in_his_words).
    """
    known = [value for _where, value in lines]
    momentary = _drop_unwanted(reading, message, elsewhere, known)
    said = _said_of_himself(message) if momentary and not reading.remember else ""
    if len(said.split()) >= _MIN_SPONTANEOUS_WORDS:
        # « Je travaille de nuit, tu as des conseils pour dormir ? » : le modèle n'en
        # tirait parfois que sa demande du moment (« tu dois me donner des conseils pour
        # dormir »), écartée. Relu sans sa question, il ne reste que ce qu'il dit de lui
        # (« Je travaille de nuit. »)
        again = _read(reader, said, message, [], lines, False, "relu sans sa question")
        _drop_unwanted(again, message, known=known)
        if again.remember:
            reading = again
    if elsewhere:
        _in_his_words(reading, message, reader)
    return reading


class ChatMemory:
    """Ce qu'un message du chat change dans la mémoire de My_AI."""

    def __init__(self, knowledge_base: Any,
                 auto_extract: Optional[Callable[[], bool]] = None,
                 reader: Optional[Callable[[Optional[Dict[str, Any]]], Any]] = None):
        """
        Args:
            knowledge_base: KnowledgeBaseManager (faits SQLite).
            auto_extract: réglage knowledge_base.auto_extract : My_AI mémorise-t-il
                depuis les conversations ?
            reader: pour le modèle du chat (chat_url, model, num_ctx), ce qui lit ce
                qu'un message change (ChatMemoryReader.for_llm) ; sans lui, seules
                les demandes « retiens que… », lues par des règles.
        """
        self._kb = knowledge_base
        self._auto_extract = auto_extract or (lambda: True)
        self._reader = reader

    @staticmethod
    def asks(message: str) -> bool:
        """Le message demande-t-il de retenir ou d'oublier quelque chose ? La mémoire
        change alors avant la réponse, qui le confirme. Pas une demande qui vise un skill
        (« oublie le skill pdf-outils ») : elle va au skill (asks_memory)."""
        return asks_memory(message)

    def update(self, message: str, context: Sequence[Tuple[str, str]] = (),
               llm: Optional[Dict[str, Any]] = None, asked: Optional[bool] = None,
               wanted: Optional[Callable[[], bool]] = None) -> Optional[MemoryUpdate]:
        """
        Ce que le message change dans la mémoire, fait (voir CodeMemory.update) : ce
        qui est retenu va au chat ; une demande d'oubli vise aussi les faits du code.

        Returns:
            None si le message ne change rien et ne demandait rien ; sinon ce qui a
            changé (une demande sans effet : unclear, missing ou failed).
        """
        if not message or not self._auto_extract():
            return None
        if asked is None:
            asked = self.asks(message)
        if not asked and len(message) > _MAX_SPONTANEOUS_CHARS:
            return None
        elsewhere = not asked and bool(message_language(message))
        if not asked and word_count(message) < (
                _MIN_SPONTANEOUS_WORDS_ELSEWHERE if elsewhere else _MIN_SPONTANEOUS_WORDS) and (
                    elsewhere or not _LASTING_RE.search(message)):
            # Sauf une consigne courte qui se dit durable : « Vouvoie-moi désormais. »
            # n'était jamais lu
            return None
        if not asked and _only_thanks(message):
            # Un remerciement, un compliment, un simple accusé de réception : rien à lire.
            # Quand rien n'était encore retenu, le vrai modèle en tirait un fait, que ses
            # mots laissaient passer (« c'est toujours un plaisir de discuter avec toi ») ;
            # dans les dix autres langues, les parties du message remplaçaient le sien
            # (« tu dois toujours me tutoyer ») : « foi muito claro » était retenu
            logger.info("Chat : « %s » remercie ou complimente : rien à retenir", message[:80])
            return None
        if not asked and names_a_skill(message):
            # Ce qu'on demande à un skill va dans le skill (core/skill_tools.py). Lu, le
            # vrai modèle en tirait des consignes pour toutes les réponses : « tu veux
            # que je t'aide à rédiger des comptes rendus de réunion » (5 fois sur 5),
            # « crée des objets d'emails courts et sans jargon » (3 sur 3) ; et de ce
            # qu'il y dit de lui, « je ne m'en sers plus » (« Supprime le skill
            # pdf-outils, je ne m'en sers plus », 3 sur 3). « Retiens que… » le garde
            return None
        reader = self._reader(llm) if self._reader is not None and llm else None
        if not asked and reader is None:
            return None
        facts = self._kb.get_all_facts()
        known = (facts if asked
                 else [fact for fact in facts if fact_scope(fact)[0] == SCOPE_CHAT])
        shown = sorted(known, key=lambda fact: str(fact.get("updated_at") or ""))
        shown = shown[-_MAX_KNOWN_FACTS:]
        lines = _known_lines(shown)
        reading = _read(reader, message, message, list(context) if asked else [], lines, asked,
                        "demande" if asked else "sans demande")
        if not asked:
            reading = _kept_without_request(reader, reading, message, lines, elsewhere)
        return apply_reading(
            self._kb, message, reading, known, shown, asked=asked, scope=SCOPE_CHAT,
            context=context, rules=lambda text: (extract_remember_request(text), SCOPE_CHAT),
            source="conversation", wanted=wanted, label="Chat",
            confirm=getattr(reader, "confirm", None), reread=rereader(reader, message, lines, ""),
            said_otherwise=(None if asked or elsewhere
                            else lambda fact: _instruction_said(fact, message)))


def chat_memory_for(engine: Any) -> Optional[ChatMemory]:
    """Mémoire du chat, de l'AIEngine de l'appli (None sans base de faits)."""
    knowledge_base = getattr(engine, "knowledge_base", None)
    if knowledge_base is None:
        return None
    return ChatMemory(knowledge_base,
                      auto_extract=getattr(engine, "_memory_auto_extract", None),
                      reader=ChatMemoryReader.for_llm)
