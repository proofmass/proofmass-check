# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""Results files for the GUI's tests, written by hand in the form report.py gives them."""

import json
from pathlib import Path


def results(
    asset="arm",
    engine="physx",
    sha="a" * 64,
    verdicts=None,
    details=None,
    measurements=None,
    tool="0.2.0",
    spec="0.3",
    notes=(),
    file=None,
    engine_cannot_run=None,
    wheels_without_mobile=None,
    gripper_without_site=None,
    wheels_without_force_limit=None,
    bodies_of_one_density=None,
    scenarios=None,
    layers_sha=None,
    na_reasons=None,
    acceptance=None,
) -> dict:
    """A results file. verdicts: {check ID: verdict}. measurements: {check or scenario ID: [measurement, ...]}.

    scenarios: {scenario ID: verdict}, of a run with --scenarios; None leaves the field out.
    engine_cannot_run: left out by default, as tool 0.3.0 and older leave it out.
    layers_sha: asset.layers_sha256, of one layer; None leaves it out, as tool 0.12.0 and older leave it out.
    na_reasons: {check ID: na_reason} of N/A checks; acceptance: the field of a run with --accept."""
    verdicts = verdicts or {"LOAD": "PASS", "HOLD": "PASS"}

    def listed(found):
        out = []
        for check_id, verdict in found.items():
            check = {
                "id": check_id,
                "title": f"the title of {check_id}",
                "verdict": verdict,
                "detail": (details or {}).get(check_id, f"the detail of {check_id}"),
            }
            if na_reasons and check_id in na_reasons:
                check["na_reason"] = na_reasons[check_id]
            if measurements and check_id in measurements:
                check["measurements"] = measurements[check_id]
            out.append(check)
        return out

    checks = listed(verdicts)
    data = {
        "schema_version": 1,
        "tool": {"name": "proofmass-check", "version": tool},
        "spec_version": spec,
        "asset": {"file": file or f"C:\\Users\\someone\\assets\\{asset}.usda", "sha256": sha, "name": "root"}
        | _layers(asset, sha, layers_sha),
        "engine": {"name": engine, "versions": {"isaacsim": "6.1.0.0"} if engine == "physx" else {}},
        "settings": {"settle_s": 1.5, "linear_tol": 0.002, "angular_tol": 0.0087, "random_poses": 50, "floor": 0.0},
        "notes": list(notes),
        "checks": checks,
        "passed": all(v != "FAIL" for v in [*verdicts.values(), *(scenarios or {}).values()]),
        "seconds": 12.5,
    }
    if scenarios is not None:
        data["scenarios"] = listed(scenarios)
    lists = {
        "engine_cannot_run": engine_cannot_run,
        "gripper_without_site": gripper_without_site,
        "wheels_without_mobile": wheels_without_mobile,
        "wheels_without_force_limit": wheels_without_force_limit,
        "bodies_of_one_density": bodies_of_one_density,
    }
    data |= {name: list(found) for name, found in lists.items() if found is not None}
    if acceptance is not None:
        data["acceptance"] = acceptance
    return data


def _layers(asset: str, sha: str, layers_sha: str | None) -> dict:
    """asset.layers_sha256 and asset.layers of an asset of one layer, or nothing, as tool 0.12.0 and older."""
    if layers_sha is None:
        return {}
    return {"layers_sha256": layers_sha, "layers": [{"path": f"{asset}.usda", "sha256": sha}]}


def error_results(asset="arm", engine="physx", sha="b" * 64) -> dict:
    """A results file of a run that stopped with an error, as report.error_dict() gives it."""
    return {
        "schema_version": 1,
        "tool": {"name": "proofmass-check", "version": "0.2.0"},
        "spec_version": "0.3",
        "asset": {"file": f"/home/someone/{asset}.usda", "sha256": sha},
        "engine": {"name": engine},
        "error": "Traceback (most recent call last):\nRuntimeError: the engine stopped",
        "passed": False,
    }


def measured(subject, value, limit, ok, case="", quantity="error", unit="rad", bound="max") -> dict:
    return {
        "subject": subject,
        "case": case,
        "quantity": quantity,
        "value": value,
        "limit": limit,
        "bound": bound,
        "unit": unit,
        "ok": ok,
    }


def write(folder: Path, name: str, data) -> Path:
    """Write data (a dict, or text as it is) to folder/name, and give the path."""
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path
