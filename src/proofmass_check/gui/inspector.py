# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The inspector's data: `proofmass-check inspect` run in a Python that has pxr (docs/gui.md, 5.3 and 6.5).

The GUI's server never imports pxr itself. Reading a stage can take seconds and much memory, and a
crash of USD must not stop the server. So inspect runs as a process of its own: in the GUI's own
Python when it has pxr (the `usd` extra), else in Newton's Python. Never in Isaac Sim's Python:
there, pxr exists only after Isaac Sim starts.
"""

import importlib.util
import json
import secrets
import subprocess
import sys
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path

from proofmass_check import engines
from proofmass_check.gui.batches import USD_SUFFIXES, VARIANT, BatchError
from proofmass_check.gui.settings import GuiSettings

INSPECT_SECONDS = 180  # the most one inspect may take: a large stage can take long to open
KEPT = 8  # inspections kept, so that the page can show an asset again at once


class NoRunFileError(BatchError):
    """The USD file of a run is not where its results name it. The page asks the user for it."""


def python_with_pxr(settings: GuiSettings) -> str:
    """The Python to run inspect in. Raises BatchError when there is none."""
    if importlib.util.find_spec("pxr") is not None:
        return sys.executable
    if settings.python("newton"):
        return settings.python("newton")
    raise BatchError(
        "inspect needs a Python with pxr and without Isaac Sim: install proofmass-check[usd] in the "
        "Python that runs the GUI, or set Newton's Python in the settings"
    )


class Inspector:
    def __init__(self):
        self._lock = threading.Lock()  # for what is kept: the server answers each request in its own thread
        self._kept: OrderedDict[tuple, dict] = OrderedDict()
        # The render meshes of each kept inspection, in files: a robot from CAD gives tens of MB, so they are
        # not kept in memory. The folder goes when the server stops.
        self._folder = tempfile.TemporaryDirectory(prefix="proofmass-check-meshes-")
        self._meshes: dict[str, Path] = {}  # id → file
        self._chosen: dict[tuple, Path] = {}  # a run's file and its SHA-256s → the file the user chose for it

    def inspect(self, body: dict, settings: GuiSettings) -> dict:
        """The inspection of an asset, from the page's request {file, engine, variants, floor}.

        For the asset of a run, the request also has the run's sha256 and layers_sha256. When the file is not
        where the results name it, NoRunFileError makes the page ask for it, and the page sends the same request
        with `chosen`. Only the run's own asset is taken, and it is remembered for the asset's other runs.
        """
        named = _path(body.get("file"))
        if _is_usd(named) or not body.get("sha256"):
            return self._read(named, body, settings)
        asset = (str(named), body["sha256"], body.get("layers_sha256"))
        chosen = body.get("chosen")
        file = _path(chosen) if chosen else self._chosen.get(asset)
        if file is None or not (chosen or _is_usd(file)):
            raise NoRunFileError(f"no USD file {named}")
        data = self._read(file, body, settings)
        why = _other_asset(data, body["sha256"], body.get("layers_sha256"))
        if why:
            raise (BatchError if chosen else NoRunFileError)(why)
        self._chosen[asset] = file
        return data

    def _read(self, file: Path, body: dict, settings: GuiSettings) -> dict:
        """The inspection of a file, kept from before or new."""
        if not _is_usd(file):
            raise BatchError(f"no USD file {file}")
        engine = body.get("engine") or "physx"
        if engine not in engines.ENGINES:
            raise BatchError(f"no engine {engine}")
        variants = [str(v) for v in body.get("variants", []) if str(v).strip()]
        for variant in variants:
            if not VARIANT.match(variant):
                raise BatchError(f"a variant is SET=VALUE, not {variant!r}")
        floor = bool(body.get("floor", True))
        stat = file.stat()
        key = (str(file.resolve()), stat.st_mtime_ns, stat.st_size, engine, tuple(variants), floor)
        with self._lock:
            if key in self._kept:
                self._kept.move_to_end(key)
                return self._kept[key]
        # Without the lock: a large stage takes long, and the page can ask for another asset meanwhile.
        mesh_id = secrets.token_hex(8)
        meshes = Path(self._folder.name) / f"{mesh_id}.bin"
        data = run_inspect(python_with_pxr(settings), file, engine, variants, floor, meshes)
        with self._lock:
            return self._keep(key, data, mesh_id, meshes)

    def _keep(self, key: tuple, data: dict, mesh_id: str, meshes: Path) -> dict:
        """Keep a new inspection with its render meshes, and let the oldest go. The caller holds the lock."""
        if key in self._kept:  # the same asset, asked for twice at once: the first answer stays
            meshes.unlink(missing_ok=True)
            return self._kept[key]
        if meshes.is_file():
            self._meshes[mesh_id] = meshes
            data["render_meshes"] = {**data.get("render_meshes", {}), "id": mesh_id}
        elif "missing" not in data.get("render_meshes", {}):
            data["render_meshes"] = {"missing": f"the Python that ran inspect has proofmass-check "
                                     f"{data['tool']['version']}, which gives no render meshes"}  # fmt: skip
        self._kept[key] = data
        while len(self._kept) > KEPT:
            _, old = self._kept.popitem(last=False)
            gone = self._meshes.pop(old["render_meshes"].get("id"), None)
            if gone:
                gone.unlink(missing_ok=True)
        return data

    def render_meshes(self, mesh_id: str) -> bytes:
        """The render meshes of a kept inspection, as `inspect --render-meshes` wrote them. KeyError when none."""
        with self._lock:  # Windows does not delete a file that is being read
            return self._meshes[mesh_id].read_bytes()


def _path(text) -> Path:
    return Path(str(text or "").strip().strip('"'))


def _is_usd(file: Path) -> bool:
    return file.is_file() and file.suffix.lower() in USD_SUFFIXES


def _other_asset(data: dict, sha256: str, layers_sha256: str | None) -> str | None:
    """Why an inspection is not of the asset with these SHA-256s, or None when it is.

    The root file is not enough: two versions of an asset can have the same one (spec.md, section 6). The run
    or the inspect of a proofmass-check of 0.12.0 or older has no SHA-256 of the layers to compare.
    """
    if data.get("sha256") != sha256:
        return "this is not the file of the run: its SHA-256 is not the one in the results"
    if layers_sha256 and "layers_sha256" in data and data["layers_sha256"] != layers_sha256:
        return (
            "this is not the asset of the run: the root file is the same, but the files it references are not. "
            "It can be another version of the asset, or a copy without all its files"
        )
    return None


def run_inspect(
    python: str, file: Path, engine: str, variants: list[str], floor: bool, meshes: Path | None = None
) -> dict:
    """Run `<python> -m proofmass_check inspect ... --geometry` and give its JSON. With meshes, it writes the render
    meshes there too; a proofmass-check of 0.15.1 or older in that Python cannot, and it runs again without."""
    line = [python, "-m", "proofmass_check", "inspect", str(file), "--engine", engine, "--geometry"]
    for variant in variants:
        line += ["--variant", variant]
    if not floor:
        line.append("--no-floor")
    if meshes is not None:
        try:
            return _inspect([*line, "--render-meshes", str(meshes)])
        except BatchError as e:
            if "--render-meshes" not in str(e):
                raise
    return _inspect(line)


def _inspect(line: list[str]) -> dict:
    try:
        done = subprocess.run(
            line, capture_output=True, text=True, encoding="utf-8", timeout=INSPECT_SECONDS,
            stdin=subprocess.DEVNULL, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise BatchError(f"inspect did not end in {INSPECT_SECONDS} s") from None
    except OSError as e:
        raise BatchError(f"inspect did not start: {e}") from None
    if done.returncode != 0:
        lines = done.stderr.strip().splitlines()
        raise BatchError(lines[-1] if lines else f"inspect stopped with status {done.returncode}")
    return json.loads(done.stdout)
