# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""A dialog of the operating system to choose a folder or a file for a path field of the page (docs/gui.md,
section 4.4).

A browser never gives a page the full path of a folder the user chooses, so the server opens the dialog: it
runs on the user's own computer. The dialog runs in a Python process of its own, with tkinter, so it has a
main thread of its own and the server goes on answering. The server offers it only when it listens on a
loopback address and tkinter can open a window: a server in a container has no screen.
"""

import importlib.util
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

WAIT_SECONDS = 600  # a dialog open longer than this is closed, and the field keeps its text
# kind: (a folder, not a file; the dialog's title; the types of file it lists)
DIALOGS = {
    "folder": (True, "Choose a folder", []),
    "usd": (False, "Choose a USD file", [["USD files", "*.usd *.usda *.usdc *.usdz"], ["All files", "*"]]),
    "python": (
        False,
        "Choose the Python of the engine",
        [["Python", "python*.exe"], ["All files", "*"]] if sys.platform == "win32" else [],
    ),
}
# Run as `python -I -c SCRIPT REQUEST`. It prints the path chosen as JSON, "" when the user cancels.
# -topmost puts the dialog in front of the browser, which has the focus when the user clicks.
SCRIPT = """
import json, sys, tkinter
from tkinter import filedialog
ask = json.loads(sys.argv[1])
root = tkinter.Tk()
root.withdraw()
root.attributes("-topmost", True)
root.update()
options = {"parent": root, "title": ask["title"], "initialdir": ask["start"]}
if ask["folder"]:
    path = filedialog.askdirectory(mustexist=True, **options)
else:
    path = filedialog.askopenfilename(filetypes=[tuple(t) for t in ask["types"]] or [("All files", "*")], **options)
root.destroy()
print(json.dumps(path or ""))
"""

_open = threading.Lock()  # one dialog at a time: a second click finds the first one open


class BusyError(Exception):
    """A dialog is open already."""


def available() -> bool:
    """Whether this Python has tkinter and a screen to open a window on."""
    if importlib.util.find_spec("tkinter") is None or importlib.util.find_spec("_tkinter") is None:
        return False
    return sys.platform in ("win32", "darwin") or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def start_folder(text: str) -> str:
    """Where the dialog opens: the folder a field names, the folder of the file it names, else the home folder."""
    path = Path(text.strip().strip('"')) if text.strip() else None
    if path is not None and path.is_dir():
        return str(path)
    if path is not None and path.parent.is_dir() and path.parent != Path("."):
        return str(path.parent)
    return str(Path.home())


def pick(kind: str, start: str = "") -> str | None:
    """Open the dialog of a kind of DIALOGS, and give the path the user chose, or None when they cancelled.

    It waits until the user closes the dialog. Raises BusyError while another dialog is open, and OSError when
    the dialog did not open.
    """
    folder, title, types = DIALOGS[kind]
    ask = {"folder": folder, "title": title, "types": types, "start": start_folder(start)}
    if not _open.acquire(blocking=False):
        raise BusyError("a dialog is open already: it can be behind the browser")
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-c", SCRIPT, json.dumps(ask)],
            capture_output=True,
            text=True,
            timeout=WAIT_SECONDS,
            stdin=subprocess.DEVNULL,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except subprocess.TimeoutExpired:
        return None
    finally:
        _open.release()
    lines = done.stdout.strip().splitlines()
    if done.returncode != 0 or not lines:
        why = done.stderr.strip().splitlines()
        raise OSError(why[-1] if why else f"exit status {done.returncode}")
    path = json.loads(lines[-1])
    return str(Path(path)) if path else None
