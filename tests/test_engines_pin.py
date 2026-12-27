# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The joint that holds the base on the PhysX engine's stage, read by the physics parser that comes with USD."""

import subprocess
import sys

import numpy as np
import pytest
import usd_assets
from pxr import Usd, UsdGeom, UsdPhysics

from proofmass_check.engines.pin import pin_base
from proofmass_check.usd_reader import read_asset

PIN = "/World/asset/pin"
# the parser's name in newer versions of USD, else its first name
PARSE = getattr(UsdPhysics, "UsdPhysicsLoadStageFromPrimRange", None) or UsdPhysics.LoadUsdPhysicsFromRange


def test_the_physx_engine_loads_no_usd_before_isaac_sim_starts():
    """Isaac Sim brings its own USD, and it does not start when pxr is loaded before it. The engine's module is
    imported before the start, so nothing that it imports can load pxr. A stand-in for isaacsim is enough here."""
    code = (
        "import sys, types; sys.modules['isaacsim'] = types.ModuleType('isaacsim'); "
        "import proofmass_check.engines.physx; sys.exit('pxr' in sys.modules)"
    )
    assert subprocess.run([sys.executable, "-c", code], timeout=60).returncode == 0


def on_a_stage(asset):
    """The asset where the engine references it, and the paths of its bodies there."""
    stage = Usd.Stage.CreateInMemory()
    stage.DefinePrim("/World/asset").GetReferences().AddReference(asset.file)
    for path in asset.free_roots:
        UsdPhysics.Joint(stage.GetPrimAtPath(there(asset, path))).CreateJointEnabledAttr(False)
    return stage


def there(asset, path):
    return "/World/asset" + path[len(asset.name) + 1 :]


def pinned(asset):
    stage, root = on_a_stage(asset), asset.root_on_body
    pose = asset.bodies[asset.root_body].pose
    pin_base(stage, PIN, there(asset, asset.root_body), pose, there(asset, root) if root else None)
    return stage


def articulations(stage):
    """The root of each articulation, and the asset's bodies in it, as USD's parser gives them."""
    found = PARSE(stage, ["/"]).get(UsdPhysics.ObjectType.Articulation, ((), ()))
    return [([str(p) for p in a.rootPrims], {str(p) for p in a.articulatedBodies if not p.isEmpty}) for a in found[1]]


@pytest.mark.parametrize("name", ["soft_arm", "loose_arm"])  # the root on the base, and on the default prim
def test_the_pin_is_the_root_of_the_articulation(name, request):
    asset = request.getfixturevalue(name)
    [(roots, bodies)] = articulations(pinned(asset))
    assert roots == [PIN]  # a joint, so PhysX solves a fixed base
    assert {there(asset, path) for path in asset.bodies} <= bodies


def test_a_root_on_the_base_leaves_the_base_free(tmp_path):
    """What the pin avoids, and what the note on such a file is about."""
    asset = read_asset(usd_assets.soft_arm(tmp_path / "soft_arm.usda", fixed=True))
    [(roots, _)] = articulations(on_a_stage(asset))
    assert roots == ["/World/asset/base"]


def test_the_settings_of_the_articulation_move_to_the_pin(soft_arm):
    stage = pinned(soft_arm)
    pin, base = stage.GetPrimAtPath(PIN), stage.GetPrimAtPath("/World/asset/base")
    assert "PhysxArticulationAPI" in pin.GetPrimTypeInfo().GetAppliedAPISchemas()
    settings = {a.GetName(): a.Get() for a in pin.GetAuthoredAttributes() if a.GetName().startswith("physx")}
    assert settings == {
        "physxArticulation:solverPositionIterationCount": 16,
        "physxArticulation:solverVelocityIterationCount": 1,
    }
    assert pin.HasAPI(UsdPhysics.ArticulationRootAPI) and not base.HasAPI(UsdPhysics.ArticulationRootAPI)
    assert base.HasAPI(UsdPhysics.RigidBodyAPI)


def test_the_pin_holds_the_base_where_the_file_puts_it(tmp_path):
    file = Usd.Stage.Open(str(usd_assets.soft_arm(tmp_path / "turned.usda")))
    base = UsdGeom.Xformable(file.GetPrimAtPath("/soft_arm"))
    base.AddTranslateOp().Set((1.0, 2.0, 3.0))
    base.AddRotateZOp().Set(90.0)
    file.Save()
    stage = pinned(read_asset(tmp_path / "turned.usda"))
    pin = UsdPhysics.FixedJoint(stage.GetPrimAtPath(PIN))
    assert np.allclose(pin.GetLocalPos0Attr().Get(), (1, 2, 3))
    turn = pin.GetLocalRot0Attr().Get()
    half = np.sqrt(0.5)
    assert np.allclose((turn.GetReal(), *turn.GetImaginary()), (half, 0, 0, half))
