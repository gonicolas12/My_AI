"""
My Personal AI - IA Locale Complète
Point d'entrée principal de l'application
"""

import asyncio
import argparse
import signal
import sys
import os
import logging
import threading
import traceback
from pathlib import Path

# Ajout du répertoire courant au path Python
sys.path.insert(0, str(Path(__file__).parent))

if __name__ == "__main__":
    # Python 3.11 à 3.14 (3.12 sur Mac Intel) : vérifié avant toute installation,
    # pour un message clair plutôt qu'un échec de pip (cf. utils/python_version.py).
    # Sans le correctif de sécurité de sa branche, un avertissement seulement
    from utils.python_version import check_python_version

    check_python_version()

    # Paquets ajoutés à requirements.txt depuis le dernier lancement (git pull) :
    # installés avant les imports qui en ont besoin
    from utils.requirements_sync import sync_requirements

    sync_requirements()

# Permettre à Ollama de traiter plusieurs requêtes en parallèle
os.environ.setdefault("OLLAMA_NUM_PARALLEL", "4")

# Initialiser le stack reseau/proxy avant les imports applicatifs.
try:
    from core.network import configure_network_environment

    configure_network_environment()
except Exception:
    pass

from interfaces.cli import CLIInterface  # pylint: disable=wrong-import-position
from interfaces.onboarding import sync_custom_model  # pylint: disable=wrong-import-position
from core.ai_engine import AIEngine  # pylint: disable=ungrouped-imports wrong-import-position
from core.passage_embeddings import prefetch_in_background  # pylint: disable=wrong-import-position
from utils.logger import setup_logger  # pylint: disable=wrong-import-position


def parse_arguments():
    """
    Parse les arguments de ligne de commande

    Returns:
        Arguments parsés
    """
    parser = argparse.ArgumentParser(
        description="My Personal AI - IA locale complète",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemples d'utilisation:
  python main.py                           # Lance l'interface CLI interactive
  python main.py --mode cli                # Lance l'interface CLI
  python main.py --mode gui                # Lance l'interface graphique
  python main.py chat "Bonjour l'IA"       # Requête directe
  python main.py status                     # Affiche le statut
  python main.py --help                     # Affiche cette aide

Mode interactif:
  Une fois lancé, tapez 'aide' pour voir toutes les commandes disponibles.
        """,
    )

    parser.add_argument(
        "--mode",
        choices=["cli", "gui", "headless"],
        default="cli",
        help="Mode d'interface (défaut: cli)",
    )

    parser.add_argument(
        "--stealth",
        action="store_true",
        help="Mode discret : supprime fenêtres desktop, notifications OS et sortie audio hôte",
    )

    parser.add_argument(
        "--no-tunnel",
        action="store_true",
        help="En mode headless, démarre le Relay local sans ouvrir de tunnel externe",
    )

    parser.add_argument(
        "--config", type=str, help="Fichier de configuration personnalisé"
    )

    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Mode verbeux (plus de logs)"
    )

    parser.add_argument(
        "--quiet", "-q", action="store_true", help="Mode silencieux (moins de logs)"
    )

    # Sous-commandes
    subparsers = parser.add_subparsers(dest="command", help="Commandes disponibles")

    # Commande chat
    chat_parser = subparsers.add_parser("chat", help="Envoi d'une requête directe")
    chat_parser.add_argument("query", help="Requête à envoyer à l'IA")

    # Commande status
    subparsers.add_parser("status", help="Affiche le statut de l'IA")

    # Commande file
    file_parser = subparsers.add_parser("file", help="Traite un fichier")
    file_parser.add_argument(
        "action", choices=["read", "analyze"], help="Action à effectuer"
    )
    file_parser.add_argument("path", help="Chemin vers le fichier")

    # Commande generate
    gen_parser = subparsers.add_parser("generate", help="Génère du contenu")
    gen_parser.add_argument(
        "type", choices=["code", "document"], help="Type de contenu"
    )
    gen_parser.add_argument("description", help="Description du contenu à générer")
    gen_parser.add_argument("--output", "-o", help="Fichier de sortie")

    return parser.parse_args()


async def handle_chat_command(query: str):
    """
    Traite une commande chat directe

    Args:
        query: Requête utilisateur
    """
    try:
        print("🔄 Initialisation de l'IA...")
        ai_engine = AIEngine()

        print(f"🤔 Traitement de: {query}")
        response = await ai_engine.process_query(query)

        print("\\n💡 Réponse:")
        print("-" * 40)

        if response.get("success"):
            response_type = response.get("type", "unknown")

            if response_type == "conversation":
                print(response.get("message", "Pas de réponse"))
            elif response_type == "code_generation":
                print("📝 Code généré:")
                print("```")
                print(response.get("code", "Pas de code"))
                print("```")
            else:
                print(response.get("message", "Réponse reçue"))
        else:
            print(f"❌ Erreur: {response.get('message', 'Erreur inconnue')}")

    except (OSError, ValueError) as e:
        print(f"❌ Erreur: {e}")
        sys.exit(1)


async def handle_status_command():
    """
    Affiche le statut de l'IA
    """
    try:
        print("🔄 Vérification du statut...")
        ai_engine = AIEngine()
        status = ai_engine.get_status()

        print("\\n📊 STATUT DE L'IA:")
        print("-" * 30)
        print(f"🚀 Moteur: {status.get('engine', 'Inconnu')}")

        llm_status = status.get("llm_status", {})
        if isinstance(llm_status, dict):
            print(f"🧠 Backend actif: {llm_status.get('active_backend', 'Aucun')}")
            print(
                f"🔌 Backends disponibles: {', '.join(llm_status.get('available_backends', []))}"
            )

            backend_info = llm_status.get("backend_info", {})
            for name, info in backend_info.items():
                available = "✅" if info.get("available") else "❌"
                print(f"   {available} {name}: {info.get('model', 'N/A')}")
        else:
            print(f"🧠 Statut LLM: {llm_status}")

    except (OSError, ValueError) as e:
        print(f"❌ Erreur: {e}")
        sys.exit(1)


async def handle_file_command(action: str, file_path: str):
    """
    Traite une commande de fichier

    Args:
        action: Action à effectuer
        file_path: Chemin du fichier
    """
    try:
        ai_engine = AIEngine()

        if action == "read":
            query = f"Lis le fichier {file_path} et résume son contenu"
        elif action == "analyze":
            query = f"Analyse le fichier {file_path} en détail"
        else:
            print(f"❌ Action inconnue: {action}")
            return

        print(f"🔄 {action.capitalize()} du fichier: {file_path}")
        response = await ai_engine.process_query(query)

        if response.get("success"):
            print("\\n📁 Résultat:")
            print("-" * 40)
            print(response.get("message", "Traitement effectué"))
        else:
            print(f"❌ Erreur: {response.get('message', 'Erreur inconnue')}")

    except (OSError, ValueError) as e:
        print(f"❌ Erreur: {e}")
        sys.exit(1)


async def handle_generate_command(
    gen_type: str, description: str, output_file: str = None
):
    """
    Traite une commande de génération

    Args:
        gen_type: Type de génération
        description: Description du contenu
        output_file: Fichier de sortie optionnel
    """
    try:
        ai_engine = AIEngine()

        if gen_type == "code":
            query = f"Génère du code pour: {description}"
        elif gen_type == "document":
            query = f"Crée un document sur: {description}"
        else:
            print(f"❌ Type de génération inconnu: {gen_type}")
            return

        print(f"🔄 Génération de {gen_type}: {description}")
        response = await ai_engine.process_query(query)

        if response.get("success"):
            print(f"\\n🎉 {gen_type.capitalize()} généré!")
            print("-" * 40)

            if gen_type == "code":
                code = response.get("code", "")
                if output_file:
                    with open(output_file, "w", encoding="utf-8") as f:
                        f.write(code)
                    print(f"💾 Code sauvé dans: {output_file}")
                else:
                    print("📝 Code généré:")
                    print("```")
                    print(code)
                    print("```")
            else:
                print(response.get("message", "Génération effectuée"))
        else:
            print(f"❌ Erreur: {response.get('message', 'Erreur inconnue')}")

    except (OSError, ValueError) as e:
        print(f"❌ Erreur: {e}")
        sys.exit(1)


def apply_stealth_environment() -> None:
    """Configure environment variables for headless/stealth execution (no desktop UI/audio/toasts)."""
    os.environ.pop("DISPLAY", None)
    os.environ.pop("WAYLAND_DISPLAY", None)
    os.environ["MY_AI_HEADLESS"] = "1"
    os.environ["MY_AI_STEALTH"] = "1"


def run_headless_mode(args) -> None:
    """Run My_AI as a headless Relay daemon without opening any desktop window."""
    apply_stealth_environment()
    from relay.relay_server import RelayServer  # pylint: disable=import-outside-toplevel

    prefetch_in_background()
    sync_custom_model()

    ai_engine = AIEngine()
    relay = RelayServer(ai_engine=ai_engine)
    start_tunnel = not getattr(args, "no_tunnel", False)
    relay.start(start_tunnel=start_tunnel)

    stop_event = threading.Event()

    def _handle_sig(_signum, _frame):
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_sig)
        except Exception:
            pass

    port = getattr(relay, "_port", 8765)
    access_code = getattr(getattr(relay, "_access", None), "code", None)
    print(f"🕶️  [Headless] My_AI Relay running on http://127.0.0.1:{port} (stealth=ON, tunnel={start_tunnel})")
    if access_code:
        print(f"🔑 [Headless] Access code: {access_code}")
    try:
        while not stop_event.wait(1.0):
            pass
    finally:
        relay.stop()


def handle_gui_command():
    """
    Lance l'interface graphique : la fenêtre de l'interface web.

    Chemin portable (Windows / macOS / Linux) équivalent à launch_unified.py,
    sans la configuration Ollama que ce dernier effectue : ni redémarrage
    d'Ollama, ni placement du modèle. La fenêtre fait les autres étapes du
    lancement sur son écran de chargement.
    """
    try:
        # pylint: disable=import-outside-toplevel
        import launch_unified
        from interfaces.desktop.lifecycle import run_desktop, without_ollama_setup
    except ImportError as e:
        print(f"❌ Interface graphique indisponible: {e}")
        print()
        print("🔧 Solutions possibles:")
        print("   1. Installez les dépendances: pip install -r requirements.txt")
        print("   2. Repliez-vous sur le mode CLI: python main.py --mode cli")
        sys.exit(1)

    try:
        run_desktop(without_ollama_setup(launch_unified))
    except (RuntimeError, OSError, AttributeError) as e:
        print(f"❌ Erreur lors du lancement de l'interface: {e}")
        print("💡 Repli possible: python main.py --mode cli")
        sys.exit(1)
    # Comme launch_unified.py : rien ne retient le processus (fils du serveur, des tunnels…)
    os._exit(0)


def setup_logging(verbose: bool = False, quiet: bool = False):
    """
    Configure le logging selon les options

    Args:
        verbose: Mode verbeux
        quiet: Mode silencieux
    """

    if quiet:
        level = logging.ERROR
    elif verbose:
        level = logging.DEBUG
    else:
        level = logging.INFO

    setup_logger("MyAI", level)


def print_banner():
    """
    Affiche la bannière de l'application
    """
    banner = """
╔══════════════════════════════════════════════════════════════╗
║                    🤖 MY PERSONAL AI 🤖                      ║
║                                                              ║
║            IA Locale Complète - Version 1.0                 ║
║        Répondre, Lire, Générer, Analyser - Tout Local!     ║
╚══════════════════════════════════════════════════════════════╝
    """
    print(banner)


async def main():
    """
    Fonction principale de l'application
    """
    try:
        args = parse_arguments()

        if getattr(args, "stealth", False):
            apply_stealth_environment()

        # Configuration du logging
        setup_logging(args.verbose, args.quiet)

        # Affichage de la bannière si mode interactif
        if not args.command:
            print_banner()

        # Traitement des commandes
        if args.command == "chat":
            await handle_chat_command(args.query)

        elif args.command == "status":
            await handle_status_command()

        elif args.command == "file":
            await handle_file_command(args.action, args.path)

        elif args.command == "generate":
            await handle_generate_command(args.type, args.description, args.output)

        else:
            if args.mode == "cli":
                # Mode interactif : modèle multilingue des longs documents téléchargé
                # en arrière-plan s'il manque
                prefetch_in_background()
                # Modèle 'my_ai' recréé si le Modelfile a changé depuis sa création
                sync_custom_model()
                cli = CLIInterface()
                await cli.run()
            elif args.mode == "gui":
                # La fenêtre fait ces deux étapes sur son écran de chargement
                handle_gui_command()
            elif args.mode == "headless":
                run_headless_mode(args)
            else:
                print(f"❌ Mode inconnu: {args.mode}")
                sys.exit(1)

    except KeyboardInterrupt:
        print("\\n\\n👋 Interruption utilisateur. Au revoir!")
    except (OSError, ValueError) as e:
        print(f"\\n❌ Erreur critique: {e}")

        traceback.print_exc()
        sys.exit(1)


# CORRECTION : Fonction pour compatibilité avec le launcher
def main_sync():
    """
    Fonction main synchrone pour compatibilité avec le launcher
    """
    return asyncio.run(main())


# Fonction d'entrée alternative pour l'import direct
def cli_main():
    """Point d'entrée pour le CLI depuis le launcher"""
    return main_sync()


if __name__ == "__main__":
    main_sync()
