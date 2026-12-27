# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""Which checks run on an asset, and why the others do not.

The plan depends on the asset, the run's settings and the checks the engine supports. It never
depends on what the engine measures, so every engine gets the same plan for the same asset.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from proofmass_check import rules
from proofmass_check.checks import TITLES, NaReason
from proofmass_check.checks.grip import choose_site
from proofmass_check.checks.inertia import judged_bodies
from proofmass_check.checks.passive import passive_joints
from proofmass_check.checks.torque import torque_joints
from proofmass_check.model import Asset, Body, GripperSite, Joint
from proofmass_check.rules import Settings
from proofmass_check.wheels import free_wheels, is_wheel_joint


@dataclass(frozen=True)
class Plan:
    skip: Mapping[str, str]  # check ID: why it does not run
    driven: tuple[Joint, ...]  # joints with a position drive
    limited: tuple[Joint, ...]  # driven joints with both limits
    speed_limited: tuple[Joint, ...]  # limited driven joints with a speed limit
    passive: tuple[Joint, ...]  # joints PASSIVE pushes
    site: GripperSite | None  # the gripper site GRIP tests
    notes: tuple[str, ...]
    engine_cannot_run: tuple[str, ...] = ()  # checks the asset needs that the engine cannot run yet
    gripper_without_site: tuple[str, ...] = ()  # joints that look like fingers, on an asset with no gripper site
    wheels_without_mobile: tuple[str, ...] = ()  # joints that look like wheels, on an asset with no mobile description
    wheels_without_force_limit: tuple[str, ...] = ()  # driven wheels whose drive has no maxForce
    bodies_of_one_density: tuple[str, ...] = ()  # bodies whose masses share one density, as from a CAD default
    reasons: Mapping[str, NaReason] = field(default_factory=dict)  # check ID: why it does not run, as a code
    force_limited: tuple[Joint, ...] = ()  # driven joints whose drive has a force limit that TORQUE can judge

    def runs(self, check_id: str) -> bool:
        return check_id not in self.skip


Skips = dict[str, tuple[str, NaReason]]  # check ID: why it does not run, in words and as a code


def make_plan(
    asset: Asset, engine: str, supported: Collection[str], settings: Settings, excluded: Collection[str] = ()
) -> Plan:
    """excluded: joints the engine cannot drive or measure one by one. No check tests them."""
    driven = tuple(j for j in asset.joints if j.moves and j.drive_kind == "position" and j.name not in excluded)
    limited = tuple(j for j in driven if j.limited)
    speed_limited = tuple(j for j in limited if 0 < j.max_speed < float("inf"))
    force_limited = torque_joints(asset, driven)
    passive = tuple(j for j in passive_joints(asset) if j.name not in excluded)
    site, notes = choose_site(asset)

    has_drives = any(j.moves and j.drive_kind == "position" for j in asset.joints)  # excluded joints count here
    skips = (
        _drop_skip(asset, has_drives, settings)
        | _drive_skips(driven, limited, speed_limited, force_limited)
        | _wheel_skips(asset, settings)
    )
    skips |= _data_skips(asset, passive)
    if site is None:
        why = "; ".join(notes) if notes else "the asset has no gripper site (gripper_maxOpening)"
        skips["GRIP"] = skips["SHAKE"] = (why, "no_data")
        notes = []
    cannot = tuple(c for c in TITLES if c not in supported and c not in skips)
    for check_id in cannot:
        skips[check_id] = (f"the {engine} engine cannot run this check on this asset yet", "engine")
    skip = {c: why for c, (why, _) in skips.items()}
    reasons = {c: reason for c, (_, reason) in skips.items()}
    notes = list(notes)
    if asset.free_roots:
        names = ", ".join(path.rsplit("/", 1)[-1] for path in asset.free_roots)
        notes.append(f"{names} joins the asset to the world with every axis free, so it is left out (spec, section 2)")
    if asset.held:
        root = asset.root_body.rsplit("/", 1)[-1]
        notes.append(
            f"the asset is not fixed to the world: the checks hold its root body ({root}) where the file puts it, "
            "as a scene fixes an arm (docs/spec.md, section 3)"
        )
    notes += _root_on_body_notes(asset)
    notes += _unread_collider_notes(asset)
    notes += _loose_body_notes(asset)
    if cannot:  # a PASS does not cover these: the run must say so where a reader of the verdict looks
        notes.append(
            f"the {engine} engine cannot run {', '.join(cannot)} on this asset yet, so this result does not cover them"
        )
    if engine != "physx":
        notes += _friction_notes(asset, engine)
    wheels = [j.name for j in asset.joints if _looks_like_a_wheel(j)] if asset.wheeled is None else []
    notes += _undescribed_wheel_notes(asset, wheels)
    fingers = _fingers(asset) if not asset.sites else []
    if fingers:  # a gripper without its site would pass with GRIP and SHAKE never run
        notes.append(
            f"{', '.join(fingers)} look like a gripper's fingers, but the asset has no gripper site "
            "(gripper_maxOpening, gripper_maxPayload), so GRIP and SHAKE do not run (docs/spec.md, GRIP)"
        )
    notes += _ramp_notes(asset)
    unlimited = _unlimited_wheels(asset)
    if unlimited:  # an ideal motor gives any torque, so DRIVE passes however weak the real motor is
        notes.append(
            f"{', '.join(unlimited)} have no force limit (maxForce), so their motors give any torque: STAND, DRIVE, "
            "STRAFE, TURN and STEER do not test whether the motors can move the robot (docs/spec.md, section 3)"
        )
    uniform, density, share = _one_density(asset)
    notes += _one_density_note(uniform, density, share)
    notes += _fine_hull_notes(asset)
    return Plan(
        skip,
        driven,
        limited,
        speed_limited,
        passive,
        site,
        tuple(notes),
        cannot,
        tuple(fingers),
        tuple(wheels),
        tuple(unlimited),
        tuple(uniform),
        reasons,
        force_limited,
    )


def _root_on_body_notes(asset: Asset) -> list[str]:
    """The note on an asset that is fixed to the world but has its articulation root on a body, or none. PhysX then
    solves a free base and a separate constraint that holds it, and a drive can stop away from its target. The file is
    not changed for the checks, so it can fail HOLD and TRACK in PhysX alone. It decides nothing but a note."""
    if not asset.world_fixed or not asset.root_on_body:
        return []
    joint = asset.world_fixed[0]
    return [
        f"PhysicsArticulationRootAPI is on the body {asset.bodies[asset.root_on_body].name}, and {joint} fixes the "
        "asset to the world: PhysX solves the base as a free one that a separate constraint holds, so a drive with "
        "little stiffness for its damping can stop away from its target, and HOLD or TRACK can fail in PhysX alone. "
        f"Put the API, with its PhysxArticulationAPI, on {joint} or on a prim above the bodies (docs/spec.md, "
        "section 5)"
    ]


COLLIDERS_NAMED = 3  # the note names this many colliders that the reader does not read


def _unread_collider_notes(asset: Asset) -> list[str]:
    """The note on colliders of a type that the reader does not read, or none. An engine can build such a collider,
    and the asset then rests on a part that DROP does not see. It decides nothing but a note."""
    unread = [f"{body.name}/{collider}" for body in asset.bodies.values() for collider in body.unread_colliders]
    if not unread:
        return []
    names = ", ".join(unread[:COLLIDERS_NAMED]) + (", ..." if len(unread) > COLLIDERS_NAMED else "")
    colliders = "1 collider is" if len(unread) == 1 else f"{len(unread)} colliders are"
    return [
        f"{colliders} of a type that the checks do not read ({names}): the height of the floor, DROP and INERTIA do "
        "not count such a collider, even when the engine builds one (docs/spec.md, section 2)"
    ]


def _loose_body_notes(asset: Asset) -> list[str]:
    """The note on bodies that no enabled joint holds to the rest of an asset with joints, or none. A disabled joint is
    left out of the asset, so a part that falls off without it would pass with no word. It decides nothing but a
    note: a part can be loose by design (docs/spec.md, section 3)."""
    loose = _loose_groups(asset)
    if not loose:
        return []
    parts = []
    for paths, disabled in loose:
        names = " + ".join(asset.bodies[path].name for path in paths)
        verb = "is" if len(disabled) == 1 else "are"
        parts.append(f"{names} ({', '.join(disabled)} {verb} disabled)" if disabled else names)
    one = sum(len(paths) for paths, _ in loose) == 1
    return [
        f"no enabled joint holds {', '.join(parts)} to the rest of the asset (root body "
        f"{asset.bodies[asset.root_body].name}): {'it is a free body' if one else 'they are free bodies'} that can "
        "fall off, and no check fails for that. A part that must stay on needs an enabled joint; a part that is loose "
        "by design is fine (docs/spec.md, section 3)"
    ]


def _loose_groups(asset: Asset) -> list[tuple[list[str], list[str]]]:
    """The loose bodies in groups, each group joined to itself: the paths of its bodies, and the names of the disabled
    joints that would connect it to another body or to the world. A body is loose when enabled joints lead from it
    neither to the root body, nor to the world, nor to a kinematic body. None in an asset with no joints: its bodies
    are separate props."""
    if not asset.links:
        return []
    group = {path: {path} for path in asset.bodies}
    held = {asset.root_body} | {path for path, body in asset.bodies.items() if body.kinematic}
    for link in asset.links:
        if not link.enabled:
            continue
        if link.body0 and link.body1:
            joined = group[link.body0] | group[link.body1]
            group.update(dict.fromkeys(joined, joined))
        else:
            held |= {link.body0, link.body1}
    loose = []
    for path in asset.bodies:  # in the file's order
        bodies = group[path]
        if bodies & held or any(path in paths for paths, _ in loose):
            continue
        disabled = [k.name for k in asset.links if not k.enabled and (k.body0 in bodies) != (k.body1 in bodies)]
        loose.append(([p for p in asset.bodies if p in bodies], disabled))
    return loose


# Densities, kg/m3, that a tool gives a part without a material. They only name the material in the note.
DEFAULT_DENSITIES = {
    7850.0: "steel, the default material of Autodesk Fusion",
    1000.0: "water, the default density of a geom in MuJoCo and of a shape in Newton",
}


def _one_density(asset: Asset) -> tuple[list[str], float, float]:
    """The bodies whose masses share one density, their density (kg/m3), and their share of the mass the USD gives.

    A body's density is its mass over the volume of its colliders as the USD writes them; a body without both
    is not measured. Bodies whose masses and volumes both differ by at most ONE_DENSITY_TOL are copies of one
    part: four copies of a wheel share a density whatever it is made of. Of the groups of at least
    ONE_DENSITY_MIN_PARTS parts whose densities differ by at most ONE_DENSITY_TOL, the heaviest counts. Nothing
    when it holds less than ONE_DENSITY_SHARE of the mass. It decides nothing but a note.
    """
    given = [b for b in asset.bodies.values() if b.mass]
    parts: list[list[Body]] = []
    for body in sorted((b for b in given if b.volume), key=lambda b: b.mass):
        part = next((p for p in parts if _close(body.mass, p[0].mass) and _close(body.volume, p[0].volume)), None)
        if part:
            part.append(body)
        else:
            parts.append([body])
    parts.sort(key=lambda p: p[0].mass / p[0].volume)
    density = [p[0].mass / p[0].volume for p in parts]
    weight = [sum(b.mass for b in p) for p in parts]
    best, best_mass, start, mass = [], 0.0, 0, 0.0
    for end in range(len(parts)):
        mass += weight[end]
        while density[end] > (1 + rules.ONE_DENSITY_TOL) * density[start]:
            mass -= weight[start]
            start += 1
        if end + 1 - start >= rules.ONE_DENSITY_MIN_PARTS and mass > best_mass:
            best, best_mass = [b for p in parts[start : end + 1] for b in p], mass
    total = sum(b.mass for b in given)
    if not best or best_mass < rules.ONE_DENSITY_SHARE * total:
        return [], 0.0, 0.0
    group = set(map(id, best))
    names = [b.name for b in asset.bodies.values() if id(b) in group]  # in the file's order
    return names, best_mass / sum(b.volume for b in best), best_mass / total


def _close(a: float, b: float) -> bool:
    return abs(a / b - 1) <= rules.ONE_DENSITY_TOL


def _one_density_note(bodies: list[str], density: float, share: float) -> list[str]:
    """The note on masses of one density, or none: a robot of one material passes every check, however wrong its
    masses are."""
    if not bodies:
        return []
    known = next((f" ({name})" for value, name in DEFAULT_DENSITIES.items() if _close(density, value)), "")
    return [
        f"{len(bodies)} bodies, {share:.0%} of the mass, have one density, {density:.0f} kg/m3{known}: their masses "
        "likely come from one material given to every part, as a CAD tool gives a part without a material its "
        "default, and no check tests a body's mass (docs/spec.md, section 3)"
    ]


def _ramp_notes(asset: Asset) -> list[str]:
    """A ramp changes how the robot starts, so a reader comparing runs must know of it."""
    ramps = [w for w in asset.wheeled.wheels if w.driven and w.max_acceleration] if asset.wheeled else []
    if not ramps:
        return []
    rates = ", ".join(f"{w.name} {w.max_acceleration:.3g} rad/s2" for w in ramps)
    return [
        f"the wheels' speed commands ramp up at their max_acceleration ({rates}), as their controllers do "
        "(docs/spec.md, section 4.2)"
    ]


ENGINE_HULL_VERTICES = 64  # PhysX, and Newton by default, keep at most this many vertices of a convexHull collider
FINE_HULLS_NAMED = 3  # the note names this many such colliders, those with the most vertices first


def _fine_hull_notes(asset: Asset) -> list[str]:
    """The note on convexHull colliders whose hulls have more than ENGINE_HULL_VERTICES vertices, or none. PhysX
    keeps at most 64 (physxConvexHullCollision:hullVertexLimit takes 8 to 64), and Newton 64 unless
    newton:maxHullVertices gives more, so such a collider is coarser in the engine than in the file: a round roller
    rolls as a polyhedron. The checks read the whole hull (docs/spec.md, section 2). It decides nothing but a note."""
    fine = [(len(h.points), f"{body.name}/{h.name}") for body in asset.bodies.values() for h in body.hulls
            if h.convex_hull and len(h.points) > ENGINE_HULL_VERTICES]  # fmt: skip
    if not fine:
        return []
    fine.sort(key=lambda hull: -hull[0])  # stable: in the file's order among equals
    names = ", ".join(name for _, name in fine[:FINE_HULLS_NAMED]) + (", ..." if len(fine) > FINE_HULLS_NAMED else "")
    if len(fine) == 1:
        colliders = f"1 convexHull collider has a hull of {fine[0][0]} vertices"
    else:
        colliders = (
            f"{len(fine)} convexHull colliders have hulls of more than {ENGINE_HULL_VERTICES} vertices, "
            f"up to {fine[0][0]}"
        )
    return [
        f"{colliders} ({names}): PhysX and Newton (by default) keep at most {ENGINE_HULL_VERTICES} vertices of a "
        "hull, so the engine's collider is coarser than the file's, and round parts such as wheels and omni rollers "
        f"roll as polyhedra; split such a part into convex pieces of at most {ENGINE_HULL_VERTICES} vertices each, "
        "as a change of friction does not fix it (docs/spec.md, section 3)"
    ]


def _friction_notes(asset: Asset, engine: str) -> list[str]:
    """Notes for an engine that is not PhysX: the joints with friction that only PhysX reads, in either of its two
    forms. The other engines move the joint without it, so a joint that friction holds still in PhysX can pass
    PASSIVE there (docs/spec.md, section 5). It decides nothing but a note."""
    notes = []
    rubbing = [f"{j.name} {j.physx_friction:g}" for j in asset.joints if j.moves and j.physx_friction > 0]
    if rubbing:
        notes.append(
            f"only PhysX reads joint friction (physxJoint:jointFriction), so in the {engine} engine these "
            f"joints move without it: {', '.join(rubbing)}"
        )
    resisting = []  # as efforts: NVIDIA says Isaac Sim's importers write a joint's friction so after 6.1
    for j in asset.joints:
        if j.moves and (j.physx_static_friction_effort > 0 or j.physx_dynamic_friction_effort > 0):
            unit = "N m" if j.revolute else "N"
            resisting.append(
                f"{j.name} static {j.physx_static_friction_effort:g} {unit}, "
                f"dynamic {j.physx_dynamic_friction_effort:g} {unit}"
            )
    if resisting:
        notes.append(
            "only PhysX reads the friction efforts of PhysxJointAxisAPI (physxJointAxis:<axis>:staticFrictionEffort "
            f"and dynamicFrictionEffort), so in the {engine} engine these joints move without them: "
            f"{'; '.join(resisting)}"
        )
    return notes


def _unlimited_wheels(asset: Asset) -> list[str]:
    """The driven wheels of a described robot whose drive has no force limit. It decides nothing but a note."""
    if asset.wheeled is None:
        return []
    names = []
    for wheel in asset.wheeled.wheels:
        drive = asset.joint(wheel.name).drive
        if wheel.driven and drive and drive.force_limit is None:
            names.append(wheel.name)
    return names


def _fingers(asset: Asset) -> list[str]:
    """Joints that look like a gripper's fingers: a joint that others follow (a mimic) and its followers, or
    driven sliding joints with limits on one body that move along one line, as a pair of fingers. A mimic pair
    that is a wheel or carries one is a suspension, such as a rover's rockers coupled as a differential, not
    fingers. It decides nothing but a note."""
    names = set()
    by_name = {j.name: j for j in asset.joints}  # a leader can be a prim the reader split or did not read
    for j in asset.joints:
        pair = (j, by_name.get(j.mimic.leader)) if j.mimic else ()
        if pair and not any(p is not None and _carries_a_wheel(asset, p) for p in pair):
            names |= {j.name, j.mimic.leader}
    sliders = [j for j in asset.joints if j.kind == "prismatic" and j.limited and j.drive_kind == "position"
               and j.direction is not None]  # fmt: skip
    for a in sliders:
        for b in sliders:
            if a is not b and a.body0 == b.body0 and abs(float(a.direction @ b.direction)) > 0.9:
                names |= {a.name, b.name}
    return [j.name for j in asset.joints if j.name in names]


def _carries_a_wheel(asset: Asset, joint: Joint) -> bool:
    """True when the joint is a wheel or a wheel turns below it: a wheel of the robot's description, or a joint
    that looks like one."""
    described = {w.name for w in asset.wheeled.wheels} if asset.wheeled else set()
    below = set(asset.carried(joint.body1))
    return any((j is joint or j.body0 in below) and (j.name in described or is_wheel_joint(j)) for j in asset.joints)


def _undescribed_wheel_notes(asset: Asset, wheels: list[str]) -> list[str]:
    """A note on the wheels of an asset with no mobile description: the wheeled checks do not run on it, so a robot
    on wheels would pass on LOAD and DROP alone. It decides nothing but a note."""
    if wheels:
        return [
            f"{', '.join(wheels)} look like wheels (no limits, a horizontal axis, a velocity drive), but the asset "
            "has no SimReady_Metadata.mobile, so STAND, DRIVE, STRAFE, TURN and STEER do not run: proofmass-check "
            "describe-wheels proposes one (docs/wheeled-robots.md)"
        ]
    # wheels with no drive at all, as in LeKiwi's URDF; a cart's free wheels look the same, so the note says "if"
    free = free_wheels(asset) if asset.wheeled is None else []
    if not free:
        return []
    return [
        f"{', '.join(free)} look like wheels without a drive (no limits, a horizontal axis), and the asset has no "
        "SimReady_Metadata.mobile: a robot that drives on them needs a velocity drive on each driven wheel and the "
        "description, else STAND, DRIVE, STRAFE, TURN and STEER do not run (docs/wheeled-robots.md)"
    ]


def _looks_like_a_wheel(joint: Joint) -> bool:
    """A wheel joint with a velocity drive: how the wheels of other makers' robots look. It decides nothing but a
    note."""
    return is_wheel_joint(joint) and joint.drive_kind == "velocity"


def _drop_skip(asset: Asset, has_drives: bool, settings: Settings) -> Skips:
    if not settings.floor:
        return {"DROP": ("the run has no floor (--no-floor)", "setting")}
    if asset.world_fixed:
        return {"DROP": (f"the asset is fixed to the world by {', '.join(asset.world_fixed)}", "not_applicable")}
    if asset.wheeled:
        return {"DROP": ("a wheeled robot: STAND drops it instead", "not_applicable")}
    if has_drives:
        return {"DROP": ("the asset has position drives, so its joints are checked instead", "not_applicable")}
    return {}


def _data_skips(asset: Asset, passive) -> Skips:
    skips: Skips = {}
    if not judged_bodies(asset):
        skips["INERTIA"] = ("no body has its mass, its inertia (diagonalInertia) and colliders in the USD", "no_data")
    if not passive:
        skips["PASSIVE"] = ("no joint without a position drive has limits", "no_data")
    return skips


def _drive_skips(driven, limited, speed_limited, force_limited) -> Skips:
    if not driven:
        why = "no joint has a position drive"
        return dict.fromkeys(("HOLD", "TRACK", "LIMIT", "STABLE", "SPEED", "TORQUE"), (why, "no_data"))
    skips: Skips = {}
    if not limited:
        why = "no joint with a position drive has limits"
        skips = dict.fromkeys(("TRACK", "LIMIT", "STABLE", "SPEED"), (why, "no_data"))
    elif not speed_limited:
        skips["SPEED"] = ("no joint with a position drive has a speed limit", "no_data")
    if not force_limited:
        limits = any(j.drive.force_limit is not None for j in driven)
        why = (
            "each joint with a force limit is in a loop, on a D6 joint or not joined to the root body"
            if limits
            else "no joint with a position drive has a force limit (maxForce)"
        )
        skips["TORQUE"] = (why, "no_data")
    return skips


# Each drive of WheeledBase.drive, as a message names the robot.
ROBOT_OF_DRIVE = {
    "differential": "a differential robot",
    "skid_steer": "a skid-steer robot",
    "ackermann": "an Ackermann robot",
    "omni": "an omni robot",
}


def _wheel_skips(asset: Asset, settings: Settings) -> Skips:
    wheel_checks = ("STAND", "DRIVE", "STRAFE", "TURN", "STEER")
    if asset.wheeled is None:  # no data: a robot on wheels without its description is not told from a cupboard
        return dict.fromkeys(wheel_checks, ("not a wheeled robot (no SimReady_Metadata.mobile)", "no_data"))
    if not settings.floor:
        return dict.fromkeys(wheel_checks, ("the run has no floor (--no-floor)", "setting"))
    drive = asset.wheeled.drive
    robot = ROBOT_OF_DRIVE[drive]
    sideways = (f"{robot} does not drive sideways: only omni wheels do", "not_applicable")
    no_steer = (f"{robot} does not steer: see TURN", "not_applicable")
    if drive == "ackermann":
        return {"TURN": (f"{robot} turns by steering: see STEER", "not_applicable"), "STRAFE": sideways}
    if drive == "omni":
        return {"STEER": no_steer}
    return {"STEER": no_steer, "STRAFE": sideways}
