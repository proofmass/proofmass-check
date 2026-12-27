# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""Read the physics of an asset from its USD into the classes of model.py.

The reader must work on packages from any maker. So:

- It selects variants in the stage's session layer. The file on disk does not change.
- A body's colliders stop where a body nested in it starts.
- A joint that targets a prim inside a body, such as a mesh, means that body.
- Polygons are split into triangles. A box collider (UsdGeom.Cube) becomes its 8 corners, and a cone its apex and
  CONE_SIDES points of its rim.
- A file in units other than metres, kilograms and Z up is refused, not converted: the engines get the file as it is.
- A mass the USD leaves to the engine reads as None.
- A generic (D6) joint becomes one Joint per free axis, as in PhysX. One to the world with every axis
  free (Isaac Sim's articulation root) is left out, and its path kept in Asset.free_roots: the checks
  hold the base instead, as PhysX does with it.
- Joints with the same name get names of their own, such as left/joint1 and right/joint1.
- A disabled joint gives no Joint. Asset.links keeps it, with every other joint prim, for the note on loose bodies.
- The drive an MjcActuator gives a joint is kept apart from its PhysicsDriveAPI: only Newton reads it.

Import this module only after the engine has started. In Isaac Sim, pxr cannot be imported before.
"""

import itertools
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from pxr import Ar, Gf, Tf, Usd, UsdGeom, UsdPhysics, UsdShade, UsdUtils
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import ConvexHull, QhullError

from proofmass_check import rules, usd_names
from proofmass_check.geometry import quat_to_matrix
from proofmass_check.model import (
    Asset,
    Body,
    Capsule,
    Cylinder,
    Drive,
    GripperSite,
    Hull,
    Joint,
    Link,
    Mimic,
    Sphere,
    SteeringJoint,
    Wheel,
    WheeledBase,
)
from proofmass_check.rules import PAD_WIDTH

AXES = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
D6_AXES = ("transX", "transY", "transZ", "rotX", "rotY", "rotZ")
JOINT_KINDS = {"PhysicsRevoluteJoint": "revolute", "PhysicsPrismaticJoint": "prismatic", "PhysicsFixedJoint": "fixed"}

CUBE_CORNERS = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
CUBE_TRIANGLES = np.array(
    [[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
     [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]]
)  # fmt: skip


CONE_SIDES = 64  # the rim of a cone collider: these points sit at most 0.12 % of its radius inside the circle


class AssetError(ValueError):
    """The file cannot be read as an asset: no default prim, a variant that does not exist, or units that the checks
    do not use."""


def choose_variants(file: str | Path, engine_sets: Iterable[str], requested: Iterable[str]) -> dict[str, str]:
    """The variant selections for a run.

    The engine's own variant set comes first: the first set in engine_sets that the default prim
    has with an "Enabled" variant. Then each "SET=VALUE" in requested, which must exist.
    """
    stage = _open_stage(file)
    sets = stage.GetDefaultPrim().GetVariantSets()
    chosen = next(
        (
            {name: "Enabled"}
            for name in engine_sets
            if sets.HasVariantSet(name) and "Enabled" in sets.GetVariantSet(name).GetVariantNames()
        ),
        {},
    )
    for item in requested:
        name, _, value = item.partition("=")
        if not sets.HasVariantSet(name) or value not in sets.GetVariantSet(name).GetVariantNames():
            have = {n: sets.GetVariantSet(n).GetVariantNames() for n in sets.GetNames()}
            raise AssetError(f"no variant {item!r} in {Path(file).name}; its variant sets: {have}")
        chosen[name] = value
    return chosen


def read_asset(file: str | Path, variants: Mapping[str, str] | None = None) -> Asset:
    """Read bodies, joints and gripper sites of the asset in file, with variants selected."""
    variants = dict(variants or {})
    stage = _open_stage(file)
    _check_units(stage, file)
    default_prim = stage.GetDefaultPrim()
    with Usd.EditContext(stage, stage.GetSessionLayer()):
        for name, value in variants.items():
            default_prim.GetVariantSet(name).SetVariantSelection(value)
    cache = UsdGeom.XformCache()
    prims = list(Usd.PrimRange(default_prim, Usd.TraverseInstanceProxies()))
    bodies = {}
    for prim in prims:
        if prim.HasAPI(UsdPhysics.RigidBodyAPI):
            body = _read_body(prim, cache)
            bodies[body.path] = body
    if not bodies:
        raise AssetError(f"{Path(file).name} has no rigid body (PhysicsRigidBodyAPI) with these variants: {variants}")
    actuators = _read_actuators(prims)
    joints, free_roots, links = [], [], []
    for prim in prims:
        if prim.IsA(UsdPhysics.Joint):
            if _holds_nothing(prim, stage, cache, bodies):
                free_roots.append(str(prim.GetPath()))
            else:
                joints += _read_joint(prim, stage, cache, bodies, actuators.get(prim.GetPath()))
                side0, side1 = _sides(prim, stage, cache, bodies)
                enabled = UsdPhysics.Joint(prim).GetJointEnabledAttr().Get() is not False
                links.append(Link(prim.GetName(), side0.body, side1.body, enabled))
    joints = _own_names(joints)
    wheeled = _read_wheeled(stage.GetRootLayer())
    if wheeled:
        _one_joint_each([*wheeled.wheels, *wheeled.steering], joints)
    return Asset(
        file=str(file),
        name=default_prim.GetName(),
        variants=variants,
        bodies=bodies,
        joints=joints,
        sites=tuple(_read_site(prim, cache) for prim in prims if _has_value(prim, usd_names.GRIPPER_MAX_OPENING)),
        articulation_roots=tuple(str(p.GetPath()) for p in prims if p.HasAPI(UsdPhysics.ArticulationRootAPI)),
        wheeled=wheeled,
        free_roots=tuple(free_roots),
        links=tuple(links),
    )


def variant_sets(file: str | Path) -> dict[str, list[str]]:
    """The variant sets of the default prim, each with its variants."""
    stage = _open_stage(file)  # keep the stage: its prims become invalid when it is freed
    sets = stage.GetDefaultPrim().GetVariantSets()
    return {name: list(sets.GetVariantSet(name).GetVariantNames()) for name in sets.GetNames()}


def prims(file: str | Path, variants: Mapping[str, str], longest: int = 160) -> list[dict]:
    """Every prim of the stage, with variants selected, parents before children: its path, type, applied schemas,
    and authored attributes and relationships as text. For a person who looks at how the asset is written, as
    usdview shows it, and for a value the reader does not use, such as physxJoint:jointFriction, or a drive
    instance an engine does not read. A long value is cut to `longest` characters.

    A prim with PhysicsCollisionAPI also gets `collider`: the body it belongs to (None for a collider on no
    body), the approximation of a mesh, and the physics material bound to it with the purpose "physics" (or
    for all purposes), as the engines find it, with its friction and restitution. No material is None: the
    checks then give the collider rules.DEFAULT_FRICTION (docs/spec.md, section 1).
    """
    stage = _variant_stage(file, variants)
    found = []
    for prim in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies()):
        entry = {"path": str(prim.GetPath()), "type": str(prim.GetTypeName()), **_authored(prim, longest)}
        if prim.HasAPI(UsdPhysics.CollisionAPI):
            entry["collider"] = _collider(prim)
        found.append(entry)
    return found


def _variant_stage(file: str | Path, variants: Mapping[str, str]) -> Usd.Stage:
    """The stage with variants selected in its session layer: the file on disk does not change."""
    stage = _open_stage(file)
    with Usd.EditContext(stage, stage.GetSessionLayer()):
        for name, value in variants.items():
            stage.GetDefaultPrim().GetVariantSet(name).SetVariantSelection(value)
    return stage


ARRAY_SHOWN = 4  # the first items of a long array that its text shows: str() of a mesh's points takes long


def _authored(prim: Usd.Prim, longest: int) -> dict:
    """A prim's applied schemas, and its authored attributes and relationships as text."""
    attributes = {}
    for attr in prim.GetAuthoredAttributes():
        value = attr.Get()
        if type(value).__module__ == "pxr.Vt" and len(value) > ARRAY_SHOWN:  # a Vt array such as a mesh's points
            count = f", …] ({len(value)} values)"  # kept whole when the first items are cut
            text = str(value[:ARRAY_SHOWN])[:-1][: longest - len(count)] + count
        else:
            text = str(value)
        attributes[attr.GetName()] = text if len(text) <= longest else text[: longest - 1] + "…"
    relationships = {rel.GetName(): [str(t) for t in rel.GetTargets()] for rel in prim.GetAuthoredRelationships()}
    return {"schemas": list(prim.GetAppliedSchemas()), "attributes": attributes, "relationships": relationships}


def _collider(prim: Usd.Prim) -> dict:
    """A collider's body, approximation and physics material, for prims()."""
    body = _body_of(prim)
    approximation = None
    if prim.IsA(UsdGeom.Mesh):
        approximation = str(UsdPhysics.MeshCollisionAPI(prim).GetApproximationAttr().Get())  # "none" when unset
    material, _ = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial("physics")  # else the all-purpose binding
    found = None
    if material and material.GetPrim().HasAPI(UsdPhysics.MaterialAPI):
        api = UsdPhysics.MaterialAPI(material.GetPrim())
        found = {
            "path": str(material.GetPath()),
            "static_friction": api.GetStaticFrictionAttr().Get(),  # the schema's 0.0 when unset, as PhysX reads it
            "dynamic_friction": api.GetDynamicFrictionAttr().Get(),
            "restitution": api.GetRestitutionAttr().Get(),
        }
    return {"body": str(body.GetPath()) if body else None, "approximation": approximation, "material": found}


def layer_files(file: str | Path) -> list[Path]:
    """The files of the asset's layers: the root file, and every sublayer, reference and payload under it.

    UsdUtils.ComputeAllDependencies finds them in every variant, not only in the variants a run
    selects. A layer in a USDZ package gives the package's file. Other files that a layer names,
    such as textures and materials, are not layers: no check reads them. A texture or material
    that does not resolve, as `@OmniPBR.mdl@` in usd-core, gives a warning, which is dropped.
    """
    quiet = UsdUtils.CoalescingDiagnosticDelegate()  # holds the warnings while it exists
    try:
        layers, _, _ = UsdUtils.ComputeAllDependencies(str(file))
    except Tf.ErrorException as e:  # a layer that does not parse
        raise AssetError(f"cannot read the layers of {file}") from e
    finally:
        del quiet
    if not layers:
        raise AssetError(f"cannot open {file}")
    paths = (layer.realPath for layer in layers)
    paths = (Ar.SplitPackageRelativePathOuter(p)[0] if Ar.IsPackageRelativePath(p) else p for p in paths)
    return list(dict.fromkeys(Path(p) for p in paths))


def _open_stage(file: str | Path) -> Usd.Stage:
    stage = Usd.Stage.Open(str(file))
    if not stage:
        raise AssetError(f"cannot open {file}")
    if not stage.GetDefaultPrim():
        raise AssetError(f"{Path(file).name} has no default prim")
    return stage


def _check_units(stage: Usd.Stage, file: str | Path) -> None:
    """AssetError unless the file is in metres and kilograms, with Z up.

    Newton builds a 10 cm box of a file in centimetres as a box of 10 m, which passes the checks, and turns an asset
    with Y up. A value that the file does not give is USD's default: 0.01 m, 1 kg and Y up.
    """
    found = {
        "metersPerUnit": f"{UsdGeom.GetStageMetersPerUnit(stage):g}",
        "kilogramsPerUnit": f"{UsdPhysics.GetStageKilogramsPerUnit(stage):g}",
        "upAxis": str(UsdGeom.GetStageUpAxis(stage)),
    }
    needed = {"metersPerUnit": "1", "kilogramsPerUnit": "1", "upAxis": "Z"}
    wrong = []
    for name, value in found.items():
        if value != needed[name]:
            default = "" if stage.HasAuthoredMetadata(name) else " (not given: the default of USD)"
            wrong.append(f"{name} is {value}{default}, not {needed[name]}")
    if wrong:
        raise AssetError(
            f"{Path(file).name}: {'; '.join(wrong)}. The checks do not convert units, so they would test an asset of "
            "another size, mass or pose. Export it in metres and kilograms with Z up (docs/spec.md, section 2)"
        )


def _matrix(m: Gf.Matrix4d) -> np.ndarray:
    """A Gf matrix as a numpy transform for column vectors. Gf uses row vectors."""
    return np.array(m).T


def _points(m: Gf.Matrix4d, points) -> np.ndarray:
    """Points moved by a Gf matrix."""
    rows = np.array(m)
    return np.asarray(points, float) @ rows[:3, :3] + rows[3, :3]


def _has_value(prim: Usd.Prim, name: str) -> bool:
    attr = prim.GetAttribute(name)
    return bool(attr) and attr.HasAuthoredValue()


def _value(prim: Usd.Prim, name: str, default=None):
    return prim.GetAttribute(name).Get() if _has_value(prim, name) else default


def _body_of(prim: Usd.Prim) -> Usd.Prim | None:
    """The rigid body a prim belongs to: the prim itself or its nearest ancestor with RigidBodyAPI."""
    while prim and not prim.IsPseudoRoot():
        if prim.HasAPI(UsdPhysics.RigidBodyAPI):
            return prim
        prim = prim.GetParent()
    return None


def _read_body(prim: Usd.Prim, cache: UsdGeom.XformCache) -> Body:
    world = cache.GetLocalToWorldTransform(prim)
    pose = world.RemoveScaleShear()
    to_body = pose.GetInverse()
    mass, com, inertia, axes = None, None, None, np.eye(3)
    if prim.HasAPI(UsdPhysics.MassAPI):
        api = UsdPhysics.MassAPI(prim)
        mass = api.GetMassAttr().Get() or None  # 0 means "let the engine compute it"
        given = api.GetCenterOfMassAttr().Get()
        if given is not None and all(map(math.isfinite, given)):  # unset reads as -inf
            com = _points(world * to_body, [given])[0]
        diagonal = api.GetDiagonalInertiaAttr().Get()
        if diagonal is not None and any(v > 0 for v in diagonal):  # (0, 0, 0) means "let the engine compute it"
            inertia = np.array(diagonal, float)
            turned = api.GetPrincipalAxesAttr().Get()
            if turned is not None and turned.GetLength() > 0:  # (0, 0, 0, 0) means "not given"
                q = turned.GetNormalized()
                axes = quat_to_matrix((q.GetReal(), *q.GetImaginary()))
    return Body(
        path=str(prim.GetPath()),
        name=prim.GetName(),
        pose=_matrix(pose),
        world=_matrix(world),
        mass=mass,
        com=np.zeros(3) if com is None else com,
        com_given=com is not None,
        inertia=inertia,
        principal_axes=axes,
        kinematic=bool(UsdPhysics.RigidBodyAPI(prim).GetKinematicEnabledAttr().Get()),
        **_read_colliders(prim, cache, to_body),
    )


def _read_colliders(body: Usd.Prim, cache: UsdGeom.XformCache, to_body: Gf.Matrix4d) -> dict:
    """The colliders under a body prim, in the body's frame, and their solid volume as the USD writes them (None when
    one has none), as the arguments of Body. They stop at a body nested in it. A collider that is switched off
    touches nothing, so it is left out. One of another type goes to unread_colliders, for a note (plan.py)."""
    shapes, unread, volumes = [], [], []
    below = iter(Usd.PrimRange(body, Usd.TraverseInstanceProxies()))
    for prim in below:
        if prim != body and prim.HasAPI(UsdPhysics.RigidBodyAPI):
            below.PruneChildren()
            continue
        if not prim.HasAPI(UsdPhysics.CollisionAPI):
            continue
        if UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get() is False:
            continue
        shape, volume = _read_shape(prim, cache.GetLocalToWorldTransform(prim) * to_body)
        if shape is None:
            unread.append(f"{prim.GetName()} ({prim.GetTypeName() or 'no type'})")
        else:
            shapes.append(shape)
            volumes.append(volume)
    return {
        "hulls": tuple(s for s in shapes if isinstance(s, Hull)),
        "cylinders": tuple(s for s in shapes if isinstance(s, Cylinder)),
        "spheres": tuple(s for s in shapes if isinstance(s, Sphere)),
        "capsules": tuple(s for s in shapes if isinstance(s, Capsule)),
        "unread_colliders": tuple(unread),
        "volume": sum(volumes) if volumes and None not in volumes else None,
    }


def _read_shape(prim: Usd.Prim, rel: Gf.Matrix4d) -> tuple[Hull | Cylinder | Sphere | Capsule | None, float | None]:
    """A collider in its body's frame, and its volume as the USD writes it (None for a mesh that is not closed). No
    shape for a prim that is none of the shapes below. rel moves the prim's points to the body's frame."""
    stretch = abs(rel.GetDeterminant3())  # a shape's volume grows with the product of its scales
    if prim.IsA(UsdGeom.Mesh):
        mesh = UsdGeom.Mesh(prim)  # the mesh as written, not its approximation: the volume a CAD tool weighs
        volume = _closed_volume(_points(rel, mesh.GetPointsAttr().Get()), _triangles(mesh))
        return _mesh_collider(prim, rel), volume
    if prim.IsA(UsdGeom.Cube):
        size = UsdGeom.Cube(prim).GetSizeAttr().Get()
        return Hull(prim.GetName(), _points(rel, size / 2 * CUBE_CORNERS), CUBE_TRIANGLES), size**3 * stretch
    if prim.IsA(UsdGeom.Sphere):
        # A sphere scaled more along one axis is an ellipsoid: the largest scale gives a sphere that holds it.
        scale = max(np.linalg.norm(rel.TransformDir(Gf.Vec3d(*axis))) for axis in np.eye(3))
        r = UsdGeom.Sphere(prim).GetRadiusAttr().Get()
        sphere = Sphere(prim.GetName(), _points(rel, [(0.0, 0.0, 0.0)])[0], float(r * scale))
        return sphere, 4 / 3 * math.pi * r**3 * stretch
    schema = next((c for c in (UsdGeom.Cylinder, UsdGeom.Capsule, UsdGeom.Cone) if prim.IsA(c)), None)
    if schema is None:
        return None, None
    r, h = schema(prim).GetRadiusAttr().Get(), schema(prim).GetHeightAttr().Get()
    around = _cylinder(schema(prim), rel)
    if schema is UsdGeom.Cylinder:
        return around, math.pi * r**2 * h * stretch
    if schema is UsdGeom.Cone:
        return _cone_hull(around), math.pi * r**2 * h / 3 * stretch
    ends = [Sphere(around.name, around.centre + s * around.height / 2 * around.axis, around.radius) for s in (-1, 1)]
    return Capsule(around, tuple(ends)), math.pi * r**2 * (h + 4 / 3 * r) * stretch  # h is without the round ends


def _cylinder(shape: UsdGeom.Cylinder | UsdGeom.Capsule | UsdGeom.Cone, rel: Gf.Matrix4d) -> Cylinder:
    """The cylinder with the radius, height and axis of a round shape, in the body's frame, with the shape's scale.

    The height takes the scale along the axis, and the radius the larger of the two scales across it, as OpenUSD's
    physics parser gives them to the engines.
    """
    token = shape.GetAxisAttr().Get()
    along = np.array(rel.TransformDir(Gf.Vec3d(*AXES[token])))
    across = max(np.linalg.norm(rel.TransformDir(Gf.Vec3d(*AXES[t]))) for t in AXES if t != token)
    length = np.linalg.norm(along)
    return Cylinder(
        name=shape.GetPrim().GetName(),
        centre=_points(rel, [(0.0, 0.0, 0.0)])[0],
        axis=along / length,
        radius=float(shape.GetRadiusAttr().Get() * across),
        height=float(shape.GetHeightAttr().Get() * length),
    )


def _cone_hull(around: Cylinder) -> Hull:
    """A cone as a hull: its apex, at the end of the axis, and CONE_SIDES points on the rim of its base. around is
    the cylinder with its radius, height and axis."""
    first = np.cross(around.axis, np.eye(3)[np.argmin(np.abs(around.axis))])
    first /= np.linalg.norm(first)
    angles = np.linspace(0.0, 2 * math.pi, CONE_SIDES, endpoint=False)
    rim = np.outer(np.cos(angles), first) + np.outer(np.sin(angles), np.cross(around.axis, first))
    half = around.height / 2 * around.axis
    points = np.vstack([around.centre + half, around.centre - half + around.radius * rim])
    k = np.arange(CONE_SIDES)
    here, following = k + 1, (k + 1) % CONE_SIDES + 1
    side = np.stack([np.zeros_like(k), here, following], axis=1)
    base = np.stack([np.ones_like(k), following, here], axis=1)[1:-1]  # fanned from the first rim point
    return Hull(around.name, points, np.vstack([side, base]))


def _closed_volume(points: np.ndarray, triangles: np.ndarray) -> float | None:
    """The volume a mesh encloses, or None when it has holes or encloses nothing.

    The points that sit at the same place are joined first: a file can write each triangle with its own corners,
    as an STL does. Where the mesh is closed and its triangles turn one way, each edge is walked once in each
    direction. The edges walked more often one way than the other are the rims of its holes. Each hole is a
    connected set of them, and its area vector is half the sum of p x q over its edges p -> q. A CAD tool can
    leave a seam where one edge meets two shorter ones along the same line (a T-junction): a hole of no area.
    The mesh counts as closed when its holes' areas add up to at most HOLE_AREA_MAX of its own area. A triangle
    that turns the other way from its neighbours counts as a hole of twice its area. The volume is the sum of
    the signed volumes of the tetrahedra from the origin to each triangle.
    """
    if len(triangles) == 0:
        return None
    _, same = np.unique(np.round(points, 9), axis=0, return_inverse=True)
    same = same.ravel()
    place = np.zeros((same.max() + 1, 3))
    place[same] = points
    corners = same[triangles]
    flat = (corners[:, 0] == corners[:, 1]) | (corners[:, 1] == corners[:, 2]) | (corners[:, 0] == corners[:, 2])
    corners = corners[~flat]  # a triangle with two corners at one place has no area and no edge
    if len(corners) == 0:
        return None
    tail, head = corners.ravel(), np.roll(corners, -1, axis=1).ravel()
    edges, which = np.unique(np.sort(np.stack([tail, head], axis=1), axis=1), axis=0, return_inverse=True)
    walks = np.bincount(which.ravel(), weights=np.where(tail < head, 1, -1), minlength=len(edges))
    a, b, c = (place[corners[:, i]] for i in range(3))
    area = float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()) / 2
    rims, walks = edges[walks != 0], walks[walks != 0]
    if len(rims):
        graph = coo_matrix((np.ones(len(rims)), (rims[:, 0], rims[:, 1])), shape=(len(place), len(place)))
        _, hole = connected_components(graph, directed=False)
        vectors = np.zeros((len(place), 3))
        np.add.at(vectors, hole[rims[:, 0]], walks[:, None] * np.cross(place[rims[:, 0]], place[rims[:, 1]]) / 2)
        if np.linalg.norm(vectors, axis=1).sum() > rules.HOLE_AREA_MAX * area:
            return None
    volume = abs(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum())) / 6
    return volume if volume > 0 else None


def _mesh_collider(prim: Usd.Prim, rel: Gf.Matrix4d) -> Hull | Sphere:
    """A mesh collider as the engine builds it from its physics:approximation, in the body's frame.

    convexHull gives the hull of its points, boundingSphere a sphere about their mean through the
    farthest point, and boundingCube a box along their principal axes, as Newton builds them. Any
    other approximation (none, convexDecomposition, meshSimplification) keeps the mesh as it is.
    """
    mesh = UsdGeom.Mesh(prim)
    points = _points(rel, mesh.GetPointsAttr().Get())
    approximation = UsdPhysics.MeshCollisionAPI(prim).GetApproximationAttr().Get()
    if approximation == UsdPhysics.Tokens.boundingSphere:
        centre = points.mean(axis=0)
        return Sphere(prim.GetName(), centre, float(np.linalg.norm(points - centre, axis=1).max()))
    if approximation == UsdPhysics.Tokens.boundingCube:
        centre = points.mean(axis=0)
        axes = np.linalg.eigh(np.cov((points - centre).T))[1]  # columns: the principal axes
        local = (points - centre) @ axes
        low, high = local.min(axis=0), local.max(axis=0)
        corners = (low + (high - low) * (CUBE_CORNERS + 1) / 2) @ axes.T + centre
        return Hull(prim.GetName(), corners, CUBE_TRIANGLES)
    if approximation == UsdPhysics.Tokens.convexHull:
        try:
            hull = ConvexHull(points)
        except QhullError:  # a flat mesh has no volume: keep it
            return Hull(prim.GetName(), points, _triangles(mesh))
        kept = np.unique(hull.simplices)
        index = np.full(len(points), -1)
        index[kept] = np.arange(len(kept))
        return Hull(prim.GetName(), points[kept], index[hull.simplices], convex_hull=True)
    return Hull(prim.GetName(), points, _triangles(mesh))


def _triangles(mesh: UsdGeom.Mesh) -> np.ndarray:
    """A mesh's faces as triangles, (n, 3). A polygon is fanned from its first corner."""
    return fan(np.array(mesh.GetFaceVertexIndicesAttr().Get()), np.array(mesh.GetFaceVertexCountsAttr().Get()))


def fan(indices: np.ndarray, counts: np.ndarray) -> np.ndarray:
    """Faces of `counts` corners, written one after another in `indices`, as triangles fanned from each face's
    first corner, face after face. A face of fewer than 3 corners gives none. In numpy, not in a loop: a render
    mesh from CAD can have a million faces of 4 corners."""
    indices, counts = np.asarray(indices, np.int64), np.asarray(counts, np.int64)
    if np.all(counts == 3):
        return indices.reshape(-1, 3)
    starts = np.cumsum(counts) - counts
    made = np.maximum(counts - 2, 0)  # triangles of each face
    first = np.repeat(starts, made)  # each triangle's face's first corner
    step = np.arange(made.sum()) - np.repeat(np.cumsum(made) - made, made) + 1  # 1, 2, ... in each face
    return np.stack([indices[first], indices[first + step], indices[first + step + 1]], axis=1)


@dataclass(frozen=True, eq=False)
class _Side:
    """One side of a joint: the body, and the joint frame in the body's frame and in the world."""

    body: str | None  # None means the world
    position: np.ndarray  # in the body's frame (in the world for an empty side), m
    rotation: np.ndarray  # 3x3
    world_position: np.ndarray
    world_rotation: np.ndarray


@dataclass(frozen=True)
class _Dof:
    """One degree of freedom as the USD gives it, before the conversion to SI units."""

    name: str
    kind: str  # "revolute" or "prismatic"
    axis: str  # "X", "Y" or "Z"
    attribute_axis: str  # how its PhysX attributes name it: "angular", "linear", or a D6 axis such as "rotX"
    lower: float | None  # deg or m
    upper: float | None
    d6: str | None = None


def _read_actuators(prims: Iterable[Usd.Prim]) -> dict:
    """The drive each MjcActuator gives, by the path of the joint it targets.

    Newton turns an actuator into a joint drive when it has the shape of MuJoCo's <position> or
    <velocity> shortcut, and so does the reader. Such an actuator has gain type "fixed", bias type
    "affine", no dynamics and gear 1. With gain kp and bias (b0, b1, b2):

    - position: b0 = 0, b1 = -kp, b2 <= 0. The stiffness is kp, the damping is -b2.
    - velocity: b0 = 0, b1 = 0, b2 = -kp. The damping is kp.

    Any other actuator is a motor that the user commands directly. It is not a drive. MuJoCo's
    values are per radian, as the Drive class is.
    """
    drives = {}
    for prim in prims:
        if prim.GetTypeName() != usd_names.MJC_ACTUATOR:
            continue
        targets = prim.GetRelationship(usd_names.MJC_ACTUATOR_TARGET).GetTargets()
        gear = list(_value(prim, usd_names.MJC_ACTUATOR_GEAR, (1.0,)))
        if (
            len(targets) != 1
            or _value(prim, usd_names.MJC_ACTUATOR_GAIN_TYPE, "fixed") != "fixed"
            or _value(prim, usd_names.MJC_ACTUATOR_BIAS_TYPE, "none") != "affine"
            or _value(prim, usd_names.MJC_ACTUATOR_DYN_TYPE, "none") != "none"
            or not math.isclose(gear[0], 1.0)
            or any(gear[1:])
        ):
            continue
        kp = float([*_value(prim, usd_names.MJC_ACTUATOR_GAIN, ()), 1.0][0])  # MuJoCo's default gain is 1
        b0, b1, b2 = [*_value(prim, usd_names.MJC_ACTUATOR_BIAS, ()), 0.0, 0.0, 0.0][:3]
        if kp <= 0 or not math.isclose(b0, 0.0, abs_tol=1e-9):
            continue
        if math.isclose(b1, -kp) and b2 <= 0:
            stiffness, damping = kp, -float(b2)
        elif math.isclose(b1, 0.0, abs_tol=1e-9) and math.isclose(b2, -kp):
            stiffness, damping = 0.0, kp
        else:
            continue
        low = _value(prim, usd_names.MJC_ACTUATOR_FORCE_MIN)
        high = _value(prim, usd_names.MJC_ACTUATOR_FORCE_MAX)
        limited = low is not None and high is not None and low < high
        drives[targets[0]] = Drive(stiffness, damping, max(abs(low), abs(high)) if limited else None)
    return drives


def _read_joint(prim: Usd.Prim, stage: Usd.Stage, cache: UsdGeom.XformCache, bodies, actuator=None) -> list[Joint]:
    """One Joint, or one per free axis of a D6 joint. A disabled joint gives none.

    actuator: the drive an MjcActuator gives this joint. A joint with one axis keeps it as mjc_drive.
    """
    api = UsdPhysics.Joint(prim)
    if api.GetJointEnabledAttr().Get() is False:
        return []
    side0, side1 = _sides(prim, stage, cache, bodies)
    common = {
        "usd_type": prim.GetTypeName(),
        "body0": side0.body,
        "body1": side1.body,
        "local_pos0": side0.position,
        "local_rot0": side0.rotation,
        "local_pos1": side1.position,
        "local_rot1": side1.rotation,
        "mimic": _mimic(prim),
        "prim": str(prim.GetPath()),
        "physx_friction": float(_value(prim, usd_names.PHYSX_JOINT_FRICTION, 0.0) or 0.0),
    }
    type_name = prim.GetTypeName()
    if type_name in ("PhysicsRevoluteJoint", "PhysicsPrismaticJoint"):
        dofs = [_single_dof(prim)]
    elif type_name == "PhysicsJoint":
        dofs = _d6_dofs(prim)
    else:
        return [Joint(name=prim.GetName(), kind=JOINT_KINDS.get(type_name, "other"), **common)]
    # The joint's position and axis in the world come from body1's side, or from body0's side when
    # body1 is the world.
    frame = side1 if side1.body else side0
    return [_dof_joint(prim, dof, frame, common, actuator if len(dofs) == 1 else None) for dof in dofs]


def _own_names(joints: list[Joint]) -> tuple[Joint, ...]:
    """The joints, each with a name that no other one has, and each mimic with its leader's.

    Prims in different places can have the same name: a robot with two arms that references one arm file twice has two
    joints joint1. Everything after the reader finds a joint by its name, so one would hide the other. Such joints
    get as many of the prims above them in their names as it takes to tell them apart: left/joint1, right/joint1.
    """
    same = defaultdict(list)
    for joint in joints:
        same[joint.name].append(joint)
    taken = set(same)  # a D6 axis can have any name, also one with a slash
    named: dict[Joint, str] = {}
    for own, group in same.items():
        if len(group) == 1:
            named[group[0]] = own
            continue
        above = []
        for joint in group:
            *parents, last = joint.prim.strip("/").split("/")
            above.append(parents if own.split(":")[0] == last else [*parents, last])  # a D6 axis named by itself
        for depth in range(1, max(1, *map(len, above)) + 1):
            names = ["/".join([*prims[-depth:], own]) for prims in above]
            if len(set(names)) == len(names) and not taken.intersection(names):
                break
        else:  # two axes of one D6 joint with one name: a number tells them apart
            for i, name in enumerate(names):
                names[i] = next(n for n in (f"{name}#{k}" for k in itertools.count(1)) if n not in taken)
                taken.add(names[i])
        taken.update(names)
        named.update(zip(group, names, strict=True))
    leaders = {j.prim: named[j] for j in joints if j.name == j.prim.rsplit("/", 1)[-1]}
    return tuple(
        replace(
            j, name=named[j], repeated=j.name if len(same[j.name]) > 1 else "", mimic=_led_by(j.mimic, leaders, taken)
        )
        for j in joints
    )


def _led_by(mimic: Mimic | None, leaders: Mapping[str, str], taken: set[str]) -> Mimic | None:
    """The mimic with its leader's name, for one with its leader's path. A leader that is no Joint, such as a disabled
    joint or a D6 joint with several axes, keeps the name of its prim, or its path when a Joint has that name."""
    if mimic is None:
        return None
    last = mimic.leader.rsplit("/", 1)[-1]
    return replace(mimic, leader=leaders.get(mimic.leader) or (mimic.leader if last in taken else last))


def _holds_nothing(prim: Usd.Prim, stage: Usd.Stage, cache: UsdGeom.XformCache, bodies) -> bool:
    """A D6 joint between a body and the world with all six axes free, no limit and no drive.

    Isaac Sim writes one at the root of an articulation (its articulationType is articulatedRoot).
    PhysX keeps the base in place with it: Franka Panda gives the same results with it as held. Newton
    does not build it.
    """
    if prim.GetTypeName() != "PhysicsJoint" or UsdPhysics.Joint(prim).GetJointEnabledAttr().Get() is False:
        return False
    side0, side1 = _sides(prim, stage, cache, bodies)
    if (side0.body is None) == (side1.body is None):
        return False
    dofs = _d6_dofs(prim)
    return (
        len(dofs) == len(D6_AXES)
        and all(d.lower is None and d.upper is None for d in dofs)
        and not any(prim.HasAPI(UsdPhysics.DriveAPI, axis) for axis in D6_AXES)
    )


def _sides(prim: Usd.Prim, stage: Usd.Stage, cache: UsdGeom.XformCache, bodies) -> tuple[_Side, _Side]:
    api = UsdPhysics.Joint(prim)
    return (
        _side(stage, cache, bodies, api.GetBody0Rel(), api.GetLocalPos0Attr(), api.GetLocalRot0Attr()),
        _side(stage, cache, bodies, api.GetBody1Rel(), api.GetLocalPos1Attr(), api.GetLocalRot1Attr()),
    )


def _side(stage, cache, bodies, rel, pos_attr, rot_attr) -> _Side:
    """The joint frame of one side. The USD gives it relative to the prim the joint targets."""
    targets = rel.GetTargets()
    target = stage.GetPrimAtPath(targets[0]) if targets else None
    body_prim = _body_of(target) if target else None
    body = bodies.get(str(body_prim.GetPath())) if body_prim else None
    target_world = cache.GetLocalToWorldTransform(target) if target else Gf.Matrix4d(1.0)
    rot = rot_attr.Get()
    world_position = _points(target_world, [pos_attr.Get()])[0]
    world_rotation = _matrix(target_world.RemoveScaleShear())[:3, :3] @ quat_to_matrix(
        (rot.GetReal(), *rot.GetImaginary())
    )
    if body is None:
        return _Side(None, world_position, world_rotation, world_position, world_rotation)
    r, t = body.pose[:3, :3], body.pose[:3, 3]
    return _Side(body.path, r.T @ (world_position - t), r.T @ world_rotation, world_position, world_rotation)


def _single_dof(prim: Usd.Prim) -> _Dof:
    revolute = prim.GetTypeName() == "PhysicsRevoluteJoint"
    typed = UsdPhysics.RevoluteJoint(prim) if revolute else UsdPhysics.PrismaticJoint(prim)
    return _Dof(
        name=prim.GetName(),
        kind="revolute" if revolute else "prismatic",
        axis=typed.GetAxisAttr().Get(),
        attribute_axis="angular" if revolute else "linear",
        lower=typed.GetLowerLimitAttr().Get(),
        upper=typed.GetUpperLimitAttr().Get(),
    )


def _d6_dofs(prim: Usd.Prim) -> list[_Dof]:
    """The free axes of a D6 joint.

    An axis without PhysicsLimitAPI is free and has no limits. An axis whose low limit is above its
    high limit is locked, and is left out. Each axis is named as Isaac Sim names it (mjcf:<axis>:name).
    Without that name, it is the joint's name when only one axis is free, else "<joint>:<axis>".
    """
    free = []
    for axis in D6_AXES:
        low = high = None
        if prim.HasAPI(UsdPhysics.LimitAPI, axis):
            limit = UsdPhysics.LimitAPI(prim, axis)
            low, high = limit.GetLowAttr().Get(), limit.GetHighAttr().Get()
            if low is not None and high is not None and low > high:
                continue
        free.append((axis, low, high))
    return [
        _Dof(
            name=_value(prim, usd_names.D6_AXIS_NAME.format(axis=axis))
            or (prim.GetName() if len(free) == 1 else f"{prim.GetName()}:{axis}"),
            kind="revolute" if axis.startswith("rot") else "prismatic",
            axis=axis[-1],
            attribute_axis=axis,
            lower=low,
            upper=high,
            d6=prim.GetName(),
        )
        for axis, low, high in free
    ]


def _dof_joint(prim: Usd.Prim, dof: _Dof, frame: _Side, common: dict, actuator: Drive | None) -> Joint:
    """A revolute or prismatic Joint in SI units."""
    to_si = math.pi / 180 if dof.kind == "revolute" else 1.0  # the USD gives angles in degrees
    drive = None
    if prim.HasAPI(UsdPhysics.DriveAPI, dof.attribute_axis):
        api = UsdPhysics.DriveAPI(prim, dof.attribute_axis)
        drive = Drive(
            stiffness=(api.GetStiffnessAttr().Get() or 0.0) / to_si,  # per degree to per radian
            damping=(api.GetDampingAttr().Get() or 0.0) / to_si,
            max_force=api.GetMaxForceAttr().Get(),
            mode=str(api.GetTypeAttr().Get()),
            target_position=(api.GetTargetPositionAttr().Get() or 0.0) * to_si,  # degrees to radians
            target_velocity=(api.GetTargetVelocityAttr().Get() or 0.0) * to_si,
        )
    direction = frame.world_rotation @ np.array(AXES[dof.axis])
    # PhysxJointAxisAPI's speed limit for this axis takes precedence over PhysxJointAPI's for the joint.
    # NewtonJointAPI's comes last: an asset that Isaac Sim 6.1 imports from URDF has only that one.
    speed_limits = (
        usd_names.PHYSX_AXIS_MAX_JOINT_VELOCITY.format(axis=dof.attribute_axis),
        usd_names.PHYSX_MAX_JOINT_VELOCITY,
        usd_names.NEWTON_VELOCITY_LIMIT,
    )
    max_speed = next((_value(prim, name) for name in speed_limits if _has_value(prim, name)), math.inf)
    rest = _value(prim, usd_names.JOINT_STATE_POSITION.format(dof=dof.attribute_axis), 0.0)

    def effort(name: str) -> float:  # N m or N: an effort has no degrees in it
        return float(_value(prim, name.format(axis=dof.attribute_axis), 0.0) or 0.0)

    return Joint(
        name=dof.name,
        kind=dof.kind,
        axis=dof.axis,
        pivot=frame.world_position,
        direction=direction / np.linalg.norm(direction),
        lower=-math.inf if dof.lower is None else dof.lower * to_si,
        upper=math.inf if dof.upper is None else dof.upper * to_si,
        rest=float(rest) * to_si,
        max_speed=float(max_speed) * to_si,
        physx_static_friction_effort=effort(usd_names.PHYSX_STATIC_FRICTION_EFFORT),
        physx_dynamic_friction_effort=effort(usd_names.PHYSX_DYNAMIC_FRICTION_EFFORT),
        drive=drive,
        mjc_drive=actuator,
        d6=dof.d6,
        **common,
    )


def _mimic(prim: Usd.Prim) -> Mimic | None:
    """The joint this one follows, by its path, from whichever engine's schema the selected variant has. _own_names
    then gives the leader its name."""
    for target, coef, enabled in (
        (usd_names.MJC_MIMIC_TARGET, usd_names.MJC_MIMIC_COEF, None),
        (usd_names.NEWTON_MIMIC_JOINT, usd_names.NEWTON_MIMIC_COEF, usd_names.NEWTON_MIMIC_ENABLED),
    ):
        rel = prim.GetRelationship(target)
        if rel and rel.GetTargets() and not (enabled and _value(prim, enabled) is False):
            return Mimic(leader=str(rel.GetTargets()[0]), ratio=float(_value(prim, coef, 1.0)))
    for prop in prim.GetProperties():
        name = prop.GetName()
        if not (name.startswith(usd_names.PHYSX_MIMIC_PREFIX) and name.endswith(usd_names.PHYSX_MIMIC_REFERENCE)):
            continue
        targets = prim.GetRelationship(name).GetTargets()
        if targets:
            gearing = prim.GetAttribute(name.replace(usd_names.PHYSX_MIMIC_REFERENCE, usd_names.PHYSX_MIMIC_GEARING))
            value = gearing.Get() if gearing and gearing.Get() is not None else 1.0
            return Mimic(leader=str(targets[0]), ratio=-float(value))  # PhysX: follower + gearing x leader = 0
    return None


def _read_site(prim: Usd.Prim, cache: UsdGeom.XformCache) -> GripperSite:
    """A gripper site at the file pose.

    The approach direction is the gripper_forward_axis curve, else the site's Z axis. The grip line
    is the gripper_grip_line curve, else the site's Y axis. The grip line's length is the pad size.
    """
    world = cache.GetLocalToWorldTransform(prim)

    def guide(child_name, default):
        child = prim.GetChild(child_name)
        points = UsdGeom.BasisCurves(child).GetPointsAttr().Get() if child and child.IsA(UsdGeom.BasisCurves) else None
        drawn = points is not None and len(points) > 1
        v = np.array(world.TransformDir(Gf.Vec3d(points[-1] - points[0]) if drawn else Gf.Vec3d(*default)))
        return v / np.linalg.norm(v), (float(np.linalg.norm(v)) if drawn else None)

    forward, _ = guide(usd_names.GRIPPER_FORWARD_AXIS, (0, 0, 1))
    line, pad = guide(usd_names.GRIPPER_GRIP_LINE, (0, 1, 0))
    closing = np.cross(forward, line)
    body = _body_of(prim)
    payload = _value(prim, usd_names.GRIPPER_MAX_PAYLOAD)
    return GripperSite(
        name=prim.GetName(),
        body=str(body.GetPath()) if body else None,
        centre=np.array(world.ExtractTranslation()),
        forward=forward,
        line=line,
        closing=closing / np.linalg.norm(closing),
        opening=float(_value(prim, usd_names.GRIPPER_MAX_OPENING)),
        pad=pad or PAD_WIDTH,
        payload=float(payload) if payload is not None else None,
    )


def _read_wheeled(layer) -> WheeledBase | None:
    """The wheeled base from the root layer's metadata, or None. docs/wheeled-robots.md gives the fields."""
    data = dict(layer.customLayerData).get(usd_names.LAYER_METADATA, {}).get(usd_names.LAYER_METADATA_MOBILE)
    if not data:
        return None
    try:
        wheels = tuple(
            Wheel(
                name=name,
                side=str(w["side"]),
                driven=bool(w["driven"]),
                radius=float(w["radius"]),
                spin=int(w["spin"]),
                centre=np.array(list(w["center"]), float),
                max_speed=float(w["max_speed"]) if "max_speed" in w else None,
                max_acceleration=_acceleration(name, w["max_acceleration"]) if "max_acceleration" in w else None,
                **({"roll": _unit_xy(w["roll"])} if "roll" in w else {}),
            )
            for name, w in dict(data["wheels"]).items()
        )
        steering = tuple(
            SteeringJoint(
                name=name,
                side=str(s["side"]),
                x=float(s["x"]),
                y=float(s["y"]),
                sign=int(s["sign"]),
                lower=math.radians(float(s["lower"])),  # the metadata gives degrees
                upper=math.radians(float(s["upper"])),
            )
            for name, s in dict(data.get("steering", {})).items()
        )
        drive, axle = str(data["drive"]), np.array(list(data["axle_center"])[:2], float)
        if drive == "ackermann":
            _steers(steering, axle)
        return WheeledBase(
            drive=drive,
            radius=float(data["radius"]),
            track=float(data["track"]),
            axle_centre=axle,
            wheels=wheels,
            steering=steering,
            max_slope=_slope(data["max_slope"]) if "max_slope" in data else None,
        )
    except (KeyError, TypeError, ValueError) as e:
        raise AssetError(f"SimReady_Metadata.mobile is not complete: {e!r}") from e


def _one_joint_each(described: Iterable[Wheel | SteeringJoint], joints: Iterable[Joint]) -> None:
    """AssetError when the description names a joint by a name that several joints have in the file."""
    for part in described:
        meant = [j.name for j in joints if j.repeated == part.name]
        if meant:
            raise AssetError(
                f"SimReady_Metadata.mobile describes {part.name}, and {len(meant)} joints have that name. Name the "
                f"one it means: {', '.join(meant)} (docs/spec.md, section 2)"
            )


def _acceleration(wheel: str, value) -> float:
    rate = float(value)
    if not 0.0 < rate < math.inf:
        raise ValueError(f"wheel {wheel}: max_acceleration is {rate} rad/s2, not more than 0")
    return rate


def _slope(value) -> float:
    angle = float(value)
    if not 0.0 < angle < 90.0:
        raise ValueError(f"max_slope is {angle} deg, not between 0 and 90")
    return angle


def _steers(steering, axle) -> None:
    """An Ackermann robot's steering joints, as STEER needs them: each ahead of or behind the axle (the turn's centre
    lies across from it) by more than 1 mm, with straight ahead (0) between its limits."""
    if not steering:
        raise ValueError("an ackermann drive has no steering joints")
    for s in steering:
        if abs(s.x - axle[0]) <= 0.001:
            raise ValueError(f"steering joint {s.name} is on the line across the robot through axle_center")
        if not s.lower < 0 < s.upper:
            raise ValueError(f"steering joint {s.name} does not have straight ahead (0) between its limits")


def _unit_xy(value) -> tuple[float, float]:
    x, y = (float(v) for v in list(value)[:2])
    length = math.hypot(x, y)
    if not length:
        raise ValueError("a wheel's roll is (0, 0)")
    return x / length, y / length
