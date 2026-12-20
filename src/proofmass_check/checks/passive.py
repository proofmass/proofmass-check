# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""PASSIVE: a joint without a drive, such as a door or a drawer, opens to its limits and stops there.

The base push is what the joint needs against gravity, plus a little to get it moving. A joint held
by friction (a door that stays where you leave it) needs more. So a push that does not reach the
limit is tried again, PUSH_STEP times stronger each time, up to what a hand adds at the handle.

A damper that only many hands could move in that time holds its joint, as a lock does, and the joint
is not pushed (held_by_damper).
"""

import math
from collections.abc import Sequence

import numpy as np

from proofmass_check import replay
from proofmass_check.checks import CheckResult, Measurement, judge, not_applicable, text
from proofmass_check.engines.base import Engine
from proofmass_check.geometry import apply
from proofmass_check.model import Asset, Joint
from proofmass_check.rules import (
    DAMPER_LOCK,
    GRAVITY,
    HAND_FORCE,
    LIMIT_TOL,
    PUSH_ACCEL_ANGULAR,
    PUSH_ACCEL_LINEAR,
    PUSH_GRAVITY_FACTOR,
    PUSH_MIN_LEVER,
    PUSH_SETTLE,
    PUSH_STEP,
    Settings,
)


def passive_joints(asset: Asset) -> list[Joint]:
    """The joints PASSIVE checks: limited, not following another joint, and with no position drive.

    A damping-only drive (a door closer) counts as no drive. A wheel has no limits, so it is not one of them.
    """
    return [j for j in asset.joints if j.moves and j.limited and not j.mimic and j.drive_kind != "position"]


def lever(asset: Asset, joint: Joint) -> tuple[float, float]:
    """The mass a joint carries (kg), and for a revolute joint the distance of its centre of mass from the axis (m)."""
    carried = [asset.bodies[path] for path in asset.carried(joint.body1)] if joint.body1 else []
    unknown = [b.path for b in carried if b.mass is None]
    if unknown:  # the engine reports these masses (checks/load.py: with_engine_masses)
        raise ValueError(f"the mass of {unknown} is not known")
    mass = sum(b.mass for b in carried)
    if mass <= 0:
        return 0.0, 0.0
    com = sum(b.mass * apply(b.pose, b.com) for b in carried) / mass
    return mass, float(np.linalg.norm(np.cross(com - joint.pivot, joint.direction)))


def base_push(asset: Asset, joint: Joint, seconds: float) -> float:
    """The force (N) or torque (N m) that moves a joint to a limit against gravity.

    PUSH_GRAVITY_FACTOR times the largest gravity load on the joint, plus enough to accelerate what
    it carries (PUSH_ACCEL_LINEAR or PUSH_ACCEL_ANGULAR), plus what a damper needs to cross the range
    in half the push.
    """
    mass, distance = lever(asset, joint)
    axis = joint.direction
    if joint.revolute:
        arm = max(distance, PUSH_MIN_LEVER)
        tilt_of_axis = float(np.linalg.norm(np.cross(axis, [0.0, 0.0, 1.0])))  # 0 for a vertical axis
        gravity = mass * (PUSH_GRAVITY_FACTOR * GRAVITY * tilt_of_axis * distance + PUSH_ACCEL_ANGULAR * arm**2)
    else:
        gravity = mass * (PUSH_GRAVITY_FACTOR * GRAVITY * abs(axis[2]) + PUSH_ACCEL_LINEAR)
    return gravity + damper_push(joint, seconds)


def damper_push(joint: Joint, seconds: float) -> float:
    """What a damping-only drive needs (N or N m) to cross the joint's range in half the push."""
    damping = joint.drive.damping if joint.drive else 0.0
    return damping * (joint.upper - joint.lower) / (seconds / 2)


def handle(asset: Asset, joint: Joint) -> float:
    """What turns HAND_FORCE into a push: 1 on a prismatic joint. On a revolute joint, the lever (m) of the
    handle: twice as far from the axis as the centre of mass, and at least PUSH_MIN_LEVER."""
    return 1.0 if not joint.revolute else max(2 * lever(asset, joint)[1], PUSH_MIN_LEVER)


def hand_budget(asset: Asset, joint: Joint, seconds: float) -> float:
    """The most PASSIVE pushes a joint with: base_push plus HAND_FORCE at the handle."""
    return base_push(asset, joint, seconds) + HAND_FORCE * handle(asset, joint)


def held_by_damper(asset: Asset, joint: Joint, seconds: float) -> bool:
    """A damper that needs more than DAMPER_LOCK hands to move the joint holds it, as a lock does: Isaac Sim's
    iRobot Create 3 holds its wheel drops with 1e7 N s/m, which would take 2e5 N to move them in time."""
    return damper_push(joint, seconds) > DAMPER_LOCK * HAND_FORCE * handle(asset, joint)


def passive(engine: Engine, asset: Asset, joints: Sequence[Joint], settings: Settings) -> CheckResult:
    seconds = PUSH_SETTLE * settings.settle_s
    held = [j for j in joints if held_by_damper(asset, j, seconds)]
    held_rows = [
        f"{j.name} is held by its damper ({j.drive.damping:.3g} {'N m s/rad' if j.revolute else 'N s/m'}; "
        f"{damper_push(j, seconds):.3g} {text.effort_unit(j)} would move it through its range in {seconds / 2:g} s), "
        "not pushed"
        for j in held
    ]
    if held and len(held) == len(joints):
        return not_applicable("PASSIVE", "; ".join(held_rows), "not_applicable")  # a damper holds it, as a lock
    rows, measurements = [], []
    for joint in joints:
        if joint in held:
            continue
        for row, ok, found in _push_both_ways(engine, asset, joint, seconds, settings):
            measurements += found
            rows.append(row + ("" if ok else " FAIL"))
    return judge("PASSIVE", all(m.ok for m in measurements), "; ".join(rows + held_rows), measurements)


def _push_both_ways(engine: Engine, asset: Asset, joint: Joint, seconds: float, settings: Settings):
    """For each limit: the detail text, whether the joint reached it, and the measurements.

    The rule is that the joint reaches the limit with a push of at most the hand budget. So both the
    distance from the limit and the push it took carry the verdict of that limit.
    """
    effort, budget = base_push(asset, joint, seconds), hand_budget(asset, joint, seconds)
    margin = LIMIT_TOL * settings.tolerance(joint.revolute)
    unit = text.effort_unit(joint)

    def measured(side: str, error: float, tried: float, ok: bool) -> list[Measurement]:
        return [
            Measurement(joint.name, side, "distance from the limit", error, margin, text.si_unit(joint), ok),
            Measurement(joint.name, side, "push", tried, budget, unit, ok),
        ]

    def pushed(sign: int, limit: float, side: str, tried: float) -> tuple[float, bool]:
        """How far from the limit one push leaves the joint, and whether that is at the limit."""
        with replay.label(joint.name, side, f"push {tried:.3g} {unit}") as clip:
            error = abs(engine.push(joint.name, sign * tried, seconds) - limit)
        clip.ok = math.isfinite(error) and error <= margin
        return error, clip.ok

    for sign, limit, side in ((1, joint.upper, "upper"), (-1, joint.lower, "lower")):
        tried = effort
        error, ok = pushed(sign, limit, side, tried)
        if ok:
            yield (
                f"{joint.name}@{side} {text.error(joint, error)} from the limit",
                True,
                measured(side, error, tried, ok),
            )
            continue
        while not ok and tried < budget:
            tried = min(tried * PUSH_STEP, budget)
            error, ok = pushed(sign, limit, side, tried)
        if ok:
            row = f"{joint.name}@{side} needs {tried:.3g} {unit} (base push {effort:.3g}, hand {budget:.3g})"
        else:
            row = f"{joint.name}@{side} {text.error(joint, error)} from the limit at the hand push {budget:.3g} {unit}"
        yield row, ok, measured(side, error, tried, ok)
