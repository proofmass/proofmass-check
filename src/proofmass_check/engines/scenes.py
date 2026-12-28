# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The physics scenes that an asset brings to the PhysX engine's stage. It needs only USD, so it is tested without Isaac
Sim. The PhysX engine imports this module before Isaac Sim starts, and pxr must not be loaded before that, so the
functions import it."""

OWNER = "physics:simulationOwner"  # the scene that simulates a body or a collider; none: the stage's default scene


def physics_scenes(stage, root: str) -> list:
    """The active physics scenes at `root` and below it, also those in instances."""
    from pxr import Usd, UsdPhysics

    prims = Usd.PrimRange(stage.GetPrimAtPath(root), Usd.TraverseInstanceProxies())
    return [prim for prim in prims if prim.IsA(UsdPhysics.Scene)]


def leave_out_scenes(stage, root: str) -> None:
    """Switch off the asset's own physics scenes, so that the checks' scene, with its step and gravity, runs it alone.

    A body or a collider that belongs to one of them goes to the checks' scene. A scene in an instance stays, because
    USD cannot change a prim there: the read-back stops the run when it matters.
    """
    from pxr import Usd

    scenes = [prim for prim in physics_scenes(stage, root) if not prim.IsInstanceProxy()]
    gone = {prim.GetPath() for prim in scenes}
    if not gone:
        return
    for prim in Usd.PrimRange(stage.GetPrimAtPath(root)):
        owner = prim.GetRelationship(OWNER)
        if owner and gone.intersection(owner.GetTargets()):
            owner.SetTargets([path for path in owner.GetTargets() if path not in gone])
    for prim in scenes:
        prim.SetActive(False)
