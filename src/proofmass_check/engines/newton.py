# SPDX-FileCopyrightText: 2026 Paweł Kikta
# SPDX-License-Identifier: Apache-2.0
"""The Newton engine (experimental): the asset as Newton's own USD importer reads it.

Newton runs on NVIDIA Warp with the MuJoCo Warp solver, on the GPU. Runs of steps are captured as
CUDA graphs, which makes a step several times faster.

MuJoCo Warp holds constraints and contacts in buffers of a fixed size. They start at Newton's own
sizes. When a measurement runs out of one at any step, the engine doubles that buffer and runs it again.

A wheeled robot gets two models. The joint checks hold its base, with no floor, so the importer fixes its
root to the world; drive() needs it free on the floor, so it gets a second model, built at its first call.

Not done yet:
- SPEED: it needs a run at another physics step.
- The axes of a D6 joint: Newton builds a D6 joint as one joint with several degrees of freedom,
  and we do not address them one by one yet. The run's notes list these joints. Their speed limits
  are not applied either.

Differences from PhysX that remain (docs/spec.md, section 5). PhysX solves a drive implicitly, with
its force limit. MuJoCo solves the drive's damping implicitly, its stiffness explicitly, and Newton
puts the drive's force limit on the joint (jnt_actfrcrange), not on the actuator:
- A drive too stiff for its link's inertia swings: stable only while
  (w dt)^2 < 4 + 2 dt kd / I, with w = sqrt(ke / I). At 0.002 s, UR5e's wrist_3 was 150 times over.
  This shrinks with dt, so STEP is 0.0005 s: the misses at 0.002 s on CRX, Gen3 and Franka are gone, and
  a run of an arm takes about 3.5 times longer. UR5e still misses HOLD and TRACK in Newton alone.
- Since MuJoCo 4, a drive at its force limit has no implicit damping. Where dt x kd is larger than the
  link's inertia, such a drive jumps between its speed limits every step (the jaw of an SO-101: 2.1 N m s/rad
  on 1.4e-5 kg m2), and a step short enough would be 1/80 of ours. So the engine adds inertia as armature
  (_steady_light_drives): what is missing, or less, so that the drive can still stop the joint.
"""

import functools
import math

import newton
import numpy as np
import warp as wp
from mujoco_warp import OverflowType
from pxr import Sdf, Usd, UsdPhysics

from proofmass_check.engines import EngineUnavailableError
from proofmass_check.engines.base import (
    BaseTrace,
    DropOutcome,
    EngineBuildError,
    GripOutcome,
    GripSetup,
    JointState,
    LoadOutcome,
    Motion,
    World,
    ramp_seconds,
    ramped,
)
from proofmass_check.engines.capabilities import CAPABILITIES, supported
from proofmass_check.geometry import quat_to_matrix
from proofmass_check.model import Asset
from proofmass_check.replay import Recorder
from proofmass_check.rules import DEFAULT_FRICTION, GRAVITY, MIN_FRICTION

RAMP_STEPS = 2  # a ramping wheel's speed target changes every 2 steps (0.001 s), the shortest graph (advance())
STEP = 0.0005  # s: 2000 Hz. At 0.002 s, stiff drives on light links missed their targets (docs/spec.md, section 5)
CHUNK = 50  # steps in one CUDA graph. An even number, so the two states end in their first order.
RECORD_CHUNK = 64  # steps in one CUDA graph when the run records a replay: a frame after each, 31 per second
# The graphs for the steps that do not fill a chunk: any even count below 64 in five launches at most. A step
# outside a graph takes 25 to 50 times as long as one in a graph.
SHORT_GRAPHS = (32, 16, 8, 4, 2)
DEVICE = "cuda:0"

# MuJoCo Warp's buffers, by the solver option that sizes them, with the overflow bits that say they ran out.
BUFFERS = {
    "njmax": OverflowType.NEFC | OverflowType.NJMAX_NNZ,  # constraint rows (Newton sizes njmax_nnz from njmax)
    "nconmax": OverflowType.BROADPHASE | OverflowType.NARROWPHASE | OverflowType.CCD,  # contacts
}
FIRST_SIZES: dict[str, int] = {}  # empty: Newton's own sizes
MAX_BUFFER = 8192  # a buffer this large does not grow again

# A joint limit of the USD is hard, as in PhysX. Newton's own default limit is a soft spring (1e4 N m/rad,
# 10 N m s/rad): a drive sent past the limit goes several degrees past it and bounces. MuJoCo's limit with
# the shortest time constant it advises (two steps), critical damping, and an impedance near 1 holds it.
LIMIT_SOLREF = (2 * STEP, 1.0)  # mjc:solreflimit: time constant (s), damping ratio
LIMIT_SOLIMP = (0.99, 0.999, 0.001, 0.5, 2.0)  # mjc:solimplimit: MuJoCo's default, with dmin, dmax near 1

# The grip box is hard, as in PhysX. A MuJoCo contact is a spring, with a time constant of 0.02 s by default: a pad
# that squeezes a light box sinks into it until the spring carries the squeeze, and sinks further when the box
# touches it at fewer points. Its finger can then end near its closing limit, and GRIP reads that as a gripper that
# closed past the box. The box's contacts get the shortest time constant MuJoCo advises (two steps) and critical
# damping. The box's geom has a higher priority than the asset's geoms, whose MuJoCo default is 0. So a contact with
# the box takes the box's solref, solimp, friction and condim, not a mix of the two geoms', and its friction is
# GRIP_FRICTION, as the spec gives it. MuJoCo 4.1 has no per-geom solmix to weight the solref instead.
BOX_SOLREF = (2 * STEP, 1.0)  # time constant (s), damping ratio
BOX_PRIORITY = 1  # mujoco:geom_priority

# A velocity drive's damping, at most this many times the inertia it moves divided by the step. Isaac Sim gives a
# wheel 1e7 N m s per degree: an ideal motor, 1e8 to 1e10 times its wheel's inertia over a step. MuJoCo Warp solves
# the damping implicitly in single precision, and with such a ratio the wheels push the robot off the floor or spin
# it in place. At this ratio a drive still closes 1000/1001 of its speed error in one step, and a load slows it by
# load / damping: TurtleBot3's wheels by under 0.004 rad/s of 15. Measured on TurtleBot3, Create 3, Jackal and
# Jetbot: a ratio up to 1e4 gives the commanded speed, 1e5 gives 4 to 6 % more.
VELOCITY_DAMPING = 1e3

# The most inertia that the engine gives a light joint (_steady_light_drives) is what its drive, at its force limit,
# can stop from the joint's speed limit within the drive's own time constant, kd / kp, or within STOP_STEPS steps when
# those take longer. With more, the joint swings past its target and comes back after the check has read it. For a
# joint with no speed limit, one step at the force limit then changes the speed by SPEED_JUMP, in rad/s or m/s.
STOP_STEPS = 10
SPEED_JUMP = 1.0


@wp.kernel
def _clamp_speeds(qd: wp.array(dtype=wp.float32), limit: wp.array(dtype=wp.float32)):
    """Each joint speed within its limit, as PhysX keeps it. Newton's MuJoCo solver does not apply a joint speed
    limit, not even newton:velocityLimit."""
    i = wp.tid()
    qd[i] = wp.clamp(qd[i], -limit[i], limit[i])


@wp.kernel
def _keep_overflow(step: wp.array(dtype=wp.int32), run: wp.array(dtype=wp.int32)):
    """The overflow bits of one step, added to those of the steps before it. Newton clears MuJoCo Warp's bits at the
    start of each step (since 1.8), so after a run they show the last step only."""
    i = wp.tid()
    run[i] = run[i] | step[i]


def create() -> "NewtonEngine":
    """The engine, when Warp finds a GPU: the steps run as CUDA graphs on it, with no CPU fallback."""
    if not wp.is_cuda_available():
        raise EngineUnavailableError(
            "the newton engine needs an NVIDIA GPU with CUDA, and Warp finds none "
            "(in a container: docker run --gpus all)"
        )
    return NewtonEngine()


def _repeated_while_a_buffer_runs_out(measure):
    """A measurement starts from a reset, so it can run again: with a larger buffer, if it ran out of one."""

    @functools.wraps(measure)
    def repeated(self, *args, **kwargs):
        result = measure(self, *args, **kwargs)
        while self.sim.grow():
            result = measure(self, *args, **kwargs)
        return result

    return repeated


class NewtonEngine:
    name = "newton"
    variant_sets = CAPABILITIES["newton"].variant_sets
    reads_mjc_actuators = CAPABILITIES["newton"].reads_mjc_actuators
    recorder: Recorder | None = None  # the runner sets it for a run with a replay

    def __init__(self):
        self.asset: Asset | None = None
        self.floor: float | None = None
        self.hold_base = False
        self.sim: _Sim | None = None
        self._free: _Sim | None = None  # the model drive() runs: the robot free on the floor

    @property
    def supported(self) -> frozenset[str]:
        checks = set(supported("newton", self.asset))
        if self.sim is not None and not self.sim.free:
            checks.discard("DROP")  # Newton built no free joint, so there is nothing to lift
        return frozenset(checks)

    def version(self):
        return {"newton": newton.__version__, "warp": wp.__version__, "device": str(wp.get_device(DEVICE))}

    def open(self, asset: Asset, floor: float | None, hold_base: bool = False) -> None:
        self.asset, self.floor, self.hold_base = asset, floor, hold_base
        self.sim = _Sim(asset, floor, hold_base=hold_base, recorder=self.recorder)
        self._free = None

    def close(self, exit_code: int = 0) -> None:
        self.sim = self._free = None

    def load(self) -> LoadOutcome:
        """Newton: every moving joint of the USD must be a joint of Newton's model.

        An axis of a D6 joint counts as built when Newton built the D6 joint.
        """
        sim = self.sim
        missing, not_addressable = [], []
        for joint in self.asset.joints:
            if not joint.moves or joint.name in sim.q_at:
                continue
            (not_addressable if joint.d6 and joint.prim in sim.built else missing).append(joint.name)
        masses, coms = sim.model.body_mass.numpy(), sim.model.body_com.numpy()
        built = {path: i for path, i in sim.bodies.items() if path in self.asset.bodies}
        return LoadOutcome(
            missing=tuple(missing),
            masses={path: float(masses[i]) for path, i in built.items()},
            coms={path: np.array(coms[i], float) for path, i in built.items()},
            not_addressable=tuple(not_addressable),
            added_armature=sim.added_armature,
        )

    @_repeated_while_a_buffer_runs_out
    def drop(self, height: float, seconds: float) -> DropOutcome:
        sim = self.sim
        sim.reset(lift=height)
        sim.targets({})
        sim.begin()
        sim.run(seconds)
        sim.end()
        body_q, body_qd = sim.s0.body_q.numpy(), sim.s0.body_qd.numpy()
        poses = {}
        for path, i in sim.bodies.items():
            if path in self.asset.bodies:
                x, y, z, w = body_q[i][3:]
                poses[path] = (quat_to_matrix((w, x, y, z)), np.array(body_q[i][:3], float))
        speed = float(np.linalg.norm(body_qd[sim.bodies[self.asset.root_body]][:3]))
        return DropOutcome(poses=poses, root_speed=speed, finite=bool(np.all(np.isfinite(body_q))))

    @_repeated_while_a_buffer_runs_out
    def settle(self, targets, seconds) -> JointState:
        sim = self.sim
        sim.reset()
        sim.targets(targets)
        sim.begin()
        sim.run(seconds)
        sim.end()
        q = sim.s0.joint_q.numpy()
        return JointState(
            positions={name: float(q[i]) for name, i in sim.q_at.items()},
            finite=bool(np.all(np.isfinite(q))),
            max_speed=float(np.max(np.abs(sim.s0.joint_qd.numpy()), initial=0.0)),
        )

    def drive(self, wheels, steer, seconds, lift, sample, world: World | None = None, ramp=None) -> BaseTrace:
        """The wheels get speed targets: Newton's importer makes a drive with damping and no stiffness a velocity
        drive. The steering joints get position targets.

        The robot's own model holds its base, with no floor, when open() got hold_base, so the first drive builds
        a second model, free on the floor. The pose is read every `sample` seconds, to the nearest even number of
        steps. A world changes that model's gravity and friction in place (_set_world), until a drive without one.
        """
        if self._free is None:
            free = _Sim(self.asset, self.floor, recorder=self.recorder) if self.hold_base else self.sim
            if not free.free:  # a robot fixed in place would stand still and pass STAND
                raise EngineBuildError("Newton built no free joint for this wheeled robot, so it cannot drive it")
            self._free = free
        sim = self._free
        _set_world(sim, world)
        trace = _drive(sim, self.asset.root_body, wheels, steer, seconds, lift, sample, ramp or {})
        while sim.grow():
            trace = _drive(sim, self.asset.root_body, wheels, steer, seconds, lift, sample, ramp or {})
        return trace

    def move(self, targets, seconds, step) -> Motion:
        raise NotImplementedError("the newton engine does not run SPEED yet")

    @_repeated_while_a_buffer_runs_out
    def push(self, joint: str, effort: float, seconds: float) -> float:
        sim = self.sim
        sim.reset()
        sim.targets({})
        forces = np.zeros(sim.model.joint_dof_count, np.float32)
        forces[sim.qd_at[joint]] = effort
        sim.control.joint_f.assign(forces)
        sim.begin()
        sim.run(seconds)
        sim.end()
        return float(sim.s0.joint_q.numpy()[sim.q_at[joint]])

    def grip_scene(self, setup: GripSetup) -> "NewtonGrip":
        return NewtonGrip(self, setup)


class _Sim:
    """The asset as one Newton model, with two states, a control, and CUDA graphs of CHUNK steps and of
    SHORT_GRAPHS steps.

    The initial state is kept for resets. With a grip box, MuJoCo gets settings for grasping:
    an elliptic friction cone, impratio 10, several contacts per pair, and hard contacts on the box (BOX_SOLREF).

    With a recorder, a graph has RECORD_CHUNK steps, and a frame of the replay comes after each.
    The steps are the same, in the same order: only where the frames are read changes. Each step
    also copies MuJoCo's actuator forces (qfrc_actuator) out, the force of each drive after its
    force limit, which is the force a frame records at each joint.
    """

    def __init__(
        self,
        asset: Asset,
        floor: float | None,
        box=None,
        hold_base: bool = False,
        recorder: Recorder | None = None,
    ):
        self.recorder = recorder
        self.chunk = RECORD_CHUNK if recorder is not None else CHUNK
        self._steps = self._recorded_at = 0
        stage = Usd.Stage.Open(asset.file)  # keep the stage alive until the model is built
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            for name, value in asset.variants.items():
                stage.GetDefaultPrim().GetVariantSet(name).SetVariantSelection(value)
            for path in asset.free_roots:  # left out by the reader, and Newton would not build them
                UsdPhysics.Joint(stage.GetPrimAtPath(path)).CreateJointEnabledAttr(False)
            _hard_limits(stage)
            _self_collisions(stage)
            _armatures(stage)
        builder = newton.ModelBuilder()
        newton.solvers.SolverMuJoCo.register_custom_attributes(builder)  # so the importer reads the mjc: data
        # A collider with no physics material gets PhysX's default friction, not Newton's 1.0 (docs/spec.md, section 1).
        builder.default_shape_cfg.mu = DEFAULT_FRICTION
        # Only the default prim, as the reader and PhysX load it. Isaac Sim's Jetbot has its own floor and physics
        # scene (gravity 10 m/s2) beside its default prim. A scene there is not read either, so the builder keeps
        # its own gravity, 9.81 m/s2 along -Z.
        import_options = {"root_path": str(stage.GetDefaultPrim().GetPath())}
        # A held base: the importer fixes the root to the world where the file puts it.
        if hold_base:
            import_options["floating"] = False
        try:
            info = builder.add_usd(stage, **import_options)
        except (ValueError, NotImplementedError) as e:  # the importer refuses the asset: reversed joints, a joint
            # type or a shape it does not support, an actuator on a joint it cannot drive
            raise EngineBuildError(f"Newton cannot load this asset: {' '.join(str(e).split())}") from e
        except RuntimeError as e:  # a stage with composition errors, such as a missing file
            if not str(e).startswith("USD stage has composition errors"):
                raise
            raise EngineBuildError(f"Newton cannot load this asset: {' '.join(str(e).split())}") from e
        if floor is not None and not hold_base:  # a held base has no floor under it (docs/spec.md, section 1)
            # MuJoCo gives a contact the larger friction of its two shapes: with MIN_FRICTION, the floor's contacts
            # get the friction of the asset's collider, as in PhysX.
            ground = builder.default_shape_cfg.copy()
            ground.mu = MIN_FRICTION
            builder.add_ground_plane(height=floor, cfg=ground)
        self.box = _add_box(builder, box) if box else None
        self.model = model = builder.finalize(device=DEVICE)
        # One contact per finger lets the box sink in and turn. Newton's default is 1 contact per pair,
        # MuJoCo's own default is 4, and multiccd gives several.
        self.options = {"cone": "elliptic", "impratio": 10.0, "enable_multiccd": True} if box else {}
        self.overflow = wp.zeros(1, dtype=wp.int32, device=DEVICE)  # of every step since reset(), for grow()
        self._new_solver(FIRST_SIZES)
        self._cap_velocity_damping()
        self.control = model.control()
        self.target0 = model.joint_target_q.numpy().copy()
        self.speed0 = model.joint_target_qd.numpy().copy()
        # Newton labels a joint with the path of its prim, and a free joint of its own with a name such as joint_1.
        labels, q_start = list(model.joint_label), model.joint_q_start.numpy().tolist()
        q_at = _first_index(labels, q_start, model.joint_coord_count)
        qd_at = _first_index(labels, model.joint_qd_start.numpy().tolist(), model.joint_dof_count)
        self.built = frozenset(q_at)
        # By the asset's joint names. Not an axis of a D6 joint that has several: Newton does not address it.
        whole = {j.prim: j.name for j in asset.joints if (j.repeated or j.name) == j.prim.rsplit("/", 1)[-1]}
        self.q_at = {name: q_at[path] for path, name in whole.items() if path in q_at}
        self.qd_at = {name: qd_at[path] for path, name in whole.items() if path in qd_at}
        self.speed_limit = _speed_limits(asset, self.qd_at, model.joint_dof_count)
        self.added_armature = self._steady_light_drives(asset)
        free = int(newton.JointType.FREE)
        # Where the coordinates of each free joint start in joint_q
        self.free = [i for i, t in zip(q_start, model.joint_type.numpy().tolist(), strict=False) if t == free]
        self.bodies = dict(info["path_body_map"])  # USD path: body index
        self._recorded = [self.bodies.get(path) for path in asset.bodies]  # None: a body Newton did not build
        # None: a joint Newton did not build, or an axis of a D6 joint, which it does not address
        self._forces_at = [self.qd_at.get(name) for name in recorder.joints] if recorder is not None else []
        self.init = model.state()
        self.s0, self.s1 = model.state(), model.state()
        self.world: World | None = None  # what _set_world gave the model
        self.own_world: tuple[np.ndarray, np.ndarray] | None = None  # the model's gravity and shape friction

    def _new_solver(self, sizes):
        try:
            self.solver = newton.solvers.SolverMuJoCo(self.model, **self.options, **sizes)
        except ValueError as e:  # MuJoCo refuses the model it gets: a body with no joint, an empty force range
            raise EngineBuildError(f"Newton's MuJoCo solver cannot build this asset: {' '.join(str(e).split())}") from e
        self.graphs = {}  # by number of steps. A graph runs the solver it was recorded with.
        # The drives' forces, for a replay. Only a copy after each step: it changes nothing the solver computes.
        self.observables = None
        if self.recorder is not None:
            self.observables = self.solver.observables({newton.solvers.SolverMuJoCo.ObservableKind.QFRC_ACTUATOR})

    def _cap_velocity_damping(self):
        """Each velocity drive's damping at most VELOCITY_DAMPING x its inertia / STEP, in the model, so a solver that
        grow() builds later has it too. A position drive keeps its damping."""
        damping = self.model.joint_target_kd.numpy()
        velocity = self.model.joint_target_mode.numpy() == int(newton.JointTargetMode.VELOCITY)
        capped = False
        for dof, i in self._inverse_inertia().items():
            if velocity[dof] and damping[dof] > VELOCITY_DAMPING / (STEP * i):
                damping[dof] = VELOCITY_DAMPING / (STEP * i)
                capped = True
        if capped:
            self.model.joint_target_kd.assign(damping)
            self.solver.notify_model_changed(newton.ModelFlags.JOINT_DOF_PROPERTIES)

    def _inverse_inertia(self) -> dict[int, float]:
        """By Newton's degree of freedom, one over the inertia the joint moves in the rest pose: MuJoCo's
        dof_invweight0, which counts the armature."""
        inverse = self.solver.mjw_model.dof_invweight0.numpy().ravel()
        to_newton = self.solver.mjc_dof_to_newton_dof.numpy().ravel()  # -1: a degree of freedom Newton does not have
        return {dof: i for dof, i in zip(to_newton.tolist(), inverse.tolist(), strict=True) if dof >= 0 and i > 0}

    def _steady_light_drives(self, asset: Asset) -> dict[str, float]:
        """Armature for each joint whose drive would jump between its speed limits at its force limit, in the model, so
        a solver that grow() builds later has it too. Gives what it added, by joint name, in kg m2 or kg.

        At its force limit, a position drive has no implicit damping. One step then takes the joint past the speed the
        drive wants when damping x STEP is larger than the inertia the joint moves. The armature makes up the
        difference, but only so far that the drive can still stop the joint (STOP_STEPS). It changes no place where a
        joint comes to rest.
        """
        inverse, model = self._inverse_inertia(), self.model
        armature, force = model.joint_armature.numpy(), model.joint_effort_limit.numpy()
        stiffness, damping = model.joint_target_ke.numpy(), model.joint_target_kd.numpy()
        position = model.joint_target_mode.numpy() == int(newton.JointTargetMode.POSITION)
        added = {}
        for joint in asset.joints:
            dof = self.qd_at.get(joint.name)
            if dof in inverse and position[dof]:
                stoppable = STEP / SPEED_JUMP  # times the force limit
                if joint.max_speed > 0 and stiffness[dof] > 0:
                    time = max(float(damping[dof] / stiffness[dof]), STOP_STEPS * STEP)
                    stoppable = max(stoppable, time / joint.max_speed)
                missing = min(float(damping[dof]) * STEP, float(force[dof]) * stoppable) - 1 / inverse[dof]
                if missing > 0:
                    armature[dof] += missing
                    added[joint.name] = missing
        if added:
            model.joint_armature.assign(armature)
            self.solver.notify_model_changed(newton.ModelFlags.JOINT_DOF_PROPERTIES)
        return added

    def grow(self) -> bool:
        """After a measurement: a new solver with twice each buffer that ran out in any of its steps. False when none
        ran out, or one that ran out is already MAX_BUFFER.
        """
        data = self.solver.mjw_data
        overflow = int(np.bitwise_or.reduce(self.overflow.numpy()))
        sizes = {"njmax": int(data.njmax), "nconmax": int(data.naconmax)}  # one world, so naconmax is nconmax
        ran_out = [name for name, bits in BUFFERS.items() if overflow & bits]
        if not ran_out or any(sizes[name] >= MAX_BUFFER for name in ran_out):
            return False
        for name in ran_out:
            sizes[name] *= 2
        self._new_solver(sizes)
        return True

    def _step(self):
        self.solver.step(self.s0, self.s1, self.control, None, STEP, observables=self.observables)
        if self.speed_limit is not None:  # Newton gives the state to MuJoCo again at each step, so this holds
            wp.launch(_clamp_speeds, self.model.joint_dof_count, (self.s1.joint_qd, self.speed_limit), device=DEVICE)
        wp.launch(_keep_overflow, 1, (self.solver.mjw_data.overflow, self.overflow), device=DEVICE)  # one world
        self.s0, self.s1 = self.s1, self.s0

    def reset(self, lift: float = 0.0):
        """The initial state, with every free joint lifted by lift (m)."""
        self.s0.assign(self.init)
        self.s1.assign(self.init)
        # MuJoCo Warp keeps some data from one step to the next, such as the accelerations that the next
        # step starts from. After a run that ended in NaN, that data is NaN too, and every later run would
        # end in NaN. The solver's reset clears that data. NONE: it leaves our states as they are.
        self.solver.reset(self.s0, flags=newton.StateFlags.NONE)
        self.overflow.zero_()
        if lift:
            q = self.s0.joint_q.numpy()
            for i in self.free:
                q[i + 2] += lift  # a free joint's coordinates start with x, y, z
            self.s0.joint_q.assign(q)
            newton.eval_fk(self.model, self.s0.joint_q, self.s0.joint_qd, self.s0)
        self.control.joint_f.zero_()
        zero = np.zeros((self.model.body_count, 6), np.float32)
        self.s0.body_f.assign(zero)
        self.s1.body_f.assign(zero)

    def _launch(self, count: int):
        """count steps as one CUDA graph, recorded the first time. count is even, so the graph ends with the two
        states in the order it started with, and every graph is recorded and launched with that order.
        """
        graph = self.graphs.get(count)
        if graph is None:  # capturing records the steps but does not run them
            with wp.ScopedCapture() as capture:
                for _ in range(count):
                    self._step()
            graph = self.graphs[count] = capture.graph
        wp.capture_launch(graph)
        self._steps += count

    def run(self, seconds: float):
        n = 2 * round(seconds / STEP / 2)
        for _ in range(n // self.chunk):
            self._launch(self.chunk)
            self._record()
        self.advance(n % self.chunk)

    # --- the frames of a replay

    def advance(self, count: int):
        """count steps (an even number) in CUDA graphs. A frame of the replay each time the operation's steps reach
        a multiple of self.chunk.

        Steps that do not fill a graph of self.chunk run in the graphs of SHORT_GRAPHS, the longest first.
        """
        if count % 2:
            raise ValueError(f"the steps run in pairs, so the two states keep their order; got {count}")
        while count:
            part = min(count, self.chunk - self._steps % self.chunk)  # up to the next frame
            count -= part
            for size in (self.chunk, *SHORT_GRAPHS):
                while part >= size:
                    self._launch(size)
                    part -= size
            if self._steps % self.chunk == 0:
                self._record()

    def begin(self):
        """An operation starts, after its reset: the first frame of its clip."""
        self._steps = 0
        self._record()

    def end(self):
        """An operation ends: its last frame, unless the last step gave it."""
        if self._recorded_at != self._steps:
            self._record()

    def _record(self):
        if self.recorder is None:
            return
        body_q = self.s0.body_q.numpy()  # x y z, then the quaternion as qx qy qz qw
        rows = [*self._recorded, *([self.box] if self.box is not None else [])]
        poses = np.full((len(rows), 7), np.nan)
        for row, i in enumerate(rows):
            if i is not None:
                poses[row] = body_q[i][[0, 1, 2, 6, 3, 4, 5]]
        forces = None  # the first frame comes before any step
        if self._steps:
            qfrc = self.observables.qfrc_actuator.numpy()
            forces = [np.nan if i is None else qfrc[i] for i in self._forces_at]
        self.recorder.frame(self._steps * STEP, poses, forces)
        self._recorded_at = self._steps

    def targets(self, values):
        """Position targets, by joint name. The other joints keep the model's own targets."""
        target = self.target0.copy()
        for name, value in values.items():
            target[self.q_at[name]] = value
        self.control.joint_target_q.assign(target)

    def speeds(self, values):
        """Velocity targets, by joint name. The other joints keep the model's own targets."""
        target = self.speed0.copy()
        for name, value in values.items():
            target[self.qd_at[name]] = value
        self.control.joint_target_qd.assign(target)


def _set_world(sim: _Sim, world: World | None) -> None:
    """A scenario's gravity and friction on the model, or its own again when world is None.

    MuJoCo gives a contact the larger friction of its two shapes. The floor has MIN_FRICTION already, and so does
    any other static shape here. Each shape of the robot gets min(its own, world.friction), at least MIN_FRICTION:
    a contact then gets the robot shape's.
    The solver keeps the model's values when grow() builds a new one.
    """
    if sim.world == world:
        return
    model = sim.model
    if sim.own_world is None:
        sim.own_world = (model.gravity.numpy()[0].copy(), model.shape_material_mu.numpy().copy())
    gravity, mu = sim.own_world
    if world is not None:
        gravity = np.asarray(world.gravity, float)
        static = model.shape_body.numpy() == -1  # the floor
        mu = mu.copy()
        mu[~static] = np.clip(mu[~static], MIN_FRICTION, max(world.friction, MIN_FRICTION))
        mu[static] = MIN_FRICTION
    model.set_gravity(tuple(float(g) for g in gravity))
    model.shape_material_mu.assign(np.asarray(mu, np.float32))
    sim.solver.notify_model_changed(newton.ModelFlags.MODEL_PROPERTIES)
    sim.solver.notify_model_changed(newton.ModelFlags.SHAPE_PROPERTIES)
    sim.graphs = {}  # graphs recorded before may hold the old values
    sim.world = world


def _drive(sim: _Sim, root: str, wheels, steer, seconds: float, lift: float, sample: float, ramp) -> BaseTrace:
    """Engine.drive on a model whose robot is free: the root body's pose, and the wheels' angles, every `sample`
    seconds. While a wheel's speed ramps, its target changes every RAMP_STEPS steps, to the ramp's at the end of
    them."""
    sim.reset(lift=lift)
    sim.targets(steer)
    ramp_end = ramp_seconds(wheels, ramp)
    sim.speeds(ramped(wheels, ramp, RAMP_STEPS * STEP))
    every = max(2, 2 * round(sample / STEP / 2))  # steps between two poses: an even number, as the graphs run
    total = 2 * round(seconds / STEP / 2)
    body = sim.bodies[root]
    coordinates = [sim.q_at[name] for name in wheels]
    times, positions, rotations, angles = [], [], [], []
    sim.begin()
    done = 0
    while done < total:
        count = min(every, total - done)
        if done * STEP < ramp_end:
            _advance_ramped(sim, wheels, ramp, done, count)
        else:
            sim.advance(count)
        done += count
        x, y, z, qx, qy, qz, qw = np.asarray(sim.s0.body_q.numpy()[body], float)
        times.append(done * STEP)
        positions.append(np.array((x, y, z)))
        # In double precision: the tilt is acos of a value close to 1, which single precision rounds.
        rotations.append(quat_to_matrix((qw, qx, qy, qz)))
        angles.append(np.asarray(sim.s0.joint_q.numpy()[coordinates], float))
    sim.end()
    wheel_angles = np.unwrap(np.array(angles, float).reshape(len(times), len(coordinates)), axis=0)
    return BaseTrace(np.array(times), np.array(positions), np.array(rotations), wheel_angles)


def _advance_ramped(sim: _Sim, wheels, ramp, done: int, count: int) -> None:
    """count steps from step `done` of a drive, with the wheels' ramped targets every RAMP_STEPS steps."""
    for start in range(done, done + count, RAMP_STEPS):
        if start:  # the first target was set before begin()
            sim.speeds(ramped(wheels, ramp, (start + RAMP_STEPS) * STEP))
        sim.advance(min(RAMP_STEPS, done + count - start))


def _hard_limits(stage: Usd.Stage) -> None:
    """LIMIT_SOLREF and LIMIT_SOLIMP on each revolute and prismatic joint, on the current edit target.

    A joint whose asset authors its own limit keeps what Newton makes of it: an mjc:solreflimit, a Newton
    limit stiffness, or a soft PhysX limit (a physxLimit stiffness above 0; Newton does not read it, so
    the joint keeps Newton's own soft limit). An authored mjc:solimplimit is kept too.
    """
    for prim in stage.Traverse():
        if prim.IsA(UsdPhysics.RevoluteJoint):
            axis = "angular"
        elif prim.IsA(UsdPhysics.PrismaticJoint):
            axis = "linear"
        else:
            continue
        physx = prim.GetAttribute(f"physxLimit:{axis}:stiffness")
        own = ("mjc:solreflimit", "newton:limitStiffness", f"newton:{axis}:limitStiffness")
        if any(_authored(prim, name) for name in own) or (physx and (physx.Get() or 0.0) > 0.0):
            continue
        prim.CreateAttribute("mjc:solreflimit", Sdf.ValueTypeNames.DoubleArray).Set(list(LIMIT_SOLREF))
        if not _authored(prim, "mjc:solimplimit"):
            prim.CreateAttribute("mjc:solimplimit", Sdf.ValueTypeNames.DoubleArray).Set(list(LIMIT_SOLIMP))


def _self_collisions(stage: Usd.Stage) -> None:
    """An articulation's physxArticulation:enabledSelfCollisions as newton:selfCollisionEnabled, on the current
    edit target. Newton reads only its own attribute (the PhysX one only with its PhysX schema resolver), so
    the links of an arm that turns them off would collide with each other in Newton alone. An authored
    newton:selfCollisionEnabled is kept."""
    for prim in stage.Traverse():
        if _authored(prim, "physxArticulation:enabledSelfCollisions") and not _authored(
            prim, "newton:selfCollisionEnabled"
        ):
            value = bool(prim.GetAttribute("physxArticulation:enabledSelfCollisions").Get())
            prim.CreateAttribute("newton:selfCollisionEnabled", Sdf.ValueTypeNames.Bool).Set(value)


def _armatures(stage: Usd.Stage) -> None:
    """Each joint's armature, the inertia of the rotor that turns with it, as newton:armature, on the current edit
    target. Newton reads only its own attribute, in the same units (kg m2, or kg). An authored newton:armature is
    kept. MuJoCo's comes next, because MuJoCo solves the model, and then PhysX's, per axis before per joint."""
    for prim in stage.Traverse():
        if not prim.IsA(UsdPhysics.Joint) or _authored(prim, "newton:armature"):
            continue
        axis = "linear" if prim.IsA(UsdPhysics.PrismaticJoint) else "angular"
        for name in ("mjc:armature", f"physxJointAxis:{axis}:armature", "physxJoint:armature"):
            if _authored(prim, name):
                value = float(prim.GetAttribute(name).Get())
                prim.CreateAttribute("newton:armature", Sdf.ValueTypeNames.Float).Set(value)
                break


def _speed_limits(asset: Asset, qd_at: dict[str, int], dofs: int) -> wp.array | None:
    """Each degree of freedom's speed limit (rad/s or m/s; inf for none), or None when no joint has one."""
    limits = np.full(dofs, np.inf, np.float32)
    for joint in asset.joints:
        if joint.name in qd_at and math.isfinite(joint.max_speed) and joint.max_speed > 0:
            limits[qd_at[joint.name]] = joint.max_speed
    return wp.array(limits, dtype=wp.float32, device=DEVICE) if np.isfinite(limits).any() else None


def _authored(prim: Usd.Prim, name: str) -> bool:
    attribute = prim.GetAttribute(name)
    return bool(attribute) and attribute.HasAuthoredValue()


def _first_index(labels, starts, total) -> dict[str, int]:
    """Each joint's first index in a joint array of total entries (joint_q or joint_qd).

    A fixed joint has no entry: its start is the next joint's start, or total for the last joint.
    Such joints are left out, so that no one reads another joint's value under their label.
    """
    ends = [*starts[1:], total][: len(labels)]  # starts can hold one entry more than there are joints
    return {label: start for label, start, end in zip(labels, starts, ends, strict=False) if end > start}


def _add_box(builder, box) -> int:
    """The grip box: a free 1 kg body. A trial sets its mass and cancels its weight."""
    from proofmass_check.rules import GRIP_FRICTION

    q = wp.quat_from_matrix(wp.mat33(*np.asarray(box.rotation).ravel().tolist()))
    sx, sy, sz = box.size
    inertia = np.diag([sy * sy + sz * sz, sx * sx + sz * sz, sx * sx + sy * sy]) / 12  # of a 1 kg box
    body = builder.add_body(
        xform=wp.transform(tuple(box.centre), q), mass=1.0, inertia=wp.mat33(*inertia.ravel()), label="grip_box"
    )
    # The builder takes a contact's stiffness ke and damping kd. Newton's MuJoCo solver turns them into the
    # solref (2 / kd, kd / (2 sqrt(ke))), which these give back as BOX_SOLREF.
    timeconst, ratio = BOX_SOLREF
    config = newton.ModelBuilder.ShapeConfig(
        density=0.0, mu=GRIP_FRICTION, ke=1.0 / (timeconst * ratio) ** 2, kd=2.0 / timeconst
    )
    builder.add_shape_box(
        body, hx=sx / 2, hy=sy / 2, hz=sz / 2, cfg=config, custom_attributes={"mujoco:geom_priority": BOX_PRIORITY}
    )
    return body


class NewtonGrip:
    """GRIP and SHAKE on a model with the grip box."""

    def __init__(self, engine: NewtonEngine, setup: GripSetup):
        self.setup = setup
        self.sim = sim = _Sim(
            engine.asset, engine.floor, box=setup.box, hold_base=engine.hold_base, recorder=engine.recorder
        )
        self.hand = sim.bodies[setup.site.body]
        driven = {**setup.hold, **setup.close}
        self.goal = {n: v for n, v in driven.items() if n in sim.q_at}
        self.inertia = sim.model.body_inertia.numpy()[sim.box].copy()  # of the 1 kg box

    def _in_hand(self):
        """The box's position in the hand's frame, and the hand's rotation."""
        body_q = self.sim.s0.body_q.numpy()
        x, y, z, w = body_q[self.hand][3:]
        r = quat_to_matrix((w, x, y, z))
        return r.T @ (body_q[self.sim.box][:3] - body_q[self.hand][:3]), r

    def _set_mass(self, mass: float):
        m, box = self.sim.model, self.sim.box
        for array, value in (
            (m.body_mass, mass),
            (m.body_inv_mass, 1.0 / mass),
            (m.body_inertia, self.inertia * mass),
            (m.body_inv_inertia, np.linalg.inv(self.inertia) / mass),
        ):
            a = array.numpy()
            a[box] = value
            array.assign(a)
        self.sim.solver.notify_model_changed(newton.ModelFlags.BODY_INERTIAL_PROPERTIES)

    def _force(self, force):
        self.sim.s0.body_f.assign(force)
        self.sim.s1.body_f.assign(force)

    @_repeated_while_a_buffer_runs_out
    def trial(self, mass: float, direction, shake: bool) -> GripOutcome:
        sim, setup = self.sim, self.setup
        self._set_mass(mass)
        sim.reset()
        sim.targets(self.goal)
        force = np.zeros((sim.model.body_count, 6), np.float32)
        force[sim.box, 2] = mass * GRAVITY  # cancels the box's weight
        self._force(force)
        sim.begin()
        sim.run(setup.close_seconds)
        q = sim.s0.joint_q.numpy()
        closed = {n: float(q[sim.q_at[n]]) for n in setup.close if n in sim.q_at}
        start = self._in_hand()[0]
        pull = mass * GRAVITY * np.asarray(direction)
        if not shake:
            force[sim.box, :3] += pull
            self._force(force)
            sim.run(setup.pull_seconds)
        else:
            # The force changes every 4 steps. An even count keeps the CUDA graphs' state order. The graphs read
            # the force from the arrays that _force fills.
            for k in range(0, round(setup.pull_seconds / STEP), 4):
                shaken = force.copy()
                shaken[sim.box, :3] += pull * (1 + math.sin(2 * math.pi * setup.shake_hz * k * STEP))
                self._force(shaken)
                sim.advance(4)
        sim.end()
        position, rotation = self._in_hand()
        return GripOutcome(
            motion=rotation @ (position - start), closed=closed, finite=bool(np.all(np.isfinite(position)))
        )
