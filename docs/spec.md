# proofmass-check specification

Version 0.27 (draft). Version 0.27 fails an inertia that no real body can have in INERTIA
(section 4.1).
Version 0.26 changes what LOAD finds in PhysX for a D6 joint: it now finds each
axis that turns, and it fails an axis that slides, because PhysX locks it (section 4.1).
Version 0.25 gives joints that have the same name in the file names of their own
(section 2). Before, one such joint hid the others, and a drive that did not hold its arm could pass.
Version 0.24 changes the Newton engine: the inertia it adds to a light joint is never more
than the joint's drive can stop, so the joint no longer swings past its target (section 5).
Version 0.23 changes how the PhysX engine holds a base: the base is now really fixed when
the articulation's root is a body (section 5). It matters for soft drives on a light base. A file that fixes such a
base itself gets a note (section 3).
Version 0.22 changes the Newton engine: it reads the armature of a joint in every schema,
and it adds inertia to a light joint whose drive would jump at its force limit (section 5).
Version 0.21 lets a soft drive sag in HOLD and TRACK: a joint passes at its
target, or where the spring of its drive balances gravity (section 4.1). No PASS becomes a FAIL.
Version 0.20 adds TORQUE: each drive is strong enough to hold the asset
in the pose that asks the most of it (section 4.1). The `manipulator` profile needs it (section 8).
Version 0.19 refuses a file that is not in metres and kilograms
with Z up, reads capsules, cones and the scale of a cylinder, and leaves out a collider that is
switched off (section 2). LIMIT sends each joint past both of its limits, not only the upper one, and
LOAD names the joints it cannot compare (section 4.1).
Version 0.18 adds acceptance profiles (`run --accept`): the checks one use of an
asset needs, and whether a run covered them (section 8). No verdict changes.
Version 0.17 ramps a wheel's speed command up when the wheel's description gives
`max_acceleration`, as a servo or a motor controller ramps a new speed (section 4.2).
Version 0.16 lets an Ackermann robot steer at the rear too, as a robot that steers at
four corners does: STEER points every steered wheel at one centre on the line across the robot through its
axle centre, and gives each driven wheel the speed of its own circle (section 4.2).
Version 0.15 holds a wheeled robot's base where the file puts it, with no floor, for
LOAD, the drive checks and PASSIVE: held 0.05 m up, a passive suspension could swing a wheel down onto
the floor short of the joint's limit (sections 1 and 3).
Version 0.14 gives a contact with the floor the same friction in every engine: the
friction of the asset's collider, and PhysX's default for a collider with no material (section 1).
Version 0.13 adds scenarios, which run only when asked (`run --scenarios`):
SLOPE puts a wheeled robot on slopes and measures the steepest it holds braked and climbs (section 7).
A wheeled robot can give the slope it is rated for, `max_slope` ([wheeled-robots.md](wheeled-robots.md)).
Version 0.12 adds robots on omni wheels: STRAFE drives them sideways, and DRIVE
and TURN give each wheel the speed that its roll direction needs (sections 3 and 4.2).
Version 0.11 reads the volume of a body's colliders (section 2) and gives a
note when most of the mass is in parts of one density, as when a CAD tool gives every part its
default material (section 3).
Version 0.10 reads a joint's speed limit for its axis from
`PhysxJointAxisAPI` first, as the PhysX schema says, and from `newton:velocityLimit` last, as
Isaac Sim 6.1's URDF importer writes it (section 2).
Version 0.9 makes the grip box's contacts in Newton hard, as in PhysX (section 5).
Version 0.8 runs Newton at a step of 0.0005 s, not 0.002 s (section 5).
Version 0.7 reads a mesh collider as its `physics:approximation` builds it
(section 2).
Version 0.6 does not push a joint that its damper holds, as a lock does
(PASSIVE, section 4.1), and finds the root body of an asset whose joints are written from the outer
links in (section 3).
Version 0.5 holds the base of an asset with position drives that is not fixed
to the world (section 3), leaves out a D6 joint to the world with every axis free (section 2), and
adds INERTIA (section 4.1).
Version 0.4 puts no floor under an asset fixed to the world (section 1), and gives DRIVE one angle
for its heading and its sideways drift (section 4.2).
Version 0.3 reads the drive of a joint from an `MjcActuator` in Newton (section 2). Version 0.2
added wheeled robots (section 4.2).

This file says what every check does and which numbers it uses. The code follows this file:
`src/proofmass_check/rules.py` holds the same numbers, and a unit test fails when the two differ.
A change to a number is a new spec version. Results of different spec versions are not compared.

A number written as `NAME` = value is the constant `NAME` in `rules.py`.

## 1. General rules

**Units.** Metres, kilograms, seconds, newtons and radians. The USD gives revolute joint angles in
degrees, and the reader converts them. Reports show angles in degrees and short distances in mm.
The file itself must be in metres and kilograms with Z up (section 2).

**Up axis.** Z up. Gravity is `GRAVITY` = 9.81 m/s² along −Z.

**Scene.** Each check starts from the asset's rest pose: each joint at its PhysicsJointStateAPI
position, else 0. The scene is an infinite floor and the asset. GRIP and SHAKE add one box.

**Floor.** `FLOOR_BELOW` = 0.001 m below the lowest collider in the file pose, and never above
z = 0. A part that only touches the floor in the file, such as a fingertip, then does not drag on
it. An asset fixed to the world gets no floor: none of its checks needs one, and an arm in its
file pose can reach through it, so that a floor would stop the arm, not its drives (a UR5e's wrist
is 19 mm above it, 0.8 m out). An asset whose base the checks hold (section 3) gets none either.
A wheeled robot is on the floor only in the checks that drive it (section 4.2) and in the scenarios
(section 7). Its other checks hold its base, with no floor (section 3).
`--no-floor` removes the floor under any asset.

**Friction.** A contact of the asset with the floor gets the friction of the asset's collider, at
least `MIN_FRICTION` = 0.01, in every engine. A collider with no physics material gets
`DEFAULT_FRICTION` = 0.5, PhysX's default; Newton's own is 1.0. The floor has `MIN_FRICTION`, and
each engine gives a contact the larger friction of its two colliders: MuJoCo always does, and PhysX
does with the floor material's combine mode "max", which wins over the mode of any other material.
Newton has one friction, a material's dynamic friction; PhysX also uses the static one. Engines
mix frictions in different ways, so this is the one rule that gives them all the same: before
version 0.14, a contact in Newton got at least the 1.0 of Newton's floor, and in PhysX the mean of
the collider's friction and the floor's 0.5.

**Seed.** Every random choice uses `numpy.random.default_rng(SEED)`, with `SEED` = 0.

**Joint tolerance.** `LINEAR_TOL` = 0.002 m for a prismatic joint, `ANGULAR_TOL_DEG` = 0.5 degrees
for a revolute joint. "At a limit" means within `LIMIT_TOL` = 2 tolerances of it.

**Settle time.** `SETTLE_S` = 1.5 s. A move gets `SETTLE_S` plus the distance divided by the
joint's speed limit (section 2), when it has one.

**Finite.** A NaN or an infinite value in a pose or a speed fails the check that measured it.

**Verdicts.** Each check gives `PASS`, `FAIL` or `N/A`, and one line of detail with the measured
numbers. `N/A` always gives the reason, in words and as a code (section 3). A run passes when no check fails.

## 2. Reading the asset

The reader never repairs the asset. It reads the USD as an engine would:

- It selects the engine's variant set (`PhysX` for PhysX; `Newton`, else `MuJoCo`, for Newton)
  when the asset has an `Enabled` variant in it, then each `--variant` the user gives.
- The file must be in metres and kilograms with Z up: `metersPerUnit` = 1, `kilogramsPerUnit` = 1 and
  `upAxis` = "Z", as NVIDIA's SimReady rules ask. The reader refuses any other file with a message, and
  the run stops with an error. It does not convert the file, because the engine loads the file itself.
  Newton 1.9 builds a 10 cm box of a file in centimetres as a box of 10 m, which passed DROP, and turns
  an asset with Y up by 90 degrees. A value that the file does not give is USD's default: 0.01 m, 1 kg
  and Y up. So a file without `metersPerUnit` or `upAxis` is refused too.
- A rigid body is a prim with PhysicsRigidBodyAPI. Its colliders are the prims with
  PhysicsCollisionAPI below it, down to the next rigid body: meshes, cubes, spheres, cylinders,
  capsules and cones. A collider that is switched off (`physics:collisionEnabled` = false) is left out,
  as the engines leave it out.
- A scaled sphere takes its largest scale. A cylinder, a capsule or a cone takes the scale along its
  axis for its height, and the larger of the two scales across it for its radius, as OpenUSD's physics
  parser reads them. A cone is read as its apex and 64 points on the rim of its base.
- A prim with PhysicsCollisionAPI of any other type, such as a `Plane`, a `Capsule_1` or an `Xform`, is
  not read. The height of the floor, DROP and INERTIA do not count it. A note gives how many there are
  and the names of a few.
- A mesh collider is read as its `physics:approximation` builds it, as Newton builds it:
  `convexHull` gives the convex hull of its points, `boundingSphere` a sphere about the mean of its
  points through the farthest one, and `boundingCube` a box along the principal axes of its points.
  PhysX keeps at most 64 vertices of a hull (`physxConvexHullCollision:hullVertexLimit`), Newton 64
  by default, and PhysX may fit its sphere and box in another way: the reader does not copy that,
  and a note says when a hull has more vertices (section 3). A mesh with `none`,
  `convexDecomposition` or `meshSimplification` keeps all its points: the pieces of a decomposition
  are the engine's.
- A mass of 0, or no PhysicsMassAPI, means the engine computes the mass. LOAD then reads it from
  the engine. A centre of mass that the USD leaves out comes from the engine too. The moments of
  inertia turn with `physics:principalAxes`.
- A drive has no force limit when `maxForce` is not set, infinite, or 1e30 or more: files write the
  largest 32-bit number, 3.4e38, for "no limit".
- A body's volume is the sum of its colliders' volumes as the USD writes them, with their scale and
  before any approximation: a cube, a sphere, a cylinder, a capsule, a cone, or a closed mesh. The
  points of a mesh that sit at the same place are joined first, as an STL writes each triangle with its
  own corners.
  In a closed mesh whose triangles turn one way, each edge is walked once in each direction; the
  edges that are not are the rims of its holes. A CAD tool can leave a seam where one edge meets two
  shorter ones along the same line (a T-junction), a hole of no area. So a mesh counts as closed when
  the areas of its holes add up to at most `HOLE_AREA_MAX` = 0.001 of its own area. A body with a
  mesh that has larger holes, or with no collider, has no volume. Only the note on masses of one
  density reads it (section 3).
- A joint that targets a prim inside a body means that body.
- Joints in different places of the file can have the same name, as in a robot with two arms that
  references one arm file twice. Each such joint gets as many of the prims above it in its name as it
  takes to tell them all apart, for example `left/joint1` and `right/joint1`. The results, the notes and the
  replay use these names, and the engines find such a joint by its path. A name that one joint has stays as
  it is. `SimReady_Metadata.mobile` must use these names too: with a wheel or a steering joint under a name
  that several joints have, the file is refused.
- A disabled joint (`physics:jointEnabled` = false) is left out, as the engines leave it out, so LOAD
  does not count it. The reader still keeps which bodies it would connect, for the note on loose
  bodies (section 3).
- A generic (D6) joint becomes one joint per free axis, as in PhysX. An axis whose low limit is
  above its high limit is locked. A D6 joint between a body and the world with all six axes free,
  no limit and no drive is left out, and the engines switch it off. Isaac Sim writes one at the root
  of an articulation (Franka Panda's `rootJoint`). PhysX keeps the base in place with it, and Newton
  does not build it, so the asset failed LOAD in Newton. Without it the asset is held (section 3),
  as PhysX held it.
- A joint's speed limit is `physxJointAxis:<axis>:maxJointVelocity` (`PhysxJointAxisAPI`) for
  its own axis: `angular` for a revolute joint, `linear` for a prismatic one, and the axis's name,
  such as `rotX`, for an axis of a D6 joint. When the joint has none for its axis, its speed limit
  is `physxJoint:maxJointVelocity`, which applies to every axis of the joint. The PhysX schema
  says that the value for the axis takes precedence. When the joint has neither, its speed limit is
  `newton:velocityLimit` (`NewtonJointAPI`), which also applies to every axis of the joint. Isaac
  Sim 6.1's URDF importer writes only this one, and PhysX reads it from omni.physx 110.3.1 on. All
  three are in deg/s for a revolute axis and m/s for a prismatic one. A joint with none of them, or
  with `inf`, has no speed limit.
- A mimic joint (PhysX, MuJoCo or Newton schema) follows its leader. PASSIVE does not push it.
- A joint's drive is its PhysicsDriveAPI. In Newton, a joint without one, and with one axis, gets
  its drive from an active `MjcActuator` that targets it, as Newton's importer does. The actuator
  must have the shape of MuJoCo's `<position>` or `<velocity>` shortcut: gain type `fixed`, bias
  type `affine`, no dynamics, gear 1, and with gain kp a bias of (0, -kp, -kv) for a position
  drive or (0, 0, -kp) for a velocity drive. Any other actuator is a motor that the user commands,
  and is not a drive. PhysX does not read an `MjcActuator`, so in PhysX such a joint has no drive.

Missing data is not a failure of a check. A check that needs it reports `N/A`.

## 3. Which checks run

| Check | Runs when | Else `N/A`, because |
|---|---|---|
| LOAD | always | |
| INERTIA | a body has its mass, its inertia (`diagonalInertia`, not 0) and colliders in the USD, or an inertia that no real body can have | no such body |
| DROP | the run has a floor, the asset is not fixed to the world, is not a wheeled robot, and has no position drives | the asset is held, STAND drops it, or its joints are checked instead |
| HOLD | a joint has a position drive (stiffness > 0) | no joint has a position drive |
| TRACK, LIMIT, STABLE | a joint with a position drive has both limits | no driven joint has limits |
| SPEED | a driven joint with limits also has a speed limit | no driven joint has a speed limit |
| TORQUE | a joint with a position drive has a force limit (`maxForce`) | no driven joint has one, or each that has is in a loop, on a D6 joint or not joined to the root body |
| PASSIVE | a joint without a position drive has both limits, and follows no other joint | no such joint, or its damper holds each one (section 4.1) |
| GRIP, SHAKE | a gripper site has `gripper_maxPayload`, sits on a body, and the gripper is fixed to the world or held | the reason for each site |
| STAND, DRIVE | the asset is a wheeled robot and the run has a floor | not a wheeled robot |
| STRAFE | a wheeled robot with omni drive | other robots do not drive sideways |
| TURN | a wheeled robot with differential, skid-steer or omni drive | an Ackermann robot steers instead |
| STEER | a wheeled robot with Ackermann drive | other robots turn instead |

**Why `N/A`, as a code.** Each `N/A` also gives its reason as a code, `na_reason` in `results.json`,
so that a program can tell a check that cannot apply from one that lacks data. The code changes no
verdict, and a run with any of them passes when no check fails.

| `na_reason` | Means | For |
|---|---|---|
| `not_applicable` | what the asset has puts the check out: another check covers it, or a robot of its kind does not do it | DROP of an asset fixed to the world, of a wheeled robot or of one with position drives; STRAFE, TURN and STEER that do not fit the robot's drive; PASSIVE when a damper holds each joint |
| `no_data` | the asset lacks what the check needs | INERTIA, HOLD, TRACK, LIMIT, STABLE, SPEED, TORQUE and PASSIVE without the joints, drives, limits or masses they need; GRIP and SHAKE without a gripper site they can test; the wheeled checks without `SimReady_Metadata.mobile` |
| `engine` | the engine cannot run it yet (section 5) | a check outside the engine's supported set; SLOPE when the engine cannot build its world |
| `setting` | the run's settings put it out | DROP, the wheeled checks and SLOPE in a run without a floor |
| `not_built` | the engine did not build the asset as the USD describes it (LOAD) | each check the plan would run, but LOAD and INERTIA; SLOPE |
| `prerequisite` | a check it needs did not pass | SHAKE when GRIP finds no finger drive; SLOPE when neither STAND nor DRIVE passed on the level floor |

A check that the plan puts out keeps its code when LOAD then finds the asset not built. SLOPE, when
STAND does not apply, gives STAND's code. `no_data` does not say the asset should have the data: a
cupboard has no wheels. An asset whose joints look like wheels or fingers gets a note, and a list in
`results.json`, as below.

"Fixed to the world" means a fixed joint with one side empty. A wheeled robot is an asset whose
root layer has `SimReady_Metadata.mobile` ([wheeled-robots.md](wheeled-robots.md)). An asset without it
whose joints look like wheels (a revolute joint without limits, about a near horizontal axis, with a velocity
drive) gets a note that names them, and `wheels_without_mobile` in `results.json` lists them: the wheeled
checks do not run on it. When none has a velocity drive, joints like these with no drive at all, as a URDF
without drives gives them, get a note of their own, which the list does not repeat: those that no other such
joint carries, as it carries an omni wheel's rollers, and whose colliders, with all they carry, reach lower
than every body no such joint carries. A robot stands on its wheels, and an arm's joints are above them. In
the same way, an asset without a gripper site whose joints look like a
gripper's fingers (a joint that others follow, or driven sliding joints with limits on one body that
move along one line) gets a note, and `gripper_without_site` lists them: GRIP and SHAKE do not run
on it. A joint that others follow is not a finger when it or its follower is a wheel or carries one,
as a rover's rockers coupled as a differential do. A wheeled robot whose driven wheels have no force limit (a drive `maxForce` that is not set, infinite,
or the largest float, 3.4e38, as Isaac Sim writes it) gets a note, and `wheels_without_force_limit` lists them: their motors give any torque, so no check
tests whether they can move the robot. When LOAD
finds that the engine did not build every joint, every other check reports `N/A`.

**Loose bodies.** An asset with joints can have a body that no enabled joint holds to the rest: its
joint is disabled, or was never written. The engine builds it as a free body, and it falls off. No check
fails: LOAD compares the joints that are enabled, DROP looks at the root body and the lowest collider, and
PASSIVE has no joint to push. A cabinet with its door's hinge disabled passed every check that runs on it.
So such an asset gets a note that names each loose body and the disabled joints that would hold it. Bodies
joined to each other are written together (`door + handle`). A body is loose when enabled joints lead from
it neither to the root body, nor to the world, nor to a kinematic body, which does not fall. A rigid body
that is switched off (`physics:rigidBodyEnabled` = false) can be loose: Newton 1.9 still builds it as a free
body, and it falls. A D6 joint with every axis locked holds a body, as a fixed joint does; one that joins a
body to the world with every axis free is left out (section 2) and holds nothing. An asset with no joints at
all gets no note: its bodies are separate props. A base that is not fixed to the world gives none either, as
the rest is joined to it.

It is a note, not a check, because a valid asset can have a loose body: a pot with a hinged handle and a
lid that lies on it, a drawer with things in it, or a tool or a battery whose joint a scene switches on
when it is attached. The file does not say whether a part must stay on, not even with a disabled joint, so a
check would fail such assets.

**Masses of one density.** No check tests whether a body's mass is right. A CAD tool gives a part
that has no material its default one, so a model exported from it can give every part the
density of one material. LeKiwi's URDF (a small mobile robot with an arm) gives 40 of its 45 links
the density of steel, 7850 kg/m³, the default material of Autodesk Fusion, and the robot weighs
17.3 kg; it passes every check that runs on it. A body's density is its mass in the USD over its
volume (section 2); a body without both is not measured. Bodies whose masses and volumes both
differ by at most `ONE_DENSITY_TOL` = 0.01 are copies of one part: four copies of a wheel share a
density whatever they are made of. When at least `ONE_DENSITY_MIN_PARTS` = 3 parts, whose
densities differ by at most `ONE_DENSITY_TOL`, hold at least `ONE_DENSITY_SHARE` = 0.8 of the mass
the USD gives, the asset gets a note with their density, and `bodies_of_one_density` lists them (of
such groups, the heaviest). It is a note, not a check: a robot can be made of one material. In 6
arms and grippers and 6 wheeled robots of Isaac Sim, 10 appliances of Lightwheel, and PreciseFlex,
no group holds that share; Jackal's four wheels, the only bodies it gives a mass, are copies of one
part.

**Hulls of more than 64 vertices.** PhysX keeps at most 64 vertices of a `convexHull` collider:
Isaac Sim gives `physxConvexHullCollision:hullVertexLimit` the range 8 to 64, and 255 changed
nothing in a run. Newton also keeps 64 (`Mesh.MAX_HULL_VERTICES`), unless the collider has
`NewtonMeshCollisionAPI` with a larger `newton:maxHullVertices`. Both engines simplify a larger
hull, so the collider they build is coarser than the one in the file, which the checks read
(section 2), and a round part becomes a polyhedron. LeKiwi's omni rollers, CAD meshes of 1280 points with
hulls of 1035 vertices, made the robot drift 5.0 degrees in DRIVE in PhysX at roller friction 1.0,
and 13 degrees at 0.5, while its wheels turned at their commanded speeds. With each roller made of 8
convex slices of 64 vertices, and the ramp of its servos (38.6 rad/s², section 4.2), it drifted 0.9
degrees. A change of friction only hides such a drift. So an asset with a `convexHull` collider
whose hull has more than 64 vertices gets a note: how many such colliders, the most vertices of one,
and the names of a few. `inspect --geometry` gives each such collider's number of vertices as
`hull_vertices`. It is a note, not a check: the simplified hull matters most where a round part
rolls.

**A base that is not fixed.** An asset with a position drive that is not fixed to the world and is
not a wheeled robot is held: every check runs with its root body fixed where the file puts it, as a
scene fixes an arm, and with no floor (section 1). The checks then test its drives, not how it
stands. A note says so. Isaac Sim's Franka Panda is such an asset once its root joint is left out
(section 2): held, it gives in PhysX the same results as with that joint.

**An articulation root on a fixed base.** `PhysicsArticulationRootAPI` on a body means a free base, and that is
right for a mobile robot. An arm can have it there and still have a fixed joint that holds the same base to the
world, as an SO-101 in USD that we tested has. PhysX then solves a free base and holds it with a separate
constraint, and a drive with little stiffness for its damping stops away from its target (section 5). The checks do
not change the file, so such an asset can fail HOLD and TRACK in PhysX alone. It gets a note, in every engine, that
names the body and the joint. To correct the file, put the API, with its `PhysxArticulationAPI`, on the fixed joint
or on a prim above the bodies. It is a note, not a check: with stiff drives or a heavy base the error is small.

**The root body** is the body a fixed joint holds to the world. Else it is the one body, of those
joined to another, that no joint carries (a joint carries its body1). A file can write its joints the
other way, from the outer links in: Isaac Sim's Leatherback has the part nearer the chassis as body1,
so its wheels are carried by nothing. When there is not exactly one such body, the root is the body
with the most joints, as a chassis is. A single chain written the other way still gives its outer
link: nothing in the file tells the two ends apart.

**Wheeled robots.** LOAD, the drive checks and PASSIVE run with the robot's root body held where
the file puts it, and with no floor, as a held asset's. A wheel has no limits, so PASSIVE does not
push it. A passive suspension joint, as a rocker-bogie's, has limits, and PASSIVE pushes it to each.
Before version 0.15 the base was held 0.05 m up, over the floor, and a wheel that swings further
down than that stopped on the floor: the bogie of a rover based on JPL's Open Source Rover (limits
−49.5 and +45.5 degrees, its front wheel about 0.2 m from the pivot) stopped at about +21 degrees,
and PASSIVE failed.

## 4. The checks

### 4.1 All assets

### LOAD: the engine builds the asset as the USD describes it

- **Why:** an engine can drop a joint without an error, or compute masses the USD does not give.
- **Rule:** every joint the engine builds is in the USD, every moving joint of the USD that can be
  compared is built, and the engine's total mass is within `MASS_TOL` = 0.01 of the USD's (only when
  the USD gives every mass).
- **What can be compared:** Newton lists every joint it builds. PhysX lists only the joints of the
  articulation. So in PhysX a moving joint outside it is not compared: a joint that closes a loop, and
  every joint of an asset without PhysicsArticulationRootAPI. LOAD names these joints, and they do not
  fail it. When the asset has an articulation, PhysX drives and measures only the joints in it, so no check
  tests the others, and the run's notes list them.
- **D6 joints in PhysX:** in an articulation, PhysX locks every axis along which a D6 joint slides and
  ignores its drive, with only a warning in its log. The asset then cannot move as its file says, so
  LOAD counts such an axis as a joint that PhysX did not build. An axis that turns is a joint of the
  articulation like any other. A D6 joint outside the articulation keeps all its axes, and is not compared.
- **Report:** joint count by drive kind, both masses, the joints that do not match, and the joints that
  are not compared.

### INERTIA: each body's inertia is possible, and fits its mass and the size of its colliders

- **Why:** an inertia far too small or too large is a wrong number, as when a unit is wrong, and
  the engines do not refuse it. Isaac Sim's Franka Panda gives each link about 1e-6 kg m² for
  0.4 to 3 kg, as if its mass sat within about 1 mm of one point. Alone, that did no harm we could
  see. But its joint 4 rests at 0 deg, outside its limits, so holding the rest pose, as HOLD,
  TRACK and LIMIT do, presses that joint into its limit. With both faults, joint1 ran 75 deg past
  a target in a run of these checks in PhysX, and in a plain Isaac Sim scene it turned through
  both of its limits. With the inertia computed from its colliders, it reaches its targets and
  stops at its limit.
  Isaac Sim's TurtleBot3 gives its 5 g caster 0.001 kg m², a placeholder of a URDF, 870 times
  the reference; fixed to the base, it adds about half to the robot's inertia about Z.
  An inertia can also have the right size and still be impossible. Whatever its shape, no body is
  harder to turn about one axis than about the two others together. The Firefly drone of the RotorS
  simulator gives 0.0348, 0.0459 and 0.0977 kg m², and models copied from it give the same. MuJoCo
  4.1 refuses such a body. Newton 1.9 makes the moments larger, here by 17 to 49 %, with a warning,
  so what it simulates is not what the file says.
- **Setup:** none: INERTIA reads the file, and gives the same result in every engine. It runs
  even when LOAD fails.
- **Reference:** the body's mass spread equally over its collider points (hull points, cylinder
  rims, sphere points), the trace of its inertia about their centroid. The points are on the
  colliders' surface, so this is up to about three times the inertia of the solid colliders.
- **Rule 1, possible:** the two smaller principal moments of each body, added up, are at least
  `INERTIA_SUM_MIN` = 0.99 of the largest one, and each moment is more than 0. When the smallest is
  not, the report gives that one over the largest. A real body is at 1 or above, and a flat plate is
  at 1. The 1 % is for a file that rounds its moments to three digits. This rule needs no mass and no
  colliders.
- **Rule 2, size:** for each body with a mass and colliders, the trace of its principal moments over
  the reference is at least `INERTIA_MIN_RATIO` = 0.01 and at most `INERTIA_MAX_RATIO` = 100.0. A
  body's mass can sit near its middle or near its rim, so the range is wide. In 66 bodies of 13
  assets that come with Isaac Sim and of ProofmassEngine, the ratio is 0.28 to 1.32; in Franka
  Panda's 11 bodies, 7e-5 to 1.3e-4.
- **Report:** the ratio of each body, and the moments of a body that breaks rule 1. A body that keeps
  rule 1 gets no number for it: a flat plate would look close to the limit, and nothing is wrong with it.

### DROP: dropped, it comes to rest on the floor

- **Why:** the most common failure of an asset: missing or wrong colliders, a bad mass or
  inertia, or parts that overlap and push each other apart.
- **Setup:** every body is lifted by `DROP_HEIGHT` = 0.1 m. The asset falls for
  `DROP_SECONDS` = 3.0 s.
- **Rule:** all values finite, the root body slower than `REST_SPEED` = 0.05 m/s, and the lowest
  collider within `FLOOR_TOL` = 0.002 m of the floor, above or below.
- **Report:** speed, distance to the floor in mm, and the tilt from the file pose. The tilt does
  not decide the result: a prop may come to rest on its side.

### HOLD: drives hold the rest pose under gravity

- **Setup:** every position-driven joint is driven to its rest position for `SETTLE_S`.
- **Rule:** every one ends within one tolerance of its rest position, or of the place where the spring of
  its drive balances gravity. That place is at most `SAG_MAX` = 20 tolerances from the rest position:
  10 deg, or 40 mm.
- **Why a joint may sag:** a drive is a spring, so its joint sags by load / stiffness. A soft drive can be the
  true one. In 50 public recordings of an SO-101 arm (SAGE, github.com/isaac-sim2real/sage), its joints were up
  to 8.2 deg from their commands in 186 holds. With a stiffness fitted to these motions, 18.6 N m/rad, the elbow
  of a LeKiwi, which has the same arm, sags 1.5 deg in Newton. Before version 0.21, that failed, and 169 N m/rad,
  which is far from the real servo, passed.
- **The place:** rest position - load / stiffness. The load is what gravity asks of the drive in the pose in
  which the asset ended, computed as for TORQUE, with every joint where the engine left it.
- **What still fails:** a joint anywhere else. A drive at its force limit has no such place, because its spring
  gives no more. A joint that rests on a limit or on another link is short of it, and so is a soft joint that
  friction holds.
- **Only the rest position counts** for a joint in a loop, on a D6 joint or not joined to the root body, and for
  a drive of the type `acceleration`, whose stiffness is not a torque per angle.
- **Report:** the distance from the rest position, or, for a joint that sags, from the other place, and then the
  sag too. A note names the joints that sag and their stiffness. Compare it with the maker's: a stiffness in a
  wrong unit can sag as a soft servo does. The rule cannot tell them apart, and the sag's limit only
  catches a large one. For a sliding joint we have no measurement behind that limit.

### TRACK: drives reach targets inside their range

- **Setup:** each driven joint with limits, one at a time, is driven to `TRACK_AT` = (0.25, 0.75)
  of its range. The other driven joints hold their rest positions.
- **Rule:** the joint ends within one tolerance of its target, or of the place where the spring of its
  drive balances gravity, at most `SAG_MAX` tolerances from the target. It is HOLD's rule, with the target in
  place of the rest position. Only the joint that moves is judged: another soft joint can sag while it holds its
  rest position, and HOLD judges that.

### LIMIT: limits stop a drive commanded past them

- **Setup:** each driven joint with limits, one at a time, is driven past its upper limit, and then
  from the rest pose past its lower one, by `OVERSHOOT` = 0.2 of its range.
- **Rule:** the joint goes past each limit by at most `LIMIT_TOL` tolerances.
- **Report:** how far past each limit the joint went. A joint that stops more than `LIMIT_TOL`
  tolerances short of a limit did not test it, and the result says how far short it stopped. That does
  not fail the check: the drive can be too weak, or two links can meet before the limit. HOLD and TRACK
  test the drives.

### STABLE: no explosion in random poses

- **Setup:** `RANDOM_POSES` = 50 poses. In each, every driven joint with limits gets a uniform
  random target inside its limits, and the pose is held for `SETTLE_S`.
- **Rule:** at the end of every pose, all values finite and no joint faster than
  `UNSTABLE_SPEED` = 50 rad/s or m/s.
- **What it does not test:** the check reads the joints only at the end of each pose. A joint that
  jumps on the way and then comes to rest passes. So does a joint that rests away from its target, as
  when two links meet.

### SPEED: drives stay under their speed limits

- **Why:** an asset that is stable at a small physics step can break at the step most users run.
  This follows NVIDIA's `velocity_limit` benchmark.
- **Setup:** the physics step is `SPEED_DT` = 1/60 s, Isaac Sim's default. Each driven joint with
  limits and a speed limit, one at a time, moves for `SPEED_SECONDS` = 2.0 s to the end of its
  range farther from rest, `SPEED_MARGIN` = 0.05 of the range short of it.
- **Rule:** after the first `SPEED_SKIP_STEPS` = 5 steps, the joint's speed stays within its
  speed limit plus `SPEED_TOL` = 0.05 of it. At the end, every driven joint is inside its limits,
  give or take `LIMIT_TOL` tolerances.
- **Report:** the highest speed after the first steps. A short joint, such as a gripper finger,
  can end its move inside the first steps, and the check then measures a joint that already
  stands. When the joint was faster in the first steps, the result gives that speed too. It does
  not change the verdict.

### TORQUE: each drive is strong enough to hold the asset in its worst pose

- **Why:** HOLD tests the rest pose, and TRACK moves one joint while the others rest. An arm that
  rests pointing up, or folded, passes both and still cannot hold itself stretched out. A wrong mass does
  the same: LeKiwi's URDF gives its arm the density of steel, and the arm then needs 8.2 N m at a
  shoulder whose servo gives 2.9.
- **Setup:** none: TORQUE computes, and runs nothing. It uses the masses and centres of mass of the USD,
  and the engine's for a body whose USD leaves them out. The root body stays where the file puts it.
- **Worst pose:** for each drive, the pose in which it needs the most torque (for a sliding joint, force)
  to hold what its joint carries against gravity. Each driven joint moves between its limits, or a full
  turn when it has none. A joint without a position drive stays at rest, and a mimic joint follows its
  leader, whose drive carries it. The search takes `TORQUE_POSES` = 512 random poses, and goes on from the
  `TORQUE_STARTS` = 8 that ask the most: one joint after the other goes to the best of `TORQUE_GRID` = 25
  places around where it is, up to `TORQUE_WIDTHS` = (1.0, 1.0, 0.1, 0.01) of its range to each side. On
  five arms of Isaac Sim it found at least 99.97 % of the most that about a million random poses gave,
  and in Newton the load it computes for a pose is the engine's own to 0.01 %.
- **Rule:** the drive's force limit (`maxForce`) is at least what the worst pose needs. There is no
  margin: a drive that only just holds an arm cannot lift it, so read how much is to spare.
- **Report:** what each drive needs, of what it gives, and for a FAIL the pose. Two more numbers are not
  judged:
  - what the drive needs with `gripper_maxPayload` at each gripper site. It is the gripper's rating, and
    the arm's can be lower.
  - the acceleration at full force, without gravity, in the pose where the drive moves the most inertia.
    Gravity does not load a vertical axis, such as the joints of a SCARA arm, so there the check
    passes whatever the force limit is. Compare this number with the maker's. A body whose USD gives no
    inertia counts as a point, and the inertia of the motor itself is not in it, so the real joint is slower.
- **What it does not test:** whether the links can reach the worst pose without touching each other or
  the floor, friction, and the torque that motion needs. A joint in a loop, on a D6 joint or not joined to
  the root body is named, and not computed. So is a drive without a force limit.
  A body whose gravity is switched off (`physxRigidBody:disableGravity`) still counts with its weight, because
  the real one has it.
- **Force limits that are too high:** a drive that is too strong passes every check. So a note says when
  each drive that gravity loads gives at least `TORQUE_SPARE` = 20.0 times what its worst pose needs. It
  looks only at joints that carry another tested joint, as a gripper's fingers are strong for
  their weight, and at those whose worst pose needs at least `TORQUE_LOADED` = 0.01 of the most that their
  mass and inertia allow. In four arms (Fanuc CRX-10iA/L, Franka Panda, UFACTORY xArm7 and Universal
  Robots UR5e) the most loaded joint has 1.5 to 2.8 times what it needs. Isaac Sim's Kinova Gen3 has
  105 times: its limits are 2340 and 540 N m, 60 times the 39 and 9 N m that Kinova's own URDF gives. It is a
  note, not a check, because the file does not say what the motors are.

### PASSIVE: a door or drawer opens to its limits and stops there

- **Setup:** each joint is pushed from rest for `PUSH_SETTLE` = 2 times `SETTLE_S`, first toward
  its upper limit, then toward its lower limit.
  - The base push is `PUSH_GRAVITY_FACTOR` = 1.5 times the gravity load the joint carries, plus
    enough to accelerate it at `PUSH_ACCEL_LINEAR` = 2.0 m/s² or `PUSH_ACCEL_ANGULAR` = 4.0
    rad/s², plus what a damping-only drive (a door closer) needs to cross the range in half the
    push time. For a revolute joint, the lever is at least `PUSH_MIN_LEVER` = 0.05 m.
  - A push that does not reach the limit is tried again `PUSH_STEP` = 4.0 times stronger, up to
    the base push plus `HAND_FORCE` = 50.0 N at the handle. On a revolute joint the handle is twice
    as far from the axis as the centre of mass.
  - A joint whose damping-only drive needs more than `DAMPER_LOCK` = 10.0 times `HAND_FORCE` at
    the handle to cross its range in half the push is held by its damper, as by a lock, and is not
    pushed. Isaac Sim's iRobot Create 3 holds its wheel drops so: 1e7 N s/m, which would take
    2e5 N. When every joint is held so, PASSIVE is `N/A`.
- **Rule:** at each limit, the joint ends within `LIMIT_TOL` tolerances of it.
- **Report:** the distance from each limit, and the push it needed; each joint its damper holds,
  with the push it would take.

### GRIP: the gripper holds its rated payload

- **Why:** this follows NVIDIA's FET028 gripper test.
- **Setup:**
  - A box at the grasp centre: `GRIP_WIDTH` = 0.7 of `gripper_maxOpening` across the pads, and the
    pad size (the length of `gripper_grip_line`, else `PAD_WIDTH` = 0.02 m) in the other two
    directions. Friction `GRIP_FRICTION` = 2.0, static and dynamic. The box has no weight.
  - The finger drives close to their closing limits. A finger joint is a limited, position-driven
    joint below the site's body that moves its bodies at least `GRIP_MIN_TRAVEL` = 0.001 m toward
    the grasp centre. The other drives hold their rest positions.
  - The box is pulled with its mass times g for `GRIP_HOLD_S` = 2.0 s, first out of the fingers,
    then along the grip line. The loads rise through `GRIP_LOADS` = (0.25, 0.5, 0.85, 1.0, 1.5, 2.0)
    times `gripper_maxPayload`, up to the first slip.
- **Rule:** in both directions, the highest load held is at least `GRIP_LOAD` = 0.85 times
  `gripper_maxPayload`. Held means: at least one finger stopped on the box, short of its closing
  limit by more than `LIMIT_TOL` tolerances, and the box slid less than `GRIP_SLIP` = 0.005 m along
  the pads. Motion along the closing axis is drift, not a slip.

### SHAKE: the grip holds while shaken

- **Setup:** as GRIP, with `GRIP_LOAD` times `gripper_maxPayload`, pulled out of the fingers with
  load × g × (1 + sin(2π f t)), with f = `SHAKE_HZ` = 2.0 Hz. So the pull reaches 2 g.
- **Rule:** as GRIP.

### 4.2 Wheeled robots

The robot's front faces +X, left is +Y and up is +Z (ROS REP-103). Every check follows one point:
the centre of the driven axle, which the robot turns about (on omni wheels, the centre of the driven
wheels; on an Ackermann robot, the centre of the axle whose wheels do not steer). Its pose is recorded every
`BASE_SAMPLE_DT` = 0.02 s. The robot drives at `WHEEL_SPEED` = 0.5 m/s, or at
`WHEEL_LIMIT_FRACTION` = 0.5 of the slowest driven wheel's speed limit when that is lower.
Speeds and rates are measured after a start-up of `STARTUP_S` = 1.5 s, or of
`STARTUP_FRACTION` = 0.4 of the run when that is shorter.

**Ramps.** A wheel's controller can limit how fast the wheel's speed changes: a Feetech STS3215
servo in wheel mode ramps to a new speed at the rate its Acceleration register sets. A USD drive
cannot say so, so the wheel's description can: `max_acceleration`, in rad/s²
([wheeled-robots.md](wheeled-robots.md)). Each driven wheel that has one gets its speed as a ramp:
from 0 when the drive starts, its target grows at that rate until it reaches the check's speed.
Each wheel ramps on its own, as its own controller does, so a wheel with a lower speed reaches it
sooner. A wheel without one gets its speed at once, as from an ideal controller. The run's notes
name each ramp. PhysX sets a ramping wheel's target at each of its steps, Newton every 0.001 s:
each time to the ramp's value at the end of that interval. A ramp longer than the start-up shows in
the speed, as the robot is still speeding up when the measurement starts.

Without a ramp, wheels that can push harder than the floor's friction allows slip as they start,
and while all of them slip, the robot goes where the slip pushes it, not where the command says.
In Newton, LeKiwi, on three omni wheels at 120 deg, with rollers of friction 0.8, turned 4.6 deg in
DRIVE with its speeds at once, and 2.5 deg with ramps of 38.6 rad/s²: its servos' Acceleration of
254, as LeRobot sets it, at 8.7 deg/s² a unit.

**Omni wheels.** An omni wheel has rollers around its rim. It rolls the robot along one direction,
its roll ([wheeled-robots.md](wheeled-robots.md)), and slides across it on its rollers, so a robot
on three or more of them can drive in any direction and turn at the same time. Each driven wheel
gets the speed that rolls its rim, along its roll, at the speed of the robot's point above it:
the robot's velocity plus the yaw rate times that point's lever about the centre. DRIVE asks for the
test speed along +X, STRAFE for the test speed along +Y, and TURN for a turn in place at
2 × speed / track. An omni robot's track is twice the mean distance of its driven wheels from their
centre, so in TURN a wheel at that distance rolls at the test speed.

#### STAND: it stands upright and still

- **Setup:** dropped from `DROP_HEIGHT` with every driven wheel braked (speed 0), for
  `STAND_SECONDS` = 3.0 s.
- **Rule:** at the end it leans less than `STAND_TILT_DEG` = 2.0 degrees and moves slower than
  `STAND_SPEED` = 0.02 m/s.

#### DRIVE: it drives straight at the commanded speed

- **Setup:** every driven wheel forward at the test speed (on omni wheels, the speeds that drive
  the robot along +X), for `DRIVE_SECONDS` = 4.0 s.
- **Rule:** it moves toward +X; its speed is within `DRIVE_SPEED_TOL` = 0.1 of the command; it
  drifts sideways less than tan(`DRIVE_YAW_TOL_DEG`) of the distance, and its heading changes less than
  `DRIVE_YAW_TOL_DEG` = 3.0 degrees. One angle bounds both where the robot points and where it goes. A
  robot that turns 2.6 deg as it starts and then drives straight drifts 4.5 % of the distance: it
  passes both. A robot that drives a curve turns more than 3 deg on the way and fails the heading.

#### STRAFE: it drives sideways at the commanded speed (omni drive)

- **Why:** a robot on omni wheels is built to drive in any direction, and it can only if the
  rollers of its wheels turn. DRIVE tests one direction. STRAFE tests the direction across it,
  which needs the rollers of other wheels: on LeKiwi, a robot on three omni wheels, DRIVE turns
  the rollers of its two front wheels only, and STRAFE those of all three. A model that makes each
  wheel one rigid body, rollers and all, looks right and turns in place, as each wheel then rolls
  along its rim, but its wheels can only skid across. LeKiwi's URDF makes its wheels so. In
  Newton, with drives of our own (the URDF has none), it drove sideways at 0.028 m/s of the
  0.120 m/s commanded. With the rollers of the same wheel mesh as bodies of their own, it drove
  at 0.110 m/s.
- **Setup:** the wheel speeds that drive the robot along +Y at the test speed, without turning,
  for `DRIVE_SECONDS`.
- **Rule:** as DRIVE, turned to +Y: it moves toward +Y; its speed is within `DRIVE_SPEED_TOL` of
  the command; it drifts along X less than tan(`DRIVE_YAW_TOL_DEG`) of the distance, and its
  heading changes less than `DRIVE_YAW_TOL_DEG`.

#### TURN: it turns in place (differential, skid-steer and omni drive)

- **Setup:** left wheels backward and right wheels forward at the test speed (on omni wheels, the
  speeds of a turn in place to the left), for `TURN_SECONDS` = 4.0 s. The expected yaw rate is
  2 × speed / track.
- **Rule (differential and omni):** the yaw rate is within `TURN_TOL` = 0.15 of the expected rate, and the
  axle centre moves less than `TURN_DRIFT` = 0.05 m.
- **Rule (skid steer):** a skid-steer robot turns by sliding its wheels, so its rate depends on the
  engine's friction model. It must turn left faster than `SKID_TURN_MIN` = 0.1 of the expected rate,
  and its axle centre must stay within one track width.

#### STEER: it drives the circle its steering gives (Ackermann drive)

- **Setup:** a left turn about a centre on the line across the robot through the axle centre. Each
  steering joint points its wheel at that centre: a joint ahead of the axle turns its wheel left, and
  a joint behind it turns its wheel right, as on a robot that steers at four corners. Each joint turns
  at most `STEER_FRACTION` = 0.5 of its range that way, and the joint that turns furthest for its
  range turns that much. On a car, that is the inner front wheel. Each driven wheel gets the speed of
  its own circle around the centre: the test speed times the wheel's distance from the centre,
  divided by the turn's radius. It drives a quarter circle plus 1 s, at most `STEER_MAX_SECONDS` = 8.0 s.
- **Rule:** it turns left, and the radius of the circle fitted to its path is within `TURN_TOL`
  of the turn's radius.
- **Why:** a rover based on JPL's Open Source Rover has six driven wheels and steers at its four
  corners. The middle wheels do not steer, so the turn's centre is on their axle's line, and the rear
  corners turn the other way than the front ones. Before version 0.16 STEER took the steering joints
  to be ahead of the axle, and gave each driven wheel the speed of a wheel on the axle's line, on its
  side. The rover's corner wheels, ahead of and behind the axle, need more. A car whose rear wheels
  are driven and whose two front wheels have the same range gets the commands of version 0.15.

## 5. Engines

Every engine runs the same plan and the same rules. An engine that cannot run a check yet reports
`N/A` for it. When the asset needs that check, the run also names it in `engine_cannot_run` and in a
note: a PASS does not cover it, and a report must say so next to the verdict, not only in the notes.

Every engine loads only the file's default prim and the prims below it, as the reader reads them.
A floor or a physics scene beside the default prim, as Isaac Sim's Jetbot, Jackal, Create 3 and
Leatherback have, is not part of the asset: the engine adds its own floor (section 1) and uses
`GRAVITY`. A physics scene inside the default prim is not used either: the PhysX engine switches it off, and the
Newton engine sets `GRAVITY` after its import.

The PhysX engine reads back what PhysX ran. After each operation (a drop, a move, a push, a grip, a drive), it
compares the number of physics steps and the time they covered, as PhysX reports each step, and the gravity of the
running simulation, with what the check asked for. The time may differ by 0.1 %, and the gravity by 0.001 m/s² on
each axis. On any other difference the run stops with an error and gives no verdict, because its numbers would be
about another motion. Isaac Sim can put its own settings back without a word: in NVIDIA's joint tests of release
2026.10.0, PhysX ran 60 steps a second, not the 240 that the tests asked for
([NVIDIA/simready-foundation#58](https://github.com/NVIDIA/simready-foundation/issues/58)).

PhysX's floor is one plane, with a physics material of its own: friction `MIN_FRICTION`, static and
dynamic, with the combine mode "max" (section 1), and restitution 0. Isaac Sim 6.1's ground plane puts a second collider, a triangle mesh, at the same
place, and on the mesh PhysX gives a cylinder collider (`UsdGeom.Cylinder`, as the wheels of
TurtleBot3, Create 3, Jackal and Limo are) far too much friction: TurtleBot3, sliding sideways on a
floor of friction 0.2, met 0.55, and on the plane alone 0.20. So the mesh has no collider.

On the plane, PhysX's own cylinder touches the floor at both rims, but can put nearly all of a
wheel's weight on one of them. When nothing presses on one rim, the direction of the cylinder's
axis decides which. A rigid axle with two level cylinders, as Create 3's wheels are, both with
their axis +Y, carried 91 % and 99 % of each wheel's load at the rim its axis points to: 47 % of
the weight on one wheel, 53 % on the other. With one cylinder turned by 180 deg, the same shape at
the same place, the split was 50 % and 50 %. While the wheels slip, at the start of DRIVE, the two
sides then push unequally, and the robot turns: on a floor of friction 0.05, Create 3 turned
8.4 deg as in its file, and 0.7 deg the other way with one wheel cylinder turned. A tilt of the axis
decides as well: Isaac Sim's TurtleBot3, whose wheel axes are 0.046 deg off level, turned 39.5 deg
on that floor, and 33.6 deg the other way with its axes level. It fails DRIVE in PhysX with
6.2 deg. In TURN, something else decides: Limo and a test rover, turning in place, carried each
wheel's load at its inner rim whichever way the cylinders pointed.

A ball, as Jetbot's wheels are, touches the floor at one point under its centre. The engine keeps
PhysX's own cylinder, as Isaac Sim does by default. With each cylinder made a convex hull
(`/physics/collisionApproximateCylinders`), the error changed but stayed: on a floor of friction
0.05, TurtleBot3 turned 57.5 deg while its wheels slipped, not 39.5 deg, and Create 3 1.5 deg, not
8.3 deg.

**The base that the checks hold is the root of the articulation.** The engine holds a base (section 3) with a fixed
joint. When the file has `PhysicsArticulationRootAPI` on a body, as a mobile robot must, the engine moves it to that
joint on its own stage, with the settings of `PhysxArticulationAPI`, so that PhysX solves a fixed base. Before version
0.23, the API stayed on the body. PhysX then solved a free base and, once in each iteration, first the joint that held
it and then the drives from the base outwards. What a later drive changes, an earlier constraint does not see again in
that iteration, so each drive missed a torque in proportion to its damping and to the step over the number of
iterations, and against its stiffness that is an angle. An SO-101 with the drives of the real servo (18.6 N m/rad and
2.1 N m s/rad), whose file has this fault itself, stopped its pan 0.81 deg from its target with no load on it, and its
shoulder 3.05 deg from it in HOLD, where its spring gives 1.7 deg. A calculation of this order gives all 18 errors
of its HOLD and TRACK within 0.004 deg. With the API moved to its fixed joint, the pan stops 0.000 deg from its target
and the shoulder 1.891 deg, as the calculation gives, and the SO-101 passes both. What is left comes from the drives
alone, and it is in proportion to the step over the number of iterations. A heavy base hides the fault: LeKiwi's elbow
stood at 0.243 deg before version 0.23, and stands at 0.242 deg now.

| Engine | Status | Physics step | Not run yet |
|---|---|---|---|
| PhysX (Isaac Sim 6.1 or 6.3) | reference | 1/240 s; SPEED uses its own step | HOLD, TRACK, LIMIT, STABLE, SPEED, GRIP and SHAKE on an asset without PhysicsArticulationRootAPI; a joint outside the articulation of an asset that has one, which the run's notes list |
| Newton | experimental | 0.0005 s, MuJoCo Warp solver | SPEED; the axes of a D6 joint, which the run's notes list |

Newton also has `SolverSteel`, since version 1.8. The engine does not use it. On LeKiwi, with
Newton 1.9, it took 1.2 to 2.2 times MuJoCo Warp's time, from 1 to 2048 worlds. With its default
`articulation_constraint_max` of 256 rows per world, it also left out about 280 of LeKiwi's contact
rows, with only a printed warning, and DRIVE, STRAFE and TURN failed. With 1024 rows, it gave
PhysX's verdicts.

What a reader of Newton's results must know:

- **Results can differ from run to run.** On the GPU, the same asset can give slightly different
  numbers each run. A joint close to a rule's limit can pass in one run and fail in the next.
  PhysX gave the same numbers in every run we compared.
- **The engine gives Newton three PhysX settings that Newton does not apply.** Joint limits are hard
  (Newton's own limit is a soft spring), an articulation's `physxArticulation:enabledSelfCollisions`
  applies, and each joint keeps its speed within its speed limit (section 2). Newton's MuJoCo
  solver applies no joint speed limit, not even `newton:velocityLimit`. A joint limit
  that the USD makes soft for PhysX (`physxLimit` stiffness above 0) stays Newton's own soft limit.
- **The grip box is hard, as in PhysX.** A MuJoCo contact is soft: with MuJoCo's default time
  constant, a pad that squeezes a light box sinks into it by millimetres, and its finger can end
  within `LIMIT_TOL` of its closing limit. The box's contacts take the shortest time constant
  MuJoCo advises, two steps, so a pad stops at the box's face. They also take the box's friction,
  `GRIP_FRICTION`, and not the larger of the box's and the pad's.
- **A wheel's ideal motor is capped.** Isaac Sim gives each wheel a velocity drive with a damping
  of 1e7 N m s per degree and no force limit: an ideal motor. MuJoCo solves a drive's damping
  implicitly, in single precision on the GPU, and that damping is 1e8 to 1e10 times what the wheel's
  inertia can take in one step: TurtleBot3, Create 3 and Jackal spun in place or left the floor in
  DRIVE and TURN. The engine caps each velocity drive's damping at 1000 times the inertia that its
  joint moves, divided by the step. A capped drive still closes 1000/1001 of its speed error in one
  step, and the three robots drive and turn at the commanded rates. A cap of 10,000 gives the same;
  one of 100,000 drives them 4 to 6 % too fast. A load turns a capped joint at most load / damping
  slower than its target: TurtleBot3's wheels, which the floor's friction loads with at most
  0.16 N m each, under 0.004 rad/s of their 15 rad/s. A position drive keeps its damping.
- **Two shapes in contact take the larger friction.** MuJoCo gives a contact the larger friction of
  its two shapes; PhysX, unless a material says otherwise, their average. So the floor has
  `MIN_FRICTION` in both engines, and PhysX's floor material has the combine mode "max"
  (section 1). Before version 0.14, Newton's floor had friction 1.0 and PhysX's 0.5, and a part
  that the asset makes slippery, such as a caster ball, dragged more in Newton: Jetbot's two caster
  balls have friction 0, and Newton turned it 13.3 % slower than commanded in TURN (174 deg/s for
  200), PhysX at 200 deg/s. Newton now turns it at 199 deg/s.
- **An omni robot drives slower in PhysX.** Both engines drive a robot on omni wheels slower than
  commanded, the more so with less friction. The GPU tests' robot, on rollers of friction 0.5, drove
  at 85 % of its command in DRIVE and 81 % in STRAFE in PhysX, and at 92 % in Newton; on rollers of
  friction 1.0, at 91 % in PhysX and 95 % in Newton. In Newton, its rollers turn as fast as the
  robot's motion needs. Neither PhysX's limit of 64 vertices on a convex hull nor heavier rollers
  explains the difference, and its cause is not known. So an omni robot near DRIVE's or STRAFE's
  speed limit can pass in Newton and fail in PhysX.
- **A joint's armature, in every schema.** The armature is the inertia of the motor's rotor, seen through
  its gears, in kg m² (kg along a prismatic joint). On the light joints of a small arm it is most of the
  inertia. PhysX reads its own two attributes, and Newton reads only `newton:armature`. So the Newton
  engine gives Newton the first of these that the file has: `newton:armature`, `mjc:armature`,
  `physxJointAxis:<axis>:armature`, `physxJoint:armature`. Before version 0.22, it left out all but the
  first, with no note.
- **PhysX joint friction is not read.** PhysX reads joint friction in two forms, and Newton reads
  neither:
  - `physxJoint:jointFriction`, a coefficient without a unit.
  - The friction efforts of `PhysxJointAxisAPI`, for the joint's own axis as its speed limit is
    (section 2): `physxJointAxis:<axis>:staticFrictionEffort` holds a still joint,
    and `physxJointAxis:<axis>:dynamicFrictionEffort` slows a moving one. They are in N m about a
    revolute joint and in N along a prismatic one. NVIDIA says that after Isaac Sim 6.1, Isaac
    Sim's URDF and MJCF importers write a joint's friction in this form.

  Newton moves the joint without friction, so a joint that friction holds still in PhysX can pass
  PASSIVE in Newton. In every engine but PhysX, a note names each joint that has either form, with
  its values: one note for `jointFriction`, one for the efforts.
- **A stiff drive on a light link can fail in Newton alone.** PhysX solves a drive implicitly,
  with its force limit. MuJoCo solves only the drive's damping implicitly, and its stiffness
  explicitly. Three results follow. The first and the last grow with the step:
  - A drive whose stiffness is too high for the link's inertia swings and does not settle, so
    HOLD or TRACK fails.
  - Since MuJoCo 4 (Newton 1.9), a drive at its force limit has no implicit damping. Where its damping
    times the step is larger than the inertia the joint moves, one step takes the joint far past the
    speed the drive wants, and the drive turns against it. The joint then jumps between its speed limits
    at every step, and TRACK fails. The jaw of an SO-101 did, at 2.1 N m s/rad on 1.4e-5 kg m², where a
    motion computed with a step of 1e-6 s is smooth. So the engine adds inertia as armature, and a note
    gives it. It brings the inertia that the joint moves up to damping times the step, but not above the most
    that the drive can stop. That is the inertia that the drive, at its force limit, stops from the joint's speed
    limit within the drive's own time constant, damping divided by stiffness, or within `STOP_STEPS` (10) steps
    when those take longer. For a joint with no speed limit, and for one whose value would be smaller, it is the
    inertia that one step at the force limit brings to `SPEED_JUMP`, 1 rad/s (1 m/s along a prismatic joint).
    The inertia changes no place where a joint comes to rest.
    A joint that gets less than damping times the step can still shake: its drive's force changes direction from
    step to step while the joint moves, and also at rest when something else shakes it, such as another joint that
    pushes against its limit. So in a replay, do not read the force of a joint that the note names as the
    force of the real drive.
    With Newton 1.9 and without this inertia (spec 0.21 and older), Fanuc CRX-10iA/L failed TRACK on J6
    by 7.0 deg, and Franka Panda on joint 5 by 2.3 deg. Versions 0.22 and 0.23 gave the joint damping times
    the step in every case. A drive with much damping for its force could not stop that much inertia in time: the
    joint swung past its target, and TRACK read it before it came back. A CRX-10iA/L with no speed
    limits failed on J4, J5 and J6 so, by up to 41 deg.
  - A stiff drive sent past a limit can push its joint several degrees past it, so LIMIT fails.

  This is why Newton's step is 0.0005 s. At 0.002 s (spec 0.7 and older), Newton alone failed
  Fanuc CRX-10iA/L's TRACK (J4, 17.5 deg), Kinova Gen3's LIMIT (joint_6, 4.1 deg) and Franka
  Panda's TRACK (joints 5 and 6, 33 deg); at 0.0005 s, all three pass these checks, as in PhysX.
  At 0.001 s, CRX failed LIMIT on J6 by 3.3 deg. A run of an arm takes about 3.5 times longer than
  at 0.002 s. Universal Robots UR5e still fails in Newton alone: with Newton 1.9, HOLD on wrist_3 by
  2.9 deg, and TRACK on shoulder_pan by 6.1 deg. A HOLD, TRACK or LIMIT FAIL in Newton is checked in
  PhysX before it is taken as a fault of the asset.

## 6. Results

`results.json` follows `src/proofmass_check/results.schema.json`. It records the spec version,
the tool and engine versions, the SHA-256 of the asset, the variants, the settings, every verdict
with its detail, and notes. Loose bodies (section 3) are only in the notes, with no list of their own.

**The asset's SHA-256.** `asset.sha256` is the SHA-256 of the root file only. An asset whose
physics is in its payloads or sublayers can change while its root file stays the same: two versions
of one robot with different masses can have the same `asset.sha256`. So `asset.layers` lists each
file of the asset's layers with its SHA-256: the root file, and every sublayer, reference and
payload under it, in every variant, as `UsdUtils.ComputeAllDependencies` finds them. A path is
relative to the folder of the root file, with `/`. The list is sorted by path, character by
character in Unicode order (`Z` before `a`). A layer in a USDZ package gives the package's file.
Textures and materials are not in the list: no check reads them, and a material such as
`@OmniPBR.mdl@` can resolve to a file in one engine's Python and to none in another's, which would
give one asset two SHA-256s. `asset.layers_sha256` is the SHA-256 of the lines `<sha256>  <path>`,
one for each file in the order of the list, each with a line feed: the lines that
`sha256sum --text` prints for these paths. So `sha256sum --text <the paths in order> | sha256sum`,
in the folder of the root file, gives it. It is the SHA-256 that tells two versions of an asset
apart. When the layers cannot be read, as for a file that is not USD, `results.json` has neither
field. Results of tool 0.12.0 and older do not have them.

`engine_cannot_run` lists the checks the asset needs that the engine cannot run yet (section 5).
Results of tool 0.3.0 and older do not have it.
`wheels_without_mobile` lists the joints that look like wheels on an asset with no mobile description
(section 3). Results of tool 0.3.2 and older do not have it. `gripper_without_site` lists the joints that
look like a gripper's fingers on an asset with no gripper site (section 3). Results of tool 0.3.3 and
older do not have it. `wheels_without_force_limit` lists the driven wheels with no force limit (section 3).
Results of tool 0.6.0 and older do not have it. `bodies_of_one_density` lists the bodies whose masses share
one density (section 3). Results of tool 0.11.0 and older do not have it. `scenarios` lists the
verdicts of the scenarios, in the form of the checks', only in a run with `--scenarios` (section 7).
Each check and scenario that is `N/A` gives `na_reason`, the code of its reason (section 3). Results of
tool 0.16.0 and older do not have it. `acceptance`, only in a run with `--accept`, says what the run
covered of the checks its profiles need (section 8). Results of tool 0.16.0 and older do not have it.

**Measurements.** Each check that ran also lists the numbers it compared with its rule, so that a
program can read them without the detail text. A measurement has a subject (a joint, a gripper
site, or empty for the whole asset), a case, a quantity, a value and a limit in SI units, a bound
(`max`: the rule wants value <= limit, `min`: value >= limit), a unit, and `ok`.

- `ok` is what the check decided for that number, with the comparison that decides its verdict. A
  check passes when every one of its measurements is ok. GRIP, when no drive closes the fingers,
  and a wheeled check whose path is not finite fail with no measurements.
- A value that is not finite is written as `null`. The limit is `null` for a number the check
  reports but does not judge.
- The detail text says the same in words. Only the measurements are meant for programs: the text
  can change between versions.

| Check | Subject and case | Quantity: limit |
|---|---|---|
| LOAD | asset | joints the engine did not build: 0; engine joints not in the USD: 0; joints not compared: none, only when there are some; mass difference (a fraction of the USD mass): `MASS_TOL`, only when the USD gives every mass |
| INERTIA | body | the two smaller moments over the largest: at least `INERTIA_SUM_MIN`, only for a body below it; inertia over its colliders' inertia: at least `INERTIA_MIN_RATIO`, at most `INERTIA_MAX_RATIO`, only for a body with a mass and colliders |
| DROP | asset | final speed: `REST_SPEED`; lowest collider from the floor (signed): `FLOOR_TOL`; tilt: none |
| HOLD | joint | error, from the rest position or, for a joint that sags, from the place where its drive balances gravity: one tolerance; sag at the place where the drive balances gravity: `SAG_MAX` tolerances, only for a joint that sags |
| TRACK | joint, `25%` and `75%` | as HOLD, from the target in place of the rest position |
| LIMIT | joint, `upper` and `lower` | past the limit: `LIMIT_TOL` tolerances; short of the limit: none, only for a joint that stopped further than that before it |
| STABLE | asset | unstable poses: 0 |
| SPEED | joint | highest speed: the speed limit plus `SPEED_TOL`; driven joints outside their limits at the end: 0; speed in the steps not measured: none |
| TORQUE | joint; `with gripper_maxPayload` | needed to hold the worst pose: the drive's force limit, and none with the payload; acceleration at full force, without gravity (rad/s² or m/s²): none |
| PASSIVE | joint, `upper` and `lower` | distance from the limit: `LIMIT_TOL` tolerances; push: the hand push |
| GRIP | site, `out of the fingers` and `along the grip line` | highest load held (kg, `min`): `GRIP_LOAD` times `gripper_maxPayload` |
| SHAKE | site | slip along the pads: `GRIP_SLIP` |
| STAND | asset | tilt: `STAND_TILT_DEG`; speed: `STAND_SPEED` |
| DRIVE | asset | distance along +X (`min`): 0, and the sideways drift no larger; speed error: `DRIVE_SPEED_TOL` of the command; sideways drift: tan(`DRIVE_YAW_TOL_DEG`) of the distance; heading change: `DRIVE_YAW_TOL_DEG` |
| STRAFE | asset | as DRIVE, along +Y: distance along +Y (`min`): 0, and the drift along X no larger; speed error; drift along X; heading change |
| TURN | asset | differential and omni: yaw rate error, `TURN_TOL` of the expected rate, and centre drift, `TURN_DRIFT`. Skid steer: yaw rate (`min`), `SKID_TURN_MIN` of the expected rate, and centre drift, one track width |
| STEER | asset | turning radius error: `TURN_TOL` of the turn's radius; yaw rate (`min`): 0 |
| SLOPE (scenario) | asset, one case each: `braked, facing up`, `braked, facing down`, `braked, sideways`, `climbing` | steepest slope held, or climbed (rad, `min`): `max_slope`, or no limit when the asset gives none |

## 7. Scenarios

A scenario puts the robot in surroundings harder than the checks' and measures what it does there.
It runs only when asked (`run --scenarios`), after the checks, in the same start of the engine. It
changes the world of the run, never the asset. A scenario gives numbers, and it judges them only
against a rating that the asset gives:

- **MEASURED:** the asset gives no rating. The scenario reports its numbers and judges nothing.
  MEASURED does not fail the run.
- **PASS:** the robot meets the asset's rating.
- **FAIL:** the robot misses the asset's rating, or the simulation went wrong (a fault, below),
  rated or not. A scenario that fails fails the run, as a check does.
- **N/A:** the scenario does not apply, with the reason, in words and as a code (section 3).

**Faults.** A simulation must never do these, so each one fails the scenario: a value of the
robot's pose or of its wheels' angles is not finite (NaN); the robot goes through the floor, as a
collider of its root body or the rim of a wheel (its centre less its radius) goes more than
`FAULT_DEPTH` = 0.02 m below it; or the root body rises more than `FAULT_RISE` = 1.0 m. The detail
text names each fault with its case and angle.

**Friction.** As in the checks, each contact of the robot gets the friction of the robot's
collider, the same in every engine (section 1). A scenario also caps it at `SLOPE_FRICTION` = 0.5,
so that its numbers do not depend on a wheel's material above that. In PhysX, a collider inside an
instance (an instance proxy) cannot get a material of its own: the scenario is N/A, and the detail
says why.

### SLOPE: the steepest slope the robot holds braked and climbs (wheeled robots)

- **Why:** a robot that stands and drives on a level floor can still roll or slide down a ramp
  with its wheels braked, or fail to climb it: its motors are too weak, its wheels slip, or it tips
  over. A rating such as "climbs 15 deg" is a claim that a simulation can test.
- **Applies to:** a wheeled robot, in a run with a floor. The braked cases run only when STAND
  passes on the level floor, and climbing only when DRIVE passes: a robot that does not stand or
  drive there tells nothing more on a slope. The detail says which cases did not run, and why.
- **Setup:** gravity tilts by the slope's angle toward the downhill direction, and the floor stays
  level: in the robot's frame, it is the same as a tilted floor. The robot starts in its rest pose on
  the floor. The angles are `SLOPE_ANGLES` = (5.0, 10.0, 15.0, 20.0, 25.0, 30.0) degrees, and the
  asset's `max_slope` when it gives one. Each case starts at the gentlest angle and stops at the first
  angle where the robot does not hold or climb. Four cases:
  - **braked, facing up**, **braked, facing down** and **braked, sideways** (downhill toward -X,
    +X and -Y): every driven wheel braked (speed 0), as in STAND, for
    `SLOPE_HOLD_SECONDS` = 4.0 s;
  - **climbing** (downhill toward -X): DRIVE's command, with its ramps (section 4.2), for
    `DRIVE_SECONDS`.
- **Rule, braked:** it holds when its axle centre never gets farther than `SLOPE_HOLD_MOVE` = 0.05 m
  from where it started, and it never leans more than `SLOPE_TIPPED_DEG` = 45.0 degrees. So a robot
  that creeps slower than 0.05 m in the case's 4 s holds, and so does one that rocks in place,
  wherever it is in a swing when the case ends. When it does not hold, the detail says how: it tips
  over; the wheels turn, when their rims turned on their joints at least half the robot's farthest
  distance (the drives do not hold them); it rocks, when the wheels hold on their joints but the
  robot rolls on them as one body and leans more than `STAND_TILT_DEG`; or it slides on its wheels.
  A test rover whose base hangs below its axle, with no caster, rocks so in Newton: braked on a slope
  of 10 deg, it swings between 0 and 30 deg of pitch for the whole case and moves 0.07 m back and
  forth, but never down the slope.
- **Why 0.05 m:** the limit separates a robot that stays where it was braked from one that goes down
  the slope. It is our choice, not a number from a standard or from a real robot: the same 0.05 m
  that TURN gives a robot turning in place for the same 4 s (`TURN_DRIFT`). A robot that slides goes
  far past it. In runs 1 deg apart in Newton, a robot on three omni wheels, braked with one side
  uphill, moves 0.017 m at 9 deg and 0.18 m at 10 deg. A robot that creeps shows no such step: the
  same robot with its front uphill moves 0.041 m at 13 deg and 0.06 to 0.07 m at 14 deg, so there
  the limit, not the robot, gives the angle. A case lasts 4 s: SLOPE does not say where a robot
  that holds will be after a minute.
- **Rule, climbing:** it climbs when its speed up the slope (+X), after the start-up of section 4.2,
  is at least `SLOPE_CLIMB` = 0.9 of the command, and it never leans more than `SLOPE_TIPPED_DEG`.
  When it does not climb, the detail says why: it tips over; the wheels slip, when they turn at
  `SLOPE_CLIMB` of their command or faster; or the wheels turn at a smaller part of their command
  (the drives cannot give the torque).
- **Verdict:** each case measures the steepest angle it held or climbed (0 when it failed the
  gentlest). With `max_slope`, SLOPE passes when every case that ran reaches it. Without it, SLOPE is
  MEASURED. A fault fails SLOPE either way.

## 8. Acceptance profiles

A run passes when no check fails, so a run that covers little can pass: LeKiwi's URDF without its
mobile description passed in tool 0.11.0 with only LOAD and INERTIA run. A profile names the checks
that one use of an asset needs. `run --accept` with profile names, separated by commas, adds
`acceptance` to `results.json`: for each check the profiles need, whether the run covered it. It
changes no verdict, not `passed`, and not the exit status, unless the run has `--strict` (below).

| Profile | Needs, with LOAD |
|---|---|
| `rigid-prop` | DROP |
| `articulated-prop` | PASSIVE |
| `manipulator` | HOLD, TRACK, LIMIT, STABLE, SPEED, TORQUE |
| `gripper` | HOLD, TRACK, LIMIT, STABLE, GRIP, SHAKE |
| `mobile-robot` | STAND, DRIVE, STRAFE, TURN, STEER |

No profile needs INERTIA. When it fails, the run fails, and so does the acceptance. When it is
`N/A`, the USD gives no inertia that it can test, and the engine computes the inertia from the
colliders, as the fix of Franka Panda's inertia did (section 4.1): that is no gap. A gripper's
fingers rarely give a speed limit, so `gripper` does not need SPEED. A robot with an arm
on wheels takes two profiles: `--accept mobile-robot,manipulator`. No profile needs a scenario: SLOPE
stays a measurement unless the asset gives `max_slope` (section 7).

Each check that a profile needs is:

- **covered:** it passed;
- **failed:** it failed;
- **not required:** it is `N/A` with `na_reason` `not_applicable` (section 3), as STRAFE and TURN of
  an Ackermann robot: what the asset has puts the check out;
- **a gap:** it is `N/A` for any other reason, which the requirement gives as `na_reason` and in
  words: SPEED in Newton (`engine`), the wheeled checks of a robot without `SimReady_Metadata.mobile`
  (`no_data`).

The acceptance is:

- **failed:** the run failed, whether or not a check that the profiles need failed;
- **incomplete:** the run passed with a gap;
- **complete:** the run passed and covered every check that the profiles need.

A run that stopped with an error has no acceptance. With `--strict`, an incomplete acceptance also
gives exit status 1, as a failed check does, and the command line says why. `--strict` needs
`--accept`.

## 9. Not in this version

- Mecanum wheels, whose rollers turn at 45 deg to the wheel's axis: the checks know omni wheels,
  whose rollers turn across it.
- Wheeled robots without `SimReady_Metadata.mobile`: the checks do not find their wheels yet.
- Visual and material checks. NVIDIA's validator covers them.
- Speed of the simulation.
