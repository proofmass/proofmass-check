# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The local HTTP server of the GUI (docs/gui.md, section 4).

It listens on 127.0.0.1, or in a container on the address `--host` gives. The page and its files need
no token. Every API request must carry the token from the page's URL, so that another web page in the
same browser cannot use the API. The server also checks the Host header, which stops DNS rebinding,
and the Origin header, and it sends no CORS headers (docs/gui.md, section 4.2).
"""

import contextlib
import hmac
import ipaddress
import json
import re
import secrets
import sys
import threading
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from proofmass_check import __version__, acceptance, engines
from proofmass_check.gui import batches, brand, inspector, picker, report, runs
from proofmass_check.gui import settings as gui_settings
from proofmass_check.rules import SPEC_VERSION

STATIC = Path(__file__).parent / "static"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}
FONT = re.compile(r"fonts/[a-z0-9-]+\.woff2")  # the fonts of proofmass.com, in static/fonts (SIL OFL 1.1)
MAX_BODY = 1_000_000  # bytes: a request body is a short JSON object
LOOPBACK = "127.0.0.1"  # the address the server listens on, unless --host gives another
RECENT = 8  # folders the user opened, kept in the settings file to open again after a restart
# The page runs only its own files. The token is in the page's URL, so no page it links to may
# receive that URL as a referrer.
HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
}


class ApiError(Exception):
    def __init__(self, status: HTTPStatus, message: str):
        super().__init__(message)
        self.status = status


class App:
    """What the server keeps between requests: the token, the folders opened in this session, and the batches.

    settings_path: the file of the GUI's settings. workspace: a workspace for this session only, in
    place of the one in the settings. can_pick: whether the page may open a dialog of the operating
    system to choose a path (picker.py): only a server on a loopback address with a screen can.
    """

    def __init__(
        self, token: str, settings_path: Path | None = None, workspace: Path | None = None, can_pick: bool = False
    ):
        self.token = token
        self.folders: dict[str, runs.Folder] = {}
        self._lock = threading.Lock()
        self.settings_lock = threading.Lock()  # one write of the settings file at a time
        self.can_pick = can_pick
        self._next_id = 1
        self._ended: dict[Path, int] = {}  # a batch's folder: how many of its assets had ended when it was read
        self.settings_path = settings_path or gui_settings.settings_file()
        self.workspace = workspace
        self.batches = batches.Manager(self.settings)
        self.inspector = inspector.Inspector()

    def settings(self) -> gui_settings.GuiSettings:
        found = gui_settings.load(self.settings_path)
        if self.workspace is not None:
            found.workspace = str(self.workspace)
        return found

    def ensure_open(self, path: Path) -> str:
        """The ID of a folder, opened when it is not open yet. Unlike open(), it does not read it again."""
        with self._lock:
            for folder_id, known in self.folders.items():
                if known.path == path.resolve():
                    return folder_id
        return self.open(path)

    def batch_folder(self, batch: dict, only_open: bool = False) -> str | None:
        """The ID of a batch's folder, read again when one of its assets ended since it was read.

        The asset that ended has a new results file, and the folder's matrix must show it, even when
        no page followed the batch while it ran. batch: the batch's state (batches.Manager.state).
        only_open: give None for a folder that is not open, and do not open it.
        """
        path = Path(batch["path"]).resolve()
        ended = sum(a["state"] not in ("waiting", "running") for r in batch["runs"] for a in r["assets"])
        with self._lock:
            known = path in (f.path for f in self.folders.values())
            fresh = known and self._ended.get(path) == ended
        if only_open and not known:
            return None
        folder_id = self.ensure_open(path) if fresh else self.open(path)
        with self._lock:
            self._ended[path] = ended
        return folder_id

    def open(self, path: str | Path) -> str:
        """Read a folder, and give its ID. A folder that is open already is read again."""
        folder = runs.scan(path)
        with self._lock:
            for folder_id, known in self.folders.items():
                if known.path == folder.path:
                    self.folders[folder_id] = folder
                    return folder_id
            folder_id = f"f{self._next_id}"
            self._next_id += 1
            self.folders[folder_id] = folder
            return folder_id

    def close(self, folder_id: str) -> None:
        with self._lock:
            self.folders.pop(folder_id, None)

    def remember(self, path: Path) -> None:
        """Put a folder the user opened first among the recent folders of the settings file.

        A settings file that cannot be read stays as it is, and the folder opens all the same.
        """
        with self.settings_lock, contextlib.suppress(gui_settings.SettingsError):
            found = gui_settings.load(self.settings_path)  # the file's own workspace, not this session's
            found.recent = [str(path), *(p for p in found.recent if p != str(path))][:RECENT]
            gui_settings.save(found, self.settings_path)

    def recent(self) -> list[str]:
        """The recent folders that are not open now and still exist, the newest first."""
        opened = {str(folder.path) for folder in list(self.folders.values())}
        return [p for p in gui_settings.load(self.settings_path).recent if p not in opened and Path(p).is_dir()]

    def folder(self, folder_id) -> runs.Folder:
        try:
            return self.folders[folder_id]
        except (KeyError, TypeError):
            raise ApiError(HTTPStatus.NOT_FOUND, f"no open folder {folder_id}") from None

    def run(self, ref) -> runs.Run:
        """A run from [folder ID, run ID]."""
        if not isinstance(ref, list | tuple) or len(ref) != 2:
            raise ApiError(HTTPStatus.BAD_REQUEST, "a run is [folder ID, run ID]")
        try:
            return self.folder(ref[0]).run(ref[1])
        except KeyError:
            raise ApiError(HTTPStatus.NOT_FOUND, f"no run {ref[1]} in folder {ref[0]}") from None

    def folder_json(self, folder_id: str) -> dict:
        folder = self.folder(folder_id)
        return {
            "id": folder_id,
            "path": str(folder.path),
            "name": folder.path.name or str(folder.path),
            "runs": [runs.summary(run) for run in folder.runs],
            "problems": [{"file": file, "why": why} for file, why in folder.problems],
            "truncated": folder.truncated,
        }

    def state(self) -> dict:
        return {
            "version": __version__,
            "spec_version": SPEC_VERSION,
            "checks": dict(runs.TITLES),  # what each check and scenario does, for the column headers
            "folders": [self.folder_json(folder_id) for folder_id in list(self.folders)],
            "recent": self.recent(),
            "settings_problem": gui_settings.problem(self.settings_path),  # why the settings file is not used, or None
            "can_pick": self.can_pick,
        }


class Handler(BaseHTTPRequestHandler):
    app: App  # set on the subclass that make_server() makes
    server_version = "proofmass-check"

    def log_message(self, format, *args):
        """Only errors go to the terminal, not every request."""

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def _handle(self, method: str) -> None:
        url = urlsplit(self.path)
        if not self._host_ok():
            return self._send_json(HTTPStatus.FORBIDDEN, {"error": "the Host header is not this server"})
        if not url.path.startswith("/api/"):
            if method != "GET":
                return self._send_json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": f"{method} is not allowed here"})
            return self._static(url.path)
        if not self._origin_ok():
            return self._send_json(HTTPStatus.FORBIDDEN, {"error": "the request comes from another site"})
        if not hmac.compare_digest(self.headers.get("X-Token", ""), self.app.token):
            return self._send_json(
                HTTPStatus.FORBIDDEN,
                {
                    "error": "no token, or a wrong one. If proofmass-check gui started again, open the new "
                    "address it printed in its terminal"
                },
            )
        try:
            body = self._body() if method == "POST" else {}
            status, kind, payload = self._api(method, url.path, parse_qs(url.query), body)
        except ApiError as e:
            return self._send_json(e.status, {"error": str(e)})
        except batches.BatchError as e:
            return self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
        except Exception:  # noqa: BLE001  the page must get an answer, whatever went wrong
            traceback.print_exc(file=sys.stderr)
            return self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "the server failed: see its terminal"})
        if kind == "json":
            return self._send_json(status, payload)
        return self._send(status, kind, payload if isinstance(payload, bytes) else payload.encode("utf-8"))

    # --- checks on every request

    def _allowed_hosts(self) -> set[str]:
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") in self._allowed_hosts()

    def _origin_ok(self) -> bool:
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://{host}" for host in self._allowed_hosts()}

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Content-Length is not a number") from None
        if length > MAX_BODY:
            raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "the request is too large")
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiError(HTTPStatus.BAD_REQUEST, "the request is not JSON") from None
        if not isinstance(body, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "the request is not a JSON object")
        return body

    # --- the API

    def _api(self, method: str, path: str, query: dict, body: dict) -> tuple[HTTPStatus, str, object]:
        """The answer to an API request: (status, "json" or a content type, payload)."""
        routes = {
            ("GET", "/api/state"): lambda: self.app.state(),
            ("POST", "/api/open"): lambda: self._open(body),
            ("POST", "/api/pick"): lambda: self._pick(body),
            ("POST", "/api/reload"): lambda: self.app.folder_json(
                self.app.open(self.app.folder(body.get("folder")).path)
            ),
            ("POST", "/api/close"): lambda: self._close(body),
            ("GET", "/api/run"): lambda: runs.details(self.app.run([_one(query, "folder"), _one(query, "run")])),
            ("GET", "/api/replay"): lambda: self._replay(self.app.run([_one(query, "folder"), _one(query, "run")])),
            ("POST", "/api/compare"): lambda: runs.compare(self._runs(body, at_least=2)),
            ("POST", "/api/pair"): lambda: runs.pair_folders(
                self.app.folder(body.get("a")), self.app.folder(body.get("b"))
            ),
            ("POST", "/api/report"): lambda: self._report(body),
            ("POST", "/api/inspect"): lambda: self._inspect(body),
            ("GET", "/api/render-meshes"): lambda: self._render_meshes(_one(query, "id")),
            ("GET", "/api/settings"): lambda: self._settings(),
            ("POST", "/api/settings"): lambda: self._save_settings(body),
            ("POST", "/api/check-python"): lambda: self._check_python(body),
            ("POST", "/api/usd-files"): lambda: batches.usd_files(str(body.get("path", ""))),
            ("POST", "/api/batch-preview"): lambda: batches.preview(
                batches.parse_request(body, self.app.settings()), self.app.settings()
            ),
            ("POST", "/api/batches"): lambda: self._batch(self.app.batches.create(body)),
            ("GET", "/api/batches"): lambda: self._batches(),
            ("GET", "/api/batch"): lambda: self._batch(self.app.batches.folder(_one(query, "id"))),
            ("POST", "/api/batch-cancel"): lambda: self._cancel(body),
            ("GET", "/api/batch-log"): lambda: {
                "text": self.app.batches.log(self.app.batches.folder(_one(query, "id")), _one(query, "run"))
            },
        }
        if (method, path) not in routes:
            raise ApiError(HTTPStatus.NOT_FOUND, f"no API {method} {path}")
        answer = routes[method, path]()
        return answer if isinstance(answer, tuple) else (HTTPStatus.OK, "json", answer)

    def _open(self, body: dict) -> dict:
        path = str(body.get("path", "")).strip().strip('"')
        if not path:
            raise ApiError(HTTPStatus.BAD_REQUEST, "give the path of a folder")
        try:
            folder_id = self.app.open(path)
        except OSError as e:
            raise ApiError(HTTPStatus.BAD_REQUEST, str(e)) from None
        self.app.remember(self.app.folder(folder_id).path)
        return self.app.folder_json(folder_id)

    def _pick(self, body: dict) -> dict:
        """A path from a dialog of the operating system (picker.py): {"path": the path, or None if cancelled}."""
        if not self.app.can_pick:
            raise ApiError(HTTPStatus.CONFLICT, "this server cannot open a dialog here: type the path")
        kind = body.get("kind")
        if kind not in picker.DIALOGS:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"kind is one of {', '.join(picker.DIALOGS)}")
        try:
            return {"path": picker.pick(kind, str(body.get("start", "")))}
        except picker.BusyError as e:
            raise ApiError(HTTPStatus.CONFLICT, str(e)) from None
        except OSError as e:
            raise ApiError(HTTPStatus.INTERNAL_SERVER_ERROR, f"the dialog did not open: {e}") from None

    def _close(self, body: dict) -> dict:
        self.app.close(body.get("folder"))
        return self.app.state()

    def _runs(self, body: dict, at_least: int) -> list[runs.Run]:
        refs = body.get("runs")
        if not isinstance(refs, list) or len(refs) < at_least:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"this needs {at_least} runs or more")
        return [self.app.run(ref) for ref in refs]

    def _replay(self, run: runs.Run) -> tuple[HTTPStatus, str, bytes]:
        """The run's replay.bin (docs/gui.md, section 6.11). The page reads it whole."""
        try:
            return HTTPStatus.OK, "application/octet-stream", runs.replay_bytes(run)
        except LookupError as e:
            raise ApiError(HTTPStatus.NOT_FOUND, str(e)) from None
        except ValueError as e:
            raise ApiError(HTTPStatus.CONFLICT, str(e)) from None

    def _inspect(self, body: dict) -> dict:
        """The inspection of an asset. 404 when a run's file is not found: the page then asks the user for it."""
        try:
            return self.app.inspector.inspect(body, self.app.settings())
        except inspector.NoRunFileError as e:
            raise ApiError(HTTPStatus.NOT_FOUND, str(e)) from None

    def _render_meshes(self, mesh_id: str) -> tuple[HTTPStatus, str, bytes]:
        """The render meshes of an inspection the server keeps (docs/gui.md, section 6.6). The page reads them whole."""
        try:
            return HTTPStatus.OK, "application/octet-stream", self.app.inspector.render_meshes(mesh_id)
        except (KeyError, OSError):
            raise ApiError(HTTPStatus.NOT_FOUND, "no render meshes of this inspection: inspect again") from None

    def _report(self, body: dict) -> tuple[HTTPStatus, str, str]:
        chosen = self._runs(body, at_least=1)
        full_paths = bool(body.get("full_paths", False))
        if body.get("format") == "csv":
            return HTTPStatus.OK, "text/csv; charset=utf-8", report.to_csv(chosen, full_paths)
        title = str(body.get("title") or "proofmass-check results")
        return HTTPStatus.OK, "text/html; charset=utf-8", report.to_html(chosen, title, full_paths)

    def _settings(self) -> dict:
        found = self.app.settings()
        return {
            "pythons": found.pythons,
            "workspace": found.workspace,
            "workspace_for_session": self.app.workspace is not None,
            "file": str(self.app.settings_path),
            "version": __version__,
            "engines": [
                {
                    "name": name,
                    "needs": needs,
                    "python": found.python(name),
                    # the variable the Python comes from, when the settings file sets none
                    "env": (
                        gui_settings.PYTHON_ENV[name]
                        if not found.pythons.get(name) and gui_settings.env_python(name)
                        else None
                    ),
                }
                for name, (_, needs) in engines.ENGINES.items()
            ],
            # what a new batch offers: each profile with the checks it needs (docs/spec.md, section 8)
            "profiles": [{"name": name, "checks": list(acceptance.required([name]))} for name in acceptance.PROFILES],
        }

    def _save_settings(self, body: dict) -> dict:
        """Save the Pythons, and the workspace unless --workspace gave this session its own: that one stays out
        of the file, and the file keeps the workspace it had."""
        pythons = body.get("pythons", {})
        if not isinstance(pythons, dict) or not set(pythons) <= set(engines.ENGINES):
            raise ApiError(HTTPStatus.BAD_REQUEST, f"a Python is set for one of {', '.join(engines.ENGINES)}")
        with self.app.settings_lock:
            found = gui_settings.load(self.app.settings_path)
            found.pythons = {k: str(v).strip().strip('"') for k, v in pythons.items() if str(v).strip()}
            if self.app.workspace is None:
                workspace = str(body.get("workspace", found.workspace)).strip().strip('"')
                if not workspace:
                    raise ApiError(HTTPStatus.BAD_REQUEST, "give the workspace folder")
                found.workspace = workspace
            try:
                gui_settings.save(found, self.app.settings_path)
            except gui_settings.SettingsError as e:
                raise ApiError(HTTPStatus.CONFLICT, str(e)) from None
        return self._settings()

    def _check_python(self, body: dict) -> dict:
        """Whether an engine's Python runs proofmass-check and has the engine, their versions, and whether that
        proofmass-check is the GUI's version."""
        engine = body.get("engine")
        if engine not in engines.ENGINES:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"no engine {engine}")
        python = self.app.settings().python(engine)
        ok, text = gui_settings.check_python(python)
        same = ok and text.split()[1:2] == [__version__]  # it prints "proofmass-check 0.2.0 (spec 0.3)"
        versions = gui_settings.engine_versions(python, engine) if ok else {}
        missing = [name for name, found in versions.items() if found is None]
        if missing:
            ok, text = False, f"{text}, but this Python has no {' and no '.join(missing)}"
        return {
            "engine": engine,
            "ok": ok,
            "text": text,
            "engine_versions": {name: found for name, found in versions.items() if found},
            "same_version": same,
            "version": __version__,
        }

    def _batch(self, folder: Path) -> dict:
        """A batch's state, and the ID of its folder among the open folders, for its matrix."""
        found = self.app.batches.state(folder)
        return found | {"folder": self.app.batch_folder(found)}

    def _batches(self) -> list[dict]:
        """Every batch. The open folders of batches are read again when an asset ended, for the list of folders."""
        found = self.app.batches.batches()
        for batch in found:
            self.app.batch_folder(batch, only_open=True)
        return found

    def _cancel(self, body: dict) -> dict:
        folder = self.app.batches.folder(body.get("id"))
        self.app.batches.cancel(folder, body.get("run") or None)
        return self._batch(folder)

    # --- answers

    def _static(self, path: str) -> None:
        name = "index.html" if path == "/" else path.lstrip("/")
        file = STATIC / name
        # Only the files directly in static/, and the fonts: no other name with a "/" or ".." is served.
        inside = "/" not in name or FONT.fullmatch(name)
        if not inside or "\\" in name or file.suffix not in TYPES or not file.is_file():
            return self._send_json(HTTPStatus.NOT_FOUND, {"error": f"no file {path}"})
        body = file.read_bytes()
        if name == "index.html":
            body = body.replace(b"<!--logo-->", brand.logo().encode("utf-8"))
        self._send(HTTPStatus.OK, TYPES[file.suffix], body)

    def _send_json(self, status: HTTPStatus, payload) -> None:
        body = json.dumps(runs.finite_json(payload), allow_nan=False).encode("utf-8")
        self._send(status, "application/json", body)

    def _send(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)


def _one(query: dict, name: str) -> str:
    """One value of a URL's query, or "" when it has none."""
    return query.get(name, [""])[0]


def is_loopback(host: str) -> bool:
    """Whether only this machine can reach an address."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:  # a host name
        return False


class PageServer(ThreadingHTTPServer):
    """A browser asks for all the files of a page at once. Python lets only 5 connections wait, and Windows refuses the
    next one, so on a busy computer the page could come without a style or a script."""

    request_queue_size = 128


def make_server(app: App, port: int = 0, host: str = LOOPBACK) -> ThreadingHTTPServer:
    """A server on host (127.0.0.1 unless a container needs another address). Port 0 takes a free port.

    Whatever the address, the server answers only requests whose Host is 127.0.0.1 or localhost with its
    own port: a container must publish the same port it listens on.
    """
    handler = type("AppHandler", (Handler,), {"app": app})
    server = PageServer((host, port), handler)
    server.daemon_threads = True
    return server


def serve(
    folders: list[Path], port: int = 0, open_browser: bool = True, workspace: Path | None = None, host: str = LOOPBACK
) -> int:
    """Open the folders, serve the page until Ctrl+C, and give the exit status.

    When the server stops, it stops the worker that runs, so no engine runs on without the GUI.
    """
    app = App(
        secrets.token_urlsafe(24),
        workspace=workspace.resolve() if workspace else None,
        can_pick=is_loopback(host) and picker.available(),
    )
    for folder in folders:
        app.open(folder)
    server = make_server(app, port, host)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/?token={app.token}"
    print(f"proofmass-check GUI: {url}\nWorkspace: {app.settings().workspace}\nPress Ctrl+C to stop.", flush=True)
    if not is_loopback(host):
        print(
            f"It listens on {host}: in a container, publish port {port} as the same port on the host's 127.0.0.1 "
            f"(docker run -p 127.0.0.1:{port}:{port}). Outside a container, other machines can reach it "
            "(docs/gui.md, section 4.2).",
            flush=True,
        )
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.batches.stop()
        server.server_close()
    return 0
