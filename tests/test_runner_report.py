# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import dataclasses
import hashlib
import json
from importlib import resources

import jsonschema
import pytest
import usd_assets
from fake_engine import IdealEngine
from pxr import Usd, UsdPhysics

from proofmass_check import report
from proofmass_check.engines.base import LoadOutcome
from proofmass_check.rules import Settings
from proofmass_check.runner import run_checks
from proofmass_check.usd_reader import read_asset

SCHEMA = json.loads(resources.files("proofmass_check").joinpath("results.schema.json").read_text(encoding="utf-8"))


def test_a_full_run_on_the_gripper(gripper, tmp_path):
    run = run_checks(IdealEngine(), gripper, Settings())
    assert run.passed
    assert [(r.id, r.verdict) for r in run.results] == [
        ("LOAD", "PASS"), ("INERTIA", "N/A"), ("DROP", "N/A"), ("HOLD", "PASS"), ("TRACK", "PASS"), ("LIMIT", "PASS"),
        ("STABLE", "PASS"), ("SPEED", "N/A"), ("TORQUE", "PASS"), ("PASSIVE", "N/A"), ("GRIP", "PASS"),
        ("SHAKE", "PASS"), ("STAND", "N/A"), ("DRIVE", "N/A"), ("STRAFE", "N/A"), ("TURN", "N/A"), ("STEER", "N/A"),
    ]  # fmt: skip
    data = report.to_dict(run)
    jsonschema.validate(data, SCHEMA)
    assert data["asset"]["name"] == "unit_gripper" and len(data["asset"]["sha256"]) == 64
    assert data["engine_cannot_run"] == [] and data["wheels_without_mobile"] == []
    assert data["gripper_without_site"] == []
    assert data["engine"] == {"name": "fake", "versions": {"fake": "1"}}
    path = report.write(data, tmp_path / "out")
    assert json.loads(path.read_text(encoding="utf-8")) == data


def test_other_checks_wait_for_load(arm):
    class DropsAJoint(IdealEngine):
        def load(self):
            return LoadOutcome(missing=("arm_joint",), masses={"/unit_arm/base": 8.0, "/unit_arm/arm": 1.44})

    run = run_checks(DropsAJoint(), arm, Settings(), scenarios=True)
    assert not run.passed
    by_id = {r.id: r for r in run.results}
    assert by_id["HOLD"].verdict == "N/A"
    assert by_id["HOLD"].detail == "the engine did not build the asset as the USD describes it (LOAD)"
    assert by_id["HOLD"].na_reason == run.scenarios[0].na_reason == "not_built"
    assert by_id["DROP"].na_reason == "not_applicable"  # the plan put it out first: the arm is fixed to the world


def test_only_n_a_gives_a_code_and_older_results_follow_the_schema(prop):
    data = report.to_dict(run_checks(IdealEngine(), prop, Settings()))
    jsonschema.validate(data, SCHEMA)
    by_id = {c["id"]: c for c in data["checks"]}
    assert "na_reason" not in by_id["DROP"] and by_id["HOLD"]["na_reason"] == "no_data"
    assert all(("na_reason" in c) == (c["verdict"] == "N/A") for c in data["checks"])
    for check in data["checks"]:  # as tool 0.16.0 and older write them
        check.pop("na_reason", None)
    jsonschema.validate(data, SCHEMA)
    by_id["HOLD"]["na_reason"] = "missing"
    with pytest.raises(jsonschema.ValidationError):  # a code the schema does not know
        jsonschema.validate(data, SCHEMA)


def test_only_an_engine_that_reads_mjc_actuators_drives_a_joint_with_one(actuated_arm):
    class ReadsMjcActuators(IdealEngine):
        reads_mjc_actuators = True

    def verdicts(engine):
        return {r.id: r.verdict for r in run_checks(engine, actuated_arm, Settings()).results}

    physx, newton = verdicts(IdealEngine()), verdicts(ReadsMjcActuators())
    assert (physx["HOLD"], physx["TRACK"], physx["PASSIVE"]) == ("N/A", "N/A", "PASS")
    assert (newton["HOLD"], newton["TRACK"], newton["PASSIVE"]) == ("PASS", "PASS", "N/A")
    assert actuated_arm.joint("arm_joint").drive is None  # the run does not change the asset it was given


def test_settings_that_differ_from_the_spec_are_noted(prop):
    run = run_checks(IdealEngine(), prop, Settings(settle_s=4.0))
    assert run.notes == ("settings differ from the spec: settle_s is 4.0 (spec: 1.5)",)


def test_results_after_an_error(prop, tmp_path):
    asset_file = tmp_path / "prop.usda"
    data = report.error_dict(asset_file, "physx", "Traceback ...")
    jsonschema.validate(data, SCHEMA)
    assert data["passed"] is False
    assert data["asset"]["layers"] == [{"path": "prop.usda", "sha256": data["asset"]["sha256"]}]


ROOT = """#usda 1.0
(
    defaultPrim = "robot"
)

def Xform "robot" (
    prepend payload = @./Payload/Physics.usda@
)
{
}
"""

PHYSICS = """#usda 1.0
(
    defaultPrim = "robot"
)

def Xform "robot" (
    prepend apiSchemas = ["PhysicsRigidBodyAPI", "PhysicsMassAPI"]
)
{
    float physics:mass = %s
}
"""


def test_a_payload_that_differs_gives_another_layers_sha256(tmp_path):
    """Two versions of an asset with the same root file: only the mass in their payload differs."""
    assets = {}
    for version, mass in (("steel", "17.32"), ("plastic", "3.10")):
        (tmp_path / version / "Payload").mkdir(parents=True)
        (tmp_path / version / "robot.usda").write_text(ROOT, encoding="utf-8")
        (tmp_path / version / "Payload" / "Physics.usda").write_text(PHYSICS % mass, encoding="utf-8")
        data = report.header(tmp_path / version / "robot.usda", "newton")
        jsonschema.validate(data | {"passed": False}, SCHEMA)
        assets[version] = data["asset"]
    steel, plastic = assets["steel"], assets["plastic"]
    assert steel["sha256"] == plastic["sha256"]  # the root files are the same
    assert steel["layers_sha256"] != plastic["layers_sha256"]
    assert [f["path"] for f in steel["layers"]] == ["Payload/Physics.usda", "robot.usda"]
    assert steel["layers"][1]["sha256"] == steel["sha256"]
    assert steel["layers"][0]["sha256"] == report.sha256(tmp_path / "steel" / "Payload" / "Physics.usda")
    lines = "".join(f"{f['sha256']}  {f['path']}\n" for f in steel["layers"])  # as sha256sum --text prints them
    assert steel["layers_sha256"] == hashlib.sha256(lines.encode("utf-8")).hexdigest()


def test_the_layers_are_in_every_variant_and_textures_are_not(tmp_path):
    (tmp_path / "parts").mkdir()
    (tmp_path / "robot.usda").write_text(
        """#usda 1.0
(
    defaultPrim = "robot"
    subLayers = [@./parts/over.usda@]
)

def Xform "robot" (
    variants = {
        string arm = "short"
    }
    prepend variantSets = "arm"
)
{
    asset texture = @./parts/look.png@
    asset material = @OmniPBR.mdl@

    variantSet "arm" = {
        "long" (
            prepend references = @./parts/long.usda@
        ) {
        }
        "short" {
        }
    }
}
""",
        encoding="utf-8",
    )
    for name in ("over.usda", "long.usda"):
        (tmp_path / "parts" / name).write_text("#usda 1.0\n", encoding="utf-8")
    (tmp_path / "parts" / "look.png").write_bytes(b"not a picture")
    data = report.header(tmp_path / "robot.usda", "newton")
    assert [f["path"] for f in data["asset"]["layers"]] == ["parts/long.usda", "parts/over.usda", "robot.usda"]


def test_a_file_that_is_not_usd_has_no_layers(tmp_path):
    asset_file = tmp_path / "robot.usda"
    asset_file.write_text("not USD\n", encoding="utf-8")
    data = report.error_dict(asset_file, "newton", "cannot open")
    jsonschema.validate(data, SCHEMA)
    assert "layers" not in data["asset"] and "layers_sha256" not in data["asset"]
    assert data["asset"]["sha256"] == hashlib.sha256(asset_file.read_bytes()).hexdigest()


def test_checks_the_engine_cannot_run_are_in_the_results(gripper):
    class NoGrip(IdealEngine):
        supported = IdealEngine.supported - {"GRIP", "SHAKE"}

    run = run_checks(NoGrip(), gripper, Settings())
    assert run.passed and run.engine_cannot_run == ("GRIP", "SHAKE")
    data = report.to_dict(run)
    jsonschema.validate(data, SCHEMA)
    assert data["engine_cannot_run"] == ["GRIP", "SHAKE"]
    note = "the fake engine cannot run GRIP, SHAKE on this asset yet, so this result does not cover them"
    assert note in data["notes"]


def test_an_arm_not_fixed_to_the_world_is_held(loose_arm, arm):
    """Spec 0.5: the joint checks hold the root body where the file puts it, with no floor, and a note says so."""
    engine = IdealEngine()
    run = run_checks(engine, loose_arm, Settings())
    assert engine.hold_base is True and engine.floor is None and run.floor is None
    left_out = "rootJoint joins the asset to the world with every axis free, so it is left out (spec, section 2)"
    held = "the asset is not fixed to the world: the checks hold its root body (base) where the file puts it"
    assert left_out in run.notes and any(n.startswith(held) for n in run.notes)
    verdicts = {r.id: r.verdict for r in run.results}
    assert verdicts["DROP"] == "N/A" and verdicts["HOLD"] == verdicts["TRACK"] == "PASS"
    fixed = IdealEngine()
    run_checks(fixed, arm, Settings())
    assert fixed.hold_base is False


def test_wheels_without_their_description_are_in_the_results(rover):
    run = run_checks(IdealEngine(), dataclasses.replace(rover, wheeled=None), Settings())
    data = report.to_dict(run)
    jsonschema.validate(data, SCHEMA)
    assert data["wheels_without_mobile"] == ["left_wheel_joint", "right_wheel_joint"]


def test_wheels_without_a_force_limit_are_in_the_results(rover):
    data = report.to_dict(run_checks(IdealEngine(), rover, Settings()))
    jsonschema.validate(data, SCHEMA)
    assert data["wheels_without_force_limit"] == ["left_wheel_joint", "right_wheel_joint"]
    assert data["bodies_of_one_density"] == []


def test_a_loose_body_is_a_note_in_the_results(tmp_path):
    """The run still passes: a part can be loose by design, so the note changes no verdict."""
    path = usd_assets.cabinet(tmp_path / "cabinet.usda")
    stage = Usd.Stage.Open(str(path))
    UsdPhysics.Joint(stage.GetPrimAtPath("/unit_cabinet/door_joint")).CreateJointEnabledAttr(False)
    stage.Save()
    run = run_checks(IdealEngine(), read_asset(path), Settings())
    data = report.to_dict(run)
    jsonschema.validate(data, SCHEMA)
    assert run.passed
    assert any(n.startswith("no enabled joint holds door (door_joint is disabled)") for n in data["notes"])


def test_a_run_notes_the_inertia_that_the_engine_added(arm):
    class Adds(IdealEngine):
        def load(self):
            return dataclasses.replace(super().load(), added_armature={"arm_joint": 0.00104})

    notes = [n for n in run_checks(Adds(), arm, Settings()).notes if "added inertia" in n]
    assert len(notes) == 1 and "arm_joint 0.001 kg m2." in notes[0]
    assert not [n for n in run_checks(IdealEngine(), arm, Settings()).notes if "added inertia" in n]
