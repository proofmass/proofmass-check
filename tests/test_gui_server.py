# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import http.client
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
from results_files import results, write

from proofmass_check import cli
from proofmass_check.gui import batches, picker, server
from proofmass_check.gui import settings as gui_settings

TOKEN = "test-token"


@pytest.fixture
def gui(tmp_path):
    """A running server with one open folder of two runs. Gives (port, the folder's ID)."""
    write(tmp_path, "lab/physx/results.json", results("arm", engine="physx"))
    write(
        tmp_path, "lab/newton/results.json", results("arm", engine="newton", verdicts={"LOAD": "PASS", "HOLD": "FAIL"})
    )
    app = server.App(TOKEN, settings_path=tmp_path / "settings" / "gui.json", workspace=tmp_path / "ws")
    folder_id = app.open(tmp_path / "lab")
    httpd = server.make_server(app)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1], folder_id
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def serve_app():
    """Serve an App of the test's own, and give its port: for settings the `gui` fixture does not have."""
    servers = []

    def start(app):
        httpd = server.make_server(app)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        servers.append(httpd)
        return httpd.server_address[1]

    yield start
    for httpd in servers:
        httpd.shutdown()
        httpd.server_close()


def request(port, method, path, body=None, token=TOKEN, headers=None):
    """Send one request. Gives (status, headers, body as text)."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    sent = {"Host": f"127.0.0.1:{port}"}
    if token is not None:
        sent["X-Token"] = token
    if body is not None:
        sent["Content-Type"] = "application/json"
    sent |= headers or {}
    connection.request(method, path, body=None if body is None else json.dumps(body), headers=sent)
    response = connection.getresponse()
    answer = response.status, dict(response.getheaders()), response.read().decode("utf-8")
    connection.close()
    return answer


def api(port, method, path, body=None):
    status, _, text = request(port, method, path, body)
    assert status == 200, text
    return json.loads(text)


def test_the_page_needs_no_token(gui):
    port, _ = gui
    status, headers, text = request(port, "GET", "/", token=None)
    assert status == 200 and headers["Content-Type"].startswith("text/html") and "app.js" in text
    assert 'class="logo-mark"' in text and "<!--logo-->" not in text  # the server put the logo in
    assert headers["Referrer-Policy"] == "no-referrer"
    assert "script-src 'self'" in headers["Content-Security-Policy"]
    assert request(port, "GET", "/app.js", token=None)[0] == 200


def test_the_api_needs_the_token(gui):
    port, _ = gui
    assert request(port, "GET", "/api/state", token=None)[0] == 403
    status, _, text = request(port, "GET", "/api/state", token="wrong")
    assert status == 403 and "started again" in text  # a tab left open from before a restart says what to do
    state = api(port, "GET", "/api/state")
    assert [len(folder["runs"]) for folder in state["folders"]] == [2]
    assert state["checks"]["DROP"].startswith("dropped from")  # the column headers explain each check


def test_another_host_or_site_is_refused(gui):
    port, _ = gui
    assert request(port, "GET", "/", headers={"Host": "evil.example"})[0] == 403  # DNS rebinding
    assert request(port, "GET", "/api/state", headers={"Origin": "http://evil.example"})[0] == 403
    assert request(port, "GET", "/api/state", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert request(port, "GET", "/api/state", headers={"Origin": f"http://localhost:{port}"})[0] == 200


def test_only_the_files_of_the_page_are_served(gui):
    port, _ = gui
    for path in (
        "/../server.py", "/..%2Fserver.py", "/server.py", "/static/app.js", "/nothing.js", "/fonts/../app.css",
        "/fonts/LICENSE-archivo.txt", "/fonts/none.woff2", "/fonts/../fonts/archivo-latin-standard-normal.woff2",
    ):  # fmt: skip
        assert request(port, "GET", path, token=None)[0] == 404, path
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request("GET", "/fonts/archivo-latin-standard-normal.woff2", headers={"Host": f"127.0.0.1:{port}"})
    font = connection.getresponse()
    assert font.status == 200 and font.getheader("Content-Type") == "font/woff2" and font.read(4) == b"wOF2"
    connection.close()
    assert request(port, "POST", "/", token=None)[0] == 405


def test_a_run_a_comparison_and_a_report(gui):
    port, folder_id = gui
    run = api(port, "GET", f"/api/run?folder={folder_id}&run=newton/results.json")
    assert run["engine"] == "newton" and [c["id"] for c in run["checks"]] == ["LOAD", "HOLD"]
    refs = [[folder_id, "physx/results.json"], [folder_id, "newton/results.json"]]
    comparison = api(port, "POST", "/api/compare", {"runs": refs})
    assert [row["differs"] for row in comparison["checks"]] == [False, True]
    status, headers, text = request(port, "POST", "/api/report", {"runs": refs, "format": "csv"})
    assert status == 200 and headers["Content-Type"].startswith("text/csv") and text.count("\n") == 5
    status, headers, text = request(port, "POST", "/api/report", {"runs": refs, "title": "Lab"})
    assert status == 200 and "<title>Lab</title>" in text


def test_requests_that_cannot_be_answered(gui):
    port, folder_id = gui
    assert request(port, "GET", f"/api/run?folder={folder_id}&run=none.json")[0] == 404
    assert request(port, "GET", "/api/run?folder=f9&run=x")[0] == 404
    assert request(port, "POST", "/api/compare", {"runs": [[folder_id, "physx/results.json"]]})[0] == 400
    assert request(port, "POST", "/api/compare", {"runs": "all"})[0] == 400
    assert request(port, "GET", "/api/nothing")[0] == 404
    status, _, text = request(port, "POST", "/api/open", {"path": "C:/no/such/folder"})
    assert status == 400 and "no folder" in json.loads(text)["error"]


def test_open_a_folder_twice(gui, tmp_path):
    port, folder_id = gui
    folder = api(port, "POST", "/api/open", {"path": f'"{tmp_path / "lab"}"'})  # pasted with quotes
    assert folder["id"] == folder_id
    write(tmp_path, "other/results.json", results("door"))
    other = api(port, "POST", "/api/open", {"path": str(tmp_path / "other")})
    assert other["id"] != folder_id and [r["asset"] for r in other["runs"]] == ["door"]
    state = api(port, "POST", "/api/close", {"folder": other["id"]})
    assert [f["id"] for f in state["folders"]] == [folder_id]


def test_answers_are_strict_json(gui, tmp_path):
    port, _ = gui
    write(tmp_path, "nan/results.json", json.dumps(results() | {"seconds": float("nan")}))  # Python writes NaN
    folder = api(port, "POST", "/api/open", {"path": str(tmp_path / "nan")})
    assert folder["runs"][0]["seconds"] == "nan"


def test_the_gui_command_refuses_a_missing_folder(tmp_path, capsys):
    assert cli.main(["gui", str(tmp_path / "none"), "--no-browser"]) == cli.ERROR
    assert "no folder" in capsys.readouterr().err


def test_settings_are_saved_in_their_file(gui, tmp_path):
    """The `gui` fixture's session has its own workspace (--workspace): it stays out of the file, which keeps
    the workspace it had. In 0.15.0 and older, saving a Python wrote the session's workspace into the file."""
    port, _ = gui
    found = api(port, "GET", "/api/settings")
    assert found["pythons"] == {} and found["workspace"] == str(tmp_path / "ws") and found["workspace_for_session"]
    assert [e["name"] for e in found["engines"]] == ["physx", "newton"]
    assert found["profiles"][0] == {"name": "rigid-prop", "checks": ["LOAD", "DROP"]}  # what a new batch offers
    assert [p["name"] for p in found["profiles"]] == ["rigid-prop", "articulated-prop", "manipulator", "gripper",
                                                      "mobile-robot"]  # fmt: skip
    saved = api(port, "POST", "/api/settings", {"pythons": {"newton": f'"{sys.executable}"'}, "workspace": "elsewhere"})
    assert saved["pythons"] == {"newton": sys.executable} and saved["workspace"] == str(tmp_path / "ws")
    on_disk = json.loads((tmp_path / "settings" / "gui.json").read_text(encoding="utf-8"))
    assert on_disk == {"pythons": {"newton": sys.executable}, "workspace": gui_settings.GuiSettings().workspace,
                       "recent": []}  # fmt: skip
    assert request(port, "POST", "/api/settings", {"pythons": {"bullet": "python"}})[0] == 400


def test_the_workspace_is_saved_without_one_for_the_session(serve_app, tmp_path):
    port = serve_app(server.App(TOKEN, settings_path=tmp_path / "gui.json"))
    assert not api(port, "GET", "/api/settings")["workspace_for_session"]
    assert api(port, "POST", "/api/settings", {"pythons": {}, "workspace": f'"{tmp_path / "batches"}"'})[
        "workspace"
    ] == str(tmp_path / "batches")
    assert gui_settings.load(tmp_path / "gui.json").workspace == str(tmp_path / "batches")
    assert request(port, "POST", "/api/settings", {"pythons": {}, "workspace": " "})[0] == 400


def test_a_settings_file_that_cannot_be_read_stays_as_it_is(serve_app, tmp_path):
    """The user can have typed it. The page says why it is not used, and still opens folders."""
    path = tmp_path / "gui.json"
    path.write_text('{"workspace": "D:/runs",}', encoding="utf-8")
    write(tmp_path, "lab/results.json", results("arm"))
    port = serve_app(server.App(TOKEN, settings_path=path))
    assert api(port, "POST", "/api/open", {"path": str(tmp_path / "lab")})["name"] == "lab"
    state = api(port, "GET", "/api/state")
    assert "not valid JSON" in state["settings_problem"] and str(path) in state["settings_problem"]
    status, _, text = request(port, "POST", "/api/settings", {"pythons": {}, "workspace": str(tmp_path)})
    assert status == 409 and "cannot be read" in json.loads(text)["error"]
    assert path.read_text(encoding="utf-8") == '{"workspace": "D:/runs",}'
    path.write_text('{"workspace": "D:/runs"}', encoding="utf-8")  # corrected
    assert api(port, "GET", "/api/state")["settings_problem"] is None
    assert api(port, "GET", "/api/settings")["workspace"] == "D:/runs"


def test_folders_opened_before_come_back_after_a_restart(serve_app, tmp_path):
    """Folders opened from the page go into the settings file, the newest first, and the home page lists those
    that are not open now and still exist."""
    for name in ("a", "b", "gone"):
        write(tmp_path, f"{name}/results.json", results(name))
    settings_path = tmp_path / "gui.json"
    port = serve_app(server.App(TOKEN, settings_path=settings_path))
    opened = {n: api(port, "POST", "/api/open", {"path": str(tmp_path / n)})["path"] for n in ("a", "b", "gone")}
    assert api(port, "GET", "/api/state")["recent"] == []  # all three are open
    api(port, "POST", "/api/open", {"path": str(tmp_path / "a")})  # again: first in the list
    assert gui_settings.load(settings_path).recent == [opened["a"], opened["gone"], opened["b"]]

    (tmp_path / "gone" / "results.json").unlink()
    (tmp_path / "gone").rmdir()
    port = serve_app(server.App(TOKEN, settings_path=settings_path))  # the GUI started again
    state = api(port, "GET", "/api/state")
    assert state["folders"] == [] and state["recent"] == [opened["a"], opened["b"]]
    assert not state["can_pick"]  # an App offers no dialog unless serve() finds it can

    for i in range(server.RECENT + 2):
        write(tmp_path, f"many/{i}/results.json", results(f"r{i}"))
        api(port, "POST", "/api/open", {"path": str(tmp_path / "many" / str(i))})
    assert len(gui_settings.load(settings_path).recent) == server.RECENT


def test_a_path_from_a_dialog(serve_app, tmp_path, monkeypatch):
    """The page asks the server for a dialog of the operating system (picker.py); this test opens none."""
    port = serve_app(server.App(TOKEN, settings_path=tmp_path / "gui.json"))
    status, _, text = request(port, "POST", "/api/pick", {"kind": "folder"})
    assert status == 409 and "type the path" in text  # as in a container

    asked = []

    def pick(kind, start):
        asked.append((kind, start))
        if start == "busy":
            raise picker.BusyError("a dialog is open already")
        if start == "broken":
            raise OSError("no display")
        return None if start == "cancel" else str(tmp_path)

    monkeypatch.setattr(picker, "pick", pick)
    port = serve_app(server.App(TOKEN, settings_path=tmp_path / "gui.json", can_pick=True))
    assert api(port, "GET", "/api/state")["can_pick"]
    assert api(port, "POST", "/api/pick", {"kind": "usd", "start": "C:/assets"}) == {"path": str(tmp_path)}
    assert api(port, "POST", "/api/pick", {"kind": "python", "start": "cancel"}) == {"path": None}
    assert request(port, "POST", "/api/pick", {"kind": "folder", "start": "busy"})[0] == 409
    assert request(port, "POST", "/api/pick", {"kind": "folder", "start": "broken"})[0] == 500
    assert request(port, "POST", "/api/pick", {"kind": "exe"})[0] == 400
    assert asked == [("usd", "C:/assets"), ("python", "cancel"), ("folder", "busy"), ("folder", "broken")]


def test_settings_name_the_variable_a_python_comes_from(gui, monkeypatch):
    port, _ = gui
    monkeypatch.setenv("PROOFMASS_NEWTON_PYTHON", sys.executable)
    by_name = {e["name"]: e for e in api(port, "GET", "/api/settings")["engines"]}
    assert by_name["newton"]["python"] == sys.executable and by_name["newton"]["env"] == "PROOFMASS_NEWTON_PYTHON"
    assert by_name["physx"]["python"] == "" and by_name["physx"]["env"] is None
    found = api(port, "POST", "/api/check-python", {"engine": "newton"})  # a batch uses it too
    assert found["text"].startswith("proofmass-check ")
    api(port, "POST", "/api/settings", {"pythons": {"newton": "/elsewhere/python"}})
    by_name = {e["name"]: e for e in api(port, "GET", "/api/settings")["engines"]}
    assert by_name["newton"]["python"] == "/elsewhere/python" and by_name["newton"]["env"] is None


@pytest.mark.parametrize(
    ("host", "loopback"),
    [("127.0.0.1", True), ("127.0.0.2", True), ("localhost", True), ("::1", True), ("0.0.0.0", False),
     ("192.168.1.5", False), ("example.com", False)],
)  # fmt: skip
def test_is_loopback(host, loopback):
    assert server.is_loopback(host) is loopback


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        pytest.param(
            "0.0.0.0",
            marks=pytest.mark.skipif(
                sys.platform == "win32" and not os.environ.get("CI"),
                reason="on a desktop, Windows Firewall asks about a server on every address; CI runs it",
            ),
        ),
    ],
)
def test_a_server_on_another_address_still_answers_only_its_own_host(tmp_path, host):
    """--host 0.0.0.0 in a container: the page is reached as 127.0.0.1 or localhost with the same port, and a
    request with another Host is refused, so DNS rebinding stays stopped."""
    app = server.App(TOKEN, settings_path=tmp_path / "gui.json", workspace=tmp_path / "ws")
    httpd = server.make_server(app, host=host)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert httpd.server_address[0] == ("127.0.0.1" if host == "localhost" else host)
        port = httpd.server_address[1]
        assert request(port, "GET", "/api/state")[0] == 200
        assert request(port, "GET", "/api/state", headers={"Host": f"localhost:{port}"})[0] == 200
        for host in (f"0.0.0.0:{port}", f"192.168.1.5:{port}", f"127.0.0.1:{port + 1}"):
            assert request(port, "GET", "/api/state", headers={"Host": host})[0] == 403, host
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_a_busy_server_lets_the_files_of_a_page_wait(tmp_path):
    """No thread answers here, as when the computer is busy. With the 5 of Python, Windows refused the others."""
    app = server.App(TOKEN, settings_path=tmp_path / "gui.json", workspace=tmp_path / "ws")
    httpd = server.make_server(app)
    waiting = []
    try:
        for _ in range(40):
            waiting.append(socket.create_connection(httpd.server_address, timeout=5))
    finally:
        for connection in waiting:
            connection.close()
        httpd.server_close()


def test_serve_warns_when_others_can_reach_it(tmp_path, monkeypatch, capsys):
    def stop_at_once(_self):
        raise KeyboardInterrupt

    monkeypatch.setattr(server.ThreadingHTTPServer, "serve_forever", stop_at_once)
    assert server.serve([], open_browser=False, workspace=tmp_path / "ws") == 0
    assert "docker run" not in capsys.readouterr().out
    monkeypatch.setattr(server, "is_loopback", lambda _host: False)  # as 0.0.0.0, without listening on it
    assert server.serve([], port=0, open_browser=False, workspace=tmp_path / "ws") == 0
    out = capsys.readouterr().out
    port = out.split("http://127.0.0.1:")[1].split("/")[0]  # the page's address stays 127.0.0.1
    assert f"docker run -p 127.0.0.1:{port}:{port}" in out and "other machines can reach it" in out


def test_gui_with_another_host_needs_a_port(capsys):
    assert cli.main(["gui", "--host", "0.0.0.0", "--no-browser"]) == cli.ERROR
    assert "--host needs --port" in capsys.readouterr().err


def test_check_the_python_of_an_engine(gui, monkeypatch):
    port, _ = gui
    assert api(port, "POST", "/api/check-python", {"engine": "physx"})["text"] == "no Python set"
    api(port, "POST", "/api/settings", {"pythons": {"physx": sys.executable}})
    monkeypatch.setattr(gui_settings, "engine_versions", lambda python, engine: {"isaacsim": "6.1.0.0"})
    found = api(port, "POST", "/api/check-python", {"engine": "physx"})
    assert found["ok"] and found["same_version"] and found["text"].startswith("proofmass-check ")
    assert found["engine_versions"] == {"isaacsim": "6.1.0.0"}
    monkeypatch.setattr(gui_settings, "engine_versions", lambda python, engine: {"newton": None, "warp": "1.20.1"})
    found = api(port, "POST", "/api/check-python", {"engine": "physx"})
    assert not found["ok"] and found["text"].endswith("but this Python has no newton")
    assert found["engine_versions"] == {"warp": "1.20.1"}


def test_a_batch_that_cannot_start_says_why(gui, tmp_path):
    port, _ = gui
    asset = write(tmp_path, "assets/arm.usda", "#usda 1.0\n")
    body = {"assets": [str(asset)], "engines": ["physx"]}
    status, _, text = request(port, "POST", "/api/batch-preview", body)
    assert status == 400 and json.loads(text)["error"] == "set the Python of physx in the settings first"
    api(port, "POST", "/api/settings", {"pythons": {"physx": sys.executable}})
    [preview] = api(port, "POST", "/api/batch-preview", body)
    assert (
        preview["run"] == "physx" and "proofmass_check run" in preview["command"] and "--events" in preview["command"]
    )
    found = api(port, "POST", "/api/usd-files", {"path": str(tmp_path / "assets")})
    assert [f["name"] for f in found["files"]] == ["arm.usda"]
    assert api(port, "GET", "/api/batches") == []
    assert request(port, "GET", "/api/batch?id=..%2Fws")[0] == 400


def test_a_batch_folder_shows_results_that_ended_while_no_page_followed_it(gui, tmp_path, monkeypatch):
    port, _ = gui
    worker = Path(__file__).parent / "fake_worker.py"
    monkeypatch.setattr(batches, "check_python", lambda python: (True, "proofmass-check 0.3.0 (spec 0.3)"))
    monkeypatch.setattr(batches, "command", lambda python, engine, assets, run_dir, events, *_: [
        sys.executable, str(worker), str(events), str(run_dir), *assets
    ])  # fmt: skip
    api(port, "POST", "/api/settings", {"pythons": {"physx": sys.executable}})
    asset = write(tmp_path, "assets/arm.usda", "#usda 1.0\n")

    def runs_of(folder_id):
        return next(f for f in api(port, "GET", "/api/state")["folders"] if f["id"] == folder_id)["runs"]

    def ran(batch):  # waits on the files: a request for the batch would read the folder again
        events = Path(batch["path"]) / "physx" / "events-1.jsonl"
        deadline = time.monotonic() + 30
        while not (events.is_file() and '"exit"' in events.read_text(encoding="utf-8")):
            assert time.monotonic() < deadline, "the worker did not end"
            time.sleep(0.05)

    first = api(port, "POST", "/api/batches", {"assets": [str(asset)], "engines": ["physx"]})
    ran(first)
    assert runs_of(first["folder"]) == []  # read when the batch started
    api(port, "GET", "/api/batches")  # the home page lists the batches before it lists the folders
    assert len(runs_of(first["folder"])) == 1
    second = api(port, "POST", "/api/batches", {"name": "again", "assets": [str(asset)], "engines": ["physx"]})
    ran(second)
    found = api(port, "GET", f"/api/batch?id={Path(second['path']).name}")  # the batch's page asks for it
    assert runs_of(found["folder"])[0]["verdicts"]["LOAD"] == "PASS"


def test_inspect_an_asset(gui, tmp_path):
    import usd_assets

    port, _ = gui
    arm = usd_assets.arm(tmp_path / "arm.usda")
    found = api(port, "POST", "/api/inspect", {"file": str(arm), "engine": "newton"})
    assert found["engine"] == "newton" and [j["name"] for j in found["joints"]] == ["root_joint", "arm_joint"]
    status, headers, text = request(port, "GET", f"/api/render-meshes?id={found['render_meshes']['id']}")
    assert status == 200 and headers["Content-Type"] == "application/octet-stream" and text.startswith("PMMESHES")
    status, _, text = request(port, "GET", "/api/render-meshes?id=0123456789abcdef")
    assert status == 404 and json.loads(text)["error"].startswith("no render meshes of this inspection")
    missing = {"file": str(tmp_path / "none.usda")}
    status, _, text = request(port, "POST", "/api/inspect", missing)
    assert status == 400 and json.loads(text)["error"].startswith("no USD file")
    status, _, text = request(port, "POST", "/api/inspect", missing | {"sha256": found["sha256"]})
    assert status == 404 and json.loads(text)["error"].startswith("no USD file")  # of a run: the page asks for it
    answer = api(port, "POST", "/api/inspect", missing | {"sha256": found["sha256"], "chosen": str(arm)})
    assert answer["file"] == str(arm)
