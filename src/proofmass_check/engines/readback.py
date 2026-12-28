# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""What PhysX ran, compared with what the checks asked for: its steps, their length and its gravity.

Isaac Sim can put other settings in place of the ones a test asked for, and says nothing: a World made on a stage that
already has a physics scene sets that scene back to 60 steps a second and to its own gravity. The results then look
normal and are about another motion. This module needs no Isaac Sim, so it is tested without it.
"""

import numpy as np

TIME_TOL = 1e-3  # of the time asked for: 240 steps a second and 239 differ by 4e-3
GRAVITY_TOL = 1e-3  # m/s2, on each axis


class StepClock:
    """The steps PhysX took and the time they covered, for each physics scene, as PhysX reports them.

    PhysX calls it after each step. It holds no scene and no stage, so a subscription that holds it keeps nothing alive.
    """

    def __init__(self):
        self.scenes: dict[int, tuple[int, float]] = {}

    def __call__(self, seconds: float, context) -> None:
        steps, total = self.scenes.get(context.scene_path, (0, 0.0))
        self.scenes[context.scene_path] = (steps + 1, total + seconds)

    def clear(self) -> None:
        self.scenes.clear()


def differences(clock: StepClock, steps: int, step: float, gravity, asked_gravity) -> list[str]:
    """What PhysX ran in another way than asked, in words, or nothing. steps: how many were asked for, of `step` s.

    gravity: PhysX's own, in m/s2 along X, Y and Z, or None when it gives none.
    """
    found = []
    asked = steps * step
    for ran, seconds in list(clock.scenes.values()) or [(0, 0.0)]:
        if ran != steps or abs(seconds - asked) > TIME_TOL * asked:
            found.append(f"it ran {ran} steps for {seconds:.4g} s in all, not {steps} steps for {asked:.4g} s")
    if gravity is None:
        found.append("it gives no gravity")
    elif not np.allclose(gravity, asked_gravity, rtol=0, atol=GRAVITY_TOL):
        found.append(f"its gravity is {_vector(gravity)} m/s2, not {_vector(asked_gravity)}")
    return found


def _vector(values) -> str:
    return "(" + ", ".join(f"{float(v) + 0.0:.4g}" for v in values) + ")"  # + 0.0: no "-0"
