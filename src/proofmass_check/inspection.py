# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""proofmass-check inspect: what the reader reads from an asset, and the plan, without an engine.

docs/gui.md, section 5.3. It shows, before a run, which checks will run and why the others will
not, and the joints, drives and masses they will test. It needs pxr, but no engine: in Isaac Sim's
Python pxr exists only after Isaac Sim starts, so it runs in another Python, with usd-core.

The plan is "expected": two things only a built engine knows. LOAD decides whether the other checks
run. And Newton runs DROP only when it builds a free joint.

All values are in SI units, as in results.json. A value that is not finite is None.
"""

import math
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull, QhullError

from proofmass_check import __version__, usd_reader
from proofmass_check.checks import TITLES
from proofmass_check.checks.grip import grip_box
from proofmass_check.checks.passive import held_by_damper, lever, passive_joints
from proofmass_check.engines.capabilities import CAPABILITIES, supported
from proofmass_check.geometry import apply, run_floor
from proofmass_check.model import Asset, Body, Hull, Joint
from proofmass_check.plan import make_plan
from proofmass_check.report import layers, sha256
from proofmass_check.rules import DEFAULT_FRICTION, GRAVITY, PUSH_SETTLE, SPEC_VERSION, Settings
from proofmass_check.wheels import derive

CYLINDER_SIDES = 16  # a 3D view draws a cylinder collider as a prism with this many sides
SHOWN_POINTS = 64  # a 3D view draws a convex hull with at most this many of its points (_shown_hull)


def inspect_asset(file: Path, engine: str, requested: list[str], settings: Settings, geometry: bool) -> dict:
    """What the reader reads from the asset and the expected plan, as a dict for JSON."""
    capabilities = CAPABILITIES[engine]
    variants = usd_reader.choose_variants(file, capabilities.variant_sets, requested)
    asset = usd_reader.read_asset(file, variants)
    if capabilities.reads_mjc_actuators:
        asset = asset.with_mjc_drives()
    plan = make_plan(asset, engine, supported(engine, asset), settings)
    stage = usd_reader.prims(file, variants)
    prims = {p["path"]: p for p in stage}
    pushed = {j.name for j in passive_joints(asset) if not _held(asset, j, PUSH_SETTLE * settings.settle_s)}
    return {
        "tool": {"name": "proofmass-check", "version": __version__},
        "spec_version": SPEC_VERSION,
        "engine": engine,
        "file": str(file),
        "sha256": sha256(file),  # of the root file, as in results.json: the replay of a run compares them
        "layers_sha256": layers(file).get("layers_sha256"),  # of all its layers: the replay compares these first
        "name": asset.name,
        "variant_sets": usd_reader.variant_sets(file),
        "variants": dict(variants),
        "floor": _number(run_floor(asset, settings)),
        "articulated": asset.articulated,
        "root_body": asset.root_body,
        "world_fixed": list(asset.world_fixed),
        "held": asset.held,  # the checks hold the root body where the file puts it (spec, section 3)
        "free_roots": list(asset.free_roots),
        "plan": [
            {
                "id": c,
                "title": TITLES[c],
                "runs": plan.runs(c),
                "reason": plan.skip.get(c),
                "na_reason": plan.reasons.get(c),  # the reason as a code (spec, section 3)
            }
            for c in TITLES
        ],
        "notes": list(plan.notes),
        "bodies": [_body(b, geometry) for b in asset.bodies.values()],
        "joints": [_joint(asset, j, prims.get(j.prim, {}), pushed) for j in asset.joints],
        "sites": [_site(s) for s in asset.sites],
        "wheeled": _wheeled(asset),
        "derived_mobile": _derived(asset) if plan.wheels_without_mobile else None,
        "default_friction": DEFAULT_FRICTION,  # what the checks give a collider with no physics material
        "prims": stage,  # every prim as written, for the GUI's tree: as usdview shows the stage
    }


def _derived(asset: Asset) -> dict:
    """A proposed SimReady_Metadata.mobile for a robot whose joints look like wheels, and why (wheels.py)."""
    mobile, notes = derive(asset)
    return {"mobile": mobile, "notes": notes}


def _number(value) -> float | None:
    return float(value) if value is not None and math.isfinite(value) else None


def _vector(values) -> list | None:
    return None if values is None else [_number(v) for v in np.asarray(values, float).ravel()]


def _body(body: Body, geometry: bool) -> dict:
    mass, volume = _number(body.mass), _number(body.volume)
    data = {
        "path": body.path,
        "name": body.name,
        "mass": mass,  # None: the engine computes it
        "com": _vector(body.com),  # m, in the body's frame
        "inertia": _vector(body.inertia),  # principal moments, kg m^2; None: the engine computes them
        "volume": volume,  # m^3 of its colliders as written; None when one is not closed
        "density": mass / volume if mass and volume else None,  # kg/m^3: one density on most bodies is a CAD default
        "pose": [_vector(row) for row in body.pose],  # body frame to world, 4x4, for column vectors
        "colliders": body.colliders,
    }
    if geometry:  # a capsule is drawn as its parts: a cylinder and two spheres with its name
        data["hulls"] = [_shown_hull(h) for h in body.hulls]
        data["cylinders"] = [
            {"name": c.name, "centre": _vector(c.centre), "axis": _vector(c.axis), "radius": c.radius,
             "height": c.height}
            for c in body.cylinder_parts
        ]  # fmt: skip
        data["spheres"] = [{"name": s.name, "centre": _vector(s.centre), "radius": s.radius} for s in body.sphere_parts]
    return data


def _shown_hull(hull: Hull) -> dict:
    """A hull collider as a 3D view draws it.

    A convex hull of more than SHOWN_POINTS points, as a convexHull approximation of a fine render mesh
    gives (LeKiwi's 81 hulls have 124,048 triangles), is drawn as the hull of SHOWN_POINTS of them, spread
    over it, and `shown_of` gives how many it has. The checks use the whole hull: this changes only the view.
    A mesh that is not convex is drawn as it is. `hull_vertices` gives the vertices of a convexHull collider's hull
    (None for another collider): PhysX and Newton keep at most 64 (docs/spec.md, section 3).
    """
    points, triangles, of = hull.points, hull.triangles, None
    vertices = len(hull.points) if hull.convex_hull else None
    if len(points) > SHOWN_POINTS:
        try:
            convex = len(ConvexHull(points).vertices) == len(points)
            if convex:
                picked = _spread(points, SHOWN_POINTS)
                simplices = ConvexHull(picked).simplices
                kept = np.unique(simplices)
                index = np.full(len(picked), -1)
                index[kept] = np.arange(len(kept))
                points, triangles, of = picked[kept], index[simplices], len(hull.points)
        except QhullError:  # flat: drawn as it is
            pass
    return {
        "name": hull.name,
        "points": [_vector(p) for p in points],
        "triangles": triangles.tolist(),
        "shown_of": of,
        "hull_vertices": vertices,
    }


def _spread(points: np.ndarray, count: int) -> np.ndarray:
    """count of the points, each the farthest from those picked before it, from the one farthest from their mean."""
    picked = [int(np.argmax(np.linalg.norm(points - points.mean(axis=0), axis=1)))]
    distance = np.linalg.norm(points - points[picked[0]], axis=1)
    while len(picked) < count:
        picked.append(int(np.argmax(distance)))
        distance = np.minimum(distance, np.linalg.norm(points - points[picked[-1]], axis=1))
    return points[picked]


def _held(asset: Asset, joint: Joint, seconds: float) -> bool:
    """held_by_damper, or False when it needs a mass that only the engine computes: the run decides then."""
    try:
        return held_by_damper(asset, joint, seconds)
    except ValueError:
        return False


def _joint(asset: Asset, joint: Joint, prim: dict, pushed: set[str]) -> dict:
    """A joint as JSON. pushed: the joints PASSIVE pushes (checks/passive.py, passive_joints)."""
    drive = joint.drive
    source = None
    if drive is not None:
        source = "MjcActuator" if drive is joint.mjc_drive else "PhysicsDriveAPI"
    return {
        "name": joint.name,
        "prim": joint.prim,
        "kind": joint.kind,
        "usd_type": joint.usd_type,
        "body0": joint.body0,
        "body1": joint.body1,
        "axis": joint.axis,
        "pivot": _vector(joint.pivot),
        "direction": _vector(joint.direction),
        "lower": _number(joint.lower),
        "upper": _number(joint.upper),
        "rest": _number(joint.rest),
        "max_speed": _number(joint.max_speed),
        "drive": None if drive is None else {
            "stiffness": drive.stiffness, "damping": drive.damping, "max_force": _number(drive.max_force),
            "kind": drive.kind,  # "position" or "velocity", as the checks read it, or None
            "mode": drive.mode, "target_position": _number(drive.target_position),
            "target_velocity": _number(drive.target_velocity),
        },
        "drive_from": source,
        "mimic": None if joint.mimic is None else {"leader": joint.mimic.leader, "ratio": joint.mimic.ratio},
        "d6": joint.d6,
        "driven": joint.drive_kind == "position",  # HOLD, TRACK, LIMIT and STABLE move it
        "pushed": joint.name in pushed,  # PASSIVE pushes it
        "limited": joint.limited,
        **_load(asset, joint),
        "schemas": prim.get("schemas", []),
        "attributes": prim.get("attributes", {}),
        "relationships": prim.get("relationships", {}),
    }  # fmt: skip


def _load(asset: Asset, joint: Joint) -> dict:
    """The mass a joint carries, where its centre is, its distance from the axis, and the largest gravity load.

    The gravity load is the term PASSIVE starts its push from (checks/passive.py, base_push), without
    the factor: N m for a revolute joint, N for a prismatic one. It is a number to read next to the
    drive's max force. It decides nothing.
    """
    unknown = {"carried_mass": None, "carried_centre": None, "lever": None, "gravity_load": None}
    if not joint.moves or joint.pivot is None or joint.direction is None:
        return unknown
    try:
        mass, distance = lever(asset, joint)
    except ValueError:  # a mass that only the engine computes
        return unknown
    carried = [asset.bodies[path] for path in asset.carried(joint.body1)] if joint.body1 else []
    centre = sum(b.mass * apply(b.pose, b.com) for b in carried) / mass if mass > 0 else None
    axis = joint.direction
    if joint.revolute:
        tilt = float(np.linalg.norm(np.cross(axis, [0.0, 0.0, 1.0])))  # 0 for a vertical axis
        load = mass * GRAVITY * distance * tilt
    else:
        load = mass * GRAVITY * abs(float(axis[2]))
    return {
        "carried_mass": _number(mass),
        "carried_centre": _vector(centre),  # m, in the world, file pose: where a 3D view draws a limit's arc
        "lever": _number(distance) if joint.revolute else None,
        "gravity_load": _number(load),
    }


def _site(site) -> dict:
    box = grip_box(site)  # the box GRIP closes the fingers on (checks/grip.py)
    return {
        "name": site.name,
        "body": site.body,
        "centre": _vector(site.centre),
        "forward": _vector(site.forward),
        "line": _vector(site.line),
        "closing": _vector(site.closing),
        "opening": _number(site.opening),
        "pad": _number(site.pad),
        "payload": _number(site.payload),
        "grip_box": {
            "size": [_number(v) for v in box.size],  # m: across the pads, along the grip line, along the approach
            "centre": _vector(box.centre),
            "rotation": [_vector(row) for row in box.rotation],  # its columns are the box's axes in the world
        },
    }


def _wheeled(asset: Asset) -> dict | None:
    base = asset.wheeled
    if base is None:
        return None
    return {
        "drive": base.drive,
        "radius": _number(base.radius),
        "track": _number(base.track),
        "axle_centre": _vector(base.axle_centre),
        "wheels": [
            {
                "name": w.name,
                "side": w.side,
                "driven": w.driven,
                "radius": _number(w.radius),
                "centre": _vector(w.centre),
                "max_acceleration": _number(w.max_acceleration) if w.max_acceleration is not None else None,
            }
            for w in base.wheels
        ],
        "steering": [s.name for s in base.steering],
    }
