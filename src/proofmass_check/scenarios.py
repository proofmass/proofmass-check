# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""Scenarios (run --scenarios): what a robot does in a harder world than the checks', as numbers.

A scenario changes the world of the run, never the asset: gravity tilts for a slope, and each contact of
the robot gets the same friction in every engine (engines/base.py, World). It runs after the checks, in
the same start of the engine. Its verdict is one of:

- FAIL: the simulation did what a simulation must never do (NaN, the robot through the floor or blown
  up), or the robot misses a rating that the asset gives (SLOPE: max_slope in SimReady_Metadata.mobile);
- PASS: the asset gives a rating, and the robot meets it;
- MEASURED: no rating, so the numbers are reported and nothing is judged;
- N/A: the scenario does not apply, with the reason.

docs/spec.md, section 7, has the rules.
"""

import itertools
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

import numpy as np

from proofmass_check import rules
from proofmass_check.checks import CheckResult, Measurement, NaReason
from proofmass_check.checks.wheeled import Commands, axle_path, commands
from proofmass_check.engines.base import BaseTrace, Engine, EngineBuildError, World
from proofmass_check.model import Asset
from proofmass_check.wheels import collider_points

ScenarioVerdict = Literal["PASS", "FAIL", "MEASURED", "N/A"]

TITLES = {
    "SLOPE": f"on slopes of {rules.SLOPE_ANGLES[0]:g} to {rules.SLOPE_ANGLES[-1]:g} deg: the steepest the robot "
    "holds braked and climbs",
}


@dataclass(frozen=True)
class ScenarioResult:
    id: str
    verdict: ScenarioVerdict
    detail: str
    measurements: tuple[Measurement, ...] = ()
    na_reason: NaReason | None = None  # only for N/A, as for a check

    @property
    def title(self) -> str:
        return TITLES[self.id]


@dataclass(frozen=True)
class Case:
    """One way to stand on the slope. downhill: the direction down the slope, in the frame of the robot at rest,
    which faces +X."""

    name: str
    downhill: tuple[float, float]
    climb: bool  # True: the robot drives up with DRIVE's command; False: braked, as in STAND


CASES = (
    Case("braked, facing up", (-1.0, 0.0), False),
    Case("braked, facing down", (1.0, 0.0), False),
    Case("braked, sideways", (0.0, -1.0), False),
    Case("climbing", (-1.0, 0.0), True),
)


@dataclass(frozen=True)
class Outcome:
    """One run on one slope."""

    ok: bool  # it held, or it climbed
    why: str  # what it did when not ok: "slides, 0.41 m in 4 s", "the wheels slip, 0.26 of 0.50 m/s", ...
    fault: str  # what the simulation must never do, or ""


def run_scenarios(
    engine: Engine,
    asset: Asset,
    results: Mapping[str, CheckResult],
    floor: float | None,
    emit: Callable = lambda name, **fields: None,
) -> tuple[ScenarioResult, ...]:
    """Every scenario, after the checks: the engine is still open on the asset. results: the checks' results."""
    emit("check", id="SLOPE", total=None)
    try:
        result = slope(engine, asset, results, floor, emit)
    except EngineBuildError as e:  # the engine cannot set up the scenario's world for this asset
        why = f"the {engine.name} engine cannot run this scenario: {e}"
        result = ScenarioResult("SLOPE", "N/A", why, na_reason="engine")
    return (result,)


def slope(
    engine: Engine, asset: Asset, results: Mapping[str, CheckResult], floor: float | None, emit: Callable
) -> ScenarioResult:
    """SLOPE: each case, at each angle from the gentlest, until the robot does not hold or climb.

    The braked cases need STAND to pass on the level floor, and climbing needs DRIVE to: a robot that does not
    stand still or drive there tells nothing more on a slope.
    """
    stand = results.get("STAND")
    if asset.wheeled is None or stand is None or stand.verdict == "N/A":
        reason = stand.detail if stand is not None else "the asset has no mobile description"
        code = stand.na_reason if stand is not None and stand.na_reason else "no_data"  # as STAND's
        return ScenarioResult("SLOPE", "N/A", f"STAND does not apply: {reason}", na_reason=code)
    cases, skipped = _runnable(results)
    if not cases:
        return ScenarioResult("SLOPE", "N/A", "; ".join(skipped), na_reason="prerequisite")
    if floor is None:
        return ScenarioResult("SLOPE", "N/A", "the run has no floor (--no-floor)", na_reason="setting")
    rated = asset.wheeled.max_slope
    angles = sorted(set(rules.SLOPE_ANGLES) | ({rated} if rated is not None else set()))
    shape = _Shape(asset, floor)
    drives = itertools.count(1)

    def step():
        emit("step", id="SLOPE", done=next(drives), total=None)

    texts, found, faults = [], [], []
    for case in cases:
        highest, failed = _steepest(engine, asset, shape, case, angles, faults, step)
        texts.append(_case_text(case, highest, failed, angles))
        ok = rated is None or highest >= rated
        quantity = "steepest slope climbed" if case.climb else "steepest slope held"
        limit = math.radians(rated) if rated is not None else None
        found.append(Measurement("", case.name, quantity, math.radians(highest), limit, "rad", ok, "min"))
    detail = "; ".join(texts + skipped) + f"; friction {rules.SLOPE_FRICTION:g}"
    if faults:
        return ScenarioResult("SLOPE", "FAIL", "simulation fault: " + ", ".join(faults) + "; " + detail, tuple(found))
    if rated is None:
        return ScenarioResult("SLOPE", "MEASURED", detail, tuple(found))
    verdict = "PASS" if all(m.ok for m in found) else "FAIL"
    return ScenarioResult("SLOPE", verdict, f"rated max_slope {rated:g} deg; {detail}", tuple(found))


def _runnable(results: Mapping[str, CheckResult]) -> tuple[list[Case], list[str]]:
    """The cases whose check passed on the level floor, and a text for each other one."""
    cases, skipped = [], []
    for case in CASES:
        check = "DRIVE" if case.climb else "STAND"
        needed = results.get(check)
        if needed is not None and needed.verdict == "PASS":
            cases.append(case)
        else:
            verdict = needed.verdict if needed is not None else "N/A"
            skipped.append(f"{case.name}: not run, {check} is {verdict} on the level floor")
    return cases, skipped


def _steepest(
    engine: Engine, asset: Asset, shape: "_Shape", case: Case, angles: list[float], faults: list[str], step: Callable
) -> tuple[float, tuple[float, str] | None]:
    """One case, from the gentlest angle: the steepest angle it passed (0 for none), and the first angle it failed
    with why, or None. Each fault goes to faults, with its case and angle."""
    highest = 0.0
    for angle in angles:
        outcome = _one(engine, asset, shape, case, angle)
        step()
        if outcome.fault:
            faults.append(f"{outcome.fault} ({case.name}, {angle:g} deg)")
        if not outcome.ok:
            return highest, (angle, outcome.why)
        highest = angle
    return highest, None


def gravity(angle: float, downhill: tuple[float, float]) -> tuple[float, float, float]:
    """Gravity (m/s2) on a slope of angle (deg) that goes down toward downhill: tilted from -Z toward it."""
    a = math.radians(angle)
    g = rules.GRAVITY
    return (g * math.sin(a) * downhill[0], g * math.sin(a) * downhill[1], -g * math.cos(a))


def _one(engine: Engine, asset: Asset, shape: "_Shape", case: Case, angle: float) -> Outcome:
    world = World(gravity(angle, case.downhill), rules.SLOPE_FRICTION)
    sent = commands(asset.wheeled, "DRIVE" if case.climb else "STAND")
    seconds = sent.seconds if case.climb else rules.SLOPE_HOLD_SECONDS
    trace = engine.drive(sent.wheels, sent.steer, seconds, 0.0, rules.BASE_SAMPLE_DT, world, ramp=sent.ramp)
    fault = shape.fault(trace)
    if fault == "NaN":
        return Outcome(False, "NaN", fault)
    path = axle_path(asset, trace)
    return (_climbed if case.climb else _held)(asset, sent, trace, path, fault)


def _held(asset: Asset, sent: Commands, trace: BaseTrace, path: np.ndarray, fault: str) -> Outcome:
    """Braked: it holds when its axle centre never gets farther than SLOPE_HOLD_MOVE from where it started, and it
    does not tip over. So a robot that rocks in place holds, wherever it is in a swing when the case ends.

    Otherwise the detail says how it moved: the wheels turn (the drives do not hold them); it rocks on its wheels,
    as one body with them, and leans more than STAND_TILT_DEG; or it slides on its wheels.
    """
    t, x, y, tilt = path[:, 0], path[:, 1], path[:, 2], path[:, 4]
    farthest = float(np.max(np.hypot(x - x[0], y - y[0])))
    lean = math.degrees(float(np.max(tilt)))
    if lean > rules.SLOPE_TIPPED_DEG:
        return Outcome(False, "tips over", fault)
    if farthest <= rules.SLOPE_HOLD_MOVE:
        return Outcome(True, "", fault)
    rolled = _rolled(asset, sent, trace)
    if rolled is not None and rolled >= 0.5 * farthest:
        how = "the wheels turn"
    elif lean > rules.STAND_TILT_DEG:
        how = f"rocks, leaning up to {lean:.0f} deg"
    else:
        how = "slides"
    return Outcome(False, f"{how}, {farthest:.2f} m in {t[-1]:g} s", fault)


def _climbed(asset: Asset, sent: Commands, trace: BaseTrace, path: np.ndarray, fault: str) -> Outcome:
    """Climbing: it climbs when its speed up the slope (+X), after the start-up, is at least SLOPE_CLIMB of the
    command, and it did not tip over. Otherwise the wheels tell why: they turn as commanded and slip, or they turn
    slower than commanded (the drives cannot give the torque)."""
    t, x, tilt = path[:, 0], path[:, 1], path[:, 4]
    after = t >= min(rules.STARTUP_S, rules.STARTUP_FRACTION * t[-1])
    span = t[after][-1] - t[after][0]
    speed = (x[after][-1] - x[after][0]) / span
    tipped = math.degrees(float(np.max(tilt))) > rules.SLOPE_TIPPED_DEG
    if not tipped and speed >= rules.SLOPE_CLIMB * sent.speed:
        return Outcome(True, "", fault)
    if tipped:
        return Outcome(False, "tips over", fault)
    numbers = f"{speed:.2f} of {sent.speed:.2f} m/s"
    turning = _turning(sent, trace, after, span)
    if turning is None or turning >= rules.SLOPE_CLIMB:
        return Outcome(False, f"the wheels slip, {numbers}", fault)
    return Outcome(False, f"the wheels turn at {turning:.0%} of their command, {numbers}", fault)


def _rolled(asset: Asset, sent: Commands, trace: BaseTrace) -> float | None:
    """The farthest the driven wheels' rims turned on their joints from where they started, as a mean of the wheels
    (m). None without the wheels' angles."""
    if trace.wheel_angles is None or not len(sent.wheels):
        return None
    radius = np.array([{w.name: w.radius for w in asset.wheeled.wheels}[name] for name in sent.wheels])
    turned = np.abs(trace.wheel_angles - trace.wheel_angles[0]) * radius
    return float(np.max(np.mean(turned, axis=1)))


def _turning(sent: Commands, trace: BaseTrace, after: np.ndarray, span: float) -> float | None:
    """The wheels' speed after the start-up, over their command, as a mean of the wheels that have one."""
    if trace.wheel_angles is None:
        return None
    angles = trace.wheel_angles[after]
    fractions = [
        (angles[-1, k] - angles[0, k]) / span / command
        for k, command in enumerate(sent.wheels.values())
        if abs(command) > 1e-9
    ]
    return float(np.mean(fractions)) if fractions else None


def _case_text(case: Case, highest: float, failed: tuple[float, str] | None, angles: list[float]) -> str:
    verb = "climbs" if case.climb else "holds"
    if failed is None:
        return f"{case.name}: {verb} at every angle up to {angles[-1]:g} deg"
    angle, why = failed
    if highest == 0.0:
        return f"{case.name}: does not {verb[:-1]} at {angle:g} deg ({why})"
    return f"{case.name}: {verb} up to {highest:g} deg ({angle:g}: {why})"


class _Shape:
    """Where the robot's lowest point is, for the faults. Its root body's colliders move with the root; each wheel's
    lowest point is its centre's, as at rest in the root's frame, less its radius."""

    def __init__(self, asset: Asset, floor: float):
        self.floor = floor
        root = asset.bodies[asset.root_body].pose
        r0, t0 = root[:3, :3], root[:3, 3]
        points = collider_points(asset.bodies[asset.root_body])
        self.points = (np.asarray(points, float).reshape(-1, 3) - t0) @ r0
        self.centres = np.array([(np.asarray(w.centre, float) - t0) @ r0 for w in asset.wheeled.wheels]).reshape(-1, 3)
        self.radii = np.array([w.radius for w in asset.wheeled.wheels], float)

    def fault(self, trace: BaseTrace) -> str:
        """ "NaN", "through the floor (N mm)", "rose N m", or "" for none."""
        values = [trace.positions, trace.rotations] + ([trace.wheel_angles] if trace.wheel_angles is not None else [])
        if not all(np.all(np.isfinite(v)) for v in values):
            return "NaN"
        lowest = math.inf
        for r, p in zip(trace.rotations, trace.positions, strict=True):
            if len(self.points):
                lowest = min(lowest, float((self.points @ r.T + p)[:, 2].min()))
            if len(self.centres):
                lowest = min(lowest, float(((self.centres @ r.T + p)[:, 2] - self.radii).min()))
        if lowest < self.floor - rules.FAULT_DEPTH:
            return f"through the floor ({(self.floor - lowest) * 1000:.0f} mm)"
        rise = float(trace.positions[:, 2].max() - trace.positions[0, 2])
        if rise > rules.FAULT_RISE:
            return f"rose {rise:.1f} m"
        return ""
