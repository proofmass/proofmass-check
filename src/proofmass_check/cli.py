# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The command line.

    proofmass-check run asset.usd --engine physx
    proofmass-check run a.usd b.usd --engine newton --out results --events progress.jsonl
    proofmass-check run robot.usd --engine newton --accept mobile-robot --strict
    proofmass-check list-checks
    proofmass-check gui folder-with-results

Exit status: 0 when no check failed, 1 when a check failed, 2 when the run could not finish. With --strict,
also 1 when a run passed without covering every check its profiles need (docs/spec.md, section 8).
"""

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

from proofmass_check import __version__, acceptance, engines, replay, report
from proofmass_check.checks import TITLES
from proofmass_check.events import Events, asset_events
from proofmass_check.rules import SETTLE_S, SPEC_VERSION, Settings
from proofmass_check.scenarios import TITLES as SCENARIO_TITLES

PASSED, FAILED, ERROR = 0, 1, 2


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if getattr(args, "strict", False) and not args.accept:
        parser.error("--strict needs --accept: without a profile, no check is needed")
    return args.func(args)


def _profiles(text: str) -> tuple[str, ...]:
    """--accept's value, for argparse."""
    try:
        return acceptance.parse(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="proofmass-check", description="Physics checks for SimReady OpenUSD assets.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__} (spec {SPEC_VERSION})")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run every check on one asset, or on several in one start of the engine")
    run.add_argument("assets", nargs="+", type=Path, metavar="asset", help="the asset's root USD file")
    run.add_argument("--engine", choices=sorted(engines.ENGINES), default="physx")
    run.add_argument(
        "--variant",
        action="append",
        default=[],
        metavar="SET=VALUE",
        help="select a variant, for example Physics=PhysX (repeat for more than one)",
    )
    run.add_argument(
        "--no-floor", action="store_true", help="no floor under the asset; an asset fixed to the world never gets one"
    )
    run.add_argument(
        "--settle", type=float, default=SETTLE_S, help=f"seconds a drive gets for a move (spec: {SETTLE_S})"
    )
    run.add_argument(
        "--out",
        type=Path,
        help="folder for results.json, or with several assets for a folder per asset "
        "(default: ./proofmass-check-<asset name>)",
    )
    run.add_argument(
        "--scenarios",
        action="store_true",
        help="after the checks, run the scenarios: SLOPE for a wheeled robot (docs/spec.md, section 7)",
    )
    run.add_argument("--events", type=Path, metavar="FILE", help="write the progress to FILE as JSON Lines")
    run.add_argument(
        "--replay",
        action="store_true",
        help=f"also write {replay.FILE_NAME} next to results.json: the motion of every body and the force at "
        "each joint in each check, for the GUI (docs/gui.md, section 5.5)",
    )
    run.add_argument(
        "--accept",
        type=_profiles,
        default=(),
        metavar="PROFILES",
        help="say whether the run covered every check these profiles need, separated by commas: "
        f"{', '.join(acceptance.PROFILES)} (docs/spec.md, section 8)",
    )
    run.add_argument(
        "--strict",
        action="store_true",
        help="with --accept: exit with 1 also when the run passed without covering every check the profiles need",
    )
    run.set_defaults(func=_run)

    inspect = sub.add_parser(
        "inspect", help="print what the reader reads from an asset, and the expected plan, as JSON; no engine starts"
    )
    inspect.add_argument("asset", type=Path, help="the asset's root USD file")
    inspect.add_argument("--engine", choices=sorted(engines.ENGINES), default="physx", help="the engine to plan for")
    inspect.add_argument("--variant", action="append", default=[], metavar="SET=VALUE", help="as for run")
    inspect.add_argument("--no-floor", action="store_true", help="as for run")
    inspect.add_argument("--geometry", action="store_true", help="add the colliders, for a 3D view")
    inspect.add_argument(
        "--render-meshes", type=Path, metavar="FILE",
        help="write the render meshes, for a 3D view, to FILE (binary, render_meshes.py); the JSON gives their counts",
    )  # fmt: skip
    inspect.add_argument("--out", type=Path, help="write the JSON to this file (default: stdout)")
    inspect.set_defaults(func=_inspect)

    wheels = sub.add_parser(
        "describe-wheels",
        help="propose SimReady_Metadata.mobile from a wheeled robot's wheel joints and colliders, as JSON; "
        "no engine starts",
    )
    wheels.add_argument("asset", type=Path, help="the asset's root USD file")
    wheels.add_argument("--variant", action="append", default=[], metavar="SET=VALUE", help="as for run")
    wheels.add_argument(
        "--write",
        action="store_true",
        help="write the description in <asset>_mobile.usda next to the asset; it sublayers the asset, whose own "
        "files do not change. Run the checks on that file.",
    )
    wheels.set_defaults(func=_describe_wheels)

    listing = sub.add_parser("list-checks", help="list the checks and the scenarios, and what each one tests")
    listing.set_defaults(func=_list_checks)

    gui = sub.add_parser("gui", help="show results files in a page in the browser (docs/gui.md)")
    gui.add_argument("folders", nargs="*", type=Path, help="folders with results files to open")
    gui.add_argument("--port", type=int, default=0, help="the port to listen on (default: a free port)")
    gui.add_argument(
        "--host",
        default="127.0.0.1",
        help="the address to listen on (default 127.0.0.1). For a container only: 0.0.0.0, with --port, and the "
        "container's port published as the same port on the host's 127.0.0.1 (docs/gui.md, section 4.2)",
    )
    gui.add_argument("--no-browser", action="store_true", help="print the page's address, but do not open it")
    gui.add_argument(
        "--workspace", type=Path, help="the folder of the batches, for this session only (default: the GUI's settings)"
    )
    gui.set_defaults(func=_gui)
    return parser


def _list_checks(_args) -> int:
    for check_id, title in TITLES.items():
        print(f"{check_id:8} {title}")
    print()
    print("Scenarios, with --scenarios:")
    for scenario_id, title in SCENARIO_TITLES.items():
        print(f"{scenario_id:8} {title}")
    return PASSED


def _inspect(args) -> int:
    if not args.asset.is_file():
        print(f"proofmass-check: no file {args.asset}", file=sys.stderr)
        return ERROR
    try:
        from proofmass_check import inspection, render_meshes, usd_reader
    except ImportError as e:
        print(
            f"proofmass-check: inspect needs pxr ({e}). Install proofmass-check[usd] in this Python. In Isaac "
            "Sim's Python, pxr exists only after Isaac Sim starts: use another Python.",
            file=sys.stderr,
        )
        return ERROR
    settings = Settings(floor=not args.no_floor)
    try:
        data = inspection.inspect_asset(args.asset, args.engine, args.variant, settings, args.geometry)
        if args.render_meshes:
            data["render_meshes"] = _render_meshes(render_meshes, args.asset, data["variants"], args.render_meshes)
    except usd_reader.AssetError as e:
        print(f"proofmass-check: {e}", file=sys.stderr)
        return ERROR
    text = json.dumps(data, allow_nan=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return PASSED


def _render_meshes(module, asset: Path, variants: dict, out: Path) -> dict:
    """Write the render meshes to out, and give their counts. They only show what the asset looks like, so a mesh
    that cannot be read does not stop inspect: then no file is written, and `missing` says why."""
    try:
        header, points, triangles = module.read(asset, variants)
        out.parent.mkdir(parents=True, exist_ok=True)
        module.write(out, header, points, triangles)
    except (RuntimeError, ValueError, IndexError, OSError) as e:  # USD's errors are RuntimeErrors
        out.unlink(missing_ok=True)
        return {"missing": f"the render meshes could not be read: {e}"}
    return {"meshes": len(header["meshes"]), "points": header["points"], "triangles": header["triangles"]}


def _describe_wheels(args) -> int:
    """The proposed description on stdout, the notes on stderr. Exit 2 when there is none to propose."""
    if not args.asset.is_file():
        print(f"proofmass-check: no file {args.asset}", file=sys.stderr)
        return ERROR
    try:
        from proofmass_check import usd_reader, wheels
    except ImportError as e:
        print(f"proofmass-check: describe-wheels needs pxr ({e}). Install proofmass-check[usd] in this Python.",
              file=sys.stderr)  # fmt: skip
        return ERROR
    try:
        asset = usd_reader.read_asset(args.asset, usd_reader.choose_variants(args.asset, (), args.variant))
    except usd_reader.AssetError as e:
        print(f"proofmass-check: {e}", file=sys.stderr)
        return ERROR
    mobile, notes = wheels.derive(asset)
    if asset.wheeled is not None:
        notes.insert(0, "the asset already has SimReady_Metadata.mobile: compare, and keep the maker's")
    for note in notes:
        print(f"note: {note}", file=sys.stderr)
    if mobile is None:
        return ERROR
    print(json.dumps(mobile, indent=1))
    if args.write:
        if asset.wheeled is not None:
            print("proofmass-check: not written: the asset already has a description", file=sys.stderr)
            return ERROR
        path = wheels.write_layer(args.asset, mobile)
        print(f"wrote {path}: run the checks on it", file=sys.stderr)
    return PASSED


def _gui(args) -> int:
    from proofmass_check.gui import server

    if not server.is_loopback(args.host) and not args.port:
        # the page answers only its own port: a container must publish the port it listens on, so it must be known
        print("proofmass-check: --host needs --port, the port the container publishes", file=sys.stderr)
        return ERROR
    try:
        return server.serve(
            args.folders, args.port, open_browser=not args.no_browser, workspace=args.workspace, host=args.host
        )
    except OSError as e:  # a folder that does not exist, or a port that is taken
        print(f"proofmass-check: {e}", file=sys.stderr)
        return ERROR


def _run(args) -> int:
    """Every asset in one start of the engine. The status is the highest status of the assets' runs.

    Starting Isaac Sim can take a minute, so a batch of assets starts it once. An asset that stops
    with an error gets results.json with the error, and the next asset runs.
    """
    problem = _assets_problem(args.assets)
    if problem:
        print(f"proofmass-check: {problem}", file=sys.stderr)
        return ERROR
    settings = Settings(settle_s=args.settle, floor=not args.no_floor)
    events = Events(args.events)
    events("start", assets=[str(a) for a in args.assets], engine=args.engine, tool=__version__, spec=SPEC_VERSION)
    started = time.monotonic()
    try:
        engine = engines.create(args.engine)
    except engines.EngineUnavailableError as e:
        print(f"proofmass-check: {e}", file=sys.stderr)
        events("error", error=str(e))
        events("exit", status=ERROR)
        events.close()
        return ERROR
    events("engine", versions=dict(engine.version()), seconds=round(time.monotonic() - started, 1))
    codes = []
    try:
        for asset in args.assets:
            if len(args.assets) > 1:
                print(f"== {asset}")
            codes.append(_run_in(engine, asset, args, settings, _out(args, asset), asset_events(events, str(asset))))
    finally:
        code = max(codes) if len(codes) == len(args.assets) else ERROR
        events("exit", status=code)
        events.close()
        engine.close(code)  # Isaac Sim ends the process here, with this status
    return code


def _assets_problem(assets: list[Path]) -> str | None:
    """Why the assets cannot run, or None.

    With several assets, each gets a folder with the name of its file. So two files of one name,
    in different folders, would write to the same place: run them one at a time. So would "Robot"
    and "robot" on Windows, and a batch must run the same on every system.
    """
    missing = [str(a) for a in assets if not a.is_file()]
    if missing:
        return f"no file {', '.join(missing)}"
    names = [a.stem.lower() for a in assets]
    twice = sorted({a.stem for a in assets if names.count(a.stem.lower()) > 1})
    if len(assets) > 1 and twice:
        return f"several assets have the same file name ({', '.join(twice)}): run them one at a time"
    return None


def _out(args, asset: Path) -> Path:
    """The folder for one asset's results.json."""
    if args.out is None:
        return Path(f"proofmass-check-{asset.stem}")
    return args.out / asset.stem if len(args.assets) > 1 else args.out


def _run_in(engine, file: Path, args, settings: Settings, out: Path, events) -> int:
    # The reader imports pxr, which Isaac Sim provides only after it has started. So it is
    # imported here, after engines.create(), and not at the top of the file.
    from proofmass_check import runner, usd_reader

    events("asset")
    started = time.monotonic()
    recorder = None
    try:
        variants = usd_reader.choose_variants(file, engine.variant_sets, args.variant)
        asset = usd_reader.read_asset(file, variants)
        recorder = replay.Recorder.for_asset(asset) if args.replay else None
        run = runner.run_checks(engine, asset, settings, events, recorder, args.scenarios)
    except (usd_reader.AssetError, engines.EngineBuildError, engines.EngineMismatchError) as e:
        # The message says it all: no traceback.
        print(f"proofmass-check: {e}", file=sys.stderr)
        return _stopped(file, args.engine, str(e), out, events, started, recorder)
    except Exception:  # noqa: BLE001  the user needs results.json with the error, whatever it is
        error = traceback.format_exc()
        print(error, file=sys.stderr)
        return _stopped(file, args.engine, error[-4000:], out, events, started, recorder)
    accepted = acceptance.judge(args.accept, run.results, run.passed) if args.accept else None
    path = report.write(_with_replay(report.to_dict(run, accepted), recorder, out), out)
    for result in run.results:
        print(f"{result.verdict:4} {result.id:8} {result.detail}")
    for scenario in run.scenarios or ():
        print(f"scenario {scenario.id}: {scenario.verdict}, {scenario.detail}")
    for note in run.notes:
        print(f"note: {note}")
    if accepted is not None:
        print(_acceptance_line(accepted))
    print(f"{'PASSED' if run.passed else f'FAILED ({run.failed})'} in {run.seconds} s; results in {path}")
    events("end", passed=run.passed, failed=run.failed, results=str(path), seconds=run.seconds)
    if not run.passed:
        return FAILED
    if args.strict and accepted.status == "incomplete":
        print("--strict: the run did not cover every check its profiles need, so it exits with 1")
        return FAILED
    return PASSED


def _acceptance_line(accepted: acceptance.Acceptance) -> str:
    """One line: the profiles, the status, and each gap with its code."""
    line = f"acceptance ({', '.join(accepted.profiles)}): {accepted.status}"
    gaps = "; ".join(f"{r.id} ({r.na_reason}): {r.detail}" for r in accepted.gaps)
    return f"{line}; not covered: {gaps}" if gaps else line


def _with_replay(data: dict, recorder: replay.Recorder | None, out: Path) -> dict:
    """results.json's data, with the field that names the replay once replay.bin is written next to it.

    The replay is written first, so results.json never names a file that is not there.
    """
    if recorder is None:
        return data
    asset = data["asset"]
    replay.write(recorder, out, data["engine"]["name"], asset["sha256"], asset.get("layers_sha256"))
    return data | {"replay": {"file": replay.FILE_NAME, "id": recorder.id}}


def _stopped(file: Path, engine: str, error: str, out: Path, events, started: float, recorder=None) -> int:
    """results.json and the "end" event of a run that stopped with an error.

    With a recorder, the clips recorded before the error go to replay.bin.
    """
    path = report.write(_with_replay(report.error_dict(file, engine, error), recorder, out), out)
    seconds = round(time.monotonic() - started, 1)
    events("end", passed=False, error=(error.strip().splitlines() or [""])[-1], results=str(path), seconds=seconds)
    return ERROR


if __name__ == "__main__":
    sys.exit(main())
