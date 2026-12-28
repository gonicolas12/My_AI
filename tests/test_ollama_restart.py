"""
Tests du redémarrage d'Ollama au lancement (launch_unified._restart_ollama).

Le lanceur arrête Ollama, application bureau comprise, pour le relancer avec
ses propres variables. Or taskkill rend la main avant la fin de l'arrêt : le
serveur tué gardait encore un instant le port 11434 sans plus répondre, le
lanceur le croyait arrêté, et « ollama serve », relancé aussitôt, s'arrêtait
faute de port. L'application bureau étant arrêtée elle aussi, plus rien ne
relançait Ollama. Aucun vrai Ollama n'est lancé ici : le port, les serveurs et
l'horloge sont simulés.
"""

# Les fonctions du lanceur testées ici sont privées
# pylint: disable=protected-access

import importlib.util
import socket
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Imports lourds du lanceur (modèles d'embeddings, Ollama) : inutiles ici
_STUBS = {
    "interfaces.onboarding": {"sync_custom_model": None},
    "core.passage_embeddings": {"prefetch_in_background": None},
    "core.network": {"configure_network_environment": lambda: None},
}


class FakeServer:
    """Processus « ollama serve » simulé."""

    def __init__(self, returncode=None):
        self.returncode = returncode

    def poll(self):
        """Code de sortie, None tant que le serveur tourne."""
        return self.returncode


class FakeOllama:
    """Port d'Ollama, serveurs et horloge simulés, comme observés sous Windows.

    Un serveur tué ne répond plus mais garde son port encore un instant ; au
    démarrage, un serveur tient le port mais ne répond qu'une fois les GPU
    détectés ; « ollama serve » lancé sur un port pris s'arrête aussitôt.
    """

    def __init__(self):
        self.now = 0.0
        self.holder = None  # ce qui tient le port : None, "ollama" ou "autre"
        self.answers = False  # le serveur en place répond aux requêtes
        self.release_delay = 0.0  # temps pendant lequel un serveur tué garde le port
        self.released_at = None  # fin de l'arrêt du serveur tué
        self.startup_requests = 2  # requêtes sans réponse au démarrage (détection des GPU)
        self.pending = 0  # requêtes auxquelles le serveur en place ne répondra pas encore
        self.crash = False  # « ollama serve » s'arrête au démarrage, même port libre
        self.kills = 0
        self.requests = 0
        self.launches = []  # port libre ou non au lancement de chaque « ollama serve »
        self.server_env = None  # environnement du dernier « ollama serve »

    def monotonic(self):
        """time.monotonic du lanceur."""
        return self.now

    def sleep(self, seconds):
        """time.sleep du lanceur : avance l'horloge, sans attendre."""
        self.now += seconds

    def port_is_free(self):
        """launch_unified._port_is_free"""
        if self.released_at is not None and self.now >= self.released_at:
            self.holder, self.released_at = None, None
        return self.holder is None

    def is_running(self, timeout=2.0):
        """launch_unified._ollama_is_running"""
        del timeout
        self.requests += 1
        if self.holder == "ollama" and not self.answers and self.released_at is None:
            if self.pending:
                self.pending -= 1
            else:
                self.answers = True
        return self.answers

    def kill(self):
        """launch_unified._kill_ollama : n'arrête qu'Ollama."""
        self.kills += 1
        if self.holder == "ollama":
            self.answers = False
            self.released_at = self.now + self.release_delay

    def popen(self, command, **kwargs):
        """subprocess.Popen, pour « ollama serve »."""
        assert command == ["ollama", "serve"]
        self.server_env = kwargs.get("env")
        free = self.port_is_free()
        self.launches.append(free)
        if self.crash or not free:
            # « bind: Only one usage of each socket address » quand le port est pris
            return FakeServer(returncode=1)
        self.holder, self.answers, self.pending = "ollama", False, self.startup_requests
        return FakeServer()


@pytest.fixture(name="launcher")
def _launcher(monkeypatch):
    """launch_unified chargé sans ses imports lourds."""
    for name, attributes in _STUBS.items():
        module = types.ModuleType(name)
        vars(module).update(attributes)
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(sys, "path", list(sys.path))  # le lanceur y ajoute sa racine
    spec = importlib.util.spec_from_file_location("launch_unified", ROOT / "launch_unified.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    return launcher


@pytest.fixture(name="ollama")
def _ollama(launcher, monkeypatch):
    """Ollama simulé, branché sur le lanceur."""
    ollama = FakeOllama()
    monkeypatch.setattr(launcher, "_port_is_free", ollama.port_is_free)
    monkeypatch.setattr(launcher, "_ollama_is_running", ollama.is_running)
    monkeypatch.setattr(launcher, "_kill_ollama", ollama.kill)
    monkeypatch.setattr(launcher.subprocess, "Popen", ollama.popen)
    clock = types.SimpleNamespace(monotonic=ollama.monotonic, sleep=ollama.sleep)
    monkeypatch.setattr(launcher, "time", clock)
    return ollama


@pytest.fixture(name="ensure")
def _ensure(launcher, ollama, monkeypatch):
    """_ensure_ollama_parallel, sans lire le dernier calibrage ni variable de l'utilisateur."""
    del ollama  # branché sur le lanceur
    monkeypatch.setattr(launcher, "saved_env", dict)
    monkeypatch.setattr(launcher, "current_placement_label", lambda: None)
    monkeypatch.delenv("OLLAMA_NUM_PARALLEL", raising=False)  # rétablie après le test
    monkeypatch.delenv("LLAMA_ARG_CACHE_RAM", raising=False)
    return launcher._ensure_ollama_parallel


@pytest.fixture(name="pc_ram")
def _pc_ram(launcher, monkeypatch):
    """Simule la RAM du PC, en Gio, telle que psutil la donne."""

    def simulate(gib):
        memory = types.SimpleNamespace(total=int(gib * 1024 ** 3))
        monkeypatch.setattr(launcher, "psutil",
                            types.SimpleNamespace(virtual_memory=lambda: memory))

    return simulate


def test_waits_for_killed_server_to_release_port(launcher, ollama):
    """Cas observé : le serveur tué ne répond plus mais garde le port un instant."""
    ollama.holder, ollama.answers = "ollama", True  # application bureau en marche
    ollama.release_delay = 0.8

    assert launcher._restart_ollama({}) is True
    assert ollama.kills == 1
    assert ollama.launches == [True]  # lancé une fois, port rendu


def test_replaces_server_still_detecting_gpus(launcher, ollama):
    """Application bureau tout juste lancée : son serveur tient le port sans répondre encore."""
    ollama.holder, ollama.pending = "ollama", 5

    assert launcher._restart_ollama({}) is True
    assert ollama.kills == 1
    assert ollama.launches == [True]  # le nôtre, avec nos variables, remplace le sien


def test_starts_server_when_none_runs(launcher, ollama):
    assert launcher._restart_ollama({}) is True
    assert ollama.kills == 0
    assert ollama.launches == [True]


def test_server_stopped_at_startup_is_not_waited_for(launcher, ollama):
    ollama.crash = True

    assert launcher._restart_ollama({}) is False
    assert ollama.requests == 1  # et non 20 requêtes, ≈ 50 s sous Windows


def test_server_that_cannot_be_stopped_is_kept(launcher, ollama):
    """Ollama d'un service système ou de Docker : hors de portée de _kill_ollama."""
    ollama.holder, ollama.answers = "autre", True

    assert launcher._restart_ollama({}) is True
    assert ollama.launches == [False]
    assert ollama.now == pytest.approx(launcher._PORT_RELEASE_TIMEOUT, abs=0.2)


def test_restart_is_announced(ensure, ollama, capsys):
    ollama.holder, ollama.answers = "ollama", True

    ensure()
    out = capsys.readouterr().out
    assert "Redémarrage d'Ollama" in out
    assert "✅ Ollama prêt" in out


def test_server_that_did_not_start_is_reported(ensure, ollama, capsys):
    ollama.crash = True

    ensure()
    out = capsys.readouterr().out
    assert "Ollama n'a pas pu démarrer" in out
    assert "il démarrera sous peu" not in out


def test_server_still_starting_is_reported(ensure, ollama, capsys):
    ollama.startup_requests = 100  # détection des GPU plus longue que l'attente

    ensure()
    assert "il démarrera sous peu" in capsys.readouterr().out


# ── Requêtes simultanées (OLLAMA_NUM_PARALLEL) ──────────────────────────────
# Depuis Ollama 0.40.15, qwen3.5 sert plusieurs requêtes à la fois et chaque
# requête simultanée réserve son contexte (my_ai : 3,9 Gio avec 1, 7,0 Gio avec 4)


def test_app_parallelism_reaches_the_server(ensure, ollama, capsys):
    ensure()
    assert ollama.server_env["OLLAMA_NUM_PARALLEL"] == "4"
    assert "parallélisme: 4 requêtes simultanées" in capsys.readouterr().out


def test_user_parallelism_wins(ensure, ollama, monkeypatch, capsys):
    monkeypatch.setenv("OLLAMA_NUM_PARALLEL", "1")  # pour économiser la mémoire
    ollama.holder, ollama.answers = "ollama", True

    ensure()
    assert ollama.server_env["OLLAMA_NUM_PARALLEL"] == "1"
    out = capsys.readouterr().out
    assert "OLLAMA_NUM_PARALLEL=1" in out
    assert "parallélisme: 1 requête à la fois" in out


def test_unreadable_user_parallelism_falls_back_to_the_app_value(ensure, ollama, monkeypatch):
    monkeypatch.setenv("OLLAMA_NUM_PARALLEL", "beaucoup")

    ensure()
    assert ollama.server_env["OLLAMA_NUM_PARALLEL"] == "4"


def test_parallelism_is_not_written_for_the_whole_system(ensure, monkeypatch):
    """Les autres applis qui utilisent Ollama gardent son réglage (une requête à la fois)."""
    winreg = pytest.importorskip("winreg")

    def refuse(*_args, **_kwargs):
        raise AssertionError("variable écrite dans le registre de l'utilisateur")

    monkeypatch.setattr(winreg, "SetValueEx", refuse)
    ensure()


# ── Cache de prompts en RAM (LLAMA_ARG_CACHE_RAM) ───────────────────────────
# llama-server garde l'état des prompts quittés en mémoire centrale, jusqu'à
# 8 192 Mio quelle que soit la RAM du PC : l'appli baisse la limite des petits PC


@pytest.mark.parametrize("ram, limit", [
    (3.8, "1024"), (7.7, "1024"), (8, "1024"),  # PC de 8 Go ou moins
    (8.1, "2048"), (11.7, "2048"), (15.7, "2048"), (16, "2048"),  # jusqu'à 16 Go
    (16.1, None), (23.6, None), (31.5, None),  # au-dessus : défaut de llama.cpp
])
def test_prompt_cache_limit_follows_the_ram(ensure, ollama, pc_ram, capsys, ram, limit):
    pc_ram(ram)

    ensure()
    assert ollama.server_env.get("LLAMA_ARG_CACHE_RAM") == limit
    out = capsys.readouterr().out
    if limit:
        assert f"(parallélisme: 4 requêtes simultanées, cache de prompts: {limit} Mio)" in out
    else:
        assert "(parallélisme: 4 requêtes simultanées)" in out


def _unreadable_ram():
    raise OSError("mémoire illisible")


@pytest.mark.parametrize("psutil", [
    None, types.SimpleNamespace(virtual_memory=_unreadable_ram),
    types.SimpleNamespace(virtual_memory=lambda: types.SimpleNamespace(total=0)),
])
def test_unreadable_ram_leaves_the_prompt_cache_alone(launcher, ensure, ollama, monkeypatch,
                                                      capsys, psutil):
    monkeypatch.setattr(launcher, "psutil", psutil)

    ensure()
    assert "LLAMA_ARG_CACHE_RAM" not in ollama.server_env
    out = capsys.readouterr().out
    assert "✅ Ollama prêt" in out and "cache de prompts" not in out


@pytest.mark.parametrize("ram", [7.7, 15.7, 31.5])
@pytest.mark.parametrize("value", ["4096", "0", "-1"])  # 0 : pas de cache, -1 : sans limite
def test_user_prompt_cache_limit_wins(ensure, ollama, pc_ram, monkeypatch, capsys, ram, value):
    pc_ram(ram)
    monkeypatch.setenv("LLAMA_ARG_CACHE_RAM", value)

    ensure()
    assert ollama.server_env["LLAMA_ARG_CACHE_RAM"] == value
    assert "cache de prompts" not in capsys.readouterr().out  # pas posé par l'appli


@pytest.mark.parametrize("ram, limit", [(15.7, "2048"), (31.5, None)])
@pytest.mark.parametrize("value", ["beaucoup", "2 Go", "1.5", "-"])
def test_unreadable_user_prompt_cache_limit_is_ignored(ensure, ollama, pc_ram, monkeypatch,
                                                       ram, limit, value):
    """llama-server prend une valeur illisible pour une erreur : elle ne lui est pas passée."""
    pc_ram(ram)
    monkeypatch.setenv("LLAMA_ARG_CACHE_RAM", value)

    ensure()
    assert ollama.server_env.get("LLAMA_ARG_CACHE_RAM") == limit


def test_calibration_restart_keeps_the_prompt_cache_limit(launcher, ollama, pc_ram, monkeypatch):
    """Le module de placement relance le serveur par _restart_ollama, avec ses variables."""
    monkeypatch.delenv("LLAMA_ARG_CACHE_RAM", raising=False)
    monkeypatch.delenv("OLLAMA_KV_CACHE_TYPE", raising=False)
    pc_ram(15.7)

    assert launcher._restart_ollama({"OLLAMA_KV_CACHE_TYPE": "q8_0"}) is True
    assert ollama.server_env["LLAMA_ARG_CACHE_RAM"] == "2048"
    assert ollama.server_env["OLLAMA_KV_CACHE_TYPE"] == "q8_0"


def test_prompt_cache_limit_goes_only_to_the_server(launcher, ensure, pc_ram, monkeypatch):
    """Ni dans l'environnement de l'appli, ni dans celui de l'utilisateur."""
    pc_ram(15.7)
    if sys.platform.startswith("win"):
        import winreg  # pylint: disable=import-outside-toplevel

        def refuse(*_args, **_kwargs):
            raise AssertionError("variable écrite dans le registre de l'utilisateur")

        monkeypatch.setattr(winreg, "SetValueEx", refuse)

    ensure()
    assert "LLAMA_ARG_CACHE_RAM" not in launcher.os.environ


# ── Arrêt d'Ollama : celui de l'appli seulement ─────────────────────────────
# « taskkill /IM ollama.exe » arrêtait aussi un autre « ollama serve » de
# l'utilisateur, lancé sur un autre port avec ses propres modèles (le labo de
# My_OS, sur 11500 ; constaté le 10/12/2026). Processus et ports simulés : aucun
# processus n'est arrêté ici.


class FakePsutil(types.SimpleNamespace):
    """Ce que _kill_ollama utilise de psutil, sur une liste de processus simulés."""

    CONN_LISTEN = "LISTEN"

    class Error(Exception):
        """psutil.Error"""

    class AccessDenied(Error):
        """psutil.AccessDenied"""

    def __init__(self):
        super().__init__(processes=[])

    def process_iter(self, attrs=None):
        """Tous les processus, enfants compris, comme psutil.process_iter."""
        del attrs
        return list(self.processes)


class FakeProcess:
    """Processus simulé : nom, ports écoutés, enfants ; kill() le note."""

    def __init__(self, world, pid, name, ports=(), children=(), denied=False):
        self.pid, self.info, self.ports = pid, {"name": name}, ports
        self._children, self.denied, self.killed = list(children), denied, False
        self.world = world
        world.processes.append(self)

    def net_connections(self, kind="tcp"):
        """Sockets TCP du processus (AccessDenied pour un autre utilisateur)."""
        assert kind == "tcp"
        if self.denied:
            raise self.world.AccessDenied()
        return [types.SimpleNamespace(status="LISTEN",
                                      laddr=types.SimpleNamespace(ip="127.0.0.1", port=port))
                for port in self.ports]

    def children(self, recursive=False):
        """Enfants, et petits-enfants avec recursive."""
        found = list(self._children)
        if recursive:
            for child in self._children:
                found += child.children(recursive=True)
        return found

    def kill(self):
        """psutil.Process.kill"""
        self.killed = True


@pytest.fixture(name="processes")
def _processes(launcher, monkeypatch):
    """psutil simulé, et les commandes du système relevées sans être lancées."""
    world = FakePsutil()
    world.commands = []
    monkeypatch.setattr(launcher, "psutil", world)
    monkeypatch.setattr(launcher.subprocess, "run",
                        lambda command, **_kwargs: world.commands.append(command))
    return world


def _windows_with_a_lab(processes):
    """L'appli Ollama et son serveur (port 11434), plus un labo sur 11500."""
    runner = FakeProcess(processes, 12, "llama-server.exe")
    server = FakeProcess(processes, 11, "ollama.exe", ports=(11434,), children=[runner])
    app = FakeProcess(processes, 10, "ollama app.exe", children=[server])
    lab_runner = FakeProcess(processes, 21, "llama-server.exe")
    lab = FakeProcess(processes, 20, "ollama.exe", ports=(11500,), children=[lab_runner])
    return app, server, runner, lab, lab_runner


def test_windows_stops_the_app_and_its_server_but_not_another_ollama(launcher, processes,
                                                                    monkeypatch):
    monkeypatch.setattr(launcher, "IS_WINDOWS", True)
    monkeypatch.setattr(launcher, "IS_MACOS", False)
    app, server, runner, lab, lab_runner = _windows_with_a_lab(processes)

    launcher._kill_ollama()
    assert app.killed and server.killed and runner.killed
    assert not lab.killed and not lab_runner.killed
    assert processes.commands == []  # ni taskkill ni pkill


def test_windows_stops_a_server_left_by_a_previous_launch(launcher, processes, monkeypatch):
    """Le serveur détaché d'un lancement précédent tient le port, sans application bureau."""
    monkeypatch.setattr(launcher, "IS_WINDOWS", True)
    monkeypatch.setattr(launcher, "IS_MACOS", False)
    runner = FakeProcess(processes, 41, "llama-server.exe")
    server = FakeProcess(processes, 40, "ollama.exe", ports=(11434,), children=[runner])
    lab = FakeProcess(processes, 20, "ollama.exe", ports=(11500,))
    other = FakeProcess(processes, 30, "python.exe", ports=(11434,))  # pas Ollama

    launcher._kill_ollama()
    assert server.killed and runner.killed
    assert not lab.killed and not other.killed


@pytest.mark.parametrize("macos", [False, True])
def test_macos_and_linux_stop_only_the_server_of_the_port(launcher, processes, monkeypatch,
                                                          macos):
    monkeypatch.setattr(launcher, "IS_WINDOWS", False)
    monkeypatch.setattr(launcher, "IS_MACOS", macos)
    runner = FakeProcess(processes, 51, "llama-server")
    server = FakeProcess(processes, 50, "ollama", ports=(11434,), children=[runner])
    other = FakeProcess(processes, 60, "ollama", ports=(11500,))

    launcher._kill_ollama()
    assert server.killed and runner.killed and not other.killed
    # Sous macOS, l'application bureau est quittée, sinon elle relancerait son serveur
    quits = [command for command in processes.commands if command[0] == "osascript"]
    assert len(quits) == (1 if macos else 0)
    assert not any(command[0] == "pkill" for command in processes.commands)


def test_a_server_of_another_user_is_left_alone(launcher, processes, monkeypatch):
    """Service système (utilisateur « ollama ») : ses sockets échappent à psutil."""
    monkeypatch.setattr(launcher, "IS_WINDOWS", False)
    monkeypatch.setattr(launcher, "IS_MACOS", False)
    service = FakeProcess(processes, 70, "ollama", ports=(11434,), denied=True)

    launcher._kill_ollama()  # sans exception
    assert not service.killed


def test_without_psutil_only_the_desktop_app_is_stopped(launcher, processes, monkeypatch):
    monkeypatch.setattr(launcher, "psutil", None)
    monkeypatch.setattr(launcher, "IS_WINDOWS", True)
    monkeypatch.setattr(launcher, "IS_MACOS", False)

    launcher._kill_ollama()
    assert processes.commands == [["taskkill", "/F", "/IM", "ollama app.exe", "/T"]]


def test_listens_on_reads_the_real_sockets(launcher):
    """Vrai psutil, sur ce processus de test qui écoute sur un port libre quelconque."""
    psutil = pytest.importorskip("psutil")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        me = psutil.Process()
        assert launcher._listens_on(me, port) is True
        assert launcher._listens_on(me, port + 1 if port < 65535 else port - 1) is False


def test_port_is_free_sees_a_listening_server(launcher, monkeypatch):
    """Vrai socket, sur un port libre quelconque plutôt que celui d'Ollama."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        monkeypatch.setattr(launcher, "_OLLAMA_PORT", server.getsockname()[1])
        server.listen()
        assert launcher._port_is_free() is False
    assert launcher._port_is_free() is True


# ── Options du lanceur ──────────────────────────────────────────────────────


def test_web_interface_is_the_default(launcher):
    args = launcher._parse_args([])
    assert (args.ui, args.dev, args.headless, args.port) == ("web", False, False, 0)


def test_old_ui_option_accepts_only_the_web_interface(launcher):
    # « --ui web » des commandes existantes ; l'interface Tk n'existe plus
    assert launcher._parse_args(["--ui", "web", "--dev"]).dev is True
    assert launcher._parse_args(["--dev", "--port", "5190"]).port == 5190
    for retired in ("tk", "qt"):
        with pytest.raises(SystemExit):
            launcher._parse_args(["--ui", retired])


def test_the_launcher_opens_the_web_window(launcher, monkeypatch):
    """main() : la fenêtre web, avec ce module comme lanceur (étapes de lifecycle.py)."""
    opened = []
    lifecycle = types.ModuleType("interfaces.desktop.lifecycle")
    lifecycle.run_desktop = lambda module, dev, port: opened.append((module, dev, port))
    monkeypatch.setitem(sys.modules, "interfaces.desktop.lifecycle", lifecycle)
    monkeypatch.setitem(sys.modules, "launch_unified", launcher)
    monkeypatch.setattr(sys, "argv", ["launch_unified.py", "--dev"])
    monkeypatch.setattr(launcher.os, "_exit", lambda code: (_ for _ in ()).throw(SystemExit(code)))

    with pytest.raises(SystemExit) as stopped:
        launcher.main()
    assert stopped.value.code == 0
    assert opened == [(launcher, True, 0)]
