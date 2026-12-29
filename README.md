<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/proofmass/proofmass-check/main/docs/images/logo-check-dark.svg">
    <img alt="proofmass-check" src="https://raw.githubusercontent.com/proofmass/proofmass-check/main/docs/images/logo-check-light.svg" width="340">
  </picture>
</h1>

**Does this asset behave in a simulator?**

proofmass-check runs a fixed set of physics checks on a SimReady OpenUSD asset: it does not fall
through the floor, its drives hold and reach their targets, its doors and drawers open, its gripper
holds its rated payload. Each check has one pass rule and fixed numbers, written in
[docs/spec.md](docs/spec.md).

A metadata validator tells you that an asset follows the rules. proofmass-check tells you what the
asset does when physics runs.

> **Status: alpha, in development.** The checks run in PhysX (Isaac Sim 6.1 or 6.3) and, as an
> experiment, in Newton. The rules and numbers may still change before version 1.0; each change
> raises the spec version.

## The checks

| ID | What it checks | Runs on |
|---|---|---|
| `LOAD` | The engine builds the joints and the total mass of the USD, and names the joints it cannot compare | every asset |
| `INERTIA` | Each body's inertia is one that a real body can have, and fits its mass and the size of its colliders; it reads the file and runs nothing | bodies whose USD gives their mass and inertia |
| `DROP` | Dropped from 10 cm, it comes to rest on the floor | assets that are not fixed to the world and have no position drives |
| `HOLD` | Drives hold the rest pose under gravity | joints with a position drive |
| `TRACK` | Drives reach 25 % and 75 % of their range | driven joints with limits |
| `LIMIT` | Both limits stop a drive commanded past them | driven joints with limits |
| `STABLE` | In random poses inside the limits, no joint still moves fast at the end of the hold | driven joints with limits |
| `SPEED` | At a 60 Hz physics step, drives stay under their speed limits | driven joints with limits and a speed limit |
| `TORQUE` | Each drive is strong enough to hold the asset's own weight in the worst pose inside the limits; it computes this and runs nothing | joints with a position drive that has a force limit (`maxForce`) |
| `PASSIVE` | A door or drawer, pushed, reaches both limits and stops there | limited joints without a position drive |
| `GRIP` | The gripper holds 85 % of its rated payload, pulled two ways | gripper sites (NVIDIA rules GR.001 to GR.004) |
| `SHAKE` | The grip holds that load shaken at up to 2 g | gripper sites |
| `STAND` | Dropped with its wheels braked, it stands upright and still | wheeled robots |
| `DRIVE` | It drives straight along +X at the commanded speed | wheeled robots |
| `STRAFE` | It drives sideways along +Y at the commanded speed, without turning | robots on omni wheels |
| `TURN` | It turns in place at the expected rate | differential, skid-steer and omni robots |
| `STEER` | It drives the circle its steering gives | Ackermann robots |

A check that does not apply to an asset reports `N/A` with the reason. `N/A` does not fail a run.

A wheeled robot needs a short description of its wheels in the USD: see
[docs/wheeled-robots.md](docs/wheeled-robots.md).

**Scenarios** run only when asked (`--scenarios`), after the checks. They put the robot in harder
surroundings and give numbers. `SLOPE` puts a wheeled robot on slopes of 5 to 30 deg, with the same
friction in PhysX and Newton, and measures the steepest slope it holds braked (facing up, facing
down, sideways) and the steepest it climbs. A scenario judges the numbers only against a rating that
the asset gives, here `max_slope`; without one it reports `MEASURED`. A simulation fault (NaN, the
robot through the floor) fails it either way. See [docs/spec.md, section 7](docs/spec.md#7-scenarios).

## Engines

| Engine | Status | Runs in | Not yet |
|---|---|---|---|
| `physx` | reference engine | the Python of Isaac Sim 6.1 or 6.3 | joints between free rigid bodies get LOAD, INERTIA, DROP, TORQUE and PASSIVE only; no check tests a joint outside the asset's articulation, which a note names |
| `newton` | experimental, needs an NVIDIA GPU; results can differ from run to run ([spec, section 5](docs/spec.md#5-engines)) | a Python with `newton[sim,importers]` | SPEED; the single axes of a D6 joint; PhysX joint friction (`physxJoint:jointFriction`, and the friction efforts `physxJointAxis:<axis>:staticFrictionEffort` and `dynamicFrictionEffort`), which a note names |

proofmass-check runs in the Python environment that has the engine. It does not look for other
Python installations.

**NVIDIA license.** Isaac Sim asks you to accept the NVIDIA Omniverse License Agreement the first
time it starts. proofmass-check never accepts it for you.

**Crash reports.** By default, Isaac Sim sends NVIDIA a dump of the process's memory after a crash, and that can
hold parts of your asset. proofmass-check starts Isaac Sim without its crash reporter, so it sends none.

## Install

Install it in the Python environment of your engine: Isaac Sim's Python for `physx`, or the Python
that has Newton for `newton`.

```bash
pip install proofmass-check
```

The development version, from GitHub:

```bash
pip install "proofmass-check @ git+https://github.com/proofmass/proofmass-check"
```

Or the Docker image, with Newton, usd-core and the GUI, for Linux with an NVIDIA GPU
([docs/docker.md](docs/docker.md)). Open the address it prints:

```bash
docker run --rm --gpus all -p 127.0.0.1:8765:8765 -v "$PWD/work:/work" -v /path/to/assets:/assets:ro \
  ghcr.io/proofmass/proofmass-check
```

PhysX is not in the image: Isaac Sim's licence does not let others distribute it.

## Run

```bash
proofmass-check run path/to/asset.usd --engine physx
proofmass-check run a.usd b.usd c.usd --engine physx --out results
proofmass-check list-checks
```

| Option | What it does |
|---|---|
| `--engine physx` or `newton` | the engine to run on (default `physx`) |
| `--variant SET=VALUE` | select a variant; repeat for more than one. The engine's own variant set (`PhysX`, `Newton`) is selected when the asset has it |
| `--no-floor` | no floor under the asset. An asset fixed to the world never gets one |
| `--settle S` | seconds a drive gets for a move (spec: 1.5). A run with another value says so in its results |
| `--out DIR` | where to write `results.json` (default `./proofmass-check-<asset name>`). With several assets, a folder per asset in it, so their file names must differ in more than case |
| `--events FILE` | write the progress to FILE as JSON Lines, for a program that follows the run |
| `--replay` | also write `replay.bin` next to `results.json`: the motion of every body and the force at each joint in each check ([docs/gui.md, section 5.5](docs/gui.md#55-the-replay)) |
| `--scenarios` | after the checks, run the scenarios: `SLOPE` for a wheeled robot. Up to 28 more drives of each robot |
| `--accept PROFILES` | say whether the run covered every check these profiles need: `rigid-prop`, `articulated-prop`, `manipulator`, `gripper`, `mobile-robot`, separated by commas ([docs/spec.md, section 8](docs/spec.md#8-acceptance-profiles)) |
| `--strict` | with `--accept`: exit with 1 also when the run passed without covering every check its profiles need |

Several assets run in one start of the engine, which saves the start of Isaac Sim for each. The
exit status is 0 when no check or scenario failed, 1 when one failed, and 2 when the run could not
finish. With several assets, it is the highest of theirs. A pass says that no check failed, not that
the checks a use needs ran: `--accept` says that, and `--strict` makes a gap fail the command.
`results.json` holds every verdict and number, the versions of the tool, the spec and the engine,
the SHA-256 of the asset's root file, and `layers_sha256`, one SHA-256 of all its layers, which
tells two versions of an asset apart. When the engine cannot run a check the asset needs,
`engine_cannot_run` and a note name it: a pass does not cover it.
[src/proofmass_check/results.schema.json](src/proofmass_check/results.schema.json) describes it.

To see what the checks will read and which of them will run, before a run and without an engine:

```bash
proofmass-check inspect path/to/asset.usd --engine newton
```

It prints JSON: the plan with the reason for each `N/A`, the bodies with their masses and inertia,
the joints with their drives and the mass they carry, and every prim as the file writes it, with
the physics material of each collider. It needs pxr, so run it in a Python with
`proofmass-check[usd]`, not in Isaac Sim's.

A wheeled robot needs a description of its wheels for STAND, DRIVE, STRAFE, TURN and STEER. For a robot
from another maker, which has none, this proposes one and writes it in a layer next to the robot
([wheeled-robots.md](docs/wheeled-robots.md)):

```bash
proofmass-check describe-wheels path/to/robot.usd --write
```

## See the results

```bash
proofmass-check gui path/to/folder-with-results
```

This opens a page in the browser. It finds every results file below the folder, whatever its name,
and shows a matrix of runs and checks, the page of each run, and comparisons: PhysX with Newton,
one version with another, or two folders. It saves a report as one HTML file or as CSV.

![The matrix of a folder: four assets, each run in PhysX and in Newton, with the verdict of each check](https://raw.githubusercontent.com/proofmass/proofmass-check/main/docs/images/gui-matrix.png)

The page of a run lists every measurement with its limit and how much of that limit it uses, the
failed ones first.

![The page of a run: each measurement of each joint, with its limit and a margin bar](https://raw.githubusercontent.com/proofmass/proofmass-check/main/docs/images/gui-run.png)

The page also runs checks. In its settings, give the Python of each engine once (or set
`PROOFMASS_ISAAC_PYTHON` and `PROOFMASS_NEWTON_PYTHON`). A new batch then
runs the assets you tick in the engines you choose, one run at a time, and shows each check as it
runs. Its inspector works before a run too, in one window: the joints, the bodies and the USD prims by
name, a 3D view of the colliders with the joints that failed marked, and beside it what the run
measured on the part you pick, its drive and its load, and what the USD file writes for it. For a run
with `--replay` (or Replay ticked in a new batch), ▶ beside a measurement plays that check in
the same 3D view, as the engine moved the bodies, with the force at each joint against its drive's
max force. The Lab explains the physics values and their units, such as a stiffness in N m/rad, with
drawings to try, and the words, such as collider or servo. The page itself runs in any Python that has
proofmass-check, without an engine. [docs/gui.md](docs/gui.md) describes it.

![The inspector: the joints of an arm by name, a 3D view with the range of the joint that failed, and what the run measured on it](https://raw.githubusercontent.com/proofmass/proofmass-check/main/docs/images/gui-inspect.png)

The screenshots show demo assets. Their results come from a test engine that runs no physics.

## How a run works

1. **Read.** The reader reads bodies, joints and gripper sites from the USD, with the variants
   selected. The file on disk does not change.
2. **Plan.** The plan decides which checks apply to the asset, and gives the reason for each one
   that does not. The plan is the same for every engine.
3. **Simulate.** The engine runs short simulations, each from the asset's rest pose, and reports
   what it measured.
4. **Judge.** Each check compares the measurements with its rule in [docs/spec.md](docs/spec.md).

proofmass-check only measures. It never repairs an asset, and it never changes a setting so that one
asset passes. The Newton engine has fixed settings of its own, the same for every asset, because
Newton does not apply some of PhysX's: joint limits are hard, each joint stays within its speed limit,
and the damping of a wheel's ideal motor is capped. [docs/spec.md](docs/spec.md), section 5, gives each
one and the reason for it.

An asset must be in metres and kilograms with Z up. proofmass-check refuses any other file.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). To report a security problem, see [SECURITY.md](SECURITY.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Developed by [Proofmass](https://proofmass.com).
