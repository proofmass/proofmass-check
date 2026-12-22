# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""Results files in a folder: find them, summarize them, and compare them.

A results file is a JSON file that proofmass-check wrote: its `tool.name` is "proofmass-check".
Its file name does not matter, because people rename them (physx_results.json, for example).

The GUI never reads numbers from the detail text of a check. That text is for people, and its
wording changes between versions. Numbers come only from `measurements` (docs/gui.md, section 5.1),
and a run without them shows its detail text only.

A run with --scenarios also has `scenarios` (spec.md, section 7). Their verdicts and measurements count as a
check's do: in the matrix, the number of failures and the comparisons. The page of a run shows them apart.
"""

import json
import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from proofmass_check import replay
from proofmass_check.checks import TITLES as CHECK_TITLES
from proofmass_check.scenarios import TITLES as SCENARIO_TITLES

SCHEMA_VERSION = 1  # the version of results.json this GUI reads
MAX_BYTES = 2_000_000  # a results file has a few kB to about 100 kB, so a larger JSON file is something else
MAX_REPLAY_BYTES = 512_000_000  # a replay of the G2 has about 18 MB (docs/gui.md, section 5.5)
MAX_FILES = 5000  # the most JSON files read in one folder, so that opening a large folder by mistake ends
SETTINGS_NOTE = "settings differ from the spec"  # runner.py starts each note about a changed setting so
SPEC_URL = "https://github.com/proofmass/proofmass-check/blob/v{version}/docs/spec.md"
TITLES = CHECK_TITLES | SCENARIO_TITLES  # what each check and scenario does, in the order a run reports them


@dataclass(frozen=True)
class Run:
    id: str  # the file's path below its folder, with "/"
    path: Path
    data: dict


@dataclass
class Folder:
    path: Path
    runs: list[Run] = field(default_factory=list)
    problems: list[tuple[str, str]] = field(default_factory=list)  # (file, why it was not read)
    truncated: bool = False  # the folder has more than MAX_FILES JSON files, and the rest were not read

    def run(self, run_id: str) -> Run:
        for run in self.runs:
            if run.id == run_id:
                return run
        raise KeyError(run_id)


# --- reading


def scan(folder: str | Path) -> Folder:
    """Every results file in a folder and the folders below it, in path order.

    Folders whose names start with "." are not read: they hold tools (.git, .venv), not results.
    """
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise NotADirectoryError(f"no folder {folder}")
    result = Folder(folder)
    count = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "node_modules")
        for name in sorted(files):
            if not name.lower().endswith(".json"):
                continue
            count += 1
            if count > MAX_FILES:
                result.truncated = True
                return result
            path = Path(root) / name
            file_id = path.relative_to(folder).as_posix()
            data, why = read(path)
            if data is not None:
                result.runs.append(Run(file_id, path, data))
            elif why:
                result.problems.append((file_id, why))
    return result


def read(path: Path) -> tuple[dict | None, str | None]:
    """The results in a file, or None and why not.

    A JSON file that holds no results gives (None, None): a folder of results also holds other JSON
    files, such as a validator's report or what `inspect --out` writes, and they are not a problem.
    """
    try:
        if path.stat().st_size > MAX_BYTES:
            return None, (f"larger than {MAX_BYTES // 1_000_000} MB" if path.name == "results.json" else None)
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        return None, f"cannot read it: {e.strerror}"
    except UnicodeDecodeError:
        return None, None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return None, (f"not valid JSON: {e.msg}, line {e.lineno}" if '"proofmass-check"' in text else None)
    tool = data.get("tool") if isinstance(data, dict) else None
    if not isinstance(tool, dict) or tool.get("name") != "proofmass-check" or "schema_version" not in data:
        return None, None  # every results file has a schema_version, and only they have one
    if data.get("schema_version") != SCHEMA_VERSION:
        return None, f"schema_version {data.get('schema_version')}: this GUI reads version {SCHEMA_VERSION}"
    missing = _missing_fields(data)
    if missing:
        return None, f"not a complete results file: no {missing}"
    return data, None


def _missing_fields(data: dict) -> str | None:
    """The first required field of results.schema.json that the data does not have, or None."""
    for name in ("spec_version", "passed"):
        if name not in data:
            return name
    for parent, names in (("tool", ("version",)), ("asset", ("file", "sha256")), ("engine", ("name",))):
        if not isinstance(data.get(parent), dict):
            return parent
        for name in names:
            if name not in data[parent]:
                return f"{parent}.{name}"
    for name in ("checks", "scenarios"):
        for check in data.get(name) or []:
            if not isinstance(check, dict) or not {"id", "verdict", "detail"} <= check.keys():
                return f"id, verdict or detail in {name}"
    return None


def results(data: dict) -> list[dict]:
    """The checks of a run, then its scenarios: a run without --scenarios has none."""
    return [*data.get("checks", []), *(data.get("scenarios") or [])]


# --- what the page shows


def asset_label(file: str) -> str:
    """The asset's root file name without its extension. results.json can come from Windows or Linux."""
    name = re.split(r"[\\/]", file)[-1]
    return name.rsplit(".", 1)[0] if "." in name else name


def check_order(ids) -> list[str]:
    """Check and scenario IDs in the order a run reports them. An ID this version does not know comes last."""
    ids = list(dict.fromkeys(ids))
    return [i for i in TITLES if i in ids] + [i for i in ids if i not in TITLES]


def summary(run: Run) -> dict:
    """What the list of runs and the matrix need from a run."""
    data = run.data
    checks = results(data)
    found = [measurement(m, c["id"]) for c in checks for m in c.get("measurements", [])]
    margins = [m["margin"] for m in found if m["margin"] is not None]
    return {
        "id": run.id,
        "asset": asset_label(data["asset"]["file"]),
        "asset_name": data["asset"].get("name"),
        "file": data["asset"]["file"],
        "sha256": data["asset"]["sha256"],
        "layers_sha256": data["asset"].get("layers_sha256"),  # tool 0.12.0 and older do not write it
        "variants": data["asset"].get("variants", {}),
        "engine": data["engine"]["name"],
        "engine_versions": data["engine"].get("versions", {}),
        "tool_version": data["tool"]["version"],
        "spec_version": data["spec_version"],
        "spec_url": SPEC_URL.format(version=data["tool"]["version"]),
        "passed": bool(data["passed"]),
        "error": data.get("error"),
        "seconds": data.get("seconds"),
        "verdicts": {c["id"]: c["verdict"] for c in checks},
        "details": {c["id"]: c["detail"] for c in checks},
        "failed": sum(c["verdict"] == "FAIL" for c in checks),
        "settings_differ": any(str(n).startswith(SETTINGS_NOTE) for n in data.get("notes", [])),
        "engine_cannot_run": list(data.get("engine_cannot_run", [])),  # tool 0.3.0 and older do not write it
        "gripper_without_site": list(data.get("gripper_without_site", [])),  # tool 0.3.3 and older do not
        "wheels_without_mobile": list(data.get("wheels_without_mobile", [])),  # tool 0.3.2 and older do not
        "wheels_without_force_limit": list(data.get("wheels_without_force_limit", [])),  # tool 0.6.0 and older do not
        "bodies_of_one_density": list(data.get("bodies_of_one_density", [])),  # tool 0.11.0 and older do not
        "acceptance": data.get("acceptance"),  # only a run with --accept has it; tool 0.16.0 and older do not
        "measured": bool(found),
        "worst_margin": max(margins) if margins else None,
    }


def details(run: Run) -> dict:
    """Everything the page of one run shows: the summary, settings, notes, checks, scenarios and measurements."""
    data = run.data
    checks = _listed(data.get("checks", []))
    scenarios = _listed(data.get("scenarios") or [])
    measured = [m for c in checks + scenarios for m in c["measurements"]]
    return summary(run) | {
        "layers": list(data["asset"].get("layers", [])),
        "settings": data.get("settings", {}),
        "notes": list(data.get("notes", [])),
        "checks": checks,
        "scenarios": scenarios,
        "measurements": sorted(measured, key=_worst_first),
        "replay": replay_path(run) is not None,
    }


def _listed(found: list[dict]) -> list[dict]:
    """Checks or scenarios as the page of a run lists them, in the order a run reports them."""
    by_id = {c["id"]: c for c in found}
    return [
        {
            "id": check_id,
            "title": by_id[check_id].get("title") or TITLES.get(check_id, ""),
            "verdict": by_id[check_id]["verdict"],
            "detail": by_id[check_id]["detail"],
            "na_reason": by_id[check_id].get("na_reason"),  # an N/A's code; tool 0.16.0 and older do not write it
            "measurements": [measurement(m, check_id) for m in by_id[check_id].get("measurements", [])],
        }
        for check_id in check_order(by_id)
    ]


def replay_path(run: Run) -> Path | None:
    """The replay file that results.json names, when it is there (docs/gui.md, section 5.5).

    The name must be a file name only, in the folder of the results file: a name with a folder or ".."
    in it is not read.
    """
    named = run.data.get("replay")
    name = named.get("file") if isinstance(named, dict) else None
    if not isinstance(name, str) or name in ("", ".", "..") or "/" in name or "\\" in name or Path(name).name != name:
        return None
    path = run.path.parent / name
    return path if path.is_file() else None


def replay_bytes(run: Run) -> bytes:
    """The replay of a run, as its file holds it.

    LookupError when the run has none. ValueError when the file is too large, is not a replay this
    version reads, or is from another run: its id is not the one in results.json.
    """
    path = replay_path(run)
    if path is None:
        raise LookupError("this run has no replay: run it with --replay")
    if path.stat().st_size > MAX_REPLAY_BYTES:
        raise ValueError(f"the replay is larger than {MAX_REPLAY_BYTES // 1_000_000} MB")
    data = path.read_bytes()
    if replay.header(data).get("id") != run.data["replay"].get("id"):
        raise ValueError(f"{path.name} is from another run: its id is not the one in the results file")
    return data


def _worst_first(m: dict):
    return (m["ok"], -(m["margin"] if m["margin"] is not None else -1.0))


def measurement(m: dict, check_id: str) -> dict:
    """One measurement with its margin, and its value and limit as the page shows them."""
    value, limit, bound = m.get("value"), m.get("limit"), m.get("bound", "max")
    unit, ok = str(m.get("unit", "1")), bool(m.get("ok", False))
    shown_value, shown_limit, shown_unit = shown_pair(value, limit, unit, ok)
    return {
        "check": check_id,
        "subject": str(m.get("subject", "")),
        "case": str(m.get("case", "")),
        "quantity": str(m.get("quantity", "")),
        "value": value,
        "limit": limit,
        "bound": bound,
        "unit": unit,
        "ok": ok,
        "margin": margin(value, limit, bound),
        "shown_value": shown_value,
        "shown_limit": shown_limit,
        "shown_unit": shown_unit,
    }


def margin(value, limit, bound: str = "max") -> float | None:
    """How much of its limit a measurement uses: above 1, it is past the limit.

    For a lower bound ("min"), it is limit / value. None when the ratio has no meaning: no limit, a
    limit of 0, a value that is not a finite number, or nothing at all against a lower bound.
    """
    if not (_finite(value) and _finite(limit)) or limit == 0:
        return None
    if bound == "min":
        return limit / value if value > 0 else None
    return abs(value) / abs(limit)


def shown(value, unit: str, extra_digits: int = 0) -> tuple[str, str]:
    """A value and its unit as the page shows them: degrees and millimetres, as spec.md section 1 says.

    The digits are those of the detail text (checks/text.py): 0.001 deg and 0.01 mm.
    """
    if not _finite(value):
        return ("" if value is None else str(value)), _SHOWN_UNITS.get(unit, unit)
    if unit == "rad":
        return f"{math.degrees(value):.{3 + extra_digits}f}", "deg"
    if unit == "m":
        return f"{value * 1000:.{2 + extra_digits}f}", "mm"
    if unit == "rad/s":
        return format(math.degrees(value), f".{3 + extra_digits}g"), "deg/s"
    return format(value, f".{4 + extra_digits}g"), _SHOWN_UNITS.get(unit, unit)


_SHOWN_UNITS = {"rad": "deg", "m": "mm", "rad/s": "deg/s", "1": ""}


def shown_pair(value, limit, unit: str, ok: bool) -> tuple[str, str, str]:
    """A value and its limit as text, in one unit.

    A failing value gets more digits until it differs from its limit, so that rounding never shows a
    value that fails as equal to its limit.
    """
    for extra in range(7):
        shown_value, shown_unit = shown(value, unit, extra)
        shown_limit = shown(limit, unit, extra)[0] if limit is not None else ""
        if ok or shown_value != shown_limit:
            break
    return shown_value, shown_limit, shown_unit


def _finite(x) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x)


# --- comparing


def same_asset(a: dict, b: dict) -> bool:
    """Whether two results files are of one asset: the same SHA-256 of all its layers (spec.md, section 6).

    Results of tool 0.12.0 and older have only the SHA-256 of the root file: a pair with one of
    them is matched by that, which does not tell apart versions whose payloads differ.
    """
    if "layers_sha256" in a["asset"] and "layers_sha256" in b["asset"]:
        return a["asset"]["layers_sha256"] == b["asset"]["layers_sha256"]
    return a["asset"]["sha256"] == b["asset"]["sha256"]


def _differ_in(runs: list[Run]) -> list[str]:
    """What the runs of a comparison do not share, apart from the asset and the spec version, in words.

    With two of these or more, a different result does not show which of them made it. Only the runs that
    record a value count: a run that stopped with an error has no variants or settings, and an older tool
    version can lack a setting.
    """

    def differs(values) -> bool:
        known = [v for v in values if v is not None]
        return any(v != known[0] for v in known)

    data = [r.data for r in runs]
    settings = [d.get("settings", {}) for d in data]
    # floor is None in a run with no floor, so a missing setting is told apart from it
    changed = [k for k in dict.fromkeys(k for s in settings for k in s) if differs([s[k]] for s in settings if k in s)]
    found = {
        "the engine": differs(d["engine"]["name"] for d in data),
        "the variants": differs(d["asset"].get("variants") for d in data),
        f"the settings ({', '.join(changed)})": bool(changed),
        "the version of proofmass-check": differs(d["tool"]["version"] for d in data),
    }
    return [name for name, differ in found.items() if differ]


def compare(runs: list[Run]) -> dict:
    """Two or more runs side by side: the verdicts of their checks and scenarios, and their measurements.

    Differences are marked only between runs of one spec version: spec.md says that results of
    different spec versions are not compared.
    """
    same_spec = len({r.data["spec_version"] for r in runs}) == 1
    by_run = [{c["id"]: c for c in results(r.data)} for r in runs]
    rows = []
    for check_id in check_order(i for checks in by_run for i in checks):
        cells = [checks.get(check_id) for checks in by_run]
        verdicts = [c["verdict"] if c else None for c in cells]
        rows.append(
            {
                "id": check_id,
                "title": TITLES.get(check_id, ""),
                "scenario": check_id in SCENARIO_TITLES,
                "cells": [{"verdict": c["verdict"], "detail": c["detail"]} if c else None for c in cells],
                "counts": dict(Counter(v for v in verdicts if v)),
                "differs": same_spec and len(set(verdicts)) > 1,
            }
        )
    return {
        "runs": [summary(r) for r in runs],
        "same_asset": all(same_asset(a.data, b.data) for a, b in combinations(runs, 2)),
        "by_layers": all("layers_sha256" in r.data["asset"] for r in runs),  # else some by the root file
        "same_spec": same_spec,
        "differ_in": _differ_in(runs),
        "checks": rows,
        "measurements": _compare_measurements(by_run, same_spec),
    }


def _compare_measurements(by_run: list[dict], same_spec: bool) -> list[dict]:
    """Measurements of the same check, subject, case and quantity, one row for each."""
    rows: dict[tuple, list] = {}
    for i, checks in enumerate(by_run):
        for check_id, check in checks.items():
            for m in check.get("measurements", []):
                found = measurement(m, check_id)
                key = (check_id, found["subject"], found["case"], found["quantity"])
                rows.setdefault(key, [None] * len(by_run))[i] = found
    result = []
    for (check_id, subject, case, quantity), cells in rows.items():
        present = [c for c in cells if c is not None]
        values = [c["value"] for c in present if _finite(c["value"])]
        unit = present[0]["unit"]
        result.append(
            {
                "check": check_id,
                "subject": subject,
                "case": case,
                "quantity": quantity,
                "cells": cells,
                "lowest": shown(min(values), unit)[0] if values else "",
                "highest": shown(max(values), unit)[0] if values else "",
                "shown_unit": shown(0.0, unit)[1],
                "differs": same_spec and (len(present) < len(cells) or len({c["ok"] for c in present}) > 1),
            }
        )
    return result


def pair_folders(a: Folder, b: Folder) -> dict:
    """The runs of two folders, paired by asset (same_asset).

    A run pairs with a run of the same engine first. When the other folder has one run of that asset
    only, it pairs with that one, whatever its engine, so that a PhysX folder pairs with a Newton one.
    """
    left = list(b.runs)
    pairs, alone_a = [], []
    for run in a.runs:
        same = [r for r in left if same_asset(r.data, run.data)]
        engine = [r for r in same if r.data["engine"]["name"] == run.data["engine"]["name"]]
        match = engine[0] if engine else same[0] if len(same) == 1 else None
        if match is None:
            alone_a.append(run.id)
            continue
        left.remove(match)
        pairs.append({"a": run.id, "b": match.id, "comparison": compare([run, match])})
    return {"pairs": pairs, "only_a": alone_a, "only_b": [r.id for r in left]}


def finite_json(value):
    """The value with every float that is not finite as text, because JSON has no NaN or infinity.

    Python's json module reads and writes NaN, but a browser does not.
    """
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: finite_json(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [finite_json(v) for v in value]
    return value
