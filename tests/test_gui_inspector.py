# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The GUI's inspector: proofmass-check inspect in a process of its own."""

import sys
import threading
from pathlib import Path

import pytest
import usd_assets

from proofmass_check import render_meshes, report
from proofmass_check.gui import inspector
from proofmass_check.gui.batches import BatchError
from proofmass_check.gui.settings import GuiSettings


def test_inspect_runs_in_a_python_with_pxr(tmp_path):
    arm = usd_assets.arm(tmp_path / "arm.usda")
    found = inspector.Inspector()
    data = found.inspect({"file": str(arm), "engine": "physx"}, GuiSettings())
    assert data["name"] == "unit_arm" and data["bodies"][0]["hulls"]  # with the geometry, for the 3D view
    assert found.inspect({"file": f'"{arm}"', "engine": "physx"}, GuiSettings()) is data  # kept, not run again


def test_requests_the_inspector_refuses(tmp_path):
    arm = usd_assets.arm(tmp_path / "arm.usda")
    found = inspector.Inspector()
    for body, message in (
        ({"file": str(tmp_path / "none.usda")}, "no USD file"),
        ({"file": str(arm), "engine": "bullet"}, "no engine bullet"),
        ({"file": str(arm), "variants": ["PhysX"]}, "a variant is SET=VALUE"),
        ({"file": str(arm), "variants": ["PhysX=On"]}, "no variant 'PhysX=On'"),
    ):
        with pytest.raises(BatchError, match=message):
            found.inspect(body, GuiSettings())


def _robot(folder: Path, mass: str = "1.0") -> Path:
    """An asset whose root file only names its physics: versions of it differ in the other file."""
    folder.mkdir()
    arm = usd_assets.arm(folder / "physics.usda")
    arm.write_text(f"{arm.read_text(encoding='utf-8')}\n# mass {mass}\n", encoding="utf-8")
    root = folder / "robot.usda"
    root.write_text(
        '#usda 1.0\n(\n    defaultPrim = "unit_arm"\n    metersPerUnit = 1\n    upAxis = "Z"\n'
        "    subLayers = [@./physics.usda@]\n)\n",
        encoding="utf-8",
    )
    return root


def _run_of(file: Path, named: str) -> dict:
    """The page's request for the asset of a run whose results name the file `named`."""
    return {"file": named, "sha256": report.sha256(file), "layers_sha256": report.layers(file)["layers_sha256"]}


def test_the_file_of_a_run_that_is_not_where_the_results_name_it(tmp_path):
    """The page asks for the file once, and only the run's own asset is taken: its root file and its other files."""
    run = _run_of(_robot(tmp_path / "ran"), "assets/robot.usda")
    moved, newer = _robot(tmp_path / "moved"), _robot(tmp_path / "newer", mass="2.0")
    other = usd_assets.arm(tmp_path / "other.usda")
    alone = _robot(tmp_path / "alone")
    (alone.parent / "physics.usda").unlink()
    found = inspector.Inspector()
    with pytest.raises(inspector.NoRunFileError, match="no USD file"):
        found.inspect(run, GuiSettings())
    for chosen, message in (
        (tmp_path / "none.usda", "no USD file"),
        (other, "not the file of the run"),
        (newer, "the files it references are not"),
        (alone, "no default prim"),  # the prim is in physics.usda
    ):
        with pytest.raises(BatchError, match=message) as refused:
            found.inspect(run | {"chosen": str(chosen)}, GuiSettings())
        assert not isinstance(refused.value, inspector.NoRunFileError)  # the page keeps its question, with the reason
    data = found.inspect(run | {"chosen": f'"{moved}"'}, GuiSettings())
    assert data["file"] == str(moved)
    assert found.inspect(run, GuiSettings()) is data  # the asset's next run does not ask
    newton = found.inspect(run | {"engine": "newton"}, GuiSettings())
    assert newton["file"] == str(moved) and newton["engine"] == "newton"


def test_the_file_chosen_for_a_run_changed_later(tmp_path):
    moved = _robot(tmp_path / "moved")
    run = _run_of(moved, "assets/robot.usda")
    found = inspector.Inspector()
    found.inspect(run | {"chosen": str(moved)}, GuiSettings())
    moved.write_text(moved.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    with pytest.raises(inspector.NoRunFileError, match="not the file of the run"):
        found.inspect(run, GuiSettings())
    moved.unlink()
    with pytest.raises(inspector.NoRunFileError, match="no USD file"):
        found.inspect(run, GuiSettings())


def test_the_file_of_a_run_where_the_results_name_it_opens_also_when_it_changed(tmp_path):
    """The replay says that the asset changed after the run."""
    arm = usd_assets.arm(tmp_path / "arm.usda")
    run = {"file": str(arm), "sha256": "0" * 64, "layers_sha256": "0" * 64}
    assert inspector.Inspector().inspect(run, GuiSettings())["file"] == str(arm)


def test_the_python_that_runs_inspect(monkeypatch):
    assert inspector.python_with_pxr(GuiSettings()) == sys.executable  # the tests' Python has usd-core
    monkeypatch.setattr(inspector.importlib.util, "find_spec", lambda name: None)
    assert inspector.python_with_pxr(GuiSettings(pythons={"newton": "C:/newton/python.exe"})) == "C:/newton/python.exe"
    with pytest.raises(BatchError, match="inspect needs a Python with pxr"):
        inspector.python_with_pxr(GuiSettings(pythons={"physx": "C:/isaac/python.exe"}))


def test_the_render_meshes_of_an_inspection(tmp_path, monkeypatch):
    """The server keeps them in a file per inspection, and drops the file with the inspection."""
    monkeypatch.setattr(inspector, "KEPT", 1)
    found = inspector.Inspector()
    first = found.inspect({"file": str(usd_assets.arm(tmp_path / "arm.usda")), "engine": "physx"}, GuiSettings())
    given = first["render_meshes"]
    assert given["meshes"] == 0 and given["triangles"] == 0  # the unit arm has colliders only
    assert render_meshes.load(found.render_meshes(given["id"]))[0]["meshes"] == []
    found.inspect({"file": str(usd_assets.prop(tmp_path / "prop.usda")), "engine": "physx"}, GuiSettings())
    with pytest.raises(KeyError):
        found.render_meshes(given["id"])
    assert not (Path(found._folder.name) / f"{given['id']}.bin").exists()


def test_the_same_asset_asked_for_twice_at_once(tmp_path, monkeypatch):
    """The server answers each request in its own thread. Both answers name the file of render meshes that is kept."""
    both = threading.Barrier(2, timeout=20)

    def slow(python, file, engine, variants, floor, meshes):
        both.wait()  # neither request finds the other's inspection
        meshes.write_bytes(b"meshes")
        return {"tool": {"version": "0.19.0"}, "render_meshes": {"meshes": 1}}

    monkeypatch.setattr(inspector, "run_inspect", slow)
    found = inspector.Inspector()
    request = {"file": str(usd_assets.arm(tmp_path / "arm.usda"))}
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(found.inspect(request, GuiSettings()))) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(answers) == 2 and answers[0] is answers[1]
    assert found.render_meshes(answers[0]["render_meshes"]["id"]) == b"meshes"
    assert len(list(Path(found._folder.name).iterdir())) == 1


def test_a_python_with_an_older_proofmass_check_gives_no_render_meshes(tmp_path, monkeypatch):
    lines = []

    def older(line):
        lines.append(line)
        if "--render-meshes" in line:
            raise BatchError("proofmass-check: error: unrecognized arguments: --render-meshes")
        return {"tool": {"version": "0.15.1"}}

    monkeypatch.setattr(inspector, "_inspect", older)
    data = inspector.Inspector().inspect({"file": str(usd_assets.arm(tmp_path / "arm.usda"))}, GuiSettings())
    assert data["render_meshes"] == {
        "missing": "the Python that ran inspect has proofmass-check 0.15.1, which gives no render meshes"
    }
    assert len(lines) == 2 and "--render-meshes" not in lines[1]
