"""Réglages communs aux tests."""

import pytest

import core.chat_memory as chat_memory
from core import mcp_client, mcp_oauth, mcp_servers, skill_scripts, skills
from interfaces.desktop import skills as desktop_skills


@pytest.fixture(autouse=True)
def _isolated_mcp_files(monkeypatch, tmp_path):
    """Serveurs MCP choisis dans le menu (data/mcp_servers.json), jetons OAuth,
    journaux des serveurs et fichiers rendus par leurs outils : dans le dossier
    du test. Sans cela, chaque AIEngine des tests lancerait les serveurs MCP de
    l'utilisateur ; aucun test n'ouvre de navigateur."""
    monkeypatch.setattr(mcp_servers, "USER_FILE", tmp_path / "data" / "mcp_servers.json")
    monkeypatch.setattr(mcp_oauth, "TOKENS_FILE", tmp_path / "data" / "mcp_oauth.json")
    monkeypatch.setattr(mcp_oauth, "open_browser", lambda _url: None)
    monkeypatch.setattr(mcp_client, "LOG_DIR", tmp_path / "logs" / "mcp")
    monkeypatch.setattr(mcp_client, "OUTPUT_DIR", tmp_path / "outputs" / "mcp")


@pytest.fixture(autouse=True)
def _isolated_skills(monkeypatch, tmp_path):
    """Skills (data/skills/), leurs exports, les fichiers reçus du navigateur et les
    dossiers de travail de leurs scripts : dans le dossier du test. La bibliothèque
    du processus (skills.library) suit SKILLS_DIR : chaque test a la sienne, vide."""
    monkeypatch.setattr(skills, "SKILLS_DIR", tmp_path / "data" / "skills")
    monkeypatch.setattr(skills, "EXPORT_DIR", tmp_path / "outputs" / "exports" / "skills")
    monkeypatch.setattr(desktop_skills, "UPLOAD_DIR", tmp_path / "temp" / "skills_import")
    monkeypatch.setattr(skill_scripts, "WORK_ROOT", tmp_path / "outputs" / "skills")


@pytest.fixture(autouse=True)
def _no_chat_memory_reader(monkeypatch):
    """Le chat ne lit pas ce qu'un message change dans sa mémoire avec un vrai
    modèle pendant les tests (core/chat_memory.py) : son lecteur appellerait
    Ollama, ou attendrait 2 s qu'un faux serveur refuse la connexion, à chaque
    réponse. Un test qui en veut un le remplace par le sien."""
    monkeypatch.setattr(chat_memory.ChatMemoryReader, "for_llm",
                        classmethod(lambda cls, llm: None))
