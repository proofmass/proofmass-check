# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""Acceptance profiles (run --accept): the checks one use of an asset needs, and whether a run covered them.

A run passes when no check fails. That says nothing of the checks that did not run: a robot on wheels without
its mobile description passes on LOAD and INERTIA alone. A profile names the checks a use needs, and the run's
verdicts and na_reason codes tell which of them it covered. It changes no verdict, and passed stays as it is.
docs/spec.md, section 8, has the rules.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from proofmass_check.checks import TITLES, CheckResult, NaReason

# Every profile needs LOAD. Not INERTIA: when it fails, the run fails, and so does the acceptance; when it is N/A,
# the USD gives no inertia it can test, and the engine computes the inertia from the colliders.
EVERY_PROFILE = ("LOAD",)
PROFILES = {
    "rigid-prop": ("DROP",),
    "articulated-prop": ("PASSIVE",),  # a door, a drawer
    "manipulator": ("HOLD", "TRACK", "LIMIT", "STABLE", "SPEED", "TORQUE"),
    "gripper": ("HOLD", "TRACK", "LIMIT", "STABLE", "GRIP", "SHAKE"),  # fingers rarely give a speed limit
    "mobile-robot": ("STAND", "DRIVE", "STRAFE", "TURN", "STEER"),  # the plan puts out those its drive does not do
}

RequirementStatus = Literal["covered", "failed", "gap", "not_required"]
AcceptanceStatus = Literal["complete", "incomplete", "failed"]


@dataclass(frozen=True)
class Requirement:
    """One check a profile needs. covered: it passed; failed: it failed; not_required: N/A with na_reason
    not_applicable, as STRAFE of an Ackermann robot; gap: N/A for any other reason, given in na_reason and detail."""

    id: str
    status: RequirementStatus
    na_reason: NaReason | None = None  # a gap's
    detail: str = ""  # a gap's reason in words


@dataclass(frozen=True)
class Acceptance:
    """complete: the run passed and covered every check the profiles need; incomplete: it passed with a gap;
    failed: the run failed, whether or not a check the profiles need failed."""

    profiles: tuple[str, ...]
    status: AcceptanceStatus
    requirements: tuple[Requirement, ...]

    @property
    def gaps(self) -> tuple[Requirement, ...]:
        return tuple(r for r in self.requirements if r.status == "gap")


def parse(text: str) -> tuple[str, ...]:
    """Profile names, separated by commas, as --accept takes them. ValueError names one that is not a profile."""
    names = tuple(dict.fromkeys(name.strip() for name in text.split(",") if name.strip()))
    unknown = ", ".join(name for name in names if name not in PROFILES) if names else repr(text)
    if unknown:
        raise ValueError(f"not a profile: {unknown}; the profiles are {', '.join(PROFILES)}")
    return names


def required(profiles: Iterable[str]) -> tuple[str, ...]:
    """The checks the profiles need, in the order a run reports them."""
    needed = set(EVERY_PROFILE).union(*(PROFILES[p] for p in profiles))
    return tuple(c for c in TITLES if c in needed)


def judge(profiles: Sequence[str], results: Sequence[CheckResult], passed: bool) -> Acceptance:
    """What the run's results cover of the checks the profiles need. passed: the run's own."""
    by_id = {r.id: r for r in results}
    requirements = tuple(_requirement(by_id[c]) for c in required(profiles))
    if not passed:
        status = "failed"
    elif any(r.status == "gap" for r in requirements):
        status = "incomplete"
    else:
        status = "complete"
    return Acceptance(tuple(profiles), status, requirements)


def _requirement(result: CheckResult) -> Requirement:
    if result.verdict == "PASS":
        return Requirement(result.id, "covered")
    if result.verdict == "FAIL":
        return Requirement(result.id, "failed")
    if result.na_reason == "not_applicable":
        return Requirement(result.id, "not_required")
    return Requirement(result.id, "gap", result.na_reason, result.detail)
