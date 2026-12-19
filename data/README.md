# Dossier data/

Données locales de My_AI. L'appli crée tout ce qui s'y trouve, et git l'ignore, sauf les exemples du pipeline d'entraînement.

| Fichier ou dossier | Contenu |
|---|---|
| `workspaces/` | Workspaces : la conversation, les documents, les agents et les réglages de chaque session ; `folders.json`, les dossiers de conversations |
| `knowledge_base/` | Faits retenus par la mémoire (`facts.db`, SQLite) |
| `command_history.db` | Historique des requêtes (« Mes requêtes ») |
| `prompt_templates.json` | Bibliothèque de prompts et commandes `/` |
| `skills/` | Skills : un dossier par skill (son `SKILL.md` et ses fichiers), et `.skills.json` (identifiants, activé ou non, dates, origine) |
| `custom_agents.json` | Agents personnalisés |
| `agent_runs.json` | Les 50 dernières exécutions de la page Agents, rouvrables après un redémarrage |
| `scheduled_tasks.json`, `scheduler.lock` | Tâches planifiées, et le verrou de celui qui les exécute |
| `code_conversation.json` | Conversation Code (extension VS Code, page Code, vue Code du téléphone) |
| `mcp_servers.json` | Serveurs MCP réglés depuis le menu, clés et jetons compris |
| `mcp_oauth.json` | Jetons et inscriptions des connexions OAuth des serveurs MCP |
| `rlhf_feedback.db` | Notes données aux réponses (étoiles) |
| `web_cache/` | Cache des recherches web |
| `train.jsonl`, `train_feedback.jsonl`, `train_with_feedback.jsonl`, `metrics.json`, `report.json` | Exemples du pipeline d'entraînement et d'évaluation (`core/training_pipeline.py`, `core/evaluation.py`, `core/error_analysis.py`), suivis par git |

Ce dossier contient des données personnelles (conversations, mémoire, clés et jetons) : ne le partagez pas tel quel.
