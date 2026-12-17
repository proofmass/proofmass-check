# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The render meshes of the GUI's 3D view (render_meshes.py): which meshes, in which frame, and the file."""

import json

import numpy as np
import pytest
import usd_assets
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, UsdShade

from proofmass_check import cli, render_meshes, usd_reader


def quad(stage, path, centre, colour=None) -> UsdGeom.Mesh:
    """A 0.1 m square in the XY plane, as one face of four points, moved to centre."""
    mesh = UsdGeom.Mesh.Define(stage, path)
    mesh.CreatePointsAttr([(-0.05, -0.05, 0), (0.05, -0.05, 0), (0.05, 0.05, 0), (-0.05, 0.05, 0)])
    mesh.CreateFaceVertexCountsAttr([4])
    mesh.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
    mesh.AddTranslateOp().Set(Gf.Vec3d(*centre))
    if colour is not None:
        mesh.CreateDisplayColorAttr([colour])
    return mesh


def dressed_arm(path):
    """The unit arm with render meshes: one on the base, one on the arm, and some that are not drawn."""
    usd_assets.arm(path)
    stage = Usd.Stage.Open(str(path))
    quad(stage, "/unit_arm/base/visual", (0, 0, 0.2), colour=(1.0, 0.0, 0.0))
    arm = quad(stage, "/unit_arm/arm/visual", (0.4, 0, 0))
    material = UsdShade.Material.Define(stage, "/unit_arm/Looks/steel")
    shader = UsdShade.Shader.Define(stage, "/unit_arm/Looks/steel/surface")
    shader.CreateIdAttr("UsdPreviewSurface")
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set((0.2, 0.3, 0.4))
    material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    UsdShade.MaterialBindingAPI.Apply(arm.GetPrim()).Bind(material)
    quad(stage, "/unit_arm/arm/proxy", (0, 0, 0)).CreatePurposeAttr(UsdGeom.Tokens.proxy)
    quad(stage, "/unit_arm/arm/hidden", (0, 0, 0)).MakeInvisible()
    collider = quad(stage, "/unit_arm/arm/mesh_collider", (0, 0, 0))
    UsdPhysics.CollisionAPI.Apply(collider.GetPrim())
    quad(stage, "/unit_arm/stand", (1, 1, 0))  # in no body: it stays where the file puts it
    stage.Save()
    return path


def test_the_meshes_a_renderer_draws_in_the_frame_of_their_body(tmp_path):
    header, points, triangles = render_meshes.read(dressed_arm(tmp_path / "arm.usda"), {})
    by_path = {m["path"]: m for m in header["meshes"]}
    # Not the proxy, the hidden mesh or the mesh collider.
    assert list(by_path) == ["/unit_arm/base/visual", "/unit_arm/arm/visual", "/unit_arm/stand"]
    assert [m["body"] for m in header["meshes"]] == ["/unit_arm/base", "/unit_arm/arm", None]
    assert by_path["/unit_arm/base/visual"]["color"] == [1.0, 0.0, 0.0]  # displayColor
    assert by_path["/unit_arm/arm/visual"]["color"] == [0.2, 0.3, 0.4]  # the bound material's, ahead of displayColor
    assert by_path["/unit_arm/stand"]["color"] is None
    assert header["points"] == 12 and header["triangles"] == 6 and points.shape == (12, 3) and triangles.shape == (6, 3)
    assert points.dtype == np.dtype("<f4") and triangles.dtype == np.dtype("<u4")
    # The arm's body is 0.25 m up: its mesh, 0.4 m out along X in the body, is at x = 0.4, z = 0 in the body's frame.
    assert np.allclose(points[4:8].mean(axis=0), (0.4, 0, 0), atol=1e-6)
    assert np.allclose(points[8:12].mean(axis=0), (1, 1, 0), atol=1e-6)  # the stand: in the world's frame
    assert triangles.tolist() == [[0, 1, 2], [0, 2, 3]] * 3  # each mesh's indices count from its own first point


def test_the_file_reads_back(tmp_path):
    header, points, triangles = render_meshes.read(dressed_arm(tmp_path / "arm.usda"), {})
    render_meshes.write(tmp_path / "meshes.bin", header, points, triangles)
    data = (tmp_path / "meshes.bin").read_bytes()
    n = int.from_bytes(data[12:16], "little")
    assert data[:8] == b"PMMESHES" and n % 4 == 0  # the points start on a float's boundary, for a Float32Array
    assert len(data) == 16 + n + 12 * header["points"] + 12 * header["triangles"]
    again, read_points, read_triangles = render_meshes.load(data)
    assert again == header and np.array_equal(read_points, points) and np.array_equal(read_triangles, triangles)
    with pytest.raises(ValueError, match="not a file of render meshes"):
        render_meshes.load(b"PMREPLAY" + data[8:])
    with pytest.raises(ValueError, match="format 2"):
        render_meshes.load(data[:8] + (2).to_bytes(4, "little") + data[12:])


def test_an_asset_without_render_meshes(tmp_path):
    header, points, triangles = render_meshes.read(usd_assets.arm(tmp_path / "arm.usda"), {})
    assert header == {"meshes": [], "points": 0, "triangles": 0}
    assert points.shape == (0, 3) and triangles.shape == (0, 3)


def test_faces_of_any_size_to_triangles():
    """fan() triangulates as the loop of 0.15.1 did, without a loop: CAD meshes have a million faces."""
    rng = np.random.default_rng(7)
    for _ in range(50):
        counts = rng.integers(1, 8, size=rng.integers(1, 30))
        indices = rng.integers(0, 100, size=counts.sum())
        expected, start = [], 0
        for count in counts:
            face = indices[start : start + count]
            expected += [[face[0], face[i], face[i + 1]] for i in range(1, count - 1)]
            start += count
        assert usd_reader.fan(indices, counts).reshape(-1, 3).tolist() == expected


def test_inspect_writes_the_render_meshes(tmp_path, capsys):
    arm = dressed_arm(tmp_path / "arm.usda")
    out = tmp_path / "views" / "arm.bin"
    assert cli.main(["inspect", str(arm), "--geometry", "--render-meshes", str(out)]) == cli.PASSED
    assert json.loads(capsys.readouterr().out)["render_meshes"] == {"meshes": 3, "points": 12, "triangles": 6}
    assert render_meshes.load(out.read_bytes())[0]["triangles"] == 6


def test_a_mesh_that_cannot_be_read_does_not_stop_inspect(tmp_path, capsys, monkeypatch):
    def broken(file, variants):
        raise RuntimeError("a face points past the end of the mesh")

    monkeypatch.setattr(render_meshes, "read", broken)
    out = tmp_path / "arm.bin"
    assert cli.main(["inspect", str(usd_assets.arm(tmp_path / "arm.usda")), "--render-meshes", str(out)]) == cli.PASSED
    given = json.loads(capsys.readouterr().out)["render_meshes"]
    assert given == {"missing": "the render meshes could not be read: a face points past the end of the mesh"}
    assert not out.exists()
