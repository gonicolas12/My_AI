"""
Module de gestion des LLM locaux avec priorité à Ollama.
Support de l'historique de conversation pour un contexte persistant.
"""

import http.client
import json
import re
import select
import threading as _threading
import time as _time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import requests

from core.modelfile import with_modelfile, with_today

# [OPTIM] Retry résilient sur les appels réseau Ollama
try:
    from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
    TENACITY_AVAILABLE = True
except ImportError:
    TENACITY_AVAILABLE = False


def _resilient_post(url, **kwargs):
    """requests.post avec retry automatique via tenacity (si disponible)."""
    timeout = kwargs.pop("timeout", 1200)
    return requests.post(url, timeout=timeout, **kwargs)


if TENACITY_AVAILABLE:
    _resilient_post = retry(
        wait=wait_exponential(multiplier=1, max=10),
        stop=stop_after_attempt(3),
        retry=retry_if_exception_type((requests.exceptions.Timeout, requests.exceptions.ConnectionError)),
        reraise=True,
    )(_resilient_post)


# ── Modèle par défaut (lu depuis config.yaml → llm.local.default_model) ────────────
try:
    from core.config import get_default_model as _cfg_default_model
    _DEFAULT_LLM_MODEL: str = str(_cfg_default_model())
except Exception:
    _DEFAULT_LLM_MODEL: str = "qwen3.5:4b"


class LocalLLM:
    """
    Gestionnaire intelligent de LLM Local avec mémoire de conversation.
    Tente d'utiliser Ollama en priorité, sinon gère le fallback.
    """

    # Set partagé entre toutes les instances : évite de relancer un warmup
    # si le modèle a déjà été préchauffé au cours de cette session.
    _warmed_up_models: set = set()
    # Fil du préchauffage de chaque modèle (wait_for_warmup)
    _warmup_threads: Dict[str, Any] = {}
    # Jeton des lectures d'avance (prime_prompt avec ``advance``) : il change
    # dès qu'un tour commence (stop_advance_reads), et elles s'arrêtent
    _advance_lock = _threading.Lock()
    _advance_token = 0
    # Intervalle auquel une lecture d'avance regarde si un tour a commencé (s)
    _ADVANCE_POLL = 0.2

    # Part de la fenêtre de contexte que l'historique peut occuper avant le
    # résumé glissant : l'autre moitié reste au prompt système, aux outils,
    # aux documents et à la réponse
    _SUMMARY_CONTEXT_SHARE = 0.5

    # Modèles vision par ordre de préférence, quand le modèle de chat ne voit
    # pas les images. Sans « : », toutes les étiquettes du modèle conviennent
    _VISION_MODELS = (
        "qwen3.5:4b", "qwen3.5", "minicpm-v", "llama3.2-vision", "llava", "bakllava", "moondream",
    )

    # Fin du dernier flux de réponse lu : eval_count et eval_duration (ns)
    # renvoyés par Ollama, et le moment du relevé (time.perf_counter). Lecture
    # seule pour le service de chat (tokens/s des réponses sans outils, comme
    # ChatOrchestrator.last_stream_stats) : les requêtes n'en dépendent pas.
    last_stream_stats: Optional[Dict[str, Any]] = None
    # Modèles sans réflexion : leur amorce (prime_prompt) part sans « think »
    _prime_think: Dict[str, bool] = {}
    # Contexte du tour resté dans le prompt, devant la question qui l'a reçu
    # (history_for_prompt) : {"index", "question", "text"}
    _kept_context: Optional[Dict[str, Any]] = None
    # Contexte envoyé avec la question en cours, pas encore dans l'historique :
    # (question, texte)
    _pending_context: Optional[Tuple[str, str]] = None
    # Questions après lesquelles un contexte inchangé est renvoyé en fin de prompt
    CONTEXT_KEPT_TURNS = 4

    def __init__(
        self,
        model="my_ai",
        # 127.0.0.1 et non localhost : cf. core.config.normalize_ollama_url
        ollama_url="http://127.0.0.1:11434/api/generate",
        timeout=None,
    ):
        # On essaie d'abord le modèle personnalisé 'my_ai', sinon fallback sur 'qwen3.5:4b'
        self.model = model
        self.ollama_url = ollama_url
        self.chat_url = ollama_url.replace("/api/generate", "/api/chat")

        # 🔧 Paramètres de génération lus depuis config.yaml (llm.local.*),
        # réglables via le Panneau Réglages. Source unique partagée avec
        # ChatOrchestrator (qui lit ces attributs sur l'instance LocalLLM).
        _temp, _ctx, _to = 0.7, 32768, 1200
        try:
            from core.config import get_config
            _cfg = get_config()
            _temp = float(_cfg.get("llm.local.temperature", 0.7))
            _ctx = int(_cfg.get("llm.local.num_ctx", 32768))
            _to = int(_cfg.get("llm.local.timeout", 1200))
        except Exception:
            pass
        self.gen_temperature = _temp
        # Fenêtre de contexte de TOUS les appels au modèle (réponse,
        # planification, synthèse, résumés, préchauffage, mode VS Code) : Ollama
        # recharge le modèle (≈ 3,5 s sur GPU) dès qu'une requête demande un
        # autre num_ctx, et perd la conversation déjà lue
        self.gen_num_ctx = _ctx
        # Timeout : argument explicite prioritaire, sinon config (défaut 1200)
        self.timeout = timeout if timeout is not None else _to
        self.is_ollama_available = self._check_ollama_availability()

        # 🧠 Historique de conversation pour le contexte
        self.conversation_history: List[Dict[str, str]] = []
        self.max_history_length = 200  # Garder les 200 derniers échanges
        self._streamed_already = False  # Flag pour tracking du streaming vision

        # 📝 Résumé glissant : résumé compressé des anciens messages, dès que
        # l'historique dépasse _summary_threshold_tokens
        self._conversation_summary: str = ""
        # Nombre maximal de messages récents conservés tels quels après résumé
        self._keep_recent_messages: int = 20

        if self.is_ollama_available:
            # Vérifier si le modèle personnalisé existe, sinon utiliser qwen3.5:4b
            if not self._check_model_exists(model):
                print(
                    f"⚠️ [LocalLLM] Modèle '{model}' non trouvé. Fallback sur '{_DEFAULT_LLM_MODEL}'."
                )
                self.model = _DEFAULT_LLM_MODEL

            print(
                f"✅ [LocalLLM] Ollama détecté et actif sur {self.ollama_url} (Modèle: {self.model})"
            )
            print(
                f"   ℹ️  Timeout configuré: {self.timeout}s (la première requête peut être lente)"
            )
            print(
                f"   🧠 Mémoire de conversation activée (max {self.max_history_length} échanges)"
            )

            # 🔥 Warmup : précharger le modèle en VRAM en arrière-plan
            # pour éviter la latence de cold-load sur la 1re requête utilisateur.
            # Skipper si ce modèle a déjà été préchauffé (ex: instances LocalLLM
            # créées à la volée par les agents pendant une requête utilisateur).
            if self.model not in LocalLLM._warmed_up_models:
                LocalLLM._warmed_up_models.add(self.model)
                warmup = _threading.Thread(target=self._warmup_model, daemon=True)
                LocalLLM._warmup_threads[self.model] = warmup
                warmup.start()
        else:
            print(
                "⚠️ [LocalLLM] Ollama non détecté. Le mode génératif avancé sera désactivé."
            )

    def _warmup_model(self):
        """Préchauffe le modèle en VRAM avec un appel minimal (1 token).

        Exécuté en thread au démarrage pour qu'Ollama ait déjà le modèle
        chargé quand l'utilisateur envoie son premier message.
        """
        try:
            data = {
                "model": self.model,
                "prompt": "hi",
                "stream": False,
                "keep_alive": "1h",
                # Même fenêtre que les vraies requêtes : sinon la première
                # recharge le modèle et le préchauffage ne sert à rien
                "options": {"num_predict": 1, "temperature": 0.0, "num_ctx": self.gen_num_ctx},
            }
            response = requests.post(self.ollama_url, json=data, timeout=60)
            if response.status_code != 200:
                # Ollama répond mais ne charge pas le modèle (installation
                # incomplète, mémoire insuffisante…) : le dire, sans bloquer
                try:
                    error = response.json().get("error")
                except (ValueError, AttributeError):
                    error = None
                print(
                    "⚠️ [LocalLLM] Warmup échoué (non bloquant) : "
                    f"{error or f'erreur HTTP {response.status_code}'}"
                )
                if error and "llama-server binary not found" in error:
                    print(
                        "   Installation d'Ollama incomplète (mise à jour interrompue ?) : "
                        "fermez My_AI et Ollama, puis réinstallez Ollama depuis ollama.com"
                    )
                return
            print(f"🔥 [LocalLLM] Warmup terminé — modèle '{self.model}' chargé")
        except Exception as exc:
            print(f"⚠️ [LocalLLM] Warmup échoué (non bloquant) : {exc}")

    def wait_for_warmup(self, timeout: float = 120.0) -> None:
        """Attend la fin du préchauffage du modèle, s'il est en cours : une lecture
        d'avance (AIEngine.prime_chat_prompt) ne part pas pendant son chargement."""
        warmup = self._warmup_threads.get(self.model)
        if warmup is not None and warmup is not _threading.current_thread():
            warmup.join(timeout)

    def _check_model_exists(self, model_name):
        """Vérifie si le modèle existe dans Ollama"""
        try:
            response = requests.get(
                self.ollama_url.replace("/api/generate", "/api/tags"), timeout=2
            )
            if response.status_code == 200:
                models = [m["name"] for m in response.json().get("models", [])]
                # Vérifie si le modèle est dans la liste (avec ou sans tag :latest)
                return any(model_name in m for m in models)
            return False
        except Exception:
            return False

    def switch_model(self, new_model: str) -> bool:
        """
        Change le modèle actif à chaud sans redémarrer l'application.

        Args:
            new_model: Nom du modèle Ollama à utiliser

        Returns:
            True si le changement a réussi, False sinon
        """
        if not self.is_ollama_available:
            print("⚠️ [LocalLLM] Ollama non disponible, impossible de changer de modèle")
            return False

        if not self._check_model_exists(new_model):
            print(f"⚠️ [LocalLLM] Modèle '{new_model}' non trouvé dans Ollama")
            return False

        old_model = self.model
        self.model = new_model
        print(f"🔄 [LocalLLM] Modèle changé : {old_model} → {new_model}")
        return True

    def list_available_models(self) -> list:
        """
        Liste tous les modèles disponibles dans Ollama.

        Returns:
            Liste des noms de modèles disponibles
        """
        if not self.is_ollama_available:
            return []
        try:
            response = requests.get(
                self.ollama_url.replace("/api/generate", "/api/tags"), timeout=5
            )
            if response.status_code == 200:
                return [m["name"] for m in response.json().get("models", [])]
            return []
        except Exception:
            return []

    def get_current_model(self) -> str:
        """Retourne le nom du modèle actuellement actif."""
        return self.model

    def _check_ollama_availability(self):
        """Vérifie si le serveur Ollama répond"""
        try:
            # On tente juste un ping rapide (GET sur la racine ou une API légère)
            response = requests.get(
                self.ollama_url.replace("/api/generate", ""), timeout=2
            )
            return response.status_code == 200
        except Exception:
            return False

    @staticmethod
    def _system_messages(system_prompt: Optional[str]) -> List[Dict]:
        """
        Message « system » placé en tête de requête.

        Sans prompt de l'appelant, le SYSTEM du Modelfile est envoyé
        explicitement (avec la date du jour). Ollama n'applique celui de my_ai
        qu'en l'absence de message « system », or le résumé glissant
        (_compress_old_history) en place un en tête d'historique : il aurait
        pris la place de l'identité.
        """
        content = system_prompt or with_modelfile()
        return [{"role": "system", "content": content}] if content else []

    @staticmethod
    def context_message(context: Optional[str]) -> List[Dict]:
        """
        Message « system » du contexte d'un tour, placé entre l'historique et
        la question : faits mémorisés, documents, consigne de langue. Il
        n'entre jamais dans l'historique. Dans le prompt système, il en
        changeait la fin d'un tour à l'autre (les faits sont rangés selon la
        question), et Ollama relisait tout l'historique qui suivait.

        Devant la question, pas derrière : elle reste la dernière chose que lit
        le modèle. Avec le contexte en dernier, my_ai répondait en texte au
        lieu d'appeler l'outil (outil attendu au premier tour : 51 fois sur
        110, contre 80 avec le contexte dans le prompt système ; 01/12/2026).
        """
        text = (context or "").strip()
        return [{"role": "system", "content": text}] if text else []

    def history_for_prompt(self, context: Optional[str]) -> Tuple[List[Dict], bool]:
        """
        Historique à envoyer avec le contexte d'un tour, et True si ce contexte
        s'y trouve déjà.

        Tant que le contexte ne change pas, il reste où il a été envoyé, juste
        devant la question de ce tour-là : le prompt ne fait que s'allonger, et
        Ollama n'en relit rien (le renvoyer à chaque tour lui faisait relire le
        bloc mémoire, environ 900 tokens, et demandait une amorce de plus).
        S'il change (langue, fait retenu ou oublié, document), l'historique est
        rendu seul : à l'appelant d'envoyer le nouveau contexte devant la
        question (prime_prompt, puis context_sent).

        Un contexte inchangé est tout de même renvoyé après CONTEXT_KEPT_TURNS
        questions : il ne s'éloigne pas de la question, et le point de
        sauvegarde de son amorce, qu'Ollama finit par effacer (32 par
        conversation), reste récent pour le jour où le contexte changera.
        """
        history = list(self.conversation_history)
        kept, text = self._kept_context, (context or "").strip()
        if not kept or not text or kept["text"] != text:
            return history, False
        index = kept["index"]
        if not (index < len(history) and history[index].get("role") == "user"
                and history[index].get("content") == kept["question"]):
            return history, False  # historique réécrit depuis (résumé, tour modifié)
        later = sum(1 for message in history[index + 1:] if message.get("role") == "user")
        if later >= self.CONTEXT_KEPT_TURNS:
            return history, False
        history.insert(index, {"role": "system", "content": text})
        return history, True

    def context_sent(self, question: str, context: str) -> None:
        """Le contexte part devant cette question : il gardera cette place dès qu'elle
        entrera dans l'historique (add_to_history)."""
        self._pending_context = (question, (context or "").strip())

    def prime_prompt(self, messages: List[Dict], tools: Optional[List[Dict]] = None,
                     advance: Optional[int] = None) -> bool:
        """
        Fait lire à Ollama le début du prompt d'un tour, jusqu'à la fin de
        l'historique, pour un seul token : ce qui précède le contexte du tour
        et la question.

        Avec un modèle hybride comme qwen3.5, Ollama ne reprend la lecture que
        depuis un point de sauvegarde, posé 4 tokens et un lot (512 ou 1 024
        tokens) avant la fin de chaque prompt lu, et il efface ceux qui suivent
        l'endroit où le prompt suivant diffère. Sans cet appel, les deux points
        du tour tombent dans le contexte ou la question, et le tour suivant, si
        son contexte change, n'en retrouve aucun : tout l'historique serait
        relu. Avec lui, un point reste à la fin de l'historique, et le vrai
        appel, comme le tour qui changera de contexte, ne lit que ce qui suit.

        Le prompt doit être celui du vrai appel, au contexte et à la question
        près : mêmes outils, mêmes messages. « think » dépend de sa fin, pour
        que le point « 4 tokens avant la fin » précède le contexte : sans,
        après une réponse (Ollama prolonge ce message, le prompt s'arrête à son
        dernier mot) ; avec, sinon (prompt système seul en début de
        conversation : la réflexion vide qui clôt le prompt repousserait le
        point au-delà). Mesuré le 01/12/2026 : 60 tokens relus par le vrai
        appel, contre 1 080 avec « think » après une réponse.

        ``advance`` : jeton d'une lecture d'avance (advance_token), faite avant
        tout message, au démarrage ou pour une nouvelle conversation
        (AIEngine.prime_chat_prompt). Elle est abandonnée dès qu'un tour
        commence ou que le modèle est demandé ailleurs (stop_advance_reads,
        _post) : la requête n'attend pas derrière elle et ne partage pas le
        modèle avec elle. Ollama garde ce qui est déjà lu, et la même
        lecture, refaite par le tour ou plus tard, reprend là.

        Returns:
            True si Ollama a lu le prompt.
        """
        if not self.is_ollama_available or not messages:
            return False
        think = self._prime_think.get(self.model, True) and (
            messages[-1].get("role") != "assistant")
        data = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": think,
            "keep_alive": "1h",
            # Même fenêtre que la réponse : une autre ferait recharger le modèle
            "options": {"temperature": self.gen_temperature, "num_ctx": self.gen_num_ctx,
                        "num_predict": 1, "num_keep": -1},
        }
        if tools:
            data["tools"] = tools
        try:
            status = self._post_prime(data, advance)
            if status == 400 and think:
                # Modèle sans réflexion : Ollama refuse « think »
                self._prime_think[self.model] = False
                data["think"] = False
                status = self._post_prime(data, advance)
            if status is None:
                return False  # lecture d'avance abandonnée : un tour a commencé
            if status != 200:
                print(f"⚠️ [LocalLLM] Amorce du prompt : HTTP {status}")
                return False
            return True
        except Exception as exc:
            print(f"⚠️ [LocalLLM] Amorce du prompt : {exc}")
            return False

    def _post_prime(self, data: Dict[str, Any], advance: Optional[int]) -> Optional[int]:
        """
        Envoie une amorce à Ollama et rend le code HTTP de sa réponse ; None
        pour une lecture d'avance abandonnée.

        Une lecture d'avance regarde, en attendant la réponse, si un tour a
        commencé (stop_advance_reads), et ferme alors sa connexion : Ollama
        annule la lecture au lot de tokens suivant. Elle le fait elle-même :
        sous Windows, fermer la connexion depuis le fil du tour ne réveille
        pas toujours une lecture en attente. Mesuré le 01/12/2026 (my_ai, une
        seule requête à la fois) : connexion fermée après 5 s, 2 560 tokens
        lus sur 4 802 ; une autre requête est servie aussitôt, et la même
        lecture, relancée, reprend ces 2 560 tokens.
        """
        if advance is None:
            return self._post(self.chat_url, json=data, timeout=self.timeout).status_code
        if LocalLLM._advance_token != advance:
            return None
        url = urlsplit(self.chat_url)
        connection_type = (http.client.HTTPSConnection if url.scheme == "https"
                           else http.client.HTTPConnection)
        connection = connection_type(url.hostname, url.port, timeout=self.timeout)
        try:
            connection.request("POST", url.path, body=json.dumps(data).encode("utf-8"),
                               headers={"Content-Type": "application/json"})
            deadline = _time.monotonic() + self.timeout
            while not select.select([connection.sock], [], [], self._ADVANCE_POLL)[0]:
                if LocalLLM._advance_token != advance:
                    return None
                if _time.monotonic() > deadline:
                    raise TimeoutError(f"pas de réponse d'Ollama en {self.timeout} s")
            response = connection.getresponse()
            response.read()
            return response.status
        finally:
            connection.close()

    def _post(self, url: str, **kwargs):
        """
        Requête à Ollama pour une réponse attendue : chat, agent, image,
        résumé, amorce d'un tour. Les lectures d'avance s'arrêtent d'abord
        (stop_advance_reads) : elle n'attend pas derrière l'une d'elles et ne
        partage pas le modèle avec elle. Toute requête de LocalLLM passe par
        ici, sauf le préchauffage et les lectures d'avance elles-mêmes ; les
        agents ont chacun leur instance, et le jeton est commun à toutes.
        """
        self.stop_advance_reads()
        return _resilient_post(url, **kwargs)

    @classmethod
    def advance_token(cls) -> int:
        """Jeton des lectures d'avance (prime_prompt) : il ne vaut plus dès qu'un tour
        commence, et celles qui le portent ne partent plus."""
        with cls._advance_lock:
            return cls._advance_token

    @classmethod
    def stop_advance_reads(cls) -> None:
        """Le modèle est demandé ailleurs (tour de chat, agent, conversation Code) : la
        lecture d'avance en cours s'arrête (_post_prime), et celles qui devaient la
        suivre ne partent pas."""
        with cls._advance_lock:
            cls._advance_token += 1

    def generate(self, prompt, system_prompt=None, save_history=True, use_history=True,
                 stop=None):
        """
        Génère une réponse avec contexte de conversation.
        Utilise l'API /api/chat pour maintenir l'historique.
        Retourne None si Ollama n'est pas disponible (pour déclencher le fallback).
        ``stop`` : séquences où Ollama arrête la réponse (exclues du texte).
        """
        if not self.is_ollama_available:
            return None

        # Construire les messages avec historique, derrière le prompt système
        messages = self._system_messages(system_prompt)

        # Ajouter l'historique de conversation
        if use_history:
            messages.extend(self.conversation_history)

        # Ajouter le message actuel de l'utilisateur
        messages.append({"role": "user", "content": prompt})

        data = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "keep_alive": "1h",  # [OPTIM] Persistance modèle en VRAM
            "options": {
                "temperature": self.gen_temperature,
                "num_ctx": self.gen_num_ctx,
                "num_predict": 8192,
                "num_keep": -1,  # [OPTIM] Préserver system prompt lors de troncature contexte
            },
        }
        if stop:
            data["options"]["stop"] = list(stop)

        try:
            print(
                f"⏳ [LocalLLM] Génération avec contexte ({len(self.conversation_history) if use_history else 0} messages précédents)..."
            )
            response = self._post(self.chat_url, json=data, timeout=self.timeout)
            if response.status_code == 200:
                result = response.json()
                assistant_response = result.get("message", {}).get("content", "")

                if assistant_response and save_history:
                    # Sauvegarder dans l'historique
                    self.add_to_history("user", prompt)
                    self.add_to_history("assistant", assistant_response)
                    print("✅ [LocalLLM] Réponse générée et ajoutée à l'historique")

                return assistant_response
            else:
                print(f"⚠️ [LocalLLM] Erreur API Ollama: {response.status_code}")
                return None
        except requests.exceptions.Timeout:
            print(
                f"⚠️ [LocalLLM] Timeout après {self.timeout}s - Le modèle est trop lent."
            )
            print(
                "   💡 Conseil: Essayez un modèle plus léger ou augmentez le timeout."
            )
            return None
        except Exception as e:
            print(f"⚠️ [LocalLLM] Exception durant la génération: {e}")
            return None

    def generate_stream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        on_token: Optional[Callable] = None,
        is_interrupted_callback: Optional[Callable] = None,
        on_thinking_token: Optional[Callable] = None,
        on_thinking_complete: Optional[Callable] = None,
        stop: Optional[List[str]] = None,
        images: Optional[List[str]] = None,
        history_prompt: Optional[str] = None,
        context: Optional[str] = None,
    ) -> str:
        """
        Génère une réponse en streaming réel depuis Ollama.
        Appelle on_token(chunk) pour chaque token de réponse.
        ``context`` : contexte du tour (faits mémorisés, documents, consigne de
        langue), envoyé en message « system » devant la question et jamais
        gardé dans l'historique (context_message) ; le prompt est d'abord lu
        jusqu'à lui (prime_prompt). Inchangé depuis le tour qui l'a envoyé, il
        reste à la place qu'il y avait (history_for_prompt).
        ``stop`` : séquences où Ollama arrête la réponse ; ni elles ni leur
        début ne sont streamés. Ollama les cherche aussi dans la réflexion
        native : avec on_thinking_token, une réflexion qui en contient une
        s'arrête là, sans réponse (cf. _cut_at_stop dans chat_orchestrator).
        ``images`` : images en base64 jointes au message, pour un modèle qui
        les voit (qwen3.5). ``history_prompt`` : texte gardé dans l'historique
        à la place de ``prompt`` (« [Image jointe] … », sans l'image).

        Si on_thinking_token est fourni, active le thinking natif Qwen3.5 :
          - "think": True dans la requête → Ollama streame les tokens de
            raisonnement dans message.thinking et la réponse dans message.content
          - Les tokens de raisonnement sont routés vers on_thinking_token
          - on_thinking_complete est appelé automatiquement dès le premier
            token de réponse (transition thinking → réponse)
          - Les tokens de réponse sont routés vers on_token comme d'habitude
        Retourne la réponse complète.
        """
        if not self.is_ollama_available:
            return ""

        messages: List[Dict] = self._system_messages(system_prompt)
        history, context_kept = self.history_for_prompt(context)
        messages.extend(history)
        turn_context = self.context_message(context)
        if turn_context and not context_kept:
            self.prime_prompt(messages)
            messages.extend(turn_context)
            self.context_sent(history_prompt or prompt, context)
        user_message: Dict[str, Any] = {"role": "user", "content": prompt}
        if images:
            user_message["images"] = images
        messages.append(user_message)

        # Activer le thinking natif Qwen3.5 uniquement quand le widget est disponible
        native_thinking = on_thinking_token is not None
        data = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": native_thinking,
            "keep_alive": "1h",  # [OPTIM] Persistance modèle en VRAM
            "options": {"temperature": self.gen_temperature, "num_ctx": self.gen_num_ctx, "num_predict": 8192, "num_keep": -1},  # [OPTIM] num_keep: préserver system prompt
        }
        if stop:
            data["options"]["stop"] = list(stop)

        full_response = ""
        _thinking_complete_fired = False  # Garantit un seul appel au callback

        # 📊 Mesure TTFT (Time To First Token) pour diagnostiquer la latence
        _ttft_start = _time.time()
        _ttft_logged = False

        try:
            with self._post(
                self.chat_url, json=data, timeout=self.timeout, stream=True
            ) as resp:
                if resp.status_code != 200:
                    print(f"⚠️ [LocalLLM] generate_stream HTTP {resp.status_code}")
                    return ""
                for raw_line in resp.iter_lines():
                    if is_interrupted_callback and is_interrupted_callback():
                        break
                    if not raw_line:
                        continue
                    try:
                        chunk = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue
                    msg = chunk.get("message", {})
                    # Thinking natif : Ollama renvoie les tokens de raisonnement
                    # dans message.thinking (champ séparé de message.content)
                    thinking_tok = msg.get("thinking", "")
                    if thinking_tok and on_thinking_token:
                        if not _ttft_logged:
                            _ttft_logged = True
                            print(f"⏱️  [TTFT] generate_stream : {_time.time() - _ttft_start:.2f}s avant 1er token (thinking)")
                        if on_thinking_token(thinking_tok) is False:
                            break
                    # Réponse finale : au premier content token, signaler la fin
                    # du thinking pour que le widget passe à « Raisonnement ✓ »
                    token = msg.get("content", "")
                    if token:
                        if not _ttft_logged:
                            _ttft_logged = True
                            print(f"⏱️  [TTFT] generate_stream : {_time.time() - _ttft_start:.2f}s avant 1er token")
                        if not _thinking_complete_fired and on_thinking_complete:
                            _thinking_complete_fired = True
                            on_thinking_complete()
                        full_response += token
                        if on_token:
                            result = on_token(token)
                            if result is False:
                                break
                    if chunk.get("done"):
                        self._record_stream_stats(chunk)
                        break
        except Exception as exc:
            print(f"⚠️ [LocalLLM] generate_stream exception: {exc}")

        if full_response:
            self.add_to_history("user", history_prompt or prompt)
            self.add_to_history("assistant", full_response)
        return full_response

    def _record_stream_stats(self, chunk: Dict[str, Any]) -> None:
        """Garde les statistiques du dernier fragment (done) d'un flux."""
        self.last_stream_stats = {
            "eval_count": chunk.get("eval_count"),
            "eval_duration": chunk.get("eval_duration"),
            "at": _time.perf_counter(),
        }

    def generate_thinking_stream(
        self,
        original_prompt: str,
        on_thinking_token=None,
        is_interrupted_callback=None,
    ) -> str:
        """
        Passe 1 du mode Thinking : génère un raisonnement interne étape par étape.
        NE s'ajoute PAS à l'historique de conversation.
        Utilise stream:True pour un affichage temps-réel dans le GUI.
        """
        if not self.is_ollama_available:
            return ""

        thinking_prompt = (
            "Réfléchis étape par étape à cette question AVANT de répondre. "
            "Explore les angles, identifie les points clés et difficultés potentielles. "
            "Ne donne PAS encore la réponse finale — seulement ta réflexion interne.\n\n"
            f"Question : {original_prompt}\n\nRéflexion :"
        )
        messages = [
            {
                "role": "system",
                # Avec la date : un document daté d'avant aujourd'hui n'y paraît plus « futur »
                "content": with_today(
                    "Tu es un assistant qui réfléchit méthodiquement avant de répondre."),
            },
            {"role": "user", "content": thinking_prompt},
        ]
        data = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "keep_alive": "1h",  # [OPTIM] Persistance modèle en VRAM
            "options": {"temperature": 0.7, "num_ctx": self.gen_num_ctx, "num_keep": -1},  # [OPTIM] num_keep: préserver system prompt
        }

        print(f"🧠 [THINKING STREAM] Démarrage — modèle: {self.model} | chat_url: {self.chat_url}")
        thinking_text = ""
        _token_count = 0
        try:
            with self._post(
                self.chat_url, json=data, timeout=120, stream=True
            ) as resp:
                if resp.status_code != 200:
                    print(f"⚠️ [THINKING STREAM] HTTP {resp.status_code}: {resp.text[:200]}")
                    return ""
                for raw_line in resp.iter_lines():
                    if is_interrupted_callback and is_interrupted_callback():
                        break
                    if not raw_line:
                        continue
                    try:
                        chunk = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue
                    token = chunk.get("message", {}).get("content", "")
                    if token:
                        thinking_text += token
                        _token_count += 1
                        if _token_count == 1:
                            print(f"🧠 [THINKING STREAM] Premier token reçu: {repr(token[:30])}")
                        if on_thinking_token:
                            if on_thinking_token(token) is False:
                                print("🧠 [THINKING STREAM] Interrompu par callback")
                                break
                    if chunk.get("done"):
                        break
        except Exception as exc:
            print(f"⚠️ [THINKING STREAM] Exception: {exc}")
        print(f"🧠 [THINKING STREAM] Terminé — {_token_count} tokens, {len(thinking_text)} chars")

        # ⚠️ PAS d'ajout à l'historique (raisonnement interne uniquement)
        return thinking_text

    def generate_with_tools(
        self,
        prompt: str,
        tools: List[Dict],
        tool_executor: Callable,
        system_prompt: Optional[str] = None,
        on_token: Optional[Callable] = None,
        max_tool_iterations: int = 10,
    ) -> Dict:
        """
        Boucle agentique : Ollama choisit et appelle des outils, puis génère
        la réponse finale après avoir reçu tous les résultats.

        Flux :
          1. Envoi message + liste d'outils → Ollama
          2. Si Ollama retourne des tool_calls → exécution via tool_executor
          3. Résultats ajoutés en messages "tool" → retour étape 1
          4. Quand Ollama retourne une réponse texte → fin

        Args:
            prompt:             Message utilisateur
            tools:              Liste d'outils au format Ollama
            tool_executor:      Callable(tool_name: str, arguments: dict) → str
                                (peut être MCPManager.execute_tool_sync)
            system_prompt:      Prompt système optionnel
            on_token:           Callback de streaming pour la réponse finale
            max_tool_iterations: Garde-fou contre les boucles infinies

        Returns:
            Dict {
                "response":    str  — réponse finale de l'IA
                "tool_calls":  list — journal des appels effectués
                "success":     bool
            }
        """
        if not self.is_ollama_available:
            return {"response": None, "tool_calls": [], "success": False}

        # Construction du contexte initial
        messages: List[Dict] = self._system_messages(system_prompt)
        messages.extend(self.conversation_history)
        messages.append({"role": "user", "content": prompt})

        tool_calls_log: List[Dict] = []

        for _ in range(max_tool_iterations):
            # ----------------------------------------------------------------
            # Appel Ollama avec la liste d'outils
            # ----------------------------------------------------------------
            data = {
                "model": self.model,
                "messages": messages,
                "tools": tools,
                "stream": False,
                "think": False,
                "keep_alive": "1h",  # [OPTIM] Persistance modèle en VRAM
                "options": {
                    "temperature": self.gen_temperature,
                    "num_ctx": self.gen_num_ctx,
                    "num_predict": 4096,
                    "num_keep": -1,  # [OPTIM] Préserver system prompt lors de troncature contexte
                },
            }

            try:
                response = self._post(
                    self.chat_url, json=data, timeout=self.timeout
                )
                if response.status_code != 200:
                    print(
                        f"⚠️ [LocalLLM] Erreur tool-calling: {response.status_code}"
                    )
                    break

                result = response.json()
                message = result.get("message", {})

            except Exception as exc:
                print(f"⚠️ [LocalLLM] Exception tool-calling: {exc}")
                break

            # ----------------------------------------------------------------
            # Pas de tool calls → réponse finale
            # ----------------------------------------------------------------
            if not message.get("tool_calls"):
                final_text = message.get("content", "")
                if final_text:
                    # Streaming simulé si callback fourni
                    if on_token:
                        on_token(final_text)
                    self.add_to_history("user", prompt)
                    self.add_to_history("assistant", final_text)
                    print(
                        f"✅ [LocalLLM] Réponse agentique ({len(tool_calls_log)} "
                        f"appels d'outils effectués)"
                    )
                return {
                    "response": final_text,
                    "tool_calls": tool_calls_log,
                    "success": bool(final_text),
                }

            # ----------------------------------------------------------------
            # Tool calls → exécution + réinjection dans le contexte
            # ----------------------------------------------------------------
            # Ajouter la réponse partielle de l'assistant au contexte
            messages.append(message)

            for tool_call in message.get("tool_calls", []):
                func = tool_call.get("function", {})
                tool_name = func.get("name", "")
                arguments = func.get("arguments", {})

                # Nettoyage des arguments si le modèle a halluciné le schéma
                cleaned_args = {}
                for k, v in arguments.items():
                    if isinstance(v, dict) and "type" in v and "description" in v:
                        if "description" in v and v["description"] != "La requête de recherche":
                            cleaned_args[k] = v["description"]
                        else:
                            continue
                    else:
                        cleaned_args[k] = v
                arguments = cleaned_args

                print(
                    f"🔧 [LocalLLM] Tool call: {tool_name}({json.dumps(arguments)[:80]})"
                )

                # Exécution de l'outil
                try:
                    tool_result = tool_executor(tool_name, arguments)
                except Exception as exc:
                    tool_result = f"[Erreur lors de l'exécution de {tool_name}]: {exc}"

                tool_calls_log.append({
                    "tool": tool_name,
                    "arguments": arguments,
                    "result_preview": str(tool_result)[:200],
                })

                print(f"   ↳ Résultat : {str(tool_result)[:100]}...")

                # Réinjecter le résultat dans le contexte
                messages.append({
                    "role": "tool",
                    "content": str(tool_result),
                })

        # Garde-fou : max iterations atteint
        print(
            f"⚠️ [LocalLLM] max_tool_iterations ({max_tool_iterations}) atteint"
        )
        return {"response": None, "tool_calls": tool_calls_log, "success": False}

    # ------------------------------------------------------------------
    # Détection des "text tool calls" (llama3.2 bug workaround)
    # ------------------------------------------------------------------

    @staticmethod
    def parse_text_tool_call(
        text: str, known_tool_names: List[str]
    ) -> Optional[Dict]:
        """
        Certains modèles écrivent le tool call sous forme de
        texte JSON au lieu d'utiliser le champ `tool_calls` de l'API.

        Exemples détectés :
          {"name": "web_search", "parameters": {"query": "..."}}
          {"name": "web_search", "arguments": {"query": "..."}}
          [{"name": "web_search", "parameters": {"query": "..."}}]

        Retourne {"name": str, "arguments": dict} ou None.
        """
        text = text.strip()
        if not text.startswith(("{", "[")):
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Essayer d'extraire un bloc JSON embarqué (supporte les accolades imbriquées)
            # D'abord essayer de trouver un objet JSON complet avec imbrication
            depth = 0
            start_idx = None
            for i, ch in enumerate(text):
                if ch == '{':
                    if depth == 0:
                        start_idx = i
                    depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth == 0 and start_idx is not None:
                        candidate = text[start_idx:i+1]
                        try:
                            data = json.loads(candidate)
                            break
                        except json.JSONDecodeError:
                            start_idx = None
                            continue
            else:
                # Fallback regex simple sans accolades imbriquées
                m = re.search(r'\{[^{}]*"name"\s*:[^{}]*\}', text, re.DOTALL)
                if not m:
                    return None
                try:
                    data = json.loads(m.group(0))
                except json.JSONDecodeError:
                    return None

        # Supporter la forme liste [{"name": ...}]
        if isinstance(data, list) and data:
            data = data[0]

        if not isinstance(data, dict):
            return None

        name = data.get("name") or data.get("tool") or data.get("function")
        if not name or name not in known_tool_names:
            return None

        # "parameters" ou "arguments"
        args = data.get("arguments") or data.get("parameters") or data.get("input") or {}
        if not isinstance(args, dict):
            args = {}

        # Parfois le modèle imbrique les arguments dans un sous-dictionnaire
        # ex: {"query": {"type": "string", "description": "..."}} au lieu de {"query": "..."}
        # On essaie de nettoyer ça si on détecte un schéma JSON au lieu d'une valeur
        cleaned_args = {}
        for k, v in args.items():
            if isinstance(v, dict) and "type" in v and "description" in v:
                # Le modèle a recopié le schéma au lieu de donner une valeur !
                # On essaie de récupérer la valeur si elle est dans la description
                # (souvent le modèle met la valeur dans la description par erreur)
                if "description" in v and v["description"] != "La requête de recherche":
                    cleaned_args[k] = v["description"]
                else:
                    continue
            else:
                cleaned_args[k] = v

        return {"name": name, "arguments": cleaned_args}

    def generate_with_tools_stream(
        self,
        prompt: str,
        tools: List[Dict],
        tool_executor: Callable,
        system_prompt: Optional[str] = None,
        on_token: Optional[Callable] = None,
        on_tool_call: Optional[Callable] = None,
        is_interrupted_callback: Optional[Callable] = None,
        max_tool_iterations: int = 10,
    ) -> Dict:
        """
        Version streaming de generate_with_tools.
        - Les appels d'outils sont non-streamés (nécessaire pour l'API Ollama)
        - La réponse finale est streamée token par token via on_token
        - Gère le fallback "text tool call" (llama3.2 écrit le JSON au lieu de
          remplir le champ tool_calls)

        Args:
            on_tool_call: Callback(tool_name, args) appelé avant chaque exécution
                          (pour afficher "Je recherche..." dans l'UI)
        """
        if not self.is_ollama_available:
            return {"response": None, "tool_calls": [], "success": False}

        # Noms des outils disponibles (pour détecter les text tool calls)
        known_tool_names: List[str] = [
            t.get("function", {}).get("name", "")
            for t in tools
            if isinstance(t, dict)
        ]

        messages: List[Dict] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.extend(self.conversation_history)
        messages.append({"role": "user", "content": prompt})

        tool_calls_log: List[Dict] = []

        for iteration in range(max_tool_iterations):
            if is_interrupted_callback and is_interrupted_callback():
                break

            # Après au moins un appel d'outil, ne plus passer les outils à Ollama
            # pour l'étape de synthèse. Sans outils disponibles, le modèle est
            # forcé de synthétiser depuis les résultats déjà injectés.
            tools_for_this_call = [] if tool_calls_log else tools

            # Lors de la synthèse, remplacer le message système pour éviter que
            # le modèle réponde « je n'ai pas accès aux données en temps réel »
            # malgré les résultats déjà injectés.
            if tool_calls_log and messages and messages[0].get("role") == "system":
                messages[0] = {
                    "role": "system",
                    "content": (
                        "Les informations demandées ont été récupérées en temps réel "
                        "via des outils externes. Tu DOIS utiliser UNIQUEMENT ces données "
                        "pour répondre à la question. "
                        "Ne dis JAMAIS que tu n'as pas accès aux données en temps réel "
                        "car tu viens de les recevoir. "
                        "Réponds de façon précise, factuelle et concise en te basant "
                        "sur les résultats fournis par les outils."
                    ),
                }

            # Phase de synthèse (après tool calls) : vrai streaming Ollama
            if tool_calls_log:
                data_synthesis = {
                    "model": self.model,
                    "messages": messages,
                    "stream": True,
                    "think": False,
                    "keep_alive": "1h",  # [OPTIM] Persistance modèle en VRAM
                    "options": {"temperature": self.gen_temperature, "num_ctx": self.gen_num_ctx, "num_predict": 4096, "num_keep": -1},  # [OPTIM] num_keep: préserver system prompt
                }
                full_response = ""
                try:
                    with self._post(
                        self.chat_url, json=data_synthesis, timeout=self.timeout, stream=True
                    ) as resp:
                        if resp.status_code != 200:
                            print(f"⚠️ [LocalLLM] synthesis stream HTTP {resp.status_code}")
                            break
                        for raw_line in resp.iter_lines():
                            if is_interrupted_callback and is_interrupted_callback():
                                break
                            if not raw_line:
                                continue
                            try:
                                chunk_data = json.loads(raw_line)
                            except json.JSONDecodeError:
                                continue
                            token = chunk_data.get("message", {}).get("content", "")
                            if token:
                                full_response += token
                                if on_token:
                                    result = on_token(token)
                                    if result is False:
                                        break
                            if chunk_data.get("done"):
                                self._record_stream_stats(chunk_data)
                                break
                except Exception as exc:
                    print(f"⚠️ [LocalLLM] synthesis stream error: {exc}")

                if full_response:
                    self.add_to_history("user", prompt)
                    self.add_to_history("assistant", full_response)
                    return {
                        "response": full_response,
                        "tool_calls": tool_calls_log,
                        "success": True,
                    }
                break  # synthèse échouée

            # Phase d'appel d'outils : non-streamé (requis pour détecter tool_calls JSON)
            data_no_stream = {
                "model": self.model,
                "messages": messages,
                "tools": tools_for_this_call,
                "stream": False,
                "think": False,
                "keep_alive": "1h",  # [OPTIM] Persistance modèle en VRAM
                "options": {"temperature": self.gen_temperature, "num_ctx": self.gen_num_ctx, "num_predict": 4096, "num_keep": -1},  # [OPTIM] num_keep: préserver system prompt
            }

            try:
                response = self._post(
                    self.chat_url, json=data_no_stream, timeout=self.timeout
                )
                if response.status_code != 200:
                    print(f"⚠️ [LocalLLM] HTTP {response.status_code} à iter {iteration}")
                    break
                result = response.json()
                message = result.get("message", {})
            except Exception as exc:
                print(f"⚠️ [LocalLLM] Exception tool-stream: {exc}")
                break

            # ----------------------------------------------------------------
            # Cas 1 : tool_calls natif (API Ollama)
            # ----------------------------------------------------------------
            if message.get("tool_calls"):
                messages.append(message)
                for tool_call in message["tool_calls"]:
                    func = tool_call.get("function", {})
                    tool_name = func.get("name", "")
                    arguments = func.get("arguments", {})

                    # Nettoyage des arguments si le modèle a halluciné le schéma
                    cleaned_args = {}
                    for k, v in arguments.items():
                        if isinstance(v, dict) and "type" in v and "description" in v:
                            if "description" in v and v["description"] != "La requête de recherche":
                                cleaned_args[k] = v["description"]
                            else:
                                continue
                        else:
                            cleaned_args[k] = v
                    arguments = cleaned_args

                    # NE PAS appeler on_tool_call ici : tool_executor (ai_engine.py)
                    # le fait après optimisation de la requête, évitant le double affichage.
                    print(f"🔧 [LocalLLM] Stream tool call: {tool_name}")
                    try:
                        tool_result = tool_executor(tool_name, arguments)
                    except Exception as exc:
                        tool_result = f"[Erreur {tool_name}]: {exc}"

                    tool_calls_log.append({
                        "tool": tool_name,
                        "arguments": arguments,
                        "result_preview": str(tool_result)[:200],
                    })
                    messages.append({"role": "tool", "content": str(tool_result)})
                # Message de relance explicite pour forcer la synthèse
                messages.append({
                    "role": "user",
                    "content": (
                        f"En utilisant UNIQUEMENT les informations ci-dessus retournées par l'outil, "
                        f"réponds directement et précisément à ma question : {prompt}"
                    ),
                })
                continue  # rejouer la boucle pour obtenir la réponse finale

            # ----------------------------------------------------------------
            # Cas 2 : le modèle a écrit le tool call comme texte JSON
            #          (bug connu llama3.2 / mistral)
            # ----------------------------------------------------------------
            final_text = message.get("content", "")
            text_tc = self.parse_text_tool_call(final_text, known_tool_names)

            if text_tc and iteration < max_tool_iterations - 1:
                tool_name = text_tc["name"]
                arguments = text_tc["arguments"]

                if on_tool_call:
                    on_tool_call(tool_name, arguments)

                print(f"🔧 [LocalLLM] Text tool call détecté: {tool_name}({json.dumps(arguments)[:80]})")
                try:
                    tool_result = tool_executor(tool_name, arguments)
                except Exception as exc:
                    tool_result = f"[Erreur {tool_name}]: {exc}"

                tool_calls_log.append({
                    "tool": tool_name,
                    "arguments": arguments,
                    "result_preview": str(tool_result)[:200],
                })
                print(f"   ↳ Résultat : {str(tool_result)[:120]}...")

                # Remplacer le message texte JSON par un vrai échange
                # assistant + tool pour que le modèle comprende le contexte
                messages.append({"role": "assistant", "content": final_text})
                messages.append({"role": "tool", "content": str(tool_result)})
                messages.append({
                    "role": "user",
                    "content": (
                        f"En utilisant UNIQUEMENT les informations ci-dessus retournées par l'outil, "
                        f"réponds directement et précisément à ma question : {prompt}"
                    ),
                })
                continue  # rejouer la boucle

            # ----------------------------------------------------------------
            # Cas 3 : réponse finale en texte → streaming
            # ----------------------------------------------------------------
            if final_text:
                # Garde-fou (approche regex indépendante de _parse_text_tool_call) :
                # si le modèle a retourné du JSON de tool call en texte brut,
                # on l'intercepte AVANT de le streamer.
                if final_text.strip().startswith("{") and iteration < max_tool_iterations - 1:
                    _pattern = (
                        r'"name"\s*:\s*"('
                        + "|".join(re.escape(n) for n in known_tool_names if n)
                        + r')"'
                    )
                    _m = re.search(_pattern, final_text)
                    if _m:
                        t_name = _m.group(1)
                        # Extraire la valeur depuis "description" (hallucination de schéma)
                        t_args: Dict = {}
                        _d = re.search(r'"description"\s*:\s*"([^"]+)"', final_text)
                        if _d:
                            if t_name in ("web_search", "search_local_files"):
                                t_args = {"query": _d.group(1)}
                            elif t_name in ("read_local_file", "list_directory", "delete_local_file", "create_directory"):
                                t_args = {"path": _d.group(1)}
                            elif t_name == "write_local_file":
                                t_args = {"path": _d.group(1), "content": "..."}
                            elif t_name == "move_local_file":
                                t_args = {"source": _d.group(1), "destination": ""}
                            elif t_name == "calculate":
                                t_args = {"expression": _d.group(1)}
                            elif t_name == "generate_code":
                                t_args = {"description": _d.group(1), "language": "python"}
                        # Fallback ultime : dériver depuis le prompt utilisateur
                        if not t_args:
                            if t_name in ("web_search", "search_local_files"):
                                t_args = {"query": prompt}
                            elif t_name in ("read_local_file", "list_directory", "delete_local_file", "create_directory"):
                                _pm = re.search(r"[\w./\\]+", prompt)
                                t_args = {"path": _pm.group(0) if _pm else "."}
                            elif t_name == "write_local_file":
                                _pm = re.search(r"[\w./\\]+", prompt)
                                t_args = {"path": _pm.group(0) if _pm else ".", "content": prompt}
                            elif t_name == "move_local_file":
                                t_args = {"source": prompt, "destination": prompt}
                            elif t_name == "calculate":
                                t_args = {"expression": prompt}
                            elif t_name == "generate_code":
                                t_args = {"description": prompt, "language": "python"}
                        # NE PAS appeler on_tool_call ici : tool_executor (ai_engine.py)
                        # s'en charge après optimisation de la requête.
                        print(f"🔧 [LocalLLM] Cas3 regex tool call: {t_name}({json.dumps(t_args)[:80]})")
                        try:
                            t_result = tool_executor(t_name, t_args)
                        except Exception as exc:
                            t_result = f"[Erreur {t_name}]: {exc}"
                        tool_calls_log.append({"tool": t_name, "arguments": t_args, "result_preview": str(t_result)[:200]})
                        print(f"   ↳ Résultat : {str(t_result)[:120]}...")
                        messages.append({"role": "assistant", "content": final_text})
                        messages.append({"role": "tool", "content": str(t_result)})
                        messages.append({
                            "role": "user",
                            "content": (
                                f"En utilisant UNIQUEMENT les informations ci-dessus retournées par l'outil, "
                                f"réponds directement et précisément à ma question : {prompt}"
                            ),
                        })
                        continue  # relancer la boucle pour la synthèse finale

                if on_token:
                    words = final_text.split(" ")
                    for i, word in enumerate(words):
                        if is_interrupted_callback and is_interrupted_callback():
                            break
                        chunk = word + (" " if i < len(words) - 1 else "")
                        should_continue = on_token(chunk)
                        if should_continue is False:
                            break
                self.add_to_history("user", prompt)
                self.add_to_history("assistant", final_text)
            return {
                "response": final_text,
                "tool_calls": tool_calls_log,
                "success": bool(final_text),
            }

        return {"response": None, "tool_calls": tool_calls_log, "success": False}

    # ------------------------------------------------------------------
    # Gestion de l'historique avec résumé glissant
    # ------------------------------------------------------------------

    @property
    def _summary_threshold_tokens(self) -> int:
        """Tokens estimés d'historique au-delà desquels le résumé glissant démarre."""
        return int(self.gen_num_ctx * self._SUMMARY_CONTEXT_SHARE)

    @staticmethod
    def _estimate_tokens(messages: List[Dict[str, str]]) -> int:
        """Estime le nombre de tokens d'une liste de messages (≈4 chars/token)."""
        total_chars = sum(len(m.get("content", "")) for m in messages)
        return total_chars // 4

    def _build_summary_prompt(self, messages_to_summarize: List[Dict[str, str]]) -> str:
        """Construit le prompt de résumé pour les messages anciens."""
        conversation_text = ""
        for m in messages_to_summarize:
            role_label = "Utilisateur" if m["role"] == "user" else "Assistant"
            conversation_text += f"{role_label}: {m['content']}\n"
        return (
            "Fais un résumé factuel et concis de cette conversation en 3-5 phrases. "
            "Conserve les faits importants, décisions prises et contexte clé. "
            "Réponds uniquement avec le résumé, sans introduction.\n\n"
            f"{conversation_text}"
        )

    def _compress_old_history(self):
        """
        Résume les messages les plus anciens de l'historique via Ollama
        et remplace les messages résumés par un unique message système.
        """
        # Messages récents gardés tels quels : au plus _keep_recent_messages, et
        # au plus la moitié du seuil (le dernier échange au minimum), sinon de
        # longs messages relanceraient le résumé à chaque nouveau message
        budget = self._summary_threshold_tokens // 2
        keep, kept_tokens = 0, 0
        for message in reversed(self.conversation_history):
            tokens = self._estimate_tokens([message])
            if keep >= self._keep_recent_messages or (keep >= 2 and kept_tokens + tokens > budget):
                break
            keep += 1
            kept_tokens += tokens

        # Séparer : anciens messages à résumer / récents à conserver
        split_point = len(self.conversation_history) - keep
        if split_point <= 0:
            return  # Tout l'historique fait partie des messages récents

        old_messages = self.conversation_history[:split_point]
        recent_messages = self.conversation_history[split_point:]

        print(f"📝 [LocalLLM] Résumé glissant : compression de {len(old_messages)} anciens messages...")

        # Appel Ollama pour résumer l'ancienne partie
        summary_text = None
        try:
            summary_prompt = self._build_summary_prompt(old_messages)
            data = {
                "model": self.model,
                "messages": [{"role": "user", "content": summary_prompt}],
                "stream": False,
                "think": False,
                "keep_alive": "1h",  # [OPTIM] Persistance modèle en VRAM
                "options": {"temperature": 0.3, "num_ctx": self.gen_num_ctx, "num_predict": 512, "num_keep": -1},  # [OPTIM] num_keep: préserver system prompt
            }
            response = self._post(self.chat_url, json=data, timeout=60)
            if response.status_code == 200:
                summary_text = response.json().get("message", {}).get("content", "").strip()
        except Exception as e:
            print(f"⚠️ [LocalLLM] Résumé impossible: {e}")

        # Construire le nouvel historique : résumé précédent + nouveau résumé + messages récents
        if summary_text:
            # Combiner avec l'éventuel résumé précédent
            if self._conversation_summary:
                combined = f"{self._conversation_summary}\n{summary_text}"
                # Résumer les deux résumés si combiné trop long
                if len(combined) > 2000:
                    self._conversation_summary = summary_text
                else:
                    self._conversation_summary = combined
            else:
                self._conversation_summary = summary_text

            summary_message = {
                "role": "system",
                "content": f"[Résumé de la conversation précédente] {self._conversation_summary}",
            }
            self.conversation_history = [summary_message] + recent_messages
            print(f"✅ [LocalLLM] Historique compressé → 1 résumé + {len(recent_messages)} messages récents")
        else:
            # Fallback simple : tronquer sans résumé
            self.conversation_history = recent_messages
            print(f"🔄 [LocalLLM] Historique tronqué à {len(recent_messages)} messages (résumé indisponible)")

    def add_to_history(self, role: str, content: str):
        """Ajoute un message à l'historique et déclenche le résumé glissant si nécessaire."""
        self.conversation_history.append({"role": role, "content": content})
        pending = self._pending_context
        if role == "user" and pending and pending[0] == content:
            # La question de ce tour : son contexte reste devant elle dans le prompt
            self._kept_context = {"index": len(self.conversation_history) - 1,
                                  "question": content, "text": pending[1]}
            self._pending_context = None

        # Déclencher la compression si le contexte estimé dépasse le seuil
        estimated_tokens = self._estimate_tokens(self.conversation_history)
        if estimated_tokens > self._summary_threshold_tokens:
            print(
                f"⚡ [LocalLLM] Contexte estimé {estimated_tokens:,} tokens > seuil "
                f"{self._summary_threshold_tokens:,} → résumé glissant..."
            )
            self._compress_old_history()
        elif len(self.conversation_history) > self.max_history_length * 2:
            # Garde-fou sur le nombre brut de messages
            self.conversation_history = self.conversation_history[
                -self.max_history_length * 2 :
            ]
            print(
                f"🔄 [LocalLLM] Historique tronqué à {len(self.conversation_history)} messages"
            )

    @staticmethod
    def _sanitize_vision_response(response_text: str) -> str:
        """Nettoie les amorces contradictoires de refus et les artefacts de traduction."""
        if not response_text:
            return response_text

        # Supprimer les notes de traduction en fin de réponse
        # Ex: "Note: I have translated the user's question into French as requested."
        response_text = re.sub(
            r"\n*\s*Note\s*:\s*I have translated.*$",
            "",
            response_text,
            flags=re.IGNORECASE | re.DOTALL,
        ).rstrip()

        response_lower = response_text.lower()
        refusal_markers = [
            "je ne peux pas",
            "je ne suis pas capable",
            "désolé, mais je ne peux pas",
            "malheureusement, je ne peux pas",
            "i cannot",
            "i can't",
            "i'm not able",
            "i am not able",
        ]
        visual_markers = [
            "je vois", "on voit", "sur l'image", "au centre",
            "à gauche", "à droite", "il y a", "capture d'écran",
            "interface", "texte", "bouton", "couleur", "page",
            "écran", "fenêtre", "menu", "i see", "i can see",
            "the image shows", "in the image",
        ]

        has_refusal = any(marker in response_lower for marker in refusal_markers)
        has_visual_content = any(marker in response_lower for marker in visual_markers)
        if not (has_refusal and has_visual_content):
            return response_text

        text = response_text.lstrip()
        lower_text = text.lower()

        # Retirer l'amorce contradictoire si elle est au début de la réponse
        starters = (
            "je ne peux pas", "je ne suis pas capable",
            "désolé", "malheureusement", "i cannot", "i can't",
            "i'm not able", "i am not able",
        )
        if lower_text.startswith(starters):
            # 1) Couper sur connecteurs de transition
            for transition in [
                "cependant", "néanmoins", "mais", "toutefois",
                "however", "but", "nevertheless",
            ]:
                idx = lower_text.find(transition)
                if 0 <= idx <= 300:
                    remainder = text[idx + len(transition):].lstrip(" ,:-")
                    if remainder:
                        return remainder[0].upper() + remainder[1:]

            # 2) Chercher le début de la description visuelle
            for marker in visual_markers:
                idx = lower_text.find(marker)
                if 0 < idx <= 400:
                    remainder = text[idx:].lstrip()
                    if remainder:
                        return remainder[0].upper() + remainder[1:]

            # 3) Fallback : couper après la première phrase
            period_idx = text.find(".")
            if 0 <= period_idx <= 300 and period_idx + 1 < len(text):
                remainder = text[period_idx + 1:].lstrip(" \n")
                if remainder:
                    return remainder[0].upper() + remainder[1:]

        return response_text

    @staticmethod
    def _is_vision_refusal(response_text: str) -> bool:
        """Détecte si la réponse est un refus de traiter l'image (sans contenu visuel utile)."""
        if not response_text:
            return True
        if len(response_text.strip()) < 50:
            return True

        response_lower = response_text.lower()
        refusal_phrases = [
            "je ne peux pas voir",
            "je ne peux pas analyser",
            "je ne peux pas vous aider à identifier",
            "je ne suis pas capable d'interagir",
            "je ne peux pas interagir",
            "l'image n'a pas été transmise",
            "l'image n'a pas été jointe",
            "vous devez me la partager",
            "donnez un résumé",
            "i cannot see",
            "i can't see",
            "i'm unable to view",
        ]
        visual_markers = [
            "je vois", "on voit", "au centre", "à gauche", "à droite",
            "il y a", "capture d'écran", "interface", "texte visible",
            "bouton", "page web", "écran", "fenêtre",
            "couleurs", "en haut", "en bas",
            "i see", "i can see", "the image shows",
        ]

        has_refusal = any(phrase in response_lower for phrase in refusal_phrases)
        has_visual = any(marker in response_lower for marker in visual_markers)

        # C'est un refus si ça contient des phrases de refus SANS contenu visuel utile
        return has_refusal and not has_visual

    def generate_with_image(self, prompt, image_base64, _system_prompt=None):
        """
        Génère une réponse à partir d'une image en utilisant un modèle vision.
        Utilise /api/generate (plus fiable pour les modèles vision que /api/chat).

        Args:
            prompt: Le message/question de l'utilisateur sur l'image
            image_base64: L'image encodée en base64
            system_prompt: Prompt système optionnel (ignoré, intégré au prompt)

        Returns:
            La réponse du modèle ou None si erreur
        """
        if not self.is_ollama_available:
            return None

        vision_model = self._get_vision_model()
        if not vision_model:
            return None

        # Construire un prompt direct sans system role (plus fiable pour llava)
        full_prompt = (
            f"Describe this image in detail in French. "
            f"User question: {prompt}"
        )

        data = {
            "model": vision_model,
            "prompt": full_prompt,
            "images": [image_base64],
            "stream": False,
            "think": False,
            "keep_alive": "1h",  # [OPTIM] Persistance modèle vision en VRAM
            "options": {
                "temperature": 0.0,
                "top_p": 0.95,
                "repeat_penalty": 1.1,
                "num_ctx": self._vision_num_ctx(vision_model, 2048),
                "num_predict": 400,
                "num_keep": -1,  # [OPTIM] Préserver prompt lors de troncature contexte
            },
        }

        try:
            print(f"🖼️ [LocalLLM] Génération vision via '{vision_model}' (generate API)...")
            response = self._post(self.ollama_url, json=data, timeout=self.timeout)
            if response.status_code == 200:
                result = response.json()
                assistant_response = result.get("response", "")
                if assistant_response:
                    assistant_response = self._sanitize_vision_response(assistant_response)
                    self.add_to_history("user", f"[Image jointe] {prompt}")
                    self.add_to_history("assistant", assistant_response)
                    print("✅ [LocalLLM] Réponse vision générée")
                return assistant_response
            else:
                print(f"⚠️ [LocalLLM] Erreur API vision: {response.status_code}")
                return None
        except requests.exceptions.Timeout:
            print(f"⚠️ [LocalLLM] Timeout vision après {self.timeout}s")
            return None
        except Exception as e:
            print(f"⚠️ [LocalLLM] Exception vision: {e}")
            return None

    def generate_stream_with_image(self, prompt, image_base64, system_prompt=None, on_token=None,
                                    on_thinking_token=None, on_thinking_complete=None):
        """
        Réponse streamée à une question sur une image.

        Si le modèle de chat voit les images (qwen3.5, et my_ai qui en part),
        il reçoit l'image avec la question et répond directement : pas de
        second modèle en mémoire, et la réponse part de l'image elle-même.
        Sinon, pipeline en 2 étapes :
          1. un modèle vision dédié (minicpm-v, llava…) décrit l'image (non streamée)
          2. le modèle de chat rédige la réponse à partir de la description (streamée)

        Dans les deux cas, la réponse a le même style et formatage que les
        réponses textuelles (Modelfile respecté). L'historique garde
        « [Image jointe] » et la question, sans l'image.

        Args:
            prompt: Le message de l'utilisateur
            image_base64: L'image encodée en base64
            system_prompt: Prompt système de la réponse, qui doit partir du
                           Modelfile (with_modelfile) ; None : le SYSTEM du
                           Modelfile seul
            on_token: Callback pour chaque token de la réponse finale
            on_thinking_token: Callback pour le thinking Qwen3.5
            on_thinking_complete: Callback quand le thinking est terminé

        Returns:
            La réponse complète ou None
        """
        if not self.is_ollama_available:
            return None

        vision_model = self._get_vision_model()
        if not vision_model:
            return None

        image_turn = f"[Image jointe] {prompt}"
        if vision_model == self.model:
            print(f"🖼️ [LocalLLM] {self.model} voit l'image : réponse directe")
            result = self.generate_stream(
                prompt=prompt,
                system_prompt=system_prompt,
                on_token=on_token,
                on_thinking_token=on_thinking_token,
                on_thinking_complete=on_thinking_complete,
                images=[image_base64],
                history_prompt=image_turn,
            )
        else:
            # ── Étape 1 : Description brute par le modèle vision (NON streamée) ──
            description = self._get_vision_description(vision_model, prompt, image_base64)
            if not description:
                return None

            print(f"📝 [LocalLLM] Description vision obtenue ({len(description)} chars)")

            # ── Étape 2 : Rédaction par le modèle texte (streamée) ──
            redaction_prompt = (
                f"L'utilisateur t'a envoyé une image. Voici la description détaillée "
                f"de ce que contient cette image :\n\n"
                f"---\n{description}\n---\n\n"
                f"Question de l'utilisateur : {prompt}\n\n"
                f"Réponds à la question en te basant sur la description ci-dessus. "
                f"Utilise ton format habituel (gras, puces, emojis, structure claire)."
            )
            result = self.generate_stream(
                prompt=redaction_prompt,
                system_prompt=system_prompt,
                on_token=on_token,
                on_thinking_token=on_thinking_token,
                on_thinking_complete=on_thinking_complete,
                history_prompt=image_turn,
            )

        if result:
            print(f"✅ [LocalLLM] Réponse vision pipeline OK ({len(result)} chars)")
        return result

    def describe_image(self, image_base64: str,
                       prompt: str = "Décris ce que tu vois sur cette image.",
                       instructions: str | None = None, max_tokens: int = 800) -> str | None:
        """API publique : décrit une image via le modèle vision disponible
        (le modèle de chat s'il voit les images, cf. _get_vision_model).

        Encapsule _get_vision_model() + _get_vision_description() pour les
        appelants externes (ex: AgentsInterface) sans exposer les méthodes privées.

        Args:
            prompt: question de l'utilisateur, en contexte de la description détaillée
            instructions: consigne complète à sa place (mémoire des documents : un
                paragraphe sobre) ; sans réponse exploitable, la description
                détaillée prend le relais
            max_tokens: longueur maximale de la réponse à ``instructions``

        Returns:
            Description textuelle de l'image, ou None si aucun modèle vision disponible.
        """
        vision_model = self._get_vision_model()
        if not vision_model:
            return None
        if instructions:
            result = self._non_stream_vision_attempt(vision_model, instructions, image_base64, 0,
                                                     max_tokens=max_tokens)
            if result and result.strip() and not self._is_vision_refusal(result):
                return self._sanitize_vision_response(result)
        return self._get_vision_description(vision_model, prompt, image_base64)

    def _get_vision_description(self, vision_model, prompt, image_base64):
        """
        Étape 1 du pipeline : obtenir une description brute de l'image
        via le modèle vision (non streamée, silencieuse).
        """
        prompts_to_try = [
            (
                f"Décris précisément et en détail ce que tu vois dans cette image. "
                f"Inclus tous les éléments visuels : texte, couleurs, disposition, "
                f"graphiques, icônes, etc. Sois factuel. Réponds en français.\n\n"
                f"Contexte de la question de l'utilisateur : {prompt}"
            ),
            (
                f"Décris ce que tu vois dans cette image. "
                f"Réponds en français.\n\n"
                f"Question : {prompt}"
            ),
        ]

        for attempt, full_prompt in enumerate(prompts_to_try):
            print(f"🖼️ [LocalLLM] Analyse vision (tentative {attempt + 1})...")
            result = self._non_stream_vision_attempt(
                vision_model, full_prompt, image_base64, attempt
            )

            if result and not self._is_vision_refusal(result):
                result = self._sanitize_vision_response(result)
                return result

            if result:
                print(f"⚠️ [LocalLLM] Tentative {attempt + 1}: refus détecté")

        # Fallback : retourner même un résultat imparfait
        if result:
            return self._sanitize_vision_response(result)

        return None

    def _non_stream_vision_attempt(self, vision_model, full_prompt, image_base64, _attempt,
                                   max_tokens: int = 800):
        """Tentative de vision non-streaming via /api/generate (pour retry silencieux)."""
        data = {
            "model": vision_model,
            "prompt": full_prompt,
            "images": [image_base64],
            "stream": False,
            # Une description : la réflexion de qwen3.5 ne ferait que la
            # retarder (false est accepté aussi sans réflexion, pas true)
            "think": False,
            "keep_alive": "1h",  # [OPTIM] Persistance modèle vision en VRAM
            "options": {
                "temperature": 0.4,
                "top_p": 0.95,
                "repeat_penalty": 1.1,
                "num_ctx": self._vision_num_ctx(vision_model, 4096),
                "num_predict": max_tokens,
                "num_keep": -1,  # [OPTIM] Préserver prompt lors de troncature contexte
            },
        }

        try:
            response = self._post(self.ollama_url, json=data, timeout=self.timeout)
            if response.status_code == 200:
                return response.json().get("response", "")
            return None
        except Exception as e:
            print(f"⚠️ [LocalLLM] Exception retry vision: {e}")
            return None

    def _vision_num_ctx(self, vision_model: str, dedicated: int) -> int:
        """Fenêtre d'un appel vision : celle du chat pour le modèle de chat
        (Ollama le rechargerait pour une autre, et perdrait la conversation
        déjà lue), ``dedicated`` pour un modèle vision à part."""
        return self.gen_num_ctx if vision_model == self.model else dedicated

    @staticmethod
    def _is_model(name: str, wanted: str) -> bool:
        """``name`` (de /api/tags) désigne ``wanted`` : même nom, ou toute
        étiquette d'un modèle donné sans « : » (my_ai → my_ai:latest)."""
        return name == wanted or (":" not in wanted and name.split(":", 1)[0] == wanted)

    def _get_vision_model(self):
        """
        Modèle Ollama qui analyse les images.

        Le modèle de chat d'abord, s'il voit les images (qwen3.5, et my_ai qui
        en part) : il répond lui-même, sans second modèle en mémoire. Sinon
        (Modelfile sur une base sans vision), le premier modèle installé de
        _VISION_MODELS, puis tout autre modèle qui voit. Les capacités
        viennent de /api/tags ; un Ollama trop ancien pour les donner ne
        garde que les noms de _VISION_MODELS.
        """
        try:
            response = requests.get(
                self.ollama_url.replace("/api/generate", "/api/tags"), timeout=5
            )
            if response.status_code != 200:
                return None
            models = response.json().get("models", [])
        except Exception as e:
            print(f"⚠️ [LocalLLM] Erreur détection modèle vision: {e}")
            return None

        for m in models:
            if self._is_model(m.get("name", ""), self.model) and "vision" in (
                m.get("capabilities") or []
            ):
                return self.model

        # Capacités inconnues (ancien Ollama) : seul le nom compte
        seeing = [m for m in models if "vision" in (m.get("capabilities") or ["vision"])]
        for wanted in self._VISION_MODELS:
            for m in seeing:
                if self._is_model(m.get("name", ""), wanted):
                    print(f"🖼️ [LocalLLM] Modèle vision trouvé: {m['name']}")
                    return m["name"]
        for m in seeing:
            if m.get("capabilities"):
                print(f"🖼️ [LocalLLM] Modèle vision trouvé: {m['name']}")
                return m["name"]

        print("⚠️ [LocalLLM] Aucun modèle vision trouvé.")
        print("   💡 qwen3.5:4b, le modèle de My_AI, voit les images : ollama pull qwen3.5:4b")
        return None

    def clear_history(self):
        """Efface l'historique de conversation"""
        self.conversation_history.clear()
        self._kept_context = None
        self._pending_context = None
        print("🗑️ [LocalLLM] Historique de conversation effacé")

    def get_last_user_message(self) -> str:
        """Récupère le dernier message de l'utilisateur pour le contexte"""
        for msg in reversed(self.conversation_history):
            if msg["role"] == "user":
                return msg["content"]
        return ""

    def get_conversation_context(self, n_messages: int = 5) -> str:
        """Récupère les n derniers échanges sous forme de texte pour le contexte"""
        recent = (
            self.conversation_history[-n_messages * 2 :]
            if self.conversation_history
            else []
        )
        context_parts = []
        for msg in recent:
            role = "Utilisateur" if msg["role"] == "user" else "Assistant"
            context_parts.append(f"{role}: {msg['content']}")
        return "\n".join(context_parts)
