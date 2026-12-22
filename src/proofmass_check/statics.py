# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""What gravity asks of a joint's drive in the worst pose of the asset, and what the drive has to move.

It is computed from the bodies, the joints and their limits, with no engine, so it is the same in every engine.
Poses come in batches: q is (n, joints), in the order of Tree.joints.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from proofmass_check.model import Asset, Joint
from proofmass_check.rules import GRAVITY, TORQUE_GRID, TORQUE_WIDTHS

AXES = {"X": 0, "Y": 1, "Z": 2}  # columns of a rotation


@dataclass(frozen=True, eq=False)
class PointMass:
    """A load on a body, such as what a gripper holds, at a point in the body's frame."""

    body: str
    mass: float  # kg
    point: np.ndarray  # m


@dataclass(frozen=True, eq=False)
class Step:
    """A moving joint, from the part nearer the root to the part it carries."""

    joint: Joint
    parent: int
    child: int
    sign: int  # +1 when it carries the joint's body1
    before: np.ndarray  # 4x4: the joint's frame in the parent
    after: np.ndarray  # 4x4: the child in the joint's frame


class Tree:
    """The asset as parts that driven joints move, from the root body, which stays where the file puts it.

    Bodies that do not move against each other are one part: a joint without a position drive stays at rest. A joint
    that closes a loop is not in the tree. The joints of its loop, a ball joint and the axes of a D6 joint keep the
    pose they have in the file, and no load is computed for them: joints has only those that move.
    """

    def __init__(self, asset: Asset, driven: Sequence[Joint], loads: Sequence[PointMass] = ()):
        names = {j.name for j in driven}
        links = [j for j in asset.joints if j.body0 and j.body1]
        up, order, kept = _spanning_tree(links, asset.root_body)
        self.root = asset.bodies[asset.root_body].pose
        self.steps: list[Step] = []
        at = {asset.root_body: (0, np.eye(4))}  # each body: its part, and its place in the frame of the part
        for path in order[1:]:
            parent, joint = up[path]
            part, place = at[parent]
            if joint.name in kept:
                at[path] = part, place @ np.linalg.inv(asset.bodies[parent].pose) @ asset.bodies[path].pose
                continue
            side0, side1 = _frame(joint.local_pos0, joint.local_rot0), _frame(joint.local_pos1, joint.local_rot1)
            forward = joint.body1 == path
            before, after = (side0, np.linalg.inv(side1)) if forward else (side1, np.linalg.inv(side0))
            sign = 1 if forward else -1
            if joint.moves and (joint.name in names or (joint.mimic and joint.mimic.leader in names)):
                self.steps.append(Step(joint, part, len(self.steps) + 1, sign, place @ before, after))
                at[path] = len(self.steps), np.eye(4)
            else:
                turned = _motions(np.array([sign * joint.rest]), joint)[0] if joint.moves else np.eye(4)
                at[path] = part, place @ before @ turned @ after
        self.mass, self.com, self.inertia = _parts(asset, at, loads, len(self.steps) + 1)
        self.joints = [s.joint for s in self.steps]
        self.column = {j.name: i for i, j in enumerate(self.joints)}
        self.rest = np.array([j.rest for j in self.joints])
        self.revolute = np.array([j.revolute for j in self.joints], bool)
        # (joints, parts): the parts each joint carries. A joint's own part comes after its parent's.
        self.below = np.eye(len(self.steps) + 1, dtype=bool)[1:]
        for s in reversed(self.steps):
            if s.parent:
                self.below[s.parent - 1] |= self.below[s.child - 1]
        # (joints, joints): a leader's drive also moves its followers, each with its ratio. related: the joints that
        # change what a joint carries, which are those above it, those below it, and the leaders of such followers.
        self.follows = [
            (self.column[j.name], self.column[j.mimic.leader], j.mimic.ratio)
            for j in self.joints
            if j.mimic and j.mimic.leader in self.column
        ]
        self.gear = np.eye(len(self.steps))
        self.related = self.below[:, 1:] | self.below[:, 1:].T
        for follower, leader, ratio in self.follows:
            self.gear[leader, follower] = ratio
            self.related[leader] |= self.related[follower]
            self.related[:, leader] |= self.related[:, follower]

    def place(self, q: np.ndarray):
        """In each pose of q: the rotation and the centre of mass of each part, and the point and axis of each joint."""
        q = q.copy()
        for follower, leader, ratio in self.follows:
            q[:, follower] = ratio * q[:, leader]
        frames = np.empty((len(q), len(self.steps) + 1, 4, 4))
        frames[:, 0] = self.root
        point, axis = np.empty((len(q), len(self.steps), 3)), np.empty((len(q), len(self.steps), 3))
        for i, s in enumerate(self.steps):
            frame = frames[:, s.parent] @ s.before
            point[:, i], axis[:, i] = frame[:, :3, 3], s.sign * frame[:, :3, AXES[s.joint.axis]]
            frames[:, s.child] = frame @ _motions(s.sign * q[:, i], s.joint) @ s.after
        rotation = frames[..., :3, :3]
        return rotation, np.einsum("npij,pj->npi", rotation, self.com) + frames[..., :3, 3], point, axis

    def gravity(self, q: np.ndarray) -> np.ndarray:
        """(n, joints): the torque (N m) or force (N) each joint's drive needs to hold the pose."""
        _, com, point, axis = self.place(q)
        mass = self.below @ self.mass
        moment = np.einsum("jp,npi->nji", self.below * self.mass, com) - mass[:, None] * point
        # The drive works against gravity, (0, 0, -g): axis . (moment x g z), or axis . (mass g z) when it slides
        turning = axis[..., 0] * moment[..., 1] - axis[..., 1] * moment[..., 0]
        return GRAVITY * np.where(self.revolute, turning, axis[..., 2] * mass) @ self.gear.T

    def moved(self, q: np.ndarray) -> np.ndarray:
        """(n, joints): the inertia (kg m2) or the mass (kg) that each joint's drive moves while the others hold."""
        rotation, com, point, axis = self.place(q)
        # (n, joints, parts, 3): how fast each part turns, and its centre of mass moves, at a joint speed of 1
        along = axis[:, :, None] * self.below[..., None]
        revolute = self.revolute[:, None, None]
        turning = np.einsum("kj,njpi->nkpi", self.gear, along * revolute)
        sliding = np.where(revolute, np.cross(along, com[:, None] - point[:, :, None]), along)
        sliding = np.einsum("kj,njpi->nkpi", self.gear, sliding)
        inertia = rotation @ self.inertia @ np.swapaxes(rotation, -1, -2)
        spin = np.einsum("njpi,npik->njpk", turning, inertia)
        return np.einsum("p,njpi,njpi->nj", self.mass, sliding, sliding) + np.sum(spin * turning, axis=(2, 3))


def _spanning_tree(links: Sequence[Joint], root: str) -> tuple[dict[str, tuple[str, Joint]], list[str], set[str]]:
    """The parent and the joint of each body that joints hold to the root; these bodies, each after its parent; and
    the names of the joints that keep the pose they have in the file."""
    up: dict[str, tuple[str, Joint]] = {}
    order, closing, used = [root], [], set()
    for parent in order:  # order grows on the way
        for joint in links:
            if joint.name in used or parent not in (joint.body0, joint.body1):
                continue
            used.add(joint.name)
            child = joint.body1 if parent == joint.body0 else joint.body0
            if child == root or child in up:
                closing.append(joint)
            else:
                up[child] = (parent, joint)
                order.append(child)
    kept = {j.name for j in links if j.d6 or not (j.moves or j.kind == "fixed")}
    for joint in closing:
        if not joint.d6:  # the axes of a D6 joint join the same two bodies, which is no loop
            kept |= {up[body][1].name for body in _above(joint.body0, up) ^ _above(joint.body1, up)}
    return up, order, kept


def _above(body: str, up: dict[str, tuple[str, Joint]]) -> set[str]:
    """The body and every body between it and the root, without the root."""
    found = set()
    while body in up:
        found.add(body)
        body = up[body][0]
    return found


def _parts(asset: Asset, at: dict[str, tuple[int, np.ndarray]], loads: Sequence[PointMass], count: int):
    """The mass of each part, its centre of mass and its inertia about it, in the frame of the part. A body whose USD
    gives no inertia counts as a point."""
    points = [[] for _ in range(count)]  # of each part: mass, centre, inertia
    for path, (part, place) in at.items():
        body = asset.bodies[path]
        axes = place[:3, :3] @ body.principal_axes
        inertia = np.zeros((3, 3)) if body.inertia is None else (axes * body.inertia) @ axes.T
        points[part].append((body.mass or 0.0, place @ [*body.com, 1.0], inertia))
    for load in loads:
        if load.body in at:
            part, place = at[load.body]
            points[part].append((load.mass, place @ [*load.point, 1.0], np.zeros((3, 3))))
    mass, com, inertia = np.zeros(count), np.zeros((count, 3)), np.zeros((count, 3, 3))
    for part, found in enumerate(points):
        mass[part] = sum(m for m, _, _ in found)
        if mass[part] > 0:
            com[part] = sum(m * c[:3] for m, c, _ in found) / mass[part]
        for m, c, own in found:
            r = c[:3] - com[part]
            inertia[part] += own + m * (r @ r * np.eye(3) - np.outer(r, r))
    return mass, com, inertia


def _frame(position: np.ndarray, rotation: np.ndarray) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = rotation, position
    return m


def _motions(q: np.ndarray, joint: Joint) -> np.ndarray:
    """(n, 4, 4): the joint's motion in its own frame, for each position in q."""
    m = np.tile(np.eye(4), (len(q), 1, 1))
    axis = AXES[joint.axis]
    if not joint.revolute:
        m[:, axis, 3] = q
        return m
    i, k = (axis + 1) % 3, (axis + 2) % 3
    m[:, i, i] = m[:, k, k] = np.cos(q)
    m[:, k, i] = np.sin(q)
    m[:, i, k] = -m[:, k, i]
    return m


def worst(
    tree: Tree, measure: Callable, joint: int, ranges: np.ndarray, starts: np.ndarray
) -> tuple[float, np.ndarray]:
    """The largest |measure| of a joint over the poses in ranges, and that pose.

    From each start, each joint that matters goes in turn to the best of TORQUE_GRID places around where it is, once
    for each of TORQUE_WIDTHS, a fraction of its range to each side.
    """
    q = starts.copy()
    span = ranges[:, 1] - ranges[:, 0]
    offsets = np.linspace(-1.0, 1.0, TORQUE_GRID)  # an odd number, so staying is one of them
    for width in TORQUE_WIDTHS:
        for i in np.flatnonzero(tree.related[joint] & (span > 0)):
            places = np.clip(q[:, i, None] + offsets * width * span[i], *ranges[i])
            batch = np.repeat(q, TORQUE_GRID, axis=0)
            batch[:, i] = places.ravel()
            value = np.abs(measure(batch)[:, joint]).reshape(places.shape)
            q[:, i] = places[np.arange(len(q)), np.argmax(value, axis=1)]
    value = np.abs(measure(q)[:, joint])
    best = int(np.argmax(value))
    return float(value[best]), q[best]
