"""
Outils skills du modèle (core/skill_tools.py) et leur branchement : moteur du
chat (outils offerts, contexte du tour, accord avant une suppression), service
du chat (carte sous la réponse, commande « /nom »), conversation Code (outils
sur le PC, carte de la page Code, accord sur la carte) et routes de la fenêtre.

Pas d'Ollama : moteur, boucle agentique et extension VS Code sont simulés.
Chaque test a son propre data/skills/ (tests/conftest.py).
"""

import inspect
import io
import zipfile
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core import skill_tools, skills
from core.agentic_executor import build_system_prompt
from core.ai_engine import AIEngine
from core.chat_service import tool_label
from core.skill_tools import (CHAT_TOOLS, CODE_TOOLS, REFUSED, call_skill_tool, command_skill,
                              expand_command, mentions_skills, named_skills, prompt_block,
                              wants_skill_tools)
from interfaces.desktop.events import EventBus, validate_event
from interfaces.desktop.server import DesktopServer
from interfaces.desktop.skills import SkillsService
from relay import code_hub as hub_module
from test_chat_service import ask, chat_fixture, wait_for  # noqa: F401  pylint: disable=import-error,unused-import
from test_code_hub import (FakeExecutor, connect_vscode, hub_fixture,  # noqa: F401  pylint: disable=import-error,unused-import
                           loop_fixture, subscribe_phone, wait_until)
from test_desktop_server import AUTH, BASE, PORT, FakeApp  # pylint: disable=import-error

MAIL = "Rédige des e-mails professionnels. À utiliser pour écrire ou relire un mail."
STEPS = "# Mail\n\n- Salue\n- Va droit au but\n- Conclus"


@pytest.fixture(name="lib")
def lib_fixture():
    return skills.library()


# ── Quand les offrir, ce que le modèle en sait ───────────────────────────────


@pytest.mark.parametrize("text", [
    "Crée un skill pour mes mails", "quelles sont tes compétences ?", "Make me a skill",
    "crea una habilidad", "erstelle eine Fähigkeit", "создай навык", "スキルを作って",
    "帮我创建一个技能", "스킬을 만들어 줘", "أنشئ مهارة",
])
def test_messages_about_skills(text):
    assert mentions_skills(text)


def test_skill_tools_are_offered_only_when_useful(lib):
    assert not wants_skill_tools("Quelle heure est-il à Tokyo ?", lib)
    assert wants_skill_tools("Crée un skill de relecture", lib)
    assert not wants_skill_tools("Crée un skill", None)
    lib.create("mail", MAIL, STEPS)
    # Des skills existent : offerts à chaque message, toujours les mêmes (cache d'Ollama)
    assert wants_skill_tools("Quelle heure est-il à Tokyo ?", lib)


def test_prompt_block_lists_the_enabled_skills(lib):
    assert prompt_block(lib) == ""
    lib.create("mail", MAIL, STEPS)
    lib.create("revue", "Revue de code", STEPS)
    lib.set_enabled("revue", False)
    block = prompt_block(lib)
    assert "- `mail` : " + MAIL in block and "revue" not in block
    assert "use_skill" in block
    lib.set_enabled("mail", False)
    assert "Aucun skill activé" in prompt_block(lib)


def test_named_skills(lib):
    mail = lib.create("redaction-mail", MAIL, STEPS)
    lib.create("pdf", "Travaille les PDF", STEPS)
    lib.create("mail", "Autre", STEPS)
    # Un nom à tirets, tel quel, suffit
    assert [s.name for s in named_skills("Fais-le avec redaction-mail stp", lib)] == [
        "redaction-mail"]
    # Un nom d'un seul mot : seulement avec le mot « skill »
    assert named_skills("Résume ce PDF", lib) == []
    assert [s.name for s in named_skills("Utilise le skill pdf", lib)] == ["pdf"]
    # Le plus long l'emporte (« mail » est dans « redaction-mail »)
    assert [s.name for s in named_skills("le skill redaction mail", lib)] == ["redaction-mail"]
    lib.set_enabled(mail.id, False)
    assert named_skills("avec redaction-mail", lib, enabled_only=True) == []
    assert [s.name for s in named_skills("avec redaction-mail", lib)] == ["redaction-mail"]


def test_slash_command_of_a_skill(lib):
    lib.create("mail", MAIL, STEPS)
    expanded = expand_command("/mail Écris à Paul pour décaler la réunion", lib)
    # Le skill nommé, ses instructions viennent comme celles de tout skill nommé (le vrai
    # modèle écrivait sinon le mail dans un fichier)
    assert expanded == "Avec le skill mail : Écris à Paul pour décaler la réunion"
    assert [skill.name for skill in skill_tools.named_skills(expanded, lib)] == ["mail"]
    assert expand_command("/mail", lib) == "Applique le skill mail à la conversation en cours."
    assert expand_command("/inconnu texte", lib) is None
    assert expand_command("pas une commande", lib) is None
    lib.set_enabled("mail", False)
    assert command_skill("/mail x", lib) is None
    assert skill_tools.commands(lib) == []
    lib.set_enabled("mail", True)
    assert skill_tools.commands(lib, "/ma") == [{"command": "mail", "title": "",
                                                "description": MAIL}]


def test_a_skill_applied_by_command_or_by_name_needs_no_plan(lib):
    lib.create("redaction-mail", MAIL, STEPS)
    assert skill_tools.applies_skill(expand_command("/redaction-mail Écris à Paul", lib), lib)
    assert skill_tools.applies_skill("Avec redaction-mail, écris à Paul", lib)
    assert not skill_tools.applies_skill("Écris un mail à Paul pour décaler la réunion", lib)
    assert not skill_tools.applies_skill("", lib)


def test_the_orchestrator_skips_its_plan_when_asked():
    from core.chat_orchestrator import ChatOrchestrator  # pylint: disable=import-outside-toplevel

    planned = []
    orchestrator = ChatOrchestrator()
    orchestrator._should_plan = lambda *_args: True  # pylint: disable=protected-access
    orchestrator._generate_plan_stream = (  # pylint: disable=protected-access
        lambda *_args, **_kwargs: planned.append(1) or ["Créer le fichier"])
    orchestrator._call_ollama_smart_stream = (  # pylint: disable=protected-access
        lambda **_kwargs: {"content": "Bonjour Paul, la réunion est décalée à mardi.",
                           "tool_calls": [], "streamed": False})
    import test_memory_chat as harness  # pylint: disable=import-error,import-outside-toplevel

    llm = harness._LLM()  # pylint: disable=protected-access
    for plan in (False, True):
        orchestrator.run(user_input="Écris à Paul pour décaler la réunion de lundi à mardi.",
                         tools=_tools("web_search", "use_skill", "write_local_file"),
                         tool_executor=lambda _name, _arguments: "", llm=llm,
                         system_prompt="Tu es My_AI.", on_token=lambda _token: None,
                         on_thinking_token=lambda _token: None, plan=plan)
        assert len(planned) == (1 if plan else 0)


@pytest.mark.parametrize("text, change", [
    ("Dans le skill revue-code, ajoute une règle : vérifier les noms.", True),
    ("Retiens dans le skill revue-code que les noms doivent être explicites.", True),
    ("Crée un skill qui m'aide à rédiger des comptes rendus.", True),
    ("Mets à jour le skill redaction-mail-pro : signe « Camille Martin ».", True),
    ("Supprime le skill pdf-outils.", True),
    ("Add a rule to the code-review skill.", True),
    ("Comment modifier un skill ?", False),
    ("Quels skills as-tu ?", False),
    ("Ajoute une règle à mon fichier .eslintrc.", False),
])
def test_what_asks_a_skill_change(text, change):
    assert skill_tools.asks_skill_change(text) is change


def test_a_skill_change_that_saved_nothing_is_asked_again():
    """« Retiens dans le skill revue-code que… » : le vrai modèle lisait le skill, puis
    concluait « l'ajout a bien été enregistré » sans update_skill. Une relance, une
    seule ; sans changement demandé, ou une fois le skill enregistré, aucune."""
    from core.chat_orchestrator import (  # pylint: disable=import-outside-toplevel
        _PENDING_SKILL_NUDGE, ChatOrchestrator)
    import test_memory_chat as harness  # pylint: disable=import-error,import-outside-toplevel

    def answer(change, replies):
        sent, called = [], []

        def turn(**kwargs):
            sent.append([dict(message) for message in kwargs["messages"]])
            reply = replies.pop(0)
            if isinstance(reply, dict):
                return {"content": "", "tool_calls": [{"function": reply}], "streamed": False}
            return {"content": reply, "tool_calls": [], "streamed": False}

        orchestrator = ChatOrchestrator()
        orchestrator._call_ollama_smart_stream = turn  # pylint: disable=protected-access
        orchestrator._stream_synthesis = lambda **_kwargs: "Synthèse."  # pylint: disable=protected-access
        orchestrator.run(
            user_input="Retiens dans le skill revue-code que les noms doivent être explicites.",
            tools=_tools("use_skill", "update_skill"),
            tool_executor=lambda name, _arguments: called.append(name) or "Fait.",
            llm=harness._LLM(), system_prompt="Tu es My_AI.",  # pylint: disable=protected-access
            on_token=lambda _token: None, skill_change=change)
        nudged = [messages for messages in sent if messages[-1]["content"] == _PENDING_SKILL_NUDGE]
        return called, len(nudged)

    use = {"name": "use_skill", "arguments": {"name": "revue-code"}}
    update = {"name": "update_skill", "arguments": {"name": "revue-code", "append": "- Noms"}}
    claim = "L'ajout a bien été enregistré dans le skill."
    assert answer(True, [use, claim, update, "C'est fait."]) == (["use_skill", "update_skill"], 1)
    assert answer(True, [use, claim, claim]) == (["use_skill"], 1)  # une seule relance
    assert answer(False, [use, claim]) == (["use_skill"], 0)
    assert answer(True, [use, update, "C'est fait."]) == (["use_skill", "update_skill"], 0)


def test_chat_and_code_tools_have_the_same_names():
    chat_names = [tool["function"]["name"] for tool in CHAT_TOOLS]
    assert chat_names == [tool["name"] for tool in CODE_TOOLS]
    assert all("__" not in tool["name"] for tool in CODE_TOOLS)  # « __ » : un outil MCP


# ── Exécution ────────────────────────────────────────────────────────────────


def test_use_create_update_delete(lib):
    created = call_skill_tool(lib, "create_skill", {"name": "Relecture contrat",
                                                    "description": "Relis un contrat",
                                                    "instructions": "- Lis tout"})
    assert not created.is_error and created.action == "created"
    assert created.skill["name"] == "relecture-contrat"
    assert "nom normalisé" in created.text

    (skills.SKILLS_DIR / "relecture-contrat" / "clauses.md").write_text("Clauses", "utf-8")
    used = call_skill_tool(lib, "use_skill", {"name": "relecture contrat"})
    assert used.action == "used" and "- Lis tout" in used.text and "clauses.md" in used.text
    file = call_skill_tool(lib, "use_skill", {"name": "relecture-contrat", "file": "clauses.md"})
    assert file.text.endswith("Clauses")

    nothing = call_skill_tool(lib, "update_skill", {"name": "relecture-contrat"})
    assert nothing.is_error
    updated = call_skill_tool(lib, "update_skill", {"name": "relecture-contrat",
                                                    "instructions": "- Lis deux fois"})
    assert updated.action == "updated" and "instructions" in updated.text
    assert lib.get("relecture-contrat").description == "Relis un contrat"

    refused = call_skill_tool(lib, "delete_skill", {"name": "relecture-contrat"})
    assert refused.is_error and refused.text == REFUSED.format(name="relecture-contrat")
    assert refused.text.startswith("[Appel refusé")  # échec, pour la boucle et la fenêtre
    assert lib.get("relecture-contrat") is not None
    deleted = call_skill_tool(lib, "delete_skill", {"name": "relecture-contrat"},
                              confirm_delete=lambda skill: skill.name == "relecture-contrat")
    assert deleted.action == "deleted" and lib.get("relecture-contrat") is None


def test_update_adds_or_replaces_a_passage_and_keeps_the_rest(lib):
    """« Ajoute une règle » : le vrai modèle renvoyait en « instructions » 13 à 18 des 33
    lignes d'un skill long, et le reste disparaissait. append et old_text/new_text
    changent une partie ; un texte complet qui perd une bonne partie du skill est refusé,
    sauf avec rewrite."""
    steps = "\n".join(f"- Règle {index}" for index in range(1, 11))
    lib.create("guide", MAIL, steps)

    added = call_skill_tool(lib, "update_skill", {"name": "guide", "append": "- Règle 11"})
    assert added.action == "updated" and "ajout à la fin" in added.text
    assert lib.get("guide").instructions == steps + "\n- Règle 11"

    replaced = call_skill_tool(lib, "update_skill", {"name": "guide", "old_text": "- Règle 3",
                                                     "new_text": "- Règle trois"})
    assert "passage remplacé" in replaced.text
    assert "- Règle trois" in lib.get("guide").instructions
    assert "- Règle 3\n" not in lib.get("guide").instructions

    for arguments, words in (
            ({"old_text": "- Règle 42", "new_text": "x"}, "ne se trouve pas"),
            ({"old_text": "- Règle 1", "new_text": "x"}, "apparaît 3 fois"),  # 1, 10, 11
            ({"old_text": "- Règle 2"}, "Donne « new_text »"),
            ({"append": "- Règle 12", "instructions": "- Tout"}, "pas les deux")):
        error = call_skill_tool(lib, "update_skill", {"name": "guide", **arguments})
        assert error.is_error and words in error.text, (arguments, error.text)
    before = lib.get("guide").instructions

    shortened = call_skill_tool(lib, "update_skill", {"name": "guide",
                                                      "instructions": "- Règle 11\n- Règle 12"})
    assert shortened.is_error and shortened.text.startswith("[Modification refusée]")
    assert "« append »" in shortened.text and lib.get("guide").instructions == before
    # Une règle reformulée (une ligne perdue) passe ; une réécriture demandée aussi
    reworded = before.replace("- Règle 5", "- Règle cinq")
    assert not call_skill_tool(lib, "update_skill", {"name": "guide",
                                                     "instructions": reworded}).is_error
    rewritten = call_skill_tool(lib, "update_skill", {"name": "guide", "rewrite": "true",
                                                      "instructions": "- Une seule règle"})
    assert not rewritten.is_error and lib.get("guide").instructions == "- Une seule règle"
    # Tout le texte redonné dans append, puis la règle : seule la règle est ajoutée
    again = call_skill_tool(lib, "update_skill", {"name": "guide",
                                                  "append": "\n- Une seule règle\n- Une autre"})
    assert not again.is_error and lib.get("guide").instructions == "- Une seule règle\n- Une autre"
    same = call_skill_tool(lib, "update_skill", {"name": "guide", "append": "- Une autre"})
    assert same.is_error and "déjà dans les instructions" in same.text


def test_tool_errors_are_readable_by_the_model(lib):
    missing = call_skill_tool(lib, "use_skill", {"name": "absent"})
    assert missing.is_error and missing.text == "Erreur : Aucun skill ne s'appelle « absent »."
    bad = call_skill_tool(lib, "create_skill", {"name": "x", "description": "",
                                                "instructions": "y"})
    assert bad.is_error and bad.text.startswith("Erreur : Le skill « x » n'a pas de description")
    assert call_skill_tool(None, "use_skill", {}).is_error
    assert call_skill_tool(lib, "autre", {}).is_error


def test_chat_tool_labels():
    assert tool_label("create_skill", {"name": "Relecture contrat"}) == (
        "🧩 Création du skill : relecture-contrat")
    assert tool_label("use_skill", {"name": "mail"}) == "🧩 Lecture du skill : mail"
    assert tool_label("delete_skill", {"name": "mail"}) == "🧩 Suppression du skill : mail"


# ── Moteur du chat ───────────────────────────────────────────────────────────


def _engine(lib):
    return SimpleNamespace(_skills=lambda: lib, logger=SimpleNamespace(warning=print))


def _tools(*names):
    return [{"type": "function", "function": {"name": name}} for name in names]


def test_engine_hides_the_skill_tools_when_no_skill_exists(lib):
    engine = _engine(lib)
    tools = _tools("web_search", "calculate", *skill_tools.SKILL_TOOL_NAMES)
    keep = AIEngine._without_idle_skill_tools  # pylint: disable=protected-access
    # Sans skill : les outils d'avant, à l'octet près
    assert keep(engine, tools, "Bonjour") == _tools("web_search", "calculate")
    assert keep(engine, tools, "Crée un skill") == tools
    lib.create("mail", MAIL, STEPS)
    assert keep(engine, tools, "Bonjour") == tools


def test_engine_turn_context(lib):
    engine = _engine(lib)
    context = AIEngine._skills_context  # pylint: disable=protected-access
    assert context(engine, "Bonjour", True) == ""
    assert "create_skill en crée un" in context(engine, "Crée un skill", True)
    lib.create("redaction-mail", MAIL, STEPS)
    listed = context(engine, "Écris un mail à Paul", True)
    assert "- `redaction-mail` : " in listed and STEPS not in listed
    named = context(engine, "Avec redaction-mail, écris à Paul", True)
    assert STEPS in named and "nommé dans le message" in named
    # Sans outils : seulement les instructions d'un skill nommé
    assert context(engine, "Écris un mail", False) == ""
    assert STEPS in context(engine, "Avec redaction-mail", False)


def test_engine_runs_a_skill_tool_with_its_card_and_its_confirmation(lib):
    engine = _engine(lib)
    calls, results, cards, asked = [], [], [], []
    run = AIEngine._run_skill_tool  # pylint: disable=protected-access

    def confirm(info, arguments):
        asked.append((info["kind"], info["title"], arguments))
        return "deny" if len(asked) == 1 else "once"

    kwargs = dict(on_tool_call=lambda name, args: calls.append(name),
                  on_tool_result=lambda name, args, result: results.append(result),
                  on_tool_confirm=confirm,
                  on_skill=lambda action, skill: cards.append((action, skill["name"])))
    text = run(engine, "create_skill", {"name": "mail", "description": MAIL,
                                        "instructions": STEPS}, **kwargs)
    assert text == "Skill « mail » créé." and cards == [("created", "mail")]
    assert run(engine, "delete_skill", {"name": "mail"}, **kwargs).startswith("[Appel refusé")
    assert lib.get("mail") is not None
    assert run(engine, "delete_skill", {"name": "mail"}, **kwargs) == "Skill « mail » supprimé."
    assert asked == [("delete_skill", "mail", {"name": "mail"})] * 2
    assert calls == ["create_skill", "delete_skill", "delete_skill"]
    assert cards == [("created", "mail"), ("deleted", "mail")] and len(results) == 3
    # Sans personne pour confirmer (appel sans fenêtre) : jamais de suppression
    lib.create("autre", MAIL, STEPS)
    assert run(engine, "delete_skill", {"name": "autre"}).startswith("[Appel refusé")


def test_the_tool_loop_of_process_query_stream_runs_a_skill_tool(lib):
    """Le chemin entier du moteur : process_query_stream → boucle d'outils →
    tool_executor → outil skills, carte rendue par on_skill (un on_skill perdu entre
    process_query_stream et _process_query_stream faisait planter chaque appel)."""
    from test_prime_chat_prompt import _engine, _FakeLLM  # pylint: disable=import-error,import-outside-toplevel

    engine = _engine(_FakeLLM())

    def run(**kwargs):
        return kwargs["tool_executor"]("create_skill", {"name": "mail", "description": MAIL,
                                                        "instructions": STEPS})

    engine._chat_orchestrator = SimpleNamespace(run=run)  # pylint: disable=protected-access
    rows, cards = [], []
    answer = engine.process_query_stream(
        "Crée un skill pour mes mails", on_token=lambda _token: None,
        on_tool_call=lambda name, _args: rows.append(name),
        on_skill=lambda action, skill: cards.append((action, skill["name"])))
    assert answer == "Skill « mail » créé."
    assert rows == ["create_skill"] and cards == [("created", "mail")]
    assert lib.get("mail").origin == "chat"


def test_after_reading_a_skill_the_answer_follows_it(lib, monkeypatch, tmp_path):
    """Seul un skill lu (use_skill) : la synthèse demande d'appliquer ses instructions,
    sans les consignes qui font résumer ce qui a été fait (le vrai modèle décrivait le
    mail demandé au lieu de l'écrire). Avec d'autres outils, ces consignes restent."""
    import test_memory_chat as harness  # pylint: disable=import-error,import-outside-toplevel
    from core import chat_orchestrator  # pylint: disable=import-outside-toplevel
    from core.knowledge_base_manager import KnowledgeBaseManager  # pylint: disable=import-outside-toplevel

    lib.create("redaction-mail", MAIL, STEPS)
    server = harness._Ollama()  # pylint: disable=protected-access
    monkeypatch.setattr(chat_orchestrator, "_resilient_post", server.post)
    kb = KnowledgeBaseManager(db_path=str(tmp_path / "facts.db"))
    try:
        engine = harness._engine(kb)  # pylint: disable=protected-access
        engine.mcp_manager.get_ollama_tools = lambda: [
            harness._tool("web_search"), harness._tool("use_skill")]  # pylint: disable=protected-access
        last = []
        for calls in ([{"name": "use_skill", "arguments": {"name": "redaction-mail"}}],
                      [{"name": "use_skill", "arguments": {"name": "redaction-mail"}},
                       {"name": "web_search", "arguments": {"query": "congés"}}]):
            server.replies.extend([*calls, "Objet : vendredi",
                                   "Objet : congé vendredi. Bonjour Pierre, je souhaite…"])
            answer = engine.process_query_stream("Écris un mail à Pierre pour poser vendredi.",
                                                 on_token=lambda _token: None)
            assert answer.startswith("Objet : congé vendredi")
            last.append(server.requests[-1]["messages"][-1]["content"])
    finally:
        kb.close()
    assert "Les instructions du skill sont ci-dessus" in last[0]
    assert "Tu interviens en bout de processus" not in last[0]
    assert "Tu interviens en bout de processus" in last[1]
    assert "Suis aussi les instructions du skill lu" in last[1]


# ── Service du chat ──────────────────────────────────────────────────────────


def test_a_skill_card_is_kept_with_the_answer(chat):
    card = {"id": "abc", "name": "mail", "description": MAIL}
    chat.engine.script = [("tool", "create_skill", {"name": "mail"}),
                          ("skill", "created", card), ("skill", "updated", card),
                          ("token", "Le skill est prêt.")]
    ask(chat, "Crée un skill mail")

    saved = wait_for(chat.events, "skill.saved")
    for event in saved:
        validate_event(event)
    assert saved[-1]["payload"]["skills"] == [{**card, "action": "created"}]
    answer = chat.service.snapshot()["messages"][-1]
    assert answer["skills"] == [{**card, "action": "created"}]
    assert answer["tool_calls"][0]["label"] == "🧩 Création du skill : mail"

    # Supprimé dans la même réponse : plus de carte
    chat.engine.script = [("skill", "created", {**card, "id": "x2", "name": "tmp"}),
                          ("skill", "deleted", {**card, "id": "x2", "name": "tmp"}),
                          ("token", "Fait.")]
    ask(chat, "Crée puis supprime")
    assert "skills" not in chat.service.snapshot()["messages"][-1]


def test_a_skill_command_is_expanded_before_the_engine(chat, lib):
    lib.create("mail", MAIL, STEPS)
    ask(chat, "/mail Écris à Paul")
    sent = [call[1] for call in chat.engine.calls
            if isinstance(call, tuple) and call[0] == "process_query_stream"][-1]
    assert sent == "Avec le skill mail : Écris à Paul"
    # La bulle garde ce que l'utilisateur a tapé, la mémoire ne lit pas le skill
    assert chat.service.snapshot()["messages"][-2]["text"] == "/mail Écris à Paul"
    assert chat.engine.stream_kwargs["memory_text"] == ""


def test_deleting_a_skill_asks_the_window(chat):
    """Accord demandé comme pour un outil MCP, sous sa propre forme (delete_skill)."""
    info = {"kind": "delete_skill", "server": "My_AI", "tool": "delete_skill",
            "title": "mail", "description": MAIL, "destructive": True}
    chat.engine.script = [("mcp_confirm", info, {"name": "mail"}), ("token", "Bon.")]
    chat.service.send("Supprime le skill mail")
    request = wait_for(chat.events, "confirm.request")[0]
    validate_event(request)
    view = request["payload"]
    assert (view["kind"], view["name"], view["description"]) == ("delete_skill", "mail", MAIL)
    chat.service.confirm(view["confirm_id"], True)
    wait_for(chat.events, "assistant.done")
    assert chat.engine.mcp_answers == ["once"]


# ── Conversation Code ────────────────────────────────────────────────────────


async def create_a_skill(run):
    call = {"call_id": "s1", "name": "create_skill",
            "input": {"name": "Commits", "description": "Messages de commit en français",
                      "instructions": "- Verbe à l'infinitif"}}
    run["on_tool_call_announced"](call)
    result = await run["tool_executor"].call(call_id="s1", name="create_skill",
                                             input_data=call["input"])
    run["on_tool_result"]("s1", result)
    run["on_chunk"]("Skill créé.", 1)
    return "Skill créé."


async def delete_a_skill(run):
    call = {"call_id": "d1", "name": "delete_skill", "input": {"name": "commits"}}
    run["on_tool_call_announced"](call)
    result = await run["tool_executor"].call(call_id="d1", name="delete_skill",
                                             input_data=call["input"])
    run["on_tool_result"]("d1", result)
    run["on_chunk"](result["content"], 1)
    return result["content"]


def _system_prompt(hub):
    return hub._llm_history[0]["content"]  # pylint: disable=protected-access


def test_code_prompt_is_unchanged_without_skills(hub, loop, lib):
    _link, vscode = connect_vscode(hub, loop)
    hub.send("Salut", "vscode")
    wait_until(lambda: vscode.of("response"))
    workspace = "Workspace folders:\n- My_AI (C:\\dev\\My_AI)\nPlatform: win32"
    assert _system_prompt(hub) == build_system_prompt(workspace, language="fr")
    assert "use_skill" not in _system_prompt(hub)

    lib.create("mail", MAIL, STEPS)
    hub.send("Et maintenant ?", "vscode")
    wait_until(lambda: len(vscode.of("response")) == 2)
    prompt = _system_prompt(hub)
    assert "# Skills" in prompt and "- `mail` : " in prompt and "### delete_skill" in prompt


def test_code_creates_a_skill_on_the_pc_with_its_card(hub, loop, lib):
    FakeExecutor.script = create_a_skill
    _link, vscode = connect_vscode(hub, loop)
    phone = subscribe_phone(hub)
    events = []
    hub.subscribe(events.append)

    hub.send("Crée un skill pour mes messages de commit", "desktop")
    wait_until(lambda: phone.of("code_done"))

    assert not vscode.of("tool_use")  # exécuté sur le PC
    tools = vscode.of("code_tool")
    assert [tool["status"] for tool in tools] == ["requested", "running", "completed"]
    card = tools[-1]["skill"]
    assert (card["name"], card["action"]) == ("commits", "created")
    assert lib.get("commits").origin == "code"
    for event in events:
        if event["type"] == "tool":
            payload = {key: value for key, value in event.items() if key not in ("type", "client")}
            validate_event({"type": "code.tool", "conversation_id": None, "message_id": None,
                            "seq": 1, "payload": payload})
    # La carte reste dans la conversation enregistrée (page Code rouverte)
    stored = hub.snapshot()["messages"][-1]["parts"]
    assert next(part for part in stored if part.get("kind") == "tool")["skill"]["id"] == card["id"]


@pytest.mark.parametrize("decision, kept", [("deny", True), ("allow-once", False)])
def test_code_deletes_a_skill_after_its_card_is_approved(hub, loop, lib, decision, kept):
    lib.create("commits", MAIL, STEPS)
    FakeExecutor.script = delete_a_skill
    _link, vscode = connect_vscode(hub, loop)
    phone = subscribe_phone(hub)

    hub.send("Supprime le skill commits", "vscode")
    wait_until(lambda: any(tool["status"] == "awaiting-approval"
                           for tool in vscode.of("code_tool")))
    asking = [tool for tool in phone.of("code_tool") if tool["status"] == "awaiting-approval"][0]
    assert asking["options"] == ["allow-once", "deny"] and asking["host"] is True
    assert not hub.approve("d1", "allow-tool")  # pas une réponse proposée
    assert hub.approve("d1", decision)
    wait_until(lambda: phone.of("code_done"))

    assert (lib.get("commits") is not None) is kept
    final = phone.of("code_tool")[-1]
    assert final["status"] == ("denied" if kept else "completed")
    assert "options" not in final
    if kept:
        assert final["output"].startswith("[Appel refusé")


def test_code_slash_command_and_named_skill_reach_the_model(hub, loop, lib):
    lib.create("redaction-mail", MAIL, STEPS)
    seen = []

    async def remember(run):
        seen.append(run["user_message"])
        return "Ok."

    FakeExecutor.script = remember
    _link, vscode = connect_vscode(hub, loop)
    hub.send("/redaction-mail Relance le client", "vscode")
    wait_until(lambda: vscode.of("response"))
    hub.send("Avec redaction-mail, écris au support", "vscode")
    wait_until(lambda: len(vscode.of("response")) == 2)

    # « /nom » : le skill nommé, ses instructions jointes au message comme pour l'autre
    assert seen[0].startswith("Avec le skill redaction-mail : Relance le client\n\n")
    assert STEPS in seen[0]
    assert seen[1].startswith("Avec redaction-mail, écris au support") and STEPS in seen[1]
    # La conversation montre ce qui a été tapé
    users = [m["text"] for m in hub.snapshot()["messages"] if m["role"] == "user"]
    assert users == ["/redaction-mail Relance le client", "Avec redaction-mail, écris au support"]


# ── Routes de la fenêtre ─────────────────────────────────────────────────────


@pytest.fixture(name="client")
def client_fixture():
    bus = EventBus()
    events = []
    bus.subscribe(events.append)
    app = FakeApp(None, bus)
    app.skills = SkillsService()
    app.notify = lambda level, message: bus.publish("notification",
                                                    {"level": level, "message": message})
    server = DesktopServer(app)
    server.port = PORT
    return SimpleNamespace(http=TestClient(server.fastapi, base_url=BASE), events=events)


def _archive(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def test_skill_routes(client, tmp_path):
    http = client.http
    created = http.post("/api/skills", headers=AUTH, json={
        "name": "Mail pro", "description": MAIL, "instructions": STEPS})
    assert created.status_code == 200 and created.json()["name"] == "mail-pro"
    skill_id = created.json()["id"]
    assert http.post("/api/skills", headers=AUTH, json={
        "name": "mail-pro", "description": MAIL, "instructions": STEPS}).status_code == 409

    listed = http.get("/api/skills", headers=AUTH).json()["skills"]
    assert [(s["name"], s["file_count"]) for s in listed] == [("mail-pro", 0)]
    detail = http.get(f"/api/skills/{skill_id}", headers=AUTH).json()
    assert detail["instructions"] == STEPS and detail["files"] == []

    updated = http.put(f"/api/skills/{skill_id}", headers=AUTH, json={
        "name": "mail-pro", "description": "Autre", "instructions": STEPS + "\n- Signe"})
    assert updated.json()["description"] == "Autre"
    off = http.put(f"/api/skills/{skill_id}/enabled", headers=AUTH, json={"enabled": False})
    assert off.json()["enabled"] is False

    target = tmp_path / "export.skill"
    exported = http.post(f"/api/skills/{skill_id}/export", headers=AUTH,
                         json={"format": "skill", "path": str(target)})
    assert exported.json()["path"] == str(target) and zipfile.is_zipfile(target)
    assert http.post(f"/api/skills/{skill_id}/export", headers=AUTH,
                     json={"format": "md"}).json()["path"].endswith("mail-pro.md")

    assert http.delete(f"/api/skills/{skill_id}", headers=AUTH).json() == {"ok": True}
    assert http.get(f"/api/skills/{skill_id}", headers=AUTH).status_code == 409
    notices = [e["payload"]["message"] for e in client.events if e["type"] == "notification"]
    assert "✅ Skill créé" in notices and "🗑️ Skill supprimé" in notices


def test_import_routes_ask_before_replacing(client, tmp_path):
    http = client.http
    archive = tmp_path / "pack.zip"
    archive.write_bytes(_archive({"a/SKILL.md": "---\nname: a\ndescription: A\n---\nCorps A",
                                  "b/SKILL.md": "---\nname: b\ndescription: B\n---\nCorps B"}))
    first = http.post("/api/skills/import", headers=AUTH, json={"paths": [str(archive)]}).json()
    assert [s["name"] for s in first["imported"]] == ["a", "b"] and first["conflict"] == []

    again = http.post("/api/skills/import", headers=AUTH, json={"paths": [str(archive)]}).json()
    assert again["conflict"] == ["a", "b"] and again["imported"] == [] and again["message"]
    kept = http.post("/api/skills/import", headers=AUTH,
                     json={"paths": [str(archive)], "on_conflict": "keep"}).json()
    assert [s["name"] for s in kept["imported"]] == ["a-2", "b-2"]

    # Navigateur : le fichier d'abord, puis son import
    uploaded = http.post("/api/skills/upload", headers=AUTH,
                         files={"file": ("SKILL.md", b"---\nname: c\ndescription: C\n---\nC")})
    path = uploaded.json()["path"]
    assert http.post("/api/skills/import", headers=AUTH,
                     json={"paths": [path]}).json()["imported"][0]["name"] == "c"

    bad = tmp_path / "x.png"
    bad.write_bytes(b"\x89PNG")
    refused = http.post("/api/skills/import", headers=AUTH, json={"paths": [str(bad)]}).json()
    assert refused["imported"] == [] and refused["failed"][0]["source"] == "x.png"

    everything = tmp_path / "tous.zip"
    assert http.post("/api/skills/export", headers=AUTH,
                     json={"path": str(everything)}).status_code == 200
    assert len(zipfile.ZipFile(everything).namelist()) == 5


def test_slash_commands_list_the_skills(client, lib):
    lib.create("mail", MAIL, STEPS)
    commands = client.http.get("/api/prompts/commands?prefix=ma", headers=AUTH).json()["commands"]
    assert {"command": "mail", "title": "", "description": MAIL, "skill": True} in commands


def test_window_hears_skill_changes_from_anywhere(lib, monkeypatch):
    """Un skill créé par le chat ou la conversation Code : le panneau ouvert se relit, et
    le premier skill relit d'avance le prompt du chat (outils skills offerts)."""
    from interfaces.desktop.lifecycle import DesktopApp  # pylint: disable=import-outside-toplevel

    primed, published = [], []
    app = DesktopApp.__new__(DesktopApp)
    app.bus = SimpleNamespace(publish=lambda kind, payload: published.append((kind, payload)))
    app.chat = SimpleNamespace(prime_prompt=lambda: primed.append(1))
    app._skills = None  # pylint: disable=protected-access
    app._has_skills = None  # pylint: disable=protected-access
    import threading  # pylint: disable=import-outside-toplevel
    app._services_lock = threading.RLock()  # pylint: disable=protected-access
    del monkeypatch
    _ = app.skills
    lib.create("mail", MAIL, STEPS)
    lib.update("mail", description="Autre")
    lib.delete("mail")
    assert [kind for kind, _payload in published] == ["skills.changed"] * 3
    assert [payload["action"] for _kind, payload in published] == ["created", "updated", "deleted"]
    for kind, payload in published:
        validate_event({"type": kind, "conversation_id": None, "message_id": None, "seq": 1,
                        "payload": payload})
    assert primed == [1, 1]  # premier skill créé, dernier supprimé


def test_skill_tools_follow_skills_dir_in_every_module(tmp_path, monkeypatch):
    """Le chat, le Relay et la conversation Code lisent la même bibliothèque."""
    monkeypatch.setattr(skills, "SKILLS_DIR", tmp_path / "partage")
    skills.library().create("partage", MAIL, STEPS)
    assert hub_module._skills_for("Bonjour").section is not None  # pylint: disable=protected-access
    assert inspect.iscoroutinefunction(hub_module.CodeHub._host_approval)  # pylint: disable=protected-access
