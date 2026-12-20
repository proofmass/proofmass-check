# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import json
from importlib import resources
from pathlib import Path

import jsonschema
import pytest
from fake_engine import IdealEngine

from proofmass_check import acceptance, report
from proofmass_check.acceptance import PROFILES, judge, parse, required
from proofmass_check.checks import TITLES, CheckResult, not_applicable
from proofmass_check.rules import Settings
from proofmass_check.runner import run_checks

SCHEMA = json.loads(resources.files("proofmass_check").joinpath("results.schema.json").read_text(encoding="utf-8"))
SPEC = (Path(__file__).parent.parent / "docs" / "spec.md").read_text(encoding="utf-8")


def statuses(accepted):
    return {r.id: r.status for r in accepted.requirements}


def test_the_spec_and_the_schema_give_the_same_profiles():
    for name, checks in PROFILES.items():
        assert f"| `{name}` | {', '.join(checks)} |" in SPEC, name
    profiles = SCHEMA["properties"]["acceptance"]["properties"]["profiles"]["items"]["enum"]
    assert profiles == list(PROFILES)


def test_profiles_from_the_command_line():
    assert parse("mobile-robot, manipulator,mobile-robot") == ("mobile-robot", "manipulator")
    with pytest.raises(ValueError, match="not a profile: robot"):
        parse("mobile-robot,robot")
    with pytest.raises(ValueError, match="not a profile"):
        parse(" , ")
    # every profile needs LOAD and INERTIA; two profiles need what each needs, in the order of the checks
    assert required(["rigid-prop"]) == ("LOAD", "INERTIA", "DROP")
    both = required(["mobile-robot", "manipulator"])
    assert both == tuple(c for c in TITLES if c in {"LOAD", "INERTIA", "HOLD", "TRACK", "LIMIT", "STABLE", "SPEED",
                                                   "STAND", "DRIVE", "STRAFE", "TURN", "STEER"})  # fmt: skip


def test_a_pass_with_a_gap_is_incomplete_and_a_check_that_cannot_apply_is_not_required():
    results = [
        CheckResult("LOAD", "PASS", ""),
        CheckResult("INERTIA", "PASS", ""),
        CheckResult("STAND", "PASS", ""),
        CheckResult("DRIVE", "PASS", ""),
        not_applicable("STRAFE", "an Ackermann robot does not drive sideways: only omni wheels do", "not_applicable"),
        not_applicable("TURN", "an Ackermann robot turns by steering: see STEER", "not_applicable"),
        not_applicable("STEER", "the newton engine cannot run this check on this asset yet", "engine"),
    ]
    accepted = judge(["mobile-robot"], results, passed=True)
    assert accepted.status == "incomplete"
    assert statuses(accepted) == {"LOAD": "covered", "INERTIA": "covered", "STAND": "covered", "DRIVE": "covered",
                                  "STRAFE": "not_required", "TURN": "not_required", "STEER": "gap"}  # fmt: skip
    (gap,) = accepted.gaps
    assert gap.na_reason == "engine" and gap.detail == "the newton engine cannot run this check on this asset yet"
    covered = [*results[:6], CheckResult("STEER", "PASS", "")]
    assert judge(["mobile-robot"], covered, passed=True).status == "complete"


def test_a_failed_run_is_not_accepted():
    results = [CheckResult("LOAD", "PASS", ""), CheckResult("INERTIA", "PASS", ""), CheckResult("DROP", "FAIL", "")]
    accepted = judge(["rigid-prop"], results, passed=False)
    assert accepted.status == "failed" and statuses(accepted)["DROP"] == "failed"
    # a check no profile needs can fail the run: the acceptance fails with it
    results[2] = CheckResult("DROP", "PASS", "")
    assert judge(["rigid-prop"], results, passed=False).status == "failed"


def with_inertia(results):
    """The results as if the asset gave each body its inertia: the test assets do not, so INERTIA is N/A."""
    return [CheckResult("INERTIA", "PASS", "") if r.id == "INERTIA" else r for r in results]


def test_an_asset_without_its_inertia_has_a_gap(prop):
    run = run_checks(IdealEngine(), prop, Settings())
    accepted = judge(["rigid-prop"], run.results, run.passed)
    assert run.passed and accepted.status == "incomplete"
    assert [(r.id, r.na_reason) for r in accepted.gaps] == [("INERTIA", "no_data")]
    assert judge(["rigid-prop"], with_inertia(run.results), run.passed).status == "complete"


def test_a_robot_on_wheels_without_its_description(prop):
    """As LeKiwi's URDF without its mobile description: the run passes, the acceptance as a mobile robot does not."""
    run = run_checks(IdealEngine(), prop, Settings())
    accepted = judge(["mobile-robot"], with_inertia(run.results), run.passed)
    assert run.passed and accepted.status == "incomplete"
    assert [(r.id, r.na_reason) for r in accepted.gaps] == [
        (c, "no_data") for c in ("STAND", "DRIVE", "STRAFE", "TURN", "STEER")
    ]


@pytest.mark.parametrize(
    ("builder", "profile", "not_required"),
    [
        ("arm", "manipulator", []),
        ("gripper", "gripper", []),
        ("cabinet", "articulated-prop", []),
        ("car", "mobile-robot", ["STRAFE", "TURN"]),  # Ackermann
        ("rover", "mobile-robot", ["STRAFE", "STEER"]),  # differential
        ("omni", "mobile-robot", ["STEER"]),
    ],
)
def test_each_profile_on_an_asset_it_fits(builder, profile, not_required, request):
    run = run_checks(IdealEngine(), request.getfixturevalue(builder), Settings())
    accepted = judge([profile], with_inertia(run.results), run.passed)
    assert accepted.status == "complete", accepted.gaps
    assert [r.id for r in accepted.requirements if r.status == "not_required"] == not_required


def test_speed_an_engine_cannot_run_stays_a_gap(arm):
    class NoSpeed(IdealEngine):
        supported = frozenset(TITLES) - {"SPEED"}

    run = run_checks(NoSpeed(), arm, Settings())
    accepted = judge(["manipulator"], with_inertia(run.results), run.passed)
    assert run.passed and accepted.status == "incomplete"
    assert [(r.id, r.na_reason) for r in accepted.gaps] == [("SPEED", "engine")]


def test_the_acceptance_in_results_json(car, prop):
    run = run_checks(IdealEngine(), prop, Settings(), scenarios=True)
    plain = report.to_dict(run)
    assert "acceptance" not in plain  # without --accept, results.json is as before
    data = report.to_dict(run, judge(["mobile-robot"], run.results, run.passed))
    jsonschema.validate(data, SCHEMA)
    assert data["passed"] is True and data["acceptance"]["status"] == "incomplete"
    assert data["acceptance"]["profiles"] == ["mobile-robot"]
    requirements = {r["id"]: r for r in data["acceptance"]["requirements"]}
    assert requirements["LOAD"] == {"id": "LOAD", "status": "covered"}
    assert requirements["STAND"] == {
        "id": "STAND",
        "status": "gap",
        "na_reason": "no_data",
        "detail": "not a wheeled robot (no SimReady_Metadata.mobile)",
    }
    # SLOPE is a measurement, not a requirement
    on_car = run_checks(IdealEngine(), car, Settings(), scenarios=True)
    data = report.to_dict(on_car, acceptance.judge(["mobile-robot"], on_car.results, on_car.passed))
    jsonschema.validate(data, SCHEMA)
    assert "SLOPE" not in {r["id"] for r in data["acceptance"]["requirements"]}
