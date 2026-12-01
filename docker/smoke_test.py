# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""Run the Docker image without a GPU, as CI does (docs/docker.md, section 5).

    python docker/smoke_test.py proofmass-check:test [--version 0.8.0]

It checks what needs no GPU: the command and its version; inspect on the test arm of
tests/usd_assets.py; that a Newton run stops with its one-line error and status 2 when there is no
GPU; and the GUI through published ports: the page, the API with the token, Newton's Python from the
image, the Host check, and that docker stop ends it cleanly. Newton's checks need a GPU and do not
run here.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TESTS = Path(__file__).resolve().parent.parent / "tests"
PORT = 8765  # the port the image's GUI listens on
OTHER_PORT = 8766  # also published to PORT inside: the Host check must refuse it
PYTHON = "/opt/proofmass/bin/python"
WORKSPACE = "/work"  # the image's workspace (Dockerfile)
WAIT_S = 60  # the most the GUI may take to print its address
STOP_S = 8  # the most docker stop may take; a GUI that ignored the signal would take docker's 10 s

# Runs in the container: the test arm, inspect on it, and a Newton run, which has no GPU there.
INSIDE = """
import json, pathlib, subprocess, sys
sys.path.insert(0, "/tests")
import usd_assets
arm = str(usd_assets.arm(pathlib.Path("/work/arm.usda")))
done = subprocess.run(["proofmass-check", "inspect", arm, "--engine", "newton", "--geometry"],
                      capture_output=True, text=True, check=True)
data = json.loads(done.stdout)
runs = [check["id"] for check in data["plan"] if check["runs"]]
assert data["joints"] and "LOAD" in runs, data
print(f"inspect: {len(data['joints'])} joints, Newton plans {', '.join(runs)}")
done = subprocess.run(["proofmass-check", "run", arm, "--engine", "newton", "--out", "/work/out"],
                      capture_output=True, text=True)
assert done.returncode == 2 and "needs an NVIDIA GPU" in done.stderr, (done.returncode, done.stderr)
print("run --engine newton without a GPU: status 2,", done.stderr.strip().splitlines()[-1])
"""


class ImageError(Exception):
    """A check of the image failed."""


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Docker image without a GPU.")
    parser.add_argument("image", help="the image, for example proofmass-check:test")
    parser.add_argument("--version", help="the version the image must have, for a release tag")
    args = parser.parse_args()
    try:
        command(args.image, args.version)
        inside(args.image)
        gui(args.image)
    except ImageError as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1
    size = docker("image", "inspect", "--format", "{{.Size}}", args.image).strip()
    print(f"passed; the image has {int(size) / 1e9:.1f} GB")
    return 0


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode != 0:
        raise ImageError(f"docker {' '.join(args[:3])} ... failed ({done.returncode}):\n{done.stderr.strip()}")
    return done.stdout


def command(image: str, version: str | None) -> None:
    printed = docker("run", "--rm", image, "proofmass-check", "--version").strip()
    if version and not printed.startswith(f"proofmass-check {version} "):
        raise ImageError(f"the image has {printed!r}, not version {version}")
    print(printed)


def inside(image: str) -> None:
    mount = f"type=bind,source={TESTS},target=/tests,readonly"
    print(docker("run", "--rm", "--mount", mount, image, "python", "-c", INSIDE).strip())


def gui(image: str) -> None:
    name = f"proofmass-check-smoke-{os.getpid()}"
    ports = ["-p", f"127.0.0.1:{PORT}:{PORT}", "-p", f"127.0.0.1:{OTHER_PORT}:{PORT}"]
    docker("run", "--detach", "--name", name, *ports, image)
    try:
        token = _token(name)
        _page_and_api(token)
        _refused(token)
        _stops(name)
    except ImageError:
        print(docker("logs", name), file=sys.stderr)
        raise
    finally:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)


def _token(name: str) -> str:
    """The token from the address the GUI prints, once it prints it."""
    end = time.monotonic() + WAIT_S
    while time.monotonic() < end:
        logs = docker("logs", name)
        found = re.search(rf"http://127\.0\.0\.1:{PORT}/\?token=([\w-]+)", logs)
        if found:
            if "It listens on 0.0.0.0" not in logs:
                raise ImageError("the GUI did not print that it listens on 0.0.0.0")
            print(f"GUI: listens, address printed after {WAIT_S - (end - time.monotonic()):.0f} s")
            return found.group(1)
        time.sleep(1)
    raise ImageError(f"the GUI printed no address in {WAIT_S} s")


def _page_and_api(token: str) -> None:
    base = f"http://127.0.0.1:{PORT}"
    status, body = _request(f"{base}/")
    if status != 200 or b"<html" not in body.lower():
        raise ImageError(f"the page answered {status}")
    settings = _json(*_request(f"{base}/api/settings", token))
    newton = next(e for e in settings["engines"] if e["name"] == "newton")
    if (newton["python"], newton["env"], settings["workspace"]) != (PYTHON, "PROOFMASS_NEWTON_PYTHON", WORKSPACE):
        raise ImageError(f"Newton's Python or the workspace is not the image's: {newton}, {settings['workspace']}")
    checked = _json(*_request(f"{base}/api/check-python", token, {"engine": "newton"}))
    if not (checked["ok"] and checked["same_version"]):
        raise ImageError(f"Newton's Python does not run this proofmass-check: {checked}")
    print(f"GUI: page, settings and Newton's Python from PROOFMASS_NEWTON_PYTHON ({checked['text']})")


def _refused(token: str) -> None:
    """The Host check: only the server's own port, and only 127.0.0.1 or localhost; and the token."""
    for url, host, why in (
        (f"http://127.0.0.1:{OTHER_PORT}/", None, "another published port"),
        (f"http://127.0.0.1:{PORT}/", f"example.com:{PORT}", "another Host"),
        (f"http://127.0.0.1:{PORT}/api/state", None, "no token"),
    ):
        status, _ = _request(url, None, None, host)
        if status != 403:
            raise ImageError(f"{why} got {status}, not 403")
    print("GUI: 403 for another published port, another Host, and no token")


def _stops(name: str) -> None:
    started = time.monotonic()
    docker("stop", name)
    seconds = time.monotonic() - started
    code = docker("inspect", "--format", "{{.State.ExitCode}}", name).strip()
    if code != "0" or seconds > STOP_S:
        raise ImageError(f"docker stop took {seconds:.1f} s and the GUI ended with status {code}")
    print(f"GUI: docker stop ended it in {seconds:.1f} s, status 0")


def _request(url: str, token: str | None = None, body: dict | None = None, host: str | None = None):
    headers = {"X-Token": token} if token else {}
    if host:
        headers["Host"] = host
    data = json.dumps(body).encode() if body is not None else None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # straight to 127.0.0.1
    try:
        with opener.open(urllib.request.Request(url, data, headers), timeout=30) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _json(status: int, body: bytes) -> dict:
    if status != 200:
        raise ImageError(f"the API answered {status}: {body[:200]!r}")
    return json.loads(body)


if __name__ == "__main__":
    sys.exit(main())
