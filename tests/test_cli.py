# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import json

import pytest
import usd_assets
from fake_engine import IdealEngine

from proofmass_check import cli, engines
from proofmass_check.scenarios import TITLES as SCENARIO_TITLES


def test_list_checks(capsys):
    assert cli.main(["list-checks"]) == cli.PASSED
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("LOAD") and len(lines) == 20
    assert lines[-2:] == ["Scenarios, with --scenarios:", f"SLOPE    {SCENARIO_TITLES['SLOPE']}"]


def test_a_missing_file(tmp_path, capsys):
    assert cli.main(["run", str(tmp_path / "none.usda")]) == cli.ERROR
    assert "no file" in capsys.readouterr().err


def test_an_engine_that_is_not_installed(tmp_path, capsys, monkeypatch):
    def unavailable(name):
        raise engines.EngineUnavailableError(f"the {name} engine needs it")

    monkeypatch.setattr(engines, "create", unavailable)
    assert cli.main(["run", str(usd_assets.prop(tmp_path / "prop.usda"))]) == cli.ERROR
    assert "the physx engine needs it" in capsys.readouterr().err


def test_a_run(tmp_path, capsys, monkeypatch):
    engine = IdealEngine()
    monkeypatch.setattr(engines, "create", lambda name: engine)
    asset = usd_assets.prop(tmp_path / "prop.usda")
    assert cli.main(["run", str(asset), "--out", str(tmp_path / "out")]) == cli.PASSED
    out = capsys.readouterr().out
    assert "PASS LOAD" in out and "PASS DROP" in out and "N/A  HOLD" in out
    data = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
    assert data["passed"] is True and data["asset"]["variants"] == {}
    assert engine.closed_with == cli.PASSED  # Isaac Sim ends the process with the status it gets here


def test_a_bad_variant_writes_results_with_the_error(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(engines, "create", lambda name: IdealEngine())
    asset = usd_assets.prop(tmp_path / "prop.usda")
    assert cli.main(["run", str(asset), "--variant", "PhysX=On", "--out", str(tmp_path / "out")]) == cli.ERROR
    data = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
    assert data["passed"] is False and "no variant 'PhysX=On'" in data["error"]


@pytest.mark.parametrize(
    ("error", "why"),
    [
        (
            engines.EngineBuildError,
            "Newton's MuJoCo solver cannot build this asset: SolverMuJoCo cannot convert bodies outside articulations",
        ),
        (engines.EngineMismatchError, "PhysX did not run what the checks asked for: it gives no gravity"),
    ],
)
def test_an_engine_that_cannot_run_the_asset_stops_with_its_message(tmp_path, capsys, monkeypatch, error, why):
    class CannotBuild(IdealEngine):
        def open(self, asset, floor, hold_base=False):
            raise error(why)

    monkeypatch.setattr(engines, "create", lambda name: CannotBuild())
    asset = usd_assets.prop(tmp_path / "prop.usda")
    assert cli.main(["run", str(asset), "--out", str(tmp_path / "out")]) == cli.ERROR
    data = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
    assert data["passed"] is False and data["error"] == why  # the message, not a traceback
    err = capsys.readouterr().err
    assert f"proofmass-check: {why}" in err and "Traceback" not in err


def test_an_engine_whose_packages_do_not_import(monkeypatch):
    def broken(name):
        raise ImportError("cannot import name 'OverflowType' from 'mujoco_warp'")

    monkeypatch.setattr(engines.importlib, "import_module", broken)
    with pytest.raises(engines.EngineUnavailableError, match="the newton engine needs Newton") as caught:
        engines.create("newton")
    assert "cannot import name 'OverflowType' from 'mujoco_warp'" in str(caught.value)


def test_accept_and_strict(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(engines, "create", lambda name: IdealEngine())
    asset = str(usd_assets.prop(tmp_path / "prop.usda"))
    out = str(tmp_path / "out")
    # a prop is not a mobile robot: the run passes, and the acceptance names what it did not cover
    assert cli.main(["run", asset, "--out", out, "--accept", "mobile-robot"]) == cli.PASSED
    printed = capsys.readouterr().out
    assert "acceptance (mobile-robot): incomplete; not covered: STAND (no_data): not a wheeled robot" in printed
    data = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
    assert data["passed"] is True and data["acceptance"]["status"] == "incomplete"
    # --strict makes it exit with 1, as a failed check does, and says why
    assert cli.main(["run", asset, "--out", out, "--accept", "mobile-robot", "--strict"]) == cli.FAILED
    assert "--strict: the run did not cover every check its profiles need" in capsys.readouterr().out
    data = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
    assert data["passed"] is True  # --strict changes the exit status, not the results


def test_accept_takes_only_profiles_and_strict_needs_it(tmp_path, capsys):
    asset = str(tmp_path / "prop.usda")
    with pytest.raises(SystemExit) as stopped:
        cli.main(["run", asset, "--accept", "mobile-robot,robot"])
    assert stopped.value.code == 2 and "not a profile: robot" in capsys.readouterr().err
    with pytest.raises(SystemExit) as stopped:
        cli.main(["run", asset, "--strict"])
    assert stopped.value.code == 2 and "--strict needs --accept" in capsys.readouterr().err
