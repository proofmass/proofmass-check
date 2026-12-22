# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""TORQUE: each drive is strong enough to hold the asset in the pose that asks the most of it.

HOLD tests the rest pose, and TRACK two places of each joint with the others at rest, so an arm that cannot hold
itself stretched out passes both. This check finds the worst pose inside the limits and compares what it needs with
the drive's maxForce. It computes (statics.py) and runs nothing, so it gives the same result in every engine.
"""

import math
from collections.abc import Sequence

import numpy as np

from proofmass_check import rules
from proofmass_check.checks import CheckResult, Measurement, judge, text
from proofmass_check.geometry import apply
from proofmass_check.model import Asset, Joint
from proofmass_check.statics import PointMass, Tree, worst

NEEDED = "needed to hold the worst pose"
ACCELERATION = "acceleration at full force, without gravity"


def torque_joints(asset: Asset, driven: Sequence[Joint]) -> tuple[Joint, ...]:
    """The driven joints whose drive has a force limit, and whose load the tree of the asset's joints gives."""
    limited = [j for j in driven if j.drive.force_limit is not None]
    if not limited:
        return ()
    column = Tree(asset, driven).column
    return tuple(j for j in limited if j.name in column)


def torque(asset: Asset, driven: Sequence[Joint], tested: Sequence[Joint]) -> CheckResult:
    """driven: the joints with a position drive, which all move in the search. tested: torque_joints.

    Only the weight of the asset is judged. What the drives need with gripper_maxPayload in the gripper is
    reported: it is the gripper's rating, and the arm's can be lower. So is the acceleration, because gravity does
    not load a vertical axis, and a wrong maxForce shows only there.
    """
    payloads = [
        PointMass(s.body, s.payload, apply(np.linalg.inv(asset.bodies[s.body].pose), s.centre))
        for s in asset.sites
        if s.body and s.payload
    ]
    tree = Tree(asset, driven)
    loaded = Tree(asset, driven, payloads) if payloads else None
    ranges = _ranges(tree, driven)
    rng = np.random.default_rng(rules.SEED)
    poses = ranges[:, 0] + rng.random((rules.TORQUE_POSES, len(ranges))) * (ranges[:, 1] - ranges[:, 0])
    poses = np.vstack([np.clip(tree.rest, *ranges.T), poses])
    needs, moves = tree.gravity(poses), tree.moved(poses)
    held = loaded.gravity(poses) if loaded else None
    rows, measurements = [], []
    for joint in tested:
        i, limit = tree.column[joint.name], joint.drive.force_limit
        unit, fast = text.effort_unit(joint), text.si_acceleration_unit(joint)
        needed, pose = worst(tree, tree.gravity, i, ranges, _most(poses, needs[:, i]))
        ok = math.isfinite(needed) and needed <= limit
        measurements.append(Measurement(joint.name, "", NEEDED, needed, limit, unit, ok))
        row = f"{joint.name} needs {_shown(needed, limit)} of {limit:.4g} {unit}"
        if not ok:
            row += f" FAIL, at {_pose(tree, i, pose, needed, ranges)}"
        if loaded:
            most, _ = worst(loaded, loaded.gravity, i, ranges, _most(poses, held[:, i]))
            measurements.append(Measurement(joint.name, "with gripper_maxPayload", NEEDED, most, None, unit, True))
            row += f" ({_shown(most, limit)} with gripper_maxPayload)"
        moved, _ = worst(tree, tree.moved, i, ranges, _most(poses, moves[:, i]))
        if moved > 0:
            measurements.append(Measurement(joint.name, "", ACCELERATION, limit / moved, None, fast, True))
            row += f", at full force {limit / moved:.3g} {fast}"
        rows.append(row)
    names = {j.name for j in tested}
    free = [j.name for j in driven if j.drive.force_limit is None]
    apart = [j.name for j in driven if j.name not in names and j.name not in free]
    if free:
        rows.append(f"not tested, as nothing limits their force: {', '.join(free)}")
    if apart:
        rows.append(f"not computed, as they are in a loop, on a D6 joint or not joined to the root: {', '.join(apart)}")
    return judge("TORQUE", all(m.ok for m in measurements), "; ".join(rows), measurements)


def _shown(needed: float, limit: float) -> str:
    """A load as text, with 0 for one that is only rounding, as on a vertical axis."""
    return "0" if needed < 1e-6 * limit else f"{needed:.3g}"


def _ranges(tree: Tree, driven: Sequence[Joint]) -> np.ndarray:
    """(joints, 2): where each joint of the tree can go: between its limits, or a full turn without them. One that
    follows another goes where its leader takes it, and one that slides without limits stays at rest."""
    ranges = []
    for j in tree.joints:
        if j.limited and not j.mimic:
            ranges.append((j.lower, j.upper))
        elif j.revolute and not j.mimic:
            ranges.append((j.rest - math.pi, j.rest + math.pi))
        else:
            ranges.append((j.rest, j.rest))
    return np.array(ranges, float)


def _most(poses: np.ndarray, values: np.ndarray) -> np.ndarray:
    """The TORQUE_STARTS poses with the largest values."""
    return poses[np.argsort(-np.abs(values), kind="stable")[: rules.TORQUE_STARTS]]


def _pose(tree: Tree, joint: int, pose: np.ndarray, needed: float, ranges: np.ndarray) -> str:
    """The pose in words, with only the joints that matter: the others go back to rest without a change."""
    names = []
    for i, j in enumerate(tree.joints):
        rested = pose.copy()
        rested[i] = np.clip(tree.rest[i], *ranges[i])
        if abs(tree.gravity(rested[None])[0, joint]) >= 0.999 * needed:
            pose = rested
        else:
            names.append(f"{j.name} {math.degrees(pose[i]):.0f} deg" if j.revolute else f"{j.name} {pose[i]:.3g} m")
    return ", ".join(names) or "the rest pose"


def force_limit_notes(asset: Asset, driven: Sequence[Joint], result: CheckResult) -> list[str]:
    """The note on force limits far above what gravity asks, or none: a file with a wrong unit or a placeholder
    passes every check, because a drive that is too strong holds any pose. It decides nothing but a note.

    Only joints that carry another tested joint count, as a gripper's fingers are strong for their weight, and only
    those that gravity loads: a vertical axis needs nothing.
    """
    needs = {m.subject: m for m in result.measurements if m.quantity == NEEDED and not m.case}
    fastest = {m.subject: m.value for m in result.measurements if m.quantity == ACCELERATION}
    if not needs:
        return []
    tree, spare = Tree(asset, driven), {}
    for name, needed in needs.items():
        i = tree.column[name]
        if not fastest.get(name) or not any(tree.below[i, tree.column[other] + 1] for other in needs if other != name):
            continue
        # A mass M with the inertia I about the axis has its centre at most sqrt(I / M) from it.
        mass, moved = float(tree.mass @ tree.below[i]), needed.limit / fastest[name]
        if needed.value >= rules.TORQUE_LOADED * rules.GRAVITY * math.sqrt(mass * moved) > 0:
            spare[name] = needed.limit / needed.value
    if not spare or min(spare.values()) < rules.TORQUE_SPARE:
        return []
    least = min(spare, key=spare.get)
    return [
        f"each drive that gravity loads gives at least {spare[least]:.0f} times what the worst pose needs ({least} has "
        "the least to spare): the force limits (maxForce) are likely not those of the motors, and no check fails for "
        "a drive that is too strong (docs/spec.md, TORQUE)"
    ]
