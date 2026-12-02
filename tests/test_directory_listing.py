"""
Contenu d'un dossier pour le modèle (core/directory_listing.py) : tailles, dates
de création et de modification, le plus récent en premier, filtre ``period``.

Régression observée avec le vrai modèle : à « qu'est-ce qu'il y a eu dans mon
dossier Téléchargements aujourd'hui ? », l'outil list_directory rendait 100
chemins sans date, dans l'ordre alphabétique ; le modèle présentait de vieux
fichiers comme ceux du jour. Et « de quand date tel fichier ? » restait sans
réponse : search_local_files ne rendait que des chemins.
"""

import logging
import os
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from core import directory_listing
from core.ai_engine import AIEngine
from core.chat_orchestrator import _tool_failed
from core.directory_listing import (MAX_ENTRIES, describe_directory, describe_file,
                                    parse_period)

NOW = datetime(2026, 12, 1, 16, 0)      # un mardi
TODAY = NOW.date()

_BIRTHS = {}


def _put(folder, name, modified, created=None, size=10):
    """Crée un fichier daté ; sa date de création passe par ``known_births``."""
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (modified.timestamp(), modified.timestamp()))
    _BIRTHS[os.path.normcase(str(path))] = (created or modified).timestamp()
    return path


@pytest.fixture(autouse=True)
def known_births(monkeypatch):
    """Dates de création choisies par le test : os.utime ne les règle pas."""
    _BIRTHS.clear()
    monkeypatch.setattr(directory_listing, "_created_at",
                        lambda path, stat: _BIRTHS.get(os.path.normcase(path)))


@pytest.fixture(name="downloads")
def _downloads(tmp_path):
    folder = tmp_path / "Downloads"
    _put(folder, "contrat_bail.pdf", datetime(2026, 1, 5, 10, 0), size=3 * 1024)
    _put(folder, "devis_plombier.pdf", datetime(2026, 11, 25, 10, 5))     # semaine dernière
    _put(folder, "notes_reunion.txt", datetime(2026, 11, 30, 23, 50))
    _put(folder, "facture_edf.pdf", datetime(2026, 12, 1, 9, 12), size=350_000)
    # Arrivé aujourd'hui, modifié en mars : une archive extraite garde sa date
    _put(folder, "rapport_annuel.docx", datetime(2026, 3, 12, 14, 30),
         created=datetime(2026, 12, 1, 9, 15))
    _put(folder, "Archives/scan_001.png", datetime(2025, 6, 1, 8, 0))
    old = datetime(2025, 6, 1, 8, 0).timestamp()
    os.utime(folder / "Archives", (old, old))
    _BIRTHS[os.path.normcase(str(folder / "Archives"))] = old
    return folder


def _names(listing):
    return [line[2:].split(" (")[0] for line in listing.splitlines() if line.startswith("- ")]


# ── period ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("value, expected", [
    ("", None), (None, None), ("null", None), ("all", None),
    ("today", (TODAY, TODAY)), ("Aujourd'hui", (TODAY, TODAY)), ("aujourd’hui", (TODAY, TODAY)),
    ("yesterday", (date(2026, 11, 30), date(2026, 11, 30))),
    ("hier", (date(2026, 11, 30), date(2026, 11, 30))),
    ("since yesterday", (date(2026, 11, 30), None)),
    ("week", (date(2026, 11, 30), None)), ("cette semaine", (date(2026, 11, 30), None)),
    ("last_week", (date(2026, 11, 23), date(2026, 11, 29))),
    ("last week", (date(2026, 11, 23), date(2026, 11, 29))),
    ("la semaine dernière", (date(2026, 11, 23), date(2026, 11, 29))),
    ("month", (date(2026, 12, 1), None)), ("ce mois-ci", (date(2026, 12, 1), None)),
    ("last_month", (date(2026, 11, 1), date(2026, 11, 30))),
    ("mois dernier", (date(2026, 11, 1), date(2026, 11, 30))),
    ("year", (date(2026, 1, 1), None)),
    ("last_year", (date(2025, 1, 1), date(2025, 12, 31))),
    ("7d", (date(2026, 11, 24), None)), ("7", (date(2026, 11, 24), None)),
    ("last 3 days", (date(2026, 11, 28), None)),
    ("les 3 derniers jours", (date(2026, 11, 28), None)),
    ("2 weeks", (date(2026, 11, 17), None)), ("2 semaines", (date(2026, 11, 17), None)),
    ("2026-11-15", (date(2026, 11, 15), date(2026, 11, 15))),
    ("2026-11-15T08:30:00", (date(2026, 11, 15), date(2026, 11, 15))),
    ("15/11/2026", (date(2026, 11, 15), date(2026, 11, 15))),
    ("since 2026-11-15", (date(2026, 11, 15), None)),
    ("depuis le 15/11/2026", (date(2026, 11, 15), None)),
    ("2026-11-15..", (date(2026, 11, 15), None)),
    ("before 2026-01-01", (None, date(2026, 1, 1))),
    ("2026-11-01..2026-11-15", (date(2026, 11, 1), date(2026, 11, 15))),
    ("2026-11-15 to 2026-11-01", (date(2026, 11, 1), date(2026, 11, 15))),
    ("2026-11", (date(2026, 11, 1), date(2026, 11, 30))),
    ("2026-12", (date(2026, 12, 1), date(2026, 12, 31))),
    ("2025", (date(2025, 1, 1), date(2025, 12, 31))),
    ("novembre", (date(2026, 11, 1), date(2026, 11, 30))),
    ("November 2025", (date(2025, 11, 1), date(2025, 11, 30))),
    ("février", (date(2026, 2, 1), date(2026, 2, 28))),
    ("en septembre", (date(2026, 9, 1), date(2026, 9, 30))),
    ("depuis septembre", (date(2026, 9, 1), None)),
    ("2026-09..2026-10", (date(2026, 9, 1), date(2026, 10, 31))),
    ("last 10 days", (date(2026, 11, 21), None)),
    # Sans année : la date passée la plus récente (le modèle écrivait 2024)
    ("20/11", (date(2026, 11, 20), date(2026, 11, 20))),
    ("since 20/11", (date(2026, 11, 20), None)),
    ("since 11-20", (date(2026, 11, 20), None)),
    ("depuis le 20 novembre", (date(2026, 11, 20), None)),
    ("November 20", (date(2026, 11, 20), date(2026, 11, 20))),
    ("Nov 20, 2025", (date(2025, 11, 20), date(2025, 11, 20))),
    ("25/12", (date(2025, 12, 25), date(2025, 12, 25))),
    ("entre le 1er novembre et le 15 novembre", (date(2026, 11, 1), date(2026, 11, 15))),
    ("du 01/11/2026 au 15/11/2026", (date(2026, 11, 1), date(2026, 11, 15))),
    ("jusqu'au 15/11", (None, date(2026, 11, 15))),
])
def test_period_values(value, expected):
    assert parse_period(value, TODAY) == expected


def test_last_month_and_month_names_across_new_year():
    january = date(2027, 1, 10)

    assert parse_period("last_month", january) == (date(2026, 12, 1), date(2026, 12, 31))
    # « novembre », dit en janvier : celui qui vient de passer
    assert parse_period("novembre", january) == (date(2026, 11, 1), date(2026, 11, 30))


@pytest.mark.parametrize("value", ["récemment", "bientôt", "2026-13-45"])
def test_unknown_period_is_refused(value):
    with pytest.raises(ValueError):
        parse_period(value, TODAY)


# ── listing ────────────────────────────────────────────────────────────────

def test_newest_first_with_dates(downloads):
    listing = describe_directory(str(downloads), now=NOW)

    assert _names(listing) == [
        "rapport_annuel.docx", "facture_edf.pdf", "notes_reunion.txt", "devis_plombier.pdf",
        "contrat_bail.pdf", "Archives" + os.sep,
    ]
    assert "- facture_edf.pdf (342 Ko) — aujourd'hui à 09:12" in listing
    assert "- notes_reunion.txt (10 octets) — hier à 23:50" in listing
    assert "- contrat_bail.pdf (3,0 Ko) — le 05/01/2026 à 10:00" in listing
    assert f"- Archives{os.sep} (dossier) — le 01/06/2025 à 08:00" in listing
    assert "Date du jour : 01/12/2026. Créés ou modifiés aujourd'hui : 2. Hier : 1." in listing
    assert f"Chemin complet d'un élément : {downloads}{os.sep}<nom>" in listing


def test_creation_shown_when_it_differs_from_modification(downloads):
    listing = describe_directory(str(downloads), now=NOW)

    assert ("- rapport_annuel.docx (10 octets) — créé aujourd'hui à 09:15, "
            "modifié le 12/03/2026 à 14:30") in listing


def test_no_creation_date_on_this_system(downloads, monkeypatch):
    """Linux ne donne pas la date de création : la modification seule."""
    monkeypatch.setattr(directory_listing, "_created_at", lambda path, stat: None)

    listing = describe_directory(str(downloads), now=NOW)

    assert "- rapport_annuel.docx (10 octets) — le 12/03/2026 à 14:30" in listing
    assert "créé " not in listing


def test_direct_content_only(downloads):
    assert "scan_001.png" not in describe_directory(str(downloads), now=NOW)


def test_pattern_walks_subfolders(downloads):
    _put(downloads, "Archives/devis.pdf", datetime(2026, 2, 1, 9, 0))

    listing = describe_directory(str(downloads), "*.PDF", now=NOW)

    assert _names(listing) == [
        "facture_edf.pdf", "devis_plombier.pdf", os.path.join("Archives", "devis.pdf"),
        "contrat_bail.pdf"]
    assert "(filtre : *.PDF)" in listing


def test_today_keeps_what_arrived_or_changed_today(downloads):
    listing = describe_directory(str(downloads), period="today", now=NOW)

    assert _names(listing) == ["rapport_annuel.docx", "facture_edf.pdf"]
    assert "créé ou modifié aujourd'hui (01/12/2026) : 2 fichiers, sur 6 éléments" in listing
    assert "Hors période : 4 plus anciens." in listing


def test_yesterday_alone_leaves_today_out(downloads):
    listing = describe_directory(str(downloads), period="yesterday", now=NOW)

    assert _names(listing) == ["notes_reunion.txt"]
    assert "créé ou modifié hier, le 30/11/2026 : 1 fichier, sur 6 éléments" in listing
    assert "Hors période : 2 plus récents, 3 plus anciens." in listing


def test_closed_periods(downloads):
    assert _names(describe_directory(str(downloads), period="last_week", now=NOW)) == [
        "devis_plombier.pdf"]
    assert _names(describe_directory(str(downloads), period="last_month", now=NOW)) == [
        "notes_reunion.txt", "devis_plombier.pdf"]
    assert _names(describe_directory(str(downloads), period="2025", now=NOW)) == [
        "Archives" + os.sep]
    # Modifié en mars, arrivé aujourd'hui : il compte pour mars comme pour aujourd'hui
    march = describe_directory(str(downloads), period="2026-03", now=NOW)
    assert _names(march) == ["rapport_annuel.docx"]
    assert "créé ou modifié du 01/03/2026 au 31/03/2026" in march


def test_open_periods(downloads):
    assert _names(describe_directory(str(downloads), period="week", now=NOW)) == [
        "rapport_annuel.docx", "facture_edf.pdf", "notes_reunion.txt"]
    since = describe_directory(str(downloads), period="since 2026-11-20", now=NOW)
    assert _names(since)[-1] == "devis_plombier.pdf" and "depuis le 20/11/2026" in since
    assert "contrat_bail.pdf" in describe_directory(str(downloads), period="year", now=NOW)
    # Le début de la semaine est dit : le modèle l'inventait (« dal 25/11 »)
    friday = NOW + timedelta(days=3)
    assert "cette semaine (depuis le lundi 30/11/2026)" in describe_directory(
        str(downloads), period="week", now=friday)


def test_nothing_in_the_period_is_an_answer_not_a_failure(downloads):
    """« Aucun … » en tête marquerait l'étape en échec dans l'orchestrateur."""
    listing = describe_directory(str(downloads), period="today", now=NOW + timedelta(days=3))

    assert "aucun élément créé ou modifié aujourd'hui (04/12/2026), sur 6 au total" in listing
    assert "Le plus récent du dossier : rapport_annuel.docx" in listing
    assert not _tool_failed("list_directory", listing)


def test_unknown_period_lists_everything_and_says_so(downloads):
    listing = describe_directory(str(downloads), period="récemment", now=NOW)

    assert listing.startswith("(Période « récemment » non comprise : tout est listé.)")
    assert len(_names(listing)) == 6


def test_long_folder_keeps_the_newest(tmp_path):
    for index in range(MAX_ENTRIES + 20):
        _put(tmp_path, f"fichier_{index:03d}.txt", datetime(2026, 1, 1) + timedelta(days=index))

    listing = describe_directory(str(tmp_path), now=NOW)

    names = _names(listing)
    assert len(names) == MAX_ENTRIES
    assert names[0] == f"fichier_{MAX_ENTRIES + 19:03d}.txt"
    assert "fichier_019.txt" not in listing
    assert "(20 éléments plus anciens non affichés" in listing


def test_hidden_files_are_skipped(downloads):
    _put(downloads, "desktop.ini", NOW)
    _put(downloads, ".cache", NOW)

    listing = describe_directory(str(downloads), now=NOW)

    assert "desktop.ini" not in listing and ".cache" not in listing


def test_missing_and_empty_folders(tmp_path):
    missing = describe_directory(str(tmp_path / "absent"), now=NOW)
    empty = describe_directory(str(tmp_path), now=NOW)

    assert missing.startswith("Erreur : dossier introuvable")
    assert empty.startswith("Aucun fichier trouvé")
    assert _tool_failed("list_directory", missing) and _tool_failed("list_directory", empty)


def test_home_shortcut(monkeypatch, downloads):
    monkeypatch.setenv("USERPROFILE", str(downloads.parent))
    monkeypatch.setenv("HOME", str(downloads.parent))

    assert "facture_edf.pdf" in describe_directory("~/Downloads", now=NOW)


def test_one_file(downloads):
    assert describe_file(str(downloads / "contrat_bail.pdf"), now=NOW) == (
        "3,0 Ko — le 05/01/2026 à 10:00")
    assert describe_file(str(downloads / "absent.pdf"), now=NOW) == ""


# ── outils du chat ─────────────────────────────────────────────────────────

@pytest.fixture(name="tools")
def _tools(monkeypatch):
    """Outils enregistrés par AIEngine : nom → (description, paramètres, fonction)."""
    monkeypatch.setattr(AIEngine, "_memory_auto_extract", staticmethod(lambda: True))
    registered = {}
    engine = AIEngine.__new__(AIEngine)
    engine.logger = logging.getLogger(__name__)
    engine.local_ai = SimpleNamespace(local_llm=None)
    engine.mcp_manager = SimpleNamespace(
        register_local_tool=lambda name, description, parameters, callable_fn: (
            registered.__setitem__(name, (description, parameters, callable_fn))
        ),
        register_mcp_server_from_dict=lambda *_args: None,
        connect_external_servers_sync=lambda: None,
        get_ollama_tools=lambda: list(registered),
    )
    engine._setup_mcp_tools()  # pylint: disable=protected-access
    return registered


def test_chat_tool_lists_with_dates_and_period(downloads, tools):
    description, parameters, list_directory = tools["list_directory"]

    assert "date de création" in description
    assert set(parameters["properties"]) == {"path", "pattern", "period"}
    # Les exemples portent l'année en cours : le modèle la recopie
    assert f"'{date.today().year}-11-20'" in parameters["properties"]["period"]["description"]
    assert "required" not in parameters
    assert "- contrat_bail.pdf (3,0 Ko) — le 05/01/2026 à 10:00" in list_directory(str(downloads))
    recent = list_directory(path=str(downloads), period="since 2026-11-30")
    assert "notes_reunion.txt" in recent and "contrat_bail.pdf" not in recent


def test_chat_tool_accepts_since_from_the_model(downloads, tools):
    """Le modèle nomme parfois la période « since » : une date vaut « depuis »."""
    list_directory = tools["list_directory"][2]

    dated = list_directory(path=str(downloads), since="2026-11-20")
    assert "depuis le 20/11/2026" in dated and "devis_plombier.pdf" in dated
    assert "contrat_bail.pdf" not in list_directory(path=str(downloads), since="last_week")


def test_file_search_gives_dates(downloads, tools):
    description, _parameters, search_local_files = tools["search_local_files"]

    found = search_local_files("contrat", str(downloads))

    assert "dates de création et de modification" in description
    assert found.startswith("Fichiers trouvés (1 max) :\n")
    path, details = found.splitlines()[1:]
    assert path == str(downloads / "contrat_bail.pdf")
    assert details.strip().startswith("(3,0 Ko — ") and details.strip().endswith(")")
