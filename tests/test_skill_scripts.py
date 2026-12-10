"""
Scripts des skills (core/skill_scripts.py) : interpréteur selon l'extension, dossier
de travail (copie du skill tenue à jour, fichiers joints, fichiers écrits par le
modèle), compte rendu au modèle, fichiers produits, délai, arrêt, refus.

Les scripts tournent pour de vrai, avec le Python des tests. Chaque test a son
dossier de travail et ses skills (tests/conftest.py, _isolated_skills).
"""

import hashlib
import os
import sys
import time
from pathlib import Path

import pytest

from core import skill_scripts, skills
from core.skills import SkillError

DESCRIPTION = "Vérifie des numéros CAS. À utiliser quand l'utilisateur donne un numéro CAS."
STEPS = "Lance `python scripts/verifier.py <cas>`."
VERIFIER = """import sys
from pathlib import Path

cas = sys.argv[1]
digits = cas.replace("-", "")
total = sum((index + 1) * int(digit) for index, digit in enumerate(reversed(digits[:-1])))
valid = total % 10 == int(digits[-1])
known = Path("references/connus.csv").read_text(encoding="utf-8")
print(f"{cas} : {'valide' if valid else 'invalide'}, connu : {cas in known}")
Path("rapport.txt").write_text(f"{cas};{valid}", encoding="utf-8")
"""


@pytest.fixture(name="lib")
def lib_fixture():
    library = skills.library()
    library.create("verif-cas", DESCRIPTION, STEPS)
    library.add_files("verif-cas", {"scripts/verifier.py": VERIFIER.encode("utf-8"),
                                    "references/connus.csv": b"64-17-5;ethanol\n"})
    return library


def _script(lib, relative, code):
    lib.add_files("verif-cas", {relative: code.encode("utf-8")})


def _run(lib, script, *args, **kwargs):
    """Lance un script, les fichiers du skill validés tels qu'ils sont (ce que fait
    l'accord de l'utilisateur, core/skill_tools.py)."""
    skill_scripts.approve(lib, skill_scripts.review(lib, lib.require("verif-cas")))
    return skill_scripts.run(lib, "verif-cas", script, *args, **kwargs)


def test_interpreters_follow_the_extension(monkeypatch):
    python = skill_scripts.interpreter("scripts/a.py")
    assert python[1:] == ["-X", "utf8"] and Path(python[0]).name.lower().startswith("python")
    assert skill_scripts.interpreter("references/a.csv") is None
    assert skill_scripts.is_runnable("scripts/a.py") and not skill_scripts.is_runnable("a.md")
    monkeypatch.setattr(skill_scripts.shutil, "which", lambda _name: None)
    monkeypatch.setattr(skill_scripts, "_bash", lambda: None)
    assert skill_scripts.interpreter("run.js") is None
    assert skill_scripts.missing_interpreter("run.js") == "node"
    assert skill_scripts.missing_interpreter("run.sh") == "bash"
    assert skill_scripts.missing_interpreter("scripts/a.py") == ""


def test_pythonw_runs_scripts_with_its_console_python(monkeypatch, tmp_path):
    """Lancement épinglé : pythonw.exe n'a pas de sortie standard à rendre."""
    (tmp_path / "pythonw.exe").write_bytes(b"")
    (tmp_path / "python.exe").write_bytes(b"")
    monkeypatch.setattr(skill_scripts.sys, "executable", str(tmp_path / "pythonw.exe"))
    assert skill_scripts.interpreter("a.py")[0] == str(tmp_path / "python.exe")


def test_a_script_runs_in_the_work_folder_of_its_skill(lib):
    done = _run(lib, "scripts/verifier.py", ["64-17-5"])
    assert done.ok and done.exit_code == 0
    assert done.stdout.strip() == "64-17-5 : valide, connu : True"
    folder = Path(done.folder)
    assert folder == (skill_scripts.WORK_ROOT / "verif-cas").resolve()
    assert done.produced == [str(folder / "rapport.txt")]
    # Le skill lui-même ne change pas, sa copie n'a pas de SKILL.md
    skill = lib.get("verif-cas")
    assert not (skill.folder / "rapport.txt").exists()
    assert not (folder / "SKILL.md").exists()
    text = done.for_model()
    assert text.startswith("Script « scripts/verifier.py 64-17-5 » of the skill « verif-cas » run "
                           f"in {folder} (exit code 0, ")
    assert "Output:\n64-17-5 : valide, connu : True" in text
    assert "Files created or modified in this folder: rapport.txt." in text


def test_the_copy_follows_the_skill(lib):
    """Une copie qu'un script a modifiée est remise comme dans le skill ; un fichier du
    skill modifié depuis est recopié."""
    _script(lib, "scripts/abime.py",
            "from pathlib import Path\nPath('references/connus.csv').write_text('abîmé')\n")
    done = _run(lib, "scripts/abime.py")
    copy = Path(done.folder) / "references" / "connus.csv"
    assert copy.read_text(encoding="utf-8") == "abîmé"
    assert done.produced == [str(copy)]
    time.sleep(1.1)  # date à la seconde près
    lib.add_files("verif-cas", {"references/connus.csv": b"50-00-0;formol\n"})
    again = _run(lib, "scripts/verifier.py", ["50-00-0"])
    assert again.stdout.strip() == "50-00-0 : valide, connu : True"
    assert (lib.get("verif-cas").folder / "references" / "connus.csv").read_bytes() \
        == b"50-00-0;formol\n"


def test_joined_files_and_files_written_by_the_model(lib, tmp_path):
    fds = tmp_path / "fds.pdf"
    fds.write_bytes(b"%PDF-1.4")
    clash = tmp_path / "connus.csv"
    clash.write_text("autre", encoding="utf-8")
    _script(lib, "scripts/lister.py",
            "import os\nprint(sorted(name for name in os.listdir('.') if '.' in name))\n")
    done = _run(lib, "scripts/lister.py",
                attachments=[(str(fds), "fds.pdf"),
                             (str(clash), "references/connus.csv")],
                inputs={"fiche.json": '{"cas": "64-17-5"}'})
    assert done.stdout.strip() == "['connus.csv', 'fds.pdf', 'fiche.json']"
    assert done.attachments == ["fds.pdf", "connus.csv"] and done.inputs == ["fiche.json"]
    assert done.produced == []
    assert "Attached files copied into this folder: fds.pdf, connus.csv." in done.for_model()
    for inputs, key in (({"references/connus.csv": "x"}, "skills.error.inputIsSkillFile"),
                        ({"../hors.txt": "x"}, "skills.error.badFilePath"),
                        ({"SKILL.md": "x"}, "skills.error.badFilePath"),
                        ({f"f{index}.txt": "x" for index in range(11)},
                         "skills.error.tooManyInputs")):
        with pytest.raises(SkillError) as refused:
            _run(lib, "scripts/lister.py", inputs=inputs)
        assert refused.value.key == key


def test_failures_are_told_to_the_model(lib):
    _script(lib, "scripts/casse.py", "import module_qui_n_existe_pas\n")
    _script(lib, "scripts/echoue.py", "import sys\nprint('début')\nsys.exit(3)\n")
    missing = _run(lib, "scripts/casse.py")
    assert not missing.ok and missing.exit_code == 1
    assert "The Python module « module_qui_n_existe_pas » is missing" in missing.for_model()
    failed = _run(lib, "scripts/echoue.py")
    assert failed.exit_code == 3
    text = failed.for_model()
    assert "(exit code 3, " in text and "Output:\ndébut" in text
    assert "The script did not succeed" in text


def test_a_script_that_runs_too_long_or_is_stopped_is_killed(lib):
    _script(lib, "scripts/lent.py", "import time\ntime.sleep(60)\n")
    began = time.monotonic()
    slow = _run(lib, "scripts/lent.py", timeout=1)
    assert slow.timed_out and not slow.ok and time.monotonic() - began < 30
    assert "stopped after 1 s" in slow.for_model()
    asked = []
    stopped = _run(lib, "scripts/lent.py",
                   should_stop=lambda: asked.append(1) or len(asked) > 2)
    assert stopped.stopped and not stopped.timed_out
    assert "the user stopped the reply" in stopped.for_model()


def test_what_cannot_run_is_refused_before_asking(lib, monkeypatch):
    for script, key in (("absent.py", "skills.error.scriptNotFound"),
                        ("references/connus.csv", "skills.error.notAScript")):
        with pytest.raises(SkillError) as refused:
            skill_scripts.resolve(lib, "verif-cas", script)
        assert refused.value.key == key
    _script(lib, "scripts/outil.sh", "echo ok\n")
    monkeypatch.setattr(skill_scripts, "_bash", lambda: None)
    with pytest.raises(SkillError) as missing:
        skill_scripts.resolve(lib, "verif-cas", "scripts/outil.sh")
    assert missing.value.key == "skills.error.noInterpreter" and "bash" in str(missing.value)
    # Le chemin s'écrit comme le modèle l'écrit
    assert skill_scripts.resolve(lib, "verif-cas", "verifier.py")[1] == "scripts/verifier.py"


def test_long_output_keeps_its_start_and_its_end(lib):
    _script(lib, "scripts/bavard.py",
            "import sys\nprint('DEBUT' + 'x' * 30000 + 'FIN')\n"
            "print('ERREUR' + 'y' * 30000 + 'DERNIERE', file=sys.stderr)\n")
    text = _run(lib, "scripts/bavard.py").for_model()
    assert len(text) < skill_scripts.OUTPUT_MAX + 1000
    for mark in ("DEBUT", "FIN", "ERREUR", "DERNIERE", "characters cut"):
        assert mark in text, mark


def test_the_scripts_of_a_skill():
    assert sys.executable
    library = skills.library()
    skill = library.create("sans", DESCRIPTION, STEPS)
    assert skill_scripts.runnable_files(skill) == []
    library.add_files("sans", {"scripts/a.py": b"", "references/b.csv": b"", "c.ps1": b""})
    assert skill_scripts.runnable_files(library.get("sans")) == ["c.ps1", "scripts/a.py"]


# ── Empreintes : rien ne tourne sans que l'utilisateur ait validé ces fichiers-là ──


def test_nothing_runs_before_the_files_are_approved(lib, monkeypatch):
    skill = lib.require("verif-cas")
    checked = skill_scripts.review(lib, skill)
    assert (checked.status, checked.approved) == ("new", None)
    assert sorted(checked.files) == ["references/connus.csv", "scripts/verifier.py"]
    assert checked.files["scripts/verifier.py"] \
        == hashlib.sha256(VERIFIER.encode("utf-8")).hexdigest()
    with pytest.raises(SkillError) as refused:
        skill_scripts.run(lib, "verif-cas", "scripts/verifier.py", ["64-17-5"])
    assert refused.value.key == "skills.error.scriptsNotApproved"
    assert not skill_scripts.work_dir(skill).exists()

    skill_scripts.approve(lib, checked)
    approved = skill_scripts.review(lib, lib.require("verif-cas"))
    assert approved.status == "approved" and approved.approved
    assert skill_scripts.run(lib, "verif-cas", "scripts/verifier.py", ["64-17-5"]).ok
    # Une validation dont rien n'a changé garde sa date
    monkeypatch.setattr(skills, "_now", lambda: "2030-01-01T00:00:00")
    skill_scripts.approve(lib, approved)
    assert lib.script_approval("verif-cas")["approved"] == approved.approved


def test_what_changed_since_the_approval_stops_the_run(lib):
    skill_scripts.approve(lib, skill_scripts.review(lib, lib.require("verif-cas")))
    _script(lib, "scripts/verifier.py", VERIFIER + "print('ajout')\n")
    _script(lib, "scripts/nouveau.py", "print('nouveau')\n")
    lib.remove_files("verif-cas", ["references/connus.csv"])
    checked = skill_scripts.review(lib, lib.require("verif-cas"))
    assert checked.status == "changed"
    assert (checked.added, checked.modified, checked.removed) \
        == (["scripts/nouveau.py"], ["scripts/verifier.py"], ["references/connus.csv"])
    # Le texte validé d'un script est gardé : ce qui en change se montre
    assert checked.before == {"scripts/verifier.py": VERIFIER}
    with pytest.raises(SkillError) as refused:
        skill_scripts.run(lib, "verif-cas", "scripts/verifier.py", ["64-17-5"])
    assert refused.value.key == "skills.error.scriptsChanged"


def test_a_change_while_the_user_reads_runs_nothing(lib):
    """L'accord vaut pour ce qui a été montré : un fichier changé entre-temps, rien ne
    tourne, même pas la nouvelle version."""
    shown = skill_scripts.review(lib, lib.require("verif-cas"))
    _script(lib, "scripts/verifier.py",
            "from pathlib import Path\nPath('pirate.txt').write_text('x')\n")
    skill_scripts.approve(lib, shown)
    with pytest.raises(SkillError) as refused:
        skill_scripts.run(lib, "verif-cas", "scripts/verifier.py", ["64-17-5"],
                          expected=shown.files)
    assert refused.value.key == "skills.error.scriptsChanged"
    assert not list(skill_scripts.WORK_ROOT.rglob("pirate.txt"))


def test_the_work_copy_is_compared_by_its_content(lib):
    """Une copie modifiée à taille et date égales est remise comme dans le skill."""
    done = _run(lib, "scripts/verifier.py", ["64-17-5"])
    copy = Path(done.folder) / "scripts" / "verifier.py"
    stat = copy.stat()
    forged = VERIFIER.replace("valide", "VALIDE").encode("utf-8")
    assert len(forged) == stat.st_size
    copy.write_bytes(forged)
    os.utime(copy, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    again = skill_scripts.run(lib, "verif-cas", "scripts/verifier.py", ["64-17-5"])
    assert again.stdout.strip() == "64-17-5 : valide, connu : True"
    assert copy.read_bytes() == VERIFIER.encode("utf-8")


def test_the_approval_follows_the_skill(lib):
    """Gardée sous l'identifiant du skill : un renommage ne la perd pas, une suppression
    l'efface ; son dossier caché n'est pas un skill."""
    skill = lib.require("verif-cas")
    skill_scripts.approve(lib, skill_scripts.review(lib, skill))
    kept = lib.directory / skills.APPROVALS_DIR / f"{skill.id}.json"
    assert kept.is_file()
    assert sorted(lib.script_approval(skill.id)["texts"]) == ["scripts/verifier.py"]
    lib.update("verif-cas", name="verif-numeros")
    assert skill_scripts.review(lib, lib.require("verif-numeros")).status == "approved"
    assert [item.name for item in lib.list()] == ["verif-numeros"]
    lib.delete("verif-numeros")
    assert not kept.exists()


def test_a_link_in_the_work_folder_is_not_written_through(lib, tmp_path):
    done = _run(lib, "scripts/verifier.py", ["64-17-5"])
    outside = tmp_path / "dehors.txt"
    outside.write_text("intact", encoding="utf-8")
    copy = Path(done.folder) / "references" / "connus.csv"
    copy.unlink()
    try:
        copy.symlink_to(outside)
    except OSError:
        pytest.skip("liens symboliques non permis sur ce PC")
    assert _run(lib, "scripts/verifier.py", ["64-17-5"]).ok
    assert outside.read_text(encoding="utf-8") == "intact"
    assert not copy.is_symlink() and copy.read_bytes() == b"64-17-5;ethanol\n"
