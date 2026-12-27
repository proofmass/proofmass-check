# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""How a joint that an engine lists gets the asset's name, when several joints have one name in the file."""

import usd_assets

from proofmass_check.engines.base import names_in_asset
from proofmass_check.usd_reader import read_asset


def test_the_path_tells_joints_with_one_name_apart(tmp_path):
    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda"))
    listed = [("/two_arms/right/joint1", "joint1"), ("/two_arms/left/joint1", "joint1")]  # in the engine's order
    assert names_in_asset(asset, listed) == ["right/joint1", "left/joint1"]
    # PhysX adds the number of the axis to the path of a joint with several
    assert names_in_asset(asset, [("/two_arms/left/joint10", "joint1")]) == ["left/joint1"]


def test_a_joint_the_path_does_not_find_is_not_taken_for_another(tmp_path):
    """LOAD then fails with an engine joint that is not in the USD."""
    asset = read_asset(usd_assets.two_arms(tmp_path / "two.usda"))
    assert names_in_asset(asset, [("/two_arms/third/joint1", "joint1")]) == ["/two_arms/third/joint1"]


def test_a_name_that_one_joint_has_stays(arm):
    assert names_in_asset(arm, [("/unit_arm/arm_joint", "arm_joint"), ("", "other")]) == ["arm_joint", "other"]
