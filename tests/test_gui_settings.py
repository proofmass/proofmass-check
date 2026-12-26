# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import sys

import pytest

from proofmass_check import engines
from proofmass_check.gui import settings


def test_settings_without_a_file_are_the_defaults(tmp_path):
    found = settings.load(tmp_path / "none.json")
    assert found.pythons == {} and found.workspace.endswith("proofmass-check")


def test_settings_are_read_back(tmp_path):
    path = tmp_path / "gui.json"
    settings.save(settings.GuiSettings(pythons={"physx": "C:/isaac/python.exe"}, workspace="D:/batches"), path)
    found = settings.load(path)
    assert found.python("physx") == "C:/isaac/python.exe" and found.python("newton") == ""
    assert found.workspace == "D:/batches"


def test_a_settings_file_that_cannot_be_read(tmp_path):
    path = tmp_path / "gui.json"
    path.write_text("{ not JSON", encoding="utf-8")
    assert settings.load(path) == settings.GuiSettings()
    path.write_text('{"pythons": {"bullet": "python", "newton": "py"}, "workspace": " "}', encoding="utf-8")
    found = settings.load(path)
    assert found.pythons == {"newton": "py"} and found.workspace == settings.GuiSettings().workspace
    assert found.recent == []
    path.write_text('{"recent": ["C:/results", 3, " ", null, "D:/runs"]}', encoding="utf-8")
    assert settings.load(path).recent == ["C:/results", "D:/runs"]
    path.write_text('{"recent": "C:/results"}', encoding="utf-8")
    assert settings.load(path).recent == []


def test_a_settings_file_with_a_byte_order_mark(tmp_path):
    """As PowerShell 5.1 and some editors save it. In 0.19.0 and older, the page took it for an empty file."""
    path = tmp_path / "gui.json"
    path.write_text('{"pythons": {"newton": "py"}, "workspace": "D:/zażółć"}', encoding="utf-8-sig")
    assert settings.problem(path) is None
    assert settings.load(path).pythons == {"newton": "py"} and settings.load(path).workspace == "D:/zażółć"


@pytest.mark.parametrize(
    ("written", "why"),
    [
        (b'{"pythons": {"newton": "py"},}', "not valid JSON: "),
        ('{"workspace": "D:/zażółć"}'.encode("cp1250"), "its text is not UTF-8"),
        ('{"workspace": "D:/runs"}'.encode("utf-16"), "its text is not UTF-8"),
        (b'["D:/runs"]', "not a JSON object"),
    ],
)
def test_a_settings_file_that_cannot_be_read_is_not_written_over(tmp_path, written, why):
    path = tmp_path / "gui.json"
    path.write_bytes(written)
    assert settings.load(path) == settings.GuiSettings()
    assert why in settings.problem(path) and str(path) in settings.problem(path)
    with pytest.raises(settings.SettingsError, match="cannot be read"):
        settings.save(settings.GuiSettings(), path)
    assert path.read_bytes() == written


def test_no_settings_file_or_an_empty_one_is_no_problem(tmp_path):
    path = tmp_path / "gui.json"
    assert settings.problem(path) is None
    path.write_text("\n", encoding="utf-8")
    assert settings.problem(path) is None
    settings.save(settings.GuiSettings(workspace="D:/runs"), path)
    assert settings.load(path).workspace == "D:/runs"


def test_a_python_from_the_environment(tmp_path, monkeypatch):
    """As a container image gives it: used when the settings file sets none, and the file wins."""
    assert set(settings.PYTHON_ENV) == set(engines.ENGINES)
    monkeypatch.setenv("PROOFMASS_NEWTON_PYTHON", ' "/opt/newton/bin/python" ')
    found = settings.load(tmp_path / "none.json")
    assert found.python("newton") == "/opt/newton/bin/python" and found.python("physx") == ""
    assert found.pythons == {}  # the environment is not copied into the settings, so save() never writes it
    found.pythons["newton"] = "/home/me/newton/bin/python"
    assert found.python("newton") == "/home/me/newton/bin/python"


def test_check_a_python():
    ok, text = settings.check_python(sys.executable)
    assert ok and text.startswith("proofmass-check ")
    assert settings.check_python("") == (False, "no Python set")
    assert settings.check_python("C:/no/python.exe") == (False, "no file C:/no/python.exe")


def test_versions_of_an_engine(tmp_path, monkeypatch):
    """Of what is installed in its Python, which is not the GUI's. Another package there does not count."""
    for name, version in (("newton", "1.9.0"), ("isaacsim_core", "6.1.0")):
        info = tmp_path / f"{name}-{version}.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    assert set(engines.PACKAGES) == set(engines.ENGINES)
    monkeypatch.setitem(engines.PACKAGES, "newton", {"newton": "newton", "warp": "no-such-package"})
    assert settings.engine_versions(sys.executable, "newton") == {"newton": "1.9.0", "warp": None}
    monkeypatch.setitem(engines.PACKAGES, "physx", {"isaacsim": "no-such-isaacsim"})
    assert settings.engine_versions(sys.executable, "physx") == {"isaacsim": None}
    assert settings.engine_versions(str(tmp_path / "no.exe"), "newton") == {}
