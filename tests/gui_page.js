// SPDX-FileCopyrightText: 2026 Paweł Kikta
// SPDX-License-Identifier: Apache-2.0
'use strict';
/* What the GUI's page does, run in Node without a browser: `node tests/gui_page.js <scenario>`, which
   test_gui_page.py calls for each scenario. The page's scripts run as they are, on a small stand-in for the
   DOM and for the server. It has no layout and no CSS, so how the page looks needs a real browser. */

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const STATIC = path.join(__dirname, '..', 'src', 'proofmass_check', 'gui', 'static');

class Node {}

class Element extends Node {
  constructor(tag) { super(); Object.assign(this, {tag, className: '', value: '', checked: false, disabled: false}); this.attrs = {}; this.children = []; this.listeners = {}; }
  setAttribute(name, value) { this.attrs[name] = value; if (name === 'disabled') this.disabled = true; }
  getAttribute(name) { return this.attrs[name] ?? null; }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  fire(name) { for (const run of this.listeners[name] || []) run({target: this, preventDefault() {}}); }
  click() { if (!this.disabled) this.fire('click'); }  // as a browser does: a disabled button takes no click
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  focus() {}
  get textContent() { return this.children.map(c => (c instanceof Node ? c.textContent : c)).join(''); }
  set textContent(text) { this.children = [String(text)]; }
  all() { return this.children.filter(c => c instanceof Node).flatMap(c => [c, ...c.all()]); }
}

/* Open the page at an address. server: {'/api/path': body => the answer, or an Error for a request that fails}.
   A path in `held` waits until release() is called, as a slow server. */
function open(hash, server) {
  const ids = {main: new Element('main'), crumbs: new Element('nav'), version: new Element('span')};
  const stored = new Map();
  const listeners = {};
  const page = {main: ids.main, asked: [], held: new Map()};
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
    return {ok: !failed, status: failed ? 400 : 200, statusText: '', json: async () => (failed ? {error: answer.message} : structuredClone(answer))};
  };
  const window = {addEventListener: (name, run) => (listeners[name] ||= []).push(run), scrollTo() {}};
  const context = vm.createContext({
    window, location, fetch, Node, URLSearchParams, setTimeout, clearTimeout, setInterval, clearInterval,
    document: {getElementById: id => ids[id], createElement: tag => new Element(tag), activeElement: null},
    sessionStorage: {getItem: k => stored.get(k) ?? null, setItem: (k, v) => stored.set(k, v), removeItem: k => stored.delete(k)},
  });
  const scripts = [...fs.readFileSync(path.join(STATIC, 'index.html'), 'utf8').matchAll(/<script src="([^"]+)"/g)];
  for (const [, name] of scripts) vm.runInContext(fs.readFileSync(path.join(STATIC, name), 'utf8'), context, {filename: name});
  return Object.assign(page, {
    settle: () => new Promise(go => setTimeout(go, 20)),  // every answer that is not held has come
    async go(to) { location.hash = to; await page.settle(); },
    hash: () => address,
    hold: name => page.held.set(name, []),
    release(name) { const waiting = page.held.get(name); page.held.delete(name); waiting.forEach(go => go()); },
    title: () => ids.main.all().find(e => e.tag === 'h1').textContent,
    banners: () => ids.main.all().filter(e => e.className.startsWith('banner')),
    button: text => ids.main.all().find(e => e.tag === 'button' && e.textContent.startsWith(text)),
    labelled: text => ids.main.all().find(e => (e.attrs['aria-label'] || '').startsWith(text)),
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
};

const name = process.argv[2];
if (!name) console.log(Object.keys(SCENARIOS).join('\n'));  // for test_gui_page.py
else SCENARIOS[name]().then(() => process.exit(0), e => { console.error(e); process.exit(1); });
