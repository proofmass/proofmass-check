# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""What the checks know about an asset: its bodies, joints and gripper sites.

usd_reader.py fills these classes from the USD. Every value is in SI units: metres, kilograms,
seconds and radians. The USD stores revolute joint angles in degrees, and the reader converts
them, so no other module has to.

Transforms are 4x4 numpy arrays for column vectors: a point p goes to `m[:3, :3] @ p + m[:3, 3]`.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np

JointKind = Literal["revolute", "prismatic", "fixed", "other"]
DriveKind = Literal["position", "velocity"]
NO_FORCE_LIMIT = 1e30  # a maxForce this large is no limit: files write inf or the largest float32, 3.4e38


@dataclass(frozen=True, eq=False)
class Hull:
    """A collider made of points, in the frame of its body. A box collider is its 8 corners."""

    name: str
    points: np.ndarray  # (n, 3), m
    triangles: np.ndarray  # (k, 3), indices into points
    convex_hull: bool = False  # a mesh's physics:approximation convexHull: its points are the hull's vertices


@dataclass(frozen=True, eq=False)
class Cylinder:
    """A cylinder collider, such as a wheel, in the frame of its body."""

    name: str
    centre: np.ndarray  # m
    axis: np.ndarray  # unit vector
    radius: float  # m
    height: float  # m


@dataclass(frozen=True, eq=False)
class Sphere:
    """A sphere collider, such as a ball caster or a wheel some makers model as a ball, in the frame of its body."""

    name: str
    centre: np.ndarray  # m
    radius: float  # m


@dataclass(frozen=True, eq=False)
class Capsule:
    """A capsule collider in the frame of its body. Its surface is the side of a cylinder and a sphere at each end."""

    side: Cylinder
    ends: tuple[Sphere, Sphere]


@dataclass(frozen=True, eq=False)
class Body:
    """A rigid body, in the pose it has in the file.

    The body's frame is the prim's position and rotation without its scale. Engines report body
    poses in this frame, so the colliders and the centre of mass are stored in it too.
    """

    path: str
    name: str
    pose: np.ndarray  # 4x4, body frame to world, without scale
    world: np.ndarray  # 4x4, the prim's full local-to-world transform, with scale
    mass: float | None  # kg, or None when the USD leaves the mass to the engine
    com: np.ndarray  # centre of mass in the body's frame, m (the origin when the USD does not give it)
    hulls: tuple[Hull, ...] = ()
    cylinders: tuple[Cylinder, ...] = ()
    spheres: tuple[Sphere, ...] = ()
    capsules: tuple[Capsule, ...] = ()
    # Each prim with PhysicsCollisionAPI of a type that the reader does not read, as "name (type)"
    unread_colliders: tuple[str, ...] = ()
    inertia: np.ndarray | None = None  # principal moments, kg m^2, or None when the USD leaves them to the engine
    principal_axes: np.ndarray = field(default_factory=lambda: np.eye(3))  # 3x3, their directions in the body's frame
    com_given: bool = True  # False: the USD does not give com, and the engine computes it
    # m^3: the solid volume of its colliders as the USD writes them, before any approximation, or None when one of
    # them has none (a mesh that is not closed) or the body has no collider
    volume: float | None = None
    kinematic: bool = False  # physics:kinematicEnabled: only a program moves it, so it does not fall

    @property
    def colliders(self) -> int:
        """How many colliders the reader read. unread_colliders are not among them."""
        return len(self.hulls) + len(self.cylinders) + len(self.spheres) + len(self.capsules)

    @property
    def cylinder_parts(self) -> tuple[Cylinder, ...]:
        """The cylinders, and the side of each capsule."""
        return self.cylinders + tuple(c.side for c in self.capsules)

    @property
    def sphere_parts(self) -> tuple[Sphere, ...]:
        """The spheres, and both ends of each capsule."""
        return self.spheres + tuple(end for c in self.capsules for end in c.ends)


@dataclass(frozen=True)
class Drive:
    """A joint drive, per radian for a revolute joint (the USD gives it per degree)."""

    stiffness: float  # N/m, or N m/rad
    damping: float  # N s/m, or N m s/rad
    max_force: float | None  # N, or N m
    # What a PhysicsDriveAPI also gives, for a person who looks at the asset: no check reads it. None for the
    # drive an MjcActuator gives.
    mode: str | None = None  # physics:type, "force" or "acceleration"
    target_position: float | None = None  # rad or m
    target_velocity: float | None = None  # rad/s or m/s

    @property
    def kind(self) -> DriveKind | None:
        """What the drive does.

        "position" when it has stiffness. "velocity" when it has only damping: a driven wheel, or a
        door closer. None when it exerts nothing.
        """
        if self.stiffness > 0:
            return "position"
        if self.damping > 0:
            return "velocity"
        return None

    @property
    def force_limit(self) -> float | None:
        """The most the drive gives (N or N m), or None when nothing limits it."""
        return None if self.max_force is None or self.max_force >= NO_FORCE_LIMIT else self.max_force


@dataclass(frozen=True)
class Mimic:
    """A joint that follows another one: follower position = ratio x leader position."""

    leader: str
    ratio: float


@dataclass(frozen=True, eq=False)
class Joint:
    """A joint with at most one degree of freedom.

    The reader splits a generic (D6) joint into one Joint per free axis, as PhysX does. `d6` then
    names the joint it came from.
    """

    name: str  # no other joint of the asset has it: the checks, the engines and the results find a joint by it
    kind: JointKind
    usd_type: str  # for example "PhysicsRevoluteJoint"
    body0: str | None  # body path, or None for the world
    body1: str | None
    # The joint frame in each body's frame (in the world for an empty side). The reader converts
    # it from the prim the joint targets, which can be a mesh inside the body.
    local_pos0: np.ndarray  # m
    local_rot0: np.ndarray  # 3x3
    local_pos1: np.ndarray
    local_rot1: np.ndarray
    axis: Literal["X", "Y", "Z"] | None = None
    pivot: np.ndarray | None = None  # joint position in the world, file pose, m
    direction: np.ndarray | None = None  # joint axis in the world, file pose, unit vector
    lower: float = -math.inf  # rad or m
    upper: float = math.inf
    rest: float = 0.0  # PhysicsJointStateAPI position, else 0
    max_speed: float = math.inf  # rad/s or m/s
    physx_friction: float = 0.0  # physxJoint:jointFriction, a coefficient that only PhysX reads
    # PhysxJointAxisAPI's friction efforts, which only PhysX reads: N m for a revolute joint, N for a prismatic one
    physx_static_friction_effort: float = 0.0
    physx_dynamic_friction_effort: float = 0.0
    drive: Drive | None = None  # its PhysicsDriveAPI
    mjc_drive: Drive | None = None  # the drive its MjcActuator gives, for an engine that reads one
    mimic: Mimic | None = None
    d6: str | None = None
    prim: str = ""  # the path of the joint's prim in the stage: an engine lists a joint by it, and a person finds it
    # Its name in the file, when other joints have the same one, as in two arms that reference one arm file. `name`
    # then starts with prims above it, such as left/joint1 (docs/spec.md, section 2). "" when `name` is the file's.
    repeated: str = ""

    @property
    def revolute(self) -> bool:
        return self.kind == "revolute"

    @property
    def moves(self) -> bool:
        """True for a revolute or prismatic joint."""
        return self.kind in ("revolute", "prismatic")

    @property
    def limited(self) -> bool:
        return math.isfinite(self.lower) and math.isfinite(self.upper)

    @property
    def drive_kind(self) -> DriveKind | None:
        return self.drive.kind if self.drive else None


@dataclass(frozen=True)
class Link:
    """What a joint prim connects, whether it is switched on or not.

    The reader keeps one for every joint prim, also for those that give no Joint: a disabled one, and a D6 joint
    with every axis locked, which is a weld.
    """

    name: str
    body0: str | None  # body path, or None for the world
    body1: str | None
    enabled: bool  # physics:jointEnabled


@dataclass(frozen=True, eq=False)
class GripperSite:
    """A gripper site: the prim with gripper_maxOpening (NVIDIA SimReady rules GR.001 to GR.004).

    Directions are unit vectors in the world, at the file pose.
    """

    name: str
    body: str | None  # the body the site is on
    centre: np.ndarray  # grasp centre, m
    forward: np.ndarray  # approach direction: from the hand toward the part
    line: np.ndarray  # grip line: along the pads
    closing: np.ndarray  # forward x line: the direction the fingers close in
    opening: float  # gripper_maxOpening, m
    pad: float  # pad size along the grip line, m
    payload: float | None  # gripper_maxPayload, kg


@dataclass(frozen=True, eq=False)
class Wheel:
    """A wheel of a wheeled robot, as SimReady_Metadata.mobile describes it."""

    name: str  # the wheel's joint
    side: str  # "left", "right" or "centre"
    driven: bool  # True when its joint has a velocity drive
    radius: float  # m
    spin: int  # +1 or -1: the sign of the joint speed that rolls the robot forward
    centre: np.ndarray  # m, in the file pose
    max_speed: float | None = None  # rad/s
    # rad/s2: its controller changes its speed at most this fast, so the checks ramp its command (docs/spec.md, 4.2)
    max_acceleration: float | None = None
    # (x, y): the direction in which the speed `spin` rolls the robot. Forward (+X) unless the description gives
    # another: an omni wheel rolls the robot across its axis, whichever way that points.
    roll: tuple[float, float] = (1.0, 0.0)


@dataclass(frozen=True)
class SteeringJoint:
    """A steering joint of an Ackermann robot: revolute about Z, with a wheel below it, ahead of or behind the axle."""

    name: str
    side: str  # "left" or "right"
    x: float  # m, position of the joint
    y: float
    sign: int  # +1 when a positive angle turns the wheel left
    lower: float  # rad
    upper: float  # rad


@dataclass(frozen=True, eq=False)
class WheeledBase:
    """The base of a wheeled robot. The front faces +X, left is +Y, up is +Z (ROS REP-103)."""

    drive: str  # "differential", "skid_steer", "ackermann" or "omni"
    radius: float  # m, mean radius of the driven wheels
    track: float  # m, between the left and the right driven wheels; omni: twice their mean distance from the centre
    # (x, y) of the driven axle's centre, m (omni: of the driven wheels). It turns about it. Ackermann: the axle of the
    # wheels that do not steer, and the turn's centre lies on the line across the robot through it.
    axle_centre: np.ndarray
    wheels: tuple[Wheel, ...]
    steering: tuple[SteeringJoint, ...] = ()
    max_slope: float | None = None  # deg: the maker's rating, the steepest slope it holds and climbs (SLOPE)


@dataclass(frozen=True, eq=False)
class Asset:
    """Everything the checks read from one USD file."""

    file: str
    name: str  # the default prim's name
    variants: Mapping[str, str]  # the variant selections the reader used
    bodies: Mapping[str, Body]  # by path, in file order
    joints: tuple[Joint, ...]
    sites: tuple[GripperSite, ...] = ()
    articulation_roots: tuple[str, ...] = ()  # the prims with PhysicsArticulationRootAPI
    wheeled: WheeledBase | None = None  # from SimReady_Metadata.mobile; None for a robot without wheels
    free_roots: tuple[str, ...] = ()  # D6 joints to the world with every axis free, left out: the base is held
    links: tuple[Link, ...] = ()  # every joint prim but free_roots, disabled ones too: what holds each body
    _by_name: dict[str, Joint] = field(init=False, repr=False)

    def __post_init__(self):
        object.__setattr__(self, "_by_name", {j.name: j for j in self.joints})

    def joint(self, name: str) -> Joint:
        return self._by_name[name]

    def with_mjc_drives(self) -> "Asset":
        """The asset as an engine that reads MjcActuator builds it (Newton).

        A joint without PhysicsDriveAPI takes the drive of its MjcActuator. PhysX reads no
        MjcActuator, so there the joint has no drive.
        """
        joints = tuple(replace(j, drive=j.mjc_drive) if j.drive is None and j.mjc_drive else j for j in self.joints)
        return replace(self, joints=joints)

    @property
    def articulated(self) -> bool:
        return bool(self.articulation_roots)

    @property
    def root_on_body(self) -> str | None:
        """The body that is itself the root of the articulation that has the root body. PhysX then takes the base as
        a free one, also when a fixed joint holds it. None when the root is a joint or a prim above the bodies."""
        if self.root_body in self.articulation_roots:
            return self.root_body
        only = self.articulation_roots[0] if len(self.articulation_roots) == 1 else None
        return only if only in self.bodies else None

    @property
    def world_fixed(self) -> tuple[str, ...]:
        """Fixed joints with one side empty: they hold the asset to the world."""
        return tuple(j.name for j in self.joints if j.kind == "fixed" and (j.body0 is None) != (j.body1 is None))

    @property
    def held(self) -> bool:
        """Not fixed to the world, not a wheeled robot, and with a position drive: the checks hold its root body
        where the file puts it, as a scene fixes an arm (spec, section 3)."""
        return (
            not self.world_fixed
            and self.wheeled is None
            and any(j.moves and j.drive_kind == "position" for j in self.joints)
        )

    @property
    def root_body(self) -> str:
        """The body the asset hangs from: the body a fixed joint holds to the world, else the one jointed body
        that no joint carries (a joint carries body1).

        A file may write its joints the other way, from the outer links in: each of Isaac Sim's Leatherback
        joints has the part nearer the chassis as body1, so its four wheels and four shock ends are carried
        by nothing. When the joints leave other than one such body, the root is the body with the most
        joints, as a chassis is; the first of them on a tie. An asset whose bodies have no joints between
        them hangs from its first body.
        """
        fixed = [j.body0 or j.body1 for j in self.joints if j.name in self.world_fixed]
        if fixed:
            return fixed[0]
        linked = [j for j in self.joints if j.body0 and j.body1]
        carried = {j.body1 for j in linked}
        jointed = [path for path in self.bodies if any(path in (j.body0, j.body1) for j in linked)]
        tops = [path for path in jointed if path not in carried]
        if len(tops) == 1:
            return tops[0]
        if jointed:
            return max(jointed, key=lambda path: sum(path in (j.body0, j.body1) for j in linked))
        return next(iter(self.bodies))

    def carried(self, body: str) -> list[str]:
        """The bodies that `body` carries through joints (body0 to body1), itself first."""
        below: dict[str | None, list[str | None]] = {}
        for j in self.joints:
            below.setdefault(j.body0, []).append(j.body1)
        found, todo = [], [body]
        while todo:
            b = todo.pop()
            if b is None or b in found:
                continue
            found.append(b)
            todo += below.get(b, [])
        return found
