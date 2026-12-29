// SPDX-FileCopyrightText: 2026 Paweł Kikta
// SPDX-License-Identifier: Apache-2.0
'use strict';
/* The Lab: what the physics quantities of an asset mean, one entry each, with a drawing whose values the reader
   changes (docs/gui.md, section 6.12). An entry starts with a picture from daily life. Then it says what the unit
   means, gives an example to work out by hand, where the USD file holds the value, what goes wrong, and which checks
   read it. A page of words explains the names that have no number, such as collider or servo. A "?" in the inspector
   opens the entry, or the word, of what is beside it.
   The drawings calculate a textbook case, such as one arm with one load. They are not an engine, and they do not read
   an asset.
   h(), fill(), number(), crumbs(), main and state are app.js's. */

// The numbers of docs/spec.md that the entries quote. tests/test_gui_static.py compares them with rules.py.
const LAB_RULES = {GRAVITY: 9.81, SETTLE_S: 1.5, ANGULAR_TOL_DEG: 0.5, LINEAR_TOL: 0.002, SAG_MAX: 20, INERTIA_MIN_RATIO: 0.01,
  INERTIA_MAX_RATIO: 100, INERTIA_SUM_MIN: 0.99, MASS_TOL: 0.01, ONE_DENSITY_SHARE: 0.8, ONE_DENSITY_MIN_PARTS: 3, STAND_TILT_DEG: 2, SPEED_TOL: 0.05,
  DEFAULT_FRICTION: 0.5, SLOPE_FRICTION: 0.5, GRIP_FRICTION: 2};
// How often each engine calculates the world in one second. The same test compares them with the engines' own steps.
const LAB_STEPS = {physx: 240, newton: 2000, isaacsim: 60};
const HULL_CORNERS = 64;  // the most that PhysX keeps of a convex hull, and what Newton keeps unless the file asks for more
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
const shape = (points, kind) => svg('polygon', {points: points.map(p => p.map(v => v.toFixed(2)).join(',')).join(' '), class: kind});
function arrow(at, angle, length, kind = 'hot', head = 'hot-fill') {
  const end = along(...at, length, angle);
  return [line(at, end, kind), shape([along(...end, 6, angle + Math.PI / 2), along(...end, 6, angle - Math.PI / 2), along(...end, 10, angle)], head)];
}
const weightArrow = (at, length) => arrow(at, -Math.PI / 2, length);

const MASS = {name: 'mass', label: 'Load', unit: 'kg', min: 0.1, max: 5, step: 0.1, value: 2};
const LENGTH = {name: 'length', label: 'Distance from the axis', unit: 'm', min: 0.1, max: 1, step: 0.05, value: 0.5};

// The drawings of the entries on mass, centre of mass and the servo.
const DENSITIES = {wood: 600, plastic: 1100, aluminium: 2700, steel: 7850};  // kg/m³, solid, to the nearest hundred or so
const CART = {mass: 4, height: 0.1, half: 0.2};  // kg, m: its own centre of mass, and half the distance between its wheels
const TEST_ARM = 0.1;  // m

/* An entry: title, unit, plain (the idea, with a thing that everybody knows), brief (one sentence, also the tooltip of
   a "?"), where (where the reader meets it), checks (the checks that read it), sections() and figure.
   A figure: sliders (log: a slider whose steps multiply), compute(values) with the physics in SI units, and what
   the page shows of its result: draw() the parts of the drawing, say() one sentence, facts() pairs. */
const LAB = [
  {
    id: 'radian', title: 'Radian', unit: 'rad',
    plain: 'Cut a string as long as the radius of a wheel, and lay it along the rim. The angle that it covers is 1 radian, a '
      + 'little less than 60 degrees.',
    brief: 'An angle, counted as the length of its arc over the radius. 1 rad is 57.3 deg, and a full turn is 2π rad.',
    where: 'the limits, targets and speeds of a revolute joint',
    checks: ['HOLD', 'TRACK', 'LIMIT'],
    sections: () => [
      ['What the unit says', [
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
    id: 'mass', title: 'Mass and density', unit: 'kg, kg/m³',
    plain: 'A steel spoon and a plastic one can have the same shape, but the steel one weighs about 7 times as much. Mass says how much '
      + 'there is of a thing. Density says how much of it fits in the same space, and that tells you the material.',
    brief: 'Mass is how much matter a body has. Density is its mass over its volume, and it shows whether the mass fits the material.',
    where: 'the mass and the density of a body',
    checks: ['LOAD', 'TORQUE'],
    sections: () => [
      ['What the unit says', [
        [code('density = mass / volume'), '. Water has 1,000 kg/m³: 1 kg for each litre.'],
        'Solid plastic has 1,000 to 1,300 kg/m³, aluminium 2,700 and steel 7,850. A printed part that is hollow inside has less than '
          + 'its plastic.',
        'Mass is not weight. Weight is the force of gravity on a mass, in N: 1 kg weighs 9.81 N.']],
      ['By hand', [
        'A cube with sides of 10 cm holds 1 litre, or 0.001 m³. In steel it has 7,850 × 0.001 = 7.85 kg, in plastic about 1.1 kg.']],
      ['In the USD file', [
        [code('physics:mass'), ' is in kg. It wins over ', code('physics:density'), ', which is in kg/m³.'],
        'Without a mass, or with 0, the engine computes one from the volume of the colliders. Without a density either, it takes that '
          + 'of water, in most engines.']],
      ['What goes wrong', [
        'A CAD tool gives a part without a material its default one, often steel. An arm of printed plastic is then 7 times too heavy.',
        'Grams written as kilograms. The part is 1,000 times too heavy.',
        'A mass that the engine computes from a collider much larger than the part.']],
      ['In proofmass-check', [
        'No check tells whether a mass is right: only a scale does. So look at the densities in the inspector, and ask whether the part '
          + 'is made of that.',
        'The inspector takes the volume of the colliders. A collider that is larger than its part makes the density too low, though '
          + 'the mass is right.',
        `A note says when ${LAB_RULES.ONE_DENSITY_SHARE * 100} % of the mass or more is in parts of one density, when there are at `
          + `least ${LAB_RULES.ONE_DENSITY_MIN_PARTS}.`,
        `LOAD compares the total mass in the engine with that of the file, within ${LAB_RULES.MASS_TOL * 100} %. TORQUE uses the masses.`]],
    ],
    figure: {
      sliders: [{name: 'side', label: 'Side of the cube', unit: 'cm', min: 1, max: 20, step: 1, value: 10},
        {name: 'density', label: 'Density', unit: 'kg/m³', min: 500, max: 10000, log: true, value: DENSITIES.steel}],
      compute(v) {
        const volume = (v.side / 100) ** 3;
        return {volume, mass: v.density * volume, plastic: DENSITIES.plastic * volume};
      },
      draw(v) {
        const [x, y, side] = [30, 275, 10 + 9 * v.side], deep = 0.35 * side;
        const height = density => 275 - 245 * Math.log(density / 500) / Math.log(20);
        return [shape([[x, y], [x + side, y], [x + side, y - side], [x, y - side]], 'load'),
          shape([[x, y - side], [x + side, y - side], [x + side + deep, y - side - deep], [x + deep, y - side - deep]], 'load'),
          shape([[x + side, y], [x + side + deep, y - deep], [x + side + deep, y - side - deep], [x + side, y - side]], 'load'),
          line([360, 275], [360, 30], 'line'),
          Object.entries(DENSITIES).map(([name, density]) => [line([354, height(density)], [366, height(density)], 'line'),
            words(376, height(density) + 5, name)]),
          dot([360, height(v.density)], 7, 'hot-fill')];
      },
      say: (v, r) => `A solid cube with sides of ${v.side} cm, at ${number(v.density)} kg/m³, has a mass of ${number(r.mass)} kg.`,
      facts: (v, r) => [['Volume', `${number(r.volume * 1000)} L`], ['Mass', `${number(r.mass)} kg`],
        ['Weight', `${number(r.mass * LAB_RULES.GRAVITY)} N`], ['The same in plastic', `${number(r.plastic)} kg`]],
    },
  },
  {
    id: 'torque', title: 'Torque', unit: 'N m',
    plain: 'Push a heavy door at its handle, then close to its hinges. Close to the hinges you must push much harder to move the '
      + 'same door. Torque counts both: how hard you push, and how far from the hinge.',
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
    id: 'centre-of-mass', title: 'Centre of mass', unit: 'm',
    plain: 'Balance a ruler on one finger. The point above your finger is its centre of mass. Put a coin on one end, and the point '
      + 'moves toward the coin. Gravity pulls on a body as if all of its mass were at that point.',
    brief: 'The point where a body balances. Gravity pulls on the body as if all of its mass were there.',
    where: 'the centre of mass of a body, and the lever of the mass that a joint carries',
    checks: ['TORQUE', 'STAND'],
    sections: () => [
      ['What the unit says', [
        'It is a place, so it has three numbers: x, y and z, in metres. They count from the origin of the body, not from that of the robot.',
        ['The further it is from the axis of a joint, the more ', entryLink('torque', 'torque'), ' the joint needs to hold the body.'],
        'A robot stands while its centre of mass is above the area between its wheels or feet. When it is outside, the robot tips over.']],
      ['By hand', [
        '2 kg at 0 m and 1 kg at 0.3 m: (2 × 0 + 1 × 0.3) / (2 + 1) = 0.1 m. The point is closer to the heavier part.']],
      ['In the USD file', [
        [code('physics:centerOfMass'), ' holds the three numbers, in the frame of the body.'],
        'Without it, the engine takes the centre of the colliders, as if the body were solid and of one material. A motor at one end '
          + 'then counts for nothing.']],
      ['What goes wrong', [
        '0, 0, 0 as a placeholder. The mass then sits at the origin of the body, which is often on the axis of its joint. The joint '
          + 'needs no torque to hold it, and a drive that is too weak passes.',
        'Millimetres written as metres. The mass is then 1,000 times too far away.',
        'A place in the frame of the whole robot, written into the frame of one body.']],
      ['In proofmass-check', [
        'The inspector shows it in mm. Under "Carries", it shows for each joint the mass that hangs on it, and how far from the axis that '
          + 'mass has its centre.',
        'TORQUE uses both to find the pose that asks the most of each drive.',
        `STAND puts a wheeled robot on a level floor. It fails when the robot leans ${LAB_RULES.STAND_TILT_DEG} deg or more at the end.`]],
    ],
    figure: {
      sliders: [MASS, {name: 'height', label: 'Height of the load', unit: 'm', min: 0.2, max: 1, step: 0.05, value: 0.5},
        {name: 'tilt', label: 'Floor tilted by', unit: 'deg', min: 0, max: 45, step: 1, value: 10}],
      compute(v) {
        const height = (CART.mass * CART.height + v.mass * v.height) / (CART.mass + v.mass);
        const tips = Math.atan(CART.half / height) * DEG;
        return {height, tips, stands: v.tilt < tips};
      },
      draw(v, r) {
        // A place on the cart, in m: along the floor from the lower wheel, and up from the floor.
        const wheel = [170, 240], tilt = v.tilt / DEG;
        const place = (a, b) => along(...along(...wheel, 200 * a, tilt), 200 * b, tilt + Math.PI / 2);
        const middle = CART.half, centre = place(middle, r.height);
        return [line(place(-0.3, 0), place(1.4, 0), 'line'), line(place(middle, CART.height), place(middle, v.height), 'line'),
          line(place(0, CART.height), place(2 * middle, CART.height), 'arm'), dot(place(0, 0.035), 7, 'axis'), dot(place(2 * middle, 0.035), 7, 'axis'),
          dot(place(middle, v.height), 8 + 2.4 * v.mass, 'load'), line(centre, [centre[0], 285], 'hot'), dot(centre, 6, 'hot-fill'),
          line([wheel[0], wheel[1]], [wheel[0], 285], 'target')];
      },
      say: (v, r) => (r.stands ? 'The orange line from the centre of mass meets the floor between the wheels: the cart stands.'
        : 'The orange line from the centre of mass passes outside the lower wheel: the cart tips over.'),
      facts: (v, r) => [['Centre of mass', `${fixed(r.height, 3)} m above the floor`], ['Tips over above', `${fixed(r.tips, 1)} deg`],
        ['The cart', r.stands ? 'stands' : 'tips over', r.stands]],
    },
  },
  {
    id: 'inertia', title: 'Inertia', unit: 'kg m²',
    plain: 'Swing a hammer by its handle. Then hold it by its head, and swing it again. The weight is the same, but the first '
      + 'swing is much harder to start and to stop, because the heavy head is far from your hand. Inertia counts that.',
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
          + 'the mass sat 45 cm away.',
        'Three numbers that no body can have. Whatever its shape, a body is never harder to turn about one axis than about the '
          + 'two others together: 0.03, 0.05 and 0.10 kg m² are impossible, because 0.03 + 0.05 is only 0.08. A flat plate is '
          + 'right at that limit.']],
      ['In proofmass-check', [
        'INERTIA compares the inertia of each body with that of its mass spread over the surface of its colliders. It fails below '
          + `${LAB_RULES.INERTIA_MIN_RATIO} times and above ${LAB_RULES.INERTIA_MAX_RATIO} times that value.`,
        'It also fails when the two smaller moments add up to less than '
          + `${LAB_RULES.INERTIA_SUM_MIN} of the largest one, or when a moment is 0 or less. The 1 % is for rounded numbers.`,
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
    plain: 'Think of a door with a spring that pulls it shut. The further you open the door, the harder the spring pulls back. '
      + 'Stiffness says how strong the spring is. A drive holds its joint in the same way.',
    brief: 'How much torque a drive gives for each radian between the joint and its target. A sliding joint has N/m.',
    where: 'the drive of a joint, as k',
    checks: ['HOLD', 'TRACK'],
    sections: () => [
      ['What the unit says', [
        'Read N m/rad as "newton metres for each radian of error". A drive with 100 N m/rad gives 1.7 N m when the joint is 1 deg '
          + 'from its target, and 17 N m at 10 deg.',
        ['The spring sits between the joint and its target: ', code('torque = stiffness × error'), '. The max force is the most it gives.'],
        'So a joint that carries a load does not stand exactly on its target. It stops where the spring balances the load.']],
      ['By hand', [
        [code('error = load / stiffness'), '. A load of 9.8 N m on 100 N m/rad gives 9.8 / 100 = 0.098 rad, or 5.6 deg.'],
        `To stay within ${LAB_RULES.ANGULAR_TOL_DEG} deg, the same load needs about 1,100 N m/rad.`]],
      ['In the USD file', [
        [code('drive:angular:physics:stiffness'), ' counts per degree, in N m/deg. Divide N m/rad by 57.3: 100 N m/rad is 1.75 N m/deg.'],
        'The inspector shows N m/rad. Under "In the USD file", it shows the number as the file writes it.',
        ['These units are for a drive of type ', code('force'), '. With type ', code('acceleration'), ' the spring gives an acceleration, '
          + 'which the engine multiplies by the inertia. The same number then means something else, and the inspector shows it in 1/s².']]],
      ['What goes wrong', [
        'A value per radian written in the attribute that counts per degree. The drive is 57 times too stiff.',
        `Too soft: the arm sags far under its own weight. HOLD and TRACK fail it when the sag is more than ${SAG_DEG} deg.`,
        'A small sag is no fault: the servo of a small arm is soft too. But a stiffness in a wrong unit can sag just like it.',
        ['Too stiff: the checks pass, but the model hides the sag of the real arm. No check knows the real stiffness. Compare it with '
          + 'the data of the maker, or with a measurement: ', entryLink('servo', 'From a servo to a drive'), ' shows how.']]],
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
    plain: 'Think of the oil brake that keeps a door from slamming. The faster the door moves, the harder it brakes. When the '
      + 'door stands still, it does nothing. Damping says how strong the brake is.',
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
  {
    id: 'speed', title: 'Speed limit', unit: 'deg/s',
    plain: 'Every motor has a top speed. The speed limit tells the engine that of the real joint. Without it, the robot in the '
      + 'simulation can do a move faster than the real one ever will.',
    brief: 'The fastest that a joint may move, in degrees for each second. A sliding joint has m/s.',
    where: 'the speed limit of a joint',
    checks: ['SPEED', 'TRACK'],
    sections: () => [
      ['What the unit says', [
        'At 90 deg/s, a joint makes a quarter turn each second.',
        'Data sheets of motors write rpm, turns for each minute: 1 rpm is 6 deg/s. Code and URDF files write rad/s: 1 rad/s is 57.3 deg/s.']],
      ['By hand', [
        'A small servo needs 0.2 s for 60 deg. That is 60 / 0.2 = 300 deg/s, or 50 rpm, or 5.2 rad/s.']],
      ['In the USD file', [
        ['The physics schema of USD has no speed limit, so each engine adds its own. PhysX has ', code('physxJoint:maxJointVelocity'),
          ', and ', code('physxJointAxis:angular:maxJointVelocity'), ' for one axis. Newton has ', code('newton:velocityLimit'), '.'],
        'All of them are in deg/s, or in m/s for a sliding joint. When a joint has more than one, the one for the axis wins, and '
          + 'Newton\'s comes last.']],
      ['What goes wrong', [
        'A value in rad/s from a URDF, written here without a conversion. The joint is then 57 times too slow.',
        'No limit. A motion that works in the simulation is then too fast for the robot.',
        'A data sheet gives the speed without a load. With a load the real joint is slower, and this limit does not know that.']],
      ['In proofmass-check', [
        `SPEED moves each driven joint that has a limit. It fails when the joint goes more than ${LAB_RULES.SPEED_TOL * 100} % over it.`,
        `TRACK gives each move ${LAB_RULES.SETTLE_S} s, and the time that the speed limit needs for it.`]],
    ],
    figure: {
      sliders: [{name: 'limit', label: 'Speed limit', unit: 'deg/s', min: 20, max: 600, log: true, value: 90},
        {name: 'move', label: 'Move', unit: 'deg', min: 10, max: 180, step: 5, value: 90}],
      compute: v => ({time: v.move / v.limit, rad: v.limit / DEG, rpm: v.limit / 6}),
      draw(v, r) {
        const at = [240, 255], reach = 195;
        const marks = Array.from({length: Math.floor(r.time * 10 + 1e-9) + 1}, (_, i) => v.limit * i / 10 / DEG);
        return [arc(...at, reach, 0, v.move / DEG, 'target'), marks.map(a => dot(along(...at, reach, a), 4, 'hot-fill')),
          line(at, [at[0] + reach, at[1]], 'arm'), dot(at, 9, 'axis'), words(at[0], at[1] + 32, 'one dot each 0.1 s', 'middle')];
      },
      say: (v, r) => `At ${number(v.limit)} deg/s, a move of ${v.move} deg takes ${number(r.time)} s, without the time to speed up and to brake.`,
      facts: (v, r) => [['In rad/s', `${number(r.rad)} rad/s`], ['In rpm', `${number(r.rpm)} rpm`],
        [`With ${number(r.rad)} deg/s by mistake`, `${number(r.time * DEG)} s`]],
    },
  },
  {
    id: 'armature', title: 'Armature', unit: 'kg m²',
    plain: 'In a salad spinner, you turn the handle slowly and the basket spins fast. The handle feels heavy, because you must get '
      + 'the basket going too. Behind the gears of a joint, a small rotor spins like that basket. Armature counts it.',
    brief: 'The inertia of the motor\'s rotor, as the joint feels it through the gears. A sliding joint has kg.',
    where: 'the joints of a geared robot, under "In the USD file"',
    checks: ['TRACK', 'SPEED'],
    sections: () => [
      ['What the unit says', [
        ['It has the unit of ', entryLink('inertia', 'inertia'), ', and it adds to that of the parts that the joint moves.'],
        [code('armature = inertia of the rotor × gear ratio²'), '. The ratio counts twice. With 100:1 the rotor turns 100 times faster '
          + 'than the joint, and the gears make each push of the joint 100 times weaker at the rotor.'],
        'It has no weight. Gravity does not pull on it, so it changes how fast a joint speeds up, and not where it comes to rest.']],
      ['By hand', [
        'A rotor of 50 g cm² is 0.000005 kg m². Behind gears of 100:1 it counts as 0.000005 × 100² = 0.05 kg m².',
        'That is as much as a load of 0.2 kg at the end of a 0.5 m arm: 0.2 × 0.5² = 0.05 kg m².']],
      ['In the USD file', [
        ['The physics schema of USD has no armature, so each engine adds its own. PhysX has ', code('physxJoint:armature'), ', and ',
          code('physxJointAxis:angular:armature'), ' for one axis. Newton has ', code('newton:armature'), ', and MuJoCo ', code('mjc:armature'), '.'],
        'All of them are in kg m², or in kg for a sliding joint. There is no angle in this unit, so there is nothing to convert.']],
      ['What goes wrong', [
        'None at all, as in many files. The model then speeds up faster than the robot. In a small arm with strong gears, the rotors can '
          + 'be most of the inertia.',
        'The ratio counted once. With 100:1 the armature is then 100 times too small.',
        'A large value that somebody chose to stop the model from shaking. The joint is then slower than the real one.']],
      ['In proofmass-check', [
        'The Newton engine reads all four attributes. PhysX reads its own two.',
        'A strong drive on a light part can shake in Newton. The check then adds armature to that joint, and a note says how much.',
        'INERTIA looks at the bodies only. An armature belongs to a joint, so it does not count there.']],
    ],
    figure: {
      sliders: [{name: 'rotor', label: 'Inertia of the rotor', unit: 'g cm²', min: 1, max: 1000, log: true, value: 50},
        {name: 'ratio', label: 'Gear ratio', unit: ': 1', min: 1, max: 200, step: 1, value: 100}, MASS, LENGTH],
      compute(v) {
        const armature = v.rotor * 1e-7 * v.ratio ** 2, arm = v.mass * v.length ** 2;  // 1 g cm² is 1e-7 kg m²
        return {armature, arm, share: armature / (armature + arm), load: armature / v.length ** 2};
      },
      draw(v, r) {
        const most = Math.max(r.armature, r.arm), wide = value => 20 + 400 * value / most;
        const bar = (y, value, kind) => shape([[30, y], [wide(value) + 10, y], [wide(value) + 10, y + 34], [30, y + 34]], kind);
        return [dot([85, 75], 20, 'hot'), dot([85, 75], 4, 'axis'), words(95, 124, `the rotor turns ${v.ratio}×`, 'middle'),
          line([105, 75], [225, 75], 'target'), dot([275, 75], 50, 'thin'), dot([275, 75], 6, 'axis'), words(338, 80, 'the joint, once'),
          words(30, 164, 'the arm and its load'), bar(172, r.arm, 'load'), words(30, 236, 'the rotor, through the gears'), bar(244, r.armature, 'hot-fill')];
      },
      say: (v, r) => `Through the gears, the rotor counts as ${number(r.armature)} kg m²: ${fixed(100 * r.share, 0)} % of the inertia that the joint moves.`,
      facts: (v, r) => [['Armature', `${number(r.armature)} kg m²`], ['The arm and its load', `${number(r.arm)} kg m²`],
        ['The rotor is like', `${number(r.load)} kg more at the end of the arm`]],
    },
  },
  {
    id: 'friction', title: 'Friction', unit: 'no unit',
    plain: 'Put a book on a board, and lift one end of the board. At some angle the book starts to slide. The better the two surfaces '
      + 'grip, the steeper the board can get before that. Friction is the number behind this angle.',
    brief: 'How well two surfaces grip each other: the most sideways force before they slide, over the force that presses them together.',
    where: 'the physics material of a collider',
    checks: ['SLOPE', 'GRIP'],
    sections: () => [
      ['What the unit says', [
        'With friction 0.5, two surfaces that 10 N presses together take up to 5 N sideways. Then they slide. A force over a force has no unit.',
        'Static friction holds a body that stands. Dynamic friction slows a body that slides, and it is usually a little lower.',
        'Friction belongs to two surfaces, not to one: rubber on dry concrete grips, and the same rubber on ice does not.']],
      ['By hand', [
        [code('tan(angle) = friction'), ' gives the angle where a body starts to slide. With 0.5 that is 26.6 deg. The mass does not matter.'],
        'Two fingers with friction 0.5 hold 1 kg, which weighs 9.81 N. Each finger must press with 9.81 / (2 × 0.5) = 9.8 N.']],
      ['In the USD file', [
        [code('physics:staticFriction'), ' and ', code('physics:dynamicFriction'), ' of a physics material, which is bound to the collider. '
          + 'A material that leaves them out has friction 0 in USD.'],
        'Each collider has a number of its own, and the engine makes one of the two. PhysX takes their mean, unless a material says '
          + 'otherwise. Newton, with MuJoCo, takes the larger one.',
        'Newton has one friction, the dynamic one. PhysX uses both.']],
      ['What goes wrong', [
        'Wheels or fingers without a physics material. They get the default of the engine: 0.5 in PhysX, and 1.0 in Newton.',
        'More friction than the real parts have. Soft rubber can have more than 1, but hard plastic or metal does not. A robot then '
          + 'climbs in the simulation, and slips on the real slope.']],
      ['In proofmass-check', [
        `The contact with the floor gets the friction of the asset's collider, the same in each engine. A collider without a material gets ${LAB_RULES.DEFAULT_FRICTION}.`,
        `SLOPE gives a robot at most ${LAB_RULES.SLOPE_FRICTION}. So above ${fixed(Math.atan(LAB_RULES.SLOPE_FRICTION) * DEG, 1)} deg every robot slides there.`,
        `The box that GRIP pulls has friction ${LAB_RULES.GRIP_FRICTION}, more than most real parts. So GRIP says that the fingers press hard enough, `
          + 'and not that they hold a smooth part.']],
    ],
    figure: {
      sliders: [{name: 'friction', label: 'Friction', unit: '', min: 0.05, max: 1.5, step: 0.05, value: 0.5},
        {name: 'slope', label: 'Slope', unit: 'deg', min: 0, max: 45, step: 1, value: 20}, {...MASS, label: 'Mass of the block'}],
      compute(v) {
        const weight = v.mass * LAB_RULES.GRAVITY, slope = v.slope / DEG;
        const pull = weight * Math.sin(slope), grip = v.friction * weight * Math.cos(slope);
        return {pull, grip, stays: pull <= grip, slides: Math.atan(v.friction) * DEG};
      },
      draw(v, r) {
        const start = [45, 270], slope = v.slope / DEG, weight = v.mass * LAB_RULES.GRAVITY;
        const place = (a, b) => along(...along(...start, a, slope), b, slope + Math.PI / 2);
        return [line(start, place(380, 0), 'line'), line(start, [start[0] + 380 * Math.cos(slope), start[1]], 'target'),
          shape([place(140, 0), place(190, 0), place(190, 50), place(140, 50)], 'load'),
          arrow(place(190, 25), slope, 110 * r.grip / weight, 'line', 'axis'), words(...place(200, -22), 'friction'),
          v.slope > 0 ? [arrow(place(140, 25), slope + Math.PI, 110 * r.pull / weight), words(...place(130, 38), 'pull', 'end')] : []];
      },
      say: (v, r) => `Gravity pulls the block down the slope with ${fixed(r.pull, 1)} N. Friction can hold ${fixed(r.grip, 1)} N, so the block `
        + `${r.stays ? 'stays' : 'slides'}.`,
      facts: (v, r) => [['Slides above', `${fixed(r.slides, 1)} deg`], ['The block', r.stays ? 'stays' : 'slides', r.stays]],
    },
  },
  {
    id: 'colliders', title: 'Colliders', unit: 'no unit',
    plain: 'Pack a mug in cling film and pull it tight. You still see a mug, but your hand meets the film: it has no hole for a finger, '
      + 'and no inside for coffee. An engine touches the film, not the mug. That film is the collider.',
    brief: 'The shapes with which a body touches things. They are simpler than what you see, and a round one gets flat sides.',
    where: 'the colliders of a body',
    checks: ['DROP', 'DRIVE', 'GRIP'],
    sections: () => [
      ['What the shape says', [
        'A box, a sphere, a cylinder and a capsule are exact, and quick to calculate.',
        [code('convexHull'), ' is the film: the tightest shape without dents or holes. ', code('convexDecomposition'), ' cuts the part into '
          + 'pieces, and gives each piece its own hull. So a mug gets its hole back.'],
        [code('boundingCube'), ' and ', code('boundingSphere'), ' are the box and the ball around the part. ', code('none'),
          ' keeps every triangle of the mesh.'],
        `An engine keeps at most about ${HULL_CORNERS} corners of a hull. So a round part becomes a shape with flat sides.`]],
      ['By hand', [
        `The hull of a wheel has a circle of corners on each side, so ${HULL_CORNERS} corners give ${HULL_CORNERS / 2} around the rim. `
          + `A wheel with a radius of 50 mm then has flat sides of 2 × 50 × sin(180° / ${HULL_CORNERS / 2}) = 9.8 mm.`,
        `It goes up and down by 50 × (1 − cos(180° / ${HULL_CORNERS / 2})) = 0.24 mm as it rolls. With 8 corners it is 3.8 mm, and the robot shakes.`]],
      ['In the USD file', [
        ['A prim with the schema ', code('PhysicsCollisionAPI'), ' is a collider. For a mesh, ', code('physics:approximation'), ' names the shape '
          + 'that the engine makes of it.'],
        [code('physxConvexHullCollision:hullVertexLimit'), ` is the most corners that PhysX keeps, from 8 to ${HULL_CORNERS}.`],
        'What you see and what collides are often two prims. The inspector shows either, or both together.']],
      ['What goes wrong', [
        'A hull around a part with a hole, such as a cup, a shelf or a hook. The hole is closed, and nothing goes in.',
        'A round wheel or roller as a hull. Its flat sides make the robot shake or drift. A cylinder or a sphere rolls better, or '
          + 'several slices next to each other.',
        'A part without a collider. It goes through everything. And when its mass is not in the file, the engine has no shape to compute it from.',
        'A collider much larger than the part. The robot stops before it touches anything.']],
      ['In proofmass-check', [
        `A note names the hulls of more than ${HULL_CORNERS} corners, because each engine makes them simpler in its own way.`,
        'DROP lets an object fall on the floor, and looks at where its lowest collider comes to rest. DRIVE shows whether the wheels roll straight.',
        'The 3D view shows the colliders as the checks read them. Compare them with the render meshes.']],
    ],
    figure: {
      sliders: [{name: 'corners', label: 'Corners around the rim', unit: '', min: 3, max: 64, step: 1, value: 10},
        {name: 'radius', label: 'Radius of the wheel', unit: 'mm', min: 10, max: 200, step: 5, value: 50},
        {name: 'speed', label: 'Speed', unit: 'm/s', min: 0.1, max: 2, step: 0.1, value: 0.5}],
      compute(v) {
        const half = Math.PI / v.corners, flat = 2 * v.radius * Math.sin(half);
        return {flat, bump: v.radius * (1 - Math.cos(half)), bumps: 1000 * v.speed / flat, all: 2 * v.corners, kept: 2 * v.corners <= HULL_CORNERS};
      },
      draw(v) {
        // The wheel stands on one of its flat sides. Its size on the paper stays the same.
        const at = [240, 140], reach = 115, half = Math.PI / v.corners, floor = at[1] + reach * Math.cos(half);
        const rim = Array.from({length: v.corners}, (_, i) => along(...at, reach, -Math.PI / 2 + half + 2 * half * i));
        return [line([60, floor], [420, floor], 'line'), shape(rim, 'load'), dot(at, reach, 'target'), rim.map(p => dot(p, 3, 'axis')),
          line(rim[0], rim[v.corners - 1], 'hot'), dot(at, 6, 'axis'), words(at[0], floor + 28, `flat side ${fixed(2 * v.radius * Math.sin(half), 1)} mm`, 'middle')];
      },
      say: (v, r) => `The wheel rolls on flat sides of ${fixed(r.flat, 1)} mm, and its centre goes up and down by ${number(r.bump)} mm.`,
      facts: (v, r) => [['Bumps', `${fixed(r.bumps, 0)} each second`], ['Corners of the hull', `${r.all}, on two sides`],
        ['The engine', r.kept ? 'keeps them all' : `keeps ${HULL_CORNERS} of them`, r.kept]],
    },
  },
  {
    id: 'servo', title: 'From a servo to a drive', unit: 'kg cm to N m',
    plain: 'A servo is a motor, gears, an angle sensor and a small controller in one box. You tell it "go to 30 degrees". It goes there, and '
      + 'it holds. A USD file has no servo. It has a drive: a spring, a brake, and the most force they may give.',
    brief: 'Which numbers of a servo\'s data sheet go into its drive, and how to measure the one that the data sheet does not give.',
    where: 'when you write the drives of a real robot',
    checks: ['TORQUE', 'HOLD'],
    sections: () => [
      ['What the data sheet gives', [
        ['The stall torque, the most that the servo can push. It is the max force of the drive: 30 kg cm is 30 × 0.0981 = 2.9 N m. See ',
          entryLink('torque', 'Torque'), '.'],
        ['The time for 60 deg without a load. It is the speed limit: 0.2 s is 300 deg/s. See ', entryLink('speed', 'Speed limit'), '.'],
        'For a servo, both numbers count after the gears, so use them as they are. For a motor with a gearbox of its own, multiply '
          + 'the torque by the gear ratio, and divide the speed by it. The gears also lose some torque.']],
      ['What it does not give', [
        ['The ', entryLink('stiffness', 'stiffness'), '. It comes from the settings of the controller inside the servo, and few makers '
          + 'write it in N m/rad. So measure it.'],
        ['The ', entryLink('damping', 'damping'), '. Move the arm with a load to a new target, and record its angle. Then change the damping '
          + 'of the model until it swings as the arm does.']],
      ],
      ['By hand', [
        'Hold the arm level, and hang 1 kg on it at 10 cm from the axis. That asks 9.81 × 0.1 = 0.98 N m. Read how far the arm stops from '
          + 'its target.',
        '3 deg is 0.0524 rad. So the stiffness is 0.98 / 0.0524 = 18.7 N m/rad.',
        'The gears have friction, which holds the arm too. So let it come to rest from above and from below, and take the mean of the two angles.']],
      ['What goes wrong', [
        'A stiffness that somebody chose so that the arm holds well. The model then hides how far the real arm sags.',
        'The stall torque taken as what the servo can hold all day. At stall it gets hot, so makers give a lower rated torque for that.',
        'A gear ratio that counts twice: a servo already has it in its numbers.']],
      ['In proofmass-check', [
        'TORQUE compares the max force of each drive with what gravity asks. It passes or fails with the number that you wrote, so a wrong '
          + 'one gives a wrong verdict.',
        `HOLD passes a soft drive that sags up to ${SAG_DEG} deg, and a note gives its stiffness. Compare that with your measurement.`]],
    ],
    figure: {
      sliders: [{name: 'stall', label: 'Stall torque', unit: 'kg cm', min: 1, max: 60, step: 1, value: 30},
        {name: 'sixty', label: 'Time for 60 deg', unit: 's', min: 0.05, max: 0.5, step: 0.01, value: 0.2},
        {name: 'load', label: 'Load at 10 cm', unit: 'kg', min: 0.1, max: 5, step: 0.1, value: 1},
        {name: 'sag', label: 'Stops below its target by', unit: 'deg', min: 0.1, max: 20, step: 0.1, value: 3}],
      compute(v) {
        const force = v.stall / 100 * LAB_RULES.GRAVITY;  // 1 kg cm is the weight of 1 kg at 1 cm
        const asked = v.load * LAB_RULES.GRAVITY * TEST_ARM * Math.cos(v.sag / DEG);
        return {force, asked, limit: 60 / v.sixty, stiffness: asked / (v.sag / DEG), holds: asked <= force};
      },
      draw(v) {
        const at = [60, 90], reach = 270, tip = along(...at, reach, -v.sag / DEG);
        return [line(at, [at[0] + reach + 40, at[1]], 'target'), words(at[0] + reach + 48, at[1] + 5, 'target'),
          words(at[0] + reach / 2, at[1] - 16, '10 cm', 'middle'),
          arc(...at, reach * 0.6, 0, -v.sag / DEG, 'hot'), line(at, tip, 'arm'), dot(at, 14, 'axis'), dot(tip, 8 + 2.4 * v.load, 'load'),
          weightArrow(tip, 25 + 8 * v.load)];
      },
      say: (v, r) => (r.holds ? `The load asks ${fixed(r.asked, 2)} N m, and the arm stops ${v.sag} deg below its target: a stiffness of `
        + `${number(r.stiffness)} N m/rad.` : `The load asks ${fixed(r.asked, 2)} N m, more than the servo has. The arm falls, so take a lighter load.`),
      facts: (v, r) => [['Max force', `${number(r.force)} N m`], ['Speed limit', `${number(r.limit)} deg/s`],
        ['Stiffness', r.holds ? `${number(r.stiffness)} N m/rad` : 'not measured'],
        ['In the USD file', r.holds ? `${number(r.stiffness / DEG)} N m/deg` : 'not measured'],
        ['The servo', r.holds ? 'holds the load' : 'cannot hold the load', r.holds]],
    },
  },
  {
    id: 'step', title: 'Physics step', unit: 's',
    plain: 'A film is a row of still pictures. Between two of them, nobody knows what happened. An engine works like that too: it calculates '
      + 'the robot at one moment, and then at the next. The step is the time between the two.',
    brief: 'The time between two moments that the engine calculates. A shorter step is closer to the real motion, and takes longer.',
    where: 'the physics scene of a stage, and the settings of the simulator',
    checks: ['SPEED', 'TRACK'],
    sections: () => [
      ['What the unit says', [
        `Settings often give it as steps in each second: ${LAB_STEPS.isaacsim} steps are 1/${LAB_STEPS.isaacsim} s, or ${fixed(1000 / LAB_STEPS.isaacsim, 1)} ms each.`,
        ['In a simple engine, a force counts for the whole step. A ', entryLink('stiffness', 'stiff'), ' spring on a light part can throw it past its '
          + 'target within one step. The next step then pulls back harder, and the swing grows until the model blows up.'],
        'Some engines calculate the force at the end of the step instead, which is called implicit. That does not blow up, but with a long step it '
          + 'makes a joint slower and softer than it is.']],
      ['By hand', [
        ['Without a brake, the longest step that does not blow up is ', code('2 / √(stiffness / inertia)'), '. 100 N m/rad on 0.05 kg m² gives '
          + '2 / √2000 = 0.045 s.'],
        'On 0.0005 kg m², a light finger, it gives 0.0045 s. A step of 1/60 s is then nearly four times too long.']],
      ['In the USD file', [
        ['A ', code('PhysicsScene'), ' prim can ask for a step: ', code('newton:timeStepsPerSecond'), ', and ', code('physxScene:timeStepsPerSecond'),
          ' in older files.'],
        'It belongs to the scene, not to the robot. The simulator that opens the robot usually has its own.']],
      ['What goes wrong', [
        'A drive tuned at one step and used at another. It can hold still at 1/240 s, and shake at 1/60 s.',
        'A longer step to save time. Fast joints and light parts go wrong first.',
        'Two simulators compared at two different steps. A difference between them then says little about the engines.']],
      ['In proofmass-check', [
        `Its steps are short: 1/${LAB_STEPS.physx} s in PhysX, and 1/${LAB_STEPS.newton} s in Newton. A physics scene in the asset does not change them.`,
        'PhysX calculates a drive implicitly. Newton, with MuJoCo, does that only for the damping, and not for the stiffness. That is why its step is shorter.',
        `SPEED runs at 1/${LAB_STEPS.isaacsim} s, the default step of Isaac Sim, because that is where a strong drive goes past its speed limit.`]],
    ],
    figure: {
      sliders: [{name: 'step', label: 'Step', unit: 'ms', min: 0.5, max: 100, log: true, value: 17},
        {name: 'stiffness', label: 'Stiffness', unit: 'N m/rad', min: 20, max: 2000, log: true, value: 100},
        {name: 'inertia', label: 'Inertia', unit: 'kg m²', min: 0.0005, max: 1, log: true, value: 0.05}],
      swings: 3,  // of the exact motion, across the drawing
      compute(v) {
        const speed = Math.sqrt(v.stiffness / v.inertia), step = v.step / 1000, seconds = this.swings * 2 * Math.PI / speed;
        // A spring that starts 1 from its target, with no brake: the force of each step is that of the place where the step starts.
        const places = [1];
        let velocity = 0;
        while (places.length * step <= seconds && Math.abs(places.at(-1)) < 5) {
          velocity -= speed ** 2 * places.at(-1) * step;
          places.push(places.at(-1) + velocity * step);
        }
        return {speed, seconds, places, longest: 2000 / speed, stays: speed * step < 2, perSwing: 2 * Math.PI / (speed * step)};
      },
      draw(v, r) {
        const x = t => 40 + 400 * t / r.seconds, y = value => 145 - 62 * Math.max(-2, Math.min(2, value));
        const curve = points => points.map(([a, b]) => `${x(a).toFixed(1)},${y(b).toFixed(1)}`).join(' ');
        const exact = Array.from({length: 181}, (_, i) => r.seconds * i / 180).map(t => [t, Math.cos(r.speed * t)]);
        const every = Math.ceil(r.places.length / 600);  // a short step gives more points than the drawing has pixels
        const steps = r.places.map((value, i) => [i * v.step / 1000, value]).filter((_, i) => i % every === 0);
        return [line([40, 145], [440, 145], 'line'), line([40, 20], [40, 270], 'line'), words(440, 290, `${number(1000 * r.seconds)} ms`, 'end'),
          words(40, 290, '0', 'middle'), svg('polyline', {points: curve(exact), class: 'target'}), svg('polyline', {points: curve(steps), class: 'hot'}),
          steps.length <= 80 ? steps.map(([t, value]) => dot([x(t), y(value)], 3.5, 'hot-fill')) : []];
      },
      say: (v, r) => (r.stays ? `The engine calculates ${fixed(r.perSwing, r.perSwing < 20 ? 1 : 0)} places in each swing. The dashed line is the exact motion.`
        : 'Each step throws the joint further past its target: the model blows up. The dashed line is the exact motion.'),
      facts: (v, r) => [['Steps', `${number(1000 / v.step)} each second`], ['Longest step here', `${number(r.longest)} ms`],
        ['The swing', r.stays ? 'does not grow' : 'grows without end', r.stays]],
    },
  },
];

/* The words of the GUI and of the results that have no number and no unit, and the parts of a real robot that they
   stand for. id: for the link of a "?". entry: the entry that says more. */
const LAB_WORDS = [
  ['In the model', [
    {id: 'prim', word: 'Prim', text: 'One item of a USD file: a body, a joint, a shape or a material. Prims sit in a tree, as folders do.'},
    {id: 'body', word: 'Body, or link', text: 'A part that does not bend, such as the upper arm. USD says rigid body, and URDF says link.', entry: 'mass'},
    {id: 'joint', word: 'Joint', text: 'It connects two bodies, and says how one can move against the other. A revolute joint turns, as a hinge '
      + 'does. A prismatic joint slides, as a drawer does. A fixed joint does not move.', entry: 'radian'},
    {id: 'articulation', word: 'Articulation', text: 'Bodies and joints that the engine calculates together, as one mechanism, such as a whole arm.'},
    {id: 'collider', word: 'Collider', text: 'The shape with which a body touches things. It is often simpler than the shape that you see. A part without '
      + 'a collider goes through everything.', entry: 'colliders'},
    {id: 'hull', word: 'Convex hull', text: 'The shape of a rubber sheet pulled tight around a part: it has no dents and no holes. Engines keep only '
      + 'about 64 of its corners, so a round wheel gets flat sides.', entry: 'colliders'},
  ]],
  ['What moves the model', [
    {id: 'drive', word: 'Drive', text: 'The motor of a joint in the model: a spring, a brake, and the most force they may give.', entry: 'servo'},
    {id: 'position-drive', word: 'Position drive', text: 'A drive with stiffness. It goes to a position and holds it, as the motors of an arm do.',
      entry: 'stiffness'},
    {id: 'velocity-drive', word: 'Velocity drive', text: 'A drive with damping and no stiffness. It keeps a speed, as the motor of a wheel does.',
      entry: 'damping'},
    {id: 'passive', word: 'Passive joint', text: 'A joint that no motor holds, such as the hinge of a door. The check PASSIVE pushes it to its limits.'},
    {id: 'mimic', word: 'Mimic joint', text: 'A joint that follows another one, such as the second finger of a gripper. It has no motor of its own.'},
  ]],
  ['On the real robot', [
    {id: 'motor', word: 'Motor', text: 'It makes torque from electricity. Alone it is fast and weak, so most joints have gears too.', entry: 'torque'},
    {id: 'rotor', word: 'Rotor', text: 'The part of a motor that spins. It is small, but gears make a joint feel it as something much heavier.',
      entry: 'armature'},
    {id: 'gear-ratio', word: 'Gear ratio', text: 'How many turns of the motor make one turn of the joint. With 100:1 the joint is 100 times slower. It is '
      + 'also 100 times stronger, less what the gears lose.', entry: 'servo'},
    {id: 'servo', word: 'Servo', text: 'A motor, gears, an angle sensor and a small controller in one box. You give it an angle, and it goes there and '
      + 'holds it. In the model it is a drive.', entry: 'servo'},
    {id: 'payload', word: 'Payload', text: 'The most mass that the maker lets a robot or a gripper carry. The check GRIP tests that of a gripper.',
      entry: 'friction'},
  ]],
];

const labEntry = id => LAB.find(e => e.id === id);

const labWord = id => LAB_WORDS.flatMap(([, words]) => words).find(w => w.id === id);

// The "?" beside a value. It opens the entry in a new tab, because the inspector reads the asset again when the user
// comes back to it. Its tooltip gives the short answer. letter: the letter the page writes for the value, such as k.
const questionMark = (href, title, name, letter) => h('a', {class: 'why', href, target: '_blank', rel: 'noopener', title,
  'aria-label': `What ${letter ? `${letter}, ` : ''}${name.toLowerCase()} means, in a new tab`}, `${letter}?`);
function labMark(id, letter = '') {
  const e = labEntry(id);
  return questionMark(`#/lab/${id}`, `${e.title}, ${e.unit}. ${e.brief}`, e.title, letter);
}
// The same for a word.
function wordMark(id) {
  const w = labWord(id);
  return questionMark(`#/lab/words/${id}`, `${w.word}. ${w.text}`, w.word, '');
}

// The entry of an authored attribute, or null. type: the type of its prim, because the limits of a sliding joint are lengths.
function labOfAttribute(name, type) {
  if (/^drive:\w+:physics:stiffness$/.test(name)) return 'stiffness';
  if (/^drive:\w+:physics:damping$/.test(name)) return 'damping';
  if (/^drive:\w+:physics:maxForce$/.test(name)) return 'torque';
  if (name === 'physics:diagonalInertia') return 'inertia';
  if (name === 'physics:mass' || name === 'physics:density') return 'mass';
  if (name === 'physics:centerOfMass') return 'centre-of-mass';
  if (/^(physxJoint|physxJointAxis:\w+):maxJointVelocity$|^newton:velocityLimit$/.test(name)) return 'speed';
  if (/^((newton|mjc|physxJoint)|physxJointAxis:\w+):armature$/.test(name)) return 'armature';
  if (/^physics:(static|dynamic)Friction$/.test(name)) return 'friction';
  if (name === 'physics:approximation' || name === 'physxConvexHullCollision:hullVertexLimit') return 'colliders';
  if (/^(newton|physxScene):timeStepsPerSecond$/.test(name)) return 'step';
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
    const text = () => `${number(values[s.name]) || 0} ${s.unit}`.trim();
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

// The words, a table for each group. id: the word that a "?" asked for.
function wordsView(id) {
  crumbs(['Lab', '#/lab'], ['Words', null]);
  const row = w => h('tr', {class: w.id === id ? 'picked' : null}, h('td', {}, w.word), h('td', {}, w.text),
    h('td', {class: 'lab-more'}, w.entry ? entryLink(w.entry, labEntry(w.entry).title) : null));
  fill(main, h('h1', {}, 'Words'),
    h('p', {class: 'sub'}, 'What the names in this program mean, and which part of a real robot they stand for. The link beside a word opens the '
      + 'entry of the Lab that says more.'),
    LAB_WORDS.map(([title, words]) => [h('h2', {}, title), h('div', {class: 'scroll'}, h('table', {class: 'lab-words'}, h('tbody', {}, words.map(row))))]));
  const picked = main.querySelector('tr.picked');
  if (picked) picked.scrollIntoView({block: 'center'});
}

// The list of the entries, one of them, or the words.
function labView(id, word) {
  if (id === 'words') { wordsView(word); return; }
  const at = LAB.findIndex(e => e.id === id);
  if (at < 0) {
    crumbs(['Lab', null]);
    fill(main, h('h1', {}, 'Lab'),
      h('p', {class: 'sub'}, 'What the physics values of an asset mean, with their units. New to this? Start at the top: each entry uses the '
        + 'ones before it. A "?" in the inspector opens the entry of the value beside it. ', entryLink('words', 'Words'), ' explains the names '
        + 'that have no number, such as collider, drive or servo.'),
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
      h('p', {class: 'lab-plain'}, entry.plain),
      labFigure(entry),
      h('div', {class: 'lab-text'}, h('p', {}, entry.brief),
        entry.sections().map(([title, parts]) => [h('h2', {}, title), parts.map(part => h('p', {}, part))]),
        h('dl', {class: 'facts'}, entry.checks.map(c => [h('dt', {class: 'mono'}, c), h('dd', {}, state.checks[c] || '')])),
        h('p', {class: 'sub'}, 'The drawing calculates a simple case. It is not an engine, and it does not read an asset.'))),
    h('p', {class: 'toolbar'}, beside.map(([i, text]) => h('a', {class: 'button', href: `#/lab/${LAB[i].id}`}, `${text}: ${LAB[i].title}`))));
}
