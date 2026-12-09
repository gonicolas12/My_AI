"""
Agent Orchestrator - Coordonne les agents IA pour des tâches complexes
Permet la collaboration entre plusieurs agents
"""

from typing import Dict, List, Optional, Any
from datetime import datetime
import json

from models.ai_agents import AIAgent, create_agent, AVAILABLE_AGENTS
from core.i18n import tr
from core.language_detector import reply_language

# ── Modèle par défaut (lu depuis config.yaml → llm.local.default_model) ────────────
try:
    from core.config import get_default_model as _cfg_default_model
    _DEFAULT_LLM_MODEL: str = str(_cfg_default_model())
except Exception:
    _DEFAULT_LLM_MODEL: str = "qwen3.5:4b"


class AgentOrchestrator:
    """
    Orchestrateur qui coordonne plusieurs agents IA
    pour résoudre des tâches complexes
    """

    def __init__(self, model: str = _DEFAULT_LLM_MODEL):
        """
        Initialise l'orchestrateur

        Args:
            model: Modèle Ollama à utiliser pour tous les agents
        """
        self.model = model
        self.agents: Dict[str, AIAgent] = {}
        self.task_history: List[Dict[str, Any]] = []

        print("🎯 Agent Orchestrator initialisé")

    def get_or_create_agent(self, agent_type: str) -> Optional[AIAgent]:
        """
        Récupère un agent existant ou en crée un nouveau

        Args:
            agent_type: Type d'agent

        Returns:
            Instance de AIAgent ou None
        """
        if agent_type not in self.agents:
            agent = create_agent(agent_type, self.model)
            if agent:
                self.agents[agent_type] = agent
                return agent
            return None
        return self.agents[agent_type]

    def execute_single_task(
        self, agent_type: str, task: str, context: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Exécute une tâche avec un seul agent

        Args:
            agent_type: Type d'agent à utiliser
            task: Description de la tâche
            context: Contexte additionnel

        Returns:
            Résultat de l'agent
        """
        print(f"\n🎯 Tâche simple: {agent_type}")
        print(f"📋 {task[:100]}...")

        agent = self.get_or_create_agent(agent_type)
        if not agent:
            return {
                "success": False,
                "error": f"Agent type '{agent_type}' invalide",
                "available_agents": list(AVAILABLE_AGENTS.keys()),
            }

        # Exécuter la tâche
        result = agent.execute_task(task, context)

        # Enregistrer dans l'historique
        self._record_task(agent_type, task, result)

        return result

    def execute_single_task_stream(
        self, agent_type: str, task: str, context: Optional[Dict] = None, on_token=None
    ) -> Dict[str, Any]:
        """
        Exécute une tâche avec un seul agent en mode streaming

        Args:
            agent_type: Type d'agent à utiliser
            task: Description de la tâche
            context: Contexte additionnel
            on_token: Callback pour affichage progressif

        Returns:
            Résultat de l'agent
        """
        print(f"\n🎯 Tâche simple: {agent_type}")
        print(f"📋 {task[:100]}...")

        agent = self.get_or_create_agent(agent_type)
        if not agent:
            return {
                "success": False,
                "error": f"Agent type '{agent_type}' invalide",
                "available_agents": list(AVAILABLE_AGENTS.keys()),
            }

        # Exécuter la tâche avec streaming
        result = agent.execute_task_stream(task, context, on_token)

        # Enregistrer dans l'historique
        self._record_task(agent_type, task, result)

        return result

    def execute_multi_agent_task(
        self, task_description: str, workflow: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Exécute une tâche complexe avec plusieurs agents en séquence

        Args:
            task_description: Description générale de la tâche
            workflow: Liste de steps [{"agent": "type", "task": "description", "pass_result": bool}]

        Returns:
            Résultats agrégés de tous les agents

        Example:
            workflow = [
                {"agent": "planner", "task": "Planifie le développement d'une API REST", "pass_result": True},
                {"agent": "code", "task": "Génère le code selon le plan", "pass_result": True},
                {"agent": "debug", "task": "Vérifie et corrige le code", "pass_result": False}
            ]
        """
        print(f"\n🎯 Tâche Multi-Agent: {task_description}")
        print(f"👥 Agents impliqués: {len(workflow)}")

        results = []
        # Langue des réponses : celle de la tâche de l'utilisateur (les tâches des
        # étapes de WorkflowTemplates sont écrites en anglais pour le modèle),
        # sinon la langue par défaut des Réglages
        context = {"original_task": task_description,
                   "language": reply_language(task_description)}

        for step_idx, step in enumerate(workflow, 1):
            agent_type = step["agent"]
            task = step["task"]
            pass_result = step.get("pass_result", False)

            print(f"\n--- Étape {step_idx}/{len(workflow)}: {agent_type.upper()} ---")

            # Si pass_result=True, inclure le résultat précédent dans le contexte
            if pass_result and results:
                previous_result = results[-1]
                context["previous_step"] = {
                    "agent": previous_result["agent"],
                    "result": previous_result.get("result", ""),
                }

            # Exécuter la tâche
            result = self.execute_single_task(agent_type, task, context)
            results.append(result)

            # Si une étape échoue, on peut choisir de continuer ou arrêter
            if not result.get("success"):
                print(f"⚠️ Étape {step_idx} échouée, poursuite du workflow...")

        # Enregistrer dans l'historique
        self._record_multi_agent_task(task_description, workflow, results)

        return {
            "success": True,
            "task_description": task_description,
            "workflow": workflow,
            "results": results,
            "summary": self._generate_summary(results),
            "timestamp": datetime.now().isoformat(),
        }

    def execute_multi_agent_task_stream(
        self,
        task_description: str,
        workflow: List[Dict[str, Any]],
        on_step_start=None,
        on_token=None,
        on_step_complete=None,
        on_should_stop=None,
    ) -> Dict[str, Any]:
        """
        Exécute une tâche complexe avec plusieurs agents en séquence avec streaming

        Args:
            task_description: Description générale de la tâche
            workflow: Liste de steps [{"agent": "type", "task": "description", "pass_result": bool}]
            on_step_start: Callback appelé au début de chaque étape (step_idx, agent_type, task)
            on_token: Callback pour chaque token généré
            on_step_complete: Callback appelé à la fin de chaque étape (step_idx, result)
            on_should_stop: Callback qui retourne True si le workflow doit être interrompu

        Returns:
            Résultats agrégés de tous les agents
        """
        print(f"\n🎯 Tâche Multi-Agent: {task_description}")
        print(f"👥 Agents impliqués: {len(workflow)}")

        results = []
        # Langue des réponses : celle de la tâche de l'utilisateur (les tâches des
        # étapes de WorkflowTemplates sont écrites en anglais pour le modèle),
        # sinon la langue par défaut des Réglages
        context = {"original_task": task_description,
                   "language": reply_language(task_description)}

        for step_idx, step in enumerate(workflow, 1):
            # Vérifier si on doit s'arrêter avant de commencer l'étape suivante
            if on_should_stop and on_should_stop():
                print(f"🛑 Workflow interrompu avant l'étape {step_idx}")
                break

            agent_type = step["agent"]
            task = step["task"]
            pass_result = step.get("pass_result", False)

            print(f"\n--- Étape {step_idx}/{len(workflow)}: {agent_type.upper()} ---")

            # Callback de début d'étape
            if on_step_start:
                on_step_start(step_idx, agent_type, task)

            # Si pass_result=True, inclure le résultat précédent dans le contexte
            if pass_result and results:
                previous_result = results[-1]
                context["previous_step"] = {
                    "agent": previous_result["agent"],
                    "result": previous_result.get("result", ""),
                }

            # Exécuter la tâche avec streaming
            result = self.execute_single_task_stream(agent_type, task, context, on_token)
            results.append(result)

            # Vérifier si on doit s'arrêter après l'exécution
            if on_should_stop and on_should_stop():
                print(f"🛑 Workflow interrompu après l'étape {step_idx}")
                break

            # Callback de fin d'étape
            if on_step_complete:
                on_step_complete(step_idx, result)

            # Si une étape échoue, on peut choisir de continuer ou arrêter
            if not result.get("success"):
                print(f"⚠️ Étape {step_idx} échouée, poursuite du workflow...")

        # Enregistrer dans l'historique
        self._record_multi_agent_task(task_description, workflow, results)

        return {
            "success": True,
            "task_description": task_description,
            "workflow": workflow,
            "results": results,
            "summary": self._generate_summary(results),
            "timestamp": datetime.now().isoformat(),
        }

    def execute_parallel_tasks(
        self, tasks: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Exécute plusieurs tâches en parallèle avec différents agents

        Args:
            tasks: Liste de tâches [{"agent": "type", "task": "description", "context": {...}}]

        Returns:
            Résultats de toutes les tâches
        """
        print(f"\n🎯 Tâches Parallèles: {len(tasks)} agents")

        results = []
        for task_spec in tasks:
            agent_type = task_spec["agent"]
            task = task_spec["task"]
            context = task_spec.get("context")

            result = self.execute_single_task(agent_type, task, context)
            results.append(result)

        return {
            "success": True,
            "parallel_execution": True,
            "tasks_count": len(tasks),
            "results": results,
            "summary": self._generate_summary(results),
            "timestamp": datetime.now().isoformat(),
        }

    def ask_agent(
        self, agent_type: str, question: str, context: Optional[Dict] = None
    ) -> str:
        """
        Interface simple pour poser une question à un agent

        Args:
            agent_type: Type d'agent
            question: Question à poser
            context: Contexte additionnel

        Returns:
            Réponse de l'agent (texte)
        """
        result = self.execute_single_task(agent_type, question, context)

        if result.get("success"):
            return result.get("result", "")
        else:
            return f"❌ Erreur: {result.get('error', 'Inconnue')}"

    def get_agent_stats(self, agent_type: Optional[str] = None) -> Dict[str, Any]:
        """
        Récupère les statistiques des agents

        Args:
            agent_type: Type d'agent spécifique, ou None pour tous

        Returns:
            Statistiques des agents
        """
        if agent_type:
            agent = self.agents.get(agent_type)
            if agent:
                return agent.get_stats()
            return {"error": f"Agent '{agent_type}' non trouvé"}
        else:
            return {
                agent_type: agent.get_stats()
                for agent_type, agent in self.agents.items()
            }

    def list_available_agents(self) -> List[str]:
        """Liste tous les types d'agents disponibles"""
        return list(AVAILABLE_AGENTS.keys())

    def list_active_agents(self) -> List[str]:
        """Liste les agents actuellement instanciés"""
        return list(self.agents.keys())

    def reset_agent(self, agent_type: str):
        """Réinitialise un agent spécifique"""
        if agent_type in self.agents:
            self.agents[agent_type].reset_history()
            print(f"✅ Agent {agent_type} réinitialisé")
        else:
            print(f"⚠️ Agent {agent_type} non trouvé")

    def reset_all_agents(self):
        """Réinitialise tous les agents"""
        for agent in self.agents.values():
            agent.reset_history()
        print("✅ Tous les agents réinitialisés")

    def execute_debate(
        self,
        agent_type_a: str,
        agent_type_b: str,
        topic: str,
        rounds: int = 3,
        on_token=None,
        on_round_start=None,
        on_should_stop=None,
    ) -> Dict[str, Any]:
        """
        Mode débat : deux agents discutent un sujet avec des perspectives opposées

        Args:
            agent_type_a: Premier agent (proposant)
            agent_type_b: Second agent (opposant)
            topic: Sujet du débat
            rounds: Nombre de tours de débat
            on_token: Callback pour chaque token généré
            on_round_start: Callback au début de chaque tour (round_num, agent_type)
            on_should_stop: Callback qui retourne True si le débat doit être interrompu

        Returns:
            Résultat du débat avec historique complet
        """
        print(f"\n🎭 Mode Débat: {agent_type_a} vs {agent_type_b}")
        print(f"📋 Sujet: {topic}")
        print(f"🔄 Tours: {rounds}")

        agent_a = self.get_or_create_agent(agent_type_a)
        agent_b = self.get_or_create_agent(agent_type_b)

        if not agent_a or not agent_b:
            missing = []
            if not agent_a:
                missing.append(agent_type_a)
            if not agent_b:
                missing.append(agent_type_b)
            return {
                "success": False,
                "error": tr("agents.invalidAgents", agents=", ".join(missing)),
                "available_agents": list(AVAILABLE_AGENTS.keys()),
            }

        # Les deux agents débattent dans la langue du sujet (sinon celle des Réglages)
        language = reply_language(topic)
        debate_history = []
        last_argument = ""

        for round_num in range(1, rounds + 1):
            if on_should_stop and on_should_stop():
                print(f"🛑 Débat interrompu au tour {round_num}")
                break

            # --- Agent A (proposant) ---
            if on_round_start:
                on_round_start(round_num, agent_type_a)

            if round_num == 1:
                prompt_a = (
                    f"Debate - You are the proponent. Topic: {topic}\n"
                    f"Present your opening argument in favor of your position."
                )
            else:
                prompt_a = (
                    f"Debate - Round {round_num}. The opponent replied:\n\n"
                    f"\"{last_argument}\"\n\n"
                    f"Respond to their arguments and strengthen your position."
                )

            context_a = {"debate_role": "proponent", "round": round_num, "topic": topic,
                         "language": language}
            result_a = self.execute_single_task_stream(agent_type_a, prompt_a, context_a, on_token)
            argument_a = result_a.get("result", "")
            debate_history.append({
                "round": round_num,
                "agent": agent_type_a,
                "role": "proposant",
                "argument": argument_a,
            })

            if on_should_stop and on_should_stop():
                break

            # --- Agent B (opposant) ---
            if on_round_start:
                on_round_start(round_num, agent_type_b)

            prompt_b = (
                f"Debate - You are the opponent. Topic: {topic}\n"
                f"The proponent argues:\n\n\"{argument_a}\"\n\n"
                f"Counter-argue and defend your opposing position."
            )

            context_b = {"debate_role": "opponent", "round": round_num, "topic": topic,
                         "language": language}
            result_b = self.execute_single_task_stream(agent_type_b, prompt_b, context_b, on_token)
            argument_b = result_b.get("result", "")
            last_argument = argument_b
            debate_history.append({
                "round": round_num,
                "agent": agent_type_b,
                "role": "opposant",
                "argument": argument_b,
            })

        # Enregistrer dans l'historique
        self.task_history.append({
            "type": "debate",
            "agents": [agent_type_a, agent_type_b],
            "topic": topic,
            "rounds_completed": len(debate_history) // 2,
            "timestamp": datetime.now().isoformat(),
        })

        return {
            "success": True,
            "mode": "debate",
            "topic": topic,
            "agents": {"proposant": agent_type_a, "opposant": agent_type_b},
            "rounds_completed": len(debate_history) // 2,
            "debate_history": debate_history,
            "timestamp": datetime.now().isoformat(),
        }

    def _record_task(self, agent_type: str, task: str, result: Dict[str, Any]):
        """Enregistre une tâche dans l'historique"""
        self.task_history.append(
            {
                "type": "single",
                "agent": agent_type,
                "task": task,
                "result": result,
                "timestamp": datetime.now().isoformat(),
            }
        )

    def _record_multi_agent_task(
        self, task_description: str, workflow: List[Dict], results: List[Dict]
    ):
        """Enregistre une tâche multi-agent dans l'historique"""
        self.task_history.append(
            {
                "type": "multi_agent",
                "task_description": task_description,
                "workflow": workflow,
                "results": results,
                "timestamp": datetime.now().isoformat(),
            }
        )

    def _generate_summary(self, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Génère un résumé des résultats"""
        successful = sum(1 for r in results if r.get("success"))
        failed = len(results) - successful

        return {
            "total_tasks": len(results),
            "successful": successful,
            "failed": failed,
            "success_rate": successful / len(results) if results else 0,
        }

    def get_orchestrator_stats(self) -> Dict[str, Any]:
        """Statistiques de l'orchestrateur"""
        return {
            "total_tasks": len(self.task_history),
            "active_agents": len(self.agents),
            "available_agent_types": len(AVAILABLE_AGENTS),
            "agents": list(self.agents.keys()),
        }

    def export_session(self, filepath: str):
        """Exporte la session (historique + stats) vers un fichier JSON"""
        session_data = {
            "orchestrator_stats": self.get_orchestrator_stats(),
            "agent_stats": self.get_agent_stats(),
            "task_history": self.task_history,
            "exported_at": datetime.now().isoformat(),
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(session_data, f, indent=2, ensure_ascii=False)

        print(f"✅ Session exportée: {filepath}")


# Workflows pré-configurés pour tâches courantes
class WorkflowTemplates:
    """Templates de workflows multi-agents courants"""

    @staticmethod
    def code_development(project_description: str) -> tuple[str, List[Dict]]:
        """Workflow complet de développement logiciel"""
        return (
            project_description,
            [
                {
                    "agent": "planner",
                    "task": f"Plan the development: {project_description}",
                    "pass_result": True,
                },
                {
                    "agent": "code",
                    "task": "Generate the code according to the plan",
                    "pass_result": True,
                },
                {
                    "agent": "debug",
                    "task": "Check and fix the generated code",
                    "pass_result": True,
                },
            ],
        )

    @staticmethod
    def research_and_document(topic: str) -> tuple[str, List[Dict]]:
        """Workflow de recherche et documentation"""
        return (
            f"Recherche et documentation sur: {topic}",
            [
                {
                    "agent": "web",
                    "task": f"In-depth research on: {topic}",
                    "pass_result": True,
                },
                {
                    "agent": "analyst",
                    "task": "Analyze the information gathered",
                    "pass_result": True,
                },
                {
                    "agent": "creative",
                    "task": "Write a clear, structured document",
                    "pass_result": False,
                },
            ],
        )

    @staticmethod
    def debug_and_fix(code: str, error: str) -> tuple[str, List[Dict]]:
        """Workflow de debug et correction"""
        return (
            "Debug et correction de code",
            [
                {
                    "agent": "debug",
                    "task": f"Analyze the error: {error}\nCode: {code[:500]}",
                    "pass_result": True,
                },
                {
                    "agent": "code",
                    "task": "Generate the corrected code",
                    "pass_result": False,
                },
            ],
        )
