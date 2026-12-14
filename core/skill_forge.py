"""General-purpose self-testing Python Skill Forge.

Pure standard library; optional SkillLibrary integration is duck-typed.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


FORBIDDEN_DIRECT_CALLS = {"eval", "exec", "compile", "__import__", "breakpoint"}
FORBIDDEN_ATTR_CALLS = {
    ("os", "system"),
    ("os", "popen"),
    ("shutil", "rmtree"),
    ("ctypes", "CDLL"),
}
FORBIDDEN_IMPORTED_NAMES = {"system", "popen", "rmtree"}
SUBPROCESS_SHELL_CALLS = {"Popen", "run", "call", "check_output"}


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "skill"


def validate_skill_source(code: str) -> Tuple[bool, List[str]]:
    """Validate a Python skill source via AST inspection.

    Returns (ok, errors) where ok is True only when the source parses and
    passes all safety checks.
    """
    errors: List[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, [f"SyntaxError: {exc}"]

    allow_unsafe = "allow_unsafe" in code  # explicit opt-in marker

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            # Direct calls
            if isinstance(func, ast.Name) and func.id in FORBIDDEN_DIRECT_CALLS:
                errors.append(f"Forbidden direct call: {func.id}()")
            # Attribute calls
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                mod = func.value.id
                attr = func.attr
                if (mod, attr) in FORBIDDEN_ATTR_CALLS and not allow_unsafe:
                    errors.append(f"Forbidden attribute call: {mod}.{attr}()")
                if mod == "subprocess" and attr in SUBPROCESS_SHELL_CALLS:
                    # Reject shell=True usage
                    has_shell_true = any(
                        isinstance(kw, ast.keyword)
                        and kw.arg == "shell"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is True
                        for kw in node.keywords
                    )
                    if has_shell_true:
                        errors.append(f"Forbidden subprocess call with shell=True: {attr}()")
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in {"ctypes"} and not allow_unsafe:
                    # ctypes import alone is not forbidden; CDLL call is checked above
                    pass
        if isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in {"os", "shutil"} and not allow_unsafe:
                for alias in node.names:
                    if alias.name in FORBIDDEN_IMPORTED_NAMES:
                        errors.append(f"Forbidden import: {node.module}.{alias.name}")

    # Require self-test affordance
    has_self_test_def = any(
        isinstance(n, ast.FunctionDef) and n.name == "self_test" for n in tree.body
    )
    has_main_def = any(
        isinstance(n, ast.FunctionDef) and n.name == "main" for n in tree.body
    )
    has_self_test_string = "--self-test" in code
    if not (has_self_test_def or has_self_test_string or has_main_def):
        errors.append("Script must define `def self_test` or handle `--self-test` (or `def main`)")

    return len(errors) == 0, errors


def run_skill_self_test(script_path: str, timeout: int = 15) -> Dict[str, Any]:
    """Run a script's --self-test in an isolated subprocess."""
    env = {
        "HIP_VISIBLE_DEVICES": "",
        "CUDA_VISIBLE_DEVICES": "",
        "MY_AI_HEADLESS": "1",
        "MY_AI_STEALTH": "1",
        "PATH": os.environ.get("PATH", ""),
    }
    try:
        proc = subprocess.run(
            [sys.executable, str(script_path), "--self-test"],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        passed = proc.returncode == 0
        return {
            "passed": passed,
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "error": None,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "passed": False,
            "returncode": -1,
            "stdout": exc.stdout or "" if isinstance(exc.stdout, str) else "",
            "stderr": "",
            "error": f"timeout after {timeout}s",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "passed": False,
            "returncode": -1,
            "stdout": "",
            "stderr": "",
            "error": str(exc),
        }


class SkillForge:
    """Forge and verify a self-testing Python skill."""

    def __init__(self, target_dir: Optional[str] = None) -> None:
        self.target_dir = target_dir

    def forge_and_verify(
        self,
        name: str,
        description: str,
        code: str,
        skill_library: Any = None,
        timeout: int = 15,
    ) -> Dict[str, Any]:
        ok, errors = validate_skill_source(code)
        if not ok:
            return {"success": False, "stage": "ast_validation", "errors": errors}

        slug = _slugify(name)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_script = Path(tmp) / f"{slug}.py"
            tmp_script.write_text(code, encoding="utf-8")
            test_result = run_skill_self_test(str(tmp_script), timeout=timeout)

        if not test_result["passed"]:
            return {"success": False, "stage": "self_test", "self_test": test_result}

        # Only now persist/register
        if skill_library is not None:
            instructions = (
                f"# {name}\n\n{description}\n\n"
                f"Self-tested via `--self-test`. Script: `scripts/{slug}.py`.\n"
            )
            rel_script = f"scripts/{slug}.py"
            create_fn = getattr(skill_library, "create", None)
            add_files_fn = getattr(skill_library, "add_files", None)
            if callable(create_fn):
                skill = create_fn(slug, description, instructions)
                skill_ref = getattr(skill, "name", slug)
                if callable(add_files_fn):
                    add_files_fn(skill_ref, {rel_script: code.encode("utf-8")})
            return {
                "success": True,
                "stage": "verified",
                "name": slug,
                "script_path": rel_script,
                "self_test": test_result,
            }

        if self.target_dir:
            tdir = Path(self.target_dir)
            tdir.mkdir(parents=True, exist_ok=True)
            script_path = tdir / f"{slug}.py"
            md_path = tdir / f"{slug}.md"
            script_path.write_text(code, encoding="utf-8")
            md_path.write_text(
                f"# {name}\n\n{description}\n\nSelf-test passed. Script: `{slug}.py`.\n",
                encoding="utf-8",
            )
            return {
                "success": True,
                "stage": "verified",
                "name": name,
                "script_path": str(script_path),
                "self_test": test_result,
            }

        return {
            "success": True,
            "stage": "verified",
            "name": name,
            "script_path": f"scripts/{slug}.py",
            "self_test": test_result,
        }
