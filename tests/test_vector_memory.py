"""
Tests unitaires pour memory/vector_memory.py
"""

import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from memory import vector_memory
from memory.vector_memory import VectorMemory


class TestVectorMemoryInit:
    """Tests d'initialisation de VectorMemory"""

    def test_initialization_default(self):
        """Test initialisation par défaut"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            memory = VectorMemory(storage_dir=tmpdir)
            assert memory.max_tokens >= 1_000_000
            assert memory.chunk_size == 256
            assert memory.current_tokens == 0

    def test_initialization_custom_params(self):
        """Test initialisation avec paramètres personnalisés"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            memory = VectorMemory(
                max_tokens=500_000, chunk_size=256, chunk_overlap=25, storage_dir=tmpdir
            )
            assert memory.max_tokens == 500_000
            assert memory.chunk_size == 256
            assert memory.chunk_overlap == 25

    def test_storage_dir_created(self):
        """Test que le répertoire de stockage est créé"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            storage_path = Path(tmpdir) / "test_storage"
            _memory = VectorMemory(storage_dir=str(storage_path))
            assert storage_path.exists()


class TestTokenCounting:
    """Tests de comptage de tokens"""

    @pytest.fixture
    def memory(self):
        """Teste la mémoire"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            yield VectorMemory(storage_dir=tmpdir)

    def test_count_tokens_simple(self, memory):
        """Test comptage de tokens simple"""
        text = "Hello world"
        token_count = memory.count_tokens(text)
        assert token_count > 0
        assert isinstance(token_count, int)

    def test_count_tokens_empty(self, memory):
        """Test comptage sur texte vide"""
        token_count = memory.count_tokens("")
        assert token_count == 0

    def test_count_tokens_long_text(self, memory):
        """Test comptage sur texte long"""
        text = "Python est un langage de programmation. " * 100
        token_count = memory.count_tokens(text)
        assert token_count > 100  # Au moins 100 tokens


class TestChunking:
    """Tests de découpage en chunks"""

    @pytest.fixture
    def memory(self):
        """Teste la mémoire"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            yield VectorMemory(chunk_size=50, chunk_overlap=10, storage_dir=tmpdir)

    def test_split_small_text(self, memory):
        """Test découpage texte court"""
        text = "Un petit texte de test"
        chunks = memory.split_into_chunks(text)
        assert len(chunks) >= 1
        assert all(isinstance(chunk, str) for chunk in chunks)

    def test_split_long_text(self, memory):
        """Test découpage texte long"""
        text = "Python est un langage de programmation. " * 50
        chunks = memory.split_into_chunks(text)
        assert len(chunks) > 1  # Doit être divisé en plusieurs chunks

    def test_chunks_have_overlap(self, memory):
        """Chaque morceau reprend la fin du précédent (chunk_overlap) : rien ne manque entre deux"""
        text = " ".join(f"mot{i}" for i in range(200))  # chaque mot une seule fois
        chunks = memory.split_into_chunks(text)

        assert len(chunks) > 2
        assert chunks[0].split()[0] == "mot0" and chunks[-1].split()[-1] == "mot199"
        for previous, current in zip(chunks, chunks[1:]):
            # Le plus long début du morceau qui termine aussi le précédent
            shared = next((size for size in range(len(current), 0, -1)
                           if previous.endswith(current[:size])), 0)
            assert len(current[:shared].split()) >= 2, (previous[-40:], current[:40])


class TestDocumentManagement:
    """Tests d'ajout et gestion de documents"""

    @pytest.fixture
    def memory(self):
        """Teste la mémoire"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            yield VectorMemory(max_tokens=10000, storage_dir=tmpdir)

    def test_add_document_simple(self, memory):
        """Test ajout document simple"""
        content = "Ceci est un document de test."
        result = memory.add_document(content, "Test Doc")

        assert result["status"] == "success"
        assert result["chunks_created"] > 0
        assert result["tokens_added"] > 0

    def test_add_document_with_metadata(self, memory):
        """Test ajout document avec métadonnées"""
        content = "Document avec métadonnées"
        metadata = {"source": "test", "category": "demo"}
        result = memory.add_document(content, "Test", metadata=metadata)

        assert result["status"] == "success"
        assert result["document_id"] in memory.documents

    def test_add_duplicate_document(self, memory):
        """Test qu'un document dupliqué est détecté"""
        content = "Document unique"
        name = "TestDup"

        result1 = memory.add_document(content, name)
        assert result1["status"] == "success"

        result2 = memory.add_document(content, name)
        assert result2["status"] == "duplicate"
        assert result2["chunks_created"] == 0

    @staticmethod
    def _one_hour_later(monkeypatch):
        """L'horloge de vector_memory avance d'une heure."""
        later = datetime.now() + timedelta(hours=1)

        class _Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return later

        monkeypatch.setattr(vector_memory, "datetime", _Later)

    def test_duplicate_detected_whatever_the_time(self, memory, monkeypatch):
        """L'identifiant contenait l'heure à la seconde près : ajouté une
        seconde plus tard (calcul des embeddings un peu long), le même document
        n'était plus reconnu comme doublon."""
        assert memory.add_document("Document unique", "TestDup")["status"] == "success"
        self._one_hour_later(monkeypatch)
        assert memory.add_document("Document unique", "TestDup")["status"] == "duplicate"

    def test_same_document_after_restart_is_not_copied_again(self, memory, monkeypatch):
        """Les documents de la session repartent de zéro au redémarrage, mais
        ChromaDB garde leurs morceaux : chaque nouvel ajout les recopiait (et
        recalculait tous leurs embeddings)."""
        if memory.document_collection is None or memory.embedding_model is None:
            pytest.skip("ChromaDB ou modèle d'embeddings indisponible")
        content = "Fiche de données de sécurité du produit X. " * 20
        memory.add_document(content, "FDS")
        stored = memory.document_collection.count()

        self._one_hour_later(monkeypatch)  # redémarrage une heure plus tard
        restarted = VectorMemory(max_tokens=10000, storage_dir=str(memory.storage_dir))
        result = restarted.add_document(content, "FDS")
        assert result["status"] == "duplicate" and result["already_stored"] is True
        assert result["chunks_created"] == 0
        assert restarted.document_collection.count() == stored

    @staticmethod
    def _chunks(memory, name):
        return memory.document_collection.get(where={"document_name": name})["ids"]

    def test_document_stored_before_the_session_survives_its_removal(self, memory):
        """Un document déjà en mémoire (session précédente, bouton Ajouter),
        joint de nouveau puis retiré avant l'envoi, était effacé de ChromaDB."""
        if memory.document_collection is None or memory.embedding_model is None:
            pytest.skip("ChromaDB ou modèle d'embeddings indisponible")
        content = "Le code du coffre de l'atelier est 4512. " * 60
        memory.add_document(content, "note.txt")
        stored = self._chunks(memory, "note.txt")
        assert len(stored) > 1

        restarted = VectorMemory(max_tokens=10000, storage_dir=str(memory.storage_dir))
        restarted.add_document(content, "note.txt")  # pièce jointe dans la nouvelle session
        assert restarted.remove_document("note.txt") == 0  # retirée avant l'envoi
        assert not restarted.documents
        assert self._chunks(restarted, "note.txt") == stored

    def test_document_kept_by_hand_survives_the_removal_of_its_attachment(self, memory):
        """Pièce jointe pas encore envoyée, puis le même fichier ajouté dans la
        Mémoire : retirer la pièce jointe ne l'efface plus."""
        if memory.document_collection is None or memory.embedding_model is None:
            pytest.skip("ChromaDB ou modèle d'embeddings indisponible")
        added = memory.add_document("Procédure d'arrêt de la ligne 3. " * 60, "procedure.md")
        kept = memory.keep_document(added["document_id"])
        assert kept == len(self._chunks(memory, "procedure.md")) > 1
        metadata = memory.document_collection.get(where={"document_name": "procedure.md"})
        assert {meta["source"] for meta in metadata["metadatas"]} == {"manual"}

        assert memory.remove_document("procedure.md") == 0
        assert len(self._chunks(memory, "procedure.md")) == kept
        assert memory.keep_document("inconnu") == 0

    def test_image_is_stored_under_the_id_it_is_given(self, memory):
        """Image : rangée sous l'empreinte de son fichier, sa description changeant
        d'une fois à l'autre ; une autre description ne la recopie pas."""
        if memory.document_collection is None or memory.embedding_model is None:
            pytest.skip("ChromaDB ou modèle d'embeddings indisponible")
        assert not memory.has_document("image_0123456789abcdef")
        first = memory.add_document("Description de l'image : un chat roux.", "chat.png",
                                    metadata={"type": "Image"},
                                    document_id="image_0123456789abcdef")
        assert first["status"] == "success"
        assert self._chunks(memory, "chat.png") == ["image_0123456789abcdef_chunk_0"]
        assert memory.has_document("image_0123456789abcdef")

        restarted = VectorMemory(max_tokens=10000, storage_dir=str(memory.storage_dir))
        again = restarted.add_document("Description de l'image : un chat orange.", "copie.png",
                                       document_id="image_0123456789abcdef")
        assert again["status"] == "duplicate"
        assert restarted.document_collection.count() == 1

    def test_document_deleted_from_the_memory_window_is_stored_again(self, memory):
        """Ses morceaux supprimés dans la Mémoire, le document de la session
        n'est plus un doublon : le joindre de nouveau le range à nouveau."""
        if memory.document_collection is None or memory.embedding_model is None:
            pytest.skip("ChromaDB ou modèle d'embeddings indisponible")
        content = "Planning des congés de l'équipe. " * 40
        memory.add_document(content, "conges.txt")
        for chunk_id in self._chunks(memory, "conges.txt"):
            memory.delete_entry(chunk_id)
        assert not self._chunks(memory, "conges.txt")
        again = memory.add_document(content, "conges.txt")
        assert again["status"] == "success"
        assert again["chunks_stored"] == again["chunks_created"] == len(
            self._chunks(memory, "conges.txt"))

    def test_document_stats_updated(self, memory):
        """Test que les statistiques sont mises à jour"""
        initial_docs = memory.stats["documents_added"]

        memory.add_document("Test content", "Test")

        assert memory.stats["documents_added"] == initial_docs + 1
        assert memory.stats["total_tokens"] > 0


class TestSearch:
    """Tests de recherche sémantique"""

    @pytest.fixture
    def memory(self):
        """Teste la mémoire"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            mem = VectorMemory(storage_dir=tmpdir)

            # Ajouter quelques documents de test
            mem.add_document(
                "Python est un langage de programmation orienté objet.", "Python Doc"
            )
            mem.add_document(
                "JavaScript est utilisé pour le développement web.", "JS Doc"
            )

            yield mem

    def test_search_similar_basic(self, memory):
        """Test recherche sémantique basique"""
        if not memory.embedding_model:
            pytest.skip("Embeddings non disponibles")

        results = memory.search_similar("programmation Python")
        assert isinstance(results, list)

    def test_get_relevant_context(self, memory):
        """Test récupération de contexte pertinent"""
        context = memory.get_relevant_context("Python")
        assert isinstance(context, str)
        assert len(context) > 0


class TestEncryption:  # pylint: disable=too-few-public-methods
    """Tests de chiffrement"""

    def test_encrypt_decrypt(self):
        """Test chiffrement/déchiffrement"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            memory = VectorMemory(enable_encryption=True, storage_dir=tmpdir)

            # Chiffrement activé si cryptography est là : sa clé est alors prête
            if memory.enable_encryption:
                assert memory.cipher is not None
                original = "Texte secret"
                # Access the encryption methods via getattr to avoid direct protected-member access
                _encrypt = getattr(memory, "_encrypt", None)
                _decrypt = getattr(memory, "_decrypt", None)
                if _encrypt is None or _decrypt is None:
                    pytest.skip("Encryption methods not available")
                encrypted = _encrypt(original)
                decrypted = _decrypt(encrypted)

                assert encrypted != original  # Texte chiffré différent
                assert decrypted == original  # Déchiffrement correct


class TestMemoryManagement:
    """Tests de gestion de la mémoire"""

    def test_cleanup_when_full(self):
        """Test nettoyage quand mémoire pleine"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            memory = VectorMemory(max_tokens=1000, storage_dir=tmpdir)

            # Dimensionner la charge d'après le compteur réellement actif.
            # count_tokens() retombe sur une approximation (mots x 0,75) quand
            # tiktoken est absent : un nombre de documents figé en dur ne
            # remplirait alors pas la mémoire et le test passerait à côté de
            # l'éviction qu'il prétend vérifier.
            document = "Document de test avec du contenu. " * 20
            tokens_per_document = max(1, memory.count_tokens(document))
            document_count = (memory.max_tokens // tokens_per_document) + 5

            # Ajouter plusieurs documents pour remplir
            for i in range(document_count):
                memory.add_document(document, f"Doc{i}")

            # Vérifier que des documents ont été supprimés
            assert len(memory.documents) < document_count
            assert memory.current_tokens <= memory.max_tokens

    def test_clear_all(self):
        """Test vidage complet de la mémoire"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            memory = VectorMemory(storage_dir=tmpdir)

            # Ajouter des documents
            memory.add_document("Test 1", "Doc1")
            memory.add_document("Test 2", "Doc2")

            # Vider
            memory.clear_all()

            assert len(memory.documents) == 0
            assert memory.current_tokens == 0


class TestStats:
    """Tests des statistiques"""

    def test_get_stats_structure(self):
        """Test structure des statistiques"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            memory = VectorMemory(storage_dir=tmpdir)
            stats = memory.get_stats()

            assert "documents_added" in stats
            assert "chunks_created" in stats
            assert "total_tokens" in stats
            assert "current_tokens" in stats
            assert "usage_percent" in stats

    def test_usage_percent_calculation(self):
        """Test calcul du pourcentage d'utilisation"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            memory = VectorMemory(max_tokens=1000, storage_dir=tmpdir)

            # Ajouter un document
            memory.add_document("Test content " * 50, "Test")

            stats = memory.get_stats()
            assert 0 <= stats["usage_percent"] <= 100


class TestEntryCRUD:
    """Tests du CRUD bas niveau par entrée (list / get / count / update / delete)."""

    @pytest.fixture
    def memory(self):
        """VectorMemory temporaire alimentée d'un document."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            mem = VectorMemory(max_tokens=100000, storage_dir=tmpdir)
            if not mem.embedding_model or not mem.document_collection:
                pytest.skip("Embeddings/ChromaDB non disponibles")
            mem.add_document("Le ciel est bleu et clair. " * 40, "doc_crud")
            yield mem

    def test_count_and_list(self, memory):
        """count_entries et list_entries reflètent les chunks stockés."""
        total = memory.count_entries("document")
        assert total >= 1
        entries = memory.list_entries("document")
        assert len(entries) == total
        first = entries[0]
        assert set(first.keys()) == {"id", "content", "metadata"}
        assert first["content"]

    def test_list_pagination(self, memory):
        """list_entries respecte limit et offset."""
        total = memory.count_entries("document")
        if total < 2:
            pytest.skip("Pas assez de chunks pour tester la pagination")
        page1 = memory.list_entries("document", limit=1, offset=0)
        page2 = memory.list_entries("document", limit=1, offset=1)
        assert len(page1) == 1 and len(page2) == 1
        assert page1[0]["id"] != page2[0]["id"]

    def test_get_entry(self, memory):
        """get_entry retrouve une entrée par son id, None si inconnue."""
        entry_id = memory.list_entries("document")[0]["id"]
        got = memory.get_entry(entry_id, "document")
        assert got is not None and got["id"] == entry_id
        assert memory.get_entry("id_inexistant_xyz", "document") is None

    def test_update_entry(self, memory):
        """update_entry remplace le texte (et ré-embarque)."""
        entry_id = memory.list_entries("document")[0]["id"]
        assert memory.update_entry(entry_id, "Texte totalement nouveau", "document")
        again = memory.get_entry(entry_id, "document")
        assert again["content"] == "Texte totalement nouveau"

    def test_delete_entry_is_real(self, memory):
        """delete_entry retire DÉFINITIVEMENT l'entrée de ChromaDB."""
        entry_id = memory.list_entries("document")[0]["id"]
        before = memory.count_entries("document")
        assert memory.delete_entry(entry_id, "document")
        after = memory.count_entries("document")
        assert after == before - 1
        assert memory.get_entry(entry_id, "document") is None

    def test_update_entry_with_encryption(self):
        """Le texte mis à jour reste lisible (déchiffré) avec chiffrement activé."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            mem = VectorMemory(
                max_tokens=100000, storage_dir=tmpdir, enable_encryption=True
            )
            if not mem.embedding_model or not mem.document_collection:
                pytest.skip("Embeddings/ChromaDB non disponibles")
            if not mem.enable_encryption:
                pytest.skip("Chiffrement non disponible")
            mem.add_document("Contenu chiffré initial. " * 30, "doc_enc")
            entry_id = mem.list_entries("document")[0]["id"]
            assert mem.update_entry(entry_id, "Secret mis à jour", "document")
            got = mem.get_entry(entry_id, "document")
            assert got["content"] == "Secret mis à jour"


class TestRerankerDownload:
    """Premier téléchargement du CrossEncoder (absent du cache).

    Le mode hors ligne doit être levé le temps du téléchargement, puis rétabli.
    transformers 4.x en garde une copie, transformers.utils.hub._is_offline_mode,
    qui n'existe plus en 5.x : y accéder faisait échouer ce téléchargement, et le
    RAG perdait le reranking.
    """

    # pylint: disable=protected-access
    MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    @pytest.fixture(name="download")
    def _download(self, monkeypatch):
        """Hors ligne activé, modèle absent du cache ; le CrossEncoder simulé
        relève l'état du mode hors ligne au moment où il télécharge."""
        seen = {}

        def not_in_cache(*_args, **_kwargs):
            raise OSError("modèle absent du cache")

        def cross_encoder(name):
            seen.update(
                name=name,
                hub=vector_memory._hf_constants.HF_HUB_OFFLINE,
                transformers=getattr(vector_memory._tf_hub, "_is_offline_mode", "absent"),
                env=os.environ["HF_HUB_OFFLINE"],
            )
            return "reranker"

        monkeypatch.setattr(vector_memory, "configure_network_environment", lambda: {})
        monkeypatch.setattr(vector_memory, "snapshot_download", not_in_cache)
        monkeypatch.setattr(vector_memory, "CrossEncoder", cross_encoder)
        monkeypatch.setattr(vector_memory._hf_constants, "HF_HUB_OFFLINE", True)
        monkeypatch.setenv("HF_HUB_OFFLINE", "1")
        monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
        return VectorMemory.__new__(VectorMemory), seen

    def test_first_download_with_transformers_5(self, download, monkeypatch):
        monkeypatch.delattr(vector_memory._tf_hub, "_is_offline_mode", raising=False)
        memory, seen = download
        memory._fetch_reranker(self.MODEL)
        assert memory.reranker == "reranker"
        assert seen == {"name": self.MODEL, "hub": False, "transformers": "absent", "env": "0"}
        # Hors ligne rétabli, sans copie ajoutée à transformers
        assert vector_memory._hf_constants.HF_HUB_OFFLINE is True
        assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["TRANSFORMERS_OFFLINE"] == "1"
        assert not hasattr(vector_memory._tf_hub, "_is_offline_mode")

    def test_first_download_with_transformers_4(self, download, monkeypatch):
        # Mac Intel, resté en 4.x : sa copie est levée puis rétablie aussi
        monkeypatch.setattr(vector_memory._tf_hub, "_is_offline_mode", True, raising=False)
        memory, seen = download
        memory._fetch_reranker(self.MODEL)
        assert memory.reranker == "reranker"
        assert seen == {"name": self.MODEL, "hub": False, "transformers": False, "env": "0"}
        assert vector_memory._hf_constants.HF_HUB_OFFLINE is True
        assert vector_memory._tf_hub._is_offline_mode is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
