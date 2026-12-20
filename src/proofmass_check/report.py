# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""results.json: what a run found, with every version needed to repeat it.

results.schema.json describes the file. Raise SCHEMA_VERSION when a field changes meaning or goes
away; a new optional field does not need it.
"""

import hashlib
import json
import math
import os
from pathlib import Path

from proofmass_check import __version__
from proofmass_check.acceptance import Acceptance
from proofmass_check.checks import CheckResult, Measurement
from proofmass_check.rules import SPEC_VERSION
from proofmass_check.runner import Run
from proofmass_check.scenarios import ScenarioResult

SCHEMA_VERSION = 1


def sha256(file: str | Path) -> str:
    """The SHA-256 of one file. asset.sha256 is the root file's: layers it references are not in it."""
    digest = hashlib.sha256()
    with open(file, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def layers(file: str | Path) -> dict:
    """asset.layers and asset.layers_sha256: the SHA-256 of each file of the asset's layers, and one of them all.

    A path is relative to the folder of the root file, with "/". layers_sha256 is the SHA-256 of the
    lines "<sha256>  <path>\\n", one for each file, sorted by path: the lines that sha256sum --text prints.
    So two versions of an asset whose root files are the same and whose payloads differ get
    different hashes. An empty dict when the layers cannot be read: then results.json has neither.
    """
    from proofmass_check import usd_reader  # it imports pxr, which Isaac Sim gives only after it starts

    folder = os.path.dirname(os.path.abspath(file))
    try:
        found = sorted((_relative(f, folder), sha256(f)) for f in usd_reader.layer_files(file))
    except (usd_reader.AssetError, OSError):  # not USD, a layer that does not parse, or one not on disk
        return {}
    text = "".join(f"{digest}  {path}\n" for path, digest in found)
    return {
        "layers_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "layers": [{"path": path, "sha256": digest} for path, digest in found],
    }


def _relative(file: Path, folder: str) -> str:
    """The file's path from folder, with "/". Its full path when it is on another drive."""
    try:
        path = os.path.relpath(file, folder)
    except ValueError:
        path = os.path.abspath(file)
    return path.replace(os.sep, "/")


def header(file: str | Path, engine: str) -> dict:
    """The fields every results.json has, also one written after an error."""
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "proofmass-check", "version": __version__},
        "spec_version": SPEC_VERSION,
        "asset": {"file": str(file), "sha256": sha256(file)} | layers(file),
        "engine": {"name": engine},
    }


def to_dict(run: Run, accepted: Acceptance | None = None) -> dict:
    """accepted: what the run covered of its profiles' checks, in a run with --accept (docs/spec.md, section 8)."""
    data = header(run.asset.file, run.engine)
    data["asset"] |= {"name": run.asset.name, "variants": dict(run.asset.variants)}
    data["engine"]["versions"] = run.engine_version
    s = run.settings
    data["settings"] = {
        "settle_s": s.settle_s,
        "linear_tol": s.linear_tol,
        "angular_tol": s.angular_tol,
        "random_poses": s.random_poses,
        "floor": run.floor,
    }
    data["notes"] = list(run.notes)
    data["engine_cannot_run"] = list(run.engine_cannot_run)
    data["gripper_without_site"] = list(run.gripper_without_site)
    data["wheels_without_mobile"] = list(run.wheels_without_mobile)
    data["wheels_without_force_limit"] = list(run.wheels_without_force_limit)
    data["bodies_of_one_density"] = list(run.bodies_of_one_density)
    data["checks"] = [_check(r) for r in run.results]
    if run.scenarios is not None:
        data["scenarios"] = [_check(r) for r in run.scenarios]
    data["passed"] = run.passed
    if accepted is not None:
        data["acceptance"] = _acceptance(accepted)
    data["seconds"] = run.seconds
    return data


def _acceptance(accepted: Acceptance) -> dict:
    requirements = []
    for r in accepted.requirements:
        requirement = {"id": r.id, "status": r.status}
        if r.na_reason:  # a gap's
            requirement["na_reason"] = r.na_reason
        if r.status == "gap":
            requirement["detail"] = r.detail
        requirements.append(requirement)
    return {"profiles": list(accepted.profiles), "status": accepted.status, "requirements": requirements}


def _check(result: CheckResult | ScenarioResult) -> dict:
    data = {"id": result.id, "title": result.title, "verdict": result.verdict, "detail": result.detail}
    if result.verdict == "N/A" and result.na_reason:
        data["na_reason"] = result.na_reason
    if result.measurements:
        data["measurements"] = [_measurement(m) for m in result.measurements]
    return data


def _measurement(m: Measurement) -> dict:
    return {
        "subject": m.subject,
        "case": m.case,
        "quantity": m.quantity,
        "value": _finite_or_none(m.value),
        "limit": _finite_or_none(m.limit),
        "bound": m.bound,
        "unit": m.unit,
        "ok": bool(m.ok),
    }


def _finite_or_none(value: float | None) -> float | None:
    """The value, or None (null in JSON) when it is not a finite number.

    JSON has no NaN or infinity, and an engine that blows up gives them. The check's detail says what
    happened.
    """
    if value is None or not math.isfinite(value):
        return None
    return value if isinstance(value, int) else float(value)  # a count stays a whole number


def error_dict(file: str | Path, engine: str, error: str) -> dict:
    """results.json for a run that stopped with an error."""
    return header(file, engine) | {"error": error, "passed": False}


def write(data: dict, folder: str | Path) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "results.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path
