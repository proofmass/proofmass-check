# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The checks: what each one measures and how it decides PASS or FAIL.

Each check asks the engine for a few measurements (engines/base.py) and judges them against the
numbers in rules.py. No check knows which engine it runs on.
"""

from dataclasses import dataclass
from typing import Literal, get_args

from proofmass_check import rules

Verdict = Literal["PASS", "FAIL", "N/A"]

# Why a check or a scenario is N/A, as a program can read it (docs/spec.md, section 3). The detail gives the reason
# in words. not_applicable: what the asset has puts the check out (another check covers it, or a robot of its kind
# does not do it); no_data: the asset lacks what the check needs; engine: the engine cannot run it yet; setting:
# the run's settings put it out; not_built: LOAD found the engine did not build the asset as the USD describes it;
# prerequisite: a check it needs did not pass.
NaReason = Literal["not_applicable", "no_data", "engine", "setting", "not_built", "prerequisite"]
NA_REASONS: tuple[str, ...] = get_args(NaReason)

# Every check, in the order a run reports them, with a one-line title.
TITLES = {
    "LOAD": "the engine builds the asset as the USD describes it",
    "INERTIA": "each body's inertia is possible, and fits its mass and the size of its colliders",
    "DROP": f"dropped from {rules.DROP_HEIGHT * 100:g} cm, comes to rest on the floor",
    "HOLD": "drives hold the rest pose under gravity",
    "TRACK": f"each drive reaches {rules.TRACK_AT[0]:.0%} and {rules.TRACK_AT[1]:.0%} of its range",
    "LIMIT": "joint limits stop a drive commanded past them",
    "STABLE": f"stable in {rules.RANDOM_POSES} random poses inside the limits",
    "SPEED": f"at a {1 / rules.SPEED_DT:.0f} Hz physics step, each drive stays under its speed limit",
    "TORQUE": "each drive is strong enough to hold the asset in the pose that asks the most of it",
    "PASSIVE": "each joint without a drive, when pushed, reaches both limits and stops there",
    "GRIP": f"holds {rules.GRIP_LOAD:.0%} of gripper_maxPayload pulled two ways",
    "SHAKE": f"holds {rules.GRIP_LOAD:.0%} of gripper_maxPayload shaken at up to 2 g",
    "STAND": f"dropped from {rules.DROP_HEIGHT * 100:g} cm with its wheels braked, stands upright and still",
    "DRIVE": "drives straight along +X at the commanded speed",
    "STRAFE": "omni wheels: drives sideways along +Y at the commanded speed, without turning",
    "TURN": "turns in place at the expected rate",
    "STEER": f"steered to {rules.STEER_FRACTION:.0%} of its range: drives a circle of the Ackermann radius",
}


@dataclass(frozen=True)
class Measurement:
    """One number that a check compared with its rule (docs/spec.md, section 6).

    value and limit are in SI units. With bound "max" the rule wants value <= limit, with "min"
    value >= limit. limit is None for a number the check reports but does not judge, such as the
    tilt after DROP. ok is what the check decided for this number. The check sets it with the same
    comparison that decides its verdict, which can need more than the number: finite values, too.
    """

    subject: str  # a joint, a gripper site, or "" for the whole asset
    case: str  # which test of the subject: "25%", "upper", "out of the fingers", or ""
    quantity: str
    value: float
    limit: float | None
    unit: str  # "m", "rad", "m/s", "rad/s", "m/s2", "rad/s2", "kg", "N", "N m", or "1" for a count or a fraction
    ok: bool
    bound: Literal["max", "min"] = "max"


@dataclass(frozen=True)
class CheckResult:
    id: str
    verdict: Verdict
    detail: str
    measurements: tuple[Measurement, ...] = ()
    na_reason: NaReason | None = None  # only for N/A

    @property
    def title(self) -> str:
        return TITLES[self.id]


def judge(check_id: str, ok: bool, detail: str, measurements=()) -> CheckResult:
    return CheckResult(check_id, "PASS" if ok else "FAIL", detail, tuple(measurements))


def not_applicable(check_id: str, reason: str, na_reason: NaReason) -> CheckResult:
    """N/A: reason in words, for the detail, and na_reason as a program reads it."""
    return CheckResult(check_id, "N/A", reason, na_reason=na_reason)
