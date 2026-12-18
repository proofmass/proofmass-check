# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""STAND, DRIVE, STRAFE, TURN and STEER: a wheeled robot stands, drives straight and sideways, and turns.

The robot is described by SimReady_Metadata.mobile (docs/wheeled-robots.md). Every engine gets the
same wheel speeds and steering angles, and the result is judged on the path of one point: the
centre of the driven axle, which the robot turns about (of an omni robot, the centre of its driven wheels).
"""

import math
from dataclasses import dataclass, field, replace

import numpy as np

from proofmass_check import replay, rules
from proofmass_check.checks import CheckResult, Measurement, judge
from proofmass_check.engines.base import BaseTrace, Engine
from proofmass_check.model import Asset, WheeledBase


@dataclass(frozen=True)
class Commands:
    """What one check sends to the wheels, and what it expects."""

    wheels: dict[str, float]  # rad/s, by wheel joint
    steer: dict[str, float] = field(default_factory=dict)  # rad, by steering joint
    seconds: float = rules.STAND_SECONDS
    speed: float = 0.0  # m/s, commanded
    yaw_rate: float | None = None  # rad/s, TURN
    radius: float | None = None  # m, STEER
    ramp: dict[str, float] = field(default_factory=dict)  # rad/s2, by wheel joint: its max_acceleration


def drive_speed(base: WheeledBase) -> float:
    """WHEEL_SPEED, or WHEEL_LIMIT_FRACTION of the slowest driven wheel's speed limit when that is lower."""
    limits = [w.max_speed * w.radius for w in base.wheels if w.driven and w.max_speed is not None]
    return min([rules.WHEEL_SPEED] + [rules.WHEEL_LIMIT_FRACTION * s for s in limits])


def commands(base: WheeledBase, check_id: str) -> Commands:
    """The wheel speeds and steering angles of one check. A driven wheel with max_acceleration ramps its speed."""
    ramp = {w.name: w.max_acceleration for w in base.wheels if w.driven and w.max_acceleration is not None}
    return replace(_commands(base, check_id), ramp=ramp)


def _commands(base: WheeledBase, check_id: str) -> Commands:
    driven = [w for w in base.wheels if w.driven]
    v = drive_speed(base)
    if check_id == "STAND":  # wheels braked
        return Commands(wheels={w.name: 0.0 for w in driven}, speed=v)
    if base.drive == "omni":
        return _omni_commands(base, driven, v, check_id)
    if check_id == "DRIVE":
        return Commands({w.name: v / w.radius * w.spin for w in driven}, seconds=rules.DRIVE_SECONDS, speed=v)
    if check_id == "TURN":  # left wheels back, right wheels forward: the robot turns left
        return Commands(
            {w.name: (-v if w.side == "left" else v) / w.radius * w.spin for w in driven},
            seconds=rules.TURN_SECONDS,
            speed=v,
            yaw_rate=2 * v / base.track,
        )
    if check_id == "STEER":
        return _steer_commands(base, driven, v)
    raise ValueError(check_id)


def _steer_commands(base: WheeledBase, driven, v: float) -> Commands:
    """A left turn in Ackermann geometry, about a centre on the line across the robot through the axle centre.

    Each steering joint points its wheel at the centre: a joint ahead of the axle turns its wheel left, one behind
    it turns it right, as on a robot that steers at four corners. Each joint turns at most STEER_FRACTION of its
    range that way, and the one that turns furthest for its range turns that much. Each driven wheel gets the speed
    of its own circle around the centre.
    """
    ax, ay = base.axle_centre
    joints = [(s, s.x - ax, s.y - ay) for s in base.steering]  # each joint ahead (+) of or behind the axle, and aside

    def most(s, dx):  # the angle the joint may turn its wheel to, for this turn
        return rules.STEER_FRACTION * (s.upper if dx * s.sign > 0 else -s.lower)

    radius = max(dy + abs(dx) / math.tan(most(s, dx)) for s, dx, dy in joints)
    steer = {s.name: math.atan(dx / (radius - dy)) * s.sign for s, dx, dy in joints}
    wheels = {
        w.name: v * math.hypot(w.centre[0] - ax, radius - (w.centre[1] - ay)) / radius / w.radius * w.spin
        for w in driven
    }
    seconds = min(rules.STEER_MAX_SECONDS, 0.5 * math.pi * radius / v + 1.0)  # a quarter circle and 1 s
    return Commands(wheels, steer, seconds, v, radius=radius)


def _omni_commands(base: WheeledBase, driven, v: float, check_id: str) -> Commands:
    """DRIVE along +X, STRAFE along +Y, or TURN in place to the left, on omni wheels.

    An omni wheel rolls the robot along its roll direction and slides freely across it, on its rollers. Each
    driven wheel gets the speed that rolls its rim at the speed, along its roll direction, of the point of the
    robot above it: the velocity v plus the yaw rate times the point's lever about the centre. TURN's yaw rate,
    2 x speed / track, rolls a wheel at the mean distance from the centre at the test speed.
    """
    velocity, rate, seconds = {
        "DRIVE": ((v, 0.0), 0.0, rules.DRIVE_SECONDS),
        "STRAFE": ((0.0, v), 0.0, rules.DRIVE_SECONDS),
        "TURN": ((0.0, 0.0), 2 * v / base.track, rules.TURN_SECONDS),
    }[check_id]
    wheels = {}
    for w in driven:
        dx, dy = w.centre[0] - base.axle_centre[0], w.centre[1] - base.axle_centre[1]
        point = (velocity[0] - rate * dy, velocity[1] + rate * dx)
        wheels[w.name] = (w.roll[0] * point[0] + w.roll[1] * point[1]) / w.radius * w.spin
    return Commands(wheels, seconds=seconds, speed=v, yaw_rate=rate if check_id == "TURN" else None)


def axle_path(asset: Asset, trace: BaseTrace) -> np.ndarray:
    """Rows (t, x, y, yaw, tilt) of the driven axle's centre. Yaw and tilt in rad."""
    root = asset.bodies[asset.root_body].pose[:3, 3]
    base = asset.wheeled
    # The axle centre in the root body's frame. At rest the robot's links are not turned.
    offset = np.array([base.axle_centre[0], base.axle_centre[1], root[2]]) - root
    rows = []
    for t, position, rotation in zip(trace.times, trace.positions, trace.rotations, strict=True):
        point = position + rotation @ offset
        yaw = math.atan2(rotation[1, 0], rotation[0, 0])
        tilt = math.acos(max(-1.0, min(1.0, rotation[2, 2])))
        rows.append((t, point[0], point[1], yaw, tilt))
    return np.array(rows, float)


def evaluate(base: WheeledBase, check_id: str, sent: Commands, path: np.ndarray) -> tuple[bool, str, list]:
    """The verdict, the detail text and the measurements of one wheeled check.

    The verdict is True when every measurement is ok. A path that is not finite has no measurements.
    """
    if not np.all(np.isfinite(path)):
        return False, "the simulation became unstable (NaN)", []
    t, x, y, yaw, tilt = path[:, 0], path[:, 1], path[:, 2], np.unwrap(path[:, 3]), path[:, 4]
    after = t >= min(rules.STARTUP_S, rules.STARTUP_FRACTION * t[-1])  # after the start-up
    span = t[after][-1] - t[after][0]
    if check_id == "STAND":
        speed = math.hypot(x[-1] - x[-2], y[-1] - y[-2]) / (t[-1] - t[-2])
        tilt_deg = math.degrees(tilt[-1])
        found = [
            _asset("tilt", tilt[-1], math.radians(rules.STAND_TILT_DEG), "rad", tilt_deg < rules.STAND_TILT_DEG),
            _asset("speed", speed, rules.STAND_SPEED, "m/s", speed < rules.STAND_SPEED),
        ]
        return _all_ok(found), f"tilt {tilt_deg:.2f} deg, speed {speed * 1000:.1f} mm/s after the drop", found
    if check_id in ("DRIVE", "STRAFE"):
        return _straight(check_id, base.drive == "omni", sent, x[after], y[after], yaw, span)
    if check_id == "TURN":
        rate = (yaw[after][-1] - yaw[after][0]) / span
        drift = float(np.max(np.hypot(x - x[0], y - y[0])))
        detail = (
            f"yaw rate {math.degrees(rate):.1f} deg/s (expected {math.degrees(sent.yaw_rate):.1f}), "
            f"centre moved {drift * 1000:.0f} mm"
        )
        if base.drive == "skid_steer":
            # A skid-steer robot turns by sliding its wheels sideways, so its yaw rate and the point it
            # turns about depend on the engine's friction model. Ask for a clear left turn within one
            # track width.
            least = rules.SKID_TURN_MIN * sent.yaw_rate
            found = [
                _asset("yaw rate", rate, least, "rad/s", rate > least, "min"),
                _asset("centre drift", drift, base.track, "m", drift <= base.track),
            ]
        else:
            error, allowed = abs(rate - sent.yaw_rate), rules.TURN_TOL * sent.yaw_rate
            found = [
                _asset("yaw rate error", error, allowed, "rad/s", error <= allowed),
                _asset("centre drift", drift, rules.TURN_DRIFT, "m", drift <= rules.TURN_DRIFT),
            ]
        return _all_ok(found), detail, found
    if check_id == "STEER":
        # The least-squares circle through the path after the start-up.
        xs, ys = x[after], y[after]
        lhs = np.c_[2 * xs, 2 * ys, np.ones(len(xs))]
        cx, cy, c = np.linalg.lstsq(lhs, xs**2 + ys**2, rcond=None)[0]
        radius = math.sqrt(c + cx**2 + cy**2)
        rate = (yaw[after][-1] - yaw[after][0]) / span
        detail = f"turning radius {radius:.2f} m (expected {sent.radius:.2f}), yaw rate {math.degrees(rate):.1f} deg/s"
        error, allowed = abs(radius - sent.radius), rules.TURN_TOL * sent.radius
        found = [
            _asset("turning radius error", error, allowed, "m", error <= allowed),
            _asset("yaw rate", rate, 0.0, "rad/s", rate > 0, "min"),  # it turns left
        ]
        return _all_ok(found), detail, found
    raise ValueError(check_id)


def _straight(check_id: str, omni: bool, sent: Commands, x: np.ndarray, y: np.ndarray, yaw: np.ndarray, span: float):
    """DRIVE along +X, or STRAFE along +Y: the speed, the drift across the way, and the heading change.

    x and y are the path after the start-up. A robot that goes the wrong way gets a hint: turn the model, unless it
    is on omni wheels, whose rolls send it whichever way its front faces.
    """
    sideways = check_id == "STRAFE"
    ahead, across = (y, -x) if sideways else (x, y)  # STRAFE's way is DRIVE's turned 90 deg to the left
    da, dc = ahead[-1] - ahead[0], across[-1] - across[0]
    speed = math.hypot(da, dc) / span
    turn = math.degrees(abs(yaw[-1] - yaw[0]))
    drift_name = "drift along X" if sideways else "sideways drift"
    detail = (
        f"speed {speed:.3f} m/s (commanded {sent.speed:.3f}), {drift_name} {abs(dc) * 1000:.0f} mm "
        f"over {abs(da):.2f} m, heading change {turn:.1f} deg"
    )
    forward = da > 0 and abs(dc) <= abs(da)
    error, allowed = abs(speed - sent.speed), rules.DRIVE_SPEED_TOL * sent.speed
    # The drift may be as large as the heading turn: one angle, DRIVE_YAW_TOL_DEG, for where it points and goes.
    drift, most_drift = abs(dc), math.tan(math.radians(rules.DRIVE_YAW_TOL_DEG)) * abs(da)
    found = [
        _asset(f"distance along {'+Y' if sideways else '+X'}", da, 0.0, "m", forward, "min"),
        _asset("speed error", error, allowed, "m/s", error <= allowed),
        _asset(drift_name, drift, most_drift, "m", drift <= most_drift),
        _asset("heading change", math.radians(turn), math.radians(rules.DRIVE_YAW_TOL_DEG), "rad",
               turn <= rules.DRIVE_YAW_TOL_DEG),
    ]  # fmt: skip
    if forward:
        return _all_ok(found), detail, found
    if sideways:
        toward = "-Y" if abs(da) >= abs(dc) else ("-X" if dc > 0 else "+X")
    else:
        toward = "-X" if abs(da) >= abs(dc) else ("+Y" if dc > 0 else "-Y")
    if omni:
        return False, detail + f"; the robot moved toward {toward}", found
    return False, detail + f"; the robot drove toward {toward}: turn the model so its front faces +X", found


def _asset(quantity: str, value: float, limit: float, unit: str, ok, bound="max") -> Measurement:
    """A measurement of the whole robot: the path of its driven axle's centre."""
    return Measurement("", "", quantity, float(value), float(limit), unit, bool(ok), bound)


def _all_ok(found: list[Measurement]) -> bool:
    return all(m.ok for m in found)


def wheeled(engine: Engine, asset: Asset, check_id: str) -> CheckResult:
    sent = commands(asset.wheeled, check_id)
    lift = rules.DROP_HEIGHT if check_id == "STAND" else 0.0
    with replay.label() as clip:
        trace = engine.drive(sent.wheels, sent.steer, sent.seconds, lift, rules.BASE_SAMPLE_DT, ramp=sent.ramp)
    ok, detail, found = evaluate(asset.wheeled, check_id, sent, axle_path(asset, trace))
    clip.ok = ok
    return judge(check_id, ok, detail, found)
