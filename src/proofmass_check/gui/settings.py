# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The GUI's settings: the Python of each engine, the workspace, and the folders opened last (docs/gui.md,
sections 4.1, 6.1 and 6.9).

Each engine runs in its own Python: PhysX in Isaac Sim's, Newton in one that has Newton. The GUI
never looks for them. The user gives their paths once, and the GUI keeps them in a file of the
user's own settings, not in the repository or the workspace. An engine the file sets no Python for
takes the one its environment variable gives (PYTHON_ENV), as a container image sets it.
"""

import json
import os
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from proofmass_check import engines

CHECK_SECONDS = 120  # the most a Python may take to print its version: a first start can be slow
# What a Python runs to print the versions of some packages, None for one that it does not have. It reads what the
# installer wrote down and imports no package, so no engine starts.
VERSIONS = """
import importlib.metadata, json, sys
found = {}
for name, package in json.loads(sys.argv[1]).items():
    try:
        found[name] = importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        found[name] = None
print(json.dumps(found))
"""
# engine: the environment variable that gives its Python when the settings file sets none. ProofmassEngine
# reads the same names, so one environment serves both.
PYTHON_ENV = {"physx": "PROOFMASS_ISAAC_PYTHON", "newton": "PROOFMASS_NEWTON_PYTHON"}


def settings_file() -> Path:
    """%APPDATA%\\proofmass-check\\gui.json on Windows, ~/.config/proofmass-check/gui.json elsewhere."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "proofmass-check" / "gui.json"


@dataclass
class GuiSettings:
    pythons: dict[str, str] = field(default_factory=dict)  # engine name: the path of its Python
    workspace: str = str(Path.home() / "proofmass-check")  # where new batches go
    recent: list[str] = field(default_factory=list)  # results folders the user opened, the newest first

    def python(self, engine: str) -> str:
        """The engine's Python: the one in the settings file, else the one its environment variable gives."""
        return self.pythons.get(engine) or env_python(engine)


def env_python(engine: str) -> str:
    """The Python an engine's environment variable gives (PYTHON_ENV), or ""."""
    return os.environ.get(PYTHON_ENV.get(engine, ""), "").strip().strip('"')


class SettingsError(Exception):
    """The settings file is there but cannot be read, so save() does not write over it."""


def _read(path: Path) -> tuple[dict, str | None]:
    """The data in the file, and why it cannot be read, or None. No file, or an empty one, is no problem."""
    try:
        text = path.read_text(encoding="utf-8-sig")  # an editor on Windows can put a BOM first
        data = json.loads(text) if text.strip() else {}
    except FileNotFoundError:
        return {}, None
    except json.JSONDecodeError as e:
        return {}, f"not valid JSON: {e.msg}, line {e.lineno}"
    except UnicodeDecodeError:
        return {}, "its text is not UTF-8"
    except OSError as e:
        return {}, str(e)
    return (data, None) if isinstance(data, dict) else ({}, "not a JSON object")


def problem(path: Path) -> str | None:
    """Why the settings file cannot be read, for the user to correct it, or None."""
    why = _read(path)[1]
    return why and (
        f"The settings file {path} cannot be read ({why}), so the page uses the default settings and saves none. "
        "Correct the file, or delete it to start with new settings."
    )


def load(path: Path) -> GuiSettings:
    """The settings in the file, or the defaults when there is no file or it cannot be read (problem())."""
    data = _read(path)[0]
    pythons = data.get("pythons", {})
    settings = GuiSettings(
        pythons={k: str(v) for k, v in pythons.items() if k in engines.ENGINES} if isinstance(pythons, dict) else {}
    )
    if isinstance(data.get("workspace"), str) and data["workspace"].strip():
        settings.workspace = data["workspace"]
    if isinstance(data.get("recent"), list):
        settings.recent = [p for p in data["recent"] if isinstance(p, str) and p.strip()]
    return settings


def save(settings: GuiSettings, path: Path) -> None:
    """Write the file. SettingsError when the one there cannot be read: it can hold paths the user typed."""
    why = problem(path)
    if why:
        raise SettingsError(why)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), indent=2) + "\n", encoding="utf-8")


def check_python(python: str) -> tuple[bool, str]:
    """Run `<python> -m proofmass_check --version`: (it worked, what it printed or why it failed).

    This shows that the Python exists and has proofmass-check, and which version. It does not start
    the engine.
    """
    if not python:
        return False, "no Python set"
    if not Path(python).is_file():
        return False, f"no file {python}"
    return _run(python, "-m", "proofmass_check", "--version")


def engine_versions(python: str, engine: str) -> dict[str, str | None]:
    """The versions of an engine's packages in its Python, by the names a run gives them (engines.PACKAGES): None for
    a package that is not there, and {} when the Python does not say. It does not start the engine."""
    ok, text = _run(python, "-c", VERSIONS, json.dumps(engines.PACKAGES[engine]))
    return json.loads(text) if ok else {}


def _run(python: str, *arguments: str) -> tuple[bool, str]:
    """Run a Python: (it worked, the last line it printed or why it failed)."""
    try:
        done = subprocess.run(
            [python, *arguments],
            capture_output=True,
            text=True,
            timeout=CHECK_SECONDS,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"it did not answer in {CHECK_SECONDS} s"
    except OSError as e:
        return False, str(e)
    lines = (done.stdout.strip() or done.stderr.strip()).splitlines()
    return done.returncode == 0, lines[-1] if lines else f"exit status {done.returncode}"
