"""
Cycle de vie de l'appli desktop web

Le serveur local répond tout de suite : la fenêtre affiche l'écran de
chargement et l'étape en cours. Un fil enchaîne ensuite les étapes du lanceur,
dans l'ordre de launch_unified.py :

  1. téléchargement en arrière-plan du modèle des longs documents ;
  2. redémarrage d'Ollama avec les variables du placement ;
  3. assistant de premier lancement, si nécessaire ;
  4. recréation de my_ai si le Modelfile a changé ;
  5. placement du modèle (mesuré seulement après un changement).

Viennent ensuite le moteur, le chat, le Relay (relay.auto_start) et le
scheduler. Rien n'appelle Ollama avant la fin du placement : une requête
pendant la mesure la fausserait.
"""

import json
import os
import secrets
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from core import i18n, skill_tools
from core.chat_service import ChatError, ChatService
from core.i18n import tr
from interfaces.desktop.agents import AgentsService
from interfaces.desktop.code import CodeService
from interfaces.desktop.events import EventBus
from interfaces.desktop.memory import MemoryService
from interfaces.desktop.model_setup import FirstLaunch, ModelJobs, OllamaSetup
from interfaces.desktop.prompts import PromptsService
from interfaces.desktop.resources import ResourcesService
from interfaces.desktop.skills import SkillsService
from interfaces.desktop.schedule import ScheduleService
from interfaces.desktop.server import DesktopServer
from interfaces.desktop.settings import SettingsService
from utils import no_console
from utils.desktop_notify import plain_text
from utils.logger import setup_logger

logger = setup_logger("DesktopApp")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# État local de l'interface (session courante, fenêtre, barre latérale), ignoré par git
STATE_FILE = PROJECT_ROOT / "data" / ".desktop_state.json"

# Port du serveur local en mode --dev : celui que vise le proxy de Vite
# (frontend/vite.config.ts, MY_AI_DESKTOP_PORT), pour lancer Vite et l'appli
# dans n'importe quel ordre
DEV_BACKEND_PORT = 5180

# État de l'interface retenu d'un lancement à l'autre, avec sa valeur par défaut
# (volet d'aperçu : 560 px, comme dans Tk)
UI_DEFAULTS: Dict[str, Any] = {"sidebar_open": False, "preview_width": 560,
                               "closed_folders": []}

# Résumé du toast de fin de tâche planifiée : 160 caractères (_show_scheduled_toast de Tk)
TOAST_SUMMARY_LIMIT = 160


class DesktopState:
    """Petit fichier d'état de l'interface (data/.desktop_state.json)."""

    def __init__(self, path: Path = STATE_FILE):
        self._path = path
        self._lock = threading.Lock()

    def exists(self) -> bool:
        """Le fichier existe : la fenêtre a déjà été lancée sur ce poste."""
        return self._path.exists()

    def read(self) -> Dict[str, Any]:
        """Contenu du fichier ({} s'il manque ou s'il est illisible)."""
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def get(self, key: str, default=None):
        """Valeur d'une clé."""
        return self.read().get(key, default)

    def set(self, key: str, value) -> None:
        """Enregistre une clé (écriture atomique)."""
        with self._lock:
            data = self.read()
            data[key] = value
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self._path.with_suffix(".json.tmp")
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                os.replace(tmp, self._path)
            except OSError as exc:
                logger.warning("État de l'interface non enregistré : %s", exc)


def _config_flag(key: str, default=False):
    """Réglage de config.yaml (core.config), avec repli silencieux."""
    try:
        from core.config import get_config  # pylint: disable=import-outside-toplevel
        return get_config().get(key, default)
    except Exception:  # pylint: disable=broad-except
        return default


def _save_autoread(enabled: bool) -> None:
    """Lecture automatique enregistrée dans config.yaml, commentaires gardés."""
    from interfaces.onboarding import set_config_flag  # pylint: disable=import-outside-toplevel
    set_config_flag("ui.tts_autoread", bool(enabled))


def _notify_desktop(title: str, message: str) -> bool:
    """Notification du système (utils/desktop_notify.py : winotify, osascript, plyer)."""
    from utils.desktop_notify import notify_desktop  # pylint: disable=import-outside-toplevel
    return notify_desktop(title, message)


class DesktopApp:
    """Appli desktop : serveur local, étapes de lancement, moteur et services."""

    def __init__(self, launcher, *, headless: bool = False, dev: bool = False,
                 port: int = 0, state: Optional[DesktopState] = None):
        """
        Args:
            launcher: module launch_unified (redémarrage d'Ollama, placement…)
            headless: sans fenêtre (tests, client WebSocket)
            dev: interface servie par Vite (rechargement à chaud)
            port: port du serveur local (0 : port libre)
            state: état local de l'interface (data/.desktop_state.json)
        """
        self._launcher = launcher
        self.headless = headless
        self.dev = dev
        self.token = secrets.token_urlsafe(32)
        self.bus = EventBus()
        self.state = state or DesktopState()

        self.config = None
        self.engine = None
        self.chat: Optional[ChatService] = None
        self.relay = None
        self.scheduler = None
        self._agent_service = None
        self._agents: Optional[AgentsService] = None
        self._resources: Optional[ResourcesService] = None
        self._schedule: Optional[ScheduleService] = None
        self._code: Optional[CodeService] = None
        # Focus de la fenêtre, signalé par la page : notification de fin d'un fil long
        self.window_focused = True
        self._voice = None
        # Fonctions d'Ollama et de config.yaml (remplacées par la démonstration)
        self.ollama_setup = OllamaSetup()
        self._model_jobs: Optional[ModelJobs] = None
        self._first_launch: Optional[FirstLaunch] = None
        self._settings: Optional[SettingsService] = None
        self._memory: Optional[MemoryService] = None
        self._prompts: Optional[PromptsService] = None
        self._skills: Optional[SkillsService] = None
        # Des skills existent, un skill activé a un script : ce qui décide des outils
        # skills offerts au modèle du chat (relu d'avance quand cela change,
        # _skills_changed ; core/skill_tools.tool_state)
        self._skill_tools: Optional[Tuple[bool, bool]] = None
        self._services_lock = threading.RLock()

        self._lock = threading.Lock()
        self._status: Dict[str, Any] = {
            "state": "starting", "step": "", "label": "", "detail": "",
            "error": None, "ollama": True, "placement": None,
        }
        self._relay_snapshot: Optional[Dict[str, Any]] = None
        # Deux démarrages à la fois (Ctrl+R répété) : un seul RelayServer
        self._relay_lock = threading.Lock()
        self._relay_watch: Optional[threading.Thread] = None
        self._closing = False
        self._closed = threading.Event()

        self.server = DesktopServer(self, port=port)

    # ── Démarrage ───────────────────────────────────────────────────────────

    def start(self) -> str:
        """Démarre le serveur puis les étapes de lancement ; renvoie l'URL de la fenêtre."""
        self._init_language()
        # Libellé d'attente dans la langue choisie, avant la première étape
        with self._lock:
            self._status["label"] = tr("launch.starting")
        self.server.start()
        threading.Thread(target=self._launch, name="desktop-launch", daemon=True).start()
        return self.url

    @property
    def url(self) -> str:
        """Adresse de la fenêtre, jeton dans le fragment (jamais envoyé au serveur)."""
        return f"http://127.0.0.1:{self.server.port}/#token={self.token}"

    def status(self) -> Dict[str, Any]:
        """Étape de lancement, ou état du moteur."""
        with self._lock:
            return dict(self._status)

    def ui_state(self) -> Dict[str, Any]:
        """État de l'interface retenu d'un lancement à l'autre (barre latérale…)."""
        saved = self.state.get("ui")
        saved = saved if isinstance(saved, dict) else {}
        return {key: type(default)(saved.get(key, default))
                for key, default in UI_DEFAULTS.items()}

    def set_ui_state(self, values: Dict[str, Any]) -> Dict[str, Any]:
        """Retient les valeurs connues de l'état de l'interface ; renvoie l'état complet."""
        state = self.ui_state()
        state.update({key: value for key, value in values.items() if key in UI_DEFAULTS})
        self.state.set("ui", state)
        return self.ui_state()

    def _set_status(self, **fields) -> None:
        with self._lock:
            self._status.update(fields)
            status = dict(self._status)
        self.bus.publish("engine.status", status)

    def _step(self, step: str) -> None:
        label = tr(f"launch.{step}")
        logger.info("Lancement : %s", label)
        self._set_status(step=step, label=label, detail="")

    def _launch(self) -> None:
        """Étapes du lanceur, puis moteur et services (fil dédié)."""
        launcher = self._launcher
        try:
            self._step("prefetch")
            launcher.prefetch_in_background()

            self._step("ollama")
            launcher._ensure_ollama_parallel()  # pylint: disable=protected-access
            ollama_ok = launcher._ollama_is_running()  # pylint: disable=protected-access
            # Arrêté sans repartir (et non « pas encore prêt ») : la fenêtre l'affiche
            if not ollama_ok and launcher._port_is_free():  # pylint: disable=protected-access
                self._set_status(error=tr("launch.ollamaFailed"), ollama=False)

            self._step("onboarding")
            if not self._onboarding():
                return  # appli fermée pendant l'assistant

            self._step("model")
            launcher.sync_custom_model(on_progress=self._model_update)

            self._step("placement")
            placement = launcher.ensure_best_placement(
                launcher._restart_ollama,  # pylint: disable=protected-access
                on_progress=lambda line: self._set_status(detail=line),
            )
            # Calibrage en échec : l'ancien placement ne dit plus où tourne le modèle
            self._set_status(placement=launcher.placement_label() if placement else None)

            self._step("engine")
            self._start_engine()

            self._step("services")
            self._start_services()
            self._restore_session()
            self.preload_voice()
            self._set_status(state="ready", step="ready", label=tr("launch.ready"), detail="")
        except Exception as exc:  # pylint: disable=broad-except
            logger.exception("Lancement en échec")
            self._set_status(state="error", error=tr("launch.failed", error=exc))

    def _model_update(self, detail: str) -> None:
        """my_ai recréé (Modelfile changé) : l'écran de chargement nomme la mise à jour.

        Le téléchargement du modèle de base, puis la création de my_ai, en détail.
        """
        self._set_status(label=tr("launch.modelUpdate"), detail=detail)

    # ── Langue ──────────────────────────────────────────────────────────────

    def _init_language(self) -> None:
        """Langue du réglage, ou celle du système au tout premier lancement.

        Fenêtre jamais lancée sur ce poste (pas d'état local) : My_AI parle
        d'emblée la langue du système s'il la connaît, l'anglais sinon ; le
        choix reste modifiable dans l'assistant et les Réglages. Sans fenêtre
        (--headless, tests), le réglage n'est jamais réécrit.
        """
        language = i18n.normalize(self.ollama_setup.values().get("language"))
        if not self.headless and not self.state.exists():
            detected = i18n.system_language()
            if detected != language:
                try:
                    self.ollama_setup.set_flag("language.default", detected)
                    language = detected
                except Exception as exc:  # pylint: disable=broad-except
                    logger.warning("Langue du système non enregistrée : %s", exc)
            self.state.set("language_set", True)
        i18n.set_language(language or i18n.SOURCE_LANGUAGE)

    def language_view(self) -> Dict[str, Any]:
        """Langue de l'interface et langues proposées (GET /api/i18n)."""
        supported = [code for code in self.ollama_setup.values().get("languages", [])
                     if i18n.normalize(code) == code]
        return {"language": i18n.current_language(),
                "languages": supported or list(i18n.SUPPORTED_LANGUAGES)}

    def set_language(self, code: str) -> Dict[str, Any]:
        """Langue de l'interface et langue par défaut du modèle, à chaud.

        config.yaml, le moteur en cours, les messages du serveur ; la fenêtre
        et les téléphones du Relay suivent (événement, message du Relay).
        """
        language = self.settings.set_language(code)
        i18n.set_language(language)
        self.state.set("language_set", True)
        with self._lock:
            ready = self._status.get("state") == "ready"
        if ready:
            self._set_status(label=tr("launch.ready"))
        self.bus.publish("i18n.language", {"language": language})
        relay = self.relay
        if relay is not None:
            try:
                relay.broadcast_language(language)
            except Exception as exc:  # pylint: disable=broad-except
                logger.debug("Langue non envoyée au Relay : %s", exc)
        return self.language_view()

    def _onboarding(self) -> bool:
        """Assistant de premier lancement (étape 3 du lanceur), dans la fenêtre.

        Si should_run() le demande, le lancement attend la fin de l'assistant :
        « Démarrer My_AI » après l'installation, ou « Passer ». Sans fenêtre
        (--headless), personne ne peut y répondre : l'étape est passée, sans
        marquer l'assistant comme fait. Renvoie False si l'appli se ferme
        pendant l'assistant.
        """
        try:
            from interfaces.onboarding import should_run  # pylint: disable=import-outside-toplevel
            needed = should_run()
        except Exception as exc:  # pylint: disable=broad-except
            print(f"⚠️ Assistant d'onboarding ignoré : {exc}")
            return True
        if not needed:
            return True
        if self.headless:
            print("🧭 Premier lancement détecté — sans fenêtre, l'assistant de configuration "
                  "est passé")
            return True
        print("🧭 Premier lancement détecté — assistant de configuration…")
        self._set_status(state="onboarding", label=tr("launch.firstSetup"))
        if not self.first_launch.wait(lambda: self._closing):
            return False
        self._set_status(state="starting")
        return True

    def _start_engine(self) -> None:
        """Moteur et service de chat (BaseGUI.__init__ puis initialize_ai_async)."""
        # pylint: disable=import-outside-toplevel
        from core.ai_engine import AIEngine
        from core.config import Config
        from relay.relay_bridge import RelayBridge
        from utils.file_processor import FileProcessor

        self.config = Config()
        self.engine = AIEngine(self.config)
        # Vérification légère, sans génération (initialize_ai_async de Tk)
        try:
            self.engine.initialize_llm()
            ollama_ok = self.engine.is_ollama_active()
            if not ollama_ok:
                self._set_status(ollama=False)
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Vérification du moteur : %s", exc)

        self.chat = ChatService(
            self.engine,
            self.bus.publish,
            config=self.config,
            file_processor=FileProcessor(),
            ui_connected=lambda: self.bus.subscriber_count > 0,
            on_session_change=lambda session_id: self.state.set("current_session", session_id),
            on_images_sent=self._remember_chat_images,
            on_document_stored=self._keep_chat_document,
        )
        self.chat.start()
        # Chat mobile : traité ici, fenêtre ouverte ou non
        self.chat.attach_bridge(RelayBridge())
        self._watch_mcp()
        # Skills changés par le chat ou la conversation Code : publiés dès le lancement
        _ = self.skills

    def _watch_mcp(self) -> None:
        """État des serveurs MCP publié à chaque changement (événement mcp.status,
        menu MCP), et prompt du chat relu d'avance quand les outils proposés au
        modèle changent : un serveur qui se connecte après le lancement ajoute ses
        outils au début du prompt, que le premier message relirait sinon en entier."""
        manager = getattr(self.engine, "mcp_manager", None)
        if manager is None or not hasattr(manager, "servers_status"):
            return
        offered: Dict[str, Any] = {"names": None}

        def changed() -> None:
            self.bus.publish("mcp.status", {"servers": manager.servers_status()})
            names = [tool["function"]["name"] for tool in manager.get_ollama_tools()]
            previous, offered["names"] = offered["names"], names
            if previous is not None and names != previous and self.chat is not None:
                self.chat.prime_prompt()

        manager.on_change = changed
        changed()

    def _start_services(self) -> None:
        """Relay (relay.auto_start) puis scheduler, comme _init_relay et _init_scheduler."""
        # Page Code : suit la conversation de l'extension VS Code dès le lancement
        _ = self.code
        relay_cfg = self.config.get_section("relay") or {}
        if relay_cfg.get("auto_start", False):
            self.start_relay()

        sched_cfg = self.config.get_section("scheduler") or {}
        if sched_cfg.get("enabled", True):
            try:
                from core.scheduler import get_scheduler  # pylint: disable=import-outside-toplevel
                self.scheduler = get_scheduler()
                # Exécuteur partagé, vu à travers la page Agents : chaque tâche y
                # devient un fil (D37)
                self.scheduler.set_executor(self.agents.executor_tap())
                self.scheduler.add_listener(self._on_scheduled_result)
                self.scheduler.start()
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Scheduler non démarré : %s", exc)

    def _restore_session(self) -> None:
        """Rouvre la session du dernier lancement (D2), historique du modèle compris."""
        session_id = self.state.get("current_session")
        if not session_id or self.chat is None:
            return
        try:
            self.chat.load_session(session_id, reason="restored")
        except ChatError as exc:
            logger.info("Session %s non rouverte : %s", session_id, exc)
            self.state.set("current_session", None)

    def preload_voice(self) -> None:
        """Modules du micro chargés en arrière-plan, à la fin du lancement."""
        threading.Thread(target=self.voice.preload_input, name="voice-preload",
                         daemon=True).start()

    @property
    def model_jobs(self) -> ModelJobs:
        """Téléchargement et création de modèles (Réglages, assistant)."""
        with self._services_lock:
            if self._model_jobs is None:
                self._model_jobs = ModelJobs(self.ollama_setup, self.bus.publish)
            return self._model_jobs

    @property
    def first_launch(self) -> FirstLaunch:
        """Assistant de premier lancement."""
        with self._services_lock:
            if self._first_launch is None:
                self._first_launch = FirstLaunch(self.ollama_setup, self.model_jobs)
            return self._first_launch

    @property
    def settings(self) -> SettingsService:
        """Réglages du panneau."""
        with self._services_lock:
            if self._settings is None:
                self._settings = SettingsService(self.ollama_setup, lambda: self.engine)
            return self._settings

    @property
    def memory(self) -> MemoryService:
        """Mémoire du panneau (faits, documents, conversations)."""
        with self._services_lock:
            if self._memory is None:
                self._memory = MemoryService(lambda: self.engine, lambda: self.chat,
                                             publish=self.bus.publish)
            return self._memory

    def _keep_chat_document(self, path: str, name: str) -> None:
        """Document joint au chat, rangé en mémoire : la copie de son fichier, pour
        l'aperçu de l'onglet Documents (comme un document ajouté à la main)."""
        self.memory.keep_chat_document(path, name)

    def _remember_chat_images(self, paths: List[str]) -> None:
        """Images envoyées dans le chat : rangées dans l'onglet Documents, comme
        les documents joints (décrites une fois la réponse finie)."""
        self.memory.remember_chat_images(paths)

    @property
    def prompts(self) -> PromptsService:
        """Bibliothèque de prompts du panneau."""
        with self._services_lock:
            if self._prompts is None:
                self._prompts = PromptsService(lambda: self.engine)
            return self._prompts

    @property
    def skills(self) -> SkillsService:
        """Skills du panneau ; chaque changement (panneau, chat, conversation Code,
        import) est publié à la fenêtre (skills.changed)."""
        with self._services_lock:
            if self._skills is None:
                self._skills = SkillsService()
                library = self._skills.library()
                library.add_listener(self._skills_changed)
                try:
                    self._skill_tools = skill_tools.tool_state(library)
                except Exception:  # pylint: disable=broad-except
                    self._skill_tools = None
            return self._skills

    def _skills_changed(self, action: str, skill: Dict[str, Any]) -> None:
        """Un skill a changé : le panneau ouvert se relit. Le premier skill créé, ou
        le dernier supprimé, et le premier skill activé avec un script, ou le dernier,
        changent les outils offerts au modèle du chat : son prompt est relu d'avance
        (AIEngine.prime_chat_prompt)."""
        self.bus.publish("skills.changed", {"action": action, "skill": skill})
        try:
            state = skill_tools.tool_state(self.skills.library())
        except Exception:  # pylint: disable=broad-except
            return
        previous, self._skill_tools = self._skill_tools, state
        if previous is not None and previous != state and self.chat is not None:
            self.chat.prime_prompt()

    def notify(self, level: str, message: str) -> None:
        """Notification brève dans la fenêtre (show_notification de Tk)."""
        self.bus.publish("notification", {"level": level, "message": message})

    @property
    def voice(self):
        """Saisie et lecture vocales de la fenêtre (créées au premier usage)."""
        with self._lock:
            if self._voice is None:
                from interfaces.desktop.voice import VoiceService  # pylint: disable=import-outside-toplevel
                self._voice = VoiceService(self.bus.publish, autoread=_config_flag("ui.tts_autoread"),
                                           save_autoread=_save_autoread)
            return self._voice

    @property
    def agent_service(self):
        """Exécuteur d'agents partagé : page Agents, Relay et scheduler."""
        with self._lock:
            if self._agent_service is None:
                from relay.agent_relay import AgentRelayService  # pylint: disable=import-outside-toplevel
                self._agent_service = AgentRelayService()
            return self._agent_service

    @property
    def agents(self) -> AgentsService:
        """Page Agents : agents, fils d'exécution, workflows (sur l'exécuteur partagé)."""
        # Lambdas voulues : le moniteur n'est créé qu'à la fin du premier agent
        # pylint: disable=unnecessary-lambda
        with self._services_lock:
            if self._agents is None:
                self._agents = AgentsService(
                    lambda: self.agent_service, self.bus.publish,
                    notify=self.notify,
                    last_seq=lambda: self.bus.last_seq,
                    window_focused=lambda: self.window_focused,
                    os_notify=_notify_desktop,
                    on_inference=lambda ms, tps: self.resources.update_inference(ms, tps),
                    find_scheduled=self._find_scheduled_task)
            return self._agents

    @property
    def resources(self) -> ResourcesService:
        """Moniteur de ressources de la page Agents (démarré à sa première ouverture)."""
        with self._services_lock:
            if self._resources is None:
                self._resources = ResourcesService(self.bus.publish,
                                                   lambda: self.bus.subscriber_count > 0)
            return self._resources

    @property
    def schedule(self) -> ScheduleService:
        """Tâches planifiées de la page Agents, sur le scheduler de l'appli."""
        # Lambda voulue : l'exécuteur n'est créé qu'à la lecture de la liste
        # pylint: disable=unnecessary-lambda
        with self._services_lock:
            if self._schedule is None:
                self._schedule = ScheduleService(
                    self._scheduler_service, self.bus.publish,
                    agents=lambda: self.agent_service.list_agents(),
                    notify=self.notify,
                    background_interval=lambda: _config_flag(
                        "scheduler.background_interval_minutes", 1))
            return self._schedule

    @property
    def code(self) -> CodeService:
        """Page Code : la conversation de l'extension VS Code (relay/code_hub.py)."""
        with self._services_lock:
            if self._code is None:
                from relay.code_hub import get_code_hub  # pylint: disable=import-outside-toplevel
                self._code = CodeService(get_code_hub(), self.bus.publish,
                                         lambda: self.bus.last_seq)
            return self._code

    def _scheduler_service(self):
        """Scheduler de l'appli ; sans sa boucle (scheduler.enabled = false), le même singleton."""
        if self.scheduler is not None:
            return self.scheduler
        from core.scheduler import get_scheduler  # pylint: disable=import-outside-toplevel
        return get_scheduler()

    def _find_scheduled_task(self, task: str, nodes, debate) -> Optional[Dict[str, Any]]:
        """Tâche planifiée qu'exécute le scheduler (même texte, mêmes nœuds ou même débat)."""
        if self.scheduler is None:
            return None
        for item in self.scheduler.list_tasks():
            if (item.get("task") or "") != (task or ""):
                continue
            if debate is not None:
                planned = item.get("debate") or {}
                if (item.get("kind") == "debate"
                        and planned.get("agent_a") == debate.get("agent_a")
                        and planned.get("agent_b") == debate.get("agent_b")):
                    return item
            elif item.get("kind") != "debate" and (item.get("nodes") or []) == list(nodes or []):
                return item
        return None

    def agent_attachments(self) -> set:
        """Pièces jointes de la zone de tâche des agents (vignettes), sans créer le service."""
        return self._agents.known_paths() if self._agents is not None else set()

    def code_attachments(self) -> set:
        """Pièces jointes de la page Code (vignettes), sans créer le service."""
        return self._code.known_paths() if self._code is not None else set()

    def files_dropped(self, paths) -> None:
        """Fichiers déposés sur la fenêtre (fil de pywebview) : la page décide."""
        self.bus.publish("files.dropped", {"paths": [str(path) for path in paths]})

    def _on_scheduled_result(self, result: Dict[str, Any]) -> None:
        """Fin d'une tâche planifiée (fil du scheduler) : toast, fil et liste des tâches.

        Le toast montre le résumé en texte brut (D47), comme la notification du système.
        """
        self.bus.publish("scheduler.result", {
            "task_id": result.get("task_id"),
            "name": result.get("name") or "",
            "status": result.get("status") or "",
            "status_text": result.get("status_text") or "",
            "summary": plain_text(result.get("summary") or "", TOAST_SUMMARY_LIMIT),
            "output_file": result.get("output_file"),
            "finished_at": result.get("finished_at"),
            "os_toast_shown": bool(result.get("os_toast_shown")),
        })
        if self._agents is not None:
            self._agents.scheduled_result(result)
        # Dernier résultat et prochaine échéance de la tâche ont changé
        self.bus.publish("scheduler.changed", {})

    # ── Relay ───────────────────────────────────────────────────────────────

    def start_relay(self, tunnel: Optional[bool] = None) -> Dict[str, Any]:
        """Démarre le Relay (Ctrl+R), avec ses tunnels sauf `tunnel=False`."""
        from relay.relay_server import RelayServer  # pylint: disable=import-outside-toplevel

        with self._relay_lock:
            if self.relay is not None and self.relay.is_running():
                return self.relay_status()
            relay_cfg = self.config.get_section("relay") or {}
            if tunnel is None:
                tunnel = relay_cfg.get("tunnel", True)
            try:
                # Exécuteur partagé, vu à travers la page Agents : les exécutions du
                # téléphone y deviennent des fils (D37), protocole du Relay inchangé
                self.relay = RelayServer(ai_engine=self.engine, config=relay_cfg,
                                         agent_service=self.agents.executor_tap())
                self.relay.start(start_tunnel=bool(tunnel))
                print(f"📡 My_AI Relay démarré sur le port {relay_cfg.get('port', 8765)}")
            except Exception as exc:  # pylint: disable=broad-except
                logger.error("Relay non démarré : %s", exc)
                self.bus.publish("notification", {
                    "level": "error", "message": tr("relay.startFailed")})
        self._watch_relay_status()
        return self.relay_status()

    def _watch_relay_status(self) -> None:
        """État publié, puis relevé toutes les 2 s tant que le Relay tourne."""
        self._publish_relay_status()
        if self._relay_watch is None or not self._relay_watch.is_alive():
            self._relay_watch = threading.Thread(
                target=self._watch_relay, name="relay-status", daemon=True)
            self._relay_watch.start()

    def stop_relay(self) -> Dict[str, Any]:
        """Arrête le Relay et ses tunnels."""
        if self.relay is not None:
            try:
                self.relay.stop()
            except Exception as exc:  # pylint: disable=broad-except
                logger.warning("Arrêt du Relay : %s", exc)
        self._publish_relay_status()
        return self.relay_status()

    def relay_status(self) -> Dict[str, Any]:
        """État du Relay (événement relay.status)."""
        relay = self.relay
        if relay is None or not relay.is_running():
            return {"running": False, "port": None, "clients": 0, "tunnels": {},
                    "tunnel_states": {}, "url": None, "local_url": None,
                    "access_code": None, "access_failures": 0, "access_locked": False}
        try:
            tunnels = dict(relay.tunnel_urls)
            # Vérifiés depuis ce PC : seuls les joignables entrent dans le QR code
            states = dict(relay.tunnel_states)
        except Exception:  # pylint: disable=broad-except
            tunnels, states = {}, {}
        return {
            "running": True,
            "port": relay.port,
            "clients": relay.bridge.connected_clients,
            "tunnels": tunnels,
            "tunnel_states": states,
            "url": relay.relay_url,
            "local_url": relay.local_url,
            # Demandé par le téléphone et l'extension VS Code, en plus du lien
            "access_code": relay.access_code,
            "access_failures": relay.access_failures,
            "access_locked": relay.access_locked,
        }

    def _publish_relay_status(self) -> None:
        status = self.relay_status()
        if status != self._relay_snapshot:
            previous = self._relay_snapshot or {}
            self._relay_snapshot = status
            self.bus.publish("relay.status", status)
            self._warn_access_failures(previous, status)

    def _warn_access_failures(self, previous: Dict[str, Any], status: Dict[str, Any]) -> None:
        """Code d'accès erroné saisi : toast, panneau du Relay ouvert ou non.

        Seul qui a le lien du QR code peut essayer un code : si ce n'est pas
        l'utilisateur, le lien a fuité.
        """
        if status.get("access_failures", 0) <= previous.get("access_failures", 0):
            return
        if status.get("access_locked"):
            self.notify("error", tr("relay.accessLocked"))
        else:
            self.notify("warning", tr("relay.accessFailure"))

    def _watch_relay(self) -> None:
        """Tunnels et appareils connectés changent sans prévenir : relevés toutes les 2 s."""
        while not self._closing:
            self._publish_relay_status()
            if self.relay is None or not self.relay.is_running():
                return
            time.sleep(2)

    # ── Arrêt ───────────────────────────────────────────────────────────────

    def shutdown(self) -> None:
        """Arrêt propre : Relay et tunnels, scheduler et son verrou, agents, chat, serveur."""
        with self._lock:
            if self._closing:
                return
            self._closing = True
        # flush : le lanceur sort par os._exit, qui ne vide pas les tampons
        print("🛑 Fermeture de l'application...", flush=True)
        # Le Relay d'abord : ses tunnels (cloudflared, ssh) resteraient orphelins
        # et garderaient la console
        if self.relay is not None:
            try:
                print("🛑 Arrêt du Relay...", flush=True)
                self.relay.stop()
            except Exception as exc:  # pylint: disable=broad-except
                print(f"⚠️ Arrêt Relay à la fermeture: {exc}", flush=True)
        if self.scheduler is not None:
            try:
                self.scheduler.stop()
            except Exception:  # pylint: disable=broad-except
                pass
        if self._agents is not None:
            # Fil en cours arrêté, enregistré comme interrompu
            try:
                self._agents.shutdown()
            except Exception:  # pylint: disable=broad-except
                pass
        if self._resources is not None:
            self._resources.stop()
        if self._voice is not None:
            try:
                self._voice.shutdown()
            except Exception:  # pylint: disable=broad-except
                pass
        if self.chat is not None:
            self.chat.close()
        self.server.stop()
        self._closed.set()

    def wait(self) -> None:
        """Attend l'arrêt de l'appli (mode sans fenêtre)."""
        while not self._closed.wait(0.5):
            pass


def without_ollama_setup(launcher) -> SimpleNamespace:
    """Lanceur de « python main.py --mode gui » : la fenêtre seule.

    Les étapes de launch_unified.py, sans redémarrage d'Ollama ni placement du
    modèle : l'Ollama déjà lancé (application bureau, « ollama serve ») sert
    tel quel, comme le faisait main.py avec l'interface Tk.
    """
    # pylint: disable=protected-access
    return SimpleNamespace(
        prefetch_in_background=launcher.prefetch_in_background,
        _ensure_ollama_parallel=lambda: None,
        _ollama_is_running=launcher._ollama_is_running,
        _port_is_free=launcher._port_is_free,
        sync_custom_model=launcher.sync_custom_model,
        ensure_best_placement=lambda _restart, on_progress=None: None,
        _restart_ollama=launcher._restart_ollama,
        # Placement inconnu : l'Ollama en place n'a pas forcément ses variables
        placement_label=lambda: None,
    )


def run_headless(launcher, port: int = 0) -> None:
    """launch_unified.py --headless : le serveur et le moteur, sans fenêtre."""
    app = DesktopApp(launcher, headless=True, port=port)
    url = app.start()
    print(f"🖥️ Interface desktop (sans fenêtre) : {url}", flush=True)
    try:
        app.wait()
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()


def run_desktop(launcher, *, dev: bool = False, port: int = 0) -> None:
    """launch_unified.py : la fenêtre pywebview, ou le navigateur à défaut.

    La fenêtre s'ouvre tout de suite sur l'écran de chargement ; les étapes du
    lancement tournent dans leur fil. La fermer arrête l'appli proprement.
    """
    # pylint: disable=import-outside-toplevel
    from interfaces.desktop.window import open_window

    if dev and not port:
        port = DEV_BACKEND_PORT
    app = DesktopApp(launcher, dev=dev, port=port)
    url = app.start()
    vite = None
    dev_origins: tuple = ()
    if dev:
        from interfaces.desktop.devserver import ViteServer
        vite = ViteServer(backend_port=app.server.port)
        try:
            page = vite.start()
        except RuntimeError as exc:
            print(f"⚠️ {exc} — interface construite (frontend/dist) à la place", flush=True)
            vite = None
        else:
            url = f"{page}/#token={app.token}"
            dev_origins = (page,)
    try:
        if not open_window(app, url, dev_origins=dev_origins):
            import webbrowser
            print("🌐 Fenêtre indisponible (pywebview) : interface ouverte dans le navigateur. "
                  "Fermez cette console ou faites Ctrl+C pour quitter.", flush=True)
            webbrowser.open(url)
            # Sans console (épingle de la barre des tâches), rien d'autre ne
            # permettrait de quitter l'appli : un message à refermer
            if not no_console.wait_for_dismiss(tr("launch.browserFallback")):
                app.wait()
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
        if vite is not None:
            vite.stop()
