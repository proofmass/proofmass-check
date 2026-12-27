// SPDX-FileCopyrightText: 2026 Paweł Kikta
// SPDX-License-Identifier: Apache-2.0
'use strict';
/* The Lab: what the physics quantities of an asset mean, one entry each, with a drawing whose values the reader
   changes (docs/gui.md, section 6.12). An entry says what the unit means, gives an example to work out by hand,
   where the USD file holds the value, what goes wrong, and which checks read it. A "?" in the inspector opens the
   entry of the value beside it.
   The drawings calculate a textbook case: one arm, one load, no friction. They are not an engine, and they do not
   read an asset.
   h(), fill(), number(), crumbs(), main and state are app.js's. */

// The numbers of docs/spec.md that the entries quote. tests/test_gui_static.py compares them with rules.py.
const LAB_RULES = {GRAVITY: 9.81, SETTLE_S: 1.5, ANGULAR_TOL_DEG: 0.5, LINEAR_TOL: 0.002, SAG_MAX: 20, INERTIA_MIN_RATIO: 0.01,
  INERTIA_MAX_RATIO: 100};
const SAG_DEG = LAB_RULES.SAG_MAX * LAB_RULES.ANGULAR_TOL_DEG;  // the most that HOLD and TRACK let a revolute joint sag
const DEG = 180 / Math.PI;  // degrees in one radian

function svg(tag, attrs, ...children) {
  // As h(), for the elements of a drawing: a browser draws them only with SVG's own namespace.
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attrs || {})) el.setAttribute(name, String(value));
  el.append(...children.flat(Infinity).map(c => (c instanceof Node ? c : String(c))));
  return el;
}

const code = text => h('code', {}, text);
const entryLink = (id, text) => h('a', {href: `#/lab/${id}`}, text);
const fixed = (value, digits) => Number(value.toFixed(digits)).toLocaleString('en-US', {maximumFractionDigits: digits});

// Parts of the drawings. Angles are in radians, counted from the right, and positive is up, as on paper.
const along = (x, y, length, angle) => [x + length * Math.cos(angle), y - length * Math.sin(angle)];
const line = (a, b, kind) => svg('line', {x1: a[0], y1: a[1], x2: b[0], y2: b[1], class: kind});
const dot = (at, radius, kind) => svg('circle', {cx: at[0], cy: at[1], r: radius, class: kind});
const words = (x, y, text, anchor = 'start') => svg('text', {x, y, 'text-anchor': anchor}, text);
function arc(x, y, radius, from, to, kind) {
  const points = Array.from({length: 61}, (_, i) => along(x, y, radius, from + (to - from) * i / 60).map(v => v.toFixed(2)).join(','));
  return svg('polyline', {points: points.join(' '), class: kind});
}
// An arrow straight down from a point.
const weightArrow = (at, length) => [line(at, [at[0], at[1] + length], 'hot'),
  svg('polygon', {points: `${at[0] - 6},${at[1] + length} ${at[0] + 6},${at[1] + length} ${at[0]},${at[1] + length + 10}`, class: 'hot-fill'})];

const MASS = {name: 'mass', label: 'Load', unit: 'kg', min: 0.1, max: 5, step: 0.1, value: 2};
const LENGTH = {name: 'length', label: 'Distance from the axis', unit: 'm', min: 0.1, max: 1, step: 0.05, value: 0.5};

/* An entry: title, unit, brief (one sentence, also the tooltip of a "?"), where (where the reader meets it),
   checks (the checks that read it), sections() and figure.
   A figure: sliders (log: a slider whose steps multiply), compute(values) with the physics in SI units, and what
   the page shows of its result: draw() the parts of the drawing, say() one sentence, facts() pairs. */
const LAB = [
  {
    id: 'radian', title: 'Radian', unit: 'rad',
    brief: 'An angle, counted as the length of its arc over the radius. 1 rad is 57.3 deg, and a full turn is 2π rad.',
    where: 'the limits, targets and speeds of a revolute joint',
    checks: ['HOLD', 'TRACK', 'LIMIT'],
    sections: () => [
      ['What the unit says', [
        'Lay the radius of a circle along its rim. The angle of that piece of rim is 1 rad.',
        'A length over a length has no unit of its own. So "rad" only says how the angle is counted.',
        ['Radians are the unit to calculate with: the tip of an arm travels ', code('angle × length'), ', when the angle is in rad.']]],
      ['By hand', [
        '0.5 deg is 0.5 / 57.3 = 0.0087 rad. The tip of a 0.5 m arm then moves 0.0087 × 0.5 = 0.0044 m, or 4.4 mm.']],
      ['In the USD file', [
        ['USD writes the angles of a joint in degrees: ', code('physics:lowerLimit'), ', ', code('physics:upperLimit'), ' and ',
          code('drive:angular:physics:targetPosition'), '. Speeds are in deg/s.'],
        ['The gains of a drive then count per degree too. See ', entryLink('stiffness', 'Stiffness'), '.'],
        'A URDF writes the same values in radians.']],
      ['What goes wrong', [
        'A limit copied from a URDF without a conversion. 1.57 rad is a quarter turn, but 1.57 deg is hardly a move.',
        'A gain copied without a conversion. The drive is then 57 times too stiff, or 57 times too soft.']],
      ['In proofmass-check', [
        'It reads degrees, calculates in radians, and shows degrees.',
        `A revolute joint is at its target within ${LAB_RULES.ANGULAR_TOL_DEG} deg.`]],
    ],
    figure: {
      sliders: [{name: 'angle', label: 'Angle', unit: 'deg', min: 0, max: 360, step: 1, value: 57}, {...LENGTH, label: 'Length of the arm'}],
      compute: v => ({rad: v.angle / DEG, travel: v.angle / DEG * v.length}),
      draw(v, r) {
        const [x, y, radius] = [240, 155, 105];
        return [dot([x, y], radius, 'thin'),
          [1, 2, 3, 4, 5, 6].map(n => [line(along(x, y, radius - 6, n), along(x, y, radius + 6, n), 'line'),
            words(...along(x, y + 4, radius + 26, n), `${n} rad`, 'middle')]),
          line([x, y], [x + radius, y], 'target'), arc(x, y, radius, 0, r.rad, 'hot'),
          line([x, y], along(x, y, radius, r.rad), 'arm'), dot([x, y], 7, 'axis')];
      },
      say: (v, r) => `The orange arc is ${fixed(r.rad, 2)} times as long as the radius, so the angle is ${fixed(r.rad, 2)} rad.`,
      facts: (v, r) => [['In degrees', `${v.angle} deg`], ['In radians', `${fixed(r.rad, 3)} rad`], ['The tip travels', `${fixed(r.travel, 3)} m`]],
    },
  },
  {
    id: 'torque', title: 'Torque', unit: 'N m',
    brief: 'How hard something turns a joint: a force times its distance from the axis.',
    where: 'the max force of a drive, and the gravity load on a joint',
    checks: ['TORQUE', 'PASSIVE'],
    sections: () => [
      ['What the unit says', [
        '1 N m is a force of 1 N that pulls at 1 m from the axis. 1 N is about the weight of 100 g.',
        'The distance is the shortest one from the axis to the line of the force. So an arm stretched out needs the most torque '
          + 'to hold its load, and an arm that points straight up or down needs none.',
        'A joule is also a newton times a metre, but it is energy. For a torque, write N m.']],
      ['By hand', [
        '2 kg weighs 2 × 9.81 = 19.6 N. At the end of a 0.5 m arm, stretched out, it asks 19.6 × 0.5 = 9.8 N m of the joint. '
          + 'At half the distance it asks half.']],
      ['In the USD file', [
        [code('drive:angular:physics:maxForce'), ' is the most torque that the drive gives, in N m. The name says "force" because the '
          + 'same attribute of a sliding joint, ', code('drive:linear:physics:maxForce'), ', is a force in N.'],
        'There is no angle in this unit, so there is nothing to convert between degrees and radians.']],
      ['What goes wrong', [
        'A data sheet in kg cm, as for small servos. 1 kg cm is 0.098 N m, so a servo of 30 kg cm gives 2.9 N m, not 30.',
        'A max force below what gravity asks. The arm falls, however stiff its drive is.',
        'A max force far above that of the real motor. The checks pass, and the model is stronger than the robot.']],
      ['In proofmass-check', [
        'TORQUE looks for the pose in which gravity asks the most of each drive, and compares it with the max force.',
        'The inspector shows the largest gravity load of each joint next to the max force of its drive.']],
    ],
    figure: {
      sliders: [MASS, LENGTH, {name: 'raised', label: 'Arm raised by', unit: 'deg', min: 0, max: 90, step: 1, value: 0}],
      compute(v) {
        const force = v.mass * LAB_RULES.GRAVITY, lever = v.length * Math.cos(v.raised / DEG);
        return {force, lever, torque: force * lever};
      },
      draw(v, r) {
        const at = [70, 235], tip = along(...at, 70 + 130 * v.length, v.raised / DEG);
        return [line([at[0], at[1] + 22], [tip[0], at[1] + 22], 'hot'), words(at[0], at[1] + 46, `lever ${fixed(r.lever, 2)} m`),
          line([tip[0], tip[1]], [tip[0], at[1] + 28], 'target'),
          line(at, tip, 'arm'), dot(at, 9, 'axis'), dot(tip, 8 + 2.4 * v.mass, 'load'), weightArrow(tip, 20 + 5 * v.mass),
          words(tip[0] + 24, tip[1] + 6, `${fixed(r.force, 1)} N`)];
      },
      say: (v, r) => `The load pulls with ${fixed(r.force, 1)} N at ${fixed(r.lever, 2)} m from the axis: the joint must hold ${fixed(r.torque, 2)} N m.`,
      facts: (v, r) => [['Weight', `${fixed(r.force, 1)} N`], ['Lever', `${fixed(r.lever, 3)} m`], ['Torque', `${fixed(r.torque, 2)} N m`]],
    },
  },
  {
    id: 'inertia', title: 'Inertia', unit: 'kg m²',
    brief: 'How much a body resists a change of its turning: its mass, counted with the square of its distance from the axis.',
    where: 'the inertia of a body',
    checks: ['INERTIA', 'TORQUE'],
    sections: () => [
      ['What the unit says', [
        [code('torque = inertia × angular acceleration'), '. On 1 kg m², a torque of 1 N m adds 1 rad/s of speed in each second.'],
        'The distance counts twice, which is the square in m². The same mass at twice the distance has four times the inertia.',
        'Mass says how hard a body is to push. Inertia says how hard it is to turn, and that depends on the axis.']],
      ['By hand', [
        '2 kg at 0.5 m from the axis: 2 × 0.5² = 0.5 kg m². A torque of 5 N m turns it with 5 / 0.5 = 10 rad/s².']],
      ['In the USD file', [
        [code('physics:diagonalInertia'), ' holds three numbers: the inertia about each principal axis of the body, through its centre '
          + 'of mass. ', code('physics:principalAxes'), ' says how those axes are turned.'],
        'About a joint further away the inertia is larger, by the mass times the distance squared. The engine adds that itself, so do '
          + 'not put it in the file.',
        'Without this attribute, or with 0, 0, 0, the engine computes the inertia from the colliders.']],
      ['What goes wrong', [
        'A CAD tool that gives kg mm² or g cm². 1 kg m² is 1,000,000 kg mm², or 10,000,000 g cm².',
        'A placeholder. 0.001 kg m² fits a part of 1 kg whose mass sits about 3 cm from its centre. On a caster of 5 g it is as if '
          + 'the mass sat 45 cm away.']],
      ['In proofmass-check', [
        'INERTIA compares the inertia of each body with that of its mass spread over the surface of its colliders. It fails below '
          + `${LAB_RULES.INERTIA_MIN_RATIO} times and above ${LAB_RULES.INERTIA_MAX_RATIO} times that value.`,
        'TORQUE reports how fast each drive can speed up its joint at full force. Compare that with the data of the maker.']],
    ],
    figure: {
      sliders: [MASS, LENGTH, {name: 'torque', label: 'Torque', unit: 'N m', min: 0.5, max: 20, step: 0.5, value: 1}],
      compute(v) {
        const inertia = v.mass * v.length ** 2, acceleration = v.torque / inertia;
        return {inertia, acceleration, quarter: Math.sqrt(Math.PI / acceleration)};  // s, from rest to 90 deg
      },
      draw(v, r) {
        const at = [130, 255], reach = 40 + 180 * v.length;
        const marks = Array.from({length: Math.floor(r.quarter * 10 + 1e-9) + 1}, (_, i) => r.acceleration * (i / 10) ** 2 / 2);
        return [arc(...at, reach, 0, Math.PI / 2, 'target'), marks.map(a => dot(along(...at, reach, a), 4, 'hot-fill')),
          line(at, [at[0] + reach, at[1]], 'arm'), dot(at, 9, 'axis'), dot([at[0] + reach, at[1]], 8 + 2.4 * v.mass, 'load'),
          words(at[0], at[1] + 32, 'seen from above: one dot each 0.1 s')];
      },
      say: (v, r) => `With ${v.torque} N m, a quarter turn from rest takes ${fixed(r.quarter, 2)} s.`,
      facts: (v, r) => [['Inertia', `${fixed(r.inertia, 3)} kg m²`], ['Acceleration', `${fixed(r.acceleration, 1)} rad/s²`],
        ['Quarter turn', `${fixed(r.quarter, 2)} s`]],
    },
  },
  {
    id: 'stiffness', title: 'Stiffness', unit: 'N m/rad',
    brief: 'How much torque a drive gives for each radian between the joint and its target. A sliding joint has N/m.',
    where: 'the drive of a joint, as k',
    checks: ['HOLD', 'TRACK'],
    sections: () => [
      ['What the unit says', [
        'Read N m/rad as "newton metres for each radian of error". A drive with 100 N m/rad gives 1.7 N m when the joint is 1 deg '
          + 'from its target, and 17 N m at 10 deg.',
        ['It acts as a spring between the joint and its target: ', code('torque = stiffness × error'), '. The max force is the most it gives.'],
        'So a joint that carries a load does not stand exactly on its target. It stops where the spring balances the load.']],
      ['By hand', [
        [code('error = load / stiffness'), '. A load of 9.8 N m on 100 N m/rad gives 9.8 / 100 = 0.098 rad, or 5.6 deg.'],
        `To stay within ${LAB_RULES.ANGULAR_TOL_DEG} deg, the same load needs about 1,100 N m/rad.`]],
      ['In the USD file', [
        [code('drive:angular:physics:stiffness'), ' counts per degree, in N m/deg. Divide N m/rad by 57.3: 100 N m/rad is 1.75 N m/deg.'],
        'The joints table of the inspector shows N m/rad. The USD prims below it show the number as the file writes it.',
        ['These units are for a drive of type ', code('force'), '. With type ', code('acceleration'), ' the spring gives an acceleration, '
          + 'which the engine multiplies by the inertia, so the same number means something else.']]],
      ['What goes wrong', [
        'A value per radian written in the attribute that counts per degree. The drive is 57 times too stiff.',
        `Too soft: the arm sags far under its own weight. HOLD and TRACK fail it when the sag is more than ${SAG_DEG} deg.`,
        'A small sag is no fault: the servo of a small arm is soft too. But a stiffness in a wrong unit can sag just like it.',
        'Too stiff: the checks pass, but the model hides the sag of the real arm. No check knows the real stiffness. Compare it with '
          + 'the data of the maker, or with a measurement.']],
      ['In proofmass-check', [
        'A joint whose drive has stiffness is a position drive. HOLD, TRACK and LIMIT test it.',
        `HOLD and TRACK pass it within ${LAB_RULES.ANGULAR_TOL_DEG} deg of its target, or ${LAB_RULES.LINEAR_TOL * 1000} mm for a sliding joint.`,
        `They also pass it where its spring balances gravity, up to ${SAG_DEG} deg or ${LAB_RULES.SAG_MAX * LAB_RULES.LINEAR_TOL * 1000} mm from the target. `
          + 'A note in the results then gives the sag and the stiffness of the joint.']],
    ],
    figure: {
      sliders: [{name: 'stiffness', label: 'Stiffness', unit: 'N m/rad', min: 5, max: 2000, log: true, value: 100}, MASS, LENGTH],
      compute(v) {
        // The arm rests where stiffness × sag = weight × length × cos(sag). The left side grows and the right one
        // falls, so halving the range finds the one angle where they meet.
        const most = v.mass * LAB_RULES.GRAVITY * v.length;
        let low = 0, high = Math.PI / 2;
        for (let i = 0; i < 60; i += 1) {
          const middle = (low + high) / 2;
          if (v.stiffness * middle < most * Math.cos(middle)) low = middle; else high = middle;
        }
        return {sag: low, torque: v.stiffness * low, perDegree: v.stiffness / DEG, holds: low * DEG <= SAG_DEG};
      },
      draw(v, r) {
        const at = [70, 50], reach = 80 + 130 * v.length, tip = along(...at, reach, -r.sag);
        return [line(at, [at[0] + reach + 40, at[1]], 'target'), words(at[0] + reach + 48, at[1] + 5, 'target'),
          arc(...at, reach * 0.6, 0, -r.sag, 'hot'), line(at, tip, 'arm'), dot(at, 9, 'axis'), dot(tip, 8 + 2.4 * v.mass, 'load')];
      },
      say: (v, r) => `The arm rests ${fixed(r.sag * DEG, 2)} deg below its target: ${fixed(r.torque, 2)} N m / ${number(v.stiffness)} N m/rad = ${fixed(r.sag, 4)} rad.`,
      facts: (v, r) => [['In the USD file', `${number(r.perDegree)} N m/deg`], ['Torque at rest', `${fixed(r.torque, 2)} N m`],
        ['Below the target', `${fixed(r.sag * DEG, 2)} deg`],
        ['HOLD', !r.holds ? `sags more than ${SAG_DEG} deg` : r.sag * DEG <= LAB_RULES.ANGULAR_TOL_DEG ? `within ${LAB_RULES.ANGULAR_TOL_DEG} deg`
          : `sags, but at most ${SAG_DEG} deg`, r.holds]],
    },
  },
  {
    id: 'damping', title: 'Damping', unit: 'N m s/rad',
    brief: 'How much torque a drive takes away for each rad/s of speed. It stops the swinging. A sliding joint has N s/m.',
    where: 'the drive of a joint, as d',
    checks: ['TRACK', 'SPEED'],
    sections: () => [
      ['What the unit says', [
        'Read N m s/rad as "newton metres for each rad/s of speed". At 2 rad/s, a damping of 10 N m s/rad brakes with 20 N m.',
        ['The whole drive is a spring and a brake: ', code('torque = stiffness × error + damping × (target speed − speed)'), '.'],
        'The brake acts only while the joint moves. So damping does not hold a load, and does not change where the joint comes to rest.']],
      ['By hand', [
        ['The least damping with which the joint does not swing past its target is ', code('2 × √(stiffness × inertia)'),
          '. With 100 N m/rad and 0.25 kg m² that is 2 × √25 = 10 N m s/rad.']]],
      ['In the USD file', [
        [code('drive:angular:physics:damping'), ' counts per degree, in N m s/deg. Divide N m s/rad by 57.3, as for ',
          entryLink('stiffness', 'Stiffness'), '.'],
        'A drive with damping and no stiffness holds a speed, not a position, as the motor of a wheel does. proofmass-check calls it '
          + 'a velocity drive.']],
      ['What goes wrong', [
        'Too little: the joint swings about its target, and can still swing when TRACK reads its position.',
        'Too much: the joint creeps, and is still on its way when TRACK reads its position.',
        ['A value tuned without the load. More ', entryLink('inertia', 'inertia'), ' needs more damping.']]],
      ['In proofmass-check', [
        `TRACK gives a move ${LAB_RULES.SETTLE_S} s, and the time that the speed limit of the joint needs. Then it reads the position.`,
        'SPEED runs the drives at the time step of Isaac Sim, 1/60 s, and measures how fast the joints get.']],
    ],
    figure: {
      sliders: [{name: 'damping', label: 'Damping', unit: 'N m s/rad', min: 0, max: 40, step: 0.5, value: 3},
        {name: 'stiffness', label: 'Stiffness', unit: 'N m/rad', min: 20, max: 500, log: true, value: 100},
        {name: 'inertia', label: 'Inertia', unit: 'kg m²', min: 0.05, max: 2, step: 0.05, value: 0.25}],
      target: 30,  // deg
      seconds: 3,
      // Where the joint is t seconds after its target jumps from 0 to 1: the exact answer for a spring, a brake and an inertia.
      at(v, t) {
        const speed = Math.sqrt(v.stiffness / v.inertia), ratio = v.damping / (2 * Math.sqrt(v.stiffness * v.inertia));
        if (Math.abs(ratio - 1) < 1e-4) return 1 - Math.exp(-speed * t) * (1 + speed * t);
        if (ratio < 1) {
          const root = Math.sqrt(1 - ratio ** 2);
          return 1 - Math.exp(-ratio * speed * t) * (Math.cos(speed * root * t) + ratio / root * Math.sin(speed * root * t));
        }
        const root = Math.sqrt(ratio ** 2 - 1), slow = speed * (ratio - root), fast = speed * (ratio + root);
        return 1 - (fast * Math.exp(-slow * t) - slow * Math.exp(-fast * t)) / (fast - slow);
      },
      compute(v) {
        const least = 2 * Math.sqrt(v.stiffness * v.inertia), ratio = v.damping / least;
        const read = this.target * this.at(v, LAB_RULES.SETTLE_S);
        return {least, past: ratio < 1 ? Math.exp(-Math.PI * ratio / Math.sqrt(1 - ratio ** 2)) : 0, read,
          tracks: Math.abs(read - this.target) <= LAB_RULES.ANGULAR_TOL_DEG};
      },
      draw(v) {
        const x = t => 50 + 400 * t / this.seconds, y = share => 250 - 105 * share;
        const points = Array.from({length: 1001}, (_, i) => this.seconds * i / 1000).map(t => `${x(t).toFixed(1)},${y(this.at(v, t)).toFixed(1)}`);
        return [line([50, 250], [450, 250], 'line'), line([50, 30], [50, 250], 'line'),
          [0, 1, 2, 3].map(t => words(x(t), 270, `${t} s`, 'middle')), words(42, 254, '0', 'end'), words(42, y(1) + 4, `${this.target}°`, 'end'),
          line([50, y(1)], [450, y(1)], 'target'), line([x(LAB_RULES.SETTLE_S), 30], [x(LAB_RULES.SETTLE_S), 250], 'target'),
          words(x(LAB_RULES.SETTLE_S) + 8, 42, 'TRACK reads here'), svg('polyline', {points: points.join(' '), class: 'hot'})];
      },
      say(v, r) {
        const swing = r.past >= 0.005 ? `swings ${fixed(100 * r.past, 0)} % past its target` : 'does not swing past its target';
        return `The target jumps from 0 to ${this.target} deg. The joint ${swing}, and after ${LAB_RULES.SETTLE_S} s it is at ${fixed(r.read, 1)} deg.`;
      },
      facts: (v, r) => [['In the USD file', `${number(v.damping / DEG)} N m s/deg`], ['Least without a swing', `${fixed(r.least, 1)} N m s/rad`],
        [`After ${LAB_RULES.SETTLE_S} s`, `${fixed(r.read, 1)} deg`],
        ['TRACK', r.tracks ? `within ${LAB_RULES.ANGULAR_TOL_DEG} deg` : `more than ${LAB_RULES.ANGULAR_TOL_DEG} deg off`, r.tracks]],
    },
  },
];

const labEntry = id => LAB.find(e => e.id === id);

// The "?" beside a value. It opens the entry in a new tab, because the inspector reads the asset again when the user
// comes back to it. Its tooltip gives the short answer. letter: the letter the page writes for the value, such as k.
function labMark(id, letter = '') {
  const e = labEntry(id);
  return h('a', {class: 'why', href: `#/lab/${id}`, target: '_blank', rel: 'noopener', title: `${e.title}, ${e.unit}. ${e.brief}`,
    'aria-label': `What ${letter ? `${letter}, ` : ''}${e.title.toLowerCase()} means, in a new tab`}, `${letter}?`);
}

// The entry of an authored attribute, or null. type: the type of its prim, because the limits of a sliding joint are lengths.
function labOfAttribute(name, type) {
  if (/^drive:\w+:physics:stiffness$/.test(name)) return 'stiffness';
  if (/^drive:\w+:physics:damping$/.test(name)) return 'damping';
  if (/^drive:\w+:physics:maxForce$/.test(name)) return 'torque';
  if (name === 'physics:diagonalInertia') return 'inertia';
  if (/^drive:(angular|rot[XYZ]):physics:target(Position|Velocity)$/.test(name)) return 'radian';
  if (type === 'PhysicsRevoluteJoint' && /^physics:(lower|upper)Limit$/.test(name)) return 'radian';
  return null;
}

function labFigure(entry) {
  const figure = entry.figure;
  const values = Object.fromEntries(figure.sliders.map(s => [s.name, s.value]));
  const drawing = svg('svg', {viewBox: '0 0 480 300', role: 'img'});
  const said = h('p', {role: 'status'});
  const facts = h('dl', {class: 'facts'});
  const draw = () => {
    const found = figure.compute(values);
    drawing.replaceChildren(...figure.draw(values, found).flat(Infinity));
    said.textContent = figure.say(values, found);
    drawing.setAttribute('aria-label', said.textContent);
    fill(facts, figure.facts(values, found).map(([name, text, good]) => [h('dt', {}, name),
      h('dd', {class: good === undefined ? null : good ? 'pass-text' : 'fail-text'}, good === undefined ? text : `${good ? '✓' : '✕'} ${text}`)]));
  };
  const controls = figure.sliders.map(s => {
    // A log slider goes from 0 to 100, and each step multiplies the value by the same factor.
    const toValue = at => (s.log ? Number((s.min * (s.max / s.min) ** (at / 100)).toPrecision(2)) : at);
    const start = s.log ? 100 * Math.log(s.value / s.min) / Math.log(s.max / s.min) : s.value;
    const text = () => `${number(values[s.name]) || 0} ${s.unit}`;
    const shown = h('output', {class: 'mono'}, text());
    const input = h('input', {type: 'range', min: s.log ? 0 : s.min, max: s.log ? 100 : s.max, step: s.log ? 1 : s.step, value: start,
      'aria-label': s.label, 'aria-valuetext': text(), oninput: event => {
        values[s.name] = toValue(Number(event.target.value));
        shown.textContent = text();
        input.setAttribute('aria-valuetext', text());
        draw();
      }});
    return [h('span', {}, s.label), input, shown];
  });
  draw();
  return h('div', {class: 'lab-figure'}, drawing, h('div', {class: 'lab-sliders'}, controls), said, facts);
}

// The list of the entries, or one of them.
function labView(id) {
  const at = LAB.findIndex(e => e.id === id);
  if (at < 0) {
    crumbs(['Lab', null]);
    fill(main, h('h1', {}, 'Lab'),
      h('p', {class: 'sub'}, 'What the physics values of an asset mean, with their units. New to this? Start at the top: each entry uses the '
        + 'ones before it. A "?" in the inspector opens the entry of the value beside it.'),
      h('div', {class: 'scroll'}, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Entry'), h('th', {}, 'Unit'), h('th', {}, 'In short'),
        h('th', {class: 'lab-where'}, 'Where you meet it'))),
        h('tbody', {}, LAB.map(e => h('tr', {}, h('td', {}, entryLink(e.id, e.title)), h('td', {class: 'mono lab-unit'}, e.unit),
          h('td', {}, e.brief), h('td', {class: 'muted lab-where'}, e.where)))))));
    return;
  }
  const entry = LAB[at];
  crumbs(['Lab', '#/lab'], [entry.title, null]);
  const beside = [[at - 1, 'Before'], [at + 1, 'Next']].filter(([i]) => LAB[i]);
  fill(main, h('h1', {}, entry.title, h('span', {class: 'lab-unit muted'}, entry.unit)),
    h('div', {class: 'lab-entry'},
      h('p', {class: 'lab-brief'}, entry.brief),
      labFigure(entry),
      h('div', {class: 'lab-text'},
        entry.sections().map(([title, parts]) => [h('h2', {}, title), parts.map(part => h('p', {}, part))]),
        h('dl', {class: 'facts'}, entry.checks.map(c => [h('dt', {class: 'mono'}, c), h('dd', {}, state.checks[c] || '')])),
        h('p', {class: 'sub'}, 'The drawing calculates one arm with one load and no friction. It is not an engine.'))),
    h('p', {class: 'toolbar'}, beside.map(([i, text]) => h('a', {class: 'button', href: `#/lab/${LAB[i].id}`}, `${text}: ${LAB[i].title}`))));
}
