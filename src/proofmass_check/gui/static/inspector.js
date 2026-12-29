// SPDX-FileCopyrightText: 2026 Paweł Kikta
// SPDX-License-Identifier: Apache-2.0
'use strict';
/* The inspector: an asset without an engine, alone or beside one of its runs (docs/gui.md, sections 5.3, 6.5 and 6.6).
   One page as high as the window. On the left are the parts of the asset, in the middle its 3D view with the replay of
   the run below it, and on the right what the file, the checks and the run say of the part that the user picked. Tables
   puts the numbers of all joints and bodies in the place of the last three, to compare them. The page decides nothing: every value comes
   from `inspect` and from the results of the run.
   h(), fill(), number() and the other helpers are app.js's. viewer3d.js, meshgl.js, player.js, prims.js and lab.js give
   the parts of the page. */

const EXPECTED_NOTE = 'Expected, not certain: LOAD decides whether the other checks run, and Newton runs DROP only when it '
  + 'builds a free joint. A run shows the real plan.';
const SHOWN_RESULTS = 14;  // the measurements of one part that the panel lists; the page of the run has all of them

// --- the values of a part, as text

// A length in metres as millimetres to 0.1 mm, without a "-0.0".
const millimetres = value => (Math.abs(value) < 0.00005 ? 0 : value * 1000).toFixed(1);

function position(joint, value) {
  // A joint position as people read it: degrees for a revolute joint, millimetres for a prismatic one.
  if (value === null || value === undefined) return 'none';
  return joint.kind === 'revolute' ? `${(value * 180 / Math.PI).toFixed(1)} deg` : `${(value * 1000).toFixed(1)} mm`;
}

const limitsText = j => (j.lower === null && j.upper === null ? 'none' : `${position(j, j.lower)} to ${position(j, j.upper)}`);

// The units of a drive's stiffness and damping. A drive of type "acceleration" gives an acceleration, which the engine
// multiplies by the inertia. So its spring gives 1/s² for each rad or m of error, and not a torque or a force.
function gainUnits(joint) {
  if (joint.drive.mode === 'acceleration') return ['1/s²', '1/s'];
  return joint.kind === 'revolute' ? ['N m/rad', 'N m s/rad'] : ['N/m', 'N s/m'];
}

function driveText(joint) {
  const d = joint.drive;
  if (!d) return h('span', {class: 'muted'}, 'none');
  const r = joint.kind === 'revolute';
  const [stiffness, damping] = gainUnits(joint);
  const parts = [`k ${number(d.stiffness)} ${stiffness}`, `d ${number(d.damping)} ${damping}`,
    d.max_force === null ? 'no force limit' : `max ${number(d.max_force)} ${r ? 'N m' : 'N'}`];
  // What the checks make of it (stiffness: a position drive; damping only: a velocity drive), and what the
  // PhysicsDriveAPI also writes: its type and target. An MjcActuator gives neither (inspect of 0.15.0 and older neither).
  const kind = d.kind === undefined ? null : d.kind ? `${d.kind} drive` : 'no stiffness or damping';
  const target = d.mode ? (d.kind === 'velocity' ? `target ${r ? `${number(d.target_velocity * 180 / Math.PI)} deg/s`
    : `${number(d.target_velocity)} m/s`}` : `target ${position(joint, d.target_position)}`) : null;
  return h('span', {}, kind ? h('div', {}, [kind, d.mode].filter(Boolean).join(' · ')) : null,
    parts.map((part, i) => [i ? ' · ' : '', h('span', {class: 'whole-value'}, part)]),
    h('div', {class: 'muted'}, [joint.drive_from, target].filter(Boolean).join(' · ')));
}

function speedLimit(joint) {
  if (joint.max_speed === null) return h('span', {class: 'muted'}, 'none');
  return joint.kind === 'revolute' ? `${number(joint.max_speed * 180 / Math.PI)} deg/s` : `${number(joint.max_speed)} m/s`;
}

function loadText(joint) {
  if (joint.gravity_load === null) return '';
  const unit = joint.kind === 'revolute' ? 'N m' : 'N';
  const force = joint.drive && joint.drive.max_force !== null ? ` / ${number(joint.drive.max_force)}` : '';
  return `${number(joint.gravity_load)}${force} ${unit}`;
}

const carriedText = j => (j.carried_mass === null ? '' : `${number(j.carried_mass)} kg`);
const leverText = j => (j.lever === null ? '' : `${number(j.lever * 1000)} mm from the axis`);
const massText = b => (b.mass === null ? 'the engine computes it' : `${number(b.mass)} kg`);
const inertiaText = b => (b.inertia === undefined ? '' : b.inertia === null ? 'the engine computes it' : `${b.inertia.map(number).join(', ')} kg m²`);
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// The two bodies of a joint: the one it moves, and the one that this one is on. names: a body's path → its name.
const bodiesOf = (j, names) => [names.get(j.body1) || j.body1 || 'world', names.get(j.body0) || j.body0 || 'world'];

// --- the parts of the page

// A switch between a few names, one of them on. names: [[name, label], ...]. choose(name) runs on a click.
function segments(label, names, on, choose) {
  const links = names.map(([name, text]) => h('a', {href: '#', onclick: e => { e.preventDefault(); set(name); choose(name); }}, text));
  const set = name => links.forEach((a, i) => {
    a.classList.toggle('on', names[i][0] === name);
    a.setAttribute('aria-current', String(names[i][0] === name));
  });
  set(on);
  return {element: h('span', {class: 'seg', role: 'group', 'aria-label': label}, links), set};
}

// Scroll a box so that a row of it shows, with a little room around it. The page itself never moves.
function showRow(box, row) {
  const [outer, inner] = [box.getBoundingClientRect(), row.getBoundingClientRect()];
  if (inner.top < outer.top + 8) box.scrollTop -= outer.top + 8 - inner.top;
  else if (inner.bottom > outer.bottom - 8) box.scrollTop += inner.bottom - outer.bottom + 8;
}

// The shapes and the materials of the colliders of a body, each one once.
function collidersText(own) {
  const unique = values => [...new Set(values)].join(', ');
  return own.length ? `${unique(own.map(p => p.collider.approximation || p.type))} · `
    + unique(own.map(p => (p.collider.material ? p.collider.material.path.split('/').pop() : 'no material'))) : '';
}

/* The names on the left: the asset, then its joints and its bodies, each with what the run says of it. ctx: {d, names,
   level(kind, name) → 'fail', 'close', 'pass' or null, margin(kind, name), pick(what)}. The kind 'run' is the run as a
   whole, for the asset's own row. */
function partList(ctx) {
  const SIGNS = {fail: ['✕', 'fail', 'a measurement failed'], close: ['✓', 'close', 'passes, close to a limit'], pass: ['✓', 'ok', 'passes']};
  const rows = new Map();  // 'joint elbow' or 'body /arm/fore' → its row
  const folds = new Map();  // the same → the group it is folded in
  const row = (kind, id, name, more, what) => {
    const [mark, look, title] = SIGNS[ctx.level(kind, name)] || ['·', '', null];
    const made = h('div', {class: 'part', role: 'option', 'aria-selected': 'false', title: id, ...pickable(() => ctx.pick(what))},
      h('span', {class: `part-sign ${look}`, title}, mark), h('span', {class: 'part-name'}, name), h('span', {class: 'part-more'}, more));
    rows.set(`${kind} ${id}`, made);
    return made;
  };
  const asset = row('run', '', ctx.d.name, marginText(ctx.margin('run')), null);
  asset.setAttribute('role', 'button');
  asset.setAttribute('title', 'The asset as a whole: its plan, its notes and what the run measured on all of it');

  // The joints with a drive, or that the run measured, are the ones to look at. The others are folded, unless there are only others.
  const {joints, bodies} = ctx.d;
  const jointRow = j => row('joint', j.name, j.name, marginText(ctx.margin('joint', j.name)), {joint: j.name});
  const led = joints.filter(j => j.kind !== 'fixed' && (j.drive || ctx.level('joint', j.name)));
  const other = joints.filter(j => j.kind !== 'fixed' && !led.includes(j));
  const fold = (found, title) => {
    if (!found.length) return null;
    const box = h('details', {}, h('summary', {}, title), found.map(jointRow));
    for (const j of found) folds.set(`joint ${j.name}`, box);
    return box;
  };
  const list = (label, ...children) => h('div', {class: 'parts', role: 'listbox', 'aria-label': label, onkeydown: e => {
    // The arrows go up and down the rows that show. Left and right belong to the replay.
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const shown = [...e.currentTarget.querySelectorAll('.part')].filter(el => el.offsetParent);
    const next = shown[shown.indexOf(e.target) + (e.key === 'ArrowDown' ? 1 : -1)];
    if (next) { e.preventDefault(); next.focus(); }
  }}, children);
  const lists = {
    joints: list('The joints', (led.length ? led : other).map(jointRow), led.length ? fold(other, `${plural(other.length, 'joint')} without a drive`) : null,
      fold(joints.filter(j => j.kind === 'fixed'), plural(joints.filter(j => j.kind === 'fixed').length, 'fixed joint')),
      joints.length ? null : h('p', {class: 'empty'}, 'The asset has no joints.')),
    bodies: list('The bodies', bodies.map(b => row('body', b.path, b.name, b.mass === null ? '' : `${number(b.mass)} kg`, {body: b.path}))),
  };
  let marked = null;
  return {
    asset, lists,
    filter(text) {
      const wanted = text.trim().toLowerCase();
      for (const [key, el] of rows) if (el !== asset) el.hidden = !key.slice(key.indexOf(' ') + 1).toLowerCase().includes(wanted);
      for (const box of new Set(folds.values())) {
        box.open = Boolean(wanted);
        box.hidden = [...folds].every(([key, of]) => of !== box || rows.get(key).hidden);
      }
    },
    // Mark the row of a part, and scroll its list to it.
    mark(key) {
      marked = key;
      for (const [k, el] of rows) {
        el.classList.toggle('picked', k === key);
        el.setAttribute('aria-selected', String(k === key));
      }
      if (folds.has(key)) folds.get(key).open = true;
      this.reveal();
    },
    // The same scroll again, once a list that was hidden is in sight.
    reveal() {
      const el = rows.get(marked);
      if (el && el !== asset) showRow(marked.startsWith('joint') ? lists.joints : lists.bodies, el);
    },
  };
}

/* The numbers of all joints and bodies side by side. ctx: as partList's, with colliders (the prims that are one) and
   collidersOf (a body's path → its colliders). */
function partTables(ctx) {
  const {d, names, colliders, collidersOf} = ctx;
  const rows = new Map();
  const jointRows = d.joints.map(j => {
    const level = ctx.level('joint', j.name), [moves, on] = bodiesOf(j, names), still = j.kind === 'fixed';
    const row = h('tr', {class: still ? 'muted' : null, ...pickable(() => ctx.pick({joint: j.name})), title: j.prim},
      h('td', {class: 'mono'}, level === 'fail' || level === 'close' ? sign(level === 'fail' ? 'FAIL' : 'PASS',
        level === 'fail' ? 'a measurement of this joint failed' : 'close to a limit') : null, ' ', j.name),
      h('td', {}, j.kind, j.d6 ? h('div', {class: 'muted'}, `axis of ${j.d6}`) : null),
      h('td', {class: 'mono'}, moves, h('div', {class: 'muted'}, `on ${on}`)),
      h('td', {class: 'num'}, still ? '' : limitsText(j)),
      h('td', {class: 'num'}, still ? '' : position(j, j.rest)),
      h('td', {}, still ? '' : driveText(j)),
      h('td', {class: 'num'}, still ? '' : speedLimit(j)),
      h('td', {class: 'num'}, carriedText(j), j.lever !== null ? h('div', {class: 'muted'}, leverText(j)) : null),
      h('td', {class: 'num'}, loadText(j)),
      h('td', {class: 'mono'}, j.mimic ? `${j.mimic.leader} × ${number(j.mimic.ratio)}` : ''));
    rows.set(`joint ${j.name}`, row);
    return row;
  });
  // Which joints the checks test: the same sets as the plan (plan.py), from inspect.
  const filters = [
    ['all', 'All', () => true],
    ['moving', 'Moving', j => j.kind !== 'fixed'],
    ['driven', 'Driven', j => j.driven],
    ['pushed', 'Pushed by PASSIVE', j => j.pushed],
    ['free', 'No limits', j => j.kind !== 'fixed' && !j.limited],
    ['follows', 'Follows another', j => j.mimic !== null],
    ['marked', 'Marked by the run', j => ['fail', 'close'].includes(ctx.level('joint', j.name))],
  ].filter(([name, , test]) => name === 'all' || d.joints.some(test));
  const showOnly = name => {
    const [, , test] = filters.find(f => f[0] === name);
    for (const j of d.joints) rows.get(`joint ${j.name}`).hidden = !test(j);
  };
  const first = filters[1] && filters[1][0] === 'moving' ? 'moving' : 'all';  // a CAD model can have as many fixed joints as others
  const filter = segments('Show the joints', filters.map(([name, label, test]) => [name, `${label} (${d.joints.filter(test).length})`]), first, showOnly);
  showOnly(first);

  const bodyRows = d.bodies.map(b => {
    const own = collidersOf.get(b.path) || [];
    const row = h('tr', {...pickable(() => ctx.pick({body: b.path})), title: b.path},
      h('td', {class: 'mono'}, b.name, b.path === d.root_body ? h('span', {class: 'muted'}, ' root') : null),
      h('td', {class: 'num'}, massText(b)),
      h('td', {class: 'num'}, b.density ? `${number(b.density)} kg/m³` : ''),
      h('td', {class: 'num'}, b.com ? `${b.com.map(millimetres).join(', ')} mm` : ''),
      h('td', {class: 'num'}, inertiaText(b)),
      h('td', {}, String(b.colliders), h('div', {class: 'muted'}, collidersText(own))));
    rows.set(`body ${b.path}`, row);
    return row;
  });

  const materials = [...colliders.reduce((found, p) => {
    const m = p.collider.material, key = m ? m.path : '';
    found.set(key, [key, m, (found.get(key) || [key, m, 0])[2] + 1]);
    return found;
  }, new Map()).values()];
  let marked = null;
  const table = (heads, body, look) => h('div', {class: 'wide'}, h('table', {class: look},
    h('thead', {}, h('tr', {}, heads.map(t => h('th', {}, t)))), h('tbody', {}, body)));
  const element = h('div', {class: 'work-tables', hidden: true},
    h('h2', {}, 'Joints', h('span', {class: 'muted'}, 'a click picks one')),
    h('div', {class: 'toolbar'}, filter.element),
    table(['Joint', ['Type ', wordMark('joint')], 'Moves', ['Limits ', labMark('radian')], 'Rest',
      ['Drive ', labMark('stiffness', 'k'), ' ', labMark('damping', 'd')], ['Speed limit ', labMark('speed')], 'Carries',
      ['Gravity load / max force ', labMark('torque')], ['Follows ', wordMark('mimic')]], jointRows, 'pickable'),
    h('p', {class: 'sub'}, 'The gravity load is the largest torque or force that gravity puts on the joint, from the mass it carries. '
      + 'It is the number PASSIVE starts its push from. The page shows it next to the drive\'s max force, and decides nothing from it.'),
    h('h2', {}, 'Bodies', h('span', {class: 'muted'}, 'the links')),
    table(['Body', 'Mass', ['Density ', labMark('mass')], ['Centre of mass ', labMark('centre-of-mass')], ['Inertia ', labMark('inertia')],
      ['Colliders ', labMark('colliders')]], bodyRows, 'pickable'),
    h('p', {class: 'sub'}, 'The centre of mass is in the body\'s frame. The inertia is the three principal moments. '
      + 'The density is the mass over the volume of the body\'s colliders as written, when they are closed: '
      + 'one density on most bodies can be the default material of a CAD tool.'),
    colliders.length ? [h('h2', {}, 'Physics materials', h('span', {class: 'muted'}, 'bound to the colliders, as the engines find them')),
      table(['Material', ['Static friction ', labMark('friction')], 'Dynamic friction', 'Restitution', 'Colliders'],
        materials.map(([path, m, count]) => h('tr', {},
          h('td', {class: 'mono'}, path || h('span', {class: 'muted'}, 'none')),
          ...(m ? [m.static_friction, m.dynamic_friction, m.restitution].map(v => h('td', {class: 'num'}, number(v)))
            : [h('td', {colspan: 3, class: 'muted'}, `the checks give it friction ${d.default_friction}, PhysX's default; `
              + 'Newton\'s own is 1.0 (docs/spec.md, section 1)')]),
          h('td', {class: 'num'}, count))))] : null,
    d.sites.length ? [h('h2', {}, 'Gripper sites'), table(['Site', 'Body', 'Max opening', 'Pad', 'Payload'],
      d.sites.map(s => h('tr', {}, h('td', {class: 'mono'}, s.name), h('td', {class: 'mono'}, names.get(s.body) || s.body || ''),
        h('td', {class: 'num'}, `${number(s.opening * 1000)} mm`), h('td', {class: 'num'}, `${number(s.pad * 1000)} mm`),
        h('td', {class: 'num'}, s.payload === null ? 'none' : `${number(s.payload)} kg`))))] : null);
  return {
    element,
    mark(key) {
      for (const [k, row] of rows) row.classList.toggle('picked', k === key);
      marked = rows.get(key);
      this.reveal();
    },
    reveal() { if (marked && !element.hidden) showRow(element, marked); },
  };
}

// A section of the panel on the right, with its values as pairs: [[label, value], ...], without the ones that are empty.
const pairs = found => h('dl', {class: 'facts'}, found.filter(([, value]) => value !== null && value !== '')
  .map(([label, value]) => [h('dt', {}, label), h('dd', {}, value)]));

function jointFacts(j, names) {
  const [moves, on] = bodiesOf(j, names);
  let share = null;
  if (j.drive && j.drive.max_force && j.gravity_load !== null) {
    const part = j.gravity_load / j.drive.max_force, filled = h('i');
    filled.style.width = `${Math.min(part, 1) * 100}%`;
    share = h('div', {class: 'share'}, h('div', {class: 'track'}, filled), `${Math.round(100 * part)} % of the max force`);
  }
  return [
    [['Type ', wordMark('joint')], j.d6 ? `${j.kind}, an axis of ${j.d6}` : j.kind],
    ['Moves', `${moves} on ${on}`],
    ...(j.kind === 'fixed' ? [] : [
      [['Limits ', labMark('radian')], limitsText(j)],
      ['Rest', position(j, j.rest)],
      [['Drive ', labMark('stiffness', 'k'), ' ', labMark('damping', 'd')], driveText(j)],
      [['Speed limit ', labMark('speed')], speedLimit(j)],
      ['Carries', [carriedText(j), leverText(j)].filter(Boolean).join(', ')],
      [['Gravity load ', labMark('torque')], j.gravity_load === null ? '' : h('span', {title: 'The largest torque or force that gravity puts on '
        + 'the joint, over the max force of its drive. The page decides nothing from it: the check TORQUE does'}, loadText(j), share)],
      [['Follows ', wordMark('mimic')], j.mimic ? `${j.mimic.leader} × ${number(j.mimic.ratio)}` : ''],
    ]),
  ];
}

function bodyFacts(b, root, own) {
  return [
    ['Body', b.path === root ? 'the root body' : ''],
    ['Mass', massText(b)],
    [['Density ', labMark('mass')], b.density ? h('span', {title: 'The mass over the volume of its colliders'}, `${number(b.density)} kg/m³`) : ''],
    [['Centre of mass ', labMark('centre-of-mass')], b.com ? h('span', {title: 'In the frame of the body'}, `${b.com.map(millimetres).join(', ')} mm`) : ''],
    [['Inertia ', labMark('inertia')], b.inertia ? h('span', {title: 'The three principal moments'}, inertiaText(b)) : inertiaText(b)],
    [['Colliders ', labMark('colliders')], [String(b.colliders), h('div', {class: 'muted'}, collidersText(own))]],
  ];
}

// What a wheeled robot's description says, or, without one, what describe-wheels would propose, and how to write it.
function wheelsSection(d) {
  // mobile: {drive, track, radius} and wheels, each {name, side, driven} and, in a proposal, spin
  const facts = (mobile, wheels) => pairs([
    ['Drive', mobile.drive],
    ['Track', `${number(mobile.track * 1000)} mm`],
    ['Wheel radius', `${number(mobile.radius * 1000)} mm`],
    ...[['left', 'On the left'], ['right', 'On the right'], ['centre', 'In the centre']].map(([side, label]) => {
      const here = wheels.filter(w => w.side === side);
      return [label, here.length ? here.map(w => h('div', {}, w.name, w.driven ? '' : ' · not driven', w.spin ? ` · spin ${w.spin}` : '')) : null];
    }),
  ]);
  if (d.wheeled) return [h('h3', {}, 'Wheels'), facts(d.wheeled, d.wheeled.wheels)];
  if (!d.derived_mobile) return null;
  const found = d.derived_mobile.mobile;
  return [h('h3', {}, 'Wheels'),
    banner('The asset has no SimReady_Metadata.mobile, so STAND, DRIVE, STRAFE, TURN and STEER do not run. '
      + (found ? 'proofmass-check proposes the description below from the wheel joints and colliders. '
        + 'Check it, then write it in a layer next to the asset and run the checks on that layer:' : 'It cannot propose one:'), true),
    found ? [
      facts(found, Object.entries(found.wheels).map(([name, w]) => ({name, ...w}))),
      h('div', {class: 'attributes'}, `proofmass-check describe-wheels "${d.file}" --write`)] : null,
    h('ul', {class: 'notes'}, d.derived_mobile.notes.map(n => h('li', {}, n)))];
}

// --- the page

// The USD file of a run, when it is not where the results name it: the page asks for it, and gives its inspection.
// The server takes only the run's own asset, by SHA-256, and remembers it for the asset's other runs.
function chooseUsd(request, run) {
  return new Promise(found => {
    const say = status();
    const input = h('input', {type: 'text', size: 90, placeholder: 'C:\\assets\\robot.usda', 'aria-label': 'The USD file of this run'});
    const open = async () => {
      if (!input.value.trim()) { say.say('Give the path of the file.', true); return; }
      say.say('Reading the file. A large stage can take a while.');
      try { found(await apiJson('/api/inspect', {...request, chosen: input.value})); } catch (e) { say.say(e.message, true); }
    };
    fill(main,
      h('h1', {}, 'Choose the USD file'),
      h('p', {}, `The results of ${run.asset} · ${run.engine} name this file, and it is not there:`),
      h('p', {class: 'mono'}, run.file),
      h('p', {class: 'sub'}, 'A relative path counts from the folder where this GUI started. The file is also not found when the asset '
        + 'moved, or when the run is from another computer.'),
      h('form', {class: 'toolbar', onsubmit: event => { event.preventDefault(); open(); }},
        input, browse(input, 'usd', say, 'Browse…', open), h('button', {class: 'primary go', type: 'submit'}, 'Open file')),
      say,
      h('p', {class: 'sub'}, 'The page opens it only when it is the asset of the run, by its SHA-256. The choice holds for every '
        + 'run of this asset until the GUI stops.'));
    input.focus();
  });
}

/* spec: {file, engine, variants, floor, run: [folder, run]}, what the page shows in that asset: {joint, prim, find, all, tab, look,
   tables}, and play: {check, subject, case} of a measurement, or {} for the replay of the whole run. */
async function inspectView(spec) {
  const mine = viewNumber;
  crumbs(['Inspect', null]);
  fill(main, h('h1', {}, 'Inspect'), h('p', {class: 'status'}, `Reading ${spec.file}. A large stage can take a while.`));
  const engine = spec.engine || PLANNED[0];
  let r = null;  // the run's details, when the inspector opened from a run
  if (spec.run) {
    try {
      r = await apiJson(`/api/run?folder=${encodeURIComponent(spec.run[0])}&run=${encodeURIComponent(spec.run[1])}`);
    } catch { /* the run's folder is not open any more: the page shows no results */ }
  }
  const request = {file: spec.file, engine, variants: spec.variants || [], floor: spec.floor !== false,
    sha256: r ? r.sha256 : null, layers_sha256: r ? r.layers_sha256 : null};
  let d;
  try {
    d = await apiJson('/api/inspect', request);
  } catch (e) {
    if (!r || e.status !== 404) throw e;
    if (mine !== viewNumber) return;
    d = await chooseUsd(request, r);
  }
  if (mine !== viewNumber) return;
  if (r) crumbs([`${r.asset} · ${r.engine}`, runHref(...spec.run)], ['Inspect', null]);
  else crumbs(['Inspect', null], [d.name, null]);
  const page = inspectorPage(spec, engine, d, r, () => mine === viewNumber);
  page.loadMeshes();  // not awaited: the replay reads at the same time
  await page.loadReplay();
}

// The page of an asset d, as inspect gives it, and of a run r of it, or null. alive() is false once the user has left.
function inspectorPage(spec, engine, d, r, alive) {
  const names = new Map(d.bodies.map(b => [b.path, b.name]));
  const jointOf = new Map(d.joints.map(j => [j.name, j]));
  const colliders = (d.prims || []).filter(p => p.collider);  // inspect of 0.15.0 and older gives no prims
  const collidersOf = new Map();
  for (const p of colliders) if (p.collider.body) collidersOf.set(p.collider.body, [...(collidersOf.get(p.collider.body) || []), p]);

  // What the run measured on a part. INERTIA measures bodies, the other checks joints and gripper sites, and a body and a
  // joint can have one name. What is on no joint and no body is of the asset.
  const measured = {asset: new Map([['', []]]), joint: new Map(), body: new Map()};
  for (const m of r ? r.measurements : []) {
    const kind = m.check === 'INERTIA' && m.subject ? 'body' : jointOf.has(m.subject) ? 'joint' : 'asset';
    const name = kind === 'asset' ? '' : m.subject;
    measured[kind].set(name, [...(measured[kind].get(name) || []), m]);
  }
  const of = (kind, name) => (kind === 'run' ? (r ? r.measurements : []) : measured[kind].get(name) || []);
  const margin = (kind, name) => of(kind, name).reduce((most, m) => (m.margin !== null && (most === null || m.margin > most) ? m.margin : most), null);
  const level = (kind, name) => {
    if (kind === 'run' ? !r : !of(kind, name).length) return null;
    if (kind === 'run' ? !r.passed : of(kind, name).some(m => !m.ok)) return 'fail';
    return margin(kind, name) >= CLOSE ? 'close' : 'pass';
  };
  const marks = Object.fromEntries(d.joints.map(j => [j.name, level('joint', j.name)]).filter(([, l]) => l === 'fail' || l === 'close'));

  // What the page shows goes into its address, without a new step in the history: back, forward and a reload show it again.
  let address = {joint: spec.joint, prim: spec.prim, find: spec.find, all: spec.all, tab: spec.tab, look: spec.look, tables: spec.tables,
    play: spec.play};
  const keepInAddress = changes => {
    if (!alive()) return;
    address = {...address, ...changes};
    const href = inspectHref({...spec, ...Object.fromEntries(Object.entries(address).map(([k, v]) => [k, v || undefined]))});
    if (location.hash !== href) history.replaceState(history.state, '', href);
  };

  // --- the part picked: {joint: name}, {body: path}, {prim: path}, or null for the asset

  let picked = null, player = null, viewer = null, tree = null;
  // The body that a prim is in, or null.
  const bodyAt = path => {
    for (let p = path || ''; p.includes('/'); p = p.slice(0, p.lastIndexOf('/'))) if (names.has(p)) return p;
    return null;
  };
  // from: 'tree' (it has marked its own row), or 'player' (the joint of its clip, which the address does not keep).
  function pick(what, from) {
    picked = what;
    const joint = what && what.joint ? jointOf.get(what.joint) : null;
    const path = joint ? joint.prim : what ? what.body || what.prim : null;
    const key = joint ? `joint ${joint.name}` : what && what.body ? `body ${what.body}` : what ? '' : 'run ';
    parts.mark(key);
    tables.mark(key);
    viewer.select(joint ? joint.name : null);
    viewer.selectBody(joint ? null : bodyAt(path));
    if (tree && from !== 'tree') tree.select(path);
    if (player) player.follow(joint ? joint.name : null);
    if (from !== 'player') keepInAddress({joint: joint ? joint.name : undefined, prim: joint ? undefined : path || undefined});
    drawPanel();
  }
  // A prim: the joint that it is, the body that it is, or itself.
  const ofPrim = path => {
    const joint = d.joints.find(j => j.prim === path);
    return joint ? {joint: joint.name} : names.has(path) ? {body: path} : {prim: path};
  };
  const pickAddress = () => {
    if (jointOf.has(address.joint)) pick({joint: address.joint});
    else if (address.prim && (d.prims || []).some(p => p.path === address.prim)) pick(ofPrim(address.prim));
    else return false;
    return true;
  };

  const ctx = {d, names, colliders, collidersOf, level, margin, pick};
  const parts = partList(ctx), tables = partTables(ctx);
  if (d.prims) tree = makePrimTree(d, prim => pick(ofPrim(prim.path), 'tree'), {all: spec.all, find: spec.find}, keepInAddress);

  // --- the left side

  const clips = h('div', {class: 'work-clips'}, h('p', {class: 'status'}, 'Reading the replay…'));
  const missingPrims = banner(`This inspection has no prims: the Python that ran inspect has proofmass-check ${d.tool.version}. `
    + 'Install the same version as the page in it.', true);
  const lists = {...parts.lists, prims: tree ? tree.element : missingPrims, ...(r && r.replay ? {clips} : {})};
  const labels = {joints: 'Joints', bodies: 'Bodies', prims: 'Prims', clips: 'Clips'};
  const find = h('input', {type: 'text', placeholder: 'Find by name', 'aria-label': 'Find a joint or a body by name',
    oninput: e => parts.filter(e.target.value)});
  let tab = null;
  const openTab = name => {
    tab = name;
    for (const [n, el] of Object.entries(lists)) el.hidden = n !== name;
    find.hidden = !parts.lists[name];
    parts.reveal();
    if (tree) tree.reveal();
  };
  const firstTab = lists[spec.tab] ? spec.tab : spec.play && lists.clips ? 'clips' : 'joints';
  const tabs = segments('What the left side lists', Object.keys(lists).map(n => [n, labels[n]]), firstTab,
    name => { openTab(name); keepInAddress({tab: name}); drawPanel(); });
  openTab(firstTab);

  // --- the right side

  // The run's measurements of a part. ▶ plays the clips of one.
  function resultsSection(kind, name) {
    if (!r) return null;
    const found = of(kind, name), scenarios = new Set(r.scenarios.map(s => s.id));
    const verdict = m => (scenarios.has(m.check) && m.limit === null ? 'MEASURED' : m.ok ? 'PASS' : 'FAIL');
    return [h('h3', {}, `In the ${r.engine} run`), found.length ? h('div', {class: 'results'}, found.slice(0, SHOWN_RESULTS).map(m => h('div', {class: 'one-result'},
      sign(verdict(m), verdict(m)),
      h('div', {}, h('span', {class: 'mono'}, m.check), ` ${m.quantity}`, m.case || (kind === 'asset' && m.subject)
        ? h('div', {class: 'muted'}, [kind === 'asset' ? m.subject : '', m.case].filter(Boolean).join(' · ')) : null),
      h('div', {class: 'mono result-value'}, `${m.shown_value} ${m.shown_unit}`,
        m.shown_limit === '' ? null : h('div', {class: 'muted'}, `${m.bound === 'min' ? '≥' : '≤'} ${m.shown_limit}`)),
      player && player.plays(m) ? h('button', {type: 'button', class: 'play', title: 'Play the clips of this measurement',
        'aria-label': `Play ${[m.check, m.subject, m.case].filter(Boolean).join(' ')}`, onclick: () => {
          keepInAddress({play: {check: m.check, subject: m.subject, case: m.case}});
          player.open(m);
        }}, '▶') : h('span'))),
    found.length > SHOWN_RESULTS ? h('p', {class: 'sub'}, `${found.length - SHOWN_RESULTS} more on `, h('a', {href: runHref(...spec.run)}, 'the page of the run'), '.') : null)
      : h('p', {class: 'muted'}, 'No check measured it.')];
  }

  // A check can fail on the whole asset, as DRIVE does, and then no joint has a mark.
  function outcome() {
    const failed = Object.keys(r.verdicts).filter(id => r.verdicts[id] === 'FAIL');
    const count = wanted => Object.values(marks).filter(l => l === wanted).length;
    return banner([`The run ${r.asset} · ${r.engine}: ${r.error ? 'stopped with an error' : failed.length ? `${failed.join(', ')} failed` : 'no check failed'}.`,
      count('fail') ? `In red: ${plural(count('fail'), 'joint')} with a measurement that failed.` : '',
      count('close') ? `In amber: ${plural(count('close'), 'joint')} that passed close to a limit.` : ''].filter(Boolean).join(' '), true);
  }

  function assetPanel() {
    const moving = d.joints.filter(j => j.kind !== 'fixed').length, sets = Object.entries(d.variant_sets);
    const chosen = Object.entries(d.variants).map(([k, v]) => `${k}=${v}`).join(' ');
    return [
      h('h2', {}, d.name), h('p', {class: 'sub mono'}, d.file),
      pairs([
        ['Bodies', String(d.bodies.length)],
        ['Moving joints', String(moving)],
        [['Articulation ', wordMark('articulation')], d.articulated ? 'yes' : 'no PhysicsArticulationRootAPI'],
        ['Base', d.world_fixed.length ? `fixed to the world by ${d.world_fixed.join(', ')}` : d.held ? 'not fixed to the world: the checks hold it' : 'free'],
        ['Floor', typeof d.floor === 'number' ? `at ${(d.floor * 1000).toFixed(1)} mm` : 'none'],
        ['Variants', sets.length ? `${chosen || 'none selected'}, of ${sets.map(([k, vs]) => `${k} (${vs.join(', ')})`).join('; ')}` : ''],
      ]),
      r ? outcome() : null,
      r && r.engine === 'newton' ? h('p', {class: 'sub'}, NEWTON_NOTE) : null,
      r && !PLANNED.includes(r.engine) ? banner(`The run is from ${r.engine}. This page has a plan for ${PLANNED.join(' and ')} only, `
        + `so the plan below is the one for ${engine}.`, true) : null,
      resultsSection('asset', ''),
      d.notes.length ? [h('h3', {}, 'Notes'), h('ul', {class: 'notes banner'}, d.notes.map(n => h('li', {}, n)))] : null,
      wheelsSection(d),
      h('h3', {}, `Plan for ${engine}`), h('p', {class: 'sub'}, EXPECTED_NOTE),
      h('div', {class: 'plan'}, d.plan.map(p => h('div', {class: p.runs ? null : 'muted', title: p.title}, h('span', {class: 'mono'}, p.id),
        h('div', {}, p.runs ? 'runs' : `N/A${p.reason ? `: ${p.reason}` : ''}`)))),
    ];
  }

  const panel = h('aside', {class: 'work-right', 'aria-label': 'The part picked'});
  // What the file writes is long, so it starts folded, except for the user who came from the tree of the prims.
  let unfolded = false;
  function drawPanel() {
    const joint = picked && picked.joint ? jointOf.get(picked.joint) : null;
    const body = picked && picked.body ? d.bodies.find(b => b.path === picked.body) : null;
    const path = joint ? joint.prim : picked && (picked.body || picked.prim);
    const usd = tree && path ? h('details', {open: unfolded || tab === 'prims' || !(joint || body), ontoggle: e => { unfolded = e.target.open; }},
      h('summary', {}, 'In the USD file'), tree.describe(path)) : null;
    if (!picked) fill(panel, assetPanel());
    else if (joint) fill(panel, h('h2', {}, joint.name), resultsSection('joint', joint.name), h('h3', {}, 'Joint'), pairs(jointFacts(joint, names)), usd);
    else if (body) fill(panel, h('h2', {}, body.name), resultsSection('body', body.name), h('h3', {}, 'Body'),
      pairs(bodyFacts(body, d.root_body, collidersOf.get(body.path) || [])), usd);
    else fill(panel, h('h2', {}, path.split('/').pop()), pairs([...tree.colliderFacts(path), ['In the body', names.get(bodyAt(path)) || '']]), usd);
    panel.scrollTop = 0;
  }

  // --- the middle

  // What the 3D view shows (docs/gui.md, section 6.6): the colliders, which the checks test, the render meshes,
  // which show what the asset looks like, or both, the colliders see-through.
  const LOOKS = [['colliders', 'Colliders'], ['both', 'Both'], ['render', 'Render meshes']];
  const look = LOOKS.some(([name]) => name === spec.look) ? spec.look : 'both';
  const looks = segments('Show in the 3D view', LOOKS, look,
    name => { viewer.setLook(name); keepInAddress({look: name === 'both' ? undefined : name}); });
  looks.element.hidden = true;
  looks.element.classList.add('looks');
  looks.element.setAttribute('title', 'Colliders are what the engine collides, which the checks test. Render meshes show what the asset '
    + 'looks like, and no check reads them.');
  const lookNote = h('span', {class: 'muted look-note'});
  const middle = segments('The middle of the page', [['view', '3D view'], ['tables', 'Tables']], spec.tables ? 'tables' : 'view',
    name => {
      tables.element.hidden = name !== 'tables';
      tables.reveal();
      if (player && name === 'tables') player.pause();
      keepInAddress({tables: name === 'tables' || undefined});
    });
  tables.element.hidden = !spec.tables;

  const canvas = h('canvas', {class: 'viewer', role: 'img', 'aria-label': `The colliders and joints of ${d.name} in 3D`});
  const dock = h('div', {class: 'work-dock', hidden: true});
  fill(main, h('div', {class: 'inspector'},
    h('div', {class: 'work-bar'},
      h('h1', {}, d.name),
      r ? h('a', {class: 'work-run', href: runHref(...spec.run), title: 'Open the page of the run'}, `${r.engine} run`) : null,
      r ? result(r) : null, r && r.engine === 'newton' ? h('span', {class: 'badge', title: NEWTON_NOTE}, 'experimental') : null,
      h('span', {class: 'seg', role: 'group', 'aria-label': 'The plan of an engine'}, PLANNED.map(e =>
        h('a', {class: e === engine ? 'on' : null, title: `What ${e} would run on this asset`,
          href: inspectHref({...spec, engine: e})}, `${e} plan`))),
      h('span', {class: 'grow'}), lookNote, looks.element, middle.element),
    h('aside', {class: 'work-left', 'aria-label': 'The parts of the asset'}, parts.asset, tabs.element, find, Object.values(lists)),
    h('div', {class: 'work-view'}, canvas,
      h('p', {class: 'view-help'}, 'Drag turns, Shift+drag moves, the wheel zooms, double-click resets. Click a joint to pick it.')),
    dock, panel, tables.element));
  viewer = makeViewer(canvas, d, marks, name => pick({joint: name}));
  viewer.setLook(look);
  if (!pickAddress()) pick(null, 'player');

  return {
    // The replay of the run, when it has one (docs/gui.md, section 6.11). The page reads replay.bin whole.
    async loadReplay() {
      const say = text => { fill(dock, banner(text, true)); dock.hidden = false; };
      if (!r || !r.replay) {
        if (spec.play) {
          say(r ? 'This run has no replay. Run it with --replay, or tick Replay in a new batch, to record one.'
            : 'The run of this replay is not open any more: open its folder again.');
        }
        return;
      }
      try {
        const res = await api(`/api/replay?folder=${encodeURIComponent(spec.run[0])}&run=${encodeURIComponent(spec.run[1])}`);
        const replay = parseReplay(await res.arrayBuffer());
        if (!alive()) return;
        player = makePlayer({replay, viewer, inspect: d, run: r, select: name => pick({joint: name}, 'player'), play: spec.play, alive});
        fill(dock, player.element);
        fill(clips, player.clips);
        dock.hidden = false;
        player.start();
        if (!pickAddress()) drawPanel();  // the user's own pick stays; the panel's results now have their ▶
      } catch (e) {
        if (!alive()) return;
        fill(clips, h('p', {class: 'empty'}, 'No clips.'));
        say(`The replay cannot be shown: ${e.message}`);
      }
    },

    // The render meshes of the inspection, from the server (inspect --render-meshes), drawn with WebGL (meshgl.js).
    async loadMeshes() {
      const given = d.render_meshes || {missing: 'the server gave no render meshes'};
      if (!given.id) { lookNote.textContent = `No render meshes: ${given.missing}.`; return; }
      if (!given.triangles) { lookNote.textContent = 'The asset has no render meshes: the view shows the colliders.'; return; }
      const count = `${given.triangles.toLocaleString('en')} triangles in ${given.meshes} render mesh${given.meshes === 1 ? '' : 'es'}`;
      lookNote.textContent = `Reading ${count}…`;
      try {
        const res = await api(`/api/render-meshes?id=${encodeURIComponent(given.id)}`);
        const meshes = parseRenderMeshes(await res.arrayBuffer());
        if (!alive()) return;
        const reason = viewer.setMeshes(meshes);
        if (reason) { lookNote.textContent = `The render meshes cannot be drawn: ${reason}.`; return; }
        looks.element.hidden = false;
        lookNote.textContent = '';
        looks.element.setAttribute('title', `${looks.element.getAttribute('title')} ${count}.`);
      } catch (e) {
        if (alive()) lookNote.textContent = `The render meshes cannot be shown: ${e.message}`;
      }
    },
  };
}
