# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""How the PhysX engine starts Isaac Sim, read through a stand-in for isaacsim."""

import importlib
import sys
import tomllib
import types
from pathlib import Path

import pytest

PHYSX = "proofmass_check.engines.physx"


@pytest.fixture
def start(monkeypatch, tmp_path):
    """What SimulationApp gets when the engine starts: the launch settings and the experience file, read."""
    got = {}

    def simulation_app(launch, experience):
        got.update(launch=launch, experience=tomllib.loads(Path(experience).read_text(encoding="utf-8")))

    isaacsim = types.ModuleType("isaacsim")
    isaacsim.__file__ = str(tmp_path / "isaacsim" / "__init__.py")
    isaacsim.SimulationApp = simulation_app
    monkeypatch.setitem(sys.modules, "isaacsim", isaacsim)
    monkeypatch.delitem(sys.modules, PHYSX, raising=False)
    importlib.import_module(PHYSX).create()
    yield got
    sys.modules.pop(PHYSX, None)  # it holds the stand-in


def test_kit_does_not_load_an_extension_again_in_the_middle_of_a_check(start):
    assert start["experience"]["settings"]["app"]["extensions"]["fsWatcherEnabled"] is False


def test_isaac_sim_starts_without_the_reporter_that_sends_a_memory_dump(start):
    assert start["launch"]["enable_crashreporter"] is False


def test_the_experience_still_finds_the_extensions_of_isaac_sim(start, tmp_path):
    folders = start["experience"]["settings"]["app"]["exts"]["folders"]["++"]
    assert (tmp_path / "isaacsim" / "apps").as_posix() in folders
