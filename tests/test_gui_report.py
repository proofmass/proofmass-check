# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
import csv
import io
import math
import re
from pathlib import Path

from results_files import error_results, measured, results

from proofmass_check.gui import report
from proofmass_check.gui.runs import Run


def _run(name, data) -> Run:
    return Run(name, Path(name), data)


def _rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


def test_csv_has_a_row_for_each_check_and_each_measurement():
    data = results(
        verdicts={"LOAD": "PASS", "HOLD": "FAIL", "GRIP": "N/A"},
        measurements={"HOLD": [measured("elbow", 0.03, math.radians(0.5), False)]},
    )
    text = report.to_csv([_run("arm.json", data), _run("stopped.json", error_results())])
    assert text.splitlines()[0] == ",".join(report.CSV_FIELDS)
    rows = _rows(text)
    assert [(r["run"], r["check"], r["verdict"], r["subject"]) for r in rows] == [
        ("arm.json", "LOAD", "PASS", ""),
        ("arm.json", "HOLD", "FAIL", ""),
        ("arm.json", "HOLD", "FAIL", "elbow"),
        ("arm.json", "GRIP", "N/A", ""),
        ("stopped.json", "", "", ""),
    ]
    assert rows[2]["value"] == "0.03" and rows[2]["unit"] == "rad" and rows[2]["ok"] == "False"
    assert rows[4]["error"].endswith("the engine stopped")


def test_the_report_and_the_csv_give_the_sha256_of_the_layers():
    new, old = results(layers_sha="1" * 64), results("door")  # old: proofmass-check 0.12.0 and older
    rows = _rows(report.to_csv([_run("arm.json", new), _run("door.json", old)]))
    assert rows[0]["sha256"] == "a" * 64 and rows[0]["layers_sha256"] == "1" * 64 and rows[-1]["layers_sha256"] == ""
    page = report.to_html([_run("arm.json", new), _run("door.json", old)])
    assert f"<dt>SHA-256 of the file</dt><dd>{'a' * 64}</dd>" in page
    assert f"<dt>SHA-256 of its layers</dt><dd>{'1' * 64} (1 file)</dd>" in page
    assert "<dt>SHA-256 of its layers</dt><dd>not in the results (proofmass-check 0.12.0 and older)</dd>" in page


def test_the_report_has_the_scenarios():
    scenario = measured("", math.radians(15.0), None, True, "climbing", "steepest slope climbed", bound="min")
    data = results(
        verdicts={"STAND": "PASS", "DRIVE": "PASS"},
        scenarios={"SLOPE": "MEASURED"},
        details={"SLOPE": "climbing: climbs up to 15 deg (20: the wheels slip, 0.10 of 0.50 m/s); friction 0.5"},
        measurements={"SLOPE": [scenario]},
    )
    rows = _rows(report.to_csv([_run("rover.json", data)]))
    assert [(r["check"], r["verdict"], r["case"]) for r in rows][-2:] == [
        ("SLOPE", "MEASURED", ""),
        ("SLOPE", "MEASURED", "climbing"),
    ]
    page = report.to_html([_run("rover.json", data)], made="2026-12-07 10:00")
    assert "<th>Scenario</th>" in page and '<span class="v measured">○ MEASURED</span>' in page
    assert "climbs up to 15 deg (20: the wheels slip, 0.10 of 0.50 m/s)<br>friction 0.5" in page
    assert ">SLOPE</th>" in page  # a column of the matrix


def test_csv_gives_the_file_name_unless_asked_for_the_path():
    run = _run("arm.json", results())
    assert _rows(report.to_csv([run]))[0]["file"] == "arm.usda"
    assert _rows(report.to_csv([run], full_paths=True))[0]["file"] == "C:\\Users\\someone\\assets\\arm.usda"


def test_csv_text_never_runs_as_a_formula():
    data = results(details={"LOAD": '=HYPERLINK("http://example.com")'}, file="C:\\=evil.usda")
    row = _rows(report.to_csv([_run("arm.json", data)]))[0]
    assert row["detail"].startswith("'=") and row["asset"] == "'=evil"
    data = results(
        details={"LOAD": "-2+3+cmd|' /C calc'!A0"}, measurements={"HOLD": [measured("elbow", -0.5, 1.0, True)]}
    )
    rows = _rows(report.to_csv([_run("arm.json", data)]))
    assert rows[0]["detail"].startswith("'-2+3")
    assert rows[-1]["value"] == "-0.5"  # a number stays a number


def test_html_escapes_the_text_of_results_files():
    data = results(asset="<b>arm</b>", details={"LOAD": "<script>alert(1)</script>"}, notes=["<i>note</i>"])
    page = report.to_html([_run("arm.json", data)], title="A & B", made="2026-11-22 10:00")
    assert "<script>alert" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<b>arm</b>" not in page and "<i>note</i>" not in page
    assert "<title>A &amp; B</title>" in page


def test_html_marks_a_pass_that_does_not_cover_every_check():
    wheeled = {"LOAD": "PASS", "STAND": "N/A", "DRIVE": "N/A", "TURN": "N/A"}
    rover = results("rover", "newton", verdicts=wheeled, engine_cannot_run=["STAND", "DRIVE", "TURN"])
    page = report.to_html([_run("rover.json", rover), _run("arm.json", results())], made="today")
    assert '<span class="v pass">✓ passed</span> <span class=badge' in page
    assert ">3 not run: STAND, DRIVE, TURN</span>" in page
    assert '<th class=c title="LOAD: the engine builds the asset as the USD describes it">LOAD</th>' in page
    assert "The newton engine cannot run STAND, DRIVE, TURN on this asset yet" in page
    assert "1 of these runs did not run every check their asset needs" in page
    assert page.count(" not run: ") == 2  # the matrix and the rover's section; the arm has no mark
    assert "did not run every check" not in report.to_html([_run("arm.json", results())], made="today")


ACCEPTED = {  # a rover run with --accept mobile-robot, whose STAND did not run
    "profiles": ["mobile-robot"],
    "status": "incomplete",
    "requirements": [
        {"id": "LOAD", "status": "covered"},
        {"id": "STAND", "status": "gap", "na_reason": "engine", "detail": "the engine cannot run it"},
        {"id": "STRAFE", "status": "not_required"},
    ],
}


def test_csv_gives_the_reason_codes_and_the_acceptance():
    rover = results(
        "rover",
        verdicts={"LOAD": "PASS", "STAND": "N/A", "STRAFE": "N/A"},
        na_reasons={"STAND": "engine", "STRAFE": "not_applicable"},
        acceptance=ACCEPTED,
    )
    rows = _rows(report.to_csv([_run("rover.json", rover), _run("arm.json", results())]))
    assert list(rows[0])[-3:] == ["na_reason", "acceptance", "requirement"]  # after the columns of 0.16.0
    assert [(r["check"], r["na_reason"], r["acceptance"], r["requirement"]) for r in rows] == [
        ("LOAD", "", "mobile-robot: incomplete", "covered"),
        ("STAND", "engine", "mobile-robot: incomplete", "gap"),
        ("STRAFE", "not_applicable", "mobile-robot: incomplete", "not_required"),
        ("LOAD", "", "", ""),  # a run without --accept
        ("HOLD", "", "", ""),
    ]


def test_html_shows_the_reason_codes_and_the_acceptance():
    rover = results(
        "rover",
        verdicts={"LOAD": "PASS", "STAND": "N/A", "STRAFE": "N/A"},
        na_reasons={"STAND": "engine", "STRAFE": "not_applicable"},
        acceptance=ACCEPTED,
    )
    page = report.to_html([_run("rover.json", rover), _run("arm.json", results())], made="today")
    assert '<span class=badge title="Acceptance (mobile-robot): incomplete. Not covered: STAND (engine): the ' in page
    assert page.count(">acceptance incomplete</span>") == 2  # the matrix and the rover's section
    assert "1 of these runs did not cover every check the acceptance profiles they were run with need" in page
    assert "Acceptance (mobile-robot): <b>incomplete</b>" in page
    assert "<td class=mono>STRAFE</td><td>not required</td>" in page
    assert '<span class="mono na">(not_applicable)</span>' in page
    plain = report.to_html([_run("arm.json", results())], made="today")
    assert "acceptance incomplete" not in plain and "Acceptance (" not in plain  # a run without --accept


def test_html_does_not_call_a_failed_acceptance_incomplete():
    """LeKiwi_mobile with --accept mobile-robot,manipulator: three checks failed and SPEED did not run. Its result
    says failed; "acceptance incomplete" would say the opposite of its acceptance table, as the GUI of #105 did."""
    failed = ACCEPTED | {"status": "failed"}
    rover = results("rover", verdicts={"LOAD": "PASS", "DRIVE": "FAIL", "STAND": "N/A"}, acceptance=failed)
    page = report.to_html([_run("rover.json", rover)], made="today")
    assert "acceptance incomplete" not in page and "did not cover every check" not in page
    assert '<span class="v fail">✕ failed (1)</span>' in page
    assert "Acceptance (mobile-robot): <b>failed</b>" in page  # the table still lists the gap
    assert "<td class=mono>STAND</td><td>gap</td><td class=mono>engine</td>" in page


def test_html_marks_wheels_that_were_not_checked():
    wheels = ["left_wheel", "right_wheel"]
    rover = results("rover", verdicts={"LOAD": "PASS", "DROP": "PASS"}, wheels_without_mobile=wheels)
    page = report.to_html([_run("rover.json", rover), _run("arm.json", results())], made="today")
    assert '✓ passed</span> <span class=badge title="left_wheel, right_wheel look like wheels' in page
    assert page.count(">wheels not checked</span>") == 2  # the matrix and the rover's section
    assert "1 of these assets have joints that look like wheels" in page


def test_html_marks_a_grip_that_was_not_checked():
    hand = results("hand", verdicts={"LOAD": "PASS", "HOLD": "PASS"}, gripper_without_site=["finger_l", "finger_r"])
    page = report.to_html([_run("hand.json", hand), _run("arm.json", results())], made="today")
    assert page.count(">grip not checked</span>") == 2  # the matrix and the hand's section
    assert "1 of these assets have joints that look like a gripper's fingers" in page


def test_html_marks_wheel_torque_that_was_not_checked():
    rover = results("rover", verdicts={"LOAD": "PASS", "DRIVE": "PASS"}, wheels_without_force_limit=["left_wheel"])
    page = report.to_html([_run("rover.json", rover), _run("arm.json", results())], made="today")
    assert '<span class=badge title="left_wheel have no force limit (maxForce)' in page
    assert page.count(">torque not checked</span>") == 2  # the matrix and the rover's section
    assert "1 of these robots have driven wheels with no force limit" in page


def test_html_marks_masses_of_one_density():
    robot = results("robot", verdicts={"LOAD": "PASS", "INERTIA": "PASS"}, bodies_of_one_density=["base", "arm", "jaw"])
    page = report.to_html([_run("robot.json", robot), _run("arm.json", results())], made="today")
    assert '<span class=badge title="3 bodies hold most of the mass and have one density' in page
    assert page.count(">mass not checked</span>") == 2  # the matrix and the robot's section
    assert "In 1 of these assets most of the mass is in bodies of one density" in page


def test_html_shows_every_verdict_reason_and_note():
    data = results(
        engine="newton",
        verdicts={"LOAD": "PASS", "PASSIVE": "FAIL", "GRIP": "N/A"},
        details={"PASSIVE": "door@upper 27.670 deg from the limit FAIL; door@lower 0.000 deg from the limit",
                 "GRIP": "the asset has no gripper site (gripper_maxOpening)"},
        notes=["settings differ from the spec: settle_s is 3.0 (spec: 1.5)"],
    )  # fmt: skip
    page = report.to_html([_run("arm.json", data), _run("stopped.json", error_results())], made="today")
    assert "the asset has no gripper site (gripper_maxOpening)" in page
    assert '<span class="fail">door@upper 27.670 deg from the limit FAIL</span><br>door@lower' in page
    assert "settle_s is 3.0 (spec: 1.5)" in page
    assert "Newton is experimental" in page
    assert "RuntimeError: the engine stopped" in page
    assert '<div class="stat ok"><b>0</b>' not in page and '<div class="stat bad"><b>1</b><span>Failed</span>' in page
    assert '<div class="stat bad"><b>1</b><span>Stopped with an error</span>' in page
    assert "someone" not in page  # no full path, so no user name


def test_html_gives_the_settings_in_mm_and_deg():
    data = results()
    data["settings"] |= {"angular_tol": math.radians(0.5), "floor": None, "new_setting": 3}
    page = report.to_html([_run("arm.json", data)], made="today")
    assert (
        "settle 1.5 s · linear tolerance 2 mm · angular tolerance 0.5 deg · 50 random poses · no floor · new_setting 3"
        in page
    )


def test_html_is_one_file_in_the_look_of_proofmass_com():
    page = report.to_html([_run("arm.json", results())], made="today")
    assert 'class="logo-mark"' in page and 'class="logo-word"' in page
    assert page.count("src:url(data:font/woff2;base64,") == 3  # Archivo, IBM Plex Mono 400 and 500
    assert "--fill:#E85D0E" in page and "SPDX" not in page  # the styles it shares with the GUI, without their comments
    assert '<link rel="icon" href="data:image/svg+xml;base64,' in page
    # It loads nothing: the only addresses are two links a reader can follow.
    assert re.findall(r"https?://[^\s\"'<>)]+", page) == [
        "https://proofmass.com",
        "https://github.com/proofmass/proofmass-check",
    ]
