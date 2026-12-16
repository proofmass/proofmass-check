# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The dialog that chooses a path for the page (picker.py). No test opens a window: CI has no screen."""

import json
import subprocess
import threading
from pathlib import Path

import pytest

from proofmass_check.gui import picker


def test_where_the_dialog_opens(tmp_path):
    (tmp_path / "python.exe").write_text("", encoding="utf-8")
    assert picker.start_folder(str(tmp_path)) == str(tmp_path)
    assert picker.start_folder(f'"{tmp_path / "python.exe"}"') == str(tmp_path)  # a file: its folder
    assert picker.start_folder(str(tmp_path / "new" / "batch")) == str(Path.home())  # no such folder
    assert picker.start_folder("  ") == str(Path.home())
    assert picker.start_folder("python.exe") == str(Path.home())  # a bare name: not the server's own folder


def test_the_script_compiles():
    compile(picker.SCRIPT, "picker", "exec")


def answer(stdout="", stderr="", returncode=0):
    return lambda *args, **kwargs: subprocess.CompletedProcess(args, returncode, stdout, stderr)


def test_the_path_chosen(monkeypatch, tmp_path):
    asked = []

    def run(command, **kwargs):
        asked.append(json.loads(command[-1]))
        return subprocess.CompletedProcess(command, 0, json.dumps(tmp_path.as_posix()) + "\n", "")

    monkeypatch.setattr(picker.subprocess, "run", run)
    assert picker.pick("usd", str(tmp_path)) == str(tmp_path)  # tkinter's / become the system's own
    assert asked[0]["folder"] is False and asked[0]["start"] == str(tmp_path)
    assert ["USD files", "*.usd *.usda *.usdc *.usdz"] in asked[0]["types"]


def test_a_cancelled_or_failed_dialog(monkeypatch):
    monkeypatch.setattr(picker.subprocess, "run", answer('""\n'))
    assert picker.pick("folder") is None
    monkeypatch.setattr(picker.subprocess, "run", answer(stderr="_tkinter.TclError: no display name\n", returncode=1))
    with pytest.raises(OSError, match="no display name"):
        picker.pick("folder")

    def too_long(command, **kwargs):
        raise subprocess.TimeoutExpired(command, picker.WAIT_SECONDS)

    monkeypatch.setattr(picker.subprocess, "run", too_long)
    assert picker.pick("folder") is None  # closed after WAIT_SECONDS: the field keeps its text


def test_one_dialog_at_a_time(monkeypatch):
    opened, release = threading.Event(), threading.Event()

    def wait(*args, **kwargs):
        opened.set()
        release.wait(5)
        return subprocess.CompletedProcess(args, 0, '""\n', "")

    monkeypatch.setattr(picker.subprocess, "run", wait)
    first = threading.Thread(target=picker.pick, args=("folder",))
    first.start()
    assert opened.wait(5)
    with pytest.raises(picker.BusyError):
        picker.pick("python")
    release.set()
    first.join(5)
    monkeypatch.setattr(picker.subprocess, "run", answer('""\n'))
    assert picker.pick("python") is None  # the first one closed: a new one opens


def test_available_needs_tkinter_and_a_screen(monkeypatch):
    monkeypatch.setattr(picker.importlib.util, "find_spec", lambda name: None)
    assert not picker.available()
    monkeypatch.undo()
    monkeypatch.setattr(picker.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(picker.sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert not picker.available()  # a container
    monkeypatch.setenv("DISPLAY", ":0")
    assert picker.available()
