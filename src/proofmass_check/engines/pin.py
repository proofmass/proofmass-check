# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The fixed joint that holds an asset's base on the PhysX engine's stage. It needs only USD, so it is tested
without Isaac Sim. The PhysX engine imports this module before Isaac Sim starts, and pxr must not be loaded before
that, so the functions import it."""

import numpy as np

from proofmass_check.geometry import matrix_to_quat

PHYSX_API = "PhysxArticulationAPI"
PHYSX_PREFIX = "physxArticulation:"


def pin_base(stage, path: str, body: str, pose: np.ndarray, root: str | None):
    """Hold `body` at `pose` (4x4, in the world) with a fixed joint at `path`, and return the joint's prim.

    root: the body that is the articulation's root, or None when the root is a joint or a prim above the bodies. PhysX
    solves an articulation whose root is a body as one with a free base, and a fixed joint to the world beside it as a
    separate constraint, which the drives never agree with fully (docs/spec.md, section 5). So the root moves to the
    joint, with its PhysX settings, and the base is fixed.
    """
    from pxr import Gf, UsdPhysics

    pin = UsdPhysics.FixedJoint.Define(stage, path)
    pin.CreateBody1Rel().SetTargets([body])
    x, y, z = pose[:3, 3]
    pin.CreateLocalPos0Attr(Gf.Vec3f(float(x), float(y), float(z)))
    w, qx, qy, qz = (float(v) for v in matrix_to_quat(pose[:3, :3]))
    pin.CreateLocalRot0Attr(Gf.Quatf(w, qx, qy, qz))
    pin.CreateLocalPos1Attr(Gf.Vec3f(0, 0, 0))
    pin.CreateLocalRot1Attr(Gf.Quatf(1, 0, 0, 0))
    if root is not None:
        _move_root(stage.GetPrimAtPath(root), pin.GetPrim())
    return pin.GetPrim()


def _move_root(source, target) -> None:
    from pxr import UsdPhysics

    source.RemoveAPI(UsdPhysics.ArticulationRootAPI)
    UsdPhysics.ArticulationRootAPI.Apply(target)
    # the type info names every applied schema, also one that this USD does not know, as PhysX's outside Isaac Sim
    if PHYSX_API not in source.GetPrimTypeInfo().GetAppliedAPISchemas():
        return
    target.AddAppliedSchema(PHYSX_API)
    for setting in source.GetAuthoredAttributes():
        if setting.GetName().startswith(PHYSX_PREFIX) and setting.HasAuthoredValue():
            target.CreateAttribute(setting.GetName(), setting.GetTypeName()).Set(setting.Get())
