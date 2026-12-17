# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The render meshes of an asset, for the GUI's 3D view: what the asset looks like, not what the engine collides.

docs/gui.md, sections 5.3 and 6.6. No check reads them. `proofmass-check inspect --render-meshes FILE` writes
them to a binary file, because a robot from CAD has hundreds of thousands of triangles (AgiBot's G2: 548,025):
as JSON they would be several times larger and slow to read. Each mesh is in the frame of the rigid body it
belongs to, as the colliders of `inspect --geometry` are, so that a replay moves it with its body.

The file:

    8 bytes   "PMMESHES"
    4 bytes   the format version, 1, as a little-endian uint32
    4 bytes   n, the length of the header in bytes, as a little-endian uint32
    n bytes   the header: JSON in UTF-8, padded with spaces to a multiple of 4 bytes
    then      the points of every mesh, x y z as little-endian float32, mesh after mesh
    then      the triangles of every mesh, as little-endian uint32: three indices into the mesh's own points
"""

import json
from pathlib import Path

import numpy as np
from pxr import Gf, Usd, UsdGeom, UsdPhysics, UsdShade

from proofmass_check import usd_reader

MAGIC = b"PMMESHES"
FORMAT = 1
COLOR_INPUTS = ("diffuseColor", "diffuse_color_constant")  # UsdPreviewSurface, and the OmniPBR of Isaac Sim's assets


def read(file: str | Path, variants: dict[str, str]) -> tuple[dict, np.ndarray, np.ndarray]:
    """The render meshes of the asset, with variants selected: (header, points, triangles).

    A render mesh is a UsdGeom.Mesh without PhysicsCollisionAPI, whose purpose is default or render and
    which is not invisible. points is float32, (n, 3); triangles is uint32, (m, 3), each mesh's from 0.
    """
    stage = usd_reader._variant_stage(file, variants)
    cache = UsdGeom.XformCache()
    to_body: dict[str, Gf.Matrix4d] = {}
    meshes, points, triangles = [], [], []
    for prim in Usd.PrimRange(stage.GetDefaultPrim(), Usd.TraverseInstanceProxies()):
        if not prim.IsA(UsdGeom.Mesh) or prim.HasAPI(UsdPhysics.CollisionAPI):
            continue
        imageable = UsdGeom.Imageable(prim)
        if imageable.ComputePurpose() not in (UsdGeom.Tokens.default_, UsdGeom.Tokens.render):
            continue
        if imageable.ComputeVisibility() == UsdGeom.Tokens.invisible:
            continue
        mesh = UsdGeom.Mesh(prim)
        written = mesh.GetPointsAttr().Get()
        if not written or not mesh.GetFaceVertexCountsAttr().Get():
            continue
        body = usd_reader._body_of(prim)
        key = str(body.GetPath()) if body else None
        if key not in to_body:  # the body's frame, as _read_body takes it: its pose without scale
            pose = cache.GetLocalToWorldTransform(body).RemoveScaleShear() if body else Gf.Matrix4d(1)
            to_body[key] = pose.GetInverse()
        found = usd_reader._triangles(mesh)
        if not len(found):
            continue
        points.append(usd_reader._points(cache.GetLocalToWorldTransform(prim) * to_body[key], written).astype("<f4"))
        triangles.append(found.astype("<u4"))
        meshes.append({"path": str(prim.GetPath()), "body": key, "color": _color(prim, mesh),
                       "points": len(written), "triangles": len(found)})  # fmt: skip
    header = {
        "meshes": meshes,
        "points": sum(m["points"] for m in meshes),
        "triangles": sum(m["triangles"] for m in meshes),
    }
    join = lambda parts, dtype: np.concatenate(parts) if parts else np.zeros((0, 3), dtype)  # noqa: E731
    return header, join(points, "<f4"), join(triangles, "<u4")


def _color(prim: Usd.Prim, mesh: UsdGeom.Mesh) -> list[float] | None:
    """The mesh's colour as a renderer shows it, in linear RGB 0 to 1: the diffuse colour of its bound
    material when that is one value, else its displayColor when that is one value, else None."""
    material, _ = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()
    if material:
        shader = material.ComputeSurfaceSource()[0]
        for name in COLOR_INPUTS:
            given = shader.GetInput(name) if shader else None
            if given:
                attrs = given.GetValueProducingAttributes()
                value = attrs[0].Get() if attrs else None
                if value is not None:
                    return [round(float(c), 4) for c in value]
    display = mesh.GetDisplayColorPrimvar()
    if display and display.GetInterpolation() == UsdGeom.Tokens.constant:
        value = display.Get()
        if value is not None and len(value):
            return [round(float(c), 4) for c in value[0]]
    return None


def write(path: str | Path, header: dict, points: np.ndarray, triangles: np.ndarray) -> None:
    """The file of the module's docstring."""
    text = json.dumps(header, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    head = MAGIC + FORMAT.to_bytes(4, "little") + len(text).to_bytes(4, "little") + text
    Path(path).write_bytes(head + points.astype("<f4").tobytes() + triangles.astype("<u4").tobytes())


def load(data: bytes) -> tuple[dict, np.ndarray, np.ndarray]:
    """The header, points and triangles of a file that write() made."""
    if data[:8] != MAGIC:
        raise ValueError("not a file of render meshes")
    if int.from_bytes(data[8:12], "little") != FORMAT:
        raise ValueError(f"render meshes of format {int.from_bytes(data[8:12], 'little')}: this version reads {FORMAT}")
    n = int.from_bytes(data[12:16], "little")
    header = json.loads(data[16 : 16 + n])
    start = 16 + n
    points = np.frombuffer(data, "<f4", count=3 * header["points"], offset=start).reshape(-1, 3)
    triangles = np.frombuffer(data, "<u4", count=3 * header["triangles"], offset=start + 12 * header["points"])
    return header, points, triangles.reshape(-1, 3)
