# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""How a joint that an engine lists gets the asset's name, when several joints have one name in the file."""

from dataclasses import replace

import usd_assets

from proofmass_check.engines.base import names_in_asset
from proofmass_check.usd_reader import read_asset


def test_the_path_tells_joints_with_one_name_apart(tmp_path):
    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda"))
    # In the engine's order, with the names of Isaac Sim 6.1 and 6.3
    listed = [("/two_arms/right/joint1", "joint1"), ("/two_arms/left/joint1", "joint1_0")]
    assert names_in_asset(asset, listed) == ["right/joint1", "left/joint1"]
    # PhysX adds the number of the axis to the path of a joint with several
    assert names_in_asset(asset, [("/two_arms/left/joint10", "joint1")]) == ["left/joint1"]


def test_a_joint_the_path_does_not_find_is_not_taken_for_another(tmp_path):
    """LOAD then fails with an engine joint that is not in the USD."""
    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda"))
    assert names_in_asset(asset, [("/two_arms/third/joint1", "joint1")]) == ["/two_arms/third/joint1"]
    # Nor is a joint10 the joint1 of the same arm
    assert names_in_asset(asset, [("/two_arms/left/joint10", "joint10")]) == ["/two_arms/left/joint10"]


def test_a_name_that_one_joint_has_stays(arm):
    assert names_in_asset(arm, [("/unit_arm/arm_joint", "arm_joint"), ("", "other")]) == ["arm_joint", "other"]


def test_a_joint_with_the_name_isaac_sim_gives_another_one(tmp_path):
    """The file has a joint1_0 of its own, and Isaac Sim gives that name to the second joint1."""
    left = read_asset(usd_assets.two_arms(tmp_path / "two.usda"))
    own = replace(left.joints[1], name="joint1_0", prim="/two_arms/left/joint1_0", repeated="")
    asset = replace(left, joints=(*left.joints, own))
    listed = [
        ("/two_arms/left/joint1", "joint1"),
        ("/two_arms/right/joint1", "joint1_0"),
        ("/two_arms/left/joint1_0", "joint1_0_0"),
    ]
    assert names_in_asset(asset, listed) == ["left/joint1", "right/joint1", "joint1_0"]


def test_the_name_tells_the_axes_of_one_joint_apart(tmp_path):
    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda"))
    base, left, right = asset.joints
    axes = [
        replace(left, name=f"left/joint1:rot{axis}", repeated=f"joint1:rot{axis}", axis=axis, d6="joint1")
        for axis in ("Y", "Z")
    ]
    asset = replace(asset, joints=(base, *axes, right))
    path = "/two_arms/left/joint1"
    assert names_in_asset(asset, [(path, "joint1:rotZ"), (path, "joint1:rotY")]) == [
        "left/joint1:rotZ",
        "left/joint1:rotY",
    ]
    # Isaac Sim 6.1 and 6.3 number the axes: 0 to 2 for rotX to rotZ. An axis that the file locks makes LOAD fail.
    listed = [(path, "joint1:1"), (path, "joint1:2"), (path, "joint1:0")]
    assert names_in_asset(asset, listed) == ["left/joint1:rotY", "left/joint1:rotZ", "joint1:0"]


def test_the_name_of_an_axis_comes_before_its_number(tmp_path):
    """Isaac Sim uses the names that its MJCF importer gives the axes. One can look like a number."""
    asset = read_asset(usd_assets.wrist(tmp_path / "wrist.usda", "transX", "rotX", "rotY", named=True))
    path = "/wrist_arm/wrist"
    assert names_in_asset(asset, [(path, "hand_rotY"), (path, "hand_rotX")]) == ["hand_rotY", "hand_rotX"]
    x, y = asset.joint("hand_rotX"), asset.joint("hand_rotY")
    asset = replace(asset, joints=(replace(x, name="wrist:1"), replace(y, name="wrist:0")))
    assert names_in_asset(asset, [(path, "wrist:1"), (path, "wrist:0")]) == ["wrist:1", "wrist:0"]
