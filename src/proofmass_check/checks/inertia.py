# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""INERTIA: a real body can have each body's inertia, and it fits its mass and the size of its colliders.

The check reads the file and runs nothing, so it gives the same result in every engine. A body's
inertia can be what it wants within a range: its mass can sit near its middle or near its rim.
Outside that range by a factor of 100, the number is wrong, as when a unit is: Isaac Sim's Franka
Panda gives each link about 1e-6 kg m^2 for 0.4 to 3 kg, as if its mass sat within about 1 mm of a point.

Whatever its shape, no body turns harder about one axis than about the other two together, so three numbers that
say so are wrong, however well their size fits. The RotorS Firefly drone gives 0.0348, 0.0459 and 0.0977 kg m^2:
MuJoCo refuses them, and Newton changes them with a warning.
"""

import math

import numpy as np

from proofmass_check import rules
from proofmass_check.checks import CheckResult, Measurement
from proofmass_check.model import Asset, Body
from proofmass_check.wheels import collider_points

SUM = "the two smaller moments over the largest"


def comparable(body: Body) -> bool:
    """The USD gives its mass and its inertia, and it has colliders to compare them with."""
    return bool(body.mass and body.inertia is not None and body.colliders)


def smaller_over_largest(body: Body) -> float:
    """The two smaller principal moments, added up, over the largest: at least 1 for a real body, 1 for a flat plate.
    When the smallest is 0 or less, which no body has, it stands alone, so the result is 0 or less too."""
    low, middle, high = np.sort(body.inertia).tolist()
    return (low + middle) / high if low > 0 else low / high


def impossible(body: Body) -> bool:
    """The USD gives it an inertia that no real body has. A value that is not a number is one, too."""
    return body.inertia is not None and not smaller_over_largest(body) >= rules.INERTIA_SUM_MIN


def judged_bodies(asset: Asset) -> list[Body]:
    """The bodies the check can say something about."""
    return [b for b in asset.bodies.values() if comparable(b) or impossible(b)]


def reference(body: Body) -> float:
    """The trace of the inertia of the body's mass spread equally over its collider points, about their centroid.

    The points are on the colliders' surface (hull points, cylinder rims, sphere points), so this is up to about
    three times the inertia of the solid colliders: a box's 8 corners give three times a solid box's.
    """
    points = collider_points(body)
    centred = points - points.mean(axis=0)
    return 2.0 * body.mass * float(np.mean(np.sum(centred * centred, axis=1)))  # trace of sum m (r.r I - r r^T)


def inertia(asset: Asset) -> CheckResult:
    """The trace of each body's inertia, over the reference, must be within INERTIA_MIN_RATIO .. INERTIA_MAX_RATIO, and
    its two smaller moments must add up to INERTIA_SUM_MIN of the largest. The second number is reported only when it
    fails: a flat plate is at 1 by its shape, so a report would show each one as close to the limit."""
    rows, measurements = [], []
    for body in judged_bodies(asset):
        if impossible(body):
            total = smaller_over_largest(body)
            measurements.append(Measurement(body.name, "", SUM, total, rules.INERTIA_SUM_MIN, "1", False, "min"))
            moments = ", ".join(f"{m:.3g}" for m in body.inertia)
            rows.append(f"{body.name} no real body has the moments {moments} kg m2 FAIL")
        if not comparable(body):
            continue
        ref = reference(body)
        ratio = float(np.sum(body.inertia)) / ref if ref > 0 else math.inf
        ok = math.isfinite(ratio) and rules.INERTIA_MIN_RATIO <= ratio <= rules.INERTIA_MAX_RATIO
        bound, limit = ("min", rules.INERTIA_MIN_RATIO) if ratio < 1 else ("max", rules.INERTIA_MAX_RATIO)
        measurements.append(
            Measurement(body.name, "", "inertia over its colliders' inertia", ratio, limit, "1", ok, bound)
        )
        rows.append(f"{body.name} {ratio:.2g}{'' if ok else ' FAIL'}")
    verdict = "PASS" if all(m.ok for m in measurements) else "FAIL"
    return CheckResult("INERTIA", verdict, "; ".join(rows), tuple(measurements))
