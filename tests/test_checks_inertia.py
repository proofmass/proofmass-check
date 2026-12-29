# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import dataclasses
import math

import numpy as np
import pytest
from fake_engine import IdealEngine

from proofmass_check.checks.inertia import SUM, inertia, reference
from proofmass_check.engines.base import LoadOutcome
from proofmass_check.plan import make_plan
from proofmass_check.rules import INERTIA_MAX_RATIO, INERTIA_MIN_RATIO, INERTIA_SUM_MIN, Settings
from proofmass_check.runner import run_checks

SOLID = 2.0 * (0.2**2 + 0.2**2) / 12  # each moment of the 2 kg box, 0.2 m on each side, as a solid


def with_inertia(asset, moments):
    bodies = {p: dataclasses.replace(b, inertia=np.array(moments, float)) for p, b in asset.bodies.items()}
    return dataclasses.replace(asset, bodies=bodies)


def test_the_reference_is_the_mass_on_the_collider_points(prop):
    """The box's 8 corners, 2 kg, each 0.03 m^2 from the centre squared: 2 * 2 * 0.03. That is three times the
    trace of the solid box."""
    box = prop.bodies["/unit_box/box"]
    assert reference(box) == pytest.approx(0.12, rel=1e-5) and reference(box) == pytest.approx(3 * 3 * SOLID, rel=1e-5)


@pytest.mark.parametrize(
    ("moments", "verdict"),
    [
        ((SOLID, SOLID, SOLID), "PASS"),  # a third of the reference
        ((2e-6, 2e-6, 2e-6), "FAIL"),  # Franka Panda: about 1e-6 kg m^2 for 2 to 3 kg
        ((SOLID * 1e4,) * 3, "FAIL"),  # kg cm^2 written as kg m^2
    ],
)
def test_inertia_against_the_colliders(prop, moments, verdict):
    result = inertia(with_inertia(prop, moments))
    (m,) = result.measurements
    assert result.verdict == verdict and m.ok is (verdict == "PASS") and m.subject == "box" and m.unit == "1"
    assert m.limit == (INERTIA_MIN_RATIO if m.value < 1 else INERTIA_MAX_RATIO)
    assert m.bound == ("min" if m.value < 1 else "max")


FIREFLY = (0.0347563, 0.0458929, 0.0977)  # RotorS: a drone of 1.5 kg


@pytest.mark.parametrize(
    ("moments", "value"),
    [
        (FIREFLY, 0.8255),
        ((0.0977, 0.0347563, 0.0458929), 0.8255),  # the order of the axes does not matter
        ((0.01, 0.01, 0.0203), 0.9852),  # more than a file that rounds to three digits can lose
        ((0.0, 0.01, 0.01), 0.0),  # no body turns freely about an axis through its own middle
        ((-0.00001, 0.01, 0.01), -0.001),
    ],
)
def test_an_inertia_that_no_body_has(prop, moments, value):
    """Its size fits the colliders each time, so only the new measurement fails."""
    result = inertia(with_inertia(prop, moments))
    total, ratio = result.measurements
    assert result.verdict == "FAIL" and total.quantity == SUM and not total.ok and ratio.ok
    assert total.value == pytest.approx(value, abs=1e-4)
    assert (total.subject, total.limit, total.bound, total.unit) == ("box", INERTIA_SUM_MIN, "min", "1")


@pytest.mark.parametrize(
    "moments",
    [
        (0.01, 0.01, 0.02),  # a flat plate: exactly at 1
        (0.01, 0.01, 0.0201),  # the same, rounded to three digits
        (1e-5, 0.02, 0.02),  # a thin rod
    ],
)
def test_a_plate_and_a_rod_are_possible(prop, moments):
    """And the report says nothing of it: a plate is at the limit by its shape, not by a fault."""
    result = inertia(with_inertia(prop, moments))
    (ratio,) = result.measurements
    assert result.verdict == "PASS" and ratio.quantity == "inertia over its colliders' inertia"


def test_a_body_without_colliders_can_have_an_impossible_inertia(prop):
    """The moments are enough to see that, so the check runs. Possible ones leave nothing to compare."""
    bare = {p: dataclasses.replace(b, hulls=(), mass=None) for p, b in prop.bodies.items()}
    bad = with_inertia(dataclasses.replace(prop, bodies=bare), FIREFLY)
    good = with_inertia(dataclasses.replace(prop, bodies=bare), (SOLID,) * 3)
    assert "INERTIA" not in make_plan(bad, "fake", IdealEngine.supported, Settings()).skip
    assert "INERTIA" in make_plan(good, "fake", IdealEngine.supported, Settings()).skip
    result = inertia(bad)
    assert result.verdict == "FAIL" and [m.quantity for m in result.measurements] == [SUM]
    assert result.detail == "box no real body has the moments 0.0348, 0.0459, 0.0977 kg m2 FAIL"


def test_moments_that_are_not_numbers_fail(prop):
    for moments in ((math.nan, 0.01, 0.01), (0.01, 0.01, math.inf)):
        assert inertia(with_inertia(prop, moments)).verdict == "FAIL"


def test_no_inertia_in_the_file_is_not_judged(prop):
    assert prop.bodies["/unit_box/box"].inertia is None
    plan = make_plan(prop, "fake", IdealEngine.supported, Settings())
    assert plan.skip["INERTIA"] == "no body has its mass, its inertia (diagonalInertia) and colliders in the USD"


def test_inertia_runs_when_load_fails(arm):
    """It reads the file and runs nothing, so a failed LOAD does not stop it."""

    class DropsAJoint(IdealEngine):
        def load(self):
            return LoadOutcome(missing=("arm_joint",), masses={"/unit_arm/base": 8.0, "/unit_arm/arm": 1.44})

    run = run_checks(DropsAJoint(), with_inertia(arm, (1e-6, 1e-6, 1e-6)), Settings())
    by_id = {r.id: r for r in run.results}
    assert by_id["LOAD"].verdict == "FAIL" and by_id["INERTIA"].verdict == "FAIL" and by_id["HOLD"].verdict == "N/A"
    assert by_id["INERTIA"].detail == "base 6.2e-06 FAIL; arm 2.5e-05 FAIL"  # 3e-6 / 0.48 and 3e-6 / 0.12
