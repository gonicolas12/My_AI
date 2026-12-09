"""
Tests des skills (core/skills.py) : noms, SKILL.md, création, modification,
activation, suppression, import (.md, .zip, .skill, dossier, plusieurs skills,
archives piégées), conflits, export et retour, lecture des fichiers d'un skill.

Chaque test a son dossier data/skills/ (tests/conftest.py, _isolated_skills).
"""

import io
import json
import zipfile
from pathlib import Path

import pytest

from core import skills
from core.i18n import set_language
from core.skills import (SKILL_FILE, SkillConflict, SkillError, SkillNotFound,
                         draft_from_markdown, drafts_from_bytes, is_valid_name,
                         render_skill_md, slugify, split_frontmatter)

MAIL = ("Rédige des e-mails professionnels clairs. À utiliser quand l'utilisateur demande "
        "d'écrire ou de relire un mail.")
STEPS = "# Rédaction\n\n- Salue la personne\n- Va droit au but\n- Conclus poliment"


@pytest.fixture(name="lib")
def lib_fixture():
    return skills.library()


def _zip(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _skill_md(name, description, body="Instructions", extra=""):
    return f"---\nname: {name}\ndescription: {description}\n{extra}---\n\n{body}\n"


# ── Noms ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text, slug", [
    ("Rédaction de mails PRO", "redaction-de-mails-pro"),
    ("  --code__review--  ", "code-review"),
    ("Ça marche : déjà !", "ca-marche-deja"),
    ("メール作成", "メール作成"),
    ("ガイド", "ガイド"),  # le dakuten n'est pas un accent latin : il reste
    ("написание писем", "написание-писем"),
    ("스킬 만들기", "스킬-만들기"),
    ("x" * 80, "x" * 64),
])
def test_slugify_follows_the_agent_skills_rules(text, slug):
    assert slugify(text) == slug
    assert is_valid_name(slug)


def test_invalid_names():
    assert not is_valid_name("Rédaction")
    assert not is_valid_name("a--b")
    assert not is_valid_name("-a")
    assert not is_valid_name("")


# ── SKILL.md ─────────────────────────────────────────────────────────────────


def test_frontmatter_is_split_from_the_body():
    block, body = split_frontmatter("\ufeff---\nname: a\n---\n# Titre\nTexte")
    assert block == "name: a\n" and body == "# Titre\nTexte"
    assert split_frontmatter("# Pas d'en-tête") == (None, "# Pas d'en-tête")
    # « --- » sans fin : pas d'en-tête
    assert split_frontmatter("---\nname: a\n# Titre")[0] is None


def test_a_header_yaml_refuses_is_still_read():
    """« description: À utiliser quand : … » : deux-points non protégés, courant à la main."""
    draft = draft_from_markdown("---\nname: revue\ndescription: Revue de code. Quand : une PR\n"
                                "  arrive à relire\nlicense: MIT\n---\nCorps")
    assert draft.name == "revue"
    assert draft.description == "Revue de code. Quand : une PR arrive à relire"
    assert draft.meta == {"license": "MIT"} and draft.instructions == "Corps"


def test_a_markdown_file_without_header_gets_a_name_and_a_description():
    draft = draft_from_markdown("# Relecture de contrat\n\nRelis un contrat et signale les "
                                "clauses risquées.\n\n## Étapes\n- Lire", fallback_name="x")
    assert draft.name == "Relecture de contrat"
    assert draft.description == "Relis un contrat et signale les clauses risquées."


def test_rendered_skill_md_reads_back_the_same():
    meta = {"license": "Apache-2.0", "metadata": {"author": "moi", "version": "1.0"},
            "allowed-tools": "Read Write"}
    text = render_skill_md("revue", "Revue: de code", "# Étapes\n- Lire", meta)
    assert text.startswith("---\nname: revue\ndescription:")
    draft = draft_from_markdown(text)
    assert (draft.name, draft.description, draft.instructions) == ("revue", "Revue: de code",
                                                                    "# Étapes\n- Lire")
    assert draft.meta == meta


# ── Création, modification, activation, suppression ─────────────────────────


def test_create_writes_a_standard_skill_folder(lib):
    skill = lib.create("Rédaction mail", MAIL, STEPS)
    assert skill.name == "redaction-mail" and skill.enabled and skill.origin == "manual"
    folder = skills.SKILLS_DIR / "redaction-mail"
    text = (folder / SKILL_FILE).read_text(encoding="utf-8")
    assert text.startswith("---\nname: redaction-mail\n")
    assert draft_from_markdown(text).instructions == STEPS
    state = json.loads((skills.SKILLS_DIR / ".skills.json").read_text(encoding="utf-8"))
    assert state["skills"]["redaction-mail"]["id"] == skill.id


def test_create_refuses_what_the_standard_refuses(lib):
    lib.create("mail", MAIL, STEPS)
    with pytest.raises(SkillError) as taken:
        lib.create("Mail", MAIL, STEPS)
    assert taken.value.key == "skills.error.exists"
    with pytest.raises(SkillError) as empty:
        lib.create("autre", "  ", STEPS)
    assert empty.value.key == "skills.error.noDescription"
    with pytest.raises(SkillError) as long_text:
        lib.create("autre", "x" * 1025, STEPS)
    assert long_text.value.key == "skills.error.descriptionTooLong"
    with pytest.raises(SkillError) as nothing:
        lib.create("autre", MAIL, " ")
    assert nothing.value.key == "skills.error.noInstructions"
    with pytest.raises(SkillError):
        lib.create("!!!", MAIL, STEPS)


def test_errors_speak_the_language_of_the_window_and_english_to_the_model(lib):
    set_language("fr")
    with pytest.raises(SkillNotFound) as missing:
        lib.require("absent")
    assert str(missing.value) == "Aucun skill ne s'appelle « absent »."
    assert missing.value.for_model() == "No skill is named “absent”."
    set_language("en")
    try:
        with pytest.raises(SkillNotFound) as missing:
            lib.require("absent")
        assert str(missing.value) == "No skill is named “absent”."
        assert missing.value.for_model() == "No skill is named “absent”."
    finally:
        set_language("fr")


def test_update_keeps_the_id_the_state_and_the_other_files(lib):
    skill = lib.create("mail", MAIL, STEPS)
    (skills.SKILLS_DIR / "mail" / "modeles").mkdir()
    (skills.SKILLS_DIR / "mail" / "modeles" / "relance.md").write_text("Relance", "utf-8")
    lib.set_enabled("mail", False)

    renamed = lib.update(skill.id, name="Mail pro", description="Nouvelle description")
    assert renamed.name == "mail-pro" and renamed.id == skill.id and not renamed.enabled
    assert renamed.instructions == STEPS
    assert not (skills.SKILLS_DIR / "mail").exists()
    assert (skills.SKILLS_DIR / "mail-pro" / "modeles" / "relance.md").is_file()
    assert lib.get("mail") is None and lib.get(skill.id).name == "mail-pro"

    same = lib.update("mail-pro", description="Nouvelle description")
    assert same.updated == renamed.updated  # rien n'a changé : rien n'est réécrit

    lib.create("autre", MAIL, STEPS)
    with pytest.raises(SkillError) as taken:
        lib.update("autre", name="mail-pro")
    assert taken.value.key == "skills.error.exists"


def test_get_finds_a_skill_written_another_way(lib):
    skill = lib.create("redaction-mail", MAIL, STEPS)
    for ref in ("redaction-mail", skill.id, "Rédaction mail", "« redaction_mail »",
                "REDACTION-MAIL"):
        assert lib.get(ref).id == skill.id, ref
    with pytest.raises(SkillNotFound) as missing:
        lib.require("rien")
    assert "redaction-mail" in str(missing.value)


def test_enabled_and_delete(lib):
    lib.create("a", MAIL, STEPS)
    lib.create("b", MAIL, STEPS)
    lib.set_enabled("a", False)
    assert [skill.name for skill in lib.enabled()] == ["b"]
    assert not lib.get("a").enabled  # gardé d'une lecture à l'autre
    deleted = lib.delete("b")
    assert deleted.name == "b" and not (skills.SKILLS_DIR / "b").exists()
    assert [skill.name for skill in lib.list()] == ["a"]
    with pytest.raises(SkillNotFound):
        lib.delete("b")


def test_a_folder_copied_by_hand_appears_and_one_removed_is_forgotten(lib):
    folder = skills.SKILLS_DIR / "fait-main"
    folder.mkdir(parents=True)
    (folder / "skill.md").write_text(_skill_md("autre-nom", "Copié à la main"), "utf-8")
    found = lib.get("fait-main")
    assert found is not None and found.description == "Copié à la main"
    assert found.origin == "manual" and found.enabled
    # Le dossier fait foi : son nom est celui du skill
    assert lib.update("fait-main", description="Réécrit").name == "fait-main"
    assert (folder / SKILL_FILE).is_file()
    import shutil  # pylint: disable=import-outside-toplevel
    shutil.rmtree(folder)
    assert lib.list() == []
    state = json.loads((skills.SKILLS_DIR / ".skills.json").read_text(encoding="utf-8"))
    assert state["skills"] == {}


def test_listeners_hear_every_change(lib):
    heard = []
    remove = lib.add_listener(lambda action, skill: heard.append((action, skill["name"])))
    skill = lib.create("a", MAIL, STEPS)
    lib.update(skill.id, description="Autre")
    lib.set_enabled("a", False)
    lib.import_drafts(drafts_from_bytes("b.md", _skill_md("b", "B").encode()))
    lib.delete("a")
    remove()
    lib.delete("b")
    assert heard == [("created", "a"), ("updated", "a"), ("enabled", "a"), ("imported", "b"),
                     ("deleted", "a")]


def test_library_follows_skills_dir(tmp_path, monkeypatch):
    first = skills.library()
    assert first is skills.library()
    monkeypatch.setattr(skills, "SKILLS_DIR", tmp_path / "ailleurs")
    assert skills.library() is not first
    assert skills.library().directory == tmp_path / "ailleurs"


# ── Import ───────────────────────────────────────────────────────────────────


def test_import_a_markdown_file(lib, tmp_path):
    path = tmp_path / "SKILL.md"
    path.write_text(_skill_md("relecture", "Relis un texte", "# Relecture\n- Lire",
                              extra="license: MIT\n"), "utf-8")
    result = lib.import_paths([str(path)])
    assert [skill.name for skill in result.imported] == ["relecture"] and not result.failed
    skill = lib.get("relecture")
    assert skill.origin == "import" and skill.meta == {"license": "MIT"}
    assert skill.instructions == "# Relecture\n- Lire"


def test_import_an_archive_that_holds_the_skill_folder(lib):
    """Archive qui contient le dossier du skill (« pdf-outils/SKILL.md ») : sa forme
    habituelle, à l'export comme à l'import."""
    data = _zip({"pdf-outils/SKILL.md": _skill_md("pdf-outils", "Outils PDF"),
                 "pdf-outils/reference.md": "Référence",
                 "pdf-outils/scripts/fusion.py": "print('ok')",
                 "__MACOSX/pdf-outils/._SKILL.md": "x",
                 "pdf-outils/.DS_Store": "x"})
    for name in ("pdf-outils.zip", "pdf-outils.skill"):
        drafts = drafts_from_bytes(name, data)
        assert len(drafts) == 1
        assert sorted(drafts[0].files) == ["reference.md", "scripts/fusion.py"]
    result = lib.import_drafts(drafts_from_bytes("pdf-outils.skill", data))
    skill = result.imported[0]
    assert skill.name == "pdf-outils"
    assert [path for path, _size in skill.files()] == ["reference.md", "scripts/fusion.py"]


def test_import_an_archive_with_its_skill_md_at_the_root_and_several_skills():
    root = drafts_from_bytes("revue.zip", _zip({"SKILL.md": _skill_md("revue", "Revue"),
                                                "notes.md": "n"}))
    assert [(draft.name, sorted(draft.files)) for draft in root] == [("revue", ["notes.md"])]
    several = drafts_from_bytes("pack.zip", _zip({
        "pack/a/SKILL.md": _skill_md("a", "A"), "pack/a/x.md": "x",
        "pack/b/SKILL.md": _skill_md("b", "B"), "pack/b/y.md": "y"}))
    assert [(draft.name, sorted(draft.files)) for draft in several] == [
        ("a", ["x.md"]), ("b", ["y.md"])]
    # Un skill rangé dans un autre : ses fichiers ne sont qu'à lui
    nested = drafts_from_bytes("n.zip", _zip({
        "SKILL.md": _skill_md("haut", "H"), "a.md": "a",
        "bas/SKILL.md": _skill_md("bas", "B"), "bas/b.md": "b"}))
    assert [(draft.name, sorted(draft.files)) for draft in nested] == [
        ("haut", ["a.md"]), ("bas", ["b.md"])]


def test_archives_cannot_write_outside_the_skill():
    drafts = drafts_from_bytes("piege.zip", _zip({
        "s/SKILL.md": _skill_md("s", "S"), "s/../../evil.txt": "x", "/abs.txt": "x",
        "C:/win.txt": "x", "s/ok.md": "ok"}))
    assert sorted(drafts[0].files) == ["ok.md"]


def test_import_refusals(lib, tmp_path, monkeypatch):
    for name, data, key in (
            ("vide.zip", _zip({"notes.md": "rien"}), "skills.error.noSkillFile"),
            ("casse.zip", b"pas une archive", "skills.error.badArchive"),
            ("image.png", b"\x89PNG", "skills.error.unsupported")):
        with pytest.raises(SkillError) as refused:
            drafts_from_bytes(name, data)
        assert refused.value.key == key, name
    # Un .skill qui n'est pas une archive : un SKILL.md
    assert drafts_from_bytes("texte.skill", _skill_md("t", "T").encode())[0].name == "t"
    # import_paths range les refus à part et importe le reste
    good = tmp_path / "ok.md"
    good.write_text(_skill_md("ok", "OK"), "utf-8")
    result = lib.import_paths([str(tmp_path / "absent.md"), str(good)])
    assert [skill.name for skill in result.imported] == ["ok"]
    assert [source for source, _error in result.failed] == ["absent.md"]
    monkeypatch.setattr(skills, "FILE_MAX", 10)
    with pytest.raises(SkillError) as too_big:
        drafts_from_bytes("gros.zip", _zip({"g/SKILL.md": _skill_md("g", "G"),
                                            "g/data.bin": "0123456789ABC"}))
    assert too_big.value.key == "skills.error.fileTooBig"


def test_import_a_folder(lib, tmp_path):
    folder = tmp_path / "mes-skills"
    (folder / "un").mkdir(parents=True)
    (folder / "un" / "SKILL.md").write_text(_skill_md("un", "Un"), "utf-8")
    (folder / "deux" / "refs").mkdir(parents=True)
    (folder / "deux" / "SKILL.md").write_text(_skill_md("deux", "Deux"), "utf-8")
    (folder / "deux" / "refs" / "r.md").write_text("r", "utf-8")
    result = lib.import_paths([str(folder)])
    assert sorted(skill.name for skill in result.imported) == ["deux", "un"]
    assert lib.get("deux").files()[0][0] == "refs/r.md"


def test_conflicts_ask_then_replace_or_keep_both(lib):
    original = lib.create("revue", "Ancienne", STEPS)
    lib.set_enabled("revue", False)
    data = _skill_md("revue", "Nouvelle").encode()
    with pytest.raises(SkillConflict) as asked:
        lib.import_drafts(drafts_from_bytes("revue.md", data))
    assert asked.value.names == ["revue"]
    assert lib.get("revue").description == "Ancienne"  # rien d'écrit

    kept = lib.import_drafts(drafts_from_bytes("revue.md", data), on_conflict="keep")
    assert [skill.name for skill in kept.imported] == ["revue-2"]
    replaced = lib.import_drafts(drafts_from_bytes("revue.md", data), on_conflict="replace")
    skill = replaced.imported[0]
    assert (skill.name, skill.description, skill.id, skill.enabled) == (
        "revue", "Nouvelle", original.id, False)
    # Deux skills du même nom dans un même import : le second à côté
    twice = drafts_from_bytes("pack.zip", _zip({"a/SKILL.md": _skill_md("double", "1"),
                                                "b/SKILL.md": _skill_md("double", "2")}))
    with pytest.raises(SkillConflict):
        lib.import_drafts(twice)
    assert [skill.name for skill in lib.import_drafts(twice, on_conflict="keep").imported] == [
        "double", "double-2"]


# ── Export ───────────────────────────────────────────────────────────────────


def test_export_then_import_gives_back_the_same_skill(lib, tmp_path, monkeypatch):
    lib.import_drafts(drafts_from_bytes("revue.zip", _zip({
        "revue/SKILL.md": _skill_md("revue", "Revue de code", "# Étapes",
                                    extra="license: MIT\nmetadata:\n  author: moi\n"),
        "revue/checklist.md": "- [ ] tests"})))
    archive = lib.export("revue", "zip", tmp_path / "revue.zip")
    assert sorted(zipfile.ZipFile(archive).namelist()) == ["revue/SKILL.md",
                                                            "revue/checklist.md"]
    skill_file = lib.export("revue", "skill", tmp_path / "revue.skill")
    markdown = lib.export("revue", "md", tmp_path / "revue.md")
    assert markdown.read_text(encoding="utf-8").startswith("---\nname: revue\n")

    monkeypatch.setattr(skills, "SKILLS_DIR", tmp_path / "autre")
    other = skills.library()
    imported = other.import_paths([str(skill_file)]).imported[0]
    assert (imported.name, imported.description, imported.instructions) == (
        "revue", "Revue de code", "# Étapes")
    assert imported.meta == {"license": "MIT", "metadata": {"author": "moi"}}
    assert [path for path, _size in imported.files()] == ["checklist.md"]


def test_export_without_dialog_and_export_all(lib, tmp_path):
    with pytest.raises(SkillError) as nothing:
        lib.export_all()
    assert nothing.value.key == "skills.error.nothingToExport"
    lib.create("a", MAIL, STEPS)
    lib.create("b", MAIL, STEPS)
    path = lib.export("a", "zip")
    assert path == skills.EXPORT_DIR / "a.zip" and path.is_file()
    everything = lib.export_all(tmp_path / "tous.zip")
    assert sorted(zipfile.ZipFile(everything).namelist()) == ["a/SKILL.md", "b/SKILL.md"]
    with pytest.raises(SkillError):
        lib.export("a", "pdf")


# ── Fichiers d'un skill ──────────────────────────────────────────────────────


def test_read_file_stays_inside_the_skill(lib):
    lib.import_drafts(drafts_from_bytes("s.zip", _zip({
        "s/SKILL.md": _skill_md("s", "S", "Lis reference.md"), "s/reference.md": "Référence",
        "s/logo.bin": b"\x00\x01\x02binaire"})))
    lib.create("voisin", MAIL, "secret du voisin")
    assert lib.read_file("s", "reference.md") == "Référence"
    assert lib.read_file("s", "SKILL.md") == "Lis reference.md"
    for wanted in ("../voisin/SKILL.md", "absent.md", "C:/Windows/win.ini"):
        with pytest.raises(SkillError) as refused:
            lib.read_file("s", wanted)
        assert refused.value.key == "skills.error.fileNotFound", wanted
        assert "reference.md" in str(refused.value)
    with pytest.raises(SkillError) as binary:
        lib.read_file("s", "logo.bin")
    assert binary.value.key == "skills.error.binaryFile"


def test_skill_views_for_the_window(lib):
    lib.import_drafts(drafts_from_bytes("s.zip", _zip({
        "s/SKILL.md": _skill_md("s", "S", "Corps", extra="metadata:\n  version: '1.0'\n"),
        "s/a.md": "a"})))
    view = lib.get("s").view()
    assert view["instructions"] == "Corps" and view["files"] == [{"path": "a.md", "size": 1}]
    assert view["meta"] == {"metadata": "{version: '1.0'}"}
    # Chemin complet du dossier : la fenêtre ouvre l'aperçu d'un fichier
    assert Path(view["folder"]).is_absolute() and (Path(view["folder"]) / "a.md").is_file()
    assert set(lib.get("s").summary()) == {"id", "name", "description", "enabled", "created",
                                           "updated", "origin"}


def test_files_are_found_the_way_the_model_writes_them(lib):
    """Le vrai modèle cherchait « references/regles.md » sur le disque, ou à un chemin
    inventé : chemin relatif, chemin complet, fin d'un chemin inventé, nom seul."""
    skill = lib.create("fiche", MAIL, STEPS)
    lib.add_files("fiche", {"references/regles.md": b"r", "assets/modele.md": b"m",
                            "a/notes.txt": b"1", "b/notes.txt": b"2"})
    skill = lib.get("fiche")
    folder = skill.folder.resolve()
    assert skill.find_file("references/regles.md") == "references/regles.md"
    assert skill.find_file("references\\REGLES.md") == "references/regles.md"
    assert skill.find_file("./assets/modele.md") == "assets/modele.md"
    assert skill.find_file(str(folder / "references" / "regles.md")) == "references/regles.md"
    assert skill.find_file("C:/Users/x/skills/fiche/references/regles.md") \
        == "references/regles.md"
    assert skill.find_file("modele.md") == "assets/modele.md"
    # Deux fichiers du même nom : il faut dire lequel
    assert skill.find_file("notes.txt") is None
    assert skill.find_file("b/notes.txt") == "b/notes.txt"
    assert skill.find_file("absent.md") is None and skill.find_file("") is None
    assert lib.read_file("fiche", "C:\\inventé\\fiche\\references\\regles.md") == "r"


def test_add_and_remove_files(lib, tmp_path):
    lib.create("fiche", MAIL, STEPS)
    heard = []
    lib.add_listener(lambda action, skill: heard.append((action, skill["name"])))
    source = tmp_path / "catalogue.csv"
    source.write_text("ref,nom\nREF-1,Lampe\n", encoding="utf-8")
    before = lib.get("fiche").updated
    skill = lib.add_files("fiche", {"references/catalogue.csv": source,
                                    "assets/modele.md": "## {nom}".encode("utf-8")})
    assert [path for path, _size in skill.files()] == ["assets/modele.md",
                                                       "references/catalogue.csv"]
    assert lib.read_file("fiche", "references/catalogue.csv").startswith("ref,nom")
    assert heard == [("updated", "fiche")] and skill.updated >= before
    # Même chemin : remplacé
    lib.add_files("fiche", {"assets/modele.md": b"v2"})
    assert lib.read_file("fiche", "assets/modele.md") == "v2"
    assert lib.get("fiche").instructions == STEPS
    # Retiré : le dossier vidé part avec lui, SKILL.md reste
    skill = lib.remove_files("fiche", ["assets/modele.md"])
    assert [path for path, _size in skill.files()] == ["references/catalogue.csv"]
    assert not (skill.folder / "assets").exists() and (skill.folder / SKILL_FILE).is_file()
    with pytest.raises(SkillError) as missing:
        lib.remove_files("fiche", ["absent.md"])
    assert missing.value.key == "skills.error.fileNotFound"


def test_added_files_follow_the_rules_of_an_import(lib, tmp_path, monkeypatch):
    lib.create("fiche", MAIL, STEPS)
    for path, key in (("SKILL.md", "skills.error.reservedFile"),
                      ("refs/skill.md", "skills.error.reservedFile"),
                      ("../voisin.md", "skills.error.badFilePath"),
                      ("C:/Windows/x.md", "skills.error.badFilePath"),
                      ("", "skills.error.badFilePath")):
        with pytest.raises(SkillError) as refused:
            lib.add_files("fiche", {path: b"x"})
        assert refused.value.key == key, path
    with pytest.raises(SkillError) as absent:
        lib.add_files("fiche", {"a.md": tmp_path / "absent.md"})
    assert absent.value.key == "skills.error.missingFile"
    monkeypatch.setattr(skills, "FILE_MAX", 10)
    with pytest.raises(SkillError) as big:
        lib.add_files("fiche", {"gros.bin": b"x" * 11})
    assert big.value.key == "skills.error.fileTooBig" and "gros.bin" in str(big.value)
    monkeypatch.setattr(skills, "FILES_MAX", 2)
    lib.add_files("fiche", {"a.md": b"a", "b.md": b"b"})
    with pytest.raises(SkillError) as many:
        lib.add_files("fiche", {"c.md": b"c"})
    assert many.value.key == "skills.error.tooManyFiles"
    monkeypatch.setattr(skills, "FILES_MAX", 500)
    monkeypatch.setattr(skills, "TOTAL_MAX", 15)
    with pytest.raises(SkillError) as total:
        lib.add_files("fiche", {"c.md": b"c" * 10, "d.md": b"d" * 10})
    assert total.value.key == "skills.error.tooBig"
    # Rien n'est écrit quand l'ajout est refusé
    assert [path for path, _size in lib.get("fiche").files()] == ["a.md", "b.md"]


def test_add_paths_keeps_the_folders(lib, tmp_path):
    lib.create("fiche", MAIL, STEPS)
    refs = tmp_path / "references"
    (refs / "sous").mkdir(parents=True)
    (refs / "regles.md").write_text("r", encoding="utf-8")
    (refs / "sous" / "b.md").write_text("b", encoding="utf-8")
    (refs / "Thumbs.db").write_bytes(b"x")
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG")
    skill = lib.add_paths("fiche", [str(refs), str(logo)])
    assert [path for path, _size in skill.files()] == [
        "logo.png", "references/regles.md", "references/sous/b.md"]
    skill = lib.add_paths("fiche", [str(logo)], folder="assets")
    assert "assets/logo.png" in [path for path, _size in skill.files()]
    with pytest.raises(SkillError) as missing:
        lib.add_paths("fiche", [str(tmp_path / "absent.txt")])
    assert missing.value.key == "skills.error.missingFile"


def test_documents_and_other_texts_are_read(lib, monkeypatch):
    """PDF, Word, Excel, PowerPoint : leur texte (processors/attachments.py), extrait une
    fois tant qu'ils ne changent pas ; texte UTF-16 ; une image n'est pas du texte."""
    from processors import attachments  # pylint: disable=import-outside-toplevel

    calls = []

    def extract(path, file_type=""):
        calls.append(Path(path).name)
        return f"Texte de {Path(path).name}"

    monkeypatch.setattr(attachments, "read_attachment_text", extract)
    lib.create("fiche", MAIL, STEPS)
    lib.add_files("fiche", {"references/procedure.pdf": b"%PDF-1.4 \x00\x01",
                            "notes.txt": "Notes en UTF-16".encode("utf-16"),
                            "config.conf": b"cle = valeur",
                            "logo.png": b"\x89PNG\r\n", "data.bin": b"\x00\x01\x02"})
    assert lib.read_file("fiche", "procedure.pdf") == "Texte de procedure.pdf"
    assert lib.read_file("fiche", "references/procedure.pdf") == "Texte de procedure.pdf"
    assert calls == ["procedure.pdf"]
    assert lib.read_file("fiche", "notes.txt") == "Notes en UTF-16"
    assert lib.read_file("fiche", "config.conf") == "cle = valeur"
    for name in ("logo.png", "data.bin"):
        with pytest.raises(SkillError) as binary:
            lib.read_file("fiche", name)
        assert binary.value.key == "skills.error.binaryFile", name

    def broken(path, file_type=""):
        raise ValueError("Aucun texte reconnu dans ce PDF")

    monkeypatch.setattr(attachments, "read_attachment_text", broken)
    lib.add_files("fiche", {"scan.pdf": b"%PDF-1.4"})
    with pytest.raises(SkillError) as unreadable:
        lib.read_file("fiche", "scan.pdf")
    assert unreadable.value.key == "skills.error.unreadableFile"
    assert "Aucun texte reconnu" in str(unreadable.value)


def test_kinds_and_short_texts_for_the_model(lib):
    assert [skills.file_kind(path) for path in (
        "references/a.md", "scripts/run.js", "check.py", "assets/x.py", "doc.docx", "img.PNG",
        "LICENSE", "x.conf")] == ["text", "script", "script", "text", "document", "image",
                                  "text", "other"]
    lib.create("fiche", MAIL, STEPS)
    lib.add_files("fiche", {"court.md": b"court", "long.md": b"x" * 500,
                            "binaire.conf": b"\x00\x01"})
    skill = lib.get("fiche")
    assert skill.read_text("court.md", 100) == "court"
    assert skill.read_text("long.md", 100) is None
    assert skill.read_text("binaire.conf", 100) is None and not skill.is_text("binaire.conf")
    assert skill.read_text("absent.md", 100) is None


def test_skills_dir_is_the_tests_own(lib):
    """Garde-fou : jamais le data/skills/ de l'utilisateur pendant les tests."""
    assert Path("data/skills").resolve() != skills.SKILLS_DIR.resolve()
    lib.create("a", MAIL, STEPS)
    assert (skills.SKILLS_DIR / "a").is_dir()
