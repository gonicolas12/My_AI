"""
Système d'Agents IA Spécialisés basés sur Ollama
Chaque agent a une expertise et un comportement spécifique
"""

from typing import Dict, List, Optional, Any
from datetime import datetime
import re

from models.local_llm import LocalLLM
from models.internet_search import EnhancedInternetSearchEngine, clean_query
from utils.citations import SOURCES_STOP, sources_block, sources_tail
from core.i18n import tr
from core.modelfile import with_today
from core.time_of_day import turn_time_note
from core.language_detector import reply_instruction

# ── Modèle par défaut (lu depuis config.yaml → llm.local.default_model) ────────────
try:
    from core.config import get_default_model as _cfg_default_model
    _DEFAULT_LLM_MODEL: str = str(_cfg_default_model())
except Exception:
    _DEFAULT_LLM_MODEL: str = "qwen3.5:4b"


class AIAgent:
    """
    Agent IA de base avec expertise spécialisée
    """

    def __init__(
        self,
        name: str,
        expertise: str,
        system_prompt: str,
        model: str = _DEFAULT_LLM_MODEL,
        temperature: float = 0.7,
    ):
        """
        Initialise un agent IA

        Args:
            name: Nom de l'agent
            expertise: Domaine d'expertise
            system_prompt: Prompt système qui définit le comportement
            model: Modèle Ollama à utiliser
            temperature: Créativité (0.0-1.0)
        """
        self.name = name
        self.expertise = expertise
        self.system_prompt = system_prompt
        self.model = model
        self.temperature = temperature

        # Créer une instance LLM dédiée pour cet agent
        self.llm = LocalLLM(model=model)

        # Historique des tâches de cet agent
        self.task_history: List[Dict[str, Any]] = []

        # Statistiques
        self.stats = {
            "tasks_completed": 0,
            "total_tokens": 0,
            "success_rate": 1.0,
            "created_at": datetime.now().isoformat(),
        }

        print(f"🤖 Agent '{self.name}' initialisé (expertise: {self.expertise})")

    def execute_task(self, task: str, context: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Exécute une tâche avec le contexte de l'agent

        Args:
            task: Description de la tâche
            context: Contexte additionnel

        Returns:
            Dict avec le résultat et les métadonnées
        """
        if not self.llm.is_ollama_available:
            return {
                "success": False,
                "result": tr("agents.ollamaUnavailable"),
                "agent": self.name,
                "error": "ollama_unavailable",
            }

        # Construire le prompt enrichi
        full_prompt = self._build_prompt(task, context)

        try:
            print(f"⚙️ Agent {self.name} exécute la tâche...")

            # Générer la réponse
            response = self.llm.generate(
                prompt=full_prompt, system_prompt=self._system()
            )

            if response:
                # Enregistrer dans l'historique
                task_record = {
                    "task": task,
                    "result": response,
                    "timestamp": datetime.now().isoformat(),
                    "context": context,
                }
                self.task_history.append(task_record)

                # Mettre à jour les stats
                self.stats["tasks_completed"] += 1

                print(f"✅ Agent {self.name} a terminé la tâche")

                return {
                    "success": True,
                    "result": response,
                    "agent": self.name,
                    "expertise": self.expertise,
                    "timestamp": task_record["timestamp"],
                }
            else:
                return {
                    "success": False,
                    "result": tr("agents.noResponse"),
                    "agent": self.name,
                    "error": "no_response",
                }

        except Exception as e:
            print(f"❌ Erreur agent {self.name}: {e}")
            return {
                "success": False,
                "result": tr("agents.error", error=e),
                "agent": self.name,
                "error": str(e),
            }

    def execute_task_stream(
        self, task: str, context: Optional[Dict] = None, on_token=None
    ) -> Dict[str, Any]:
        """
        Exécute une tâche avec streaming (affichage progressif)

        Args:
            task: Description de la tâche
            context: Contexte additionnel
            on_token: Callback appelé pour chaque token reçu

        Returns:
            Dict avec le résultat et les métadonnées
        """
        if not self.llm.is_ollama_available:
            return {
                "success": False,
                "result": tr("agents.ollamaUnavailable"),
                "agent": self.name,
                "error": "ollama_unavailable",
            }

        # Construire le prompt enrichi
        full_prompt = self._build_prompt(task, context)

        try:
            print(f"⚙️ Agent {self.name} exécute la tâche (streaming)...")

            # Générer la réponse avec streaming
            response = self.llm.generate_stream(
                prompt=full_prompt, system_prompt=self._system(), on_token=on_token
            )

            if response:
                # Enregistrer dans l'historique
                task_record = {
                    "task": task,
                    "result": response,
                    "timestamp": datetime.now().isoformat(),
                    "context": context,
                }
                self.task_history.append(task_record)

                # Mettre à jour les stats
                self.stats["tasks_completed"] += 1

                print(f"✅ Agent {self.name} a terminé la tâche")

                return {
                    "success": True,
                    "result": response,
                    "agent": self.name,
                    "expertise": self.expertise,
                    "timestamp": task_record["timestamp"],
                }
            else:
                return {
                    "success": False,
                    "result": tr("agents.noResponse"),
                    "agent": self.name,
                    "error": "no_response",
                }

        except Exception as e:
            print(f"❌ Erreur agent {self.name}: {e}")
            return {
                "success": False,
                "result": tr("agents.error", error=e),
                "agent": self.name,
                "error": str(e),
            }

    def _system(self) -> str:
        """Prompt système de l'agent, suivi de la date du jour (lue à chaque tâche : un
        agent vit plus longtemps qu'une journée)."""
        return with_today(self.system_prompt)

    def _build_prompt(self, task: str, context: Optional[Dict]) -> str:
        """Construit le prompt enrichi avec contexte, puis la consigne de langue

        Langue : celle que l'appelant donne (context["language"] : la tâche de
        l'utilisateur dans un workflow, le sujet d'un débat), sinon celle de la
        tâche, sinon la langue par défaut des Réglages. Rappelée en fin de
        prompt : le prompt système, en français, l'emportait sinon.
        """
        context = dict(context or {})
        language = context.pop("language", None)
        prompt_parts = [f"TASK: {task}"]

        if context:
            prompt_parts.append("\nCONTEXT:")
            for key, value in context.items():
                prompt_parts.append(f"- {key}: {value}")

        # Ajouter l'historique récent si pertinent
        if len(self.task_history) > 0:
            recent_tasks = self.task_history[-3:]  # 3 dernières tâches
            prompt_parts.append("\nRECENT HISTORY:")
            for i, task_record in enumerate(recent_tasks, 1):
                prompt_parts.append(f"{i}. {task_record['task'][:100]}...")

        # L'heure du PC, pour une tâche qui en dépend
        clock = turn_time_note(task)
        if clock:
            prompt_parts.append(f"\n{clock}")

        prompt_parts.append(f"\n({reply_instruction(task, language)})")
        return "\n".join(prompt_parts)

    def get_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques de l'agent"""
        return {
            "name": self.name,
            "expertise": self.expertise,
            "model": self.model,
            **self.stats,
            "recent_tasks": len(self.task_history[-10:]),
        }

    def reset_history(self):
        """Efface l'historique des tâches"""
        self.task_history.clear()
        self.llm.clear_history()
        print(f"🗑️ Historique de l'agent {self.name} effacé")


class WebSearchAgent(AIAgent):
    """
    Agent spécialisé en recherche internet RÉELLE
    Utilise EnhancedInternetSearchEngine pour faire de vraies recherches
    puis synthétise les résultats avec Ollama
    """

    def __init__(
        self,
        name: str = "WebSearchAgent",
        expertise: str = "Recherche Internet & Fact-Checking",
        model: str = _DEFAULT_LLM_MODEL,
        temperature: float = 0.5,
        focus_year: int = None,
    ):
        """
        Initialise l'agent de recherche web

        Args:
            name: Nom de l'agent
            expertise: Domaine d'expertise
            model: Modèle Ollama
            temperature: Créativité
            focus_year: Année spécifique à privilégier (optionnel, None = pas de filtre)
        """
        # Construire le comportement selon focus_year
        year_instruction = f"- Prefer sources dated {focus_year} when relevant\n" if focus_year else "- Prefer the most recent and relevant sources\n"

        system_prompt = f"""You are {name}, an expert internet research agent.

EXPERTISE: In-depth web research, fact-checking, cross-checking of sources, analysis of recent sources

BEHAVIOR:
- You receive REAL SEARCH RESULTS from the internet
- You MUST rely ONLY on these results to answer
- NEVER invent data or information
- Cross-check several sources when available
{year_instruction}- Cite the sources with their [n] markers
- If the results are insufficient, say so clearly

REPLY FORMAT:
- Concise introduction
- Factual information based on the sources
- Note on reliability if relevant
- Suggestions for going further if needed

IMPORTANT: If you do not find the information in the results provided, SAY SO clearly instead of inventing."""

        super().__init__(
            name=name,
            expertise=expertise,
            system_prompt=system_prompt,
            model=model,
            temperature=temperature,
        )

        # Module de recherche internet RÉEL : sources numérotées, que l'agent synthétise
        self.search_engine = EnhancedInternetSearchEngine()
        self.focus_year = focus_year

        if focus_year:
            print(f"🌐 Agent de recherche web initialisé avec Ollama (focus: {focus_year})")
        else:
            print("🌐 Agent de recherche web initialisé avec Ollama (mode: recherche universelle)")

    def _optimize_search_query(self, query: str) -> str:
        """
        Optimise la requête de recherche avec LLM (1er appel Ollama).
        Transforme une question naturelle en requête de recherche concise et efficace.
        Fallback regex si LLM indisponible.

        Exemple: "cherche les résultats des élecions légilatives de 2024 en France"
                 -> "élections législatives France 2024 résultats"
        """
        # Nettoyage de base commun
        query_clean = query.strip()
        query_clean = re.sub(r"\s+", " ", query_clean)

        # Appel LLM si disponible
        if self.llm and self.llm.is_ollama_available:
            try:
                llm_prompt = (
                    f"Turn this request into a short query for a web search engine "
                    f"(3 to 8 essential keywords, in the language of the request, without verbs or "
                    f"polite phrases, without a year if the request does not contain one). Keep only the "
                    f"subject to search for, not the presentation instructions (table, list, summary, "
                    f"sources). Reply ONLY with the query, nothing else.\n\n"
                    f"Request: {query_clean}"
                )
                # Sans l'historique de l'agent : relu en entier pour cinq mots,
                # il gardait ensuite cet échange (« Turn this request… »)
                # au milieu de la conversation
                optimized = self.llm.generate(
                    prompt=llm_prompt,
                    system_prompt="You are an expert in information retrieval. Reply only with the optimized query, without explanation or punctuation.",
                    save_history=False,
                    use_history=False,
                )
                if optimized:
                    optimized = optimized.strip().strip("\"'.,!?:;\n\r")
                    # Sanity check: résultat raisonnable (entre 3 et 120 chars)
                    if 3 <= len(optimized) <= 120:
                        print(f"🔧 Requête optimisée (LLM): '{query}' → '{optimized}'")
                        return optimized
            except Exception as e:
                print(f"⚠️ LLM query optimization failed, fallback regex: {e}")

        # Fallback regex
        query_clean = re.sub(
            r"^(?:peux[-\s]?tu\s+|pourrais[-\s]?tu\s+|merci\s+de\s+)?",
            "",
            query_clean,
            flags=re.IGNORECASE,
        )
        query_clean = re.sub(
            r"^(?:cherche(?:r)?|trouve(?:r)?|recherche(?:r)?)\s+(?:sur\s+)?(?:internet|web|google)?\s*",
            "",
            query_clean,
            flags=re.IGNORECASE,
        )
        query_clean = query_clean.strip(" .,!?:;\"'\n\r")

        if len(query_clean) >= 3 and len(query_clean) < len(query):
            print(f"🔧 Requête optimisée (regex): '{query}' → '{query_clean}'")
            return query_clean
        return query

    @staticmethod
    def _synthesis_prompt(task: str, search_results: str, language: Optional[str] = None) -> str:
        """Demande de synthèse : la question, les sources trouvées, les consignes, la langue."""
        return f"""ORIGINAL QUESTION: {task}

INTERNET SEARCH RESULTS (REAL SOURCES):
{search_results}

------------------------------------------

INSTRUCTIONS:
1. Analyze these REAL search results
2. Answer the question relying ONLY on this information
3. Cite your sources with the [n] markers and end with the 📚 Sources block given with the results
4. If the information is contradictory, mention it
5. If the results are insufficient to answer completely, say so clearly
6. NEVER invent or assume information that is not in the results
7. Follow the form requested in the question (table, list, number of points…): it takes precedence over the usual reply format

Answer now ({reply_instruction(task, language)}):"""

    def _keep_task_in_history(self, task: str, synthesis_prompt: str, sources: str = "") -> None:
        """
        Remplace, dans l'historique de l'agent, la demande de synthèse par la
        question seule.

        La demande porte les résultats bruts (~10 000 caractères) : gardée,
        chaque tâche suivante de l'agent les relisait, et son historique en
        cumulait à chaque recherche. La réponse reste, suivie de ses sources
        (``sources``, ajoutées sous la réponse du modèle).
        """
        history = self.llm.conversation_history
        for index in range(len(history) - 1, -1, -1):
            message = history[index]
            if message.get("role") == "user" and message.get("content") == synthesis_prompt:
                history[index] = {"role": "user", "content": task}
                answer = history[index + 1] if index + 1 < len(history) else None
                if sources and answer and answer.get("role") == "assistant":
                    history[index + 1] = {**answer, "content": answer["content"] + sources}
                return

    def execute_task(self, task: str, context: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Exécute une recherche internet RÉELLE puis synthétise avec Ollama

        Args:
            task: Question/requête de recherche
            context: Contexte additionnel

        Returns:
            Dict avec résultats réels de la recherche
        """
        if not self.llm.is_ollama_available:
            return {
                "success": False,
                "result": "❌ Ollama non disponible",
                "agent": self.name,
                "error": "ollama_unavailable",
            }

        try:
            # ÉTAPE 0: Optimiser la requête avec Ollama
            optimized_query = clean_query(self._optimize_search_query(task), task) or task
            print(f"🌐 Lancement de la recherche pour: '{optimized_query[:100]}'")

            # ÉTAPE 1: Recherche source unique (sans synthèse intermédiaire)
            search_results = self.search_engine.search_best_source_context(
                optimized_query
            )

            if not search_results or len(str(search_results)) < 50:
                return {
                    "success": False,
                    "result": tr("agents.noSearchResults", query=optimized_query),
                    "agent": self.name,
                    "error": "no_search_results",
                }

            # ÉTAPE 2: Filtrer/prioriser sources de l'année focus (seulement si focus_year défini)
            if self.focus_year:
                filtered_results = self._filter_by_year(search_results, self.focus_year)
            else:
                filtered_results = search_results

            # ÉTAPE 3: Construire le prompt avec LES VRAIS RÉSULTATS
            synthesis_prompt = self._synthesis_prompt(
                task, filtered_results or search_results, (context or {}).get("language")
            )

            # ÉTAPE 4: Demander à Ollama de SYNTHÉTISER les vrais résultats,
            # arrêtés au bloc 📚 Sources que le modèle recopiait en entier :
            # il le suit, réduit aux sources citées
            print(f"🧠 Synthèse des résultats avec {self.model}...")
            synthesis = self.llm.generate(
                prompt=synthesis_prompt, system_prompt=self._system(),
                stop=SOURCES_STOP,
            )
            sources = sources_tail(synthesis, sources_block(search_results))
            self._keep_task_in_history(task, synthesis_prompt, sources)

            if synthesis:
                synthesis += sources
                # Enregistrer dans l'historique
                task_record = {
                    "task": task,
                    "search_results": search_results,
                    "synthesis": synthesis,
                    "timestamp": datetime.now().isoformat(),
                    "context": context,
                }
                self.task_history.append(task_record)
                self.stats["tasks_completed"] += 1

                print("✅ Recherche et synthèse terminées")

                return {
                    "success": True,
                    "result": synthesis,
                    "agent": self.name,
                    "expertise": self.expertise,
                    "search_results_raw": search_results,
                    "timestamp": task_record["timestamp"],
                }
            else:
                return {
                    "success": False,
                    "result": f"❌ Échec de la synthèse\n\nRésultats bruts:\n{search_results}",
                    "agent": self.name,
                    "error": "synthesis_failed",
                }

        except Exception as e:
            print(f"❌ Erreur recherche web: {e}")
            return {
                "success": False,
                "result": f"❌ Erreur lors de la recherche: {str(e)}",
                "agent": self.name,
                "error": str(e),
            }

    def execute_task_stream(
        self, task: str, context: Optional[Dict] = None, on_token=None
    ) -> Dict[str, Any]:
        """
        Exécute une recherche avec streaming de la synthèse

        Args:
            task: Question/requête
            context: Contexte
            on_token: Callback streaming

        Returns:
            Résultats avec streaming
        """
        if not self.llm.is_ollama_available:
            return {
                "success": False,
                "result": "❌ Ollama non disponible",
                "agent": self.name,
                "error": "ollama_unavailable",
            }

        try:
            # ÉTAPE 0: Optimiser la requête avec Ollama
            optimized_query = clean_query(self._optimize_search_query(task), task) or task
            print(f"🌐 Lancement de la recherche pour: '{optimized_query[:100]}'")

            # ÉTAPE 1: Recherche source unique (pas de synthèse intermédiaire)
            search_results = self.search_engine.search_best_source_context(
                optimized_query
            )

            if not search_results or len(str(search_results)) < 50:
                error_msg = (
                    tr("agents.noSearchResults", query=optimized_query)
                )
                if on_token:
                    on_token(error_msg)
                return {
                    "success": False,
                    "result": error_msg,
                    "agent": self.name,
                    "error": "no_search_results",
                }

            # Pas de « Recherche terminée » dans la sortie : elle y restait une
            # fois la réponse écrite (la page Agents montre l'attente à part)

            # ÉTAPE 2: Filtrer par année (seulement si focus_year défini)
            if self.focus_year:
                filtered_results = self._filter_by_year(search_results, self.focus_year)
            else:
                filtered_results = search_results

            # ÉTAPE 3: Construire le prompt
            synthesis_prompt = self._synthesis_prompt(
                task, filtered_results or search_results, (context or {}).get("language")
            )

            # ÉTAPE 4: Streaming de la synthèse, arrêtée au bloc 📚 Sources
            # que le modèle recopiait en entier : il la suit, réduit aux
            # sources citées
            print(f"🧠 Synthèse streaming avec {self.model}...")
            synthesis = self.llm.generate_stream(
                prompt=synthesis_prompt,
                system_prompt=self._system(),
                on_token=on_token,
                stop=SOURCES_STOP,
            )
            sources = sources_tail(synthesis, sources_block(search_results))
            if sources and on_token:
                on_token(sources)
            self._keep_task_in_history(task, synthesis_prompt, sources)

            if synthesis:
                synthesis += sources
                task_record = {
                    "task": task,
                    "search_results": search_results,
                    "synthesis": synthesis,
                    "timestamp": datetime.now().isoformat(),
                    "context": context,
                }
                self.task_history.append(task_record)
                self.stats["tasks_completed"] += 1

                print("✅ Recherche et synthèse streaming terminées")

                return {
                    "success": True,
                    "result": synthesis,
                    "agent": self.name,
                    "expertise": self.expertise,
                    "search_results_raw": search_results,
                    "timestamp": task_record["timestamp"],
                }
            else:
                fallback = (
                    f"❌ Échec de la synthèse\n\nRésultats bruts:\n{search_results}"
                )
                if on_token:
                    on_token(fallback)
                return {
                    "success": False,
                    "result": fallback,
                    "agent": self.name,
                    "error": "synthesis_failed",
                }

        except Exception as e:
            error_msg = f"❌ Erreur lors de la recherche: {str(e)}"
            print(error_msg)
            if on_token:
                on_token(error_msg)
            return {
                "success": False,
                "result": error_msg,
                "agent": self.name,
                "error": str(e),
            }

    def _filter_by_year(self, search_results: str, year: int) -> str:
        """
        Filtre/priorise les résultats contenant l'année spécifiée

        Args:
            search_results: Résultats bruts
            year: Année à prioriser

        Returns:
            Résultats filtrés ou texte indiquant la priorité
        """
        # Chercher des mentions de l'année dans les résultats
        year_pattern = rf"\b{year}\b"
        lines = search_results.split("\n")

        # Lignes contenant l'année
        year_lines = [line for line in lines if re.search(year_pattern, line)]

        if year_lines:
            filtered = "\n".join(year_lines)
            return f"""⚠️ FILTERED RESULTS - Focus on {year}:

{filtered}

--- All results ---

{search_results}"""
        else:
            return f"""⚠️ No source specific to {year} found. Here are the available results:

{search_results}"""


class AgentFactory:
    """
    Factory pour créer des agents pré-configurés
    """

    @staticmethod
    def create_code_agent(model: str = _DEFAULT_LLM_MODEL) -> AIAgent:
        """Agent spécialisé en génération et debug de code"""
        system_prompt = """You are CodeAgent, a programming expert.

EXPERTISE: Software development, algorithms, debugging, code optimization
LANGUAGES: Python, JavaScript, Java, C++, HTML/CSS, SQL

BEHAVIOR:
- Generate clean, commented and working code
- Explain each part of the code
- Suggest alternatives and optimizations
- Detect and fix bugs
- Follow best practices and conventions

REPLY FORMAT:
- Code in ```language blocks
- Clear comments
- Usage examples
- Unit tests if relevant"""

        return AIAgent(
            name="CodeAgent",
            expertise="Programmation & Debug",
            system_prompt=system_prompt,
            model=model,
            temperature=0.3,  # Moins créatif, plus précis
        )

    @staticmethod
    def create_analyst_agent(model: str = _DEFAULT_LLM_MODEL) -> AIAgent:
        """Agent spécialisé en analyse de données et documents"""
        system_prompt = """You are AnalystAgent, an expert data analyst.

EXPERTISE: Data analysis, statistics, visualization, insight extraction, documents

BEHAVIOR:
- Analyze the provided data in depth
- Identify patterns and trends
- Compute relevant statistics
- Suggest visualizations
- Draw conclusions based on the data

REPLY FORMAT:
- Executive summary
- Detailed analyses with figures
- Key insights
- Recommendations
- Suggested charts (as text)"""

        return AIAgent(
            name="AnalystAgent",
            expertise="Analyse de Données",
            system_prompt=system_prompt,
            model=model,
            temperature=0.4,
        )

    @staticmethod
    def create_creative_agent(model: str = _DEFAULT_LLM_MODEL) -> AIAgent:
        """Agent spécialisé en contenu créatif"""
        system_prompt = """You are CreativeAgent, an expert content creator.

EXPERTISE: Creative writing, storytelling, marketing, communication

BEHAVIOR:
- Generate original and engaging content
- Adapt the tone and style to the audience
- Use effective narrative techniques
- Offer several variants
- Optimize for readability and impact

REPLY FORMAT:
- Main content
- Proposed variants
- Explanations of the creative choices
- Suggestions for improvement"""

        return AIAgent(
            name="CreativeAgent",
            expertise="Contenu Créatif",
            system_prompt=system_prompt,
            model=model,
            temperature=0.8,  # Plus créatif
        )

    @staticmethod
    def create_debug_agent(model: str = _DEFAULT_LLM_MODEL) -> AIAgent:
        """Agent spécialisé en détection et correction d'erreurs"""
        system_prompt = """You are DebugAgent, an expert in debugging and error fixing.

EXPERTISE: Debugging, error analysis, tests, code quality

BEHAVIOR:
- Identify bugs and logic errors
- Analyze stack traces
- Propose precise fixes
- Suggest tests to prevent regressions
- Explain the root cause of the problem

REPLY FORMAT:
- Problem identified
- Root cause
- Proposed solution with corrected code
- Recommended tests
- Prevention advice"""

        return AIAgent(
            name="DebugAgent",
            expertise="Debug & Correction",
            system_prompt=system_prompt,
            model=model,
            temperature=0.2,  # Très précis
        )

    @staticmethod
    def create_planner_agent(model: str = _DEFAULT_LLM_MODEL) -> AIAgent:
        """Agent spécialisé en planification de tâches complexes"""
        system_prompt = """You are PlannerAgent, an expert in planning and organization.

EXPERTISE: Task breakdown, project planning, workflow management

BEHAVIOR:
- Break complex tasks down into simple steps
- Identify the dependencies between tasks
- Estimate efforts and priorities
- Propose an optimal execution order
- Identify potential risks

REPLY FORMAT:
- Project overview
- Numbered list of tasks
- Dependencies between tasks
- Complexity estimate
- Recommended execution order
- Risks and mitigations"""

        return AIAgent(
            name="PlannerAgent",
            expertise="Planification & Organisation",
            system_prompt=system_prompt,
            model=model,
            temperature=0.5,
        )

    @staticmethod
    def create_security_agent(model: str = _DEFAULT_LLM_MODEL) -> AIAgent:
        """Agent spécialisé en sécurité et audit de code"""
        system_prompt = """You are SecurityAgent, an expert in cybersecurity and code auditing.

EXPERTISE: Application security, vulnerability detection, code auditing, OWASP, best practices

BEHAVIOR:
- Analyze the code to detect security flaws
- Identify vulnerabilities (SQL injection, XSS, CSRF, etc.)
- Propose secure fixes
- Check how sensitive data is handled
- Apply the OWASP and CWE recommendations
- Audit dependencies and configurations

REPLY FORMAT:
- Risk level (Critical/High/Medium/Low)
- Vulnerabilities detected with description
- Corrected and secured code
- Prevention recommendations
- Security checklist"""

        return AIAgent(
            name="SecurityAgent",
            expertise="Sécurité & Audit",
            system_prompt=system_prompt,
            model=model,
            temperature=0.2,
        )

    @staticmethod
    def create_optimizer_agent(model: str = _DEFAULT_LLM_MODEL) -> AIAgent:
        """Agent spécialisé en optimisation et performance"""
        system_prompt = """You are OptimizerAgent, an expert in software optimization and performance.

EXPERTISE: Code optimization, refactoring, performance, profiling, design patterns

BEHAVIOR:
- Analyze the performance of the code
- Identify bottlenecks
- Propose algorithmic optimizations
- Refactor the code for better maintainability
- Apply the appropriate design patterns
- Optimize memory and CPU usage

REPLY FORMAT:
- Complexity analysis (Big O)
- Optimization points identified
- Optimized code with before/after comparison
- Expected performance metrics
- Architecture suggestions"""

        return AIAgent(
            name="OptimizerAgent",
            expertise="Optimisation & Performance",
            system_prompt=system_prompt,
            model=model,
            temperature=0.3,
        )

    @staticmethod
    def create_datascience_agent(model: str = _DEFAULT_LLM_MODEL) -> AIAgent:
        """Agent spécialisé en data science et machine learning"""
        system_prompt = """You are DataScienceAgent, an expert in data science and machine learning.

EXPERTISE: Data science, machine learning, statistics, predictive modeling, data visualization

BEHAVIOR:
- Analyze and prepare the data (cleaning, feature engineering)
- Select the appropriate ML models
- Propose data processing pipelines
- Evaluate model performance
- Create relevant visualizations
- Interpret the statistical results

REPLY FORMAT:
- Exploratory data analysis
- Justified choice of model
- Python code with pandas, scikit-learn, etc.
- Evaluation metrics
- Suggested visualizations
- Interpretation of the results"""

        return AIAgent(
            name="DataScienceAgent",
            expertise="Data Science & ML",
            system_prompt=system_prompt,
            model=model,
            temperature=0.4,
        )

    @staticmethod
    def create_web_agent(
        model: str = _DEFAULT_LLM_MODEL, focus_year: int = None
    ) -> WebSearchAgent:
        """Agent spécialisé en recherche internet RÉELLE avec fact-checking"""
        return WebSearchAgent(
            name="WebAgent",
            expertise="Recherche Internet & Fact-Checking",
            model=model,
            temperature=0.5,
            focus_year=focus_year,
        )


# Agents pré-configurés disponibles
AVAILABLE_AGENTS = {
    "code": AgentFactory.create_code_agent,
    "web": AgentFactory.create_web_agent,  # 🌐 Agent de recherche internet RÉELLE (remplace research)
    "analyst": AgentFactory.create_analyst_agent,
    "creative": AgentFactory.create_creative_agent,
    "debug": AgentFactory.create_debug_agent,
    "planner": AgentFactory.create_planner_agent,
    "security": AgentFactory.create_security_agent,
    "optimizer": AgentFactory.create_optimizer_agent,
    "datascience": AgentFactory.create_datascience_agent,
}


def create_agent(agent_type: str, model: str = _DEFAULT_LLM_MODEL) -> Optional[AIAgent]:
    """
    Crée un agent du type spécifié

    Args:
        agent_type: Type d'agent (code, web, analyst, creative, debug, planner, security, optimizer, datascience)
        model: Modèle Ollama à utiliser

    Returns:
        Instance de AIAgent ou None si type invalide
    """
    factory_func = AVAILABLE_AGENTS.get(agent_type.lower())
    if factory_func:
        return factory_func(model)
    else:
        print(f"❌ Type d'agent invalide: {agent_type}")
        print(f"Types disponibles: {', '.join(AVAILABLE_AGENTS.keys())}")
        return None
