"""Réglages communs aux tests."""

import asyncio
import errno
import socket

import pytest

import core.chat_memory as chat_memory
from core import (attachment_tools, chat_orchestrator, mcp_client, mcp_oauth, mcp_servers,
                  skill_scripts, skills)
from interfaces.desktop import skills as desktop_skills

# ── Le vrai Ollama hors d'atteinte ─────────────────────────────────────────
# Connexions à son port sur la machine refusées, comme s'il était arrêté : le premier
# AIEngine de la suite ne préchauffe plus le vrai modèle (keep_alive d'une heure, num_ctx
# de l'appli), aucun test ne génère pour de bon, et les résultats ne dépendent plus de
# l'Ollama de la machine ni ne gênent ce qu'il fait. Les faux Ollama des tests écoutent
# sur un port libre.
OLLAMA_PORT = 11434
_LOOPBACK = {"127.0.0.1", "localhost", "::1", "0.0.0.0", "::"}
_REFUSED = "Ollama hors d'atteinte pendant les tests (tests/conftest.py)"
_connect, _connect_ex = socket.socket.connect, socket.socket.connect_ex


def _to_ollama(address) -> bool:
    try:
        host, port = address[0], address[1]
    except (TypeError, IndexError):  # adresse sans port (socket Unix)
        return False
    return port == OLLAMA_PORT and str(host).lower() in _LOOPBACK


def _refusing_connect(self, address):
    if _to_ollama(address):
        raise ConnectionRefusedError(errno.ECONNREFUSED, _REFUSED)
    return _connect(self, address)


def _refusing_connect_ex(self, address):
    return errno.ECONNREFUSED if _to_ollama(address) else _connect_ex(self, address)


def _refuse_in(loop_class):
    """asyncio (httpx asynchrone…) ouvre ses connexions par sock_connect de sa boucle."""
    original = loop_class.sock_connect

    async def sock_connect(self, sock, address):
        if _to_ollama(address):
            raise ConnectionRefusedError(errno.ECONNREFUSED, _REFUSED)
        return await original(self, sock, address)

    loop_class.sock_connect = sock_connect


socket.socket.connect = _refusing_connect
socket.socket.connect_ex = _refusing_connect_ex
for _module, _name in (("proactor_events", "BaseProactorEventLoop"),
                       ("selector_events", "BaseSelectorEventLoop")):
    _loop_class = getattr(getattr(asyncio, _module, None), _name, None)
    if _loop_class is not None:  # la boucle proactor n'est chargée que sous Windows
        _refuse_in(_loop_class)


@pytest.fixture(autouse=True)
def _no_request_judge(monkeypatch):
    """La lecture de la demande par le modèle (core/request_judge.py) ne répond pas : la
    boucle d'outils et le choix des outils avec une pièce jointe s'en tiennent à leurs
    règles. Les tests qui la portent la remplacent."""
    monkeypatch.setattr(chat_orchestrator, "judge_request", lambda *_args, **_kwargs: "")
    monkeypatch.setattr(attachment_tools, "judge_with_attachment",
                        lambda *_args, **_kwargs: frozenset())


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
