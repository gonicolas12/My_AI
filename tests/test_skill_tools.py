"""
Outils skills du modèle (core/skill_tools.py) et leur branchement : moteur du
chat (outils offerts, contexte du tour, accord avant une suppression), service
du chat (carte sous la réponse, commande « /nom »), conversation Code (outils
sur le PC, carte de la page Code, accord sur la carte) et routes de la fenêtre.

Pas d'Ollama : moteur, boucle agentique et extension VS Code sont simulés.
Chaque test a son propre data/skills/ (tests/conftest.py).
"""

import hashlib
import inspect
import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core import skill_scripts, skill_tools, skills
from core.agentic_executor import build_system_prompt
from core.ai_engine import AIEngine
from core.chat_service import tool_label
from core.skill_tools import (CHAT_TOOLS, CODE_TOOLS, REFUSED, REFUSED_UPDATE, call_skill_tool,
                              command_skill, expand_command, mentions_skills, named_skills,
                              prompt_block, wants_skill_tools)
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
    assert "- `mail`: " + MAIL in block and "revue" not in block
    assert "use_skill" in block
    lib.set_enabled("mail", False)
    assert "No skill enabled" in prompt_block(lib)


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
    assert skill_tools.commands(lib, "/ma") == [{"command": "mail", "name": "mail", "title": "",
                                                "description": MAIL}]


def test_a_skill_named_like_a_prompt_keeps_its_own_command(lib):
    """Un prompt /mail et un skill mail : le menu « / » propose les deux, le skill sous
    « /skill:mail », que le chat et la conversation Code déroulent en skill."""
    lib.create("mail", MAIL, STEPS)
    lib.create("redaction-mail", MAIL, STEPS)
    assert skill_tools.commands(lib, "/ma", taken=["code", "Mail"]) == [
        {"command": "skill:mail", "name": "mail", "title": "", "description": MAIL}]
    # Sans homonyme, le skill garde « /nom »
    assert [item["command"] for item in skill_tools.commands(lib, "/red", taken=["mail"])] == [
        "redaction-mail"]
    # « /skill: » : chaque skill, sous sa commande explicite
    assert sorted(item["command"] for item in skill_tools.commands(lib, "/skill:")) == [
        "skill:mail", "skill:redaction-mail"]
    assert [item["command"] for item in skill_tools.commands(lib, "/Skill:red")] == [
        "skill:redaction-mail"]
    skill, request = command_skill("/skill:mail Relance Paul", lib)
    assert (skill.name, request) == ("mail", "Relance Paul")
    assert expand_command("/skill:mail Relance Paul", lib) == "Avec le skill mail : Relance Paul"
    assert expand_command("/skill:inconnu texte", lib) is None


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


@pytest.mark.parametrize("tool, result, more_tools", [
    ("update_skill", REFUSED_UPDATE.format(name="revue-code"), False),
    ("delete_skill", REFUSED.format(name="revue-code"), False),
    ("run_skill_script", skill_tools.REFUSED_SCRIPT.format(script="s.py", name="revue-code"),
     False),
    ("update_skill", "Skill « revue-code » modified (instructions).", True),
])
def test_a_refused_skill_change_is_answered_without_another_tool(tool, result, more_tools):
    """Modification, suppression ou script refusés : la réponse tout de suite. Avec la
    relance « appelle un nouvel outil », le vrai modèle continuait 2 refus sur 6 (une
    recherche web, deux nouvelles tentatives). Accepté, la boucle continue comme avant."""
    from core.chat_orchestrator import ChatOrchestrator  # pylint: disable=import-outside-toplevel
    import test_memory_chat as harness  # pylint: disable=import-error,import-outside-toplevel

    offered = []
    replies = [{"name": tool, "arguments": {"name": "revue-code"}}, "Voilà."]

    def turn(**kwargs):
        offered.append([item["function"]["name"] for item in kwargs["tools"] or []])
        reply = replies.pop(0) if replies else "Voilà."
        if isinstance(reply, dict):
            return {"content": "", "tool_calls": [{"function": reply}], "streamed": False}
        return {"content": reply, "tool_calls": [], "streamed": False}

    orchestrator = ChatOrchestrator()
    orchestrator._call_ollama_smart_stream = turn  # pylint: disable=protected-access
    orchestrator._stream_synthesis = lambda **_kwargs: "Synthèse."  # pylint: disable=protected-access
    orchestrator.run(
        user_input="Dans le skill revue-code, ajoute une règle : vérifier les noms.",
        tools=_tools("use_skill", "update_skill", "delete_skill", "web_search"),
        tool_executor=lambda _name, _arguments: result,
        llm=harness._LLM(), system_prompt="Tu es My_AI.",  # pylint: disable=protected-access
        on_token=lambda _token: None, skill_change=True)
    # Un seul appel au modèle avec ses outils, celui qui a demandé l'accord
    assert (len(offered) > 1) is more_tools, offered


def test_chat_and_code_tools_have_the_same_names():
    chat_names = [tool["function"]["name"] for tool in CHAT_TOOLS]
    assert chat_names == [tool["name"] for tool in CODE_TOOLS]
    assert all("__" not in tool["name"] for tool in CODE_TOOLS)  # « __ » : un outil MCP


# ── Exécution ────────────────────────────────────────────────────────────────
def _update(lib, arguments, **kwargs):
    """update_skill, la modification acceptée par l'utilisateur."""
    return call_skill_tool(lib, "update_skill", arguments,
                           confirm_update=lambda _skill, _preview: True, **kwargs)



def test_use_create_update_delete(lib):
    created = call_skill_tool(lib, "create_skill", {"name": "Relecture contrat",
                                                    "description": "Relis un contrat",
                                                    "instructions": "- Lis tout"})
    assert not created.is_error and created.action == "created"
    assert created.skill["name"] == "relecture-contrat"
    assert "normalized name" in created.text

    (skills.SKILLS_DIR / "relecture-contrat" / "clauses.md").write_text("Clauses", "utf-8")
    used = call_skill_tool(lib, "use_skill", {"name": "relecture contrat"})
    assert used.action == "used" and "- Lis tout" in used.text and "clauses.md" in used.text
    file = call_skill_tool(lib, "use_skill", {"name": "relecture-contrat", "file": "clauses.md"})
    assert file.text.endswith("Clauses")

    nothing = _update(lib, {"name": "relecture-contrat"})
    assert nothing.is_error
    updated = _update(lib, {"name": "relecture-contrat",
                            "instructions": "- Lis deux fois"})
    assert updated.action == "updated" and "instructions" in updated.text
    assert lib.get("relecture-contrat").description == "Relis un contrat"

    refused = call_skill_tool(lib, "delete_skill", {"name": "relecture-contrat"})
    assert refused.is_error and refused.text == REFUSED.format(name="relecture-contrat")
    assert refused.text.startswith("[Call refused")  # échec, pour la boucle et la fenêtre
    assert lib.get("relecture-contrat") is not None
    deleted = call_skill_tool(lib, "delete_skill", {"name": "relecture-contrat"},
                              confirm_delete=lambda skill: skill.name == "relecture-contrat")
    assert deleted.action == "deleted" and lib.get("relecture-contrat") is None


FICHE = ("# Fiche produit\n\n1. Lis les règles : `references/regles.md`.\n"
         "2. Cherche le produit dans references/catalogue.csv.\n3. Remplis modele.md.")


def _fiche(lib, rows=120):
    lib.create("fiche-produit", "Rédige la fiche d'un produit du catalogue.", FICHE)
    catalogue = "\n".join(["ref,nom,prix"] + [f"REF-{index:03d},Lampe {index},{index}.50"
                                               for index in range(1, rows + 1)])
    return lib.add_files("fiche-produit", {
        "references/regles.md": "Le prix s'écrit avec €.".encode("utf-8"),
        "references/catalogue.csv": catalogue.encode("utf-8"),
        "assets/modele.md": b"## {nom} [{ref}]",
        "notes.md": b"Notes internes",
        "scripts/controler.py": b"print('ok')",
        "logo.png": b"\x89PNG\r\n\x1a\n\x00"})


def test_files_block_lists_the_files_and_joins_the_short_ones_it_cites(lib):
    """Le vrai modèle ne trouvait pas les fichiers d'un skill (read_local_file et
    list_directory à des chemins inventés) : ils sont listés, et les courts que les
    instructions citent sont joints, dans l'ordre où elles les citent."""
    skill = _fiche(lib, rows=3000)
    block = skill_tools.files_block(skill)
    assert "are read only with use_skill (name « fiche-produit », file), not with the " \
           "file tools (read_local_file, list_directory, read_file…)" in block
    assert "no need to read them again" in block and "write in your reply" in block
    lines = block.splitlines()
    assert "- references/regles.md (1 KB): its text follows" in lines
    assert any(line.startswith("- references/catalogue.csv (") and line.endswith(
        " KB): long: search for what you need with use_skill, file and query") for line in lines)
    assert any(line.startswith("- scripts/controler.py") and "run_skill_script runs it" in line
               for line in lines)
    assert any(line.startswith("- logo.png") and "image" in line for line in lines)
    # Cités d'abord (règles, puis modèle), puis le reste qui tient
    joined = [line for line in lines if line.startswith("<file path=")]
    assert joined == ['<file path="references/regles.md">', '<file path="assets/modele.md">',
                      '<file path="notes.md">']
    assert "Le prix s'écrit avec €." in block and "print('ok')" not in block
    # Budget : les suivants seulement listés
    small = skill_tools.files_block(skill, budget=30)
    assert small.count("<file path=") == 1 and "- assets/modele.md (1 KB): to read with " \
        "use_skill and file" in small
    assert skill_tools.files_block(lib.create("vide", MAIL, STEPS)) == ""


def test_a_file_is_cited_by_its_path_or_its_whole_name(lib):
    lib.create("cites", MAIL, "Lis data.md, puis regles.mdx, puis notes/b.md.")
    skill = lib.add_files("cites", {"a.md": b"A", "regles.md": b"R", "notes/b.md": b"B",
                                    "data.md": b"D"})
    joined = [line for line in skill_tools.files_block(skill).splitlines()
              if line.startswith("<file path=")]
    # Cités d'abord, dans leur ordre ; « a.md » n'est pas cité par « data.md »
    assert joined == ['<file path="data.md">', '<file path="notes/b.md">',
                      '<file path="a.md">', '<file path="regles.md">']


def test_named_skill_comes_with_its_files(lib):
    _fiche(lib)
    block = skill_tools.named_block(named_skills("Avec fiche-produit, fais REF-042", lib))
    assert FICHE in block and '<file path="references/regles.md">' in block
    assert "references/catalogue.csv" in block


def test_use_skill_reads_searches_and_pages_the_files(lib):
    _fiche(lib, rows=3000)
    used = call_skill_tool(lib, "use_skill", {"name": "fiche-produit"})
    assert FICHE in used.text and '<file path="references/regles.md">' in used.text
    found = call_skill_tool(lib, "use_skill", {"name": "fiche-produit",
                                               "file": "references/catalogue.csv",
                                               "query": "ref-042"})
    assert found.text.endswith("(1 found):\n\nref,nom,prix\nREF-042,Lampe 42,42.50")
    words = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "file": "catalogue.csv",
                                               "query": "Lampe 2999"})
    assert "REF-2999,Lampe 2999" in words.text
    none = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "file": "catalogue.csv",
                                              "query": "REF-9999"})
    assert "no line contains « REF-9999 »" in none.text and "REF-001" in none.text
    # Chemin inventé par le modèle : retrouvé
    rules = call_skill_tool(lib, "use_skill", {
        "name": "fiche-produit", "file": "C:\\Users\\x\\skills\\fiche-produit\\regles.md"})
    assert rules.text.endswith("Le prix s'écrit avec €.")
    # Long fichier : par parties
    first = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "file": "catalogue.csv"})
    assert first.text.rstrip().endswith("the rest with use_skill and « part »: 2]")
    second = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "file": "catalogue.csv",
                                                "part": 2})
    assert "[Part 2 of 4: the rest with use_skill and « part »: 3]" in second.text
    assert "REF-001," not in second.text
    last = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "file": "catalogue.csv",
                                              "part": 9})
    assert last.text.endswith("[Part 4 of 4 (the last one)]")
    assert "REF-3000,Lampe 3000" in last.text
    instructions = call_skill_tool(lib, "use_skill", {"name": "fiche-produit",
                                                      "query": "modele.md"})
    assert "instructions (1 found):\n" in instructions.text
    assert "3. Remplis modele.md." in instructions.text


def test_a_search_without_a_file_covers_the_whole_skill(lib):
    """« REF-081 » cherché dans le skill sans dire où : le vrai modèle ne recevait que
    les lignes des instructions (aucune), puis cherchait le catalogue sur le disque.
    Il reçoit le skill entier, puis les lignes trouvées dans chaque fichier texte."""
    _fiche(lib, rows=3000)
    lib.add_files("fiche-produit", {"procedure.pdf": b"%PDF-1.4"})
    found = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "query": "REF-2042"})
    assert not found.is_error and FICHE in found.text
    assert found.text.index(FICHE) < found.text.index("Lines of the skill")
    assert "Lines of the skill « fiche-produit » that contain « REF-2042 »:\n\n" \
           "references/catalogue.csv (1 found):\nref,nom,prix\nREF-2042,Lampe 2042,2042.50" \
        in found.text
    assert "Documents not searched (use_skill with file and query): procedure.pdf." \
        in found.text
    none = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "query": "REF-9999"})
    assert "none, neither in its instructions nor in its text files" in none.text
    # Fichier inventé et recherche : le skill, puis les lignes trouvées
    both = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "file": "REF-2042.md",
                                              "query": "REF-2042"})
    assert both.text.startswith("The skill « fiche-produit » has no file « REF-2042.md »")
    assert "REF-2042,Lampe 2042,2042.50" in both.text


def test_an_invented_file_gives_the_instructions(lib):
    """Le vrai modèle demandait « REF-081.md » au skill avant de l'avoir lu, puis
    répondait sans ses règles : un fichier qui n'existe pas rend ses instructions."""
    _fiche(lib)
    invented = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "file": "REF-081.md"})
    assert not invented.is_error and invented.action == "used"
    assert invented.text.startswith("The skill « fiche-produit » has no file « REF-081.md »")
    assert FICHE in invented.text and '<file path="references/regles.md">' in invented.text
    # Un vrai fichier binaire reste une erreur
    image = call_skill_tool(lib, "use_skill", {"name": "fiche-produit", "file": "logo.png"})
    assert image.is_error and "is not a text file" in image.text


CAS_SCRIPT = ("import sys\nfrom pathlib import Path\n"
              "print('arguments :', sys.argv[1:])\n"
              "Path('rapport.txt').write_text('ok', encoding='utf-8')\n")


def _with_script(lib):
    lib.create("verif-cas", MAIL, "Lance `python scripts/verifier.py <cas>`.")
    return lib.add_files("verif-cas", {"scripts/verifier.py": CAS_SCRIPT.encode("utf-8")})


def test_a_script_runs_only_after_the_user_agrees(lib, tmp_path):
    _with_script(lib)
    call = {"name": "verif-cas", "script": "scripts/verifier.py", "args": "64-17-5 'mot clé'"}
    refused = call_skill_tool(lib, "run_skill_script", call)
    assert refused.is_error and refused.text.startswith("[Call refused by the user]")
    assert "« scripts/verifier.py 64-17-5 mot clé »" in refused.text
    assert not list(tmp_path.rglob("rapport.txt"))
    assert lib.script_approval("verif-cas") is None
    asked = []
    done = call_skill_tool(lib, "run_skill_script", call,
                           confirm_script=lambda skill, script, args, review: asked.append(
                               (skill.name, script, args, review["status"])) or True)
    assert asked == [("verif-cas", "scripts/verifier.py", ["64-17-5", "mot clé"], "new")]
    assert not done.is_error and done.action == "ran"
    # Accepté : les fichiers sont validés tels qu'ils ont été montrés
    assert list(lib.script_approval("verif-cas")["files"]) == ["scripts/verifier.py"]
    assert "arguments : ['64-17-5', 'mot clé']" in done.text
    assert [Path(path).name for path in done.files] == ["rapport.txt"]
    # Un script qui ne peut pas tourner ne demande rien
    absent = call_skill_tool(lib, "run_skill_script", {"name": "verif-cas", "script": "x.py"},
                             confirm_script=lambda *_args: pytest.fail("accord demandé"))
    assert absent.is_error and "has no script “x.py”" in absent.text


def test_the_script_tool_is_offered_only_with_a_script(lib):
    assert not skill_tools.wants_script_tool(lib)
    assert skill_tools.tool_state(lib) == (False, False)
    lib.create("mail", MAIL, STEPS)
    assert skill_tools.tool_state(lib) == (True, False)
    code = skill_tools.without_script_tool(CODE_TOOLS, lib)
    assert "run_skill_script" not in [tool["name"] for tool in code]
    _with_script(lib)
    assert skill_tools.tool_state(lib) == (True, True)
    chat = skill_tools.without_script_tool(CHAT_TOOLS, lib)
    assert chat[-1]["function"]["name"] == "run_skill_script"
    # Son fichier le dit au modèle
    block = skill_tools.files_block(lib.get("verif-cas"))
    assert "- scripts/verifier.py (1 KB): script: run_skill_script runs it when the " \
           "instructions ask for it (the user approves each run)" in block


def test_the_chat_asks_before_a_script_and_shows_what_it_made(lib):
    _with_script(lib)
    asked, documents = [], []

    def confirm(info, details):
        asked.append((info, details))
        return "once"

    text = skill_tools.run_for_chat(
        lib, "run_skill_script", {"name": "verif-cas", "script": "verifier.py", "args": ["1"]},
        on_tool_confirm=confirm, on_document=documents.append)
    info, details = asked[0]
    assert (info["kind"], info["title"], info["tool"]) == ("run_skill_script", "verif-cas",
                                                           "scripts/verifier.py")
    assert details == {"args": ["1"]}
    review = info["review"]
    assert (review["skill"], review["script"], review["status"]) \
        == ("verif-cas", "scripts/verifier.py", "new")
    first = review["files"][0]
    assert (first["path"], first["state"], first["code"]) \
        == ("scripts/verifier.py", "same", CAS_SCRIPT)
    assert "arguments : ['1']" in text
    assert [Path(path).name for path in documents] == ["rapport.txt"]
    denied = skill_tools.run_for_chat(lib, "run_skill_script",
                                      {"name": "verif-cas", "script": "verifier.py"},
                                      on_tool_confirm=lambda *_args: "deny")
    assert denied.startswith("[Call refused by the user]")


def test_the_review_shows_what_changed_since_the_approval(lib):
    """Validés : le script lancé, son code replié côté interface ; changés : les lignes
    changées d'un script modifié, le code d'un script ajouté, les fichiers retirés."""
    _with_script(lib)
    lib.add_files("verif-cas", {"references/connus.csv": b"64-17-5\n",
                                "scripts/vieux.py": b"print('vieux')\n"})
    skill_scripts.approve(lib, skill_scripts.review(lib, lib.get("verif-cas")))
    same = skill_tools.script_review_view(skill_scripts.review(lib, lib.get("verif-cas")),
                                          "scripts/verifier.py")
    assert (same["status"], same["approved"] is not None, same["removed"]) \
        == ("approved", True, [])
    assert [(item["path"], "code" in item) for item in same["files"]] == [
        ("scripts/verifier.py", True), ("scripts/vieux.py", False),
        ("references/connus.csv", False)]

    lib.add_files("verif-cas", {
        "scripts/verifier.py": CAS_SCRIPT.replace("print(", "print('>>', ").encode("utf-8"),
        "scripts/aide.py": b"AIDE = 1\n", "references/connus.csv": b"50-00-0\n"})
    lib.remove_files("verif-cas", ["scripts/vieux.py"])
    view = skill_tools.script_review_view(skill_scripts.review(lib, lib.get("verif-cas")),
                                          "scripts/verifier.py")
    assert (view["status"], view["removed"]) == ("changed", ["scripts/vieux.py"])
    files = {item["path"]: item for item in view["files"]}
    assert [item["path"] for item in view["files"]] == [
        "scripts/verifier.py", "scripts/aide.py", "references/connus.csv"]
    changed = files["scripts/verifier.py"]
    assert changed["state"] == "modified" and "code" not in changed
    assert (changed["lines_removed"], changed["lines_added"], changed["hidden"]) == (1, 1, 0)
    assert [line["op"] for line in changed["lines"] if line["op"] in ("del", "add")] \
        == ["del", "add"]
    assert files["scripts/aide.py"] == {
        "path": "scripts/aide.py", "size": 9, "script": True, "state": "added",
        "binary": False, "code": "AIDE = 1\n",
        "sha256": hashlib.sha256(b"AIDE = 1\n").hexdigest()}
    # Un fichier qui n'est pas un script : son état, pas son contenu
    assert files["references/connus.csv"]["state"] == "modified"
    assert "lines" not in files["references/connus.csv"]
    # Le panneau : sans code
    bare = skill_tools.script_review_view(skill_scripts.review(lib, lib.get("verif-cas")),
                                          code=False)
    assert not any("code" in item or "lines" in item for item in bare["files"])


def test_the_review_stays_within_its_limits(lib, monkeypatch):
    """Un script long : son début, et le nombre de lignes non montrées ; au-delà de ce que
    la revue peut porter, signalé (le panneau l'ouvre). Jamais rien de caché sans le dire."""
    long_script = "".join(f"print({index})\n" for index in range(100))
    lib.create("long", MAIL, STEPS)
    lib.add_files("long", {"scripts/a.py": long_script.encode("utf-8"),
                           "scripts/b.py": b"print('b')\n",
                           "assets/logo.png": b"\x89PNG\x00\x00"})
    monkeypatch.setattr(skill_tools, "REVIEW_CODE_MAX", 60)
    monkeypatch.setattr(skill_tools, "REVIEW_TEXT_MAX", 65)
    view = skill_tools.script_review_view(skill_scripts.review(lib, lib.get("long")),
                                          "scripts/a.py")
    files = {item["path"]: item for item in view["files"]}
    assert files["scripts/a.py"]["code"] == long_script[:60]
    assert files["scripts/a.py"]["more"] == long_script.count("\n", 60) + 1
    assert files["scripts/b.py"].get("unread") is True and "code" not in files["scripts/b.py"]
    assert files["assets/logo.png"]["binary"] is True


def test_search_text_keeps_the_header_or_the_neighbours():
    found, count = skill_tools.search_text("a,b\n1,x\n2,y\n3,x", "x", tabular=True)
    assert (found, count) == ("a,b\n1,x\n3,x", 2)
    text = "\n".join(f"ligne {index}" for index in range(1, 21)).replace("ligne 10", "cible")
    found, count = skill_tools.search_text(text + "\ncible bis", "CIBLE")
    assert count == 2
    assert found == "ligne 8\nligne 9\ncible\nligne 11\nligne 12\n…\nligne 19\nligne 20\n" \
                    "cible bis"
    assert skill_tools.search_text(text, "absent") == ("", 0)


def _attached(tmp_path, *names):
    paths = []
    for name in names:
        path = tmp_path / name
        path.write_text(f"contenu de {name}", encoding="utf-8")
        paths.append(str(path))
    return skill_tools.Attachments.of(paths)


def test_create_skill_keeps_the_files_joined_to_the_message(lib, tmp_path):
    attached = skill_tools.Attachments(message=_attached(tmp_path, "catalogue.csv", "regles.md"))
    created = call_skill_tool(lib, "create_skill", {
        "name": "fiche", "description": "Fiche produit", "instructions": "Lis catalogue.csv"},
        attachments=attached)
    assert "Files put in the skill: catalogue.csv, regles.md." in created.text
    assert [path for path, _size in lib.get("fiche").files()] == ["catalogue.csv", "regles.md"]
    # Ceux qu'il nomme seulement, rangés où il le dit ; ceux de messages d'avant aussi
    earlier = skill_tools.Attachments(message=_attached(tmp_path, "modele.md"),
                                      conversation=_attached(tmp_path, "Règles.md"))
    chosen = call_skill_tool(lib, "create_skill", {
        "name": "autre", "description": "Autre", "instructions": "Étapes",
        "files": ["references/regles.md", "absent.pdf"]}, attachments=earlier)
    assert [path for path, _size in lib.get("autre").files()] == ["references/regles.md"]
    assert "absent.pdf" in chosen.text and "attached files: modele.md, Règles.md" in chosen.text
    # Une liste vide : aucun ; sans fichier joint : rien à ranger
    call_skill_tool(lib, "create_skill", {"name": "rien", "description": "R",
                                          "instructions": "I", "files": []},
                    attachments=attached)
    assert lib.get("rien").files() == []
    assert call_skill_tool(lib, "create_skill", {"name": "seul", "description": "S",
                                                 "instructions": "I"}).text \
        == "Skill « seul » created."


def test_update_skill_adds_and_removes_files(lib, tmp_path):
    _fiche(lib)
    attached = skill_tools.Attachments(message=_attached(tmp_path, "tarifs.csv"))
    added = _update(lib, {"name": "fiche-produit",
                          "files": ["references/tarifs.csv"]},
                    attachments=attached)
    assert added.action == "updated" and "files added: references/tarifs.csv" in added.text
    assert lib.get("fiche-produit").instructions == FICHE
    # Sans « files », ceux du message, avec le reste de la modification
    appended = _update(lib, {"name": "fiche-produit",
                             "append": "4. Vérifie tarifs.csv."},
                       attachments=attached)
    assert "addition at the end" in appended.text and "files added: tarifs.csv" in appended.text
    removed = _update(lib, {"name": "fiche-produit",
                            "remove_files": ["logo.png", "tarifs.csv"]})
    assert "files removed: logo.png, tarifs.csv" in removed.text
    files = [path for path, _size in lib.get("fiche-produit").files()]
    assert "logo.png" not in files and "references/tarifs.csv" in files
    unknown = _update(lib, {"name": "fiche-produit",
                            "description": "Autre",
                            "remove_files": ["absent.md"]})
    assert unknown.is_error and "nothing is modified" in unknown.text
    assert lib.get("fiche-produit").description != "Autre"


def test_tool_schemas_describe_the_files():
    chat = {tool["function"]["name"]: tool["function"]["parameters"]["properties"]
            for tool in CHAT_TOOLS}
    code = {tool["name"]: tool["input_schema"] for tool in CODE_TOOLS}
    for tool, names in (("use_skill", {"file", "query", "part"}),
                        ("create_skill", {"files"}), ("update_skill", {"files", "remove_files"})):
        assert names <= set(chat[tool]) and names <= set(code[tool]), tool
    assert chat["create_skill"]["files"]["type"] == "array"


def test_update_adds_or_replaces_a_passage_and_keeps_the_rest(lib):
    """« Ajoute une règle » : le vrai modèle renvoyait en « instructions » 13 à 18 des 33
    lignes d'un skill long, et le reste disparaissait. append et old_text/new_text
    changent une partie ; un texte complet qui perd une bonne partie du skill est refusé,
    sauf avec rewrite."""
    steps = "\n".join(f"- Règle {index}" for index in range(1, 11))
    lib.create("guide", MAIL, steps)

    added = _update(lib, {"name": "guide", "append": "- Règle 11"})
    assert added.action == "updated" and "addition at the end" in added.text
    assert lib.get("guide").instructions == steps + "\n- Règle 11"

    replaced = _update(lib, {"name": "guide", "old_text": "- Règle 3",
                             "new_text": "- Règle trois"})
    assert "passage replaced" in replaced.text
    assert "- Règle trois" in lib.get("guide").instructions
    assert "- Règle 3\n" not in lib.get("guide").instructions

    for arguments, words in (
            ({"old_text": "- Règle 42", "new_text": "x"}, "is not in its instructions"),
            ({"old_text": "- Règle 1", "new_text": "x"}, "appears 3 times"),  # 1, 10, 11
            ({"old_text": "- Règle 2"}, "Give « new_text »"),
            ({"append": "- Règle 12", "instructions": "- Tout"}, "not both")):
        error = _update(lib, {"name": "guide", **arguments})
        assert error.is_error and words in error.text, (arguments, error.text)
    before = lib.get("guide").instructions

    shortened = _update(lib, {"name": "guide",
                              "instructions": "- Règle 11\n- Règle 12"})
    assert shortened.is_error and shortened.text.startswith("[Modification refused]")
    assert "« append »" in shortened.text and lib.get("guide").instructions == before
    # Une règle reformulée (une ligne perdue) passe ; une réécriture demandée aussi
    reworded = before.replace("- Règle 5", "- Règle cinq")
    assert not _update(lib, {"name": "guide",
                             "instructions": reworded}).is_error
    rewritten = _update(lib, {"name": "guide", "rewrite": "true",
                              "instructions": "- Une seule règle"})
    assert not rewritten.is_error and lib.get("guide").instructions == "- Une seule règle"
    # Tout le texte redonné dans append, puis la règle : seule la règle est ajoutée
    again = _update(lib, {"name": "guide",
                          "append": "\n- Une seule règle\n- Une autre"})
    assert not again.is_error and lib.get("guide").instructions == "- Une seule règle\n- Une autre"
    same = _update(lib, {"name": "guide", "append": "- Une autre"})
    assert same.is_error and "already in the instructions" in same.text


def test_update_asks_with_what_changes_and_a_refusal_writes_nothing(lib):
    """Chaque modification attend l'accord de l'utilisateur, qui voit d'abord ce qui
    change : une consigne remplacée par une autre se voit avant d'être écrite. Sans
    accord, rien n'est écrit ni gardé ; une demande qui ne change rien ne demande rien."""
    steps = "\n".join(f"- Règle {index}" for index in range(1, 11))
    lib.create("guide", MAIL, steps)
    seen = []

    def deny(skill, preview):
        seen.append((skill.name, preview))
        return False

    refused = call_skill_tool(lib, "update_skill", {"name": "guide", "old_text": "- Règle 3",
                                                    "new_text": "- Règle trois"},
                              confirm_update=deny)
    assert refused.is_error and refused.text == REFUSED_UPDATE.format(name="guide")
    assert refused.text.startswith("[Call refused")  # échec, pour la boucle et la fenêtre
    assert lib.get("guide").instructions == steps and lib.previous("guide") is None
    name, preview = seen[0]
    assert name == "guide" and preview["skill"] == "guide"
    assert [(line["op"], line["text"]) for line in preview["lines"]] == [
        ("same", "- Règle 1"), ("same", "- Règle 2"), ("del", "- Règle 3"),
        ("add", "- Règle trois"), ("same", "- Règle 4"), ("same", "- Règle 5"), ("gap", "")]
    assert (preview["removed"], preview["added"], preview["hidden"]) == (1, 1, 0)
    assert preview["name"] is None and preview["description"] is None
    assert preview["files_added"] == preview["files_replaced"] == preview["files_removed"] == []

    # Personne pour répondre : refusé aussi
    alone = call_skill_tool(lib, "update_skill", {"name": "guide", "append": "- Règle 11"})
    assert alone.text == REFUSED_UPDATE.format(name="guide")
    # Le même texte redonné avec une autre description : seule la description change
    described = _update(lib, {"name": "guide", "description": "Autre", "instructions": steps})
    assert described.text == "Skill « guide » modified (description)."
    lib.update("guide", description=MAIL)
    # Rien ne change : rien n'est demandé
    same = call_skill_tool(lib, "update_skill", {"name": "guide", "old_text": "- Règle 4",
                                                 "new_text": "- Règle 4"}, confirm_update=deny)
    assert same.is_error and "as it is" in same.text and len(seen) == 1


def test_the_preview_shows_name_description_files_and_cuts_long_changes(lib, tmp_path):
    lib.create("long", MAIL, "\n".join(f"Ligne {index}" for index in range(200)))
    lib.add_files("long", {"logo.png": b"png", "notes.md": b"n"})
    attached = skill_tools.Attachments(message=_attached(tmp_path, "notes.md", "tarifs.csv"))
    seen = []
    call_skill_tool(lib, "update_skill", {
        "name": "long", "new_name": "Très long", "description": "Autre description",
        "rewrite": True, "instructions": "\n".join(f"Autre {index}" for index in range(200)),
        "remove_files": ["logo.png"]}, attachments=attached,
        confirm_update=lambda _skill, preview: seen.append(preview) or False)
    preview = seen[0]
    assert preview["name"] == {"before": "long", "after": "tres-long"}
    assert preview["description"] == {"before": MAIL, "after": "Autre description"}
    assert len(preview["lines"]) == skill_tools.PREVIEW_LINES_MAX
    assert (preview["removed"], preview["added"], preview["hidden"]) == (200, 200, 320)
    assert preview["files_added"] == ["tarifs.csv"] and preview["files_replaced"] == ["notes.md"]
    assert preview["files_removed"] == ["logo.png"]
    assert lib.get("long") is not None and lib.get("tres-long") is None


def test_an_accepted_update_keeps_the_previous_version_and_it_comes_back(lib):
    """Le skill tel qu'il était (texte et fichiers) est gardé avant la modification ; le
    remettre garde à son tour la version qu'il remplace, nom compris."""
    lib.create("guide", MAIL, "- Règle 1\n- Règle 2")
    lib.add_files("guide", {"modele.md": b"Modele"})
    skill_id = lib.get("guide").id
    done = _update(lib, {"name": "guide", "new_name": "guide-v2", "append": "- Règle 3",
                         "remove_files": ["modele.md"]})
    assert done.action == "updated" and done.skill["name"] == "guide-v2"
    kept = lib.previous("guide-v2")
    assert (kept["name"], kept["description"], kept["by"]) == ("guide", MAIL, "chat")
    assert kept["saved"]

    restored = lib.restore_previous("guide-v2")
    assert (restored.id, restored.name) == (skill_id, "guide")
    assert restored.instructions == "- Règle 1\n- Règle 2"
    assert [path for path, _size in restored.files()] == ["modele.md"]
    assert (lib.previous("guide")["name"], lib.previous("guide")["by"]) == ("guide-v2",
                                                                           "restore")
    again = lib.restore_previous("guide")
    assert (again.id, again.name) == (skill_id, "guide-v2")
    assert again.instructions == "- Règle 1\n- Règle 2\n- Règle 3" and again.files() == []
    assert [skill.name for skill in lib.list()] == ["guide-v2"]

    # Un skill supprimé emporte sa version gardée ; un skill neuf n'en a pas
    lib.delete("guide-v2")
    assert not (lib.directory / skills.HISTORY_DIR / skill_id).exists()
    lib.create("neuf", MAIL, "- Une règle")
    assert lib.previous("neuf") is None
    with pytest.raises(skills.SkillError, match="no previous version|pas de version"):
        lib.restore_previous("neuf")


def test_a_skill_changed_while_asking_is_not_overwritten(lib):
    lib.create("guide", MAIL, "- Règle 1")

    def meanwhile(skill, _preview):
        lib.update(skill.name, instructions="- Règle 1\n- Ajout du panneau")
        return True

    late = call_skill_tool(lib, "update_skill", {"name": "guide", "append": "- Règle 2"},
                           confirm_update=meanwhile)
    assert late.is_error and "changed while" in late.text
    assert lib.get("guide").instructions == "- Règle 1\n- Ajout du panneau"
    assert lib.previous("guide") is None


def test_the_chat_asks_before_a_change_with_its_preview(lib):
    lib.create("guide", MAIL, "- Règle 1")
    asked = []

    def on_tool_confirm(info, details):
        asked.append((info, details))
        return "once"

    text = skill_tools.run_for_chat(lib, "update_skill", {"name": "guide",
                                                          "append": "- Règle 2"},
                                    on_tool_confirm=on_tool_confirm)
    info, details = asked[0]
    assert (info["kind"], info["title"], info["destructive"], details) == (
        "update_skill", "guide", False, {})
    assert [(line["op"], line["text"]) for line in info["preview"]["lines"]] == [
        ("same", "- Règle 1"), ("add", "- Règle 2")]
    assert text.startswith("Skill « guide » modified")
    assert lib.previous("guide")["by"] == "chat"


def test_tool_errors_are_readable_by_the_model(lib):
    missing = call_skill_tool(lib, "use_skill", {"name": "absent"})
    assert missing.is_error and missing.text == "Error: No skill is named “absent”."
    bad = call_skill_tool(lib, "create_skill", {"name": "x", "description": "",
                                                "instructions": "y"})
    assert bad.is_error and bad.text.startswith("Error: The skill “x” has no description")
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


def test_a_skill_called_as_a_tool_is_read_with_use_skill(lib):
    """Le vrai modèle appelait parfois « pdf-outils » comme un outil, au lieu de
    use_skill : un nom qu'aucun outil ne porte, celui d'un skill activé, se lit avec
    use_skill. Un vrai outil, un nom inconnu ou un skill désactivé restent ce qu'ils sont."""
    known = {"web_search", "read_local_file"}
    engine = SimpleNamespace(_skills=lambda: lib,
                             mcp_manager=SimpleNamespace(knows_tool=known.__contains__))
    find = AIEngine._skill_called_as_tool  # pylint: disable=protected-access
    lib.create("pdf-outils", MAIL, STEPS)
    assert find(engine, "pdf-outils") == "pdf-outils"
    assert find(engine, "pdf_outils") == "pdf-outils"  # écrit autrement
    assert find(engine, "web_search") is None and find(engine, "use_skill") is None
    assert find(engine, "inconnu") is None
    lib.set_enabled("pdf-outils", False)
    assert find(engine, "pdf-outils") is None


def test_engine_hides_the_skill_tools_when_no_skill_exists(lib):
    engine = _engine(lib)
    tools = _tools("web_search", "calculate", *skill_tools.SKILL_TOOL_NAMES)
    keep = AIEngine._without_idle_skill_tools  # pylint: disable=protected-access
    # Sans skill : les outils d'avant, à l'octet près
    assert keep(engine, tools, "Bonjour") == _tools("web_search", "calculate")
    four = _tools("web_search", "calculate", "use_skill", "create_skill", "update_skill",
                  "delete_skill")
    assert keep(engine, tools, "Crée un skill") == four
    lib.create("mail", MAIL, STEPS)
    assert keep(engine, tools, "Bonjour") == four
    # Un skill activé avec un script : run_skill_script aussi ; désactivé, non
    lib.add_files("mail", {"scripts/signer.py": b"print('ok')"})
    assert keep(engine, tools, "Bonjour") == tools
    lib.set_enabled("mail", False)
    assert keep(engine, tools, "Bonjour") == four


def test_engine_turn_context(lib):
    engine = _engine(lib)
    context = AIEngine._skills_context  # pylint: disable=protected-access
    assert context(engine, "Bonjour", True) == ""
    assert "create_skill creates one" in context(engine, "Crée un skill", True)
    lib.create("redaction-mail", MAIL, STEPS)
    listed = context(engine, "Écris un mail à Paul", True)
    assert "- `redaction-mail`: " in listed and STEPS not in listed
    named = context(engine, "Avec redaction-mail, écris à Paul", True)
    assert STEPS in named and "named in the message" in named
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
    assert text == "Skill « mail » created." and cards == [("created", "mail")]
    assert run(engine, "delete_skill", {"name": "mail"}, **kwargs).startswith("[Call refused")
    assert lib.get("mail") is not None
    assert run(engine, "delete_skill", {"name": "mail"}, **kwargs) == "Skill « mail » deleted."
    assert asked == [("delete_skill", "mail", {"name": "mail"})] * 2
    assert calls == ["create_skill", "delete_skill", "delete_skill"]
    assert cards == [("created", "mail"), ("deleted", "mail")] and len(results) == 3
    # Sans personne pour confirmer (appel sans fenêtre) : jamais de suppression
    lib.create("autre", MAIL, STEPS)
    assert run(engine, "delete_skill", {"name": "autre"}).startswith("[Call refused")


def test_read_local_file_reads_the_files_of_a_skill_of_the_turn(lib, monkeypatch):
    """Le vrai modèle cherchait les fichiers d'un skill sur le disque, par leur chemin
    relatif au skill ou à un chemin inventé : ceux d'un skill du tour (nommé dans le
    message, ou lu avec use_skill) se lisent dans le skill. Hors d'un skill, ce nom est
    introuvable : le document joint n'est pas rendu à sa place."""
    import logging  # pylint: disable=import-outside-toplevel

    _fiche(lib)
    monkeypatch.setattr(AIEngine, "_memory_auto_extract", staticmethod(lambda: True))
    engine = AIEngine.__new__(AIEngine)
    engine.logger = logging.getLogger(__name__)
    engine.knowledge_base = None
    engine.local_ai = SimpleNamespace(local_llm=None, conversation_memory=SimpleNamespace(
        stored_documents={"fds.pdf": {"content": "Texte de la FDS"}}))
    registered = {}
    engine.mcp_manager = SimpleNamespace(
        register_local_tool=lambda name, description, parameters, callable_fn: (
            registered.__setitem__(name, callable_fn)),
        register_mcp_server_from_dict=lambda *_args: None,
        connect_external_servers_sync=lambda: None,
        get_ollama_tools=lambda: list(registered))
    engine._setup_mcp_tools()  # pylint: disable=protected-access
    engine._skills = lambda: lib  # pylint: disable=protected-access
    read = registered["read_local_file"]
    absent = "File not found: {}. Documents loaded in the conversation: fds.pdf"
    assert read("fds.pdf") == read("C:\\Ailleurs\\FDS.pdf") == "Texte de la FDS"
    # Aucun skill dans ce tour
    assert read("references/regles.md") == absent.format("references/regles.md")
    AIEngine._skills_context(engine, "Avec fiche-produit, fais REF-042", True)  # pylint: disable=protected-access
    assert read("references/regles.md").endswith("Le prix s'écrit avec €.")
    invented = read("C:\\Users\\moi\\skills\\fiche-produit\\references\\regles.md")
    assert invented.startswith("File « references/regles.md » of the skill « fiche-produit »")
    assert read("references/absent.md") == absent.format("references/absent.md")
    # Un skill lu avec use_skill, sans être nommé, en est un aussi
    lib.create("autre", MAIL, "Lis guide.md")
    lib.add_files("autre", {"guide.md": b"Guide"})
    AIEngine._skills_context(engine, "Bonjour", True)  # pylint: disable=protected-access
    assert read("guide.md") == absent.format("guide.md")
    AIEngine._run_skill_tool(engine, "use_skill", {"name": "autre"})  # pylint: disable=protected-access
    assert read("guide.md").endswith("Guide")


def test_attached_documents_keep_the_skill_tools_for_a_skill_request(lib):
    """Un document joint vide les outils du tour (son texte est déjà dans le prompt) :
    « Crée un skill avec ce fichier » ne pouvait rien créer. Les outils skills restent
    pour un message qui crée, modifie ou nomme un skill."""
    from test_prime_chat_prompt import _engine as bare_engine  # pylint: disable=import-error,import-outside-toplevel
    from test_prime_chat_prompt import _FakeLLM  # pylint: disable=import-error,import-outside-toplevel

    keep = AIEngine._document_skill_tools  # pylint: disable=protected-access
    tools = _tools("web_search", *skill_tools.SKILL_TOOL_NAMES)
    engine = _engine(lib)
    assert keep(engine, tools, "Résume ce document") == []
    assert keep(engine, tools, "Crée un skill avec ce fichier") == \
        _tools(*skill_tools.SKILL_TOOL_NAMES)
    _fiche(lib)
    assert keep(engine, tools, "Avec fiche-produit, traite ce fichier") == \
        _tools(*skill_tools.SKILL_TOOL_NAMES)

    engine = bare_engine(_FakeLLM(), tools=tools)
    engine._prepare_context = lambda _query, _context: {  # pylint: disable=protected-access
        "stored_documents": {"regles.md": {"content": "Règles"}}}
    engine._document_sections = lambda _query, _docs: [  # pylint: disable=protected-access
        "=== regles.md ===\nRègles"]
    engine.process_query_stream("Crée un skill avec ce fichier", on_token=lambda _token: None)
    offered = [tool["function"]["name"] for tool in engine.loop_calls[0]["tools"]]
    assert offered == list(skill_tools.SKILL_TOOL_NAMES)
    engine.loop_calls.clear()
    engine.process_query_stream("Résume ce fichier", on_token=lambda _token: None)
    assert engine.loop_calls == []  # réponse directe, comme avant


def test_no_internal_plan_for_a_skill_to_create_or_change(lib):
    """Le plan de « Crée un skill… à partir de ce catalogue » prévoyait d'écrire la fiche
    dans un fichier, et le modèle le recopiait dans les instructions du skill."""
    from test_prime_chat_prompt import _engine as bare_engine  # pylint: disable=import-error,import-outside-toplevel
    from test_prime_chat_prompt import _FakeLLM  # pylint: disable=import-error,import-outside-toplevel

    lib.create("revue-code", MAIL, STEPS)
    engine = bare_engine(_FakeLLM(), tools=_tools("web_search", *skill_tools.SKILL_TOOL_NAMES))
    for message, plan in (
            ("Crée un skill qui rédige la fiche d'un produit à partir de ce catalogue", False),
            ("Dans le skill revue-code, ajoute une règle sur le nom des variables", False),
            ("Avec revue-code, relis ce code", False),
            ("Cherche les nouveautés de Python 3.14 et fais-en un tableau comparatif", True)):
        engine.loop_calls.clear()
        engine.process_query_stream(message, on_token=lambda _token: None)
        assert engine.loop_calls[0]["plan"] is plan, message


def test_the_files_joined_to_a_skill_request_reach_its_tool(lib, tmp_path):
    engine = _engine(lib)
    engine._skill_attachments = (_attached(tmp_path, "catalogue.csv"), [])  # pylint: disable=protected-access
    text = AIEngine._run_skill_tool(engine, "create_skill", {  # pylint: disable=protected-access
        "name": "fiche", "description": "Fiche produit", "instructions": "Lis catalogue.csv"})
    assert "Files put in the skill: catalogue.csv." in text
    assert [path for path, _size in lib.get("fiche").files()] == ["catalogue.csv"]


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
    assert answer == "Skill « mail » created."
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
    assert "The skill's instructions are above" in last[0]
    assert "You come in at the end of the process" not in last[0]
    assert "You come in at the end of the process" in last[1]
    assert "Also follow the instructions of the skill read" in last[1]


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


def test_the_chat_gives_the_engine_the_files_of_the_message(chat):
    seen = []
    chat.engine.set_skill_attachments = lambda message, conversation: seen.append(
        (message, conversation))
    rules = chat.tmp_path / "regles.md"
    rules.write_text("Règles", encoding="utf-8")
    chat.service.add_attachment(str(rules))
    wait_for(chat.events, "attachment.ready")
    ask(chat, "Voici mes règles")
    catalogue = chat.tmp_path / "catalogue.csv"
    catalogue.write_text("ref,nom\n", encoding="utf-8")
    chat.service.add_attachment(str(catalogue))
    wait_for(chat.events, "attachment.ready", 2)
    ask(chat, "Crée un skill avec ce fichier")
    message, conversation = seen[-1]
    assert message == [(str(catalogue), "catalogue.csv")]
    assert (str(rules), "regles.md") in conversation
    ask(chat, "Merci")
    assert seen[-1][0] == []


def test_a_skill_command_is_expanded_before_the_engine(chat, lib):
    lib.create("mail", MAIL, STEPS)
    ask(chat, "/mail Écris à Paul")
    sent = [call[1] for call in chat.engine.calls
            if isinstance(call, tuple) and call[0] == "process_query_stream"][-1]
    assert sent == "Avec le skill mail : Écris à Paul"
    # La bulle garde ce que l'utilisateur a tapé, la mémoire ne lit pas le skill
    assert chat.service.snapshot()["messages"][-2]["text"] == "/mail Écris à Paul"
    assert chat.engine.stream_kwargs["memory_text"] == ""


def test_running_a_script_asks_the_window(chat):
    """Accord demandé sous sa propre forme (run_skill_script) : le skill, le script et
    ses arguments, sans « toujours »."""
    review = {"skill": "verif-cas", "script": "scripts/verifier.py", "status": "new",
              "approved": None, "removed": [],
              "files": [{"path": "scripts/verifier.py", "size": 9, "sha256": "ab" * 32,
                         "script": True, "state": "same", "binary": False,
                         "code": "print(1)\n"}]}
    info = {"kind": "run_skill_script", "server": "My_AI", "tool": "scripts/verifier.py",
            "title": "verif-cas", "description": MAIL, "destructive": True, "review": review}
    chat.engine.script = [("mcp_confirm", info, {"args": ["64-17-5"]}), ("token", "Bon.")]
    chat.service.send("Vérifie le CAS 64-17-5")
    request = wait_for(chat.events, "confirm.request")[0]
    validate_event(request)
    view = request["payload"]
    assert (view["kind"], view["name"], view["tool"]) == ("run_skill_script", "verif-cas",
                                                          "scripts/verifier.py")
    assert view["arguments"] == {"args": ["64-17-5"]}
    assert view["review"] == review
    chat.service.confirm(view["confirm_id"], False)
    wait_for(chat.events, "assistant.done")
    assert chat.engine.mcp_answers == ["deny"]
    assert tool_label("run_skill_script", {"name": "verif-cas", "script": "scripts/verifier.py"}) \
        == "🧩 Lancement du script : scripts/verifier.py (verif-cas)"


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


def test_changing_a_skill_asks_the_window_with_what_changes(chat):
    """L'aperçu de la modification passe tel quel, à part des arguments (que la fenêtre
    raccourcit)."""
    preview = {"skill": "mail", "name": None, "description": None,
               "lines": [{"op": "del", "text": "- Salue"}, {"op": "add", "text": "- Bonjour"}],
               "hidden": 0, "removed": 1, "added": 1, "files_added": [],
               "files_replaced": [], "files_removed": []}
    info = {"kind": "update_skill", "server": "My_AI", "tool": "update_skill",
            "title": "mail", "description": MAIL, "destructive": False, "preview": preview}
    chat.engine.script = [("mcp_confirm", info, {}), ("token", "Bon.")]
    chat.service.send("Dans le skill mail, dis Bonjour")
    request = wait_for(chat.events, "confirm.request")[0]
    validate_event(request)
    view = request["payload"]
    assert (view["kind"], view["name"], view["preview"]) == ("update_skill", "mail", preview)
    chat.service.confirm(view["confirm_id"], False)
    wait_for(chat.events, "assistant.done")
    assert chat.engine.mcp_answers == ["deny"]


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
    assert "# Skills" in prompt and "- `mail`: " in prompt and "### delete_skill" in prompt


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


async def create_a_skill_with_files(run):
    call = {"call_id": "s2", "name": "create_skill",
            "input": {"name": "fiche", "description": "Fiche produit",
                      "instructions": "Cherche dans catalogue.csv"}}
    run["on_tool_call_announced"](call)
    result = await run["tool_executor"].call(call_id="s2", name="create_skill",
                                             input_data=call["input"])
    run["on_tool_result"]("s2", result)
    return "Skill créé."


def test_code_keeps_the_files_joined_to_the_message(hub, loop, lib, tmp_path):
    catalogue = tmp_path / "catalogue.csv"
    catalogue.write_text("ref,nom\nREF-1,Lampe\n", encoding="utf-8")
    FakeExecutor.script = create_a_skill_with_files
    _link, _vscode = connect_vscode(hub, loop)
    phone = subscribe_phone(hub)
    hub.send("Crée un skill fiche avec ce fichier", "desktop",
             files=[(str(catalogue), "catalogue.csv")])
    wait_until(lambda: phone.of("code_done"))
    assert [path for path, _size in lib.get("fiche").files()] == ["catalogue.csv"]
    assert "Files put in the skill: catalogue.csv." in phone.of("code_tool")[-1]["output"]


async def run_a_script(run):
    call = {"call_id": "x1", "name": "run_skill_script",
            "input": {"name": "verif-cas", "script": "scripts/verifier.py", "args": ["7"]}}
    run["on_tool_call_announced"](call)
    result = await run["tool_executor"].call(call_id="x1", name="run_skill_script",
                                             input_data=call["input"])
    run["on_tool_result"]("x1", result)
    return result["content"]


@pytest.mark.parametrize("decision, ran", [("deny", False), ("allow-once", True)])
def test_code_runs_a_script_after_its_card_is_approved(hub, loop, lib, decision, ran):
    _with_script(lib)
    FakeExecutor.script = run_a_script
    _link, vscode = connect_vscode(hub, loop)
    phone = subscribe_phone(hub)
    hub.send("Vérifie le CAS 7 avec le skill verif-cas", "vscode")
    wait_until(lambda: any(tool["status"] == "awaiting-approval"
                           for tool in vscode.of("code_tool")))
    asking = [tool for tool in phone.of("code_tool") if tool["status"] == "awaiting-approval"][0]
    assert asking["options"] == ["allow-once", "deny"] and asking["host"] is True
    assert asking["name"] == "run_skill_script"
    assert (asking["review"]["status"], asking["review"]["files"][0]["code"]) \
        == ("new", CAS_SCRIPT)
    assert hub.approve("x1", decision)
    wait_until(lambda: phone.of("code_done"))
    final = vscode.of("response")[-1]["message"]
    if ran:
        assert "arguments : ['7']" in final
        assert phone.of("code_tool")[-1]["status"] == "completed"
        assert lib.script_approval("verif-cas") is not None
    else:
        assert lib.script_approval("verif-cas") is None
        assert final.startswith("[Call refused by the user]")
        assert phone.of("code_tool")[-1]["status"] == "denied"


def test_code_runs_only_what_its_card_showed(hub, loop, lib):
    """Un script changé pendant que la carte attend : accepté, rien ne tourne (ni
    l'ancienne version ni la nouvelle), et la prochaine carte montre ce qui a changé."""
    _with_script(lib)
    FakeExecutor.script = run_a_script
    _link, vscode = connect_vscode(hub, loop)
    hub.send("Vérifie le CAS 7 avec le skill verif-cas", "vscode")
    wait_until(lambda: any(tool["status"] == "awaiting-approval"
                           for tool in vscode.of("code_tool")))
    lib.add_files("verif-cas", {"scripts/verifier.py": b"print('autre')\n"})
    assert hub.approve("x1", "allow-once")
    wait_until(lambda: vscode.of("response"))
    final = vscode.of("response")[-1]["message"]
    assert "changed after they were shown for approval: nothing was run" in final
    assert not list(skill_scripts.WORK_ROOT.rglob("rapport.txt"))
    checked = skill_scripts.review(lib, lib.get("verif-cas"))
    assert (checked.status, checked.modified) == ("changed", ["scripts/verifier.py"])


def test_code_offers_the_script_tool_only_with_a_script(hub, loop, lib):
    lib.create("mail", MAIL, STEPS)
    _link, vscode = connect_vscode(hub, loop)
    hub.send("Bonjour", "vscode")
    wait_until(lambda: vscode.of("response"))
    assert "### run_skill_script" not in _system_prompt(hub)
    _with_script(lib)
    hub.send("Et maintenant ?", "vscode")
    wait_until(lambda: len(vscode.of("response")) == 2)
    assert "### run_skill_script" in _system_prompt(hub)


async def read_a_project_file(run):
    call = {"call_id": "r1", "name": "read_file", "input": {"path": "assets/modele.md"}}
    run["on_tool_call_announced"](call)
    result = await run["tool_executor"].call(call_id="r1", name="read_file",
                                             input_data=call["input"])
    run["on_tool_result"]("r1", result)
    return result["content"]


@pytest.mark.parametrize("in_project", [False, True])
def test_code_reads_in_the_skill_a_file_the_project_lacks(hub, loop, lib, in_project):
    """Le vrai modèle ouvrait dans le projet « assets/modele.md » d'un skill nommé, puis
    parcourait le projet et répondait sans rien : introuvable dans le projet, le fichier
    se lit dans le skill ; trouvé dans le projet, c'est celui du projet."""
    lib.create("fiche", MAIL, STEPS)
    lib.add_files("fiche", {"assets/modele.md": "## {nom} [{ref}]".encode("utf-8")})
    FakeExecutor.script = read_a_project_file
    link, vscode = connect_vscode(hub, loop)
    hub.send("Avec le skill fiche, rédige la fiche REF-042", "vscode")
    wait_until(lambda: vscode.of("tool_use"))
    answer = ("# Modèle du projet", False) if in_project else ("Fichier introuvable", True)
    loop.call_soon_threadsafe(hub.tool_result, link, "r1", *answer)
    wait_until(lambda: vscode.of("response"))
    final = vscode.of("response")[-1]["message"]
    if in_project:
        assert final == "# Modèle du projet"
    else:
        assert final.startswith("File « assets/modele.md » of the skill « fiche » (it is not")
        assert final.endswith("## {nom} [{ref}]")


async def call_a_skill_as_a_tool(run):
    call = {"call_id": "k1", "name": "commits", "input": {"file": "C:/projet/notes.md"}}
    run["on_tool_call_announced"](call)
    result = await run["tool_executor"].call(call_id="k1", name="commits",
                                             input_data=call["input"])
    run["on_tool_result"]("k1", result)
    run["on_chunk"](result["content"], 1)
    return result["content"]


def test_code_reads_a_skill_called_as_a_tool(hub, loop, lib):
    """« commits » appelé comme un outil, au lieu de use_skill : c'est sa lecture,
    sur le PC (l'extension répondait « outil inconnu »)."""
    lib.create("commits", MAIL, STEPS)
    FakeExecutor.script = call_a_skill_as_a_tool
    _link, vscode = connect_vscode(hub, loop)
    hub.send("Écris le message de commit", "vscode")
    wait_until(lambda: vscode.of("response"))
    final = vscode.of("response")[-1]["message"]
    assert "- Va droit au but" in final and not vscode.of("tool_use")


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
        assert final["output"].startswith("[Call refused")


async def update_a_skill(run):
    call = {"call_id": "u1", "name": "update_skill",
            "input": {"name": "commits", "old_text": "- Va droit au but",
                      "new_text": "- Fais court"}}
    run["on_tool_call_announced"](call)
    result = await run["tool_executor"].call(call_id="u1", name="update_skill",
                                             input_data=call["input"])
    run["on_tool_result"]("u1", result)
    run["on_chunk"](result["content"], 1)
    return result["content"]


@pytest.mark.parametrize("decision, changed", [("deny", False), ("allow-once", True)])
def test_code_shows_a_change_on_its_card_before_it_is_approved(hub, loop, lib, decision,
                                                               changed):
    """Conversation Code : l'aperçu est sur la carte de l'outil, avec Autoriser /
    Refuser, sur les trois surfaces ; il y reste après la réponse."""
    lib.create("commits", MAIL, STEPS)
    FakeExecutor.script = update_a_skill
    _link, vscode = connect_vscode(hub, loop)
    phone = subscribe_phone(hub)

    hub.send("Dans le skill commits, dis de faire court", "vscode")
    wait_until(lambda: any(tool["status"] == "awaiting-approval"
                           for tool in vscode.of("code_tool")))
    asking = [tool for tool in phone.of("code_tool") if tool["status"] == "awaiting-approval"][0]
    assert asking["options"] == ["allow-once", "deny"] and asking["host"] is True
    assert [(line["op"], line["text"]) for line in asking["preview"]["lines"]
            if line["op"] in ("del", "add")] == [("del", "- Va droit au but"),
                                                 ("add", "- Fais court")]
    assert lib.get("commits").instructions == STEPS  # rien d'écrit avant la réponse
    assert hub.approve("u1", decision)
    wait_until(lambda: phone.of("code_done"))

    assert ("- Fais court" in lib.get("commits").instructions) is changed
    assert (lib.previous("commits") is not None) is changed
    final = phone.of("code_tool")[-1]
    assert final["status"] == ("completed" if changed else "denied")
    assert final["preview"] == asking["preview"] and "options" not in final
    if changed:
        assert lib.previous("commits")["by"] == "code"
    else:
        assert final["output"] == skill_tools.REFUSED_UPDATE.format(name="commits")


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
    return SimpleNamespace(http=TestClient(server.fastapi, base_url=BASE), events=events,
                           app=app)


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


def test_the_panel_restores_the_version_before_a_change_of_the_model(client, lib):
    http = client.http
    lib.create("mail-pro", MAIL, STEPS)
    skill_id = lib.get("mail-pro").id
    assert http.get(f"/api/skills/{skill_id}", headers=AUTH).json()["previous"] is None
    assert http.post(f"/api/skills/{skill_id}/restore", headers=AUTH).status_code == 409

    _update(lib, {"name": "mail-pro", "append": "- Signe"})
    kept = http.get(f"/api/skills/{skill_id}", headers=AUTH).json()["previous"]
    assert (kept["name"], kept["by"]) == ("mail-pro", "chat")
    restored = http.post(f"/api/skills/{skill_id}/restore", headers=AUTH)
    assert restored.status_code == 200
    assert restored.json()["instructions"] == STEPS
    assert restored.json()["previous"]["by"] == "restore"
    notices = [e["payload"]["message"] for e in client.events if e["type"] == "notification"]
    assert notices == ["✅ Version précédente remise"]


def test_the_panel_approves_the_files_it_showed(client, lib):
    """Le détail d'un skill qui a des scripts dit où en est leur validation ; la valider
    retient les empreintes montrées, refusé si les fichiers ont changé depuis."""
    http = client.http
    lib.create("mail-pro", MAIL, STEPS)
    skill_id = lib.get("mail-pro").id
    assert http.get(f"/api/skills/{skill_id}", headers=AUTH).json()["scripts"] is None
    _with_script(lib)
    skill_id = lib.get("verif-cas").id
    shown = http.get(f"/api/skills/{skill_id}", headers=AUTH).json()["scripts"]
    assert shown["status"] == "new"
    assert [(item["path"], item["state"]) for item in shown["files"]] \
        == [("scripts/verifier.py", "same")]
    assert "code" not in shown["files"][0]
    fingerprints = {item["path"]: item["sha256"] for item in shown["files"]}

    lib.add_files("verif-cas", {"scripts/verifier.py": b"print('autre')\n"})
    stale = http.post(f"/api/skills/{skill_id}/scripts/approve", headers=AUTH,
                      json={"files": fingerprints})
    assert stale.status_code == 409 and lib.script_approval("verif-cas") is None

    fresh = http.get(f"/api/skills/{skill_id}", headers=AUTH).json()["scripts"]
    approved = http.post(f"/api/skills/{skill_id}/scripts/approve", headers=AUTH,
                         json={"files": {item["path"]: item["sha256"]
                                         for item in fresh["files"]}})
    assert approved.status_code == 200
    assert approved.json()["scripts"]["status"] == "approved"
    notices = [e["payload"]["message"] for e in client.events if e["type"] == "notification"]
    assert notices == ["✅ Scripts validés"]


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


def test_skill_file_routes_and_their_preview(client, tmp_path):
    http = client.http
    skill_id = http.post("/api/skills", headers=AUTH, json={
        "name": "fiche", "description": MAIL, "instructions": STEPS}).json()["id"]
    refs = tmp_path / "references"
    refs.mkdir()
    (refs / "regles.md").write_text("Règles", encoding="utf-8")
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG")
    view = http.post(f"/api/skills/{skill_id}/files", headers=AUTH,
                     json={"paths": [str(refs), str(logo)]}).json()
    assert [file["path"] for file in view["files"]] == ["logo.png", "references/regles.md"]
    # Navigateur : le contenu, rangé au chemin donné
    uploaded = http.post(f"/api/skills/{skill_id}/files/upload", headers=AUTH,
                         files={"file": ("modele.md", b"## {nom}")},
                         data={"path": "assets/modele.md"})
    assert "assets/modele.md" in [file["path"] for file in uploaded.json()["files"]]
    refused = http.post(f"/api/skills/{skill_id}/files/upload", headers=AUTH,
                        files={"file": ("SKILL.md", b"---\nname: x\n---\n")})
    assert refused.status_code == 409 and "SKILL.md" in refused.json()["detail"]
    # Un clic sur un fichier du skill : son aperçu ; un fichier d'ailleurs, non
    rules = str(Path(view["folder"]) / "references" / "regles.md")
    shown = http.post("/api/files/text", headers=AUTH, json={"path": rules})
    assert shown.status_code == 200 and shown.json()["text"] == "Règles"
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    assert http.post("/api/files/text", headers=AUTH,
                     json={"path": str(outside)}).status_code == 404
    removed = http.post(f"/api/skills/{skill_id}/files/remove", headers=AUTH,
                        json={"paths": ["logo.png"]}).json()
    assert "logo.png" not in [file["path"] for file in removed["files"]]
    assert http.post(f"/api/skills/{skill_id}/files/remove", headers=AUTH,
                     json={"paths": ["absent.md"]}).status_code == 409


class _Prompts:
    """Bibliothèque de prompts réduite à ce que lisent les menus « / »."""

    def __init__(self, items):
        self.items = items

    def search(self, prefix):
        return [item for item in self.items if item["command"].startswith(prefix)]

    def list(self):
        return list(self.items)


def test_slash_commands_list_the_skills(client, lib):
    lib.create("mail", MAIL, STEPS)
    commands = client.http.get("/api/prompts/commands?prefix=ma", headers=AUTH).json()["commands"]
    assert commands == [{"command": "mail", "name": "mail", "title": "", "description": MAIL,
                         "skill": True, "kind": "skill"}]
    # Un prompt /mail : les deux proposés, chacun dit d'où il vient
    client.app.engine = SimpleNamespace(prompt_library=_Prompts([
        {"command": "mail", "title": "Mail client", "description": "Relance"}]))
    commands = client.http.get("/api/prompts/commands?prefix=mail",
                               headers=AUTH).json()["commands"]
    assert commands == [
        {"command": "mail", "title": "Mail client", "description": "Relance", "kind": "prompt"},
        {"command": "skill:mail", "name": "mail", "title": "", "description": MAIL,
         "skill": True, "kind": "skill"},
    ]


def test_phone_and_vscode_get_a_skill_named_like_a_prompt(lib, tmp_path, monkeypatch):
    """GET /api/prompts du Relay (téléphone, VS Code) : le prompt /mail et le skill sous
    « skill:mail », avec son nom (leurs menus filtrent aussi par lui) et d'où vient
    chacun."""
    from relay.relay_bridge import RelayBridge  # pylint: disable=import-outside-toplevel
    from relay.relay_server import RelayServer  # pylint: disable=import-outside-toplevel

    lib.create("mail", MAIL, STEPS)
    lib.create("redaction-mail", MAIL, STEPS)
    RelayBridge().reset()
    prompts = _Prompts([{"id": "p1", "command": "mail", "title": "Mail client",
                         "description": "Relance", "content": "Relance {arguments}"}])
    relay = RelayServer(config={}, ai_engine=SimpleNamespace(prompt_library=prompts))
    monkeypatch.setattr(relay, "_upload_dir", tmp_path)
    client = TestClient(relay._app)  # pylint: disable=protected-access
    try:
        unlocked = client.post(f"/api/unlock?token={relay.auth_token}",
                               json=relay.encrypt_json({"code": relay.access_code}))
        session = relay.decrypt_json(unlocked.json())["session"]
        listing = client.get(f"/api/prompts?token={relay.auth_token}&session={session}")
        items = relay.decrypt_json(listing.json())["prompts"]
    finally:
        RelayBridge().reset()
    assert [(item["command"], item["kind"]) for item in items] == [
        ("mail", "prompt"), ("skill:mail", "skill"), ("redaction-mail", "skill")]
    assert items[1] == {"id": "skill:mail", "command": "skill:mail", "name": "mail",
                        "title": "", "description": MAIL, "content": "", "skill": True,
                        "kind": "skill"}


def test_window_hears_skill_changes_from_anywhere(lib, monkeypatch):
    """Un skill créé par le chat ou la conversation Code : le panneau ouvert se relit, et
    le premier skill relit d'avance le prompt du chat (outils skills offerts)."""
    from interfaces.desktop.lifecycle import DesktopApp  # pylint: disable=import-outside-toplevel

    primed, published = [], []
    app = DesktopApp.__new__(DesktopApp)
    app.bus = SimpleNamespace(publish=lambda kind, payload: published.append((kind, payload)))
    app.chat = SimpleNamespace(prime_prompt=lambda: primed.append(1))
    app._skills = None  # pylint: disable=protected-access
    app._skill_tools = None  # pylint: disable=protected-access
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
    # Premier script d'un skill activé (run_skill_script offert), puis plus aucun
    lib.create("mail", MAIL, STEPS)
    primed.clear()
    lib.add_files("mail", {"scripts/signer.py": b"print('ok')"})
    lib.update("mail", description="Encore")
    lib.remove_files("mail", ["scripts/signer.py"])
    assert primed == [1, 1]


def test_skill_tools_follow_skills_dir_in_every_module(tmp_path, monkeypatch):
    """Le chat, le Relay et la conversation Code lisent la même bibliothèque."""
    monkeypatch.setattr(skills, "SKILLS_DIR", tmp_path / "partage")
    skills.library().create("partage", MAIL, STEPS)
    assert hub_module._skills_for("Bonjour").section is not None  # pylint: disable=protected-access
    assert inspect.iscoroutinefunction(hub_module.CodeHub._host_approval)  # pylint: disable=protected-access
