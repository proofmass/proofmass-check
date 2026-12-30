# Changelog

All notable changes to this project are written here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). While the version is 0.x, a MINOR version can change
how checks decide. A change to a rule or a number in docs/spec.md always raises the MINOR version
and the spec version.

## [Unreleased]

## [0.26.0] - 2026-12-30

The checks follow docs/spec.md, version 0.27. Run an asset again when its USD gives a body an inertia: INERTIA can turn
from a PASS or an N/A into a FAIL. Of 114 USD files that we read with both versions, only the drone below changed.

### Added

- INERTIA fails an inertia that no real body can have: one principal moment larger than the two others together, or a
  moment of 0 or less. Before, it passed when its size fitted the colliders, as for the Firefly drone of the RotorS
  simulator. MuJoCo refuses such a body, and Newton changes its inertia with a warning.
- GUI: the Lab explains three more values: the armature of a joint, the colliders of a body, and the physics step. The
  inspector links to them.

### Changed

- The documentation and the message for a missing engine name Isaac Sim 6.3 beside 6.1. The PhysX tests pass on both.
- GUI: the inspector is one window and no longer a long page. The names of the joints, bodies, USD prims and replay
  clips are on the left, the 3D view is in the middle, and on the right is what is known of the part you pick: what the
  run measured on it, its values, and what the USD file writes for it. The tables of all joints and bodies are one
  switch away.
- GUI: a clip of the whole asset no longer changes the joint you picked.

### Fixed

- GUI: on Windows, a page could come without a style or a script while the computer was busy, because the server refused
  the connection.
- GUI: the inspector gave the stiffness and the damping of a drive of type acceleration in N m/rad and N m s/rad. They
  are in 1/s² and 1/s. No check was wrong.
- GUI: in the 3D view, the two limits of a joint that turns almost all the way round no longer cover each other, and the
  texts stay legible over a body of any colour.

## [0.25.0] - 2026-12-28

The checks follow docs/spec.md, version 0.26, as in 0.24.0: no rule and no number changes. Run an asset again only when
it has a physics scene inside its default prim.

### Added

- PhysX: after each operation, the engine reads back the steps PhysX took, the time they covered and its gravity. When
  they are not what the check asked for, the run stops with an error that says what differs. No rule changes.

### Fixed

- PhysX: a physics scene inside the asset's default prim is switched off, and its bodies go to the checks' scene. Before,
  a body that named such a scene as its simulation owner moved with that scene's gravity: with 1.62 m/s², a box fell
  0.021 m in 0.15 s, not 0.113 m. Run such an asset again: its verdicts can change.
- Newton: a physics scene inside the asset's default prim gave the checks its own gravity. The checks now run with
  9.81 m/s², as the specification says. Run such an asset again: its verdicts can change.

## [0.24.0] - 2026-12-28

The checks follow docs/spec.md, version 0.26. Run an asset with a D6 joint in PhysX again: LOAD can turn from a FAIL
into a PASS, and with an axis that slides into a FAIL.

### Added

- GUI: five more entries in the Lab: Mass and density, Centre of mass, Speed limit, Friction, and From a servo to a
  drive. The last one shows which numbers of a servo's data sheet go into a drive, and how to measure the stiffness,
  which the data sheet does not give.
- GUI: a page of words in the Lab, for the names that have no number, such as collider, articulation, position drive
  or servo. The inspector has a "?" beside each new entry, and beside the types of the joints, the joints that follow
  another one, and the colliders.

### Changed

- PhysX: LOAD fails for a D6 joint of the articulation with an axis that slides, and names the axis. PhysX locks such an
  axis and ignores its drive, with only a warning in its log, so the asset cannot move as its file says.
- GUI: each entry of the Lab now starts with an example from daily life, such as a door with a spring for the
  stiffness, and comes to the units after that.

### Fixed

- PhysX: LOAD failed for a D6 joint whose axes have no names from Isaac Sim's MJCF importer, with `joint1:0` as a joint
  that is not in the USD. Isaac Sim numbers such axes. The checks now find each axis that turns, and test it.
- PhysX: HOLD or PASSIVE stopped with a `ValueError` when a joint outside the articulation, such as one that closes a
  loop, has a drive or limits. No check tests such a joint now, and a note says so.

## [0.23.0] - 2026-12-28

The checks follow docs/spec.md, version 0.25. Run an asset again in two cases. When two of its joints have the same
name, a PASS from an older version in Newton can be false, and in PhysX LOAD failed. In Newton, when the run has the
note on added inertia, a FAIL of TRACK from 0.22.0 can turn into a PASS.

### Changed

- Joints that have the same name in the file get names of their own in the results, the notes, the replay and the GUI,
  such as `left/joint1` and `right/joint1` in a robot that references one arm file twice (docs/spec.md, section 2).
  In `SimReady_Metadata.mobile`, a wheel or a steering joint under a name that several joints have is an error, which
  says the names to choose from.

### Fixed

- A false PASS: when several joints had the same name, the checks tested one of them and gave its result for all. An
  arm that fell could pass HOLD, TRACK and TORQUE beside one that held. The checks now test each joint.
- PhysX: LOAD failed when several joints had the same name, with `joint1_0` as a joint that is not in the USD. Isaac
  Sim gives the second `joint1` that name. The checks now find each joint by its path.
- A fixed joint with the same name as the one that holds the asset to the world could make the wrong body the root of
  the asset.
- A mimic joint could follow another joint with the name of its leader.
- Newton: DROP stopped with an `IndexError`, or could lift the wrong part, on an asset with a joint named `joint_1` or
  similar. Newton gives such names to the joints that it adds for free bodies.
- Newton: a light joint whose drive has much damping for its force limit no longer swings past its target, which
  failed TRACK in 0.22.0, such as on J4 to J6 of a Fanuc CRX-10iA/L with no speed limits. The inertia that 0.22.0 adds
  to keep such a joint steady was more than the drive could stop in time. The engine now adds no more than the drive
  can stop. A joint that gets less than in 0.22.0 can shake while it moves, or when another joint shakes it, so its
  drive's force in a replay can change direction from step to step, as before 0.22.0.
- PhysX: a run no longer breaks when a file of Isaac Sim's extensions changes on disk. Isaac Sim then loaded the
  extension again in the middle of a check, and in Isaac Sim 6.3 the run stopped with an error or a crash.
- PhysX: after a crash, Isaac Sim no longer sends NVIDIA a dump of the process's memory, which can hold parts of the
  asset. Isaac Sim does so by default, and proofmass-check now starts it without its crash reporter.

## [0.22.0] - 2026-12-27

The checks follow docs/spec.md, version 0.23. Three changes can turn a FAIL of HOLD or TRACK into a PASS, so run
such an asset again: soft drives, in both engines; in Newton, joints with an armature, or a drive with much damping
on a light joint; in PhysX, soft drives on an arm with a light base that is not fixed to the world. The GUI has a
new page, the Lab, that explains the physics values of an asset.

### Added

- A note on an asset that is fixed to the world but has `PhysicsArticulationRootAPI` on a body, as an SO-101 in USD
  has. PhysX solves its base as a free one, so a soft drive can stop away from its target, and HOLD and TRACK can
  fail in PhysX alone. The note says where the API belongs.
- GUI: the Lab, a page that explains the physics values of an asset and their units. The first five entries are
  Radian, Torque, Inertia, Stiffness and Damping. Each says what the unit means, gives an example to work out by
  hand, the attribute in the USD file, what goes wrong and which checks read it, beside a drawing with sliders. A
  "?" in the inspector, beside the limits, the drive, the gravity load, the inertia and their attributes, opens
  the entry in a new tab (docs/gui.md, section 6.12).
- GUI: the settings show the version of each engine that is installed in its Python, such as
  `isaacsim 6.1.0.0` or `newton 1.9.0 · warp 1.20.1`, as soon as the page opens. Before, the page gave only
  the version of proofmass-check, after a click on Test, and the "Isaac Sim 6.1" next to PhysX is what it
  needs, not what is there. No engine starts for this.

### Changed

- HOLD and TRACK: a joint passes at its target (in HOLD, its rest position), as before, or where the spring of its
  drive balances gravity, up to `SAG_MAX` = 20 tolerances (10 deg, or 40 mm) from the target. Before, they
  failed every drive soft enough to sag by more than 0.5 deg, also one with the stiffness of the real servo, and
  passed one far too stiff. A drive at its force limit, and a joint that rests on a limit or on another link,
  still fail. The results give the sag, and a note names the joints that sag and their stiffness.
- Newton: the engine reads a joint's armature, the inertia of its motor's rotor, also as `mjc:armature`,
  `physxJointAxis:<axis>:armature` and `physxJoint:armature`, which Isaac Sim writes. Before, it read only
  `newton:armature` and left the others out with no note.
- Newton: a drive on a light joint no longer jumps between its speed limits when it reaches its force limit, which
  failed TRACK, such as on J6 of Fanuc's CRX-10iA/L and joint 5 of Franka Panda. MuJoCo 4, in Newton 1.9, no longer
  damps such a drive implicitly. The engine adds the inertia that is missing, and a note gives it for each joint.
- PhysX: the base that the checks hold is now really fixed when the articulation's root is a body. Before, PhysX
  solved it as a free base with a separate constraint. On a light base, a drive with little stiffness for its damping
  could then stop more than 1 deg from its target. On a heavy base, as LeKiwi's, nothing changes that a check sees.
- GUI: the test of a Python in the settings fails when its engine is not installed there. Before, a Python with
  proofmass-check alone passed it, and the first run failed.

## [0.21.1] - 2026-12-23

The checks follow docs/spec.md, version 0.20, as 0.21.0 does. This release corrects one fault of the Newton
engine, which could give a wrong result for an asset with many contacts, such as a robot on rollers. Run such
an asset again in Newton. Results of PhysX do not change.

### Fixed

- Newton: a measurement that ran out of MuJoCo Warp's buffer for constraints or for contacts could give
  its result all the same, with constraints left out. The engine runs such a measurement again with a
  larger buffer, but it saw only what ran out in the last step: since version 1.8, Newton clears those
  marks at each step. It now keeps them for every step. This was so with Newton 1.8 or newer, in the
  Docker image since 0.15.0. On LeKiwi with rollers, DRIVE left out constraints in 23 to 4336 of its 8000
  steps in each of 40 runs, and one earlier run failed DRIVE where the others passed. With nothing left
  out, 768 copies of the robot in one simulation all pass, within 0.1 mm of 293.5 mm. A robot with many
  contacts takes longer now, because its first measurement runs again until the buffer is large enough.

## [0.21.0] - 2026-12-22

The checks follow docs/spec.md, version 0.20 (0.20.0 followed 0.18), and some verdicts change. A new
check, TORQUE, says whether each drive can hold the asset in its worst pose. LIMIT tests both limits of a
joint. A file that is not in metres and kilograms with Z up is refused. The GUI and the HTML report are
light.

### Added

- TORQUE, a new check: each position drive is strong enough (`maxForce`) to hold the asset's own weight in
  the worst pose inside the joint limits. HOLD and TRACK test an arm near its rest pose, so one too weak
  to hold itself stretched out passed. TORQUE computes, so it gives the same result in every engine. It
  also reports, without judging, what each drive needs with `gripper_maxPayload` in the gripper, and the
  acceleration it gives at full force, the only number for a vertical axis. The `manipulator` profile
  needs it (docs/spec.md, sections 4.1 and 8).
- A note when even the most loaded drive gives 20 times or more what gravity asks: the force limits are
  likely not the motors'. Isaac Sim's Kinova Gen3 has 2340 and 540 N m, and its maker gives 39 and 9
  (docs/spec.md, TORQUE).
- A note when a prim with PhysicsCollisionAPI is of a type that the checks do not read, such as a
  `Plane` or an `Xform`. Before, such a collider was left out with no word. Isaac Sim's xArm7 has 8 of
  them, and its Leatherback 26 (docs/spec.md, section 2).
- The reader reads capsules and cones. Before, it left them out, so a prop that lay on a capsule failed
  DROP, and one with only a capsule had "no collider to rest on the floor" (docs/spec.md, section 2).

### Changed

- A file that is not in metres and kilograms with Z up is refused, and the run stops with an error
  that names what is wrong. Before, the numbers were read as metres: a 10 cm box in centimetres was
  tested as a box of 10 m, and passed. A file that does not give `metersPerUnit` or `upAxis` is refused
  too, because USD then means 0.01 m and Y up (docs/spec.md, section 2).
- LIMIT sends each joint past its lower limit too, so it takes twice as many moves, and a joint whose
  lower limit does not hold now fails. A joint that stops short of a limit is reported as "short of the
  limit, so not tested". Before, it read "0.000 deg past limit", as if the limit had stopped it
  (docs/spec.md, section 4.1).
- LOAD names the joints that the engine does not list, which it cannot compare: in PhysX, those outside
  the articulation. Before, it reported "joints the engine did not build: 0" for them. The verdict does
  not change (docs/spec.md, section 4.1).
- docs/spec.md says what STABLE does not test: it reads the joints only at the end of each pose. The
  rule does not change.
- GUI: the page is light, in the colours of the reports on proofmass.com: ash paper, white tables and
  one orange. Before, it was graphite. Its titles are smaller, so the results start higher.
- The GUI and the HTML report take their colours, type, tables, verdicts and banners from one file,
  `gui/static/proofmass.css`, so they look the same. The report is light, whatever the system's theme:
  before, it was dark on a system with a dark theme. It is wider, so its table of checks shows the
  results without scrolling on a screen 1300 px wide or more.

### Fixed

- A body whose USD gives its mass but not its centre of mass takes the engine's centre of mass. Before,
  PASSIVE and GRIP took the origin of the body for it.
- A cylinder collider takes the scale of its prim, as in the engines. Before, a cylinder of radius
  0.5 m scaled to 0.05 m was read as 0.5 m, and the prop failed DROP.
- A collider that is switched off (`physics:collisionEnabled` = false) is left out, as in the engines.
  Before, it counted in DROP, INERTIA and the note on hulls of more than 64 vertices. LeKiwi with its
  rollers cut into slices keeps the 36 whole rollers switched off, and the note counted them too.

## [0.20.0] - 2026-12-22

The checks follow docs/spec.md, version 0.18, as in 0.19.0, and the verdicts and measurements do not
change. This release repairs the GUI: it no longer loses an asset's results or the settings, its
pages say which checks failed and what differs between runs, and its tables work with the keyboard.
`run` refuses several assets whose file names differ only in case.

### Changed

- `run` and the GUI refuse several assets whose file names differ only in case, such as `Robot.usda`
  and `robot.usda`, on every system. On Windows both wrote to one folder: the second asset's results
  took the place of the first's, and the GUI showed both as passed.
- GUI: a new batch with no name takes that of its first asset, such as "arm and 3 more". The name was
  "batch" for every batch.
- GUI: a long table scrolls in its own box, so its head stays in sight.
- GUI: the rows of joints, bodies and clips take the keyboard: Tab goes to a row, and Enter picks it.

### Fixed

- GUI: a settings file (`gui.json`) that cannot be read is no longer written over. Before, the page
  took it for an empty one with no word, and opening a folder then saved the defaults in its place, so
  the engines' Pythons and the workspace were lost. Now the page says what is wrong with the file, and
  a file saved with a byte order mark, as PowerShell 5.1 saves it, is read (docs/gui.md, section 4.1).
- GUI: "Start the batch" does not take a second click while the first one starts the batch. Two clicks
  started two batches.
- GUI: a page whose data comes late no longer draws over the page the user went to meanwhile.
- GUI: closing a folder takes away the ticks of its runs. Before, they stayed, could not be unticked,
  and "Compare ticked runs" stopped with "no open folder".
- GUI: a comparison says when more than one thing differs between its runs (the engine, the variants,
  the settings, the version of proofmass-check), and its table gives each run's variants. Before, it
  said only that the runs are of the same asset (docs/gui.md, section 6.7).
- GUI: text in the CSV report that starts with "-" gets a quote before it, as text that starts with
  "=", "+" or "@" does, so a spreadsheet does not run it as a formula. Numbers stay as they are.
- GUI: the inspector of a run names the checks that failed. Before, it counted only joints, so it said
  "0 failed" for a run whose DRIVE failed, because DRIVE measures the whole asset.
- GUI: the inspector of a run of an engine other than PhysX and Newton says whose plan it shows.
  Before, it showed PhysX's with no word.
- GUI: the 3D view draws the cylinders of an asset whose hulls are too many to draw, as it said it did.
- GUI: a reload of the inspector keeps the prim picked also when the run has a replay. Before, the
  player picked the joint of its first clip instead.
- GUI: "Next clip" and "Previous clip" stay in the clips that the list shows, such as "Not ok".
- GUI: the force chart's note for a joint with no force is no longer cut off after another chart.
- GUI: the JSON files of `inspect --out` and other files of proofmass-check that hold no results are
  not listed as results that cannot be read.
- GUI: the home page opens at its top, also with many batches, and says so when it shows only the 30
  newest.
- GUI: New batch fits a narrow window. Its note on Replay gave the cost of an old version, about 20 %:
  in Newton it is under 1 % on the test assets.
- GUI: the comparisons mark the runs whose settings are not the spec's, as the matrix does.
- GUI: two requests at once for the same asset in the inspector no longer leave a file of render
  meshes behind.
- docs/gui.md describes the GUI as it is: several things it promised were never built.

## [0.19.0] - 2026-12-21

The checks follow docs/spec.md, version 0.18, as in 0.18.0. A note names each body that no enabled
joint holds to the rest of the asset, such as a door whose hinge is disabled, and the GUI asks for a
run's USD file when it is not where the results name it. The verdicts and measurements of 0.18.0 do
not change.

### Added

- A note when an asset with joints has a body that no enabled joint holds to the rest. It names each
  such body and the disabled joints that would hold it (`physics:jointEnabled` = false). The reader
  leaves a disabled joint out, so a cabinet with its door's hinge disabled passed every check with
  no word on the door, a free body that falls off. A body on a D6 joint with every axis locked, one
  on a joint to the world, and a kinematic one are not loose, and an asset with no joints at all
  gets no note. The note does not change a verdict, because a part can be loose by design, such as a
  lid on a pot (docs/spec.md, section 3).

### Fixed

- GUI: "Inspect the asset" and the replay of a run open also when the USD file is not where the
  results name it: after the asset or the results moved, or when the run got a relative path and the
  GUI started in another folder. Before, the page stopped with "no USD file". Now it asks for the
  file, takes it only when its SHA-256 and that of its layers are those of the run, and remembers it
  for the asset's other runs until the GUI stops (docs/gui.md, section 6.5).

## [0.18.0] - 2026-12-20

The checks follow docs/spec.md, version 0.18, as in 0.17.0. The GUI shows the acceptance profiles
and each N/A's reason code, and a note names wheels that have no drive at all. The verdicts and
measurements of 0.17.0 do not change.

### Added

- The GUI shows the acceptance profiles and the reason codes of 0.17.0. A new batch can tick the
  profiles of its assets (`--accept`); a batch does not start on an engine's Python with
  proofmass-check older than 0.17.0, which has no `--accept`. The page of a run lists what its
  profiles need and how the run covered each, and gives each N/A's `na_reason`. A run whose
  acceptance is incomplete carries "acceptance incomplete" next to its verdict, in the GUI and in
  the HTML report. The CSV gets three columns after the old ones: `na_reason`, `acceptance` and
  `requirement` (docs/gui.md, sections 6.2, 6.3, 6.4 and 6.8).
- A note when an asset with no `SimReady_Metadata.mobile` has wheels with no drive at all, as
  LeKiwi's URDF does: its three wheels have neither a drive nor limits, so the run passed on LOAD
  and INERTIA with no word on its wheels. Such a wheel is a revolute joint without limits about a
  near horizontal axis that no other one carries (an omni wheel's rollers are not wheels) and whose
  colliders reach lower than every body no such joint carries, so the joints of an arm above the
  wheels are not taken for wheels. The note does not change a verdict, and `wheels_without_mobile`
  still lists only wheels with a velocity drive, which `describe-wheels` can describe.

## [0.17.0] - 2026-12-20

The checks follow docs/spec.md, version 0.18. A run can say whether it covered the checks its kind
of asset needs, each N/A gives its reason as a code, and a note names the round colliders the
engines simplify. The verdicts and measurements of 0.16.0 do not change.

### Added

- Acceptance profiles (spec 0.18): `run --accept mobile-robot` (profiles separated by commas) adds
  `acceptance` to `results.json`, with each check the profiles need as covered, failed, not required
  or a gap, and the acceptance as complete, incomplete or failed. The profiles are `rigid-prop`,
  `articulated-prop`, `manipulator`, `gripper` and `mobile-robot`, each with LOAD. No profile needs
  INERTIA: its failure fails the run, and with no inertia in the USD the engine computes it from the
  colliders. A check that is N/A with `na_reason` `not_applicable`, as STRAFE of an Ackermann robot,
  is not required; one N/A for any other reason is a gap. A run passes when no check fails, so
  LeKiwi's URDF without its mobile description passed in 0.11.0 with LOAD and INERTIA run; with
  `--accept mobile-robot` its acceptance is incomplete, and names STAND, DRIVE, STRAFE, TURN and
  STEER as gaps (`no_data`). `--strict` makes an incomplete acceptance exit with 1, as a failed
  check does (docs/spec.md, section 8). Without `--accept`, nothing changes: `passed`, the verdicts
  and the exit status stay as they are. It is a new optional field, so `schema_version` stays 1.
- A note when a `convexHull` collider's hull has more than 64 vertices: how many such colliders, the
  most vertices of one, and the names of a few. PhysX keeps at most 64 vertices of a hull, and
  Newton 64 unless `newton:maxHullVertices` gives more, so the collider they build is coarser than
  the file's, and a round part rolls as a polyhedron. LeKiwi's omni rollers, hulls of 1035 vertices,
  made the robot drift 5.0 degrees in DRIVE in PhysX; made of convex slices of 64 vertices, with the
  ramp of its servos, 0.9 degrees. A change of friction only hid it. `inspect --geometry` gives each
  `convexHull` collider's number of vertices as `hull_vertices` (docs/spec.md, section 3). The note
  changes no verdict.
- `na_reason` in `results.json`: each check and scenario that is N/A gives its reason as a code,
  next to the reason in words. `not_applicable`: what the asset has puts the check out (STRAFE of an
  Ackermann robot); `no_data`: the asset lacks what the check needs (SPEED without a speed limit);
  `engine`: the engine cannot run it yet (SPEED in Newton); `setting`: the run has no floor;
  `not_built`: LOAD found the asset not built; `prerequisite`: a check it needs did not pass. Until
  now a program could tell these apart only from the text, or from the lists of three cases.
  LeKiwi's URDF without its mobile description passed in 0.11.0 with LOAD and INERTIA run and 13
  checks N/A, which only the text told apart (docs/spec.md, sections 3 and 6). `inspect` gives each
  check's `na_reason` in its plan. It is a new optional field, so `schema_version` stays 1, and the
  code changes no verdict.

## [0.16.0] - 2026-12-20

The checks follow docs/spec.md, version 0.17. A wheel's controller can ramp its speed, and the
wheeled checks now do the same when the wheel's description says how fast. Without that, the
verdicts and measurements of 0.15.2 do not change.

### Added

- A wheel's description can give `max_acceleration`, the fastest its controller changes the
  wheel's speed, in rad/s² (docs/wheeled-robots.md). STAND, DRIVE, STRAFE, TURN, STEER and SLOPE
  then ramp the wheel's speed up at that rate from rest, in PhysX and in Newton, and a note names
  each ramp (docs/spec.md, version 0.17, section 4.2). A USD drive has no attribute for it. Without
  a ramp, wheels that push harder than the floor's friction allows slip as they start: in Newton,
  LeKiwi with rollers of friction 0.8 turned 4.6 deg in DRIVE, and 2.5 deg with the ramp of its
  servos as LeRobot sets them (38.6 rad/s²). The inspector gives each wheel's `max_acceleration`.

## [0.15.2] - 2026-12-18

The checks follow docs/spec.md, version 0.16, as in 0.15.1, and their verdicts and measurements do
not change. The GUI's 3D view draws the render meshes, so a robot from CAD shows as it looks,
beside the colliders the checks test. A rover whose rockers a mimic couples no longer gets the note
"grip not checked", which named them a gripper's fingers.

### Added

- The GUI's 3D view draws the render meshes: what the asset looks like, beside the colliders,
  which the checks test. A switch above the view shows the colliders, both (the colliders
  see-through over the render meshes) or the render meshes, and a replay moves them with their
  bodies. WebGL 2 draws them, so a robot from CAD fits: AgiBot's G2 has 548,025 triangles, LeKiwi
  1.2 million, and a rover based on JPL's Open Source Rover 4.6 million, which the 2D canvas could
  not draw. `inspect --render-meshes FILE` writes them to a binary file, in the frame of their
  bodies, with each mesh's colour from its material (docs/gui.md, sections 5.3 and 6.6). No check
  reads them.

### Changed

- The reader turns a mesh's faces into triangles without a loop over the faces: a mesh collider of
  a million quads takes 0.06 s, not 1.4 s. The triangles are the same, in the same order.

### Fixed

- In a narrow window, a long file path under the inspector's title made the page scroll sideways.
  It now wraps.
- The notes of 0.15.0 compared LeKiwi's elbow in HOLD, 42.111 deg in Newton 1.9, with PhysX's
  41.366 deg. That PhysX number comes from a run on spec 0.12. On spec 0.16, PhysX gives 35.388 deg,
  with the same verdict. Of PhysX's numbers for LeKiwi, only HOLD's changed from spec 0.12 to 0.16,
  most likely by spec 0.15's base hold (0.13.0). The DRIVE number there, PhysX 14.5 deg, holds. No
  check's rule or number changes.
- "grip not checked" named a rover's rockers as a gripper's fingers: a joint that another one follows
  (a mimic) looked like a finger, and a rover's differential couples its rockers that way. Leo
  Rover's URDF from fictionlab got the note, and so would JPL's Open Source Rover as ProofmassEngine
  builds it. A mimic pair whose joint or follower is a wheel or carries one is now a suspension,
  not fingers (docs/spec.md, section 3). The note changes no verdict, so the spec version stays
  0.16.

## [0.15.1] - 2026-12-16

The checks follow docs/spec.md, version 0.16, as in 0.15.0, and their results do not change. The
GUI's inspector shows how the USD writes each body, joint, drive and collider, the GUI keeps what
the user typed or chose when they go to another page, and it takes the look of proofmass.com.

### Added

- The inspector's tree of USD prims: every prim of the stage, with the variants selected, beside
  the picked prim's type, applied schemas, authored attributes and relationships, and what the
  checks read of it: the body, the joint, or the collider and its physics material. "Physics
  prims" shows the prims with a Physics, PhysX, MuJoCo or Newton type, schema or attribute, and
  the prims above them; "All prims" shows render meshes and looks too. A search finds a prim by
  name or type. A pick in the tree marks its joint or tints its body in the 3D view, and a joint
  picked in the view picks its prim (docs/gui.md, section 6.5). It replaces the list of the joint
  prims' attributes. `inspect` gives the prims as `prims`.
- The inspector's bodies: density (the mass over the volume of the colliders as written), centre
  of mass, principal moments of inertia, and the approximations and physics materials of the
  colliders. A click on a body tints it in the 3D view. `inspect` gives `inertia`, `volume` and
  `density` of each body.
- The inspector's physics materials: each one with its friction and restitution and the number of
  colliders it is bound to, and the colliders with none, which the checks give `DEFAULT_FRICTION`.
  On a rover based on JPL's Open Source Rover, all 267 colliders, the tyres too, have one
  aluminium material (dynamic friction 0.45); on LeKiwi, none of its 81 colliders has one.
- A drive's kind as the checks read it (position or velocity), its type (force or acceleration)
  and its target, which no check reads, in the inspector and in `inspect`.
- Browse… next to each path of the GUI: the folder to open, the assets of a new batch (a folder or
  a USD file), the Python of each engine and the workspace. The server opens a dialog of the
  operating system with tkinter, because a browser never gives a page a folder's full path. It
  offers the dialog only on a loopback address with a screen, so not in a container (docs/gui.md,
  section 4.4).
- The GUI's home page lists the results folders opened before ("Opened before"), up to 8, kept in
  the settings file, so they open again with one click after a restart.

### Changed

- The GUI takes the look of proofmass.com's "Work with us": always graphite, the site's orange
  button for the main action, with its arrow on New batch, Open folder and Start the batch, and
  page titles as large as the site's. New batch moves to the bar, as the site's "Test your
  model". The 3D view and the replay's chart are ash, a lit window on the graphite, as the site's
  3D views. Before, the GUI followed the system's light or dark theme. The HTML report does not
  change (docs/gui.md, section 7).
- In a narrow window the GUI's bar takes two lines and the fields fit the window. Before, the bar
  and the path fields ran past its edge, and a batch's path ran over its name.
- The 3D view draws a convex hull of more than 64 points as the hull of 64 of them, and says how
  many hulls it draws so. The checks still use the whole hull. Before, LeKiwi's 81 hulls had
  124,048 triangles, over the view's limit of 100,000, and the view drew none of them; now it draws
  9,620. `inspect --geometry` gives such a hull's own number of points as `shown_of`.
- New batch keeps its form in the tab: a look at a file in the inspector, at the settings, or a
  reload, used to empty it. Starting the batch, or Clear the form, forgets it. A search again keeps
  the files ticked before, and ticking a file keeps the keyboard's place.
- Settings save a field when the user leaves it, and when they leave the page with it changed.
  Before, a Python typed without Save was lost. "Save and test" is now Test.
- The inspector keeps the picked prim, the search and the "All prims" switch in the page's address,
  so back, forward and a reload show the tree as the user left it.
- While a batch runs, the list of its commands stays open and text selected in a log stays
  selected; both were drawn again every 1.5 s. The filter of the matrix keeps the text cursor when
  an asset ends.
- A tab left open from before the GUI started again says to open the new address the command
  printed, not only "no token, or a wrong one".
- New batch asks the server for the commands only when an asset is ticked, so its page no longer
  leaves an error 400 in the browser's console.

### Fixed

- Saving the GUI's settings in a session started with `--workspace` wrote that workspace into the
  settings file. The file now keeps its own workspace.

## [0.15.0] - 2026-12-14

The checks follow docs/spec.md, version 0.16, as in 0.14.0. The Docker image has Newton 1.9.0, so
Newton results of 0.14.0 and 0.15.0 can differ: LeKiwi gets the same verdicts, with other numbers.
PhysX results do not change.

### Changed

- The Docker image has Newton 1.9.0, with Warp 1.20.1, MuJoCo 4.1.0 (the package `mujoco-core`),
  MuJoCo Warp 4.1.0 and the Newton USD schemas 0.9.0. It had Newton 1.7.0, Warp 1.19.0, MuJoCo
  and MuJoCo Warp 3.15.0, and the schemas 0.7.0. Warp 1.20 still needs a driver of the R580 series
  or newer (docs/docker.md). Some of Newton's numbers move with it. LeKiwi gets the same verdicts,
  but in HOLD the elbow of the original model sags 42.111 deg, not 40.919 (PhysX 41.366), and in
  DRIVE the model with plastic masses and rollers turns 10.7 to 12.2 deg, not 18.6 to 19.2
  (PhysX 14.5).
- In Newton, the grip box's geom has a higher MuJoCo priority than the asset's
  (`mujoco:geom_priority`), so a contact with the box takes the box's solref, friction and condim.
  The box set `mujoco:geom_solmix` before, which Newton 1.9 ignores, since MuJoCo 4.1 has no
  per-geom solmix: each pad of the GPU tests' gripper then sank about 0.5 mm into the box. The
  box's friction, `GRIP_FRICTION`, is now the contact's, not the larger of the box's and the pad's.
  This works with Newton 1.7 too (docs/spec.md, section 5).
- docs/spec.md, section 5: why the engine does not use Newton's `SolverSteel`. The rules and their
  numbers do not change, so the spec version stays 0.16.

### Fixed

- A skipped check named a robot "a ackermann robot" or "a skid_steer robot". It now says
  "an Ackermann robot" and "a skid-steer robot".

## [0.14.0] - 2026-12-13

The checks follow docs/spec.md, version 0.16, so results of 0.13.0 (spec 0.15) and of this
version are not compared.

### Changed

- Spec 0.16: STEER commands an Ackermann robot that steers at the rear too, as a rover based on
  JPL's Open Source Rover does: six driven wheels, the middle ones on the axle, steering at the four
  corners. The turn's centre is on the line across the robot through `axle_center`; each steering
  joint points its wheel at it (a joint behind the axle turns its wheel right in a left turn), and
  the joint that turns furthest for its range turns `STEER_FRACTION` of it. Each driven wheel gets
  the speed of its own circle around the centre, not that of a wheel on the axle's line on its side.
  A car whose rear wheels are driven and whose front wheels have the same range gets the same
  commands as before. An Ackermann description must give each steering joint ahead of or behind
  `axle_center`, with straight ahead between its limits; the checks no longer read `wheelbase`
  and `front_track` (docs/spec.md, section 4.2; docs/wheeled-robots.md).

## [0.13.0] - 2026-12-11

The checks follow docs/spec.md, version 0.15, so results of 0.12.0 (spec 0.14) and of this
version are not compared.

- Spec 0.15 holds a wheeled robot's base where the file puts it, with no floor, in LOAD, the drive
  checks and PASSIVE, in every engine. STAND, DRIVE, STRAFE, TURN, STEER and the scenarios still
  put the robot free on the floor (Changed).

`results.json` gives a SHA-256 of every layer of the asset, and the GUI matches runs by it, so two
versions of an asset with the same root file are no longer the same asset (Added). The replay draws
the floor only under a clip whose engine had one (Changed).

### Added

- `asset.layers` and `asset.layers_sha256` in `results.json` (docs/spec.md, section 6).
  `asset.sha256` is the SHA-256 of the root file only, so two versions of an asset whose physics
  is in its payloads can have the same one: LeKiwi in steel (17.32 kg) and in plastic (3.10 kg)
  both gave `0f68d5c6…`. `asset.layers` lists the SHA-256 of each file of the asset's layers: the
  root file, and every sublayer, reference and payload under it, in every variant. Textures and
  materials are not in it. `asset.layers_sha256` is one SHA-256 of that list, as
  `sha256sum --text` prints it, and tells the two LeKiwis apart (`bd522cca…` and `5783c849…`).
  They are new optional fields and `asset.sha256` keeps its meaning, so `schema_version` stays 1.
- The GUI matches runs by `layers_sha256`, in Compare and when it pairs two folders, so the two
  LeKiwis are no longer the same asset there. A pair with results of 0.12.0 and older is still
  matched by the root file's SHA-256, and Compare says so. A run's page, the HTML report and the
  CSV show both SHA-256s. `inspect` and the replay's header also give `layers_sha256`, and the
  player compares it to say that the asset changed after the run (docs/gui.md, sections 5.5, 6.7
  and 6.11).
  
### Changed

- docs/spec.md, SLOPE: why a braked robot holds within 0.05 m, and what that limit decides for a
  robot that creeps. The rule and its numbers do not change, so the spec version stays 0.14.
- Spec 0.15: LOAD, the drive checks and PASSIVE hold a wheeled robot's base where the file puts it,
  with no floor, in every engine, as they hold the base of any held asset (spec 0.5). `BASE_LIFT` is
  gone: the base was held 0.05 m up, over the floor, and a passive suspension could swing a wheel
  down onto the floor short of the joint's limit. The bogie of a rover based on JPL's Open Source
  Rover turns to +45.5 deg, but its front wheel met the floor at about +21 deg, and PASSIVE failed.
  STAND, DRIVE, STRAFE, TURN, STEER and the scenarios still put the robot free on the floor
  (docs/spec.md, sections 1 and 3). Results of spec 0.14 and 0.15 are not compared.
- The GUI's replay draws the floor only under a clip whose engine had one. `replay.bin` gives each
  clip its `floor`: the height in m, or null. A wheeled robot's held clips have null, so a PASSIVE
  clip of a rocker-bogie no longer shows a wheel going through a floor that the engine did not
  have. Replays of 0.12.0 and older have no `floor`, and the player draws the run's floor under
  every clip, as before. It is a new field of a clip, so the replay format stays 2 (docs/gui.md,
  sections 5.5, 6.6 and 6.11).

## [0.12.0] - 2026-12-07

The checks follow docs/spec.md, version 0.14, so results of 0.11.0 (spec 0.10) and of this
version are not compared.

- Spec 0.11 adds a note on masses of one density, with its numbers. No check's rule or number
  changes.
- Spec 0.12 adds robots on omni wheels: the drive `omni`, and STRAFE, which drives such a robot
  sideways. DRIVE and TURN run on them too; their rules and numbers do not change.
- Spec 0.13 adds scenarios, which run only with `--scenarios`. No check's rule or number changes,
  and a run without the option gives the results it gave.
- Spec 0.14 gives a contact with the floor the same friction in every engine, so results of the
  checks on the floor can differ, most of all in Newton (Changed).

Newton now runs the wheeled checks, which it reported as N/A before. PhysX's floor is now one
plane, so PhysX results of the checks on the floor can differ: Isaac Sim's TurtleBot3 now fails
DRIVE in PhysX, and Limo fails TURN (Fixed).

### Added

- Scenarios (spec 0.13, section 7): `run --scenarios` runs them after the checks, in the same start
  of the engine. A scenario changes the world, never the asset, and gives numbers. Its verdict is
  MEASURED when the asset gives no rating to judge them, PASS or FAIL against the rating, FAIL on a
  simulation fault (NaN, the robot `FAULT_DEPTH` = 0.02 m through the floor, or `FAULT_RISE` = 1.0 m
  up), or N/A with the reason. A FAIL fails the run. `results.json` gets an optional `scenarios`
  field, in the form of `checks`, so `schema_version` stays 1.
- SLOPE, the first scenario: gravity tilts by `SLOPE_ANGLES` = 5 to 30 deg, in steps of 5, and the
  floor stays level. Four cases each find the steepest slope the robot passes: braked facing up,
  facing down and sideways (in `SLOPE_HOLD_SECONDS` = 4.0 s, it never gets farther than
  `SLOPE_HOLD_MOVE` = 0.05 m from its start, and never leans more than `SLOPE_TIPPED_DEG` = 45 deg),
  and climbing with DRIVE's command (at least `SLOPE_CLIMB` = 0.9 of the commanded speed). The
  detail says why a case stops: it tips over, the wheels turn, it rocks, it slides, the wheels slip,
  or the wheels turn at a part of their command. Each contact of the robot gets min(own,
  `SLOPE_FRICTION` = 0.5) and at least `MIN_FRICTION` = 0.01 in both engines: the floor gets
  `MIN_FRICTION`, and PhysX takes the larger friction of two, as Newton does.
- `max_slope` in `SimReady_Metadata.mobile` (docs/wheeled-robots.md): the slope a robot is rated
  for, in degrees. SLOPE judges every case against it.
- The GUI: a Scenarios tick box in New batch, the scenarios below the checks in the asset view, a
  column for each in the matrix, rows in Compare, and both in the HTML and CSV report. MEASURED has
  its own sign, ○.
- STRAFE (spec 0.12): a robot on omni wheels drives sideways along +Y at the test speed for
  `DRIVE_SECONDS`, and must pass DRIVE's rule turned to +Y: it moves toward +Y, at the commanded
  speed within `DRIVE_SPEED_TOL`, with a drift along X under tan(`DRIVE_YAW_TOL_DEG`) of the
  distance and a heading change under `DRIVE_YAW_TOL_DEG`. No new number. It is N/A for the other
  drives, and STEER is N/A for an omni robot. An omni wheel rolls across its rim only when its
  rollers turn, and STRAFE needs the rollers of other wheels than DRIVE does: on LeKiwi, DRIVE
  turns those of its two front wheels only, STRAFE those of all three. LeKiwi's URDF makes each
  omni wheel one body, rollers and all. In Newton, with drives of our own (the URDF has none), it
  drives sideways at 0.028 m/s of the 0.120 m/s commanded and fails STRAFE and DRIVE, but turns
  in place within TURN's rule. With the rollers of the same wheel mesh as bodies of their own, it
  passes all three: sideways at 0.110 m/s (docs/spec.md, section 4.2).
- A robot on four omni wheels in an X among the test assets, with barrel rollers on free joints,
  so the GPU tests run STRAFE. It passes STAND, DRIVE, STRAFE and TURN in Newton. On three wheels,
  as LeKiwi's, it turned about 1 deg/s in DRIVE in Newton, more than DRIVE allows; it is its own
  mirror image about X and about Y, so neither DRIVE nor STRAFE has a side to turn to.
- The drive `omni` in `SimReady_Metadata.mobile`, and an optional `roll` for each wheel: the
  direction, (x, y), in which a positive speed of the wheel (with its `spin`) rolls the robot. It
  is (1, 0), forward, when the description does not give it. DRIVE, STRAFE and TURN give each
  driven wheel of an omni robot the speed that rolls the robot as the check wants: the robot's
  velocity at the wheel, along its roll, over its radius, times its spin. Its track is twice the
  mean distance of the driven wheels from `axle_center`, and TURN expects 2 × speed / track, as
  for a differential robot (docs/wheeled-robots.md). An omni robot that DRIVE sends the wrong
  way gets no hint to turn the model: its wheels' rolls, not its front, decide where it goes.
- `describe-wheels` proposes an omni description when the axes of two driven wheels are more than
  about 25 deg apart (`OMNI_AXES`), with at least three driven wheels. Each wheel's roll is its
  axis × Z.
- "mass not checked" (spec 0.11): a note, `bodies_of_one_density` in `results.json` (a new optional
  field) and a mark next to the verdict in the GUI and the HTML report, when at least 3 different
  parts of one density hold at least 80 % of the mass the USD gives, as when a CAD tool gives every
  part its default material. No check tests a body's mass. LeKiwi's URDF, in USD from Isaac Sim
  6.1's URDF converter (urdf-usd-converter 0.3.2), gives 40 of its 45 bodies, 98 % of its 17.3 kg,
  7853 kg/m³: steel, Autodesk Fusion's default material. It passed every check that ran, and now
  carries the mark. No asset of Isaac Sim or Lightwheel among the test assets, nor PreciseFlex,
  carries it. A body's density is its mass over the volume of its colliders as the USD writes
  them (docs/spec.md, sections 2 and 3). The note changes no verdict.
- Newton runs STAND, DRIVE, TURN and STEER. A wheeled robot's joint checks hold its base, so
  Newton's importer fixes it to the world; the wheeled checks need it free on the floor, so the
  engine builds a second model of it for them. The wheels get velocity targets and the steering
  joints position targets, as in PhysX. TurtleBot3, Create 3, Jackal and Jetbot from Isaac Sim pass
  every wheeled check in Newton, with the same numbers in two runs. In PhysX, on its new floor
  (Fixed), TurtleBot3 fails DRIVE. Jackal, a skid-steer robot, turns at 68.2 deg/s in Newton and
  at 79.8 deg/s in PhysX. Jetbot turns 13.3 % slower than commanded in Newton,
  within TURN's 15 %: MuJoCo gives its frictionless caster balls the floor's friction
  (docs/spec.md, section 5).
- Newton caps a velocity drive's damping at 1000 times the inertia that its joint moves, divided by
  the step. Isaac Sim gives each wheel 1e7 N m s per degree, 1e8 to 1e10 times that ratio, and
  MuJoCo, which solves the damping implicitly in single precision, then spun TurtleBot3, Create 3
  and Jackal in place or lifted them off the floor. A position drive keeps its damping
  (docs/spec.md, section 5).
- A small Ackermann car among the test assets, so the GPU tests run STEER, and a GPU test of a car
  whose wheels have Isaac Sim's damping.

### Changed

- `describe-wheels` on robots with an arm or omni wheels. A joint with a position drive is not a
  wheel: an arm's joint about a horizontal axis was one before. A wheel joint on a body that
  another wheel joint turns is a roller, not a wheel. A joint about a vertical axis with a
  position drive is a steering joint only when a wheel is below it: an arm's pan joint stopped
  the proposal before. A wheel's radius and centre come from the colliders of every body that
  its joint turns, not only the body on the joint, so a wheel whose rollers are bodies of their
  own gets their rim. On Isaac Sim's TurtleBot3, Create 3, Jackal, Jetbot, Limo and Leatherback,
  it gives the same as before.
- The titles of DRIVE and TURN fit omni robots too: "drives straight along +X at the commanded
  speed" (it began "all driven wheels forward") and "turns in place at the expected rate". `results.schema.json` has STRAFE in its lists of checks, and the GUI shows five wheeled
  checks.
- Spec 0.14: a contact of the asset with the floor gets the same friction in every engine: the
  friction of the asset's collider, at least `MIN_FRICTION` = 0.01. A collider with no physics
  material gets `DEFAULT_FRICTION` = 0.5, PhysX's default, in Newton too, where it got Newton's own
  1.0. The floor has `MIN_FRICTION`, and each engine gives a contact the larger friction of its two
  colliders: MuJoCo always does, and PhysX's floor material has the combine mode "max", which wins
  over the mode of any other material (docs/spec.md, section 1). Before, a contact in Newton got at
  least the 1.0 of Newton's floor, and in PhysX the mean of the collider's friction and the floor's
  0.5, unless the collider's material set another combine mode. Results that can differ: the checks
  on the floor (DROP, STAND, DRIVE, STRAFE, TURN, STEER), in Newton on every asset, in PhysX on an
  asset whose colliders have a physics material. The numbers under Added and Fixed are of spec 0.13.
  On Isaac Sim's robots in Newton, no verdict changed, and two runs gave the same numbers:
  - Jetbot's caster balls have friction 0: it turns at 199.3 deg/s for 200.2 (173.6 before), and
    its centre moves 0 mm (19 mm before).
  - Jackal's wheels have friction 0.2: it turns at 85.8 deg/s (68.2 before), and its centre moves
    86 mm (105 mm before).
  - TurtleBot3 and Create 3 have no physics material. TurtleBot3 drifts 36 mm in DRIVE (16 mm
    before) and turns 2.3 deg (1.0 before). Create 3's numbers change by less than 1 %.

  LeKiwi's URDF gives no physics material. With its rollers as bodies of their own, it now fails
  DRIVE and STRAFE in Newton: its wheels slip at the start, and in two runs it turned 3.9 and
  4.8 deg in DRIVE (0.1 before), more than DRIVE's 3 deg, and drove sideways at 0.104 and
  0.105 m/s of the 0.120 commanded (0.110 before). With plastic masses as well, it passed every
  check that ran and now fails DRIVE: it turns 18.7 deg (2.8 before). PhysX, which gave its wheels
  0.5 before too, fails the same checks.

  In PhysX, of Isaac Sim's TurtleBot3, Create 3, Jackal, Jetbot and Limo, only Jackal's numbers
  changed. Its wheels' 0.2 has no combine mode, so with the floor's 0.5 it gave a contact the mean,
  0.35, and now 0.2. Jackal turns at 86.0 deg/s (79.8 before; Newton 85.8), and its centre moves
  162 mm (176 mm before). Jetbot's caster balls, 0 with the combine mode "min", now get 0.01, and
  its numbers do not change.

### Fixed

- Newton loads only the asset's default prim and the prims below it, as the reader and PhysX do
  (docs/spec.md, section 5). Before, Newton's importer read the whole stage, so prims beside the
  default prim reached Newton alone. Isaac Sim's Jetbot, Jackal and Create 3 have their own floor
  there, and Jetbot also a physics scene with gravity 10 m/s². In Newton, Jetbot and Create 3
  stood on their own floor, 1 mm above the checks' floor, and Jetbot fell at 10 m/s², not
  `GRAVITY`. Bodies, masses and joints do not change. Newton results that can differ: the checks
  on the floor (DROP, STAND, DRIVE, TURN, STEER) of an asset with a floor or a physics scene beside
  its default prim. On the Isaac Sim robots, no verdict changed. DROP of `jetbot.usd` and
  `create_3.usd` now ends 0.31 and 0.42 mm below the checks' floor, not 0.59 and 0.58 mm above it.
  The arms (CRX-10iA/L, Franka Panda, Gen3, UR5e, 2F-85), TurtleBot3 and Jackal give the same
  numbers. The numbers of the wheeled checks under Added are with this fix.
- PhysX's floor is one plane, with a physics material of its own: friction 0.5, static and dynamic,
  and restitution 0 (docs/spec.md, section 5). Spec 0.14 then gives it `MIN_FRICTION`, with the
  combine mode "max" (Changed). Before, the engine used Isaac Sim 6.1's ground
  plane (`isaacsim.core.api` GroundPlane) as it is, with two colliders at the same place: a plane,
  and a triangle mesh that GroundPlane makes a collider too. A robot's weight split between them.
  On the mesh, PhysX gives a cylinder collider (`UsdGeom.Cylinder`) far too much friction:
  TurtleBot3, sliding sideways on a floor of friction 0.2, met 0.55, and on the plane alone 0.20.
  The mesh also had GroundPlane's own material, with friction 0.5 and restitution 0.8, so a body
  bounced on it. The plane had no physics material and took PhysX's default, with friction 0.5.
  Now the mesh has no collider, and the plane has the floor's material. PhysX results that
  can differ: the checks on the floor (DROP, STAND, DRIVE, TURN, STEER), most of all on robots whose
  wheels are cylinders, as TurtleBot3, Create 3, Jackal and Limo from Isaac Sim are. On the ten
  Isaac Sim files of these robots and Jetbot, two verdicts changed:
  - TurtleBot3 fails DRIVE: it turns 6.2 deg (2.5 before) and drifts 132 mm sideways over 1.23 m
    (55 mm before), more than DRIVE's 3 deg. Its wheel joints turn the wheels by 1.57 rad, not
    pi/2, so both wheel axes are 0.046 deg off level, and PhysX puts each cylinder wheel's weight on
    one rim. While the wheels slip at the start, the two wheels then push unequally.
  - Limo fails TURN: its centre moves 339 mm while it turns in place (158 mm before), more than
    its track of 175 mm. It turns at 59.7 deg/s (72.4 before). PhysX does not split Limo's weight
    evenly between its four wheels: two diagonal wheels carry 54 % of it, so their friction pushes
    the robot sideways. Its left wheels also wobble: their cylinders are turned by 1.57 rad, not
    pi/2, so they are 0.046 deg off the axis that the wheels turn about. With the cylinders on that
    axis, the centre still moves 237 mm.

  Other numbers that changed: Jackal turns at 79.8 deg/s (68.2 before), and its centre moves 176 mm
  (277 mm before). Create 3 turns at 241.5 deg/s (235.4 before) for 245.9, and drifts 28 mm in
  DRIVE (42 mm before). DROP ends slower on every robot, since the floor does not bounce: Jackal at
  0.0001 m/s (0.0118 before). Jetbot turns at 200.1 deg/s (200.0 before).
- The GPU tests' rover passes STAND, DRIVE and TURN in PhysX on the one-plane floor. On it, the
  rover with cylinder wheels turned 3.8 deg in DRIVE, more than DRIVE's 3 deg; with ball wheels it
  passed DRIVE, but its centre moved 53 mm in TURN, which wants less than 50 mm. The rover has no
  caster, and its centre of mass came from its box, 0.05 m above the axle: the base balanced on
  the axle and fell at the smallest push. In Newton, with the centre of mass 2 mm in front of the
  axle, the base fell onto its end in STAND (tilt 29.9 deg), and its centre moved 62 mm in TURN.
  The rover's centre of mass is now 0.05 m below the axle, and the base hangs from it: in Newton
  the rover passes all three, and its centre moves 0 mm in TURN. Its wheels stay balls, as Jetbot's
  are: a ball touches the floor at one point under its centre. The 3D-view test reads cylinders
  from the car. docs/spec.md, section 5, says how PhysX's own cylinder touches the plane, and why
  the engine keeps it.
- The GPU tests' omni robot passes DRIVE in PhysX. Its rollers had no physics material, so they got
  PhysX's default friction, 0.5, and PhysX drove it at 0.426 m/s of the 0.500 commanded in DRIVE,
  under the 0.450 that DRIVE wants; Newton, at 0.459. Both engines drive an omni robot slower than
  commanded, the more so with less friction, and PhysX more than Newton: neither PhysX's limit of 64
  vertices on a convex hull nor heavier rollers explains it (docs/spec.md, section 5). The rollers
  are now rubber, with friction 1.0, as an omni wheel's are. The robot passes DRIVE and STRAFE in
  PhysX, and Newton drives it at 0.476 m/s in both. In a probe with every collider of the robot at
  1.0, PhysX drove it at 0.457 m/s in DRIVE and 0.453 m/s in STRAFE.

## [0.11.0] - 2026-12-03

The checks follow docs/spec.md, version 0.10. A joint's speed limit for its axis comes from
`PhysxJointAxisAPI` first and from `newton:velocityLimit` last, so results of spec 0.9 and 0.10 are
not compared. A note in Newton names a joint's PhysX friction efforts, the form in which Isaac
Sim's importers will write joint friction after 6.1.

### Added

- A note in every engine but PhysX for each joint with PhysX friction efforts:
  `physxJointAxis:<axis>:staticFrictionEffort` and `dynamicFrictionEffort` (PhysxJointAxisAPI),
  with their values, in N m about a revolute joint and in N along a prismatic one. NVIDIA says that
  after Isaac Sim 6.1, Isaac Sim's URDF and MJCF importers write a joint's friction in this form,
  not as `physxJoint:jointFriction`, which proofmass-check already noted. Newton reads neither
  form, so a joint that friction holds still in PhysX can pass PASSIVE in Newton (docs/spec.md,
  section 5). The note changes no verdict.

### Changed

- Spec 0.10: the reader takes a joint's speed limit from `physxJointAxis:<axis>:maxJointVelocity`
  (`PhysxJointAxisAPI`) for the joint's own axis: `angular` on a revolute joint, `linear` on a
  prismatic one, `rotX` to `rotZ` on a D6 joint. It reads `physxJoint:maxJointVelocity` only when
  the axis has no value. The PhysX schema in Isaac Sim 6.1 says that the axis's value takes
  precedence, and both are in deg/s or m/s. Before, the reader read only
  `physxJoint:maxJointVelocity`. So an asset that writes a speed limit per axis got the wrong limit
  in SPEED, in the time each move gets, and in the speed limits that the engine gives Newton
  (docs/spec.md, section 2). An asset that writes only `physxJoint:maxJointVelocity` gets the same
  results as before.
- Spec 0.10: when a joint has no PhysX speed limit, the reader takes it from `newton:velocityLimit`
  (`NewtonJointAPI`), in the same units, for every axis of the joint. Isaac Sim 6.1's URDF importer
  writes a joint's speed limit only there: its upstream converter (urdf-usd-converter 0.3.2) turns
  URDF's rad/s into deg/s, and Isaac Sim 6.1 no longer writes `physxJoint:maxJointVelocity` from
  it. PhysX reads `newton:velocityLimit` from omni.physx 110.3.1 on. Before, such an asset had no
  SPEED check, its moves got no extra time for their speed limit, and the engine gave Newton no
  speed limit for it (Newton's MuJoCo solver applies none of its own). A PhysX value still comes
  first.

## [0.10.0] - 2026-12-02

The checks follow docs/spec.md, version 0.9. In Newton, the grip box's contacts are hard, as in
PhysX, so Newton results of spec 0.8 and 0.9 are not compared; PhysX does not change.

### Fixed

- Newton: GRIP said NOT GRIPPED for Brooks PreciseFlex 400 since 0.8.0, and SHAKE did in some runs,
  while the box did not slip. MuJoCo's contacts are soft: with their default time constant (0.02 s),
  the pads sank into the light box until the contact's spring carried the squeeze. They sank 1.8 mm
  while the box touched each pad at 4 points, and 6 mm after the contacts on a pad dropped to one
  point, which at 0.0005 s happened during the close. The finger then ended 2.5 mm from its
  closing limit, within `LIMIT_TOL`, which GRIP reads as a gripper that closed past the box. The
  box's contacts are now hard, as in PhysX: the shortest time constant MuJoCo advises (two steps),
  with critical damping. The pads now sink under 0.05 mm, and the finger ends 8.1 mm from its limit
  (docs/spec.md, section 5). The friction coefficient and condim do not change. MuJoCo's friction
  takes the same time constant, so in Newton a held box now creeps less under a pull: on
  ProofmassEngine's test gripper, it slides 0.0 to 0.2 mm, not 0.3 to 1.9 mm. Its overrated fault
  still fails GRIP and SHAKE, with the box lost at 8.5 kg as before.

## [0.9.0] - 2026-12-02

The checks follow docs/spec.md, version 0.8, as in 0.8.0, and decide the same. The replay also
records the force at each joint, in format 2 of `replay.bin`, which the GUI of 0.8.0 and older does
not open. Newton runs faster, with and without `--replay`.

### Added

- The replay records the force at each revolute and prismatic joint, and the player draws it
  (docs/gui.md, sections 5.5 and 6.11). At each joint, a ring or an arrow shows the force in the
  direction it turns or moves the joint. A full ring is the drive's max force; it is amber from 80 %
  of it, and red at it. A chart below the view gives the force at the chosen joint over the clip,
  with the max force. Newton gives the drive's force (MuJoCo's `qfrc_actuator`). PhysX gives the
  force along the joint's axis (`get_measured_joint_efforts`): the drive, and also the limit and
  friction when they act. PhysX gives none for joints between free bodies.

### Changed

- `replay.bin` is format 2: the header lists the joints (`joints`), and each frame ends with the
  force at each of them. The first frame of a clip has none, because it comes before any step. The
  GUI and `replay.read` still read format 1, without forces. Recording reads the forces only, so
  `results.json` stays the same with and without `--replay`. In Newton, the forces add under
  0.5 % to a run with `--replay` (docs/gui.md, section 5.5).
- Newton runs each step in a CUDA graph. The steps of an operation that did not fill a graph of 50
  steps (64 with `--replay`) ran one at a time, and so did those of SHAKE. They now run in graphs
  of 32, 16, 8, 4 and 2 steps. A step takes about 0.2 ms in a graph, and 5 to 10 ms outside one.
  So `--replay` adds under 1 % to a run of the test assets, not 14 to 46 %, and a run of the test
  gripper takes 69 s without it, not 101 s (docs/gui.md, section 5.5). The kernels run in the same
  order as before, and a replay's frames come at the same steps.

## [0.8.0] - 2026-12-01

The checks follow docs/spec.md, version 0.8. Newton steps at 0.0005 s, so Newton results of spec
0.7 and 0.8 are not compared; PhysX does not change. A Docker image with Newton and the GUI is
published for the first time.

### Added

- `gui --host`: the address the GUI listens on, for a container (`--host 0.0.0.0 --port 8765`, with
  the port published as `127.0.0.1:8765:8765`). It needs `--port`. The default stays 127.0.0.1,
  and the Host check still answers only `127.0.0.1` and `localhost` with the server's own port
  (docs/gui.md, section 4.2).
- The GUI takes an engine's Python from `PROOFMASS_ISAAC_PYTHON` (PhysX) or
  `PROOFMASS_NEWTON_PYTHON` (Newton) when its settings file gives none, as ProofmassEngine does.
  The settings page names the variable and does not copy its value into the file (docs/gui.md,
  section 4.1).
- A Docker image with Newton 1.7.0, usd-core and the GUI, `ghcr.io/proofmass/proofmass-check`, which
  each release publishes (docs/docker.md). Its packages come from `docker/requirements.txt`, with
  versions and hashes. CI builds it and runs it without a GPU (`docker/smoke_test.py`). PhysX is not
  in it: Isaac Sim's licence does not let others distribute it.

### Changed

- Spec 0.8: Newton steps at 0.0005 s, not 0.002 s. MuJoCo, Newton's solver, treats a drive's
  stiffness explicitly, so a stiff drive on a light link missed its target at the longer step in
  Newton alone. Of Isaac Sim's arms, Fanuc CRX-10iA/L now passes TRACK (J4 missed by 17.5 deg),
  Kinova Gen3 passes LIMIT (joint_6 went 4.1 deg past) and Franka Panda's joints 5 and 6 pass
  TRACK (33 deg), as in PhysX. Universal Robots UR5e still fails HOLD and TRACK in Newton alone. A
  Newton run of an arm takes about 3.5 times longer; a replay still has 31 frames per second.
  Results of spec 0.7 and 0.8 from Newton are not compared. PhysX does not change.

### Fixed

- `run --engine newton` with no GPU stops with a one-line error and status 2. Before, it stopped
  with Warp's traceback and status 1, which means that a check failed.

## [0.7.0] - 2026-12-01

The checks follow docs/spec.md, version 0.7. A mesh collider is read as its `physics:approximation`
builds it, so INERTIA ratios change; no verdict of Isaac Sim's robot files changed.

### Changed

- Spec 0.7: the reader builds a mesh collider from its `physics:approximation`, as Newton does:
  `convexHull` gives the hull of its points, `boundingSphere` a sphere and `boundingCube` a box.
  Before, every mesh collider kept all its points. Isaac Sim's Jetbot had 1,168,820 collider points
  and now has 8,715, and its two caster balls are spheres, not meshes. INERTIA compares a body's
  inertia with its collider points, and a hull keeps only the outer ones, so its ratios change: by
  up to 7 % on the Fanuc CRX-10iA/L, 44 % on the Robotiq 2F-85 and 43 % on the Franka Panda. No
  verdict of Isaac Sim's 16 robot files changed. Results of spec 0.6 and 0.7 are not compared.
- proofmass-check needs scipy (`scipy>=1.11`) for the convex hull. Isaac Sim's Python has it.

## [0.6.1] - 2026-11-30

The checks follow docs/spec.md, version 0.6, as in 0.6.0. No verdict changes. A wheeled robot whose
wheels have no force limit carries "torque not checked", and Newton gives a one-line error for an
asset its importer refuses.

### Added

- "torque not checked": a note, `wheels_without_force_limit` in `results.json` (a new optional
  field) and a mark next to the verdict in the GUI and the HTML report, when a wheeled robot's driven
  wheels have no force limit (`maxForce`). Their motors then give any torque, so STAND, DRIVE, TURN
  and STEER pass however weak the real motors are. Isaac Sim's wheeled robots have none.

### Fixed

- Newton: an asset its USD importer refuses with a `ValueError` or `NotImplementedError`, such as
  Isaac Sim's Leatherback with its joints written from the outer links in ("Reversed joints are not
  supported"), gives the one-line "Newton cannot load this asset" error, as a missing file does,
  not a traceback.

## [0.6.0] - 2026-11-30

The checks follow docs/spec.md, version 0.6. PASSIVE does not push a joint that its damper holds,
and the root body of an asset whose joints are written from the outer links in is its chassis, not
a wheel. Results of spec 0.5 and 0.6 are not compared.

### Changed

- Spec 0.6: PASSIVE does not push a joint that its damper holds, as a lock does. A joint whose
  damping-only drive needs more than `DAMPER_LOCK` = 10 times `HAND_FORCE` at the handle to cross
  its range in half the push is listed as held, with the push it would take; when every joint is
  held so, PASSIVE is N/A. Isaac Sim's iRobot Create 3 holds its wheel drops with 1e7 N s/m: PASSIVE
  pushed them with 2e5 N, on a robot of 3 kg, and failed in both engines. The rule that a
  damping-only drive on a wheeled robot is a wheel is gone: a wheel has no limits, so PASSIVE never
  pushed one, and the rule only hid such a suspension.

### Fixed

- The root body of an asset whose joints are written from the outer links in (spec 0.6, section 3).
  Isaac Sim's Leatherback has the part nearer the chassis as body1 of each joint, so the root body
  was "the first body no joint carries": its rear right wheel. The checks held the car by that
  wheel. The root is now the body a fixed joint holds to the world, else the one body no joint
  carries, else the body with the most joints: Leatherback's chassis. Of 49 other assets (Isaac
  Sim's arms and wheeled robots, Lightwheel's set, the test assets), none changes its root.

## [0.5.1] - 2026-11-29

The checks follow docs/spec.md, version 0.5, as in 0.5.0. In Newton, joint limits are hard, an
asset's self-collision flag and joint speed limits apply, and the spec says what Newton still does
differently from PhysX. Newton results of 0.5.0 and 0.5.1 can differ.

### Fixed

- The spec's reason for INERTIA (section 4.1): Franka Panda's joint1 does not fail in PhysX from its
  near-zero inertia alone. It fails when its joint 4, which rests outside its limits, is also
  pressed into a limit, as the joint checks do when they hold the rest pose: a plain Isaac Sim
  scene shows it, and with either fault fixed, joint1 behaves. The text said that the inertia alone was
  the cause, and that each link's mass sat within 0.6 mm of a point (it is 0.2 to 1.1 mm). The rule
  and its numbers do not change.
- Newton: joint limits are hard, as in PhysX. Newton's own default limit is a soft spring, so a drive
  sent past a limit went several degrees past it and bounced, and LIMIT failed: the unit arm by 5.5
  deg, Kinova Gen3 by 56 deg, Fanuc CRX-10iA/L by 96 deg. The engine now gives each revolute and
  prismatic joint MuJoCo's limit with a time constant of two steps, critical damping and an impedance
  near 1 (`mjc:solreflimit`, `mjc:solimplimit`), unless the asset authors its own limit.
- Newton: an articulation's `physxArticulation:enabledSelfCollisions` and each joint's
  `physxJoint:maxJointVelocity` apply, as in PhysX. Newton reads only its own self-collision flag,
  and its MuJoCo solver has no joint speed limit, so the links of an arm collided with each other and
  a drive swung far faster than the asset allows. The engine now copies the flag to
  `newton:selfCollisionEnabled` (unless the asset authors it) and keeps each joint speed within its
  limit after every step. Universal Robots UR5e had 44 unstable poses of 50 in STABLE and has none;
  Robotiq 2F-85 passes every check. Kinova Gen3's joint_6 and Franka Panda's joint1 and joint3 now
  go past their limits in Newton (4 and 66 deg): the colliding links had held them.
- The spec's notes on Newton (section 5). They said that Newton's joint limits are soft; the engine
  now makes them hard. They now also say which PhysX settings the engine gives Newton, and why a
  stiff drive on a light link can fail HOLD, TRACK or LIMIT in Newton alone: MuJoCo solves a drive's
  stiffness explicitly, and a drive at its force limit moves as if its link were far heavier. A
  FAIL of that kind is checked in PhysX before it is taken as a fault of the asset.

## [0.5.0] - 2026-11-27

The checks follow docs/spec.md, version 0.5. The spec holds the base of an asset with position
drives that is not fixed to the world, leaves out a D6 joint to the world with every axis free, and
adds INERTIA. A run can record the motion of every body (`--replay`), and the GUI plays it. Results
of spec 0.4 and 0.5 are not compared.

### Added

- The GUI plays the replay of a run (docs/gui.md, section 6.11). On a run's page, ▶ in a row of the
  measurements opens the inspector and plays the clips of that measurement in its 3D view, and
  "Replay the checks" starts at the first clip that is not ok. The view moves the colliders to
  each frame, and draws the target of a drive, a push, the grip box with its pull, and the path a
  wheeled robot drove. Controls: play and pause (Space), a time bar, one frame back and forward
  (← →), the previous and next clip, speed 0.1× to 2×, loop. The server sends a replay only when
  its id is the run's. A new batch has a Replay box, not ticked, which adds `--replay`; the HTML
  report says that a run has a replay.
- inspect gives `sha256`, of the root file, so the player can say when the asset changed after the
  run. A grip trial's clip also records `close_seconds`, `pull_seconds` and `shake_hz`.

- INERTIA (spec 0.5): each body whose USD gives its mass and inertia must have an inertia within
  `INERTIA_MIN_RATIO` = 0.01 and `INERTIA_MAX_RATIO` = 100 of that of its mass spread over its
  collider points (the traces). It reads the file and runs nothing, so it gives the same result in
  every engine, and runs even when LOAD fails. Isaac Sim's Franka Panda gives each link about
  1e-6 kg m² for 2 to 3 kg (7e-5 to 1.3e-4 of the reference), and its joint1 ran 75 deg past a
  target in PhysX; TurtleBot3 gives its 5 g caster 0.001 kg m² (870 times). 66 bodies of 13 other
  assets are within 0.28 and 1.32. The reader reads `diagonalInertia`. A new check ID in
  `results.schema.json`, and a new column in the GUI and the HTML report.
  The run page's table of measurements is now called Measurements: it lists bodies too.
- `proofmass-check run --replay`: also writes `replay.bin` next to `results.json`, with the pose of
  every body about 30 times per simulated second in each engine operation of each check: a settle,
  a move, a push, a drop, a drive, or a trial of the grip scene, with the grip box. Each clip
  carries the check, subject and case of the measurement it gives, so the GUI can play the clip of
  a measurement (docs/gui.md, section 5.5; the player is not built yet). `results.json` gets an
  optional field `replay` with the file's name and an id that the file also carries. Recording only
  reads the engine's state: a test runs each check with and without it and compares the results.
  In Newton, a CUDA graph has 16 steps in place of 50 when the run records. INERTIA and LOAD run no
  step, so they give no clip.

### Changed

- Spec 0.5: an asset with a position drive that is neither fixed to the world nor a wheeled robot is
  held. The checks fix its root body where the file puts it, as a scene fixes an arm, and give it no
  floor, so they test its drives and not how it stands. A note says so, and the GUI's inspector too.
  A gripper held in this way gets GRIP and SHAKE.
- Spec 0.5: a D6 joint between a body and the world with all six axes free, no limit and no drive is
  left out, and the engines switch it off; the asset is then held. Isaac Sim writes one at the root
  of an articulation (Franka Panda's `rootJoint`). PhysX kept the base in place with it, and gives
  the same results held. Newton did not build it, and LOAD failed: held, Franka builds and runs in
  Newton. inspect lists such joints in `free_roots`.

### Fixed

- PhysX held a wheeled robot's base turned to the world's axes. It now holds it as the file turns it.

## [0.4.1] - 2026-11-26

The checks follow docs/spec.md, version 0.4. No rule or number changed.

### Fixed

- The GUI did not load in 0.4.0: it stayed at "Loading…". The banner for "grip not checked" put an
  apostrophe inside a string in single quotes, so the browser could not read app.js at all. A test
  now parses every script of the GUI with Node.js, where Node.js is installed (it is on GitHub's
  runners).

## [0.4.0] - 2026-11-26

The checks follow docs/spec.md, version 0.4. Two rules changed, both from a run of the robots that
come with Isaac Sim 6.1: an asset fixed to the world gets no floor, and DRIVE takes one angle for its
heading and its sideways drift. Results of spec 0.3 and 0.4 are not compared.

### Added

- "grip not checked": a note, `gripper_without_site` in `results.json` (a new optional field) and a
  mark next to the verdict in the GUI and the HTML report, when an asset has joints that look like a
  gripper's fingers but no gripper site, so GRIP and SHAKE do not run. Isaac Sim's Robotiq 2F-85 and
  Franka Panda have none, and the 2F-85 passed without its grip tested.
- `proofmass-check describe-wheels`: proposes `SimReady_Metadata.mobile` for a differential or
  skid-steer robot from its wheel joints and colliders, and with `--write` writes it in a layer next
  to the robot, so the wheeled checks run on a robot from another maker. inspect gives the same
  proposal in `derived_mobile`, and the GUI's inspector shows it with the command. For five robots
  that come with Isaac Sim 6.1 (Jetbot, Create 3, TurtleBot3, Jackal, Limo) it proposes the
  description with which PhysX ran their wheeled checks. It does not propose one for an Ackermann
  robot, whose steering range must come from its maker.

### Changed

- Spec 0.4: an asset fixed to the world gets no floor. None of its checks needs one, and an arm in
  its file pose can reach through it: a UR5e's wrist is 19 mm above it, 0.8 m out, so its shoulder
  touched the floor 1.6 deg into TRACK and failed by 178.6 deg, and a Fanuc CRX-10iA/L failed by
  31 deg. Without the floor both pass every check.
- Spec 0.4: DRIVE allows a sideways drift of tan(3 deg), 5.2 % of the distance, the same angle as
  its heading, and `DRIVE_DRIFT_TOL` (3 %, about 1.7 deg) is gone. A robot that turned 2.6 deg as it
  started and then drove straight passed the heading and failed the drift: Isaac Sim's TurtleBot3
  (4.5 %). A robot that drives a curve still fails, on its heading.

## [0.3.3] - 2026-11-25

The checks follow docs/spec.md, version 0.3. No rule or number changed. The reader now reads sphere
colliders, so on an asset that has them DROP and the floor height can differ from 0.3.2.

### Added

- A note when an asset's joints look like wheels (no limits, a near horizontal axis, a velocity drive)
  but its root layer has no `SimReady_Metadata.mobile`: the wheeled checks do not run on it. Five
  robots that come with Isaac Sim 6.1 (Jetbot, Create 3, TurtleBot3, Jackal, Limo) have none, and passed
  on LOAD and DROP alone. `results.json` lists the joints in `wheels_without_mobile`, a new optional
  field, and the GUI and the HTML report put "wheels not checked" next to the verdict.
- The column of each check in the GUI's matrix, and in the HTML report, says what the check does
  when the pointer rests on it: the check's title from the spec. The wheeled column lists its four.

### Fixed

- The reader reads sphere colliders (`UsdGeom.Sphere`), such as Jetbot's wheels and Create 3's ball
  caster. It skipped them, so DROP and the floor height did not see those parts. inspect gives them,
  and the 3D view draws them.
- Newton refuses a USD stage with composition errors, such as a referenced file that is missing. The
  run now stops with that message on one line, as for the solver's errors in 0.3.2, not a traceback.
- The 3D view stopped with "Maximum call stack size exceeded" on an asset whose colliders are full
  render meshes (Jetbot: 1.4 million triangles). Past 100 000 triangles it now leaves the hulls out and
  says so.

## [0.3.2] - 2026-11-24

The checks follow docs/spec.md, version 0.3. No rule, number or verdict changed.

### Changed

- The inspector's 3D view stays in sight: when the page scrolls past it, a smaller view docks in
  the bottom right corner and shows the joint picked in the tables below. Before, a pick in the
  joints table needed a scroll back up to see it.

### Fixed

- When Newton's MuJoCo solver cannot build an asset, the run stops with the solver's message as its
  error, not with a Python traceback that hides it at its end. On the Lightwheel assets: a rigid body
  with no joint (CoffeeMachine102), and a drive with `maxForce` 0 (Sink002).
- A Python whose Newton packages do not import, for example another version of `mujoco_warp`, now
  gives "the newton engine needs Newton ... in this Python" with the import error, as a Python
  without Newton does, instead of a traceback.

## [0.3.1] - 2026-11-23

The checks follow docs/spec.md, version 0.3. No rule or number changed, and no verdict changes: a
run says more about what its verdict covers.

### Added

- `engine_cannot_run` in `results.json`: the checks the asset needs that the engine cannot run
  yet, for example STAND, DRIVE and TURN of a wheeled robot in Newton, and a note that names them.
  Such a run could pass with only LOAD run. The GUI and the HTML report now put "N not run" next to
  its verdict, and say that a pass does not cover those checks. It is a new optional field, so
  `schema_version` stays 1.
- A note in every engine but PhysX for each joint with `physxJoint:jointFriction`, which only
  PhysX reads. Friction that holds a door still in PhysX does nothing in Newton, so PASSIVE can pass
  there (docs/spec.md, section 5).

### Changed

- HOLD marks a joint that fails with FAIL in its detail, as TRACK, LIMIT, PASSIVE and SPEED do, so
  the GUI and the report show which joint failed.
- DROP on an asset with no collider says "no collider to rest on the floor" instead of
  "lowest collider +inf mm from the floor".
- The HTML report that the GUI saves has the look of the reports on proofmass.com: the Proofmass
  logo, the counts of runs that passed, failed and stopped, and tables in Archivo and IBM Plex Mono.
  It still loads nothing: its CSS, fonts (latin letters only, 0.16 MB) and logo are in the file.
  Its settings read as in the GUI, the tolerances in mm and deg, and a margin is a percentage of
  the limit, as in the GUI. The logo is in one file, `gui/logo.svg`, for the page and the report.

## [0.3.0] - 2026-11-22

The checks follow docs/spec.md, version 0.3. No rule or number changed. The spec gained the
measurements of each check (section 6).

### Added

- `measurements` in `results.json`: each check that ran lists the numbers it compared with its
  rule, each with its limit, bound, unit and `ok` (docs/spec.md, section 6). A program can now read
  them without the detail text, whose wording can change. The GUI uses them for the margin of each
  joint. It is a new optional field, so `schema_version` stays 1. The verdicts and the detail text
  do not change.
- `proofmass-check run` takes several assets, and runs them in one start of the engine. Isaac Sim
  can take a minute to start, and it started once per asset before. With several assets, `--out`
  is a folder with a folder per asset. An asset that stops with an error does not stop the others.
  The exit status is the highest of the assets'. Two assets of one file name are refused.
- `proofmass-check run --events FILE`: the progress as JSON Lines, for a program that follows a
  run: the engine's start, each asset, each check with its engine operations, each verdict, the
  end (docs/gui.md, section 5.2). `runner.run_checks()` takes the callback that writes them.
- `proofmass-check inspect`: what the reader reads from an asset, and the expected plan, as JSON,
  without an engine. It gives the variant sets, the bodies, the joints with their drive and where
  it comes from (PhysicsDriveAPI or MjcActuator), the mass each joint carries and its largest
  gravity load, the applied schemas and authored attributes of each joint prim, the gripper sites,
  the wheels and the plan for one engine. `--geometry` adds the colliders. It needs pxr, so it runs
  in a Python with usd-core, not in Isaac Sim's.
- `Joint.prim`: the path of the joint's prim in the stage.
- `proofmass-check gui`: a page in the browser that shows results files, phase 1 of
  [docs/gui.md](docs/gui.md). It opens folders and finds every results file below them, whatever
  its name. It shows a matrix of runs and checks, the page of one run, a comparison of runs (PhysX
  and Newton, two versions, repeats), and a comparison of two folders paired by the asset's SHA-256.
  It saves a report as one HTML file or as CSV. It never changes an asset or a results file. The
  server listens on 127.0.0.1 only and needs the token from the address it prints. It needs
  nothing beyond the standard library. It has the look of proofmass.com: the Proofmass logo, and
  the fonts Archivo and IBM Plex Mono, which come with the package (SIL OFL 1.1, see NOTICE).
- The GUI runs checks too, phase 2 of docs/gui.md. Settings keep the Python of each engine and a
  workspace. A new batch lists the USD files of a folder, takes the engines, the Newton repeats and
  the settings, and shows the command of each run before it starts. The batch's page shows each
  asset of each run live: the check, its step and the time so far. Runs go one at a time, and a run
  can be cancelled. When a worker crashes in the middle of an asset, that asset is marked as
  stopped and a new worker runs the rest. The GUI reads the state of a batch from its files, so it
  can read it again after a restart. It never accepts the NVIDIA licence for the user.
- The GUI's inspector, phase 3 of docs/gui.md: the plan of an asset before a run, its joints,
  bodies and attributes, and a 3D view of its colliders, joints and gripper sites. Opened from a
  run, it marks the joints whose measurements failed or came close to their limits. The 3D view
  is drawn on a 2D canvas, with no library. It shows the range of the selected joint (an arc or a
  segment), the box GRIP closes on, and a wheeled robot's front (+X). The joints table filters the
  joints the checks move, push, leave without limits, or that follow another joint. inspect gives
  each joint's role (`driven`, `pushed`, `limited`), the centre of what it carries, and each gripper
  site's GRIP box.

### Changed

- `checks.wheeled.evaluate()` gives the measurements too: (ok, detail, measurements).
- The variant sets each engine reads, whether it reads MjcActuator, and the checks it supports on
  an asset are in `engines/capabilities.py`, which imports no engine. The engines take them from
  there, so the plan of `inspect` and the plan of a run cannot differ in them.

## [0.2.0] - 2026-11-18

The checks follow docs/spec.md, version 0.3.

### Added

- Newton: a joint without PhysicsDriveAPI takes its drive from an `MjcActuator`, by the rule
  Newton uses (docs/spec.md, "Reading the asset"). A package whose MuJoCo physics layer drives its
  joints only with actuators had "no position drive" before, and HOLD, TRACK, LIMIT, STABLE and
  GRIP did not run on it in Newton. PhysX does not read an `MjcActuator`, so in PhysX such a joint
  still has no drive.

### Changed

- An engine says whether it reads `MjcActuator`: `reads_mjc_actuators` in the `Engine` protocol.
  An engine outside this package needs it too.

### Fixed

- Newton: one move that ended in NaN no longer gives NaN in every move after it. The MuJoCo Warp
  solver keeps some data from step to step, and the engine's reset did not clear it. On AgiBot's
  G2, LIMIT and PASSIVE gave NaN for every joint after one TRACK move that ended in NaN.
- Newton: the first move of a run (DROP or HOLD) and the first load of GRIP at each grip site now
  last as long as the spec says. The engine records its steps as a CUDA graph the first time it
  runs them, and it counted the recorded steps as steps that had run. Recording does not run them,
  so that move was 50 steps (0.1 s) short. Results of DROP, HOLD and GRIP can change a little.
- Newton: a measurement that runs out of MuJoCo Warp's buffer for constraints or for contacts now
  runs again with that buffer twice as large. The buffers start at Newton's own sizes, which can be
  too small for a large robot (64 constraint rows and 48 contacts on AgiBot's G2), and MuJoCo Warp
  leaves out what does not fit. On G2, two TRACK moves of the arms ended in NaN for that reason.

## [0.1.2] - 2026-11-16

### Fixed

- PhysX: every test now starts with each joint at its rest position, as the file has it. Isaac Sim
  reset a PhysX mimic follower to 0. On a gripper whose 0 is the closed end, that finger started
  inside the grip box and pushed it away, so GRIP and SHAKE measured a box that was no longer at
  the grasp centre. Results of GRIP, SHAKE and SPEED can change for an asset with a mimic joint
  whose rest position is not 0.

### Changed

- SPEED: when a joint was faster in the first 5 steps, which the check does not measure, than
  after them, the result gives that speed too. A short joint such as a gripper finger ends its
  move in those steps, and the result showed only the speed of a joint that already stood. The
  rule and the verdicts are as before.

## [0.1.1] - 2026-11-15

### Fixed

- Newton: a run no longer stops with an IndexError on an asset whose last joint is a fixed joint,
  such as a gripper with fingertips fixed to its fingers. A fixed joint has no position in Newton,
  and the engine read one for it.

## [0.1.0] - 2026-11-15

The first release. The checks follow docs/spec.md, version 0.2.

### Added

- The checks LOAD, DROP, HOLD, TRACK, LIMIT, STABLE, SPEED, PASSIVE, GRIP and SHAKE.
- Wheeled robots: STAND, DRIVE, TURN and STEER, and joint checks with the base held up.
  They read the robot's wheels from SimReady_Metadata.mobile (docs/wheeled-robots.md).
- A USD reader for packages from any maker, in SI units.
- A plan that decides which checks apply to an asset, the same way for every engine.
- results.json with a JSON Schema.
- The `proofmass-check` command: `run` and `list-checks`.
- Engines: PhysX in Isaac Sim 6.1, and Newton as an experiment.

[Unreleased]: https://github.com/proofmass/proofmass-check/compare/v0.26.0...HEAD
[0.26.0]: https://github.com/proofmass/proofmass-check/compare/v0.25.0...v0.26.0
[0.25.0]: https://github.com/proofmass/proofmass-check/compare/v0.24.0...v0.25.0
[0.24.0]: https://github.com/proofmass/proofmass-check/compare/v0.23.0...v0.24.0
[0.23.0]: https://github.com/proofmass/proofmass-check/compare/v0.22.0...v0.23.0
[0.22.0]: https://github.com/proofmass/proofmass-check/compare/v0.21.1...v0.22.0
[0.21.1]: https://github.com/proofmass/proofmass-check/compare/v0.21.0...v0.21.1
[0.21.0]: https://github.com/proofmass/proofmass-check/compare/v0.20.0...v0.21.0
[0.20.0]: https://github.com/proofmass/proofmass-check/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/proofmass/proofmass-check/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/proofmass/proofmass-check/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/proofmass/proofmass-check/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/proofmass/proofmass-check/compare/v0.15.2...v0.16.0
[0.15.2]: https://github.com/proofmass/proofmass-check/compare/v0.15.1...v0.15.2
[0.15.1]: https://github.com/proofmass/proofmass-check/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/proofmass/proofmass-check/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/proofmass/proofmass-check/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/proofmass/proofmass-check/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/proofmass/proofmass-check/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/proofmass/proofmass-check/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/proofmass/proofmass-check/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/proofmass/proofmass-check/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/proofmass/proofmass-check/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/proofmass/proofmass-check/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/proofmass/proofmass-check/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/proofmass/proofmass-check/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/proofmass/proofmass-check/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/proofmass/proofmass-check/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/proofmass/proofmass-check/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/proofmass/proofmass-check/compare/v0.3.3...v0.4.0
[0.3.3]: https://github.com/proofmass/proofmass-check/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/proofmass/proofmass-check/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/proofmass/proofmass-check/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/proofmass/proofmass-check/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/proofmass/proofmass-check/compare/v0.1.2...v0.2.0
[0.1.2]: https://github.com/proofmass/proofmass-check/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/proofmass/proofmass-check/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/proofmass/proofmass-check/releases/tag/v0.1.0
