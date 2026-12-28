# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""An asset's own physics scenes on the PhysX engine's stage, without Isaac Sim."""

import usd_assets
from pxr import Usd, UsdPhysics

from proofmass_check.engines.scenes import OWNER, leave_out_scenes, physics_scenes

ROOT = "/World/asset"


def on_a_stage(file):
    """The asset by reference beside the checks' own scene, as the PhysX engine loads it."""
    stage = Usd.Stage.CreateInMemory()
    UsdPhysics.Scene.Define(stage, "/physicsScene")
    stage.DefinePrim(ROOT).GetReferences().AddReference(str(file))
    return stage


def test_only_the_checks_scene_stays(tmp_path):
    stage = on_a_stage(usd_assets.prop_with_a_scene(tmp_path / "prop.usda", 1.62, owner=True))
    assert [str(p.GetPath()) for p in physics_scenes(stage, ROOT)] == [f"{ROOT}/physicsScene"]
    owned = [p for p in stage.Traverse() if p.GetRelationship(OWNER) and p.GetRelationship(OWNER).GetTargets()]
    assert len(owned) == 2  # the body and its collider
    leave_out_scenes(stage, ROOT)
    assert physics_scenes(stage, ROOT) == []
    assert [str(p.GetPath()) for p in stage.Traverse() if p.IsA(UsdPhysics.Scene)] == ["/physicsScene"]
    assert [p.GetRelationship(OWNER).GetTargets() for p in owned] == [[], []]
    assert len([p for p in stage.Traverse() if p.HasAPI(UsdPhysics.RigidBodyAPI)]) == 1


def test_an_asset_with_no_scene_is_not_changed(tmp_path):
    stage = on_a_stage(usd_assets.prop(tmp_path / "prop.usda"))
    before = stage.GetRootLayer().ExportToString()
    leave_out_scenes(stage, ROOT)
    assert stage.GetRootLayer().ExportToString() == before


def test_a_scene_in_an_instance_is_still_found(tmp_path):
    """USD cannot switch it off, so the read-back's error must be able to name it."""
    stage = on_a_stage(usd_assets.prop_with_a_scene(tmp_path / "prop.usda", 1.62))
    stage.GetPrimAtPath(ROOT).SetInstanceable(True)
    leave_out_scenes(stage, ROOT)
    assert [str(p.GetPath()) for p in physics_scenes(stage, ROOT)] == [f"{ROOT}/physicsScene"]
