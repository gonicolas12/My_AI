"""
Tests du routage « recherche puis document » (core/chat_orchestrator.py,
core/ai_engine.py).

Régressions de bugs observés en usage réel :
- sur « génère moi un docx sur les baleines », le modèle appelait d'abord
  `web_search`, puis l'orchestrateur forçait la synthèse — `generate_document`
  n'était jamais atteint et l'utilisateur recevait un résumé à la place du
  fichier ;
- sur « génère un pdf sur les dauphins », le modèle annonçait le document sans
  appeler l'outil, et la réponse s'arrêtait là ;
- « génère moi un tableau excel » partait en génération d'image.

Les helpers sont testés sans instancier AIEngine (dont l'initialisation charge
les modèles) : `_remember_research` et `_research_context` ne dépendent que de
l'attribut `_turn_research`.
"""

import time

import pytest

from core.ai_engine import (
    _OUTLINE_MAX_SECTIONS,
    _RESEARCH_CONTEXT_MAX,
    _RESEARCH_TOOLS,
    AIEngine,
    _document_success_message,
)
from core.chat_orchestrator import (
    _DOCUMENT_NUDGE,
    _DOCUMENT_TOOLS,
    _EMPTY_SEARCH_NUDGE,
    _FOLLOW_UP_RE,
    _PENDING_DOCUMENT_NUDGE,
    MAX_EMPTY_SEARCHES,
    MAX_TOOL_USES,
    ChatOrchestrator,
    _announces_without_acting,
    _document_confirmation,
    _searches_came_back_empty,
    _wants_document,
)

# Messages de succès réels renvoyés par les outils (cf. AIEngine._setup_local_tools).
_GENERATE_OK = _document_success_message({
    "format": "docx",
    "title": "Les baleines",
    "file_path": r"C:\Users\x\My_AI\outputs\documents\rapport.docx",
    "size": 40591,
    "outline": ["Introduction", "Espèces", "Conservation"],
})
_EDIT_OK = (
    r"Success: 2 change(s) applied. Modified copy written to "
    r"C:\out\rapport_modifie.docx. The original file (C:\src\rapport.docx) "
    "was not touched."
)


class _ResearchHolder:
    """Porteur minimal de l'état de recherche d'un tour."""

    def __init__(self):
        self._turn_research = []

    remember = AIEngine._remember_research
    context = AIEngine._research_context


# ── Détection d'une demande de document ────────────────────────────────────


@pytest.mark.parametrize(
    "query",
    [
        "génère moi un docx sur les baleines",
        "genere un document sur la conservation",
        "fais-moi un PDF de synthèse",
        "crée une présentation sur le climat",
        "génère un tableur excel des ventes",
        "rédige un rapport sur la conservation marine",
        "prépare un compte rendu de la réunion",
        "écris une note de synthèse en pdf",
        "Peux-tu me faire un PDF sur les baleines ?",
        "Cherche les chiffres de 2026 et refais le rapport",
        "Fais une recherche sur les baleines et mets tout dans un PDF",
        "Fais une recherche sur le rapport du GIEC puis crée un docx",
        "Fais-moi un résumé de ce document en Word",
        r"Fais un résumé du PDF C:\Notes\notes.pdf et mets-le dans un document",
        "Fais un résumé du PDF dans une présentation",
        "Fais les corrections dans ce document",
        "Rédige le compte rendu de la réunion",
        "fais-moi des diapositives sur le climat",
        "Exporte ce tableau en PDF",
        "J'ai besoin d'un rapport sur les ventes : rédige-le",
        "Il me faut un document Word, prépare tout",
        "Cherche comment installer Git puis fais-moi un PDF avec les étapes",
        "Cherche quel pays pollue le plus et crée un PDF",
        "Search the web and create a PDF about whales",
        "Can you generate an Excel file with these numbers?",
        "Export the results to PDF",
        "REDIGE UN RAPPORT",
        "Aide-moi à rédiger un rapport de stage",
        "Utilise le skill redaction pour faire un rapport",
        "Crée un rapport qui compare les deux offres",
        "génère mon CV en Word",
        # Sans ponctuation
        "Recherche sur internet les baleines fais-moi un PDF",
        "recherche sur internet les baleines crée un document",
        "Cherche quelles baleines existent fais-moi un PDF",
        # Anglais
        "Make me a PDF about whales",
        "Can you write a report on whale conservation?",
        "Find the numbers and draft a short report",
        "Build a presentation from these notes",
        "Write the report",
        "Create a spreadsheet of the sales",
        # Un document existant sert de source, un autre est demandé
        "Crée un docx à partir de ce PDF",
        "Lis ce rapport et fais-moi un PDF avec les points clés",
        "Make a PDF from this report",
        r"Crée C:\Notes\rapport.pdf avec les ventes",
        "Crée un fichier ventes.xlsx",
        "Crée un fichier « Poème.pdf »",
        "Crée « Poème.pdf »",
        # Document existant à refaire ou à modifier
        "Prépare une nouvelle version du rapport",
        "Write a resignation letter as a Word file",
        # Un refus à côté d'une demande, et de faux refus
        "Ne fais pas de PDF mais crée un document Word",
        "Don't make a PDF, create a Word document",
        "Ne cherche pas sur internet et fais-moi un PDF",
        "N'oublie pas de créer un PDF avec les prix",
        "Don't forget to make a PDF with the prices",
        "N'hésite pas à faire un PDF de dix pages",
        "Je ne sais pas écrire, fais-moi un rapport sur l'eau",
        "Je n'ai pas de rapport, crée-le",
        "Fais-moi un PDF sans images",
        "Lis ce document et réécris-le",
        "Le compte rendu de la réunion, tu peux le rédiger ?",
        "Il me faut un PDF, fais le vite",
    ],
)
def test_document_requests_are_detected(query):
    assert _wants_document(query) is True


@pytest.mark.parametrize(
    "query",
    [
        "résume ce document",
        "de quoi parle ce pdf ?",
        "cherche des infos sur les baleines",
        "quelle est la population des baleines",
        "supprime ce fichier",
        "explique-moi le format docx",
        "combien pèse une baleine bleue",
        # Mots trouvés dans d'autres mots : « memo » dans « memory », « cree » dans « screen »
        "How much memory does a screen use?",
        "When was the PDF format created?",
        "Search who created PowerPoint",
        "Quand Excel a-t-il été créé ?",
        # Le verbe est la question
        "Comment créer un PDF ?",
        "Comment faire un compte rendu ?",
        "How do I export a PDF from Word?",
        "Search how to create a PDF",
        "Quel logiciel gratuit crée des PDF ?",
        "Qui rédige le rapport du GIEC ?",
        "Peut-on créer un PDF depuis un téléphone ?",
        "When did Adobe create the PDF format?",
        "Quels documents faut-il préparer pour un passeport ?",
        "Quels sont les documents pour créer une entreprise ?",
        "Which documents do I need to create a company?",
        # Le document est ce qu'on lit
        "Fais-moi un résumé de ce document",
        "Fais un résumé du PDF",
        r"Fais-moi un résumé du PDF C:\Notes\rapport.pdf",
        r"Create a summary of the PDF C:\Notes\report.pdf",
        r"Fais une synthèse du fichier C:\Users\me\Mes documents\rapport annuel.pdf",
        "Fais une analyse détaillée du rapport annuel",
        "Fais une recherche sur le rapport du GIEC",
        "Tu fais quoi avec un document ?",
        "Crée une fonction python qui lit un pdf",
        "Crée un skill qui m'aide à rédiger des comptes rendus de réunion.",
        "Crée un skill qui m'aide à rédiger un compte rendu",
        "Quels sont les meilleurs logiciels gratuits pour créer un PDF ?",
        "Prépare-moi à la présentation de demain",
        # Le document cité existe déjà : c'est autre chose qui est demandé
        "J'ai lu ce rapport, crée-moi une recette",
        "Lis le rapport et fais-moi un résumé",
        r"Lis C:\Notes\rapport.pdf et crée une recette",
        "Crée-moi une recette à partir de ce rapport",
        "Fais-moi un quiz sur ce document",
        "Crée un graphique avec les données du rapport",
        "Écris un mail à Paul pour lui demander le rapport",
        "Fais-moi la liste des documents du dossier",
        "Fais une recherche dans ce document",
        "J'ai trouvé un rapport, écris un poème dessus",
        "Make a quiz from this PDF",
        "I read the report, write me a poem",
        "Write a summary of the report",
        "Make sure the document is closed",
        "Report the bug and create a ticket",
        "Who makes the best PDF reader?",
        "What does the Word file say?",
        # Refusé par l'utilisateur
        "Ne fais pas de PDF, dis-moi juste le prix du gaz",
        "Je ne veux pas que tu crées un PDF",
        "Réponds ici sans créer de document",
        "Please don't write a report, just tell me",
        "Do not create a document, answer here",
        "I don't want you to make a PDF",
        "Answer here without creating a document",
    ],
)
def test_non_production_requests_are_not_detected(query):
    """Lire ou parler d'un document n'est pas en produire un."""
    assert _wants_document(query) is False


def test_detection_requires_both_a_verb_and_a_document_word():
    # Verbe sans document → non
    assert _wants_document("génère une fonction python") is False
    # Document sans verbe de production → non
    assert _wants_document("ce rapport est intéressant") is False


@pytest.mark.parametrize("text", [
    "\n" * 300_000, "a" * 300_000, "fais " * 60_000, "document " * 40_000, "quel jour " * 30_000,
    "résumé de ce " * 25_000, "fais une recherche sur le " * 12_000, "did the " * 40_000,
    "ce document pour faire " * 12_000, " /" * 150_000, "C:\\" * 100_000,
], ids=["lignes vides", "un mot", "fais", "document", "quel", "résumé", "recherche", "did",
        "document pour faire", "barres", "chemins"])
def test_a_very_long_message_is_read_quickly(text):
    start = time.perf_counter()
    assert _wants_document(text) is False
    assert time.perf_counter() - start < 5


def test_document_tools_are_the_producing_ones():
    assert _DOCUMENT_TOOLS == {"generate_document", "edit_document"}


# ── Confirmation de secours quand la synthèse n'aboutit pas ────────────────
#
# La synthèse du modèle présente normalement le document. Si elle ne produit
# rien (délai dépassé, Ollama tombé), l'utilisateur ne doit pas rester devant
# un chat vide alors que son fichier existe : un message construit à partir du
# résultat de l'outil prend le relais.


def test_generated_document_fallback_confirmation():
    message = _document_confirmation(
        [{"tool": "generate_document"}], {"generate_document": _GENERATE_OK}
    )
    assert message is not None
    assert "rapport.docx" in message
    assert "prêt" in message
    # Le chemin extrait s'arrête avant la taille et le plan
    assert "bytes" not in message and "Document outline" not in message


def test_success_message_carries_the_plan_for_the_synthesis():
    """Sans plan, la synthèse devrait inventer le contenu du document."""
    assert "Document outline: Introduction ; Espèces ; Conservation." in _GENERATE_OK
    assert "« Les baleines »" in _GENERATE_OK


def test_success_message_caps_the_plan():
    sections = [f"Section {i}" for i in range(40)]
    message = _document_success_message({
        "format": "pdf", "title": "T", "file_path": "C:/x.pdf",
        "size": 1, "outline": sections,
    })
    assert f"Section {_OUTLINE_MAX_SECTIONS - 1}" in message
    assert f"Section {_OUTLINE_MAX_SECTIONS}" not in message


def test_success_message_without_sections():
    message = _document_success_message({
        "format": "md", "title": "T", "file_path": "C:/x.md", "size": 1, "outline": [],
    })
    assert "(no sections)" in message


def test_edited_document_confirmation_reassures_about_the_source():
    message = _document_confirmation(
        [{"tool": "edit_document"}], {"edit_document": _EDIT_OK}
    )
    assert message is not None
    assert "rapport_modifie.docx" in message
    assert "origine n'a pas été touché" in message


def test_no_fallback_when_the_last_tool_is_not_a_document():
    """Après une recherche, la synthèse normale doit reprendre la main."""
    assert (
        _document_confirmation(
            [{"tool": "generate_document"}, {"tool": "web_search"}],
            {"generate_document": _GENERATE_OK, "web_search": "des résultats"},
        )
        is None
    )


def test_no_fallback_on_tool_failure():
    """Un échec doit être expliqué par le modèle, pas masqué par un ✅."""
    assert (
        _document_confirmation(
            [{"tool": "generate_document"}],
            {"generate_document": "Error: generation failed: Ollama arrêté"},
        )
        is None
    )


def test_no_fallback_without_tools():
    assert _document_confirmation([], {}) is None


def test_no_fallback_when_the_path_is_unreadable():
    """Sans chemin exploitable, mieux vaut laisser le modèle formuler."""
    assert (
        _document_confirmation(
            [{"tool": "generate_document"}], {"generate_document": "Success."}
        )
        is None
    )


# ── Mémoire de recherche du tour ───────────────────────────────────────────


def test_search_results_are_remembered():
    holder = _ResearchHolder()
    holder.remember("web_search", "A" * 500)
    assert "web_search" in holder.context()
    assert "A" * 500 in holder.context()


def test_producing_tools_are_not_research():
    """Le chemin d'un document produit n'a rien à faire dans la documentation."""
    holder = _ResearchHolder()
    holder.remember("generate_document", "Success: document created at " + "x" * 300)
    holder.remember("write_local_file", "Success: file written to " + "y" * 300)
    assert holder.context() == ""


def test_short_or_empty_results_are_ignored():
    """Une erreur ou un « aucun résultat » n'aide pas le rédacteur."""
    holder = _ResearchHolder()
    holder.remember("web_search", "No result found.")
    holder.remember("search_memory", "")
    holder.remember("read_local_file", None)
    assert holder.context() == ""


def test_context_is_capped():
    holder = _ResearchHolder()
    for _ in range(10):
        holder.remember("web_search", "B" * 5000)
    context = holder.context()
    assert len(context) <= _RESEARCH_CONTEXT_MAX + 10
    assert context.endswith("[…]")


def test_several_tools_are_concatenated():
    holder = _ResearchHolder()
    holder.remember("web_search", "Résultat web " + "a" * 300)
    holder.remember("read_local_file", "Contenu fichier " + "b" * 300)
    context = holder.context()
    assert "[web_search]" in context and "[read_local_file]" in context


def test_research_tools_cover_the_collecting_ones():
    assert "web_search" in _RESEARCH_TOOLS
    assert "search_memory" in _RESEARCH_TOOLS
    assert "generate_document" not in _RESEARCH_TOOLS


# ── Le contexte atteint bien le rédacteur ──────────────────────────────────


def test_research_is_injected_into_the_writing_prompt(monkeypatch):
    """Sans cette injection, la recherche préalable serait jetée."""
    import asyncio

    from generators.document_generator import DocumentGenerator

    captured = {}

    class _FakeLLM:
        is_ollama_available = True

        def generate(self, prompt, system_prompt=None, **_kwargs):
            captured["prompt"] = prompt
            captured["system"] = system_prompt
            return "## Section\n\nContenu."

    generator = DocumentGenerator(llm=_FakeLLM())
    result = asyncio.run(
        generator.generate_document(
            "un rapport sur les baleines",
            fmt="md",
            research="Les baleines bleues mesurent jusqu'à 30 mètres.",
            filename="pytest_research",
        )
    )
    assert result["success"] is True
    assert "INFORMATION COLLECTED" in captured["prompt"]
    assert "30 mètres" in captured["prompt"]

    from pathlib import Path

    Path(result["file_path"]).unlink(missing_ok=True)


def test_no_research_leaves_the_prompt_clean():
    import asyncio

    from generators.document_generator import DocumentGenerator

    captured = {}

    class _FakeLLM:
        is_ollama_available = True

        def generate(self, prompt, system_prompt=None, **_kwargs):
            captured["prompt"] = prompt
            return "## Section\n\nContenu."

    generator = DocumentGenerator(llm=_FakeLLM())
    result = asyncio.run(
        generator.generate_document(
            "un rapport", fmt="md", filename="pytest_no_research"
        )
    )
    assert "INFORMATION COLLECTED" not in captured["prompt"]

    from pathlib import Path

    Path(result["file_path"]).unlink(missing_ok=True)


# ── Document annoncé sans appel d'outil ────────────────────────────────────
#
# Le modèle a répondu par cette annonce, sans appeler l'outil : la réponse
# s'arrêtait là et aucun fichier n'existait.

_ANNOUNCE = (
    "Je vais créer un document PDF sur les dauphins. Commençons par préparer "
    "le contenu informatif et puis générer le document."
)
_TOOLS = [
    {"type": "function", "function": {"name": "generate_document"}},
    {"type": "function", "function": {"name": "web_search"}},
]
_SYNTHESIS = "J'ai créé le PDF « Les dauphins » : il présente leurs espèces et leur habitat."
_GENERATE_CALL = {
    "name": "generate_document",
    "arguments": {"format": "pdf", "title": "Les dauphins", "brief": "les dauphins"},
}


@pytest.mark.parametrize(
    "answer",
    [
        _ANNOUNCE,
        "D'accord, je m’en occupe tout de suite.",
        "Je ne peux pas créer de fichier PDF.",
        "Sure, let me create that PDF for you.",
    ],
)
def test_announcements_are_detected(answer):
    assert _announces_without_acting(answer) is True


@pytest.mark.parametrize(
    "answer",
    [
        "Sur quel aspect des dauphins voulez-vous que le document porte ?",
        "Je vais créer le document. Quel format préférez-vous ?",
        "Les dauphins sont des mammifères marins très sociables.",
        "",
        "Je vais détailler chaque espèce. " + "Texte du document. " * 40,
    ],
)
def test_answers_and_questions_are_not_announcements(answer):
    """Une question ou une vraie réponse ne justifie pas de relancer le modèle."""
    assert _announces_without_acting(answer) is False


class _ScriptedLLM:
    """Ce que l'orchestrateur lit de LocalLLM, sans Ollama."""

    is_ollama_available = True
    model = "fake"
    chat_url = "http://127.0.0.1:9/api/chat"
    timeout = 1
    gen_temperature = 0.0
    gen_num_ctx = 2048

    def __init__(self):
        self.conversation_history = []

    def add_to_history(self, role, content):
        self.conversation_history.append({"role": role, "content": content})

    @staticmethod
    def parse_text_tool_call(_text, _names):
        return None


def _run_scripted(user_input, turns, tools=None, results=None):
    """
    Déroule l'orchestrateur sur des réponses de modèle écrites à l'avance.

    Chaque élément de ``turns`` est un tour du modèle : un texte, un appel
    d'outil (dict) ou None (Ollama injoignable). ``results`` donne le résultat
    d'un outil par son nom (par défaut, le succès de generate_document).
    """
    orchestrator = ChatOrchestrator()
    script = list(turns)
    calls, shown, executed = [], [], []

    def fake_stream(**kwargs):
        # Copie : l'orchestrateur continue de remplir la même liste
        calls.append({**kwargs, "messages": list(kwargs["messages"])})
        turn = script.pop(0)
        if turn is None:
            return None
        if isinstance(turn, dict):
            return {"content": "", "tool_calls": [{"function": turn}], "streamed": False}
        if kwargs["on_token"]:
            kwargs["on_token"](turn)
        return {"content": turn, "tool_calls": [], "streamed": True}

    def fake_synthesis(**kwargs):
        kwargs["on_token"](_SYNTHESIS)
        return _SYNTHESIS

    def executor(name, _arguments):
        executed.append(name)
        return (results or {}).get(name, _GENERATE_OK)

    orchestrator._call_ollama_smart_stream = fake_stream
    orchestrator._stream_synthesis = fake_synthesis
    llm = _ScriptedLLM()
    result = orchestrator.run(
        user_input=user_input,
        tools=_TOOLS if tools is None else tools,
        tool_executor=executor,
        llm=llm,
        system_prompt="système",
        on_token=shown.append,
    )
    return result, calls, shown, executed, llm


def test_announced_document_is_nudged_then_created():
    result, calls, shown, executed, _llm = _run_scripted(
        "génère un pdf sur les dauphins", [_ANNOUNCE, _GENERATE_CALL, ""]
    )
    assert executed == ["generate_document"]
    assert result == _SYNTHESIS
    # L'annonce reste en préambule, la synthèse s'y enchaîne
    assert shown == [_ANNOUNCE, _SYNTHESIS]
    # La relance dit au modèle qu'aucun fichier n'existe…
    assert calls[1]["messages"][-1]["content"] == _DOCUMENT_NUDGE
    # … et son tour n'est pas affiché : l'annonce est déjà à l'écran
    assert calls[1]["on_token"] is None


def test_a_single_nudge_then_the_first_answer_stands():
    """Si la relance reste sans effet, rien ne s'empile sous l'annonce."""
    result, calls, shown, executed, llm = _run_scripted(
        "génère un pdf sur les dauphins", [_ANNOUNCE, "Je vais m'en occuper."]
    )
    assert executed == []
    assert len(calls) == 2
    assert result == _ANNOUNCE
    assert shown == [_ANNOUNCE]
    replies = [m["content"] for m in llm.conversation_history if m["role"] == "assistant"]
    assert replies == [_ANNOUNCE]


def test_unreachable_model_during_the_nudge_keeps_the_first_answer():
    """Un None ferait relancer une génération sans outils qui doublerait l'annonce."""
    # Le document n'existe pas encore : l'appel est refait une fois
    result, calls, shown, _executed, _llm = _run_scripted(
        "génère un pdf sur les dauphins", [_ANNOUNCE, None, None]
    )
    assert len(calls) == 3
    assert result == _ANNOUNCE
    assert shown == [_ANNOUNCE]


@pytest.mark.parametrize(
    "user_input, answer",
    [
        ("génère un pdf", "Sur quel sujet voulez-vous ce PDF ?"),
        ("comment vas-tu ?", "Je vais bien, merci !"),
    ],
)
def test_no_nudge_for_questions_or_other_requests(user_input, answer):
    result, calls, shown, _executed, _llm = _run_scripted(user_input, [answer])
    assert len(calls) == 1
    assert result == answer and shown == [answer]


def test_no_nudge_when_the_document_tool_is_unavailable():
    web_only = [{"type": "function", "function": {"name": "web_search"}}]
    result, calls, _shown, _executed, _llm = _run_scripted(
        "génère un pdf sur les dauphins", [_ANNOUNCE], tools=web_only
    )
    assert len(calls) == 1
    assert result == _ANNOUNCE


# ── Document demandé, recherches vides ─────────────────────────────────────
#
# Hors ligne, ou quand aucun moteur ne répond, chaque recherche revient vide.
# Le modèle (qwen3.5:4b) en relançait jusqu'à épuiser le budget d'outils, puis
# concluait en texte : la réponse arrivait sans le document demandé.

_STORAGE = "crée un document Word sur le stockage des produits chimiques"
# Message réel d'une recherche vide (models/internet_search._no_result_message)
_NO_RESULT = (
    "No result found for « stockage produits chimiques » (no engine available). "
    "Rephrase with other keywords, or answer with what you know "
    "while making clear that the search returned nothing."
)
_RULES = "Voici les règles : séparer les produits incompatibles et ventiler le local."
_WRITE_OK = "Success: file written to rapport.txt"


def _searches(count):
    """Recherches aux mots-clés tous différents : pas une boucle (LoopDetector)."""
    return [
        {"name": "web_search", "arguments": {"query": f"stockage produits chimiques {n}"}}
        for n in range(count)
    ]


def test_document_is_still_created_once_empty_searches_use_up_the_budget():
    result, calls, _shown, executed, _llm = _run_scripted(
        _STORAGE,
        _searches(MAX_TOOL_USES) + [_GENERATE_CALL, "C'est fait."],
        results={"web_search": _NO_RESULT},
    )
    assert executed == ["web_search"] * MAX_TOOL_USES + ["generate_document"]
    # Budget épuisé : il ne reste que l'outil du document…
    assert [t["function"]["name"] for t in calls[MAX_TOOL_USES]["tools"]] == ["generate_document"]
    # … et la synthèse suit le document, sans autre tour
    assert len(calls) == MAX_TOOL_USES + 1
    assert result == _SYNTHESIS


def test_exhausted_budget_without_a_document_leaves_no_tool():
    listings = [
        {"name": "list_directory", "arguments": {"path": f"C:\\Missions\\M{n}"}}
        for n in range(MAX_TOOL_USES)
    ]
    _result, calls, _shown, executed, _llm = _run_scripted(
        "liste les dossiers de mes missions",
        listings + ["Voici tes missions."],
        tools=_TOOLS + [{"type": "function", "function": {"name": "list_directory"}}],
        results={"list_directory": "C:\\Missions\\M0\\notes.txt"},
    )
    assert executed == ["list_directory"] * MAX_TOOL_USES
    assert calls[MAX_TOOL_USES]["tools"] == []


def test_pending_document_is_nudged_after_tools():
    """Après une recherche vide, le modèle rédigeait sa réponse en texte : la
    boucle concluait sans fichier."""
    result, calls, shown, executed, _llm = _run_scripted(
        _STORAGE,
        _searches(1) + [_RULES, _GENERATE_CALL, "C'est fait."],
        results={"web_search": _NO_RESULT},
    )
    assert executed == ["web_search", "generate_document"]
    # La réponse en texte reste dans le contexte, la relance est la dernière
    # consigne (l'avancement du scratchpad s'intercale juste avant elle)
    messages = calls[2]["messages"]
    assert messages[-1] == {"role": "user", "content": _PENDING_DOCUMENT_NUDGE}
    assert messages[-3] == {"role": "assistant", "content": _RULES}
    # Le tour en texte n'est pas affiché : seule la synthèse l'est
    assert shown == [_SYNTHESIS]
    assert result == _SYNTHESIS


def test_a_single_nudge_for_a_pending_document():
    result, calls, _shown, executed, _llm = _run_scripted(
        _STORAGE,
        _searches(1) + [_RULES, "Je ne peux pas faire mieux sans résultats."],
        results={"web_search": _NO_RESULT},
    )
    assert executed == ["web_search"]
    assert len(calls) == 3
    assert result == _SYNTHESIS


@pytest.mark.parametrize(
    "user_input, turns, tools, results",
    [
        # Une question à l'utilisateur attend sa réponse
        (_STORAGE, _searches(1) + ["Quels produits veux-tu que le document couvre ?"], None,
         {"web_search": _NO_RESULT}),
        # Pas de document demandé
        ("cherche les règles de stockage des produits chimiques", _searches(1) + [_RULES], None,
         {"web_search": _NO_RESULT}),
        # Le rapport demandé est le fichier texte que write_local_file vient d'écrire
        ("rédige un rapport dans rapport.txt",
         [{"name": "write_local_file", "arguments": {"path": "rapport.txt"}}, "C'est écrit."],
         _TOOLS + [{"type": "function", "function": {"name": "write_local_file"}}],
         {"write_local_file": _WRITE_OK}),
    ],
)
def test_no_pending_document_nudge(user_input, turns, tools, results):
    result, calls, _shown, _executed, _llm = _run_scripted(
        user_input, turns, tools=tools, results=results
    )
    assert len(calls) == 2
    assert result == _SYNTHESIS


def test_empty_searches_lead_to_the_document():
    """Le modèle reformulait jusqu'à épuiser le budget d'outils : le document
    arrivait au 6e tour, parfois sans arguments, parfois jamais."""
    result, calls, _shown, executed, _llm = _run_scripted(
        _STORAGE,
        _searches(MAX_EMPTY_SEARCHES) + [_GENERATE_CALL, "C'est fait."],
        results={"web_search": _NO_RESULT},
    )
    assert executed == ["web_search"] * MAX_EMPTY_SEARCHES + ["generate_document"]
    # Reformuler d'abord, puis créer le document sans attendre
    assert all(
        call["messages"][-1]["content"] != _EMPTY_SEARCH_NUDGE
        for call in calls[1:MAX_EMPTY_SEARCHES]
    )
    assert calls[MAX_EMPTY_SEARCHES]["messages"][-1] == {
        "role": "user", "content": _EMPTY_SEARCH_NUDGE
    }
    # Mêmes outils : le début du prompt ne change pas
    assert calls[MAX_EMPTY_SEARCHES]["tools"] == calls[0]["tools"]
    assert result == _SYNTHESIS


@pytest.mark.parametrize(
    "user_input, tools",
    [
        # Pas de document demandé : reformuler la recherche reste utile
        ("cherche les règles de stockage des produits chimiques", None),
        # L'outil du document n'est pas offert
        (_STORAGE, [{"type": "function", "function": {"name": "web_search"}}]),
    ],
)
def test_empty_searches_without_a_document_to_create(user_input, tools):
    _result, calls, _shown, _executed, _llm = _run_scripted(
        user_input,
        _searches(MAX_EMPTY_SEARCHES) + ["Je n'ai rien trouvé."],
        tools=tools,
        results={"web_search": _NO_RESULT},
    )
    assert all(
        message["content"] != _EMPTY_SEARCH_NUDGE
        for call in calls for message in call["messages"]
    )


def test_a_search_with_results_is_not_an_empty_search():
    empty = {"tool": "web_search", "result_preview": _NO_RESULT[:200]}
    useful = {"tool": "web_search", "result_preview": "Web search results for « stockage »"}
    assert _searches_came_back_empty([empty] * MAX_EMPTY_SEARCHES)
    assert not _searches_came_back_empty([empty] * (MAX_EMPTY_SEARCHES - 1))
    assert not _searches_came_back_empty([useful] + [empty] * MAX_EMPTY_SEARCHES)


# ── Appel au modèle en échec ───────────────────────────────────────────────
#
# Ollama a renvoyé une fois un HTTP 500 sur l'appel qui n'offrait plus que
# l'outil du document (budget épuisé) : la boucle s'arrêtait, et la réponse
# arrivait sans fichier.


def test_failed_call_is_retried_while_the_document_is_pending():
    result, calls, _shown, executed, _llm = _run_scripted(
        _STORAGE,
        _searches(1) + [None, _GENERATE_CALL, "C'est fait."],
        results={"web_search": _NO_RESULT},
    )
    assert executed == ["web_search", "generate_document"]
    # Le même appel, refait tel quel
    assert calls[2]["messages"] == calls[1]["messages"]
    assert calls[2]["tools"] == calls[1]["tools"]
    assert result == _SYNTHESIS


def test_a_single_retry_before_concluding():
    result, calls, _shown, executed, _llm = _run_scripted(
        _STORAGE, _searches(1) + [None, None], results={"web_search": _NO_RESULT}
    )
    assert executed == ["web_search"]
    assert len(calls) == 3
    # Synthèse de secours avec ce que la boucle a collecté
    assert result == _SYNTHESIS


@pytest.mark.parametrize(
    "user_input, turns",
    [
        # Pas de document demandé
        ("cherche les règles de stockage des produits chimiques", _searches(1) + [None]),
        # Document déjà créé (la demande continue après lui)
        (_STORAGE + " puis envoie-le par mail", [_GENERATE_CALL, None]),
        # Premier tour : sa réponse s'affichait peut-être déjà
        (_STORAGE, [None]),
    ],
)
def test_failed_call_is_not_retried(user_input, turns):
    _result, calls, _shown, _executed, _llm = _run_scripted(
        user_input, turns, results={"web_search": _NO_RESULT}
    )
    assert len(calls) == len(turns)


def test_ollama_error_body_is_logged(monkeypatch, capsys):
    """L'Ollama lancé par launch_unified.py n'écrit aucun journal : sans le
    corps de l'erreur, la cause d'un HTTP 500 restait inconnue."""

    class _ErrorResponse:
        status_code = 500
        text = '{"error":"failed to parse tool call"}'

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    monkeypatch.setattr(
        "core.chat_orchestrator._resilient_post", lambda *_args, **_kwargs: _ErrorResponse()
    )
    result = ChatOrchestrator()._call_ollama_smart_stream(
        llm=_ScriptedLLM(), messages=[], tools=[]
    )
    assert result is None
    assert 'HTTP 500 : {"error":"failed to parse tool call"}' in capsys.readouterr().out


# ── Synthèse dès le document créé ──────────────────────────────────────────
#
# Le tour qui suivait le document était rédigé puis jeté, et suivait parfois
# une étape inventée du plan : le modèle déplaçait le document qu'il venait de
# créer.


def test_the_synthesis_follows_the_document():
    result, calls, _shown, executed, _llm = _run_scripted(_STORAGE, [_GENERATE_CALL])
    assert executed == ["generate_document"]
    assert len(calls) == 1
    assert result == _SYNTHESIS


def test_a_follow_up_keeps_the_loop_going():
    move = {"name": "move_local_file", "arguments": {"source": "a.docx", "destination": "Projets"}}
    _result, _calls, _shown, executed, _llm = _run_scripted(
        _STORAGE + " puis déplace-le dans Projets",
        [_GENERATE_CALL, move, "C'est fait."],
        tools=_TOOLS + [{"type": "function", "function": {"name": "move_local_file"}}],
        results={"move_local_file": "Success: moved/renamed from a.docx to Projets"},
    )
    assert executed == ["generate_document", "move_local_file"]


def test_a_failed_document_keeps_the_loop_going():
    _result, calls, _shown, _executed, _llm = _run_scripted(
        _STORAGE,
        [_GENERATE_CALL, "Je n'ai pas pu créer le document."],
        results={"generate_document": "Error: generation failed: Ollama arrêté"},
    )
    assert len(calls) == 2


@pytest.mark.parametrize(
    "request_text, follow_up",
    [
        ("crée un rapport sur les ventes puis envoie-le par mail", True),
        ("génère un docx et déplace-le dans Projets", True),
        ("fais un PowerPoint, ensuite ouvre-le", True),
        ("crée un rapport depuis ces notes", False),
        ("rédige un compte rendu du sprint", False),
        (_STORAGE, False),
    ],
)
def test_follow_up_actions_are_detected(request_text, follow_up):
    assert bool(_FOLLOW_UP_RE.search(request_text)) is follow_up


# ── « Tableau » : données ou peinture ─────────────────────────────────────
#
# « génère moi un tableau excel fictif » partait en génération d'image :
# « tableau » y était lu comme une peinture.


class _ImageRouter:
    """Détection d'image d'AIEngine, sans initialiser le moteur."""

    _IMAGE_GEN_RE = AIEngine._IMAGE_GEN_RE
    _IMAGE_GEN_EXCLUDE_RE = AIEngine._IMAGE_GEN_EXCLUDE_RE
    is_image_generation_request = AIEngine.is_image_generation_request


@pytest.fixture(name="image_router")
def _image_router(monkeypatch):
    class _Config:
        @staticmethod
        def get(_key, default=None):
            return default

    # Indépendant du config.yaml local (image_generation.enabled)
    monkeypatch.setattr("core.ai_engine.get_config", _Config)
    return _ImageRouter()


_DATA_TABLES = [
    "génère moi un tableau excel fictif avec les données que tu veux",
    "génère un tableau comparatif des langages de programmation",
    "fais-moi un tableau des planètes du système solaire",
    "crée un tableau récapitulatif des ventes",
]
_PICTURES = [
    "génère un tableau impressionniste d'un port au coucher du soleil",
    "fais un tableau à l’huile représentant une forêt",
    "peins-moi un tableau de la mer",
    "génère moi une image de dauphin",
]


@pytest.mark.parametrize("query", _DATA_TABLES)
def test_data_tables_are_not_image_requests(image_router, query):
    assert image_router.is_image_generation_request(query) is False


@pytest.mark.parametrize("query", _PICTURES)
def test_paintings_and_images_still_are(image_router, query):
    assert image_router.is_image_generation_request(query) is True


def test_fallback_classifier_applies_the_same_rule():
    """Le classifieur de repli (sans Ollama) ne doit pas contredire le moteur."""
    from models.linguistic_patterns import LinguisticPatterns

    patterns = LinguisticPatterns()
    for query in _DATA_TABLES:
        assert "image_generation" not in patterns.detect_intent(query), query
    for query in _PICTURES:
        assert "image_generation" in patterns.detect_intent(query), query
