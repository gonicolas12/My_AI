"""
Gestionnaire de workspaces et sessions pour My_AI
Regroupe conversation, documents, agents et parametres dans une unite nommee et sauvegardable.
"""

import json
import re
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from utils.logger import setup_logger

logger = setup_logger("session_manager")

# Dossiers de conversations : leur liste, a cote des dossiers des workspaces
_FOLDERS_FILE = "folders.json"


def _slugify(text: str) -> str:
    """
    Transforme un texte en slug URL-safe pour les noms de dossiers.

    Args:
        text: Texte a transformer

    Returns:
        Chaine slugifiee en minuscules, sans caracteres speciaux
    """
    text = text.lower().strip()
    text = re.sub(r"[àáâãäå]", "a", text)
    text = re.sub(r"[èéêë]", "e", text)
    text = re.sub(r"[ìíîï]", "i", text)
    text = re.sub(r"[òóôõö]", "o", text)
    text = re.sub(r"[ùúûü]", "u", text)
    text = re.sub(r"[ç]", "c", text)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    return text


def workspace_dir(root: Path, workspace_id: Any) -> Optional[Path]:
    """
    Dossier d'un workspace sous root, ou None si l'identifiant n'en designe pas un.

    Un identifiant valide est un nom de dossier simple, directement sous root :
    ni vide, ni "." ou "..", sans separateur (/ ou \\, sur tous les systemes),
    sans lecteur ni flux NTFS (:), sans caractere de controle. Le chemin resolu
    doit en plus avoir root pour parent exact : sous Windows, "...", ".. " ou
    ". ." designent root lui-meme (points et espaces finaux retires), et un
    lien qui mene ailleurs est ecarte aussi.

    Args:
        root: Repertoire racine des workspaces
        workspace_id: Identifiant a verifier (segment d'URL compris)

    Returns:
        root / workspace_id (que le dossier existe ou non), ou None si refuse
    """
    if not isinstance(workspace_id, str) or workspace_id in ("", ".", ".."):
        return None
    if any(char in "/\\:" or ord(char) < 32 for char in workspace_id):
        return None
    try:
        base = root.resolve()
        inside = (base / workspace_id).resolve().parent == base
    except (OSError, RuntimeError, ValueError):
        return None
    return root / workspace_id if inside else None


class SessionManager:
    """
    Gestionnaire de workspaces pour l'assistant IA local.

    Chaque workspace regroupe une conversation, des documents attaches,
    les agents actifs, les parametres et les metadonnees dans une unite
    nommee et persistee sur disque au format JSON.
    """

    def __init__(self, workspaces_dir: str = "data/workspaces") -> None:
        """
        Initialise le gestionnaire de sessions.

        Args:
            workspaces_dir: Chemin du repertoire racine des workspaces
        """
        self._workspaces_dir = Path(workspaces_dir)
        self._workspaces_dir.mkdir(parents=True, exist_ok=True)
        self._current_workspace_id: Optional[str] = None
        self._lock = threading.Lock()
        logger.info(
            "SessionManager initialise avec repertoire: %s",
            self._workspaces_dir.resolve(),
        )

    def create_workspace(self, name: str, description: str = "") -> str:
        """
        Cree un nouveau workspace avec un identifiant unique.

        Args:
            name: Nom lisible du workspace
            description: Description optionnelle du workspace

        Returns:
            Identifiant unique du workspace (slug + uuid court)

        Raises:
            ValueError: Si le nom est vide ou invalide
        """
        if not name or not name.strip():
            raise ValueError("Le nom du workspace ne peut pas etre vide")

        slug = _slugify(name)
        if not slug:
            raise ValueError(
                f"Le nom '{name}' ne produit pas de slug valide"
            )

        short_id = uuid.uuid4().hex[:8]
        workspace_id = f"{slug}-{short_id}"

        workspace_path = self._workspace_path(workspace_id)
        if workspace_path is None:
            raise ValueError(
                f"Le nom '{name}' ne produit pas d'identifiant valide"
            )
        with self._lock:
            workspace_path.mkdir(parents=True, exist_ok=True)

            now = datetime.now().isoformat()
            metadata = {
                "id": workspace_id,
                "name": name.strip(),
                "description": description.strip(),
                "created_at": now,
                "last_modified": now,
                "message_count": 0,
            }

            initial_state = {
                "conversation_history": [],
                "attached_documents": [],
                "attached_folders": [],
                "active_agents": [],
                "settings": {},
                "turn_branches": {},
                "metadata": metadata,
            }

            self._write_json(workspace_path / "metadata.json", metadata)
            self._write_json(workspace_path / "state.json", initial_state)

        logger.info("Workspace cree: '%s' (id=%s)", name, workspace_id)
        return workspace_id

    def save_workspace(self, workspace_id: str, state: dict) -> bool:
        """
        Sauvegarde l'etat complet d'un workspace.

        L'etat attendu contient les cles: conversation_history,
        attached_documents, active_agents, settings, metadata.

        Args:
            workspace_id: Identifiant du workspace
            state: Dictionnaire representant l'etat complet

        Returns:
            True si la sauvegarde a reussi, False sinon
        """
        workspace_path = self._workspace_path(workspace_id)
        if workspace_path is None:
            return False
        if not workspace_path.is_dir():
            logger.error(
                "Sauvegarde impossible: workspace '%s' introuvable",
                workspace_id,
            )
            return False

        try:
            with self._lock:
                metadata = self._read_json(workspace_path / "metadata.json")
                if metadata is None:
                    logger.error(
                        "Metadonnees corrompues pour le workspace '%s'",
                        workspace_id,
                    )
                    return False

                metadata["last_modified"] = datetime.now().isoformat()
                metadata["message_count"] = len(
                    state.get("conversation_history", [])
                )

                if "metadata" in state:
                    user_meta = state["metadata"]
                    for key in ("name", "description"):
                        if key in user_meta:
                            metadata[key] = user_meta[key]

                # ATTENTION : cette liste est exhaustive, toute clé absente est
                # silencieusement perdue à la sauvegarde. Y ajouter les nouvelles
                # sections d'état, sinon elles ne survivront pas au rechargement.
                state_to_save = {
                    "conversation_history": state.get("conversation_history", []),
                    "attached_documents": state.get("attached_documents", []),
                    "attached_folders": state.get("attached_folders", []),
                    "active_agents": state.get("active_agents", []),
                    "settings": state.get("settings", {}),
                    # Variantes d'édition des messages (cf. MessageEditingMixin),
                    # indexées par le `mid` stable du message utilisateur.
                    "turn_branches": state.get("turn_branches", {}),
                    "metadata": metadata,
                }

                self._write_json(workspace_path / "state.json", state_to_save)
                self._write_json(workspace_path / "metadata.json", metadata)

            logger.info("Workspace '%s' sauvegarde avec succes", workspace_id)
            return True

        except Exception as exc:
            logger.error(
                "Erreur lors de la sauvegarde du workspace '%s': %s",
                workspace_id,
                exc,
            )
            return False

    def load_workspace(self, workspace_id: str) -> Optional[dict]:
        """
        Charge l'etat complet d'un workspace depuis le disque.

        Args:
            workspace_id: Identifiant du workspace a charger

        Returns:
            Dictionnaire de l'etat du workspace, ou None si introuvable/corrompu
        """
        workspace_path = self._workspace_path(workspace_id)
        if workspace_path is None:
            return None
        if not workspace_path.is_dir():
            logger.warning(
                "Chargement impossible: workspace '%s' introuvable",
                workspace_id,
            )
            return None

        with self._lock:
            state = self._read_json(workspace_path / "state.json")

        if state is None:
            logger.error(
                "Etat corrompu pour le workspace '%s'", workspace_id
            )
            return None

        logger.info("Workspace '%s' charge avec succes", workspace_id)
        return state

    def list_workspaces(self) -> List[dict]:
        """
        Liste tous les workspaces disponibles avec leurs informations resumees.

        Returns:
            Liste de dictionnaires contenant id, name, description,
            last_modified, message_count et folder_id (dossier de
            conversations, None hors dossier) pour chaque workspace
        """
        workspaces: List[dict] = []

        if not self._workspaces_dir.exists():
            return workspaces

        with self._lock:
            for entry in sorted(self._workspaces_dir.iterdir()):
                if not entry.is_dir():
                    continue

                metadata_path = entry / "metadata.json"
                metadata = self._read_json(metadata_path)
                if metadata is None:
                    logger.warning(
                        "Metadonnees manquantes ou corrompues pour '%s', ignore",
                        entry.name,
                    )
                    continue

                workspaces.append(
                    {
                        "id": metadata.get("id", entry.name),
                        "name": metadata.get("name", entry.name),
                        "description": metadata.get("description", ""),
                        "last_modified": metadata.get("last_modified", ""),
                        "message_count": metadata.get("message_count", 0),
                        "folder_id": metadata.get("folder_id"),
                    }
                )

            # Dossier supprime : ses conversations reviennent dans la liste
            known = {folder["id"] for folder in self._read_folders() or []}

        for workspace in workspaces:
            if workspace["folder_id"] not in known:
                workspace["folder_id"] = None
        workspaces.sort(key=lambda w: w["last_modified"], reverse=True)
        return workspaces

    def delete_workspace(self, workspace_id: str) -> bool:
        """
        Supprime un workspace et tout son contenu du disque.

        Args:
            workspace_id: Identifiant du workspace a supprimer

        Returns:
            True si la suppression a reussi, False sinon
        """
        workspace_path = self._workspace_path(workspace_id)
        if workspace_path is None:
            return False
        if not workspace_path.is_dir():
            logger.warning(
                "Suppression impossible: workspace '%s' introuvable",
                workspace_id,
            )
            return False

        try:
            with self._lock:
                shutil.rmtree(workspace_path)

                if self._current_workspace_id == workspace_id:
                    self._current_workspace_id = None

            logger.info("Workspace '%s' supprime", workspace_id)
            return True

        except Exception as exc:
            logger.error(
                "Erreur lors de la suppression du workspace '%s': %s",
                workspace_id,
                exc,
            )
            return False

    def rename_workspace(self, workspace_id: str, new_name: str) -> bool:
        """
        Renomme un workspace existant sans changer son identifiant.

        Le nom change dans metadata.json (liste des workspaces) et dans les
        metadonnees de state.json, que save_workspace recopie a chaque
        sauvegarde : sans cela, la sauvegarde suivante remettrait l'ancien nom.
        La date de modification ne bouge pas : renommer ne modifie pas la
        conversation, qui garde sa place dans la liste.

        Args:
            workspace_id: Identifiant du workspace a renommer
            new_name: Nouveau nom lisible

        Returns:
            True si le renommage a reussi, False sinon

        Raises:
            ValueError: Si le nouveau nom est vide
        """
        if not new_name or not new_name.strip():
            raise ValueError("Le nouveau nom ne peut pas etre vide")

        workspace_path = self._workspace_path(workspace_id)
        if workspace_path is None:
            return False
        if not workspace_path.is_dir():
            logger.warning(
                "Renommage impossible: workspace '%s' introuvable",
                workspace_id,
            )
            return False

        try:
            with self._lock:
                metadata = self._read_json(workspace_path / "metadata.json")
                if metadata is None:
                    return False

                old_name = metadata.get("name", "")
                metadata["name"] = new_name.strip()
                self._write_json(workspace_path / "metadata.json", metadata)

                state = self._read_json(workspace_path / "state.json")
                if state and isinstance(state.get("metadata"), dict):
                    state["metadata"]["name"] = new_name.strip()
                    self._write_json(workspace_path / "state.json", state)

            logger.info(
                "Workspace '%s' renomme: '%s' -> '%s'",
                workspace_id,
                old_name,
                new_name.strip(),
            )
            return True

        except Exception as exc:
            logger.error(
                "Erreur lors du renommage du workspace '%s': %s",
                workspace_id,
                exc,
            )
            return False

    # ------------------------------------------------------------------
    # Dossiers de conversations
    # ------------------------------------------------------------------
    # Un dossier n'est qu'un nom et un identifiant (folders.json) : rien ne
    # bouge sur le disque quand une conversation y entre, seul le folder_id de
    # son metadata.json change. Son identifiant, son index de recherche et ses
    # dossiers projet restent donc les memes.

    def list_folders(self) -> List[dict]:
        """
        Dossiers de conversations, dans l'ordre de leur creation.

        Returns:
            Liste de dictionnaires {"id", "name"}
        """
        with self._lock:
            return self._read_folders() or []

    def create_folder(self, name: str) -> Optional[dict]:
        """
        Cree un dossier de conversations ; deux dossiers peuvent porter le meme nom.

        Args:
            name: Nom du dossier, libre

        Returns:
            Le dossier cree {"id", "name"}, ou None si l'ecriture a echoue

        Raises:
            ValueError: Si le nom est vide
        """
        if not name or not name.strip():
            raise ValueError("Le nom du dossier ne peut pas etre vide")
        folder = {"id": uuid.uuid4().hex, "name": name.strip()}
        with self._lock:
            folders = self._read_folders()
            if folders is None or not self._write_folders([*folders, folder]):
                return None
        logger.info("Dossier de conversations cree: '%s'", folder["name"])
        return folder

    def rename_folder(self, folder_id: str, new_name: str) -> bool:
        """
        Renomme un dossier de conversations.

        Args:
            folder_id: Identifiant du dossier
            new_name: Nouveau nom, libre

        Returns:
            True si le renommage a reussi, False si le dossier est introuvable
            ou l'ecriture impossible

        Raises:
            ValueError: Si le nouveau nom est vide
        """
        if not new_name or not new_name.strip():
            raise ValueError("Le nom du dossier ne peut pas etre vide")
        with self._lock:
            folders = self._read_folders() or []
            folder = next((item for item in folders if item["id"] == folder_id), None)
            if folder is None:
                return False
            folder["name"] = new_name.strip()
            return self._write_folders(folders)

    def delete_folder(self, folder_id: str) -> bool:
        """
        Supprime un dossier ; ses conversations sont gardees, hors dossier.

        Leur folder_id ne designe plus rien et list_workspaces l'ignore : un
        arret en cours de route ne peut laisser aucune conversation cachee.

        Args:
            folder_id: Identifiant du dossier

        Returns:
            True si le dossier a ete supprime, False sinon
        """
        with self._lock:
            folders = self._read_folders() or []
            kept = [item for item in folders if item["id"] != folder_id]
            if len(kept) == len(folders):
                return False
            return self._write_folders(kept)

    def move_workspace(self, workspace_id: str, folder_id: Optional[str]) -> bool:
        """
        Range un workspace dans un dossier de conversations, ou l'en sort.

        La date de modification ne bouge pas : ranger une conversation ne la
        modifie pas. save_workspace garde le folder_id, qu'il relit avec le
        reste de metadata.json.

        Args:
            workspace_id: Identifiant du workspace
            folder_id: Dossier d'arrivee, None pour le sortir de son dossier

        Returns:
            True si le workspace est range, False si le workspace ou le dossier
            est introuvable, ou l'ecriture impossible
        """
        workspace_path = self._workspace_path(workspace_id)
        if workspace_path is None or not workspace_path.is_dir():
            return False
        try:
            with self._lock:
                if folder_id is not None and not any(
                        item["id"] == folder_id for item in self._read_folders() or []):
                    return False
                metadata = self._read_json(workspace_path / "metadata.json")
                if metadata is None:
                    return False
                if folder_id is None:
                    metadata.pop("folder_id", None)
                else:
                    metadata["folder_id"] = folder_id
                self._write_json(workspace_path / "metadata.json", metadata)
            return True
        except OSError as exc:
            logger.error("Workspace '%s' non deplace: %s", workspace_id, exc)
            return False

    def _read_folders(self) -> Optional[List[dict]]:
        """
        Liste des dossiers (verrou tenu) ; [] sans fichier, None s'il est illisible.

        None n'est pas une liste vide : create_folder refuse alors d'ecrire, au
        lieu de remplacer tous les dossiers par le nouveau.
        """
        path = self._workspaces_dir / _FOLDERS_FILE
        if not path.is_file():
            return []
        data = self._read_json(path)
        folders = data.get("folders") if isinstance(data, dict) else None
        if not isinstance(folders, list):
            return None
        return [{"id": item["id"], "name": item["name"]} for item in folders
                if isinstance(item, dict) and isinstance(item.get("id"), str)
                and isinstance(item.get("name"), str)]

    def _write_folders(self, folders: List[dict]) -> bool:
        """Enregistre la liste des dossiers (verrou tenu) ; False en cas d'echec."""
        try:
            self._write_json(self._workspaces_dir / _FOLDERS_FILE, {"folders": folders})
            return True
        except OSError as exc:
            logger.error("Dossiers de conversations non enregistres: %s", exc)
            return False

    def get_current_workspace(self) -> Optional[str]:
        """
        Retourne l'identifiant du workspace actuellement actif.

        Returns:
            Identifiant du workspace courant, ou None si aucun n'est actif
        """
        return self._current_workspace_id

    def set_current_workspace(self, workspace_id: str) -> None:
        """
        Definit le workspace actif pour la session en cours.

        Args:
            workspace_id: Identifiant du workspace a activer

        Raises:
            ValueError: Si le workspace n'existe pas ou si l'identifiant est refuse
        """
        workspace_path = self._workspace_path(workspace_id)
        if workspace_path is None or not workspace_path.is_dir():
            raise ValueError(
                f"Le workspace {workspace_id!r:.80} n'existe pas"
            )

        self._current_workspace_id = workspace_id
        logger.info("Workspace actif defini: '%s'", workspace_id)

    def clear_current_workspace(self) -> None:
        """
        Plus aucun workspace actif (nouvelle conversation pas encore enregistree).
        """
        self._current_workspace_id = None

    def auto_save(self, workspace_id: str, state: dict) -> bool:
        """
        Sauvegarde automatique periodique d'un workspace.

        Identique a save_workspace mais avec journalisation distincte
        pour differencier les sauvegardes manuelles des automatiques.

        Args:
            workspace_id: Identifiant du workspace
            state: Dictionnaire representant l'etat complet

        Returns:
            True si la sauvegarde automatique a reussi, False sinon
        """
        logger.debug("Auto-save declenche pour le workspace '%s'", workspace_id)
        success = self.save_workspace(workspace_id, state)
        if success:
            logger.debug(
                "Auto-save termine avec succes pour '%s'", workspace_id
            )
        else:
            logger.warning(
                "Echec de l'auto-save pour le workspace '%s'", workspace_id
            )
        return success

    # ------------------------------------------------------------------
    # Methodes internes
    # ------------------------------------------------------------------

    def _workspace_path(self, workspace_id: Any) -> Optional[Path]:
        """
        Dossier d'un workspace, ou None si l'identifiant est refuse (cf. workspace_dir).

        Toute methode qui recoit un identifiant passe par ici, avant de toucher
        au disque : les routes du serveur local transmettent le segment d'URL
        tel quel, et ".." y designait data/, que delete_workspace effacait en
        entier. Un identifiant refuse se comporte comme un workspace introuvable.

        Args:
            workspace_id: Identifiant du workspace

        Returns:
            Chemin du dossier du workspace, ou None si l'identifiant est refuse
        """
        path = workspace_dir(self._workspaces_dir, workspace_id)
        if path is None:
            logger.warning("Identifiant de workspace refuse: %.80r", workspace_id)
        return path

    @staticmethod
    def _write_json(path: Path, data: Dict[str, Any]) -> None:
        """
        Ecrit un dictionnaire en JSON sur disque de maniere atomique.

        Utilise un fichier temporaire puis un renommage pour eviter
        la corruption en cas d'interruption.

        Args:
            path: Chemin du fichier JSON cible
            data: Donnees a serialiser
        """
        tmp_path = path.with_suffix(".json.tmp")
        try:
            with open(tmp_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False, default=str)
            tmp_path.replace(path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink()
            raise

    @staticmethod
    def _read_json(path: Path) -> Optional[Dict[str, Any]]:
        """
        Lit et deserialise un fichier JSON depuis le disque.

        Args:
            path: Chemin du fichier JSON a lire

        Returns:
            Dictionnaire deserialise, ou None si le fichier est absent ou invalide
        """
        if not path.is_file():
            return None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError) as exc:
            logger.error("Lecture JSON echouee pour '%s': %s", path, exc)
            return None
