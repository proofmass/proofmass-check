# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""A wheeled robot's description (SimReady_Metadata.mobile), derived from its wheel joints and colliders.

proofmass-check runs STAND, DRIVE, STRAFE, TURN and STEER only on an asset that has the description, and
other makers do not write it (docs/wheeled-robots.md). This module proposes one from what the USD
gives. It is a proposal: a person checks it, above all the spin of each wheel and that the robot's
front faces +X, because a wheel whose axis is the wrong way round would get spin -1 and look right.

Differential, skid-steer and omni robots. An Ackermann robot needs its steering range and the sign
of each steering joint from its maker.
"""

import math
from pathlib import Path

import numpy as np

from proofmass_check import usd_names
from proofmass_check.model import Asset, Body, Joint

# A wheel's axis is within about 17 deg of horizontal: the z of its unit vector is below this. Not a rule of
# the spec: it decides only the note on wheels that are not checked, and what is proposed here.
WHEEL_AXIS_TILT = 0.3
STEERING_AXIS = 0.7  # a steering joint's axis is closer to vertical: the z of its unit vector is above this
SIDE_TOL = 0.01  # m: a wheel this close to y = 0 is in the centre
GROUND_TOL = 0.001  # m: the lowest wheel point may be this far from z = 0 before a note says so
# Two driven wheels whose axes are more than about 25 deg apart (the cosine is below this) make an omni robot.
# A differential or skid-steer robot has all its wheel axes along Y.
OMNI_AXES = 0.9


def is_wheel_joint(joint: Joint) -> bool:
    """A revolute joint without limits about a near horizontal axis, without a position drive. Driven or not: a
    caster is a wheel too. A position drive holds a joint at an angle, as in an arm, and a wheel's never does."""
    return (
        joint.revolute
        and not joint.limited
        and joint.direction is not None
        and abs(joint.direction[2]) < WHEEL_AXIS_TILT
        and joint.drive_kind != "position"
    )


def collider_points(body: Body) -> np.ndarray:
    """Points of the body's colliders in the world, in the file pose: hull points, cylinder rims, sphere points."""
    r, t = body.pose[:3, :3], body.pose[:3, 3]
    pts = [hull.points for hull in body.hulls]
    for c in body.cylinder_parts:
        axis = np.asarray(c.axis, float) / np.linalg.norm(c.axis)
        a = np.cross(axis, [1.0, 0.0, 0.0] if abs(axis[0]) < 0.9 else [0.0, 1.0, 0.0])
        a /= np.linalg.norm(a)
        b = np.cross(axis, a)
        angles = np.linspace(0.0, 2 * math.pi, 16, endpoint=False)
        ring = c.radius * (np.outer(np.cos(angles), a) + np.outer(np.sin(angles), b))
        pts += [np.asarray(c.centre) + axis * s * c.height + ring for s in (-0.5, 0.5)]
    grid = np.array([(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)])
    directions = grid / np.linalg.norm(grid, axis=1)[:, None]  # 26 points on each sphere
    pts += [np.asarray(s.centre) + s.radius * directions for s in body.sphere_parts]
    if not pts:
        return np.zeros((0, 3))
    return np.vstack(pts) @ r.T + t


def free_wheels(asset: Asset) -> list[str]:
    """Joints that look like wheels and have no drive at all, as the wheels of LeKiwi's URDF. It decides only a note.

    Without a drive an arm's joints with no limits look the same, and so do the rollers of an omni wheel. So a free
    wheel is not carried by another one, as a roller is, and its colliders, with all it carries, reach lower than
    those of every body that no such joint carries: a robot stands on its wheels, and its arm is above them. A
    rover's middle wheels, 11 mm up in the file, still reach lower than its body.
    """
    free = [j for j in asset.joints if is_wheel_joint(j) and j.drive_kind is None and j.body1]
    if not free:
        return []
    below = {j.name: asset.carried(j.body1) for j in free}
    carried = {path for paths in below.values() for path in paths}
    body = _lowest(asset, [path for path in asset.bodies if path not in carried])
    return [
        j.name
        for j in free
        if not any(j.body0 in below[k.name] for k in free if k is not j) and _lowest(asset, below[j.name]) < body
    ]


def _lowest(asset: Asset, paths: list[str]) -> float:
    """The lowest z of the colliders of these bodies, in the file pose (m); inf without colliders."""
    points = [collider_points(asset.bodies[p]) for p in paths if p in asset.bodies]
    return min((float(p[:, 2].min()) for p in points if len(p)), default=math.inf)


def derive(asset: Asset) -> tuple[dict | None, list[str]]:
    """The description in the form of SimReady_Metadata.mobile, or None, and notes for a person.

    A wheel's radius and centre come from a cylinder about its joint axis that holds the colliders of the bodies
    the joint turns. A wheel joint on a body that a wheel turns is a roller, not a wheel.
    """
    notes = []
    # a steering joint carries a wheel: an arm's joint about a vertical axis does not
    under = [j.body0 for j in asset.joints if is_wheel_joint(j)]
    steering = [j.name for j in asset.joints if _is_steering_joint(j) and set(asset.carried(j.body1)) & set(under)]
    if steering:
        return None, [f"{', '.join(steering)} look like steering joints: an Ackermann description needs the steering "
                      "range and the sign of each joint from the robot's maker (docs/wheeled-robots.md)"]  # fmt: skip
    wheels, axes = {}, {}
    turned = {path for j in asset.joints if is_wheel_joint(j) for path in asset.carried(j.body1)}
    for joint in asset.joints:
        if not is_wheel_joint(joint) or joint.body0 in turned:  # a roller turns on an omni wheel
            continue
        # the colliders of the bodies the joint turns: an omni wheel's rollers are bodies of their own
        bodies = [asset.bodies[path] for path in asset.carried(joint.body1) if path in asset.bodies]
        pts = np.vstack([collider_points(b) for b in bodies]) if bodies else np.zeros((0, 3))
        if len(pts) == 0:
            notes.append(f"{joint.name} looks like a wheel, but its body has no collider: it is left out")
            continue
        axis = np.asarray(joint.direction, float) / np.linalg.norm(joint.direction)
        rel = pts - joint.pivot
        t = rel @ axis
        centre = joint.pivot + axis * (t.max() + t.min()) / 2
        wheel = {
            "side": "left" if centre[1] > SIDE_TOL else "right" if centre[1] < -SIDE_TOL else "centre",
            "driven": joint.drive_kind == "velocity",
            "radius": float(np.linalg.norm(rel - np.outer(t, axis), axis=1).max()),
            # Turning about +Y rolls the wheel toward +X: a positive joint speed drives forward when the axis
            # points left.
            "spin": 1 if axis[1] > 0 else -1,
            "center": [float(v) for v in centre],
        }
        if math.isfinite(joint.max_speed):
            wheel["max_speed"] = float(joint.max_speed)
        wheels[joint.name], axes[joint.name] = wheel, axis
    driven = [w for w in wheels.values() if w["driven"]]
    driven_axes = [axes[name] for name, w in wheels.items() if w["driven"]]
    if any(abs(a @ b) < OMNI_AXES for a in driven_axes for b in driven_axes):
        return _omni(wheels, axes, notes)
    left = [w for w in driven if w["side"] == "left"]
    right = [w for w in driven if w["side"] == "right"]
    if not left or not right:
        return None, [*notes, "no driven wheel on each side: a joint with a velocity drive, without limits, about a "
                              "near horizontal axis, left (+Y) and right (-Y) of the robot"]  # fmt: skip
    mobile = {
        "drive": "differential" if len(driven) == 2 else "skid_steer",
        "radius": float(np.mean([w["radius"] for w in driven])),
        "track": float(np.mean([w["center"][1] for w in left]) - np.mean([w["center"][1] for w in right])),
        "axle_center": [float(np.mean([w["center"][i] for w in driven])) for i in (0, 1)],
        "wheels": wheels,
        "steering": {},
    }
    notes.append("a proposal: check that a positive speed of each wheel with spin +1 rolls the robot forward, and "
                 "that the robot's front faces +X")  # fmt: skip
    return mobile, [*notes, *_ground_notes(wheels)]


def _omni(wheels: dict, axes: dict, notes: list[str]) -> tuple[dict | None, list[str]]:
    """The description of a robot on omni wheels: driven wheels whose axes point different ways.

    A positive speed of a joint about the axis a rolls the robot along a x Z, which is each wheel's roll, with
    spin +1. The robot turns about the centre of its driven wheels, and its track is twice their mean distance
    from it.
    """
    driven = {name: w for name, w in wheels.items() if w["driven"]}
    if len(driven) < 3:
        return None, [*notes, "driven wheels whose axes point different ways, as omni wheels do, but fewer than 3"]
    for name, wheel in wheels.items():
        roll = np.cross(axes[name], [0.0, 0.0, 1.0])[:2]
        wheel["roll"] = [float(v) for v in roll / np.linalg.norm(roll)]
        wheel["spin"] = 1
    centres = np.array([w["center"][:2] for w in driven.values()])
    centre = centres.mean(axis=0)
    mobile = {
        "drive": "omni",
        "radius": float(np.mean([w["radius"] for w in driven.values()])),
        "track": float(2 * np.linalg.norm(centres - centre, axis=1).mean()),
        "axle_center": [float(v) for v in centre],
        "wheels": wheels,
        "steering": {},
    }
    notes.append("a proposal for omni wheels: check that each wheel has rollers, and that a positive speed of each "
                 "wheel rolls the robot along its roll")  # fmt: skip
    return mobile, [*notes, *_ground_notes(wheels)]


def _ground_notes(wheels: dict) -> list[str]:
    lowest = min(w["center"][2] - w["radius"] for w in wheels.values())
    if abs(lowest) <= GROUND_TOL:
        return []
    return [f"the lowest wheel point is at z = {lowest * 1000:.1f} mm: the convention puts wheels on z = 0"]


def _is_steering_joint(joint: Joint) -> bool:
    """A revolute joint with a position drive about a near vertical axis, as an Ackermann robot steers. derive
    also wants a wheel below it."""
    return (
        joint.revolute
        and joint.drive_kind == "position"
        and joint.direction is not None
        and abs(joint.direction[2]) > STEERING_AXIS
    )


def write_layer(root: str | Path, mobile: dict) -> Path:
    """A layer next to the root file that sublayers it and adds the description: <stem>_mobile.usda.

    The asset's own files do not change. The layer copies the root layer's metadata, because
    proofmass-check reads the description from the root layer of what it opens.
    """
    from pxr import Sdf, Vt

    def usd(value):
        if isinstance(value, dict):
            return {k: usd(v) for k, v in value.items()}
        if isinstance(value, list):
            return Vt.DoubleArray(value)
        return value

    root = Path(root)
    out = root.parent / f"{root.stem}_mobile.usda"
    base = Sdf.Layer.FindOrOpen(str(root))
    out.unlink(missing_ok=True)
    layer = Sdf.Layer.CreateNew(str(out))
    layer.subLayerPaths.append(root.name)
    layer.defaultPrim = base.defaultPrim
    for key in ("upAxis", "metersPerUnit", "kilogramsPerUnit"):
        if base.pseudoRoot.HasInfo(key):
            layer.pseudoRoot.SetInfo(key, base.pseudoRoot.GetInfo(key))
    data = dict(base.customLayerData)
    meta = dict(data.get(usd_names.LAYER_METADATA, {}))
    meta[usd_names.LAYER_METADATA_MOBILE] = usd(mobile)
    data[usd_names.LAYER_METADATA] = meta
    layer.customLayerData = data
    layer.comment = f"SimReady_Metadata.mobile for {root.name}, derived by proofmass-check describe-wheels"
    layer.Save()
    return out
