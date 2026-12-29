# proofmass-check GUI: design

The viewer, the runner, the inspector and the replay are built (phases 1 to 4, section 8), and the Lab
(section 6.12). Experiments are not. This file says what the GUI does, how it is built, and what it
needed from the rest of proofmass-check. [spec.md](spec.md) stays the authority for the checks: the GUI
shows what the checks decide, and never decides itself.

## 1. Goal

proofmass-check tests one asset in one engine, from the command line, and writes `results.json`.
The GUI makes three tasks fast that are slow today:

1. Run many assets in both engines, and see which fail and where.
2. Find the joint that fails, and how far it is from its rule.
3. Compare runs: PhysX with Newton, one tool version with the next, or repeated Newton runs.

These tasks come from the audits of Lightwheel's appliances (10 assets) and AgiBot's G2 (46
joints) in November 2026. In both, the results were read from `results.json` by hand, and scripts
outside this repository listed the joints, drives and friction and made the report.

A fourth task came after them:

4. See what a check did to the asset: how a joint moved, where the box slipped, which pose blew
   up. In the run of Isaac Sim's robots for spec 0.4, a UR5e failed TRACK by 178.6 deg: its
   wrist starts 19 mm above the floor, and the arm touched the floor 1.6 deg into the move of its
   shoulder. The results say only how far the joint is from its target. A replay of the move
   shows the cause (sections 5.5 and 6.11).

**What the GUI never does:**

- It never changes an asset, and never changes a setting to make a check pass.
- It never decides a verdict. `checks/` decides, and the GUI shows `results.json`.
- It never accepts the NVIDIA Omniverse License Agreement for the user, and never sets
  `OMNI_KIT_ACCEPT_EULA`.
- It never sends data off the computer: no CDN, no telemetry. An asset's licence can forbid
  uploading it (Lightwheel's set is CC BY-NC 4.0).

## 2. Words

| Word | Meaning |
|---|---|
| run | one asset in one engine. It gives one `results.json`, as `runner.Run` does. |
| batch | the runs the GUI starts together: some assets, in one or two engines, with one set of settings |
| workspace | the folder where the GUI keeps its batches |
| worker | a process that runs proofmass-check in an engine's Python |
| measurement | one number that a check compared with its rule, with the rule's limit (section 5.1) |
| margin | how much of its limit a measurement uses: value / limit, or limit / value for a lower bound. Above 1, the measurement fails its rule. |
| replay | the motion of every body and the force at each joint during a run, recorded with `run --replay` in one file next to `results.json` (section 5.5) |
| clip | the part of a replay that one engine operation gives: one settle, move, push, drop, drive or grip trial |
| frame | the pose of every body, and the force at each joint, at one time of a clip |

## 3. Users

Two kinds of user. Which one comes first is open (section 11).

| User | Works on | Needs most |
|---|---|---|
| Auditor | batches of assets from other makers, in both engines, and a report at the end | batch view, compare, report |
| Asset maker | one asset, in a loop: change the USD, run, see what changed | a fast run of one asset, the joint view, the difference from the last run |

Both need the joint view with margins, and the reason for each `N/A`.

## 4. How it is built

```
browser --HTTP, 127.0.0.1--> proofmass-check gui            any Python 3.11+ with proofmass-check
                                 |  reads and writes the workspace
                                 |-- worker: <Isaac Sim's Python> -m proofmass_check run ...      PhysX
                                 |-- worker: <Newton's Python>    -m proofmass_check run ...      Newton
                                 '-- worker: <a Python with pxr>  -m proofmass_check inspect ...  no engine
```

- `proofmass-check gui [FOLDER ...] [--workspace DIR]` starts a local HTTP server and opens the
  browser. The folders open as results folders. `--workspace` gives the workspace for this session
  only, in place of the one in the settings.
- The server uses the standard library only: `http.server`, `subprocess`, `json`. The package needs
  only numpy and scipy (for the convex hull of a mesh collider).
- The front end is static HTML, CSS and JavaScript in `src/proofmass_check/gui/static/`, with no
  build step and no library of others. The 3D view (`viewer3d.js`) draws the colliders' triangles
  from far to near on a 2D canvas, which is enough for convex hulls of a few dozen faces.
  `inspector.js` is the inspector's page, `prims.js` its tree of the USD prims (section 6.5), `player.js` its replay
  (section 6.11), and `lab.js` holds the Lab (section 6.12).
- Engines run only in workers. The server never imports pxr, isaacsim or newton, because each
  engine needs its own Python (README, "Engines"), and in Isaac Sim pxr exists only after Isaac
  Sim has started.
- A worker gives its results to the server only through files: `results.json`, `events.jsonl`, its
  log, and the replay when the batch records one. So the command line stays the one interface,
  and a run from the GUI writes the same `results.json` as the same command in a terminal.

### 4.1 Pythons

The settings file holds one Python per engine: `%APPDATA%\proofmass-check\gui.json` on Windows,
`~/.config/proofmass-check/gui.json` on Linux. It also holds the workspace and the results folders
opened last (section 6.1).

- A file that cannot be read (not JSON, or not UTF-8 text) is never written over, because it can hold
  paths the user typed. The GUI then works with the default settings, and the home page, Settings and
  New batch say why until the user corrects or deletes the file.
- An engine that the file gives no Python takes the one its environment variable gives:
  `PROOFMASS_ISAAC_PYTHON` for PhysX, `PROOFMASS_NEWTON_PYTHON` for Newton. ProofmassEngine
  reads the same names. A container image sets them. The settings page shows which variable a
  Python comes from, and saving the page does not copy it into the file. A Python saved in the
  file takes its place.
- The GUI tests each Python with `<python> -m proofmass_check --version` and shows the tool and
  spec versions it prints, or the error. It also shows the version of the engine there, by the names
  that a run records: `isaacsim` for PhysX, `newton` and `warp` for Newton. It reads them from what
  the installer wrote down, so no engine starts. A Python without its engine fails the test.
- When a worker's version differs from the GUI's, the batch's page says so. To see it before a
  batch, test the Python in the settings. `batch.json` records the version of every worker.
- `inspect` needs pxr without Isaac Sim: the GUI's own Python with the `usd` extra, or Newton's.
  It must not be Isaac Sim's Python. There, pxr exists only after Isaac Sim starts, and a second
  pxr from usd-core can clash with Isaac Sim's own (pyproject.toml).

### 4.2 Security

The server starts processes, so a web page open in the same browser must not reach it.

- It listens on 127.0.0.1. In a container only, `--host 0.0.0.0` makes it listen on every address
  of the container, so that Docker can pass the port on (see below).
- The command opens the browser with a random token in the URL. Every API request must carry it.
- It checks the Host header, which stops DNS rebinding: it answers only `127.0.0.1:<port>` and
  `localhost:<port>`, with its own port, whatever address it listens on. It checks the Origin header
  and sends no CORS headers, so another page cannot send it requests.
- A worker runs only a Python from the settings file or its environment variable (section 4.1),
  with an argument list and never through a shell. A path in a request is a file to read, never a
  command.
- It serves files only from the static folder, the workspace, and the folders the user opened in
  this session.
- It opens a dialog to choose a path only on a loopback address (section 4.4). The dialog gives a
  path to the page's field, and the server does nothing else with it.

In a container, the GUI listens on every address of the container and on a fixed port, and the
host publishes that port as the same port on its own 127.0.0.1. The image of docs/docker.md starts
it this way:

```bash
proofmass-check gui --host 0.0.0.0 --port 8765 --no-browser --workspace /work
```

```bash
docker run -p 127.0.0.1:8765:8765 ...
```

The page's address is then the one the command prints, `http://127.0.0.1:8765/?token=...`, on the
host. Two rules keep this safe:

- The same port inside and outside. The Host check accepts only the server's own port, so a page
  reached through another port gets 403. That is why `--host` needs `--port`.
- `127.0.0.1:` before the published port. Without it, Docker publishes the port on every address of
  the host, and other machines on its network can reach the page. The token still guards the API,
  but that is a use this design leaves out (section 10). Outside a container, `--host` other than a
  loopback address does the same, and the command prints a warning.

### 4.3 The workspace

```
<workspace>/
  2026-11-22_140512_lightwheel/           a batch: date, time, name
    batch.json                            assets, engines, settings, each run's Python and its version
    physx/events-1.jsonl                  the progress of the run's first worker (section 5.2)
    physx/log-1.txt                       that worker's stdout and stderr
    physx/Dishwasher036/results.json      as the command line writes it
    physx/Dishwasher036/replay.bin        the motion of each check, when the batch records it (5.5)
    newton/..., newton-2/...              a run for each engine, and for each repeat in Newton
```

- A run is one engine, or one repeat in Newton. A worker is one process of `run` with the assets
  the run still needs. A second worker of a run, after a crash, writes `events-2.jsonl` and
  `log-2.txt`.
- An asset's folder has the name of its root file without the extension. So two assets of one
  name cannot be in one batch: the GUI and `run` both say so.
- The GUI reads the state of a batch only from these files, so it can read it again after a
  restart. Only whether a worker runs now is kept in memory.
- A batch folder does not change after the batch ends. To run again, start a new batch.
- The GUI also opens any folder that holds results files, read-only, for example results made
  before the GUI existed. A results file is any JSON file whose `tool.name` is `proofmass-check`,
  whatever the file is called, because people rename them (`physx_results.json`). Folders whose
  names start with "." are not read.

### 4.4 Choosing a path

A browser never gives a page the full path of a folder or file the user chooses, so the page cannot
open a dialog of its own. The server opens one instead: it runs on the same computer.

- Browse… next to a path field asks the server (`/api/pick`) for a dialog of the operating system:
  a folder for the folder to open, the assets of a new batch and the workspace, a USD file for the
  assets or for a run whose file is not found (section 6.5), and the Python of an engine. New batch
  then finds the USD files, and the home page opens the folder; Settings save the path.
- The dialog runs with tkinter in a Python process of its own (`picker.py`), so it has a main thread
  of its own and the server goes on answering. It opens in front of the browser, at the folder the
  field names. One dialog is open at a time, and one left open for 10 minutes closes.
- The server offers it only when it listens on a loopback address and tkinter can open a window. In
  a container (`--host`, section 4.2) there is no screen, so the page shows no Browse…, and the
  user types the path, as before.

## 5. Changes to proofmass-check first

Each change is useful on the command line without the GUI. Each one gets its own pull request and
its own line in CHANGELOG.md.

### 5.1 Measurements in results.json

Built in version 0.3.0. spec.md section 6 gives the measurements of each check, and is the
authority for them. This section says why they exist.

Before, each check gave one `detail` line only. The GUI needs the numbers, to sort joints by margin
and to compare runs. The detail line is text for people, and its wording changes between versions
(0.1.2 changed the text of SPEED). So the GUI never parses it.

Each check result has an optional `measurements` array. `detail` stays as it is.

```json
{
  "id": "PASSIVE",
  "verdict": "FAIL",
  "detail": "door_joint@upper 27.670 deg from the limit at the hand push 74 N m FAIL; ...",
  "measurements": [
    {"subject": "door_joint", "case": "upper", "quantity": "distance from the limit",
     "value": 0.48293, "limit": 0.017453, "bound": "max", "unit": "rad", "ok": false}
  ]
}
```

| Field | Meaning |
|---|---|
| `subject` | a joint name, a gripper site name, or empty for a number of the whole asset. The asset's name is often only `root`, so it would say nothing. |
| `case` | which test of the subject: `25%`, `upper`, `out of the fingers`, and so on. Empty when the subject has one. |
| `quantity` | what was measured, from a fixed list for each check (spec.md section 6) |
| `value` | in SI units, as the rest of the file. `null` when the engine gave a value that is not finite. |
| `limit` | the rule's limit, in the same unit. `null` when the rule sets none (a tilt that DROP reports only). |
| `bound` | `max`: the rule wants value <= limit. `min`: value >= limit. |
| `unit` | `m`, `rad`, `m/s`, `rad/s`, `kg`, `N`, `N m`, or `1` for a count or a fraction |
| `ok` | what the check decided for this measurement |

- `ok` comes from the check. A check can need more than one value to decide (all values finite,
  for example), so the GUI shows `ok` and never compares `value` and `limit` itself.
- Values are not rounded.
- It is a new optional field, so `schema_version` stays 1 (report.py). `results.schema.json`
  describes it.
- A check passes when all its measurements are ok, and a test holds every check to that.

### 5.2 Progress events

Built in phase 2. In the Lightwheel batch, one run took 10 s to 54 s, without the start of Isaac
Sim, and the command prints its results only at the end. The option `--events FILE` writes JSON
Lines as the run goes: one object per line, flushed after each line (`events.py`).

Every event has `event` and `t`, the seconds since the command started. The events of one asset
also have `asset`, its file as the command line gave it.

| Event | Fields |
|---|---|
| `start` | the asset files, the engine, the tool and spec versions |
| `engine` | the engine's versions, and the seconds it took to start |
| `error` | why the engine did not start. `exit` follows. |
| `asset` | an asset starts |
| `check` | a check starts: its ID, and `total`, the engine operations it makes, when the plan knows it |
| `plan` | after LOAD: the checks that will run (`runs`), and each other one with its reason (`skip`) |
| `step` | the check ID, the engine operations done, and `total` |
| `result` | a check's ID and verdict |
| `end` | an asset ends: passed, failed, seconds and the path of `results.json`, or the error |
| `exit` | the command's exit status, just before the engine closes |

- `step` comes from a wrapper around the engine that counts its operations (settle, move, push).
  The checks do not change. When the plan cannot know the count, `step` has no total: PASSIVE, for
  example, pushes again when a push does not reach the limit.
- A scenario (`--scenarios`, spec.md section 7) gives `check` with its ID and no total, and a `step`
  after each drive, with no total either: a case ends at the first slope it fails. It gives no
  `result`: its verdict is in `results.json`, under `scenarios`.
- The events go to a file, not to stdout. stdout stays for people, and the GUI does not depend on
  what an engine prints.

### 5.3 The inspect command

```bash
proofmass-check inspect path/to/asset.usd --engine physx --variant SET=VALUE --geometry
```

Built in phase 3 (`inspection.py`). It prints, as JSON, what the reader read and the plan,
without starting an engine. `--out FILE` writes the JSON to a file.

- **What it gives:** the variant sets with their values and the ones selected; bodies (path, mass
  or none, centre of mass, principal moments of inertia or none, the volume of the colliders as
  written and the density it gives, pose, and with `--geometry` the colliders, with the number of
  vertices of a `convexHull` collider's hull as `hull_vertices`: docs/spec.md, section 3); joints (every field
  of `model.Joint`, in SI units, and of the drive its type and targets, which no check reads);
  gripper sites; the wheeled base; the floor height; the plan (each check runs, or is `N/A` with
  the reason); and the notes.
- **Every prim** (`prims`): path, type, applied schemas, authored attributes and relationships, as
  text, with the variants selected, parents before children. A long array shows its first items
  and its length. A collider also gets the body it belongs to, the approximation of a mesh, and
  the physics material bound to it for the purpose "physics" (else for all purposes), as the
  engines find it, with its friction and restitution. A collider with no material has none: the
  checks give it `DEFAULT_FRICTION` (docs/spec.md, section 1), and `default_friction` gives it.
- **Authored attributes:** for each joint prim, its applied schemas, authored attributes and
  relationships, as text. This shows values that an engine does not read, such as `physxJoint:jointFriction` in
  Newton, or a drive instance that PhysX does not read (`PhysicsDriveAPI:X`). Both caused failures
  in the Lightwheel set. Joint friction written as PhysX efforts shows here too:
  `physxJointAxis:angular:staticFrictionEffort` and `dynamicFrictionEffort` (N m), or
  `physxJointAxis:linear:...` (N). NVIDIA says Isaac Sim's importers write a joint's friction so
  after Isaac Sim 6.1. Newton does not read it either, and a note names each joint that has it
  (docs/spec.md, section 5).
- **The plan without an engine:** the plan needs the engine's `supported` set, and
  `engines/physx.py` imports isaacsim at the top. So what depends only on the asset is in
  `engines/capabilities.py`, which imports no engine, and the engines take it from there: PhysX
  runs only LOAD, INERTIA, DROP, TORQUE and PASSIVE on an asset without PhysicsArticulationRootAPI, and Newton does
  not run SPEED. The variant sets each engine reads, and whether it
  reads MjcActuator, are there too.
- **Render meshes:** `--render-meshes FILE` writes the meshes a renderer draws (`render_meshes.py`)
  to a binary file, and the JSON gives their counts as `render_meshes` (`meshes`, `points`,
  `triangles`), or `missing` with the reason when they cannot be read; the inspection is still
  good then. A render mesh is a UsdGeom.Mesh without PhysicsCollisionAPI, whose purpose is default
  or render and which is not invisible, through instances too. Each is in the frame of its rigid
  body, as the colliders are, with its colour: the diffuse colour of its bound material
  (UsdPreviewSurface or OmniPBR), else its displayColor, else none. No check reads them. A robot
  from CAD has hundreds of thousands of triangles, so they are not JSON. The file: "PMMESHES", the
  format (1) and the header's length as little-endian uint32, the header (JSON, padded with spaces
  to 4 bytes), then every mesh's points as float32 and every mesh's triangles as uint32, each
  mesh's indices from 0. AgiBot's G2: 64 meshes, 548,025 triangles, 11 MB, read in 0.1 s; a rover
  based on JPL's Open Source Rover: 1,265 meshes, 4.6 million triangles, 83 MB, 0.3 s.
- **In the GUI:** the server runs inspect as a process of its own, never in its own process: in
  the GUI's Python when it has pxr, else in Newton's Python. It keeps the last 8 inspections, with
  the render meshes of each in a temporary file that it serves at `/api/render-meshes?id=` and
  deletes with the inspection. A Python whose proofmass-check is 0.15.1 or older has no
  `--render-meshes`: the server runs inspect again without it, and the view shows the colliders.
- **What only the engine knows:** two things are known only after the engine builds the asset.
  In Newton, DROP needs a free joint. And an engine can have joints it cannot drive or measure one
  by one (`LoadOutcome.not_addressable`). So inspect calls its plan "expected", and the GUI shows
  that word.

### 5.4 Several assets in one run

Built in phase 2. Each run started the engine and closed it, and PhysX ends the process when it
closes. Isaac Sim can take a minute to start the first time (`engines/__init__.py`). So a batch of
10 assets started Isaac Sim 10 times.

`run` takes several assets: `proofmass-check run a.usd b.usd --out DIR` writes
`DIR/<asset>/results.json`. With one asset, `--out DIR` still writes `DIR/results.json`. The engine
starts once. `Engine.open()` loads each asset into the same engine.

- A run must not depend on the asset before it. A GPU test runs an asset, another one, and the
  first again, and compares the results (in Newton, the verdicts only).
- An asset that stops with an error gets `results.json` with the error, and the next asset runs.
- The exit status is the highest status of its runs.
- Two assets of one file name are refused: their folders would be the same.
- When a worker stops in the middle of an asset, as an engine that crashes does, the GUI marks
  that asset as stopped and starts a new worker with the assets that are left.

### 5.5 The replay

Built in phase 4 (`replay.py`), with the player of section 6.11. `results.json` holds
the numbers that a check compared with its rule, but not the motion that gave them. The engines
compute the pose of every body at every step, and nothing kept it. The option `--replay` writes
that motion to `replay.bin`, next to `results.json`:

```bash
proofmass-check run path/to/asset.usd --engine physx --replay
```

With several assets, each asset's folder gets its own `replay.bin`, as it gets its own
`results.json` (section 5.4).

**What is recorded:**

- Each engine operation gives one clip: a settle, a move, a push, a drop, a drive, or one trial of
  the grip scene. LOAD gives none, because it only builds the asset, and INERTIA and TORQUE give none,
  because they run nothing.
- A frame holds its time from the start of the clip, then the position and rotation of each body
  of `asset.bodies`, in the world. A clip of the grip scene also holds the grip box, after the
  bodies.
- The first frame is the state at the start of the operation: after the reset, and after the
  lift of DROP or of a wheeled check. Then a frame comes each 1/30 s of simulated time, to the
  nearest step: every 8th step of PhysX's 1/240 s, and every 2nd step of SPEED's 1/60 s. Newton
  records after each 64 steps of 0.0005 s (one CUDA graph), so it gives 31 frames per second.
  The last frame is always the state at the end of the operation, which the check measured.
- The file holds body poses, not joint positions. A joint that comes apart, or a body that flies
  off in STABLE, shows as it happened. Joint positions would hide both.
- After the poses, a frame holds the force at each revolute and prismatic joint of the asset, in
  the order of the header's `joints`: N m about a revolute joint, N along a prismatic one, positive
  in the direction in which the joint's position grows. It is the force in the last step before
  the frame. The first frame of a clip comes before any step, so its forces are NaN. The engines
  do not give the same force:
  - Newton gives the drive's force after its max force: MuJoCo's `qfrc_actuator`, which the
    solver copies out after each step (`SolverMuJoCo.ObservableKind.QFRC_ACTUATOR`). A joint
    without a drive has 0. An axis of a D6 joint, which Newton does not address, has NaN.
  - PhysX gives the force along the joint's axis: Isaac Sim's `get_measured_joint_efforts`, the
    projected joint force of PhysX. It holds the drive's force, and also that of the joint's limit
    and friction when they act. So at a limit it can pass the drive's max force. PhysX has no
    reading of the drive's force alone. Joints between free bodies have no articulation to read
    it from, so they have NaN.
- A value that is not finite stays NaN in the file.

**Each clip has a label**, so the GUI can play the clip of a measurement (section 6.11):

| Field | Meaning |
|---|---|
| `check` | the check ID. The shaken trial of the grip scene has `SHAKE`. |
| `subject`, `case` | those of the measurement the clip gives (section 5.1). Empty for a clip of the whole asset: HOLD, DROP, STABLE and the wheeled checks. |
| `attempt` | which clip of several for one measurement: `pose 17` in STABLE, `push 74 N m` in PASSIVE, `1.7 kg` in GRIP. Empty when there is one. |
| `ok` | what the check decided from this clip: the joint reached its target, the pose was stable, the box held |
| `operation` | `settle`, `move`, `push`, `drop`, `drive` or `trial` |
| `arguments` | the operation's arguments: the targets, the pushed joint and its effort, the load and its direction. A grip trial also has the grip scene's `close_seconds`, `pull_seconds` and `shake_hz`, so a player knows when the pull starts and how it shakes. |

- The runner gives the check ID, as it does for the `step` events (section 5.2). The grip check
  gives `SHAKE` for its shaken trial. The check gives the rest: it wraps each engine call in
  `replay.label(subject, case, attempt)`, and sets the label's `ok` when it has decided. Without
  `--replay`, the label does nothing. A check decides nothing differently because of it.
- The engine gets a recorder from the runner, or none when the run does not record. Each engine
  calls it from the one place where it steps: PhysX gets one step method that every loop calls,
  and Newton records in `_Sim.run` and in the shaken pull. The runner's wrapper that counts
  operations for the `step` events also starts and ends a clip around each operation.

**The file** is binary, because a JSON file of the same frames would be several times larger and
slow to read. Also, the GUI reads every JSON file in an opened folder to find results files
(section 4.3), so a large JSON file there would slow every scan.

```
replay.bin
  8 bytes   "PMREPLAY"
  4 bytes   the format version, 2, as a little-endian uint32
  4 bytes   n, the length of the header in bytes, as a little-endian uint32
  n bytes   the header: JSON in UTF-8, padded with spaces to a multiple of 4 bytes
  the rest  the frames, as little-endian float32
```

```json
{
  "id": "4f1c09d2a7e85b3c6d10e2f4a9b87c55",
  "engine": "physx",
  "sha256": "<the SHA-256 of the root file, as in results.json>",
  "layers_sha256": "<the SHA-256 of all its layers, as in results.json, or null>",
  "bodies": ["/ur5e/base_link", "/ur5e/shoulder_link", "..."],
  "joints": ["shoulder_pan_joint", "shoulder_lift_joint", "..."],
  "clips": [
    {"check": "TRACK", "subject": "shoulder_lift_joint", "case": "25%", "attempt": "", "ok": false,
     "operation": "settle",
     "arguments": {"targets": {"shoulder_lift_joint": -3.1416, "...": 0.0}, "seconds": 1.5},
     "box": null, "floor": null, "offset": 0, "frames": 46}
  ]
}
```

- A frame is `t`, then `x y z qw qx qy qz` for each body, and for the box when the clip has one,
  then the force at each joint of `joints`. The quaternion is in the order of
  `geometry.quat_to_matrix`.
- Format 1, of proofmass-check 0.8.0 and older, has no `joints` and no forces. The GUI and
  `replay.read` still read it.
- `layers_sha256` is null when `results.json` has none (spec.md, section 6). Replays of
  proofmass-check 0.12.0 and older do not have it. It is a new field of the header, so the format
  stays 2.
- `offset` counts float32 values from the start of the frames, and `frames` is the number of
  frames in the clip. `box` is the size of the grip box in m, along its three axes, or null.
- `floor` is the height in m of the floor that the engine had in the clip's operation, or null
  when it had none: in a run with no floor, under an asset fixed to the world or held, and in the
  settle, move and push clips of a wheeled robot, whose base these checks hold with no floor
  (spec.md, section 3). A wheeled robot's drive clips have the floor. The runner gives it from
  the floor and the hold that it opens the engine with. Replays of proofmass-check 0.12.0 and
  older do not have it: their engine had the run's floor in every clip. It is a new field of a
  clip, so the format stays 2.
- `results.json` gets an optional field `replay`: `{"file": "replay.bin", "id": "..."}`. The id
  is random and new for each run. The GUI plays a replay only when its id is the one in
  `results.json`. So a replay that an older run left in the folder is never shown as the
  replay of a newer run. It is a new optional field, so `schema_version` stays 1, and
  `results.schema.json` describes it.
- The header holds no file path, as a report holds none by default (section 6.8).
- The file has no `.json` name, so the scan of a folder never reads it.

To read it without the GUI:

```python
import json
import numpy as np

data = open("replay.bin", "rb").read()
n = int.from_bytes(data[12:16], "little")
header = json.loads(data[16 : 16 + n])
values = np.frombuffer(data, "<f4", offset=16 + n)
clip = header["clips"][0]
poses = 1 + 7 * (len(header["bodies"]) + (clip["box"] is not None))
width = poses + len(header["joints"])
frames = values[clip["offset"] : clip["offset"] + clip["frames"] * width].reshape(clip["frames"], width)
forces = frames[:, poses:]  # one column for each joint of header["joints"]
```

**Size.** A frame takes 4 × (1 + 7 × bodies + joints) bytes, and there are about 30 frames in each
second of simulated time. A body adds 7 values to a frame and a joint 1, so the forces add about
13 % to a replay of the G2. Estimates from the rule numbers in spec.md, without the forces, not
measured:

| Asset | Bodies | Simulated time | Size |
|---|---|---|---|
| an appliance with two doors: DROP and PASSIVE | 3 | up to 40 s | under 200 kB |
| an arm of 6 joints, such as a UR5e | 7 | about 130 s | under 1 MB |
| AgiBot's G2, 46 joints | about 50 | about 420 s | about 18 MB |

**Cost.** Each frame reads the pose of every body and the force at each joint from the engine.
In Newton, the read also waits for the GPU, and Newton copies the actuator forces after each step.
Newton runs each step in a CUDA graph, where a step takes about 0.2 ms; one at a time, a step
takes 5 to 10 ms:

- A graph has 50 steps without a recorder, and 64 steps with one (a frame after each graph).
- The steps of an operation that do not fill such a graph run in graphs of 32, 16, 8, 4 and 2
  steps. So do the steps of SHAKE, 4 at a time between changes of the force.

Measured in Newton on an RTX 4090 laptop GPU, the median of three runs, with `seconds` from
`results.json`:

| Asset | Without `--replay` | Poses only (format 1) | Poses and forces | Frames |
|---|---|---|---|---|
| the test arm | 37.1 s | 35.4 s (−5 %) | 35.3 s (−5 %) | 2615 |
| the test gripper | 69.1 s | 69.3 s (+0.3 %) | 69.6 s (+0.7 %) | 4179 |

So the forces add under 0.5 % to a run. The test arm is faster with `--replay`: graphs of 64 steps
with a frame after each run faster than graphs of 50 steps without frames. In 0.8.0, the steps that
did not fill a graph ran one at a time. Most operations of the checks have a multiple of 50 steps,
so recording put many more steps outside a graph (the test arm: 2886, not 84). In the same
session, 0.8.0 took 39.5 s and 45.1 s (+14 %) for the test arm, and 100.7 s and 146.6 s (+46 %)
for the test gripper. PhysX and the G2 are not measured yet (section 11).

**The same results.** Recording reads the state and never writes it. So `results.json` must be
the same with and without `--replay`, apart from `seconds` and `replay`. In Newton, graphs of 64
steps and the short graphs run the same steps in the same order as graphs of 50, and the copy of
the actuator forces changes nothing the solver computes. The tests in section 9 check this.

**When a run stops:**

- An asset that stops with an error gets the clips recorded before the error.
- The frames stay in memory until the asset ends. So a worker that crashes in the middle of an
  asset writes no replay for it.

## 6. Screens

The phase of each screen is in brackets (section 8).

### 6.1 Batches (phases 1 and 2)

The batches in the workspace, the newest first: name, date, engines, number of assets, passed,
failed and error. The page lists the 30 newest and says how many there are: an older one opens from
its folder in the workspace. Below them, the folders the user opened.

Actions: open a batch, start a new batch, open a folder, typed or chosen with Browse… (section
4.4). Compare two folders and save a report from the matrix of a folder.

"Opened before" lists the results folders the user opened from the page, the newest first, that are
not open now and still exist. The settings file keeps the last 8 (`recent`), so after a restart
they open again with one click. To take one out of the list, edit the file.

### 6.2 New batch (phase 2, built)

- **Assets:** a file or a folder, typed or chosen with Folder… or USD file… (section 4.4). The GUI
  lists the USD files it finds, and the user ticks the root files. It does not guess which file is
  the root. A search again keeps the files ticked before. Two files of one name cannot go in one
  batch, because each asset's results go to a folder with its name. Names that differ only in case
  count as one, because they are one folder on Windows.
- **Name:** what the batch's folder and the list of batches call it. With none given, it is the name
  of the first asset, and how many more there are.
- **Engines:** PhysX, Newton, or both. Each shows its Python, or a link to the settings when it has
  none.
- **Newton repeats:** 1 or more runs of each asset (section 6.7).
- **Variants:** typed as `SET=VALUE`. The inspector (section 6.5) lists the variant sets of an asset.
- **Settings:** settle time, with the spec's value next to it, and floor. A value that is not the
  spec's gets a mark on every screen of its results, because `results.json` then says that the
  settings differ from the spec.
- **Replay (phase 4, built):** record the motion of each check (`--replay`, section 5.5). It is not
  ticked by default yet. In Newton, recording adds under 1 % to a run of the test assets, but the
  G2 and PhysX are not measured yet (section 11).
  `batch.json` records the choice, and the batch's page says "replay".
- **Scenarios:** after the checks, run the scenarios (`--scenarios`, spec.md section 7): SLOPE
  puts each wheeled robot on slopes of 5 to 30 deg. Not ticked by default: it adds up to 28 drives
  of each robot. `batch.json` records the choice, and the batch's page says "scenarios".
- **Acceptance:** the kind of asset the batch holds, as acceptance profiles (`--accept`, spec.md
  section 8): rigid-prop, articulated-prop, manipulator, gripper, mobile-robot, each with the
  checks it needs in its tooltip. None is ticked by default, and the verdicts stay the same either
  way: each run only says whether it covered those checks. The page takes the profiles from the
  settings API, so it offers those of the proofmass-check it runs with. An engine's Python with
  proofmass-check older than 0.17.0 has no `--accept`, so the batch does not start and says so.
  `batch.json` records the profiles, and the batch's page says "accept" with them.
- **The command:** the command line each worker will run, to copy, so a run from the GUI can be
  repeated without it.
- **Start:** the GUI tests each engine's Python again, writes `batch.json`, and queues the runs.
  One worker runs at a time, in the order of the runs, because each engine needs the GPU.
- **The form stays:** the page keeps the form in the tab's `sessionStorage`, so a look at a file in
  the inspector, at the settings, or a reload does not empty it. Starting the batch, or Clear the
  form, forgets it.

### 6.3 Batch view (phase 1; live in phase 2, built)

- **Matrix:** one row per asset and engine, one column per check, and one per scenario after them
  when a run has scenarios. The five wheeled checks share one column that opens into five. A cell
  shows PASS, FAIL or `N/A` as a colour and a sign, never as a colour only. A run that stopped with
  an error has empty cells, and ERROR as its result. What is running or waiting is in the table of a
  live batch (below).
- **Each row:** the run's verdict, its seconds, and its highest margin. A run with
  `engine_cannot_run` carries "N not run" next to its verdict, and a banner above the matrix says
  that a pass does not cover those checks (spec.md, section 5). A run with `wheels_without_mobile`
  carries "wheels not checked", with the joints in its tooltip, and a banner says why. A run with
  `gripper_without_site` carries "grip not checked" in the same way, a run with
  `wheels_without_force_limit` carries "torque not checked", and a run with `bodies_of_one_density`
  carries "mass not checked". A run with `--accept` whose acceptance is incomplete carries
  "acceptance incomplete", with each check it did not cover, its `na_reason` and its reason in the
  tooltip.
- **Filters:** only the runs that did not pass, and text in the asset's name or the file's.
- **A cell:** shows the check's detail line on hover. The asset's name opens the asset view.
- **Live (phase 2):** above the matrix, a table of the batch's assets and runs. A running asset
  shows its check, the step of that check from the events, and the time so far. An ended asset
  links to its page. Cancel one run, or the batch: the asset a worker is on gets no
  `results.json`. The log of each run's newest worker, and the command of each run, open below.
  When an asset ends, the matrix is read again. The panel is read every 1.5 s, but a part of it is
  drawn again only when it changes, so the open list of commands stays open and text selected in
  the log stays selected until new lines come. The filter of the matrix keeps the text cursor.
- **When the GUI closes:** it stops the worker that runs, so no engine runs on without it.
- **Header:** counts by verdict, for the batch and for each check; total time; versions; a banner
  when the settings are not the spec's.

### 6.4 Asset view (phase 1)

**Header:** asset name, file, the SHA-256 of the file and of its layers (spec.md, section 6), each
with a button that copies it, variants, engine and its versions, tool and spec versions, seconds,
verdict. The SHA-256 of the layers shows the number of files it covers, and on hover each file
with the start of its SHA-256. The notes from `results.json` follow the header and are never
folded away.

**Joints**, when the results have measurements:

- One row for each measurement, grouped by subject: the joint, the site, or the whole asset.
- Sorted with failed measurements first, then by margin, highest first.
- Columns: subject, check, case, value (deg or mm for a joint), limit, a margin bar, `ok`. A
  scenario's number with no rating to judge it shows MEASURED in place of `ok`.
- A margin above the "close" level gets a mark: it passes, but a small change in the asset or the
  engine can make it fail. The level is 0.8 by default. It is a GUI setting, not a rule of the spec,
  and it never changes a verdict. In Newton it matters most, because its results can differ from
  run to run (spec.md section 5).
- When the run has a replay (phase 4, built), each row has a play button. It opens the inspector
  and plays the clips of that measurement (section 6.11). A row of LOAD, INERTIA or TORQUE has none: they
  run no step, so they give no clip, and a scenario records none. The header says whether the run
  has a replay.

**Checks:** each check with its title, verdict and detail line as written (one part per line, and a
part that ends with FAIL marked). The `N/A` checks come last, each with its reason and, from tool
0.17.0 on, its `na_reason` code after it. The header links to spec.md at the run's tool version:
`https://github.com/proofmass/proofmass-check/blob/v<tool version>/docs/spec.md`.

**Acceptance**, in a run with `--accept`: above the measurements, the profiles and the status
(complete, incomplete or failed), and a table of each check the profiles need: covered, failed, not
required (`N/A` because the asset's kind does not do it) or a gap, with the gap's `na_reason` and
reason (spec.md section 8).

**Scenarios**, in a run with `--scenarios`: below the checks, in the same form. A scenario's
verdict can also be MEASURED: numbers, with no rating to judge them (spec.md section 7). It has a
sign of its own, ○, and does not fail the run.

**Results without measurements** (tool 0.2.0 and older): the screen shows the detail lines and says
why there is no joints table.

**Actions:** 3D view and inspector (phase 3), "Replay the checks" (phase 4: the inspector with the
replay of the run, at its first clip that is not ok), a tick for a comparison, and the run as one
HTML file or as CSV.

### 6.5 Inspector (phase 3, built)

From `inspect`, so it works before a run and without an engine. It opens from the page of a run
("Inspect the asset", with the run's engine, variants and floor) and from each file of a new batch.
A switch shows the plan for PhysX or for Newton.

- **One window:** the page is a workspace that fills the window, and only its parts scroll. On the left are the names:
  the asset, and below it one of four lists, its joints, its bodies, its USD prims, or the clips of the replay. In the
  middle is the 3D view (section 6.6), with the replay's controls below it. On the right is all that is known of the part
  picked. A pick on the left, in the view or in a table is the same pick everywhere. A window narrower than 900 px, or
  lower than 520 px, gets one column, with the view first.
- **The part picked:** for a joint or a body, first what the run measured on it, the failed ones first, each with a play
  button when the replay has its clips; then its values; then, folded, what the USD file writes for its prim. With
  nothing picked, the panel shows the asset: its file, what the run measured on all of it, its wheels, its plan and its
  notes.
- **Joints, on the left:** the ones with a drive, or that the run measured. The others are folded below them, "3 joints
  without a drive" or "12 fixed joints", unless the asset has only such ones. ↑ and ↓ go along the names, and Enter picks.
- **Tables:** a switch puts the tables of all joints, bodies, physics materials and gripper sites in the place of the
  view, to compare one value over many joints. The first column stays in sight when a table scrolls sideways.
- **The address** keeps the part picked, the list on the left, the search, the clip and the switches, without a new step
  in the history. So back, forward and a reload show the page as the user left it.
- **A run's marks:** opened from a run, the page names the checks that failed. Each name on the left has a sign from its
  measurements, and the highest margin of them (section 7); the asset's has the sign of the run. A check can fail on the
  whole asset, as DRIVE does, and then no joint has its mark. For a run of an engine other than PhysX and Newton, the
  page says whose plan it shows.
- **The file of a run:** `results.json` names the USD file as the run's command gave it, so a
  relative path counts from the folder where the GUI started. When there is no such file, the page
  asks for it, with Browse…. It takes only the run's own asset: the SHA-256 of the root file and of
  the layers must be those in the results (docs/spec.md, section 6), so it refuses another version
  whose root file is the same. The server remembers the file for every run of the asset until it
  stops, and asks again when the file changes. A file that is where the results name it opens as
  before, also when it changed after the run, and the replay then says so.
- **Joints:** name, type, bodies, limits (deg or mm), rest position, drive (stiffness, damping, max
  force) and where it comes from (PhysicsDriveAPI or MjcActuator), speed limit, mimic leader and
  ratio, the D6 joint it came from. The table's filters show the joints the drive checks move, the ones PASSIVE
  pushes, the ones with no limits, the ones that follow another joint, and the ones a run marked.
  inspect gives each joint's role from the same sets as the plan (`driven`, `pushed`, `limited`).
- **Load on a joint:** the mass it carries (the bodies `Asset.carried` gives) and the distance of
  that mass's centre from the joint axis, and the largest gravity load, next to the drive's max
  force, with a bar. The gravity load is the term PASSIVE starts its push from. With these, a user can see a
  fault like the G2's waist: 50 N m drives under 57 kg. The GUI shows the numbers and gives no
  verdict on them.
- **Bodies (the links):** mass as given, or "the engine computes it"; density; centre of mass in
  the body's frame; principal moments of inertia; the number of colliders, their approximations and
  physics materials. A click on a row tints the body in the 3D view and picks its prim. One density
  on most bodies can be a CAD tool's default material: LeKiwi's URDF gives 40 of its 45 links
  7850 kg/m³ (docs/spec.md, section 3).
- **Physics materials:** each material bound to colliders, with its static and dynamic friction,
  restitution and number of colliders, and a row for the colliders with none: the checks give them
  `DEFAULT_FRICTION`, PhysX's default, where Newton's own is 1.0. Before spec 0.14, the two engines
  gave such a collider different friction (docs/spec.md, section 5).
- **Drives:** also what the checks make of a drive (stiffness: a position drive; damping only: a
  velocity drive), its type (force or acceleration) and its target, which no check reads. The spring and the damper of
  a drive of type acceleration give an acceleration and not a force, so their units are 1/s² and 1/s.
- **USD prims:** a tree of every prim of the stage, as usdview shows it. The panel on the right gives the picked prim's
  type, applied schemas, authored attributes and relationships, and what the checks read of it:
  the body, the joint, or the collider and its physics material. "Physics prims" shows only the
  prims with a Physics, PhysX, MuJoCo or Newton type, schema or attribute, and the prims above
  them; "All prims" shows the rest too, such as render meshes and their looks. A prim that is not a
  physics prim and has children, and one with more than 20 children and no body or joint among
  them (the hulls of a convex decomposition), start folded. A search finds a prim by name or type. A pick in the tree marks
  its joint, or tints the body it is in, in the 3D view, and a joint picked elsewhere picks its prim; a target of a
  relationship picks that prim. The tree replaces the list of the joint prims' attributes of 0.3.0 to 0.15.0.
- **Plan:** each check runs, or is `N/A` with its reason, marked "expected".

### 6.6 3D view (phase 3, built)

- **Colliders** from `inspect --geometry`: hulls, cylinders and spheres in the file pose. Past 100 000
  hull triangles (a collider that is a full render mesh), the view leaves the hulls out and says so. They
  are what the engine collides, which is what the checks test. A convex hull of more than 64
  points, as a convexHull approximation of a fine mesh gives, comes from inspect as the hull of 64 of
  them, spread over it, and the view says how many hulls it draws so. The checks use the whole hull.
  LeKiwi's 81 hulls have 124,048 triangles, and the view left them out; drawn so, they have 9,620.
- **Render meshes** from `inspect --render-meshes` (section 5.3): what the asset looks like. The
  page reads them after the inspection, and WebGL 2 draws them (`meshgl.js`), on a canvas that is
  not on the page: each frame of the 2D view copies it under the colliders, joints and marks,
  with the same camera and the same light. A switch above the view chooses "Colliders", "Both"
  (the render meshes, and over them the colliders see-through, in blue) or "Render meshes"; the
  default is "Both", and the choice goes into the page's address. A tinted body is tinted in its
  render meshes too, and in a replay they move with their bodies. Without WebGL 2, or when the
  asset has none, the view shows the colliders and the switch's line says why. The 2D canvas
  fills about 250,000 triangles a second; a rover based on JPL's Open Source Rover has 4.6
  million, which WebGL draws in a few milliseconds.
- **Joints:** pivot and axis. The selected joint shows its range where the body it moves goes:
  an arc about its axis through the centre of what it carries (revolute), or a segment along its
  axis (prismatic), with both limits written and a tick at the file pose. A text that would cover another one goes below it.
- **Gripper site:** the closing axis through the grasp centre, and the box GRIP closes on, dashed.
  inspect gives the box from `grip_box()` in checks/grip.py, so it is the check's own box.
- **Scene:** the floor as a grid at the run's floor height, and the world axes in a corner. A
  wheeled robot gets an arrow along +X from its driven axle: the front the wheeled checks expect.
  In a replay, a clip without a floor has no grid, and the arrow is at the robot's middle height
  (section 6.11).
- **Colours:** opened from a run, a joint with a failed measurement in red, a close one in amber,
  and the body it moves tinted the same. A click on a joint picks it (section 6.5).
- **Moving the view:** drag to turn, Shift+drag to move, the wheel to zoom, double-click to reset.
- The view shows the file pose. When a run has a replay, the same view also plays the motion of
  each check (section 6.11).

### 6.7 Compare (phase 1)

Two or more runs side by side: the verdicts, and with measurements, the values. A row in which the
verdicts differ is marked.

- **Same asset:** the GUI matches runs by the SHA-256 of the asset's layers, `layers_sha256`
  (spec.md, section 6), and says so when it differs. So two versions of an asset with the same root
  file and different payloads are different assets. Results of proofmass-check 0.12.0 and older
  have only the SHA-256 of the root file: a pair of runs with one of them is matched by that. That
  hash does not cover the layers the root file references, so an equal hash does not prove an equal
  asset, and the GUI says so. Two folders are compared in the same way: their runs are paired by
  asset, with the same engine first.
- **Different spec versions:** spec.md says that results of different spec versions are not
  compared. The GUI shows them side by side, marks no differences, and says why.
- **PhysX and Newton:** the usual case. Every Newton column carries the note "experimental: results
  can differ from run to run".
- **More than one change:** a banner names what the runs do not share: the engine, the variants, the
  settings or the tool version. With two or more of them, a different result does not show which one
  made it, and the banner says so. The table of the runs gives each run's variants.
- **Ticks:** a run stays ticked for a comparison while its folder is open. Closing the folder takes
  its ticks away.
- **Newton repeats:** for each measurement, the lowest and highest value, and the verdicts counted
  ("PASS in 3 of 5"). A verdict that differs between repeats gets a mark.
- **Scenarios:** a scenario is a row after the checks, and its measurements are rows of the
  measurements, as a check's are. A run without `--scenarios` has an empty cell there, which is
  marked as a difference.

### 6.8 Report (phase 1)

- **Files:** one HTML file that holds its CSS and data, and opens without the GUI or a network. A
  CSV with one row per run and check or scenario (verdict, detail), and one row per measurement when
  there are measurements. After the columns of 0.16.0, the CSV has `na_reason` (an `N/A`'s code, in
  the row of the check), `acceptance` (the profiles and the status, as
  `mobile-robot,manipulator: incomplete`, in each row of a run with `--accept`) and `requirement`
  (covered, failed, not_required or gap, in the row of each check the profiles need).
- **Content:** versions, the SHA-256 of the file and of its layers, settings and their differences
  from the spec, notes, every verdict with its detail, every `N/A` with its reason. The CSV has
  both SHA-256s in each row (`sha256`, `layers_sha256`). The report leaves out nothing from
  `results.json`, and adds no verdict of its own. A run with `engine_cannot_run` carries
  "N not run" and the checks' names next to its result, in the matrix and in its section, and a run
  with `wheels_without_mobile` carries "wheels not checked". In the same way, a run with
  `gripper_without_site` carries "grip not checked", a run with `wheels_without_force_limit`
  carries "torque not checked", and a run with `bodies_of_one_density` carries "mass not checked".
  A run with `--accept` gets its acceptance table in its section, and "acceptance incomplete" next to
  its result when it did not cover a check its profiles need; each `N/A` gives its `na_reason`.
- **Paths:** `results.json` holds the full path of the asset, which can hold a user name. The report
  shows the file name only, unless the user asks for full paths.
- **Replay:** the report says that a run has a replay, and leaves the motion out. A replay can be
  18 MB (section 5.5), and the report must stay one file that opens by itself.
- **Look:** that of the GUI and of the reports on proofmass.com, for a report that goes to a
  customer: the same colours, type, tables and verdicts, from one file (section 7). The report
  carries them, the logo and the latin files of the fonts, so it needs none on the computer that
  opens it. It is light, whatever the system's theme. Printed, it is on white paper.

### 6.9 Settings (phase 2, built)

The Python of each engine, with Browse… and the versions installed in it, and the workspace. The page
reads the versions when it opens and when a Python changes, and the Test button reads them again
(section 4.1). A field is saved when the user leaves it, and when they leave the page with it changed,
so a path typed without a click on Save is not lost. A workspace given with `--workspace` is that
session's only: it stays out of the file. A Python that comes from an environment variable carries
the variable's name. A note says that Isaac Sim asks for its licence the first time it starts, and that the GUI never
accepts it: the user starts Isaac Sim once in a terminal. The "close" level for margins is fixed
at 0.8 for now.

### 6.10 Experiments (open)

In the audits, values were changed by hand and the asset run again: joint friction set to 0, a
drive's max force times 100. proofmass-check never changes a setting to make a check pass, so such
an experiment must stay apart from the checks. If it is built:

- The change goes into a session layer over the asset. The file on disk never changes.
- The results go into a folder marked as an experiment, with every change listed.
- A report or a comparison never shows an experiment without that mark.

Whether to build it, and where, is open (section 11).

### 6.11 Replay (phase 4, built)

The motion of each check and the force at each joint, from `replay.bin` (section 5.5), in the 3D
view of the inspector (section 6.6). The colliders come from `inspect`, as before. So the replay needs the same Python with pxr as
the inspector (section 4.1). `player.js` reads the file and plays it; `viewer3d.js` draws each frame.

- **Opening it:** the play button of a measurement row in the asset view (section 6.4) opens the
  inspector of the run, selects the row's joint, and plays the clips of that measurement. These
  are the clips of the measurement's check with its subject and case. When there are none, they
  are the clips of its check with an empty subject: the one clip of HOLD or DROP, or the 50 of
  STABLE.
- **The clips:** a list on the left side, in the place of the joints, grouped by check, in the order they ran. Each clip shows
  its subject, case, attempt, length and `ok` as a sign. A filter shows only the clips that are
  not ok, such as the unstable poses of STABLE or the load at which the grip slipped, and another
  the clips of the measurement it opened with. "Replay the checks" on the run's page starts at the
  first clip that is not ok.
- **Controls:** play and pause (Space), a time bar to drag, one frame back or forward (← and →),
  the previous or next clip, a speed from 0.1× to 2× of the simulated time, and loop.
- **Time:** each frame has its time. So the player shows the frame of the current time, and leaves
  out a frame that it cannot draw in time. A large asset then plays at the right speed with fewer
  frames.
- **What it draws:** the colliders at the pose of each frame. The view keeps each collider's
  triangles in its body's frame and moves them with the body. A joint's marks move with its first
  body (body0). For each operation, also:
  - settle and move: the clip's joint selected, with its target as a tick on its range;
  - push: an arrow about or along the joint's axis, with the effort;
  - trial: the grip box as a solid box, and the pull as an arrow with the load. In SHAKE, the
    arrow follows the force;
  - drive: the path of the root body on the floor, and the +X arrow.
- **Floor:** the grid of section 6.6 at the clip's `floor` (section 5.5), and no grid when the
  engine had no floor in the clip. So the clips of HOLD, TRACK, LIMIT, STABLE, SPEED and PASSIVE of
  a wheeled robot show no floor, as the engine had none: a wheel on a passive suspension can swing
  below the other wheels there, and it does not go through a floor that was not there. The clips
  of STAND, DRIVE, STRAFE, TURN and STEER show the floor. A replay of proofmass-check 0.12.0 and
  older does not give a clip's floor, so the player draws the run's floor under every clip, as its
  engine had.
- **Forces (format 2):** at each joint, the force of the frame (section 5.5): a ring about a
  revolute joint's axis, or an arrow along a prismatic one's, in the direction the force turns or
  moves the joint. A full ring, or an arrow of a fifth of the asset's size, is the drive's max
  force from `inspect`. The mark is amber from the close level (0.8 of the max force, as a margin
  is close, section 7), and red at the max force: the drive gives all it can. Without a max force,
  a quarter ring or a short arrow gives only the direction. A force under 1 % of the max force is
  not drawn, except at the selected joint.
- **Force chart:** below the controls, the force at the selected joint over the clip, with the
  drive's max force as dashed lines once the force comes within half of it; further, the title
  gives it. The line has a gap where the engine gave no force. Hover gives the value at a time, and
  a click sets the time. A clip of the whole asset changes no pick; when no joint is picked, the chart shows
  the one that comes nearest its max force in the clip. A note says what the
  engine's force is: the drive's in Newton, the force along the axis in PhysX. A replay of format
  1 has no forces, and the player says so.
- **Beside the controls:** the clip's sign, check, subject, case and attempt, and the time. At the last frame, the view
  gives the measurement's value and limit with its sign.
- **Values that are not finite:** the view stops at the last finite pose, and says from which
  time the engine gave values that are not finite. A force can be NaN by itself (section 5.5):
  the view then draws no mark for it.
- **Camera:** a clip starts with a view that holds all its frames, so a robot that drives 2 m
  stays in the view. The camera keeps its direction. The user moves the view as before, while the
  clip plays.
- **Which run:** the GUI plays a replay only when its id is the one in `results.json` (section
  5.5). The inspector reads the asset as it is now, and `inspect` gives the SHA-256 of its root
  file and of its layers. When the one of the layers, or of the root file for a replay of
  proofmass-check 0.12.0 and older, is not the run's, the view says that the colliders can differ
  from those of the run. A body of the replay that the asset no longer has is not drawn, and the
  view says so.
- **Newton:** a replay is one run of Newton, and another run can differ (spec.md section 5). The mark
  "experimental" stays above the view, and the asset's panel says why.
- **Server:** `GET /api/replay?folder=…&run=…` sends the replay of a run, and the page reads it
  whole. It takes the name from `replay.file` in `results.json`. The name must be a file name
  only, without a folder or "..", and the file must be in the folder of the results file. The
  answer is 404 when the run has no replay, and 409 when the file's id is not the run's.

### 6.12 Lab (built)

What the physics values of an asset mean, in one place, for a person who is new to them: why a stiffness
is in N m/rad, and what 100 of them do to an arm. The entries are Radian, Mass and density, Torque, Centre of
mass, Inertia, Stiffness, Damping, Speed limit, Armature, Friction, Colliders, From a servo to a drive, and Physics
step, in that order, because each one uses the ones before it. The entry on the servo goes from the data sheet of a
real one to the numbers of a drive, and says how to measure the stiffness, which the data sheet does not give.

- **An entry** starts with a picture from daily life, such as a door with a spring, and no unit. Then it gives
  what the unit says, an example to work out by hand, the attribute in the USD file and its unit there, what goes
  wrong, and which checks read the value.
- **A drawing** beside the text, with sliders. It calculates a textbook case in the page, such as one arm with
  one load. It is not an engine, it reads no asset, and it decides nothing about one.
- **Words** (`#/lab/words`): the names that have no number, in one or two sentences each, such as collider,
  articulation or servo. Only names that the GUI or the results use are there, and the parts of a real robot that
  they stand for. A word links to the entry that says more. `#/lab/words/collider` marks one word.
- **"?" in the inspector:** beside the values on the right and the headings of the tables that have an entry or a word,
  and beside the attributes of a prim that have an entry. The tooltip gives the short answer. A click opens the entry in a new
  tab, because the inspector would read the asset again on the way back.
- **Numbers of the spec:** an entry that quotes one takes it from `LAB_RULES` in `lab.js`, and a test compares
  those with `rules.py`. The physics steps of the engines are in `LAB_STEPS`, and a test compares them with the engines.
- **A new entry** goes into `LAB` in `lab.js`, after the entries that it uses, and its attributes into
  `labOfAttribute()`. A name without a unit goes into `LAB_WORDS`.
- **What stays out:** results of assets, and the values of a maker's product. An example here is one that a
  reader can check with a calculator.

## 7. How results are shown

- **Units:** degrees and millimetres for joints, as spec.md section 1 says for reports. m/s, kg, N
  and N m elsewhere. The files stay in SI units, and the GUI converts only what it shows.
- **Digits:** as many as the detail line gives for the same value. A failing value is never
  rounded so that it looks equal to its limit.
- **Verdicts:** a word or a sign together with a colour. `N/A` is grey, and never counts as a
  failure.
- **Newton:** the note from section 6.7 on every Newton run.
- **Settings:** a banner on every screen of results with a run whose settings are not the spec's:
  the matrix, the asset view and the comparisons.
- **Errors:** the error from `results.json`, and the last lines of `run.log`.
- **Keyboard:** Tab goes to the rows that a click picks (joints, bodies, clips, prims), and Enter
  picks one.
- **Long tables:** a table taller than most of the window scrolls in its own box, so its head stays
  in sight.
- **A narrow window:** the bar takes two lines and leaves out the path, which the page's title gives.
- **Look:** that of the reports on proofmass.com: ash paper and white tables, whatever the system's
  theme, with the Proofmass logo, Archivo for text and, narrower and heavier, the headings, IBM
  Plex Mono for codes and values, one safety orange, square corners and 1 px rules. The main action
  is the orange button, and a button that leads on (New batch, Open folder, Start the batch) has an
  arrow. The fonts come with the package and from the page's own server (SIL OFL 1.1, see NOTICE),
  so the page still loads nothing from another computer.
- **One source of styles:** `static/proofmass.css` holds the colours, the type and the parts that the
  pages share: buttons, fields, tables, verdicts, banners. The GUI loads it before `app.css`, and the
  HTML report carries it (section 6.8). A colour is written only there; the other styles use its name.
  A test checks that, and that small text has a contrast of 4.5:1 or more.

## 8. Phases

| Phase | GUI | proofmass-check | Done when |
|---|---|---|---|
| 1. Viewer | server, batches, batch view, asset view, compare, report | 5.1 measurements. The viewer also works without them. | it opens the Lightwheel and AgiBot result folders, compares PhysX with Newton, and exports a report |
| 2. Runner | new batch, live progress, settings | 5.2 events, 5.4 several assets | a batch of 10 assets runs from the GUI in PhysX and Newton, can be cancelled, and gives the same `results.json` as the command line |
| 3. Inspector and 3D | inspector, 3D view | 5.3 inspect | the inspector shows the plan before a run, and the 3D view marks the joints that fail |
| 4. Replay | the replay in the inspector, the play button, the batch option | 5.5 the replay | a run of the G2 in PhysX and in Newton plays every clip, `results.json` is the same with and without `--replay` (in Newton, the verdicts), and the cost of recording is measured |
| 5. Experiments | after the decision in section 11 | | |

Phases 1 to 4 are built. Phase 2: a batch of 10 assets ran from the GUI in PhysX and in Newton in
November 2026, and gave a results file for each of the 20 runs. Cancelling is tested with a fake
worker (section 9). Phase 3: the inspector opened the G2 in December 2026 (745 prims, inspect in
1.5 s). Phase 4: replays were recorded in both engines, on the test assets and on robots. Its "done
when" still needs a run of the G2 and the cost of recording there, and in PhysX.

## 9. Tests

- **Server:** pytest, in CI, without a GPU. The API, the token and Origin checks, which files it
  serves, the workspace layout, and reading `results.json` with and without measurements.
- **Fixtures:** `results.json` files from runs with `tests/fake_engine.py`, one run that stopped
  with an error, and one where every check is `N/A`.
- **Workers:** `tests/fake_worker.py` writes events and results as `run` does, so no engine is
  needed. It can crash in the middle of an asset, or wait to be cancelled.
- **Changes in section 5:** unit tests as for any change, and the GPU tests for 5.4.
- **Replay:** the fake engine records frames, so CI tests the file (header, offsets, sizes), that
  each clip of each check has a label, and that each measurement finds its clips. A test runs
  each check with the fake engine with and without `--replay`, and compares `results.json`
  without `seconds` and `replay`. The GPU tests do the same in both engines: in Newton they
  compare the verdicts only (section 5.4).
- **Player:** CI tests which replay file the server sends (its name, and its id against the run's),
  and the batch option.
- **Dialog:** CI tests `/api/pick` and `picker.py` with the process replaced, because CI has no
  screen: the path given back, a cancel, a failure, one dialog at a time, and no dialog where the
  server cannot offer one. That the dialog opens in front of the browser was checked by hand on
  Windows 11.
- **Front end:** `tests/gui_page.js` runs the page's scripts in Node, on a small stand-in for the DOM
  and the server, without a browser or a package. Each scenario is a pytest test: a slow server, two
  clicks, the banners, the keyboard, the order of a replay's clips. It has no layout.
- **In a browser:** `tests/test_gui_browser.py` opens every page in the Chrome or the Edge of the computer, with
  Playwright, a package for development only. It downloads no browser: without one, the tests are skipped, but in CI they
  must run. They see what the stand-in cannot: an error in the console, a page wider than its window, parts of the
  inspector that cover each other, an empty 3D view. Whether a page looks good is still checked by hand.

## 10. Not in this design

- Editing the USD, or fixing an asset.
- A replay in usdview or Isaac Sim. The frames of `replay.bin` could become a USD layer of time
  samples over the asset, so that they play a check with the asset's own meshes and materials. The
  GUI's own replay draws the render meshes (section 6.6). That can come later, from the same file.
- Two replays side by side, such as PhysX and Newton for one measurement.
- Engines in the browser.
- An Isaac Sim extension. It would tie the GUI to PhysX.
- Shared or remote use.

## 11. Open decisions

| Decision | Options | Recommendation |
|---|---|---|
| Which user comes first | the auditor, or the asset maker | the auditor. The batch view and compare serve both users, and the audits are the work done now. |
| Experiments | in this package, or not at all | decide before phase 5 |
| Replay ticked by default in a new batch | ticked, or not | not ticked for now: in Newton, recording adds under 1 % to a run of the test assets (section 5.5), but the G2 and PhysX are not measured yet. Ticked, if it adds less than 10 % to a run of the G2 in both engines. |
| The command's name | `gui`, `view` or `serve` | `gui` |
| Front-end tests with a real browser | Playwright, or by hand | by hand for now: the scripts have tests without one (section 9) |
| Public reports | the report of section 6.8 is also the template for reports on proofmass.com, or not | decide in phase 1 |
