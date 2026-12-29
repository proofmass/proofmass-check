// SPDX-FileCopyrightText: 2026 Paweł Kikta
// SPDX-License-Identifier: Apache-2.0
'use strict';
/* What the GUI's page does, run in Node without a browser: `node tests/gui_page.js <scenario>`, which
   test_gui_page.py calls for each scenario. The page's scripts run as they are, on a small stand-in for the
   DOM and for the server. It has no layout and no CSS, and a canvas only remembers the text drawn on it, so how
   the page looks needs a real browser. */

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const STATIC = path.join(__dirname, '..', 'src', 'proofmass_check', 'gui', 'static');

class Node {}

let focused = null;  // the element that has the focus, and how it got it
const MATCHES = {  // the selectors the page uses
  '.scroll': e => e.className.split(' ').includes('scroll'),
  '[aria-label]': e => 'aria-label' in e.attrs,
  '.part': e => e.className.split(' ').includes('part'),
  'tr.picked': e => e.tag === 'tr' && e.className.split(' ').includes('picked'),
};

class Element extends Node {
  constructor(tag) {
    super();
    Object.assign(this, {tag, className: '', value: '', checked: false, disabled: false, hidden: false, clientWidth: 600, clientHeight: 300,
      attrs: {}, children: [], listeners: {}, style: {}, drawn: []});
  }
  setAttribute(name, value) { this.attrs[name] = value; if (name === 'disabled') this.disabled = true; }
  getAttribute(name) { return this.attrs[name] ?? null; }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  fire(name, more) {
    const event = {target: this, currentTarget: this, preventDefault() {}, stopPropagation() {}, ...more};
    for (const run of this.listeners[name] || []) run(event);
  }
  click() { if (!this.disabled) this.fire('click'); }  // as a browser does: a disabled button takes no click
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  prepend(...children) { this.children.unshift(...children); }
  focus(options) { focused = {element: this, options}; }
  scrollIntoView() {}
  getBoundingClientRect() { return {top: 0, bottom: 0, left: 0, right: 0}; }
  contains(other) { return other === this || this.all().includes(other); }
  querySelectorAll(selector) { return this.all().filter(MATCHES[selector]); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  get classList() {
    const toggle = (name, on) => {
      const names = new Set(this.className.split(' ').filter(Boolean));
      if (on ?? !names.has(name)) names.add(name); else names.delete(name);
      this.className = [...names].join(' ');
    };
    return {toggle, add: name => toggle(name, true), remove: name => toggle(name, false)};
  }
  // A 2D context that keeps its state, as a canvas does, and each text drawn with the alignment it had.
  getContext() {
    this.context ||= new Proxy({textAlign: 'start'}, {get: (now, name) => name in now ? now[name]
      : name === 'fillText' ? (words, x, y) => this.drawn.push({words, x, y, align: now.textAlign})
        : name === 'measureText' ? () => ({width: 10}) : () => {}});
    return this.context;
  }
  get textContent() { return this.children.map(c => (c instanceof Node ? c.textContent : c)).join(''); }
  set textContent(text) { this.children = [String(text)]; }
  all() { return this.children.filter(c => c instanceof Node).flatMap(c => [c, ...c.all()]); }
}

class Observer { observe() {} }

/* Open the page at an address. server: {'/api/path': body => the answer, an ArrayBuffer for a file, or an Error for
   a request that fails}. A path in `held` waits until release() is called, as a slow server. */
function open(hash, server) {
  const ids = {main: new Element('main'), crumbs: new Element('nav'), version: new Element('span')};
  const stored = new Map();
  const listeners = {};
  const page = {main: ids.main, asked: [], held: new Map(), frames: []};
  let address = hash;
  const location = {
    search: '?token=t',
    get hash() { return address; },
    set hash(to) { if (to !== address) { address = to; setTimeout(() => listeners.hashchange.forEach(run => run())); } },
  };
  const fetch = async (url, options) => {
    const name = url.split('?')[0];
    page.asked.push(name);
    const answer = (server[name] || (() => new Error(`no ${name} in this test`)))(options.body && JSON.parse(options.body));
    if (page.held.has(name)) await new Promise(go => page.held.get(name).push(go));
    const failed = answer instanceof Error;
    return {ok: !failed, status: failed ? 400 : 200, statusText: '', arrayBuffer: async () => answer,
      json: async () => (failed ? {error: answer.message} : structuredClone(answer))};
  };
  const window = {addEventListener: (name, run) => (listeners[name] ||= []).push(run), scrollTo() {}, devicePixelRatio: 1};
  const context = vm.createContext({
    window, location, fetch, Node, URLSearchParams, setTimeout, clearTimeout, setInterval, clearInterval,
    TextDecoder, ArrayBuffer, Uint8Array, Float32Array, DataView, IntersectionObserver: Observer, ResizeObserver: Observer,
    requestAnimationFrame: draw => page.frames.push(draw), cancelAnimationFrame() {}, getComputedStyle: () => ({getPropertyValue: () => '#888888'}),
    history: {state: null, replaceState: (_state, _title, to) => { address = to; }},
    document: {getElementById: id => ids[id], createElement: tag => new Element(tag),
      createElementNS: (_space, tag) => new Element(tag), addEventListener() {}, removeEventListener() {},
      get activeElement() { return focused && focused.element; }},
    sessionStorage: {getItem: k => stored.get(k) ?? null, setItem: (k, v) => stored.set(k, v), removeItem: k => stored.delete(k)},
  });
  const scripts = [...fs.readFileSync(path.join(STATIC, 'index.html'), 'utf8').matchAll(/<script src="([^"]+)"/g)];
  for (const [, name] of scripts) vm.runInContext(fs.readFileSync(path.join(STATIC, name), 'utf8'), context, {filename: name});
  return Object.assign(page, {
    settle: () => new Promise(go => setTimeout(go, 20)),  // every answer that is not held has come
    paint: () => page.frames.splice(0).forEach(draw => draw(0)),  // a browser does it by itself, here only a test does
    async go(to) { location.hash = to; await page.settle(); },
    hash: () => address,
    hold: name => page.held.set(name, []),
    release(name) { const waiting = page.held.get(name); page.held.delete(name); waiting.forEach(go => go()); },
    title: () => ids.main.all().find(e => e.tag === 'h1').textContent,
    banners: () => ids.main.all().filter(e => e.className.startsWith('banner')),
    button: text => ids.main.all().find(e => e.tag === 'button' && e.textContent.startsWith(text)),
    labelled: text => ids.main.all().find(e => (e.attrs['aria-label'] || '').startsWith(text)),
    row: text => ids.main.all().find(e => e.tag === 'tr' && e.attrs.tabindex && e.textContent.includes(text)),
    // The inspector: a name on its left side, one of its switches, and the panel on its right side.
    part: text => ids.main.all().find(e => e.className.split(' ').includes('part') && e.textContent.includes(text)),
    choose: text => ids.main.all().find(e => e.tag === 'a' && e.textContent === text).click(),
    panel: () => ids.main.all().find(e => e.className === 'work-right'),
    run: code => vm.runInContext(code, context),
    ticked: () => JSON.parse(vm.runInContext('JSON.stringify([...selected].map(refOf))', context)),
  });
}

// --- answers of the server

const run = (id, engine = 'physx') => ({id, asset: 'arm', engine, sha256: 'a'.repeat(64), layers_sha256: 'b'.repeat(64), variants: {},
  tool_version: '0.19.0', spec_version: '0.18', passed: true, error: null, seconds: 1, verdicts: {LOAD: 'PASS'}, details: {LOAD: ''}});
const folder = (id, ...runs) => ({id, name: id, path: `C:/${id}`, runs, problems: [], truncated: false});
const state = (folders = [], more = {}) => ({version: '0.19.0', spec_version: '0.18', checks: {}, folders, recent: [], can_pick: false,
  settings_problem: null, ...more});
const SETTINGS = {workspace: 'C:/ws', workspace_for_session: false, file: 'C:/gui.json', version: '0.19.0', profiles: [],
  engines: [{name: 'newton', needs: 'Newton', python: 'python', env: null}]};
const compared = differ_in => ({runs: [run('1.json'), run('2.json', 'newton')], same_asset: true, by_layers: true, same_spec: true,
  differ_in, checks: [], measurements: []});

// An arm of one joint, as inspect gives it, and its run in an engine, with a replay of two clips of the joint and
// one of the whole asset.
const POSE = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]];
const link = (name, more) => ({name, path: `/arm/${name}`, pose: POSE, mass: 1, density: null, com: null, inertia: null, colliders: 1, ...more});
const ARM = {name: 'arm', file: 'C:/arm.usda', sha256: 'a'.repeat(64), layers_sha256: 'b'.repeat(64), tool: {version: '0.19.0'},
  bodies: [link('base', {spheres: [{centre: [0, 0, 0], radius: 0.1}]}), link('fore')], root_body: '/arm/base', world_fixed: [], held: false,
  articulated: true, floor: 0, default_friction: 0.5, variants: {}, variant_sets: {}, plan: [], notes: [], sites: [], wheeled: null, derived_mobile: null,
  render_meshes: {missing: 'none in this test'},
  prims: ['/arm', '/arm/base', '/arm/fore', '/arm/elbow'].map(path => ({path, type: 'Xform', schemas: ['PhysicsRigidBodyAPI'], attributes: {}, relationships: {}})),
  joints: [{name: 'elbow', prim: '/arm/elbow', kind: 'revolute', body0: '/arm/base', body1: '/arm/fore', pivot: [0, 0, 0], direction: [0, 0, 1],
    lower: -1, upper: 1, rest: 0, limited: true, driven: true, pushed: false, drive: null, max_speed: null, mimic: null, d6: null,
    carried_mass: 1, carried_centre: null, lever: null, gravity_load: null}]};
const measured = (check, subject, ok) => ({check, subject, ok, case: '', quantity: 'error', margin: ok ? 0.1 : 2, bound: 'max', limit: 1,
  shown_value: '1', shown_unit: 'deg', shown_limit: '1'});
const details = (engine, more) => ({...run('1.json', engine), file: 'C:/arm.usda', layers: [], settings: {}, notes: [], checks: [], scenarios: [],
  measurements: [], replay: false, ...more});
const inspecting = `#/inspect/${encodeURIComponent('{"file":"C:/arm.usda","engine":"physx","run":["f1","1.json"]}')}`;
const inspected = more => ({'/api/state': () => state(), '/api/inspect': () => ARM, '/api/run': () => details('physx', more)});

/* A replay.bin of two frames a clip (docs/gui.md, section 5.5). The elbow has a force only where forces says so. */
function replayFile(clips) {
  const width = 1 + 7 * ARM.bodies.length + 1;
  const header = {engine: 'physx', bodies: ARM.bodies.map(b => b.path), joints: ['elbow'], clips: clips.map((c, i) => ({check: 'HOLD', subject: 'elbow',
    case: '', attempt: '', operation: 'settle', ok: true, floor: null, ...c, frames: 2, offset: 2 * width * i}))};
  let text = JSON.stringify(header);
  text += ' '.repeat((4 - (new TextEncoder().encode(text).length % 4)) % 4);
  const head = new TextEncoder().encode(text);
  const file = new ArrayBuffer(16 + head.length + 4 * 2 * width * clips.length);
  new Uint8Array(file).set(new TextEncoder().encode('PMREPLAY'));
  new DataView(file).setUint32(8, 2, true);
  new DataView(file).setUint32(12, head.length, true);
  new Uint8Array(file).set(head, 16);
  const values = new Float32Array(file, 16 + head.length);
  clips.forEach((c, i) => [0, 1].forEach(k => {
    values.set([k, ...ARM.bodies.flatMap(() => [0, 0, 0, 1, 0, 0, 0]), c.force ?? NaN], (2 * i + k) * width);
  }));
  return file;
}

const SCENARIOS = {
  async a_slow_page_does_not_draw_over_the_next() {
    const page = open('#/settings', {'/api/state': () => state(), '/api/batches': () => [], '/api/settings': () => SETTINGS});
    await page.settle();
    for (const slow of ['/api/batches', '/api/state']) {  // a view's own request, and the one before every view
      page.hold(slow);
      await page.go('#/');
      const late = page.held.get(slow);
      page.held.delete(slow);
      await page.go('#/settings');
      assert.equal(page.title(), 'Settings');
      late.forEach(go => go());
      await page.settle();
      assert.equal(page.title(), 'Settings', `the answer of ${slow} drew the page the user had left`);
    }
  },

  async an_error_of_a_page_the_user_left_is_not_shown() {
    const page = open('#/settings', {'/api/state': () => state(), '/api/batches': () => new Error('too late'), '/api/settings': () => SETTINGS});
    await page.settle();
    page.hold('/api/batches');
    await page.go('#/');
    await page.go('#/settings');
    page.release('/api/batches');
    await page.settle();
    assert.equal(page.title(), 'Settings');
  },

  async the_settings_show_the_version_of_an_engine() {
    const answers = [
      {ok: true, text: 'proofmass-check 0.19.0 (spec 0.18)', engine_versions: {newton: '1.9.0', warp: '1.20.1'}, same_version: true, version: '0.19.0'},
      {ok: false, text: 'proofmass-check 0.19.0 (spec 0.18), but this Python has no newton', engine_versions: {}, same_version: true, version: '0.19.0'}];
    const page = open('#/settings', {'/api/state': () => state(), '/api/settings': () => SETTINGS, '/api/check-python': () => answers.shift()});
    const said = () => page.main.all().filter(e => e.className.startsWith('status')).map(e => [e.className, e.textContent]).filter(([, text]) => text);
    await page.settle();
    assert.deepEqual(said(), [['status', '✓ newton 1.9.0 · warp 1.20.1 · proofmass-check 0.19.0 (spec 0.18)']]);  // without a click
    page.button('Test').click();
    await page.settle();
    assert.deepEqual(said()[0], ['status err', '✕ proofmass-check 0.19.0 (spec 0.18), but this Python has no newton']);
  },

  async ticks_of_a_closed_folder_go() {
    let folders = [folder('f1', run('1.json')), folder('f2', run('2.json'))];
    const page = open('#/f/f1', {
      '/api/state': () => state(folders),
      '/api/batches': () => [],
      '/api/close': body => { folders = folders.filter(f => f.id !== body.folder); return state(folders); },
    });
    await page.settle();
    for (const at of ['#/f/f1', '#/f/f2']) {
      await page.go(at);
      const box = page.labelled('Tick arm');
      box.checked = true;
      box.fire('change');
    }
    assert.deepEqual(page.ticked(), [['f1', '1.json'], ['f2', '2.json']]);
    await page.go('#/');
    page.button('Close').click();  // the first folder of the list, f1
    await page.settle();
    assert.deepEqual(page.ticked(), [['f2', '2.json']]);
    await page.go('#/f/f2');
    assert.equal(page.button('Compare ticked').textContent, 'Compare ticked runs (1)');
  },

  async a_second_click_does_not_start_a_second_batch() {
    let answer = new Error('newton: no file python');
    const page = open('#/new', {'/api/state': () => state(), '/api/settings': () => SETTINGS, '/api/batches': () => answer});
    await page.settle();
    const started = () => page.asked.filter(name => name === '/api/batches').length;
    page.button('Start the batch').click();
    page.button('Start the batch').click();
    await page.settle();
    assert.equal(started(), 1);
    answer = {id: 'made'};  // the first one failed and said why: the button works again
    page.button('Start the batch').click();
    page.button('Start the batch').click();
    await page.settle();
    assert.equal(started(), 2);
    assert.equal(page.hash(), '#/b/made');
  },

  async names_that_differ_only_in_case_are_the_same_name() {
    const files = ['a/Robot.usda', 'b/robot.usda', 'c/arm.usda'].map(name => ({name, path: `C:/${name}`, size: 1}));
    const page = open('#/new', {'/api/state': () => state(), '/api/settings': () => SETTINGS, '/api/usd-files': () => ({root: 'C:/', files})});
    await page.settle();
    page.main.all().find(e => e.tag === 'form').fire('submit');
    await page.settle();
    assert.equal(page.banners().length, 0);
    page.button('Tick the files shown').click();
    assert.match(page.banners()[0].textContent, /same name: Robot, robot\./);
  },

  async a_comparison_says_what_else_differs() {
    let differ_in = ['the engine'];
    const page = open('#/', {'/api/state': () => state(), '/api/batches': () => [], '/api/compare': () => compared(differ_in)});
    const found = async () => {
      await page.go('#/');
      await page.go(`#/compare/${encodeURIComponent('[["f1","1.json"],["f1","2.json"]]')}`);
      return page.banners().filter(b => /differ/.test(b.textContent) && !/Newton/.test(b.textContent));
    };
    assert.deepEqual(await found(), []);  // PhysX and Newton: the usual comparison
    differ_in = ['the variants'];
    const [one] = await found();
    assert.equal(one.textContent, 'The runs differ in the variants.');
    assert.equal(one.className, 'banner info');
    differ_in = ['the engine', 'the variants'];
    const [two] = await found();
    assert.match(two.textContent, /^More than one thing differs between the runs: the engine, the variants\./);
    assert.equal(two.className, 'banner');
  },

  async a_settings_file_that_cannot_be_read_is_shown() {
    const page = open('#/', {'/api/state': () => state([], {settings_problem: 'The settings file cannot be read'}),
      '/api/batches': () => [], '/api/settings': () => SETTINGS});
    for (const at of ['#/', '#/settings', '#/new']) {
      await page.go(at);
      assert.equal(page.banners()[0]?.textContent, 'The settings file cannot be read', at);
    }
  },

  async the_home_page_opens_at_its_top_and_counts_the_batches() {
    let count = 31;
    const batch = i => ({id: `b${i}`, name: `b${i}`, created: '', state: 'done', engines: [], assets: [], runs: [], path: `C:/b${i}`});
    const page = open('#/', {'/api/state': () => state(), '/api/batches': () => Array.from({length: count}, (_, i) => batch(i))});
    await page.settle();
    assert.equal(focused.options?.preventScroll, true);  // the field is below the batches
    assert.match(page.main.textContent, /The 30 newest of 31 batches/);
    count = 30;
    await page.go('#/x');
    await page.go('#/');
    assert.doesNotMatch(page.main.textContent, /newest of/);
  },

  async a_batch_with_no_name_takes_that_of_its_assets() {
    const files = ['a/arm.usda', 'b/hand.v2.usda'].map(name => ({name, path: `C:/${name}`, size: 1}));
    const names = [];
    const page = open('#/new', {'/api/state': () => state(), '/api/settings': () => SETTINGS, '/api/usd-files': () => ({root: 'C:/', files}),
      '/api/batches': body => { names.push(body.name); return new Error('not in this test'); }});
    await page.settle();
    page.main.all().find(e => e.tag === 'form').fire('submit');
    await page.settle();
    const start = async () => { page.button('Start the batch').click(); await page.settle(); };
    page.button('Tick the files shown').click();
    await start();
    page.labelled('The name of the batch').value = 'nightly';
    await start();
    assert.deepEqual(names, ['arm and 1 more', 'nightly']);
  },

  async a_comparison_marks_settings_that_are_not_the_specs() {
    const answer = compared(['the engine']);
    answer.runs[1].settings_differ = true;
    const page = open(`#/compare/${encodeURIComponent('[["f1","1.json"],["f1","2.json"]]')}`, {'/api/state': () => state([folder('f1'), folder('f2')]),
      '/api/compare': () => answer, '/api/pair': () => ({pairs: [{a: '1.json', b: '2.json', comparison: answer}], only_a: [], only_b: []})});
    for (const at of [page.hash(), '#/pair/f1/f2']) {
      await page.go(at);
      assert.ok(page.banners().some(b => b.textContent.startsWith('Some runs have settings that differ from the spec.')), at);
      assert.equal(page.main.all().filter(e => e.className === 'badge' && e.textContent === 'settings').length, 1, at);
    }
  },

  async the_inspector_says_what_the_run_failed() {
    let more = {passed: false, verdicts: {HOLD: 'PASS', DRIVE: 'FAIL'}, measurements: [measured('DRIVE', '', false), measured('HOLD', 'elbow', true)]};
    const page = open(inspecting, {...inspected(), '/api/run': () => details('mujoco', more)});
    const banner = async start => {
      await page.go('#/x');
      await page.go(inspecting);
      return page.banners().map(b => b.textContent).find(text => text.startsWith(start));
    };
    assert.equal(await banner('The run arm'), 'The run arm · mujoco: DRIVE failed.');  // on the whole asset, so no joint has its mark
    assert.deepEqual(['arm', 'elbow'].map(name => page.part(name).textContent[0]), ['✕', '✓']);
    assert.match(await banner('The run is from'), /^The run is from mujoco\. .* the one for physx\.$/);
    more = {passed: false, verdicts: {HOLD: 'FAIL'}, measurements: [measured('LOAD', '', true), measured('HOLD', 'elbow', false)]};
    assert.match(await banner('The run arm'), /: HOLD failed\. In red: 1 joint with a measurement that failed\.$/);
    assert.equal(page.part('elbow').textContent, '✕elbow200%');
    assert.equal(page.part('arm').textContent, '✕arm200%');  // the row of the asset is of the whole run
    more = {verdicts: {HOLD: 'PASS'}, measurements: [{...measured('HOLD', 'elbow', true), margin: 0.95}]};
    assert.match(await banner('The run arm'), /: no check failed\. In amber: 1 joint that passed close to a limit\.$/);
    more = {verdicts: {}, error: 'the engine stopped'};
    assert.match(await banner('The run arm'), /: stopped with an error\.$/);
  },

  async the_panel_shows_what_the_run_measured_on_the_part_picked() {
    // A joint and a body of one name: INERTIA measures the body, the other checks the joint.
    const same = {...ARM, bodies: ARM.bodies.map(b => (b.name === 'fore' ? {...b, name: 'elbow'} : b))};
    const measurements = [measured('DRIVE', '', false), measured('GRIP', 'tool', true), measured('INERTIA', 'elbow', false), measured('HOLD', 'elbow', true)];
    const page = open(inspecting, {...inspected({verdicts: {}, measurements}), '/api/inspect': () => same});
    await page.settle();
    const checks = () => page.panel().all().filter(e => e.className === 'one-result').map(e => e.textContent.match(/[A-Z]{3,}/)[0]);
    assert.deepEqual(checks(), ['DRIVE', 'GRIP']);  // nothing picked: what is on no joint and no body
    page.part('elbow').click();
    assert.deepEqual(checks(), ['HOLD']);
    assert.match(page.panel().textContent, /Limits \?-57\.3 deg to 57\.3 deg/);
    page.main.all().find(e => e.className === 'part' && e.attrs.title === '/arm/fore').click();
    assert.deepEqual(checks(), ['INERTIA']);
    page.part('arm').click();
    assert.deepEqual(checks(), ['DRIVE', 'GRIP']);
  },

  async a_drive_of_type_acceleration_has_units_of_its_own() {
    const drive = {stiffness: 100, damping: 5, max_force: 20, kind: 'position', mode: 'acceleration', target_position: 0, target_velocity: 0};
    let joint = {drive};
    const page = open(inspecting, {...inspected(), '/api/inspect': () => ({...ARM, joints: [{...ARM.joints[0], ...joint}]})});
    const says = async () => {
      await page.go('#/x');
      await page.go(inspecting);
      page.part('elbow').click();
      assert.ok(page.row('elbow').textContent.includes(page.panel().textContent.match(/k 100.*(N m|N)(?=Phys|target)/)[0]));  // the table too
      return page.panel().textContent.match(/k 100.*? · max 20 (N m|N)(?=target)/)[0];
    };
    // The spring gives rad/s² for each rad, or m/s² for each m. The max force is still a torque or a force.
    assert.equal(await says(), 'k 100 1/s² · d 5 1/s · max 20 N m');
    joint = {drive, kind: 'prismatic'};
    assert.equal(await says(), 'k 100 1/s² · d 5 1/s · max 20 N');
    joint = {drive: {...drive, mode: 'force'}};
    assert.equal(await says(), 'k 100 N m/rad · d 5 N m s/rad · max 20 N m');
    joint = {drive: {...drive, mode: 'force'}, kind: 'prismatic'};
    assert.equal(await says(), 'k 100 N/m · d 5 N s/m · max 20 N');
  },

  async the_rows_of_the_inspector_take_the_keyboard() {
    const page = open(inspecting, inspected());
    await page.settle();
    const picked = found => found.className.includes('picked');
    for (const elbow of [() => page.part('elbow'), () => page.row('elbow')]) {  // on the left side, and in the tables
      page.part('arm').click();
      elbow().fire('keydown', {key: ' '});  // Space plays and pauses the replay
      assert.ok(!picked(elbow()));
      elbow().fire('keydown', {key: 'Enter'});
      assert.ok(picked(page.part('elbow')) && picked(page.row('elbow')));
    }
    const body = page.main.all().filter(e => e.tag === 'tr' && e.attrs.title === '/arm/fore')[0];
    assert.equal(body.attrs.tabindex, '0');
    body.fire('keydown', {key: 'Enter'});
    assert.ok(picked(body) && picked(page.part('fore')) && !picked(page.row('elbow')));
  },

  async the_inspector_lists_the_wheels_by_side() {
    const wheels = [['front_left', 'left', true], ['front_right', 'right', true], ['caster', 'centre', false]].map(([name, side, driven]) => ({name, side, driven}));
    let more = {wheeled: {drive: 'differential', radius: 0.05, track: 0.3, axle_centre: [0, 0, 0.05], wheels}};
    const page = open(inspecting, {...inspected(), '/api/inspect': () => ({...ARM, ...more})});
    await page.settle();
    assert.match(page.panel().textContent, /Drivedifferential.*300 mm.*50 mm.*On the leftfront_leftOn the rightfront_rightIn the centrecaster · not driven/);
    const mobile = {drive: 'differential', radius: 0.05, track: 0.3, wheels: {left: {side: 'left', driven: true, spin: -1}}};
    more = {derived_mobile: {mobile, notes: ['one wheel']}};
    await page.go('#/x');
    await page.go(inspecting);
    assert.match(page.panel().textContent, /proposes the description below.*On the leftleft · spin -1proofmass-check describe-wheels "C:\/arm\.usda" --writeone wheel/);
  },

  async the_inspector_finds_and_filters_its_joints() {
    const loose = {...ARM.joints[0], name: 'wheel', prim: '/arm/wheel', limited: false, driven: false}, still = {...loose, name: 'weld', kind: 'fixed'};
    const page = open(inspecting, {...inspected(), '/api/inspect': () => ({...ARM, joints: [{...ARM.joints[0], drive: {kind: 'position'}}, loose, still]})});
    await page.settle();
    const shown = found => ['elbow', 'wheel', 'weld'].filter(name => !found(name).hidden);
    const find = page.labelled('Find a joint or a body by name');
    find.value = 'WHE';
    find.fire('input');
    assert.deepEqual(shown(page.part), ['wheel']);
    assert.ok(!page.part('arm').hidden);  // the asset stays
    find.value = '';
    find.fire('input');
    assert.deepEqual(shown(page.part), ['elbow', 'wheel', 'weld']);
    assert.deepEqual(shown(page.row), ['elbow', 'wheel']);  // the table starts without the fixed joints
    page.choose('Driven (1)');
    assert.deepEqual(shown(page.row), ['elbow']);
    page.choose('All (3)');
    assert.deepEqual(shown(page.row), ['elbow', 'wheel', 'weld']);
  },

  async the_address_keeps_what_the_inspector_shows() {
    const page = open(inspecting, inspected());
    await page.settle();
    page.choose('Bodies');
    page.choose('Tables');
    page.part('elbow').click();
    const again = open(page.hash(), inspected());
    await again.settle();
    const on = label => again.labelled(label).children.find(e => e.className === 'on').textContent;
    assert.deepEqual([on('What the left side lists'), on('The middle of the page')], ['Bodies', 'Tables']);
    const list = name => again.labelled(name);
    assert.ok(list('The joints').hidden && !list('The bodies').hidden);
    assert.ok(!again.main.all().find(e => e.className === 'work-tables').hidden);
    assert.match(again.panel().textContent, /^elbow/);
  },

  async the_next_clip_is_the_next_one_in_the_list() {
    const file = replayFile([{case: 'a', ok: false}, {case: 'b'}, {case: 'c', ok: false}]);
    const page = open(inspecting, {...inspected({replay: true}), '/api/replay': () => file});
    await page.settle();
    const now = () => page.main.all().find(e => e.className === 'clip-title').textContent.slice(-1);
    const click = text => page.main.all().find(e => e.tag === 'a' && e.textContent.startsWith(text)).click();
    assert.equal(now(), 'a');
    page.labelled('Next clip').click();
    assert.equal(now(), 'b');
    click('Not ok');  // b is not in this list: its neighbours are
    page.labelled('Next clip').click();
    assert.equal(now(), 'c');
    page.labelled('Next clip').click();
    assert.equal(now(), 'c');
    page.labelled('Previous clip').click();
    assert.equal(now(), 'a');
    const row = page.main.all().filter(e => e.tag === 'tr' && e.attrs.title === 'settle: play this clip')[1];
    row.focus();
    row.fire('keydown', {key: 'Enter'});
    assert.equal(now(), 'c');
    assert.ok(focused.element !== row && focused.element.className === 'picked');  // the list is drawn again
  },

  async a_measurement_of_the_panel_plays_its_clips() {
    const file = replayFile([{case: 'a', ok: false}, {check: 'DRIVE', subject: ''}, {check: 'STAND', subject: ''}]);
    const measurements = [measured('DRIVE', '', false), measured('LOAD', '', true), measured('STAND', '', true)];
    const server = {...inspected({replay: true, verdicts: {}, measurements}), '/api/replay': () => file};
    const page = open(inspecting, server);
    await page.settle();
    const now = at => at.main.all().find(e => e.className === 'clip-title').textContent.trim();
    assert.match(now(page), /HOLD · elbow · a$/);
    page.part('arm').click();
    const plays = page.panel().all().filter(e => e.className === 'play').map(e => e.attrs['aria-label']);
    assert.deepEqual(plays, ['Play DRIVE', 'Play STAND']);  // LOAD runs no step, so the replay has no clip of it
    page.labelled('Play STAND').click();
    assert.match(now(page), /STAND$/);
    assert.match(page.panel().textContent, /^arm/);  // a clip of the whole asset leaves the pick
    page.choose('Of STAND (1)');
    const again = open(page.hash(), server);
    await again.settle();
    assert.match(now(again), /STAND$/);
  },

  async a_reload_keeps_the_prim_picked_beside_a_replay() {
    const file = replayFile([{case: 'a', force: 2}]);
    const server = {...inspected({replay: true}), '/api/replay': () => file};
    const row = (page, path) => page.main.all().find(e => e.tag === 'tr' && e.attrs.title === path);
    const picked = (page, path) => row(page, path).className.includes('picked');
    const page = open(inspecting, server);
    await page.settle();
    assert.ok(picked(page, '/arm/elbow'));  // no pick yet: the joint of the first clip
    row(page, '/arm/fore').click();
    assert.match(decodeURIComponent(page.hash()), /"prim":"\/arm\/fore"/);
    const again = open(page.hash(), server);
    await again.settle();
    assert.ok(picked(again, '/arm/fore') && !picked(again, '/arm/elbow'));
  },

  async a_note_after_a_chart_is_not_cut_off() {
    const file = replayFile([{case: 'a', force: 2}, {case: 'b'}]);
    const page = open(inspecting, {...inspected({replay: true}), '/api/replay': () => file});
    await page.settle();
    const chart = page.labelled('The force at the chosen joint');
    assert.ok(chart.drawn.some(t => t.words === '0 s'));  // the chart of the first clip
    page.labelled('Next clip').click();
    const {words, align} = chart.drawn.at(-1);
    assert.deepEqual({words, align}, {words: 'The engine gave no force for this joint.', align: 'left'});
  },

  async the_lab_opens_each_entry_and_goes_on_to_the_next() {
    const page = open('#/lab', {'/api/state': () => state([], {checks: {HOLD: 'holds the rest pose'}})});
    await page.settle();
    assert.equal(page.title(), 'Lab');
    const links = () => page.main.all().filter(e => e.tag === 'a').map(e => [e.attrs.href, e.textContent]);
    const [words, ...entries] = links();
    assert.deepEqual(words, ['#/lab/words', 'Words']);
    assert.deepEqual(entries.map(([, title]) => title), ['Radian', 'Mass and density', 'Torque', 'Centre of mass', 'Inertia', 'Stiffness',
      'Damping', 'Speed limit', 'Armature', 'Friction', 'Colliders', 'From a servo to a drive', 'Physics step']);
    for (const [i, [href, title]] of entries.entries()) {
      await page.go(href);
      assert.ok(page.title().startsWith(title));
      assert.doesNotMatch(page.main.textContent, /undefined|NaN|\[object/, title);
      // The entry starts with its picture from daily life, not with the unit.
      assert.ok(page.main.all().find(e => e.className === 'lab-plain').textContent.length > 100, title);
      assert.equal(links().some(([to, text]) => text.startsWith('Next: ') && to === entries[i + 1]?.[0]), i + 1 < entries.length);
      for (const link of links().map(([to]) => to)) assert.ok(entries.some(([to]) => to === link), `${title}: no entry ${link}`);
    }
    await page.go('#/lab/stiffness');
    assert.match(page.main.textContent, /HOLDholds the rest pose/);
    await page.go('#/lab/no-such-entry');
    assert.equal(page.title(), 'Lab');
  },

  async the_words_of_the_lab_open_the_one_asked_for() {
    const page = open('#/lab/words/collider', {'/api/state': () => state()});
    await page.settle();
    assert.equal(page.title(), 'Words');
    const picked = () => page.main.all().filter(e => e.className === 'picked').map(e => e.children[0].textContent);
    assert.deepEqual(picked(), ['Collider']);
    assert.doesNotMatch(page.main.textContent, /undefined|\[object/);
    const words = JSON.parse(page.run('JSON.stringify(LAB_WORDS.flatMap(([, words]) => words))'));
    assert.equal(new Set(words.map(w => w.id)).size, words.length);
    const links = page.main.all().filter(e => e.tag === 'a').map(e => e.attrs.href);
    assert.deepEqual(links, words.filter(w => w.entry).map(w => `#/lab/${w.entry}`));
    for (const link of new Set(links)) {
      await page.go(link);
      assert.notEqual(page.title(), 'Lab', link);  // an entry that is not there gives the list
    }
    await page.go('#/lab/words');
    assert.equal(page.title(), 'Words');
    assert.deepEqual(picked(), []);
  },

  async a_drawing_of_the_lab_follows_its_sliders() {
    const page = open('#/lab/stiffness', {'/api/state': () => state()});
    await page.settle();
    const said = () => page.main.all().find(e => e.attrs.role === 'status').textContent;
    const move = (label, value) => page.labelled(label).fire('input', {target: {value: String(value)}});
    assert.match(said(), /^The arm rests 5\.59 deg below its target: 9\.76 N m \/ 100 N m\/rad = 0\.0976 rad\.$/);
    assert.match(page.main.textContent, /HOLD✓ sags, but at most 10 deg/);
    move('Stiffness', 0);  // the other end: 5 N m/rad
    assert.match(page.main.textContent, /HOLD✕ sags more than 10 deg/);
    move('Stiffness', 100);  // the end of a log slider: 2000 N m/rad
    assert.match(said(), /^The arm rests 0\.28 deg/);
    assert.match(page.main.textContent, /HOLD✓ within 0\.5 deg/);
    assert.equal(page.labelled('Stiffness').attrs['aria-valuetext'], '2,000 N m/rad');
    assert.equal(page.main.all().find(e => e.tag === 'svg').attrs['aria-label'], said());
    for (const entry of JSON.parse(page.run('JSON.stringify(LAB.map(e => e.id))'))) {  // no slider breaks a drawing at its ends
      await page.go(`#/lab/${entry}`);
      for (const input of page.main.all().filter(e => e.tag === 'input')) {
        for (const end of [input.attrs.min, input.attrs.max]) {
          input.fire('input', {target: {value: String(end)}});
          assert.doesNotMatch(page.main.textContent, /undefined|NaN|Infinity|∞/, `${entry}, ${input.attrs['aria-label']} at ${end}`);
          for (const e of page.main.all()) assert.doesNotMatch(Object.values(e.attrs).join(' '), /NaN|Infinity/, entry);
        }
      }
    }
  },

  async the_lab_calculates_the_physics() {
    const page = open('#/', {'/api/state': () => state(), '/api/batches': () => []});
    const compute = (id, values) => JSON.parse(page.run(`JSON.stringify(labEntry('${id}').figure.compute(${JSON.stringify(values)}))`));
    const near = (found, right, within = 1e-6) => assert.ok(Math.abs(found - right) <= within, `${found} is not ${right}`);
    near(compute('radian', {angle: 180, length: 0.5}).rad, Math.PI);
    near(compute('radian', {angle: 0.5, length: 0.5}).travel, 0.00436, 1e-5);
    near(compute('torque', {mass: 2, length: 0.5, raised: 0}).torque, 9.81);
    near(compute('torque', {mass: 2, length: 0.5, raised: 60}).torque, 9.81 / 2);
    near(compute('inertia', {mass: 2, length: 0.5, torque: 5}).acceleration, 10);
    const {sag} = compute('stiffness', {stiffness: 30, mass: 3, length: 0.8});
    near(30 * sag, 3 * 9.81 * 0.8 * Math.cos(sag));  // the spring balances the load
    // HOLD passes the arm up to a sag of 10 deg (rules.py: SAG_MAX tolerances).
    for (const [sagged, holds] of [[9.99, true], [10.01, false]]) {
      const stiffness = 2 * 9.81 * 0.5 * Math.cos(sagged * Math.PI / 180) / (sagged * Math.PI / 180);
      assert.equal(compute('stiffness', {stiffness, mass: 2, length: 0.5}).holds, holds);
    }

    near(compute('mass', {side: 10, density: 7850}).mass, 7.85);
    // The cart tips over when its centre of mass is above the lower wheel: 0.2 m to the side at any height.
    const {height, tips} = compute('centre-of-mass', {mass: 2, height: 0.5, tilt: 0});
    near(height, (4 * 0.1 + 2 * 0.5) / 6);
    near(0.2 * Math.cos(tips * Math.PI / 180), height * Math.sin(tips * Math.PI / 180));
    for (const [tilt, stands] of [[tips - 0.01, true], [tips + 0.01, false]]) {
      assert.equal(compute('centre-of-mass', {mass: 2, height: 0.5, tilt}).stands, stands);
    }
    near(compute('speed', {limit: 300, move: 60}).time, 0.2);
    near(compute('speed', {limit: 300, move: 60}).rpm, 50);
    near(compute('speed', {limit: 180, move: 60}).rad, Math.PI);
    // The angle where a block starts to slide does not depend on its mass.
    near(compute('friction', {friction: 0.5, slope: 20, mass: 2}).slides, 26.565, 1e-3);
    for (const mass of [0.1, 5]) {
      assert.ok(compute('friction', {friction: 0.5, slope: 26.5, mass}).stays);
      assert.ok(!compute('friction', {friction: 0.5, slope: 26.6, mass}).stays);
    }
    // The servo: the numbers that the entry works out by hand, and a load that is more than its torque.
    const servo = compute('servo', {stall: 30, sixty: 0.2, load: 1, sag: 3});
    near(servo.force, 2.943);
    near(servo.limit, 300);
    near(servo.stiffness, 18.7, 0.05);
    assert.ok(servo.holds && !compute('servo', {stall: 9, sixty: 0.2, load: 1, sag: 3}).holds);

    // The numbers that the entries on armature, colliders and the step work out by hand.
    const rotor = compute('armature', {rotor: 50, ratio: 100, mass: 2, length: 0.5});
    near(rotor.armature, 0.05);
    near(rotor.load, 0.2);
    near(rotor.share, 0.05 / 0.55);
    const wheel = compute('colliders', {corners: 32, radius: 50, speed: 0.5});
    near(wheel.flat, 9.8, 0.01);
    near(wheel.bump, 0.24, 0.001);
    assert.ok(wheel.kept && !compute('colliders', {corners: 33, radius: 50, speed: 0.5}).kept);  // two sides of 32 are 64 corners
    near(compute('colliders', {corners: 8, radius: 50, speed: 0.5}).bump, 3.8, 0.01);
    near(compute('step', {step: 1, stiffness: 100, inertia: 0.05}).longest, 44.7, 0.05);
    near(compute('step', {step: 1, stiffness: 100, inertia: 0.0005}).longest, 4.47, 0.005);
    // Just below the longest step the swing stays, and just above it grows.
    for (const [step, stays] of [[44.6, true], [44.9, false]]) {
      const found = compute('step', {step, stiffness: 100, inertia: 0.05});
      assert.equal(found.stays, stays);
      let [place, velocity, most] = [1, 0, 0];
      for (let i = 0; i < 2000; i += 1) {
        velocity -= 100 / 0.05 * place * step / 1000;
        place += velocity * step / 1000;
        most = Math.max(most, Math.abs(place));
      }
      assert.equal(most < 100, stays);
    }
    // A short step follows the exact motion.
    const fine = compute('step', {step: 0.5, stiffness: 100, inertia: 0.05});
    fine.places.forEach((place, i) => near(place, Math.cos(fine.speed * i * 0.0005), 0.05));

    // The formula of the drive's answer, against small steps of torque = stiffness x error - damping x speed:
    // too little damping, just enough, and too much.
    near(compute('damping', {damping: 3, stiffness: 100, inertia: 0.25}).least, 10);
    for (const damping of [0, 3, 10, 40]) {
      const [stiffness, inertia, step] = [100, 0.25, 1e-5];
      let [angle, speed, most] = [0, 0, 0];
      for (let i = 0; i < 150000; i += 1) {
        speed += step * (stiffness * (1 - angle) - damping * speed) / inertia;
        angle += step * speed;
        most = Math.max(most, angle);
      }
      const found = compute('damping', {damping, stiffness, inertia});
      near(found.read, 30 * angle, 0.01);  // deg, after 1.5 s
      near(found.past, Math.max(0, most - 1), 1e-3);
    }
  },

  async the_inspector_links_its_values_to_the_lab() {
    const attributes = {'physics:lowerLimit': '-57', 'drive:angular:physics:stiffness': '1.75', 'physics:axis': 'Z'};
    const material = {path: '/arm/rubber', static_friction: 0.9, dynamic_friction: 0.8, restitution: 0};
    const prims = [...ARM.prims.map(p => (p.path === '/arm/elbow' ? {...p, type: 'PhysicsRevoluteJoint', attributes} : p)),
      {...ARM.prims[0], path: '/arm/base/pad', type: 'Cube', collider: {body: '/arm/base', approximation: null, material}}];
    const page = open(inspecting, {...inspected(), '/api/inspect': () => ({...ARM, prims})});
    await page.settle();
    const marks = found => found.all().filter(e => e.className === 'why');
    const shown = found => marks(found).map(e => [e.attrs.href.replace('#/lab/', ''), e.textContent]);
    const tables = page.main.all().find(e => e.className === 'work-tables');
    assert.deepEqual(shown(tables), [['words/joint', '?'], ['radian', '?'], ['stiffness', 'k?'], ['damping', 'd?'], ['speed', '?'], ['torque', '?'],
      ['words/mimic', '?'], ['mass', '?'], ['centre-of-mass', '?'], ['inertia', '?'], ['colliders', '?'], ['friction', '?']]);
    assert.ok(marks(page.main).every(e => e.attrs.target === '_blank'));  // the inspector keeps its place
    assert.match(marks(tables)[2].attrs.title, /^Stiffness, N m\/rad\. How much torque/);
    assert.match(marks(tables)[0].attrs.title, /^Joint\. It connects two bodies/);
    assert.deepEqual(shown(page.panel()), [['words/articulation', '?']]);
    // The joint's own values, and then its prim's attributes: the limit and the stiffness have an entry, the axis has none.
    page.part('elbow').click();
    assert.deepEqual(shown(page.panel()), [['words/joint', '?'], ['radian', '?'], ['stiffness', 'k?'], ['damping', 'd?'], ['speed', '?'],
      ['radian', '?'], ['stiffness', '?']]);
    page.main.all().find(e => e.attrs.title === '/arm/base/pad').click();
    assert.deepEqual(shown(page.panel()), [['colliders', '?'], ['friction', '?']]);
    page.part('base').click();
    assert.deepEqual(shown(page.panel()), [['inertia', '?'], ['colliders', '?']]);
    page.run(`for (const e of LAB) labMark(e.id); for (const [, words] of LAB_WORDS) for (const w of words) wordMark(w.id)`);
    const of = (name, type) => page.run(`labOfAttribute('${name}', '${type}')`);
    assert.equal(of('physics:lowerLimit', 'PhysicsPrismaticJoint'), null);  // a length
    assert.equal(of('drive:linear:physics:targetPosition', 'PhysicsPrismaticJoint'), null);
    assert.equal(of('drive:linear:physics:damping', 'PhysicsPrismaticJoint'), 'damping');
    assert.equal(of('drive:rotX:physics:maxForce', 'PhysicsJoint'), 'torque');
    assert.equal(of('physics:diagonalInertia', 'Xform'), 'inertia');
    assert.equal(of('physics:mass', 'Xform'), 'mass');
    assert.equal(of('physics:centerOfMass', 'Xform'), 'centre-of-mass');
    for (const name of ['physxJoint:maxJointVelocity', 'physxJointAxis:angular:maxJointVelocity', 'newton:velocityLimit']) {
      assert.equal(of(name, 'PhysicsRevoluteJoint'), 'speed');
    }
    assert.equal(of('physics:dynamicFriction', 'Material'), 'friction');
    for (const name of ['newton:armature', 'mjc:armature', 'physxJoint:armature', 'physxJointAxis:angular:armature']) {
      assert.equal(of(name, 'PhysicsRevoluteJoint'), 'armature');
    }
    assert.equal(of('physics:approximation', 'Mesh'), 'colliders');
    assert.equal(of('physxConvexHullCollision:hullVertexLimit', 'Mesh'), 'colliders');
    for (const name of ['newton:timeStepsPerSecond', 'physxScene:timeStepsPerSecond']) assert.equal(of(name, 'PhysicsScene'), 'step');
    assert.equal(of('physxJoint:jointFriction', 'PhysicsRevoluteJoint'), null);  // the friction of a joint is another value
  },

  async the_limits_of_a_joint_do_not_cover_each_other() {
    // It turns by almost 180 deg each way, so its two limits are at the same place.
    const joints = [{...ARM.joints[0], lower: -3.14, upper: 3.14}];
    const page = open(inspecting, {...inspected(), '/api/inspect': () => ({...ARM, joints})});
    await page.settle();
    page.part('elbow').click();
    page.paint();
    const canvas = page.main.all().find(e => e.tag === 'canvas' && e.className === 'viewer');
    const label = start => canvas.drawn.findLast(t => t.words.startsWith(start));
    assert.ok(Math.abs(label('lower').x - label('upper').x) < 10);
    assert.ok(Math.abs(label('lower').y - label('upper').y) >= 14);
  },

  async cylinders_are_drawn_when_the_hulls_are_too_many() {
    const page = open('#/', {'/api/state': () => state(), '/api/batches': () => []});
    const triangles = count => page.run(`makeViewer(document.createElement('canvas'), {joints: [], sites: [], floor: null, bodies: [{path: '/b', name: 'b',
      pose: ${JSON.stringify(POSE)}, hulls: [{points: [[0, 0, 0], [1, 0, 0], [0, 1, 0]], triangles: Array(${count}).fill([0, 1, 2])}],
      cylinders: [{centre: [0, 0, 0], axis: [0, 0, 1], radius: 0.1, height: 0.1}]}]}, {}, () => {}).counts.triangles`);
    assert.equal(triangles(10), 10 + 64);
    assert.equal(triangles(100001), 64);  // the view then says: only spheres, cylinders and joints
  },
};

const name = process.argv[2];
if (!name) console.log(Object.keys(SCENARIOS).join('\n'));  // for test_gui_page.py
else SCENARIOS[name]().then(() => process.exit(0), e => { console.error(e); process.exit(1); });
