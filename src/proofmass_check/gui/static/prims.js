// SPDX-FileCopyrightText: 2026 Paweł Kikta
// SPDX-License-Identifier: Apache-2.0
'use strict';
/* The prims of an asset's stage as the file writes them, in a tree beside the picked prim's schemas,
   attributes and relationships, as usdview shows them (docs/gui.md, section 6.5). It reads `prims`
   from inspect, and says what the checks read of a prim: a body, a joint, a collider and its physics
   material. It decides nothing.
   h(), fill(), number(), millimetres(), position() and driveText() are app.js's, labMark() and labOfAttribute() lab.js's. */

// A prim is a physics prim when its type, a schema or an attribute has one of these names.
const PHYSICS_NAME = /^(Physics|Physx|PhysX|Mjc|Newton)/;
const PHYSICS_ATTRIBUTE = /^(physics|physx|mjc|newton)/;

// d: what inspect gives. onPick(prim): a click on a prim in the tree. It gives {element, select(path)}:
// select() marks a prim picked elsewhere, in the 3D view or a table, and scrolls only the tree.
// shown: {all, find}, the switch and the search to start with. onShown({prim, find, all}): what the tree
// shows changed, for the page to keep in its address.
function makePrimTree(d, onPick, shown = {}, onShown = () => {}) {
  const prims = d.prims;
  const byPath = new Map(prims.map(p => [p.path, p]));
  const parentOf = path => path.slice(0, path.lastIndexOf('/')) || '/';
  const nameOf = path => path.slice(path.lastIndexOf('/') + 1);
  const depthOf = path => path.split('/').length - 2;
  const bodies = new Map(d.bodies.map(b => [b.path, b]));
  const jointsOf = new Map();
  for (const j of d.joints) jointsOf.set(j.prim, [...(jointsOf.get(j.prim) || []), j]);
  const bodyOf = path => {
    for (let p = path; p !== '/'; p = parentOf(p)) if (bodies.has(p)) return bodies.get(p);
    return null;
  };

  // The physics prims, and every prim above one, so that the tree still shows where each one is.
  const physical = new Set();
  for (const p of prims) {
    if (PHYSICS_NAME.test(p.type) || p.schemas.some(s => PHYSICS_NAME.test(s)) || p.collider
        || Object.keys(p.attributes).some(a => PHYSICS_ATTRIBUTE.test(a))) {
      for (let q = p.path; q !== '/' && !physical.has(q); q = parentOf(q)) physical.add(q);
    }
  }
  const tags = p => [
    bodies.has(p.path) ? (p.path === d.root_body ? 'root body' : 'body') : null,
    jointsOf.has(p.path) ? 'joint' : null,
    p.collider ? 'collider' : null,
    p.schemas.includes('PhysicsMaterialAPI') ? 'physics material' : null,
    p.schemas.includes('PhysicsArticulationRootAPI') ? 'articulation root' : null,
    p.type === 'PhysicsScene' ? 'scene' : null,
  ].filter(Boolean);

  let mode = shown.all ? 'all' : 'physics';
  let query = (shown.find || '').trim().toLowerCase();
  let selected = null;
  const told = () => onShown({prim: selected, find: search.value.trim(), all: mode === 'all'});
  // Folded at first: a prim with children that is not a physics prim, such as the looks of a render, and one
  // with more than FOLD_PAST children and no body or joint among them, such as the hulls of a convex
  // decomposition. LeKiwi's 80 joints in one scope stay open.
  const FOLD_PAST = 20;
  const childCount = new Map();
  const holdsParts = new Set();  // prims with a body or a joint among their children
  for (const p of prims) {
    const parent = parentOf(p.path);
    childCount.set(parent, (childCount.get(parent) || 0) + 1);
    if (bodies.has(p.path) || jointsOf.has(p.path)) holdsParts.add(parent);
  }
  const folded = new Set([...childCount]
    .filter(([path, n]) => !physical.has(path) || (n > FOLD_PAST && !holdsParts.has(path))).map(([path]) => path));
  const matches = p => nameOf(p.path).toLowerCase().includes(query) || p.type.toLowerCase().includes(query);

  const box = h('div', {class: 'tree', role: 'list', 'aria-label': 'The prims of the stage'});
  const side = h('div', {class: 'prim-panel'});
  const rowOf = new Map();

  function shownRows() {
    let shown = mode === 'physics' ? prims.filter(p => physical.has(p.path)) : prims;
    if (query) {
      const keep = new Set();
      for (const p of shown) {
        if (matches(p)) for (let q = p.path; q !== '/' && !keep.has(q); q = parentOf(q)) keep.add(q);
      }
      shown = shown.filter(p => keep.has(p.path));
    }
    const children = new Map();
    for (const p of shown) children.set(parentOf(p.path), (children.get(parentOf(p.path)) || 0) + 1);
    const rows = [];
    let under = null;  // a folded prim: its children are left out. Parents come before children.
    for (const p of shown) {
      if (under && p.path.startsWith(`${under}/`)) continue;
      under = null;
      const count = children.get(p.path) || 0;
      const open = Boolean(query) || !folded.has(p.path);
      rows.push({p, count, open});
      if (count && !open) under = p.path;
    }
    return rows;
  }

  function drawTree() {
    rowOf.clear();
    fill(box, shownRows().map(({p, count, open}) => {
      const row = h('div', {class: `prim${p.path === selected ? ' picked' : ''}`, role: 'listitem', tabindex: '0', title: p.path,
        onclick: () => choose(p.path, true),
        onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(p.path, true); } }},
      count ? h('button', {type: 'button', class: 'twist', 'aria-expanded': String(open),
        'aria-label': `${open ? 'Fold' : 'Unfold'} ${nameOf(p.path)}`, onclick: e => {
          e.stopPropagation();
          if (folded.has(p.path)) folded.delete(p.path); else folded.add(p.path);
          drawTree();
        }}, open ? '▾' : '▸') : h('span', {class: 'twist'}),
      h('span', {class: 'mono'}, nameOf(p.path)), ' ', h('span', {class: 'muted'}, p.type || 'no type'),
      tags(p).map(t => [' ', h('span', {class: 'badge'}, t)]));
      row.style.paddingLeft = `${depthOf(p.path) * 14 + 4}px`;  // not a style attribute: the page's CSP blocks those
      rowOf.set(p.path, row);
      return row;
    }));
    if (!rowOf.size) fill(box, h('p', {class: 'muted'}, 'No prim has this name or type.'));
  }

  // What the checks read of a prim, as [label, value] pairs.
  function facts(p) {
    const found = [];
    const body = bodies.get(p.path);
    if (body) {
      found.push(['Body', body.path === d.root_body ? `${body.name}, the root body` : body.name],
        ['Mass', body.mass === null ? 'the engine computes it' : `${number(body.mass)} kg`]);
      if (body.density) found.push(['Density', `${number(body.density)} kg/m³, from the mass and the volume of its colliders`]);
      if (body.com) found.push(['Centre of mass', `${body.com.map(millimetres).join(', ')} mm in the body's frame`]);
      if (body.inertia !== undefined) found.push(['Inertia', body.inertia === null ? 'the engine computes it'
        : `${body.inertia.map(number).join(', ')} kg m², principal moments`]);
      found.push(['Colliders', String(body.colliders)]);
    }
    for (const j of jointsOf.get(p.path) || []) {
      found.push(['Joint', `${j.name}, ${j.kind}${j.d6 ? `, an axis of ${j.d6}` : ''}`],
        ['Moves', `${bodies.get(j.body1)?.name || j.body1 || 'world'} on ${bodies.get(j.body0)?.name || j.body0 || 'world'}`]);
      if (j.kind !== 'fixed') {
        found.push(['Limits', `${position(j, j.lower)} to ${position(j, j.upper)}`], ['Drive', driveText(j)]);
      }
      if (j.mimic) found.push(['Follows', `${j.mimic.leader} × ${number(j.mimic.ratio)}`]);
    }
    if (p.collider) {
      const c = p.collider;
      const owner = c.body && bodies.get(c.body);
      const material = c.material;
      found.push(['Collider of', owner ? owner.name : c.body || 'no body: it stays where it is'],
        ['Shape', c.approximation ? `${p.type}, approximation ${c.approximation}` : p.type],
        ['Physics material', material
          ? h('span', {}, link(material.path), ` · static friction ${number(material.static_friction)}, dynamic `
            + `${number(material.dynamic_friction)}, restitution ${number(material.restitution)}`)
          : `none: the checks give it friction ${d.default_friction}, PhysX's default (Newton's own is 1.0)`]);
    } else if (!body) {
      const owner = bodyOf(p.path);
      if (owner) found.push(['In the body', owner.name]);
    }
    return found;
  }

  // A path that names a prim of the stage picks it; another one, such as a property, is text.
  const link = path => (byPath.has(path) ? h('a', {href: '#', onclick: e => { e.preventDefault(); choose(path, true); }}, path) : path);

  function drawPanel() {
    const p = byPath.get(selected);
    if (!p) {
      fill(side, h('p', {class: 'muted'}, 'Pick a prim to see its schemas, attributes and relationships as the file writes them.'));
      return;
    }
    const found = facts(p);
    const attributes = Object.entries(p.attributes);
    const relationships = Object.entries(p.relationships || {});
    fill(side,
      h('h3', {class: 'mono'}, nameOf(p.path)),
      h('p', {class: 'sub mono'}, p.path),
      h('p', {class: 'sub'}, p.type || 'no type', ' · ', p.schemas.length ? h('span', {class: 'mono'}, p.schemas.join(', ')) : 'no applied schemas'),
      found.length ? [h('h4', {}, 'What the checks read'),
        h('dl', {class: 'facts'}, found.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]))] : null,
      h('h4', {}, `Authored attributes (${attributes.length})`),
      attributes.length ? h('table', {class: 'attributes-table'}, h('tbody', {}, attributes.map(([k, v]) => {
        const entry = labOfAttribute(k, p.type);
        return h('tr', {}, h('td', {class: 'mono'}, k, entry ? [' ', labMark(entry)] : null), h('td', {class: 'mono'}, v));
      })))
        : h('p', {class: 'muted'}, 'none'),
      relationships.length ? [h('h4', {}, `Relationships (${relationships.length})`),
        h('table', {class: 'attributes-table'}, h('tbody', {}, relationships.map(([k, targets]) =>
          h('tr', {}, h('td', {class: 'mono'}, k), h('td', {class: 'mono'},
            targets.length ? targets.map((t, i) => [i ? ', ' : '', link(t)]) : 'no target')))))] : null);
  }

  // Marks a prim. From the tree (or a link in the panel), onPick tells the page; select() does not.
  function choose(path, fromTree) {
    const p = byPath.get(path);
    if (!p) return;
    if (mode === 'physics' && !physical.has(path)) { mode = 'all'; modeLinks(); }
    let unfolded = false;
    for (let q = parentOf(path); q !== '/'; q = parentOf(q)) unfolded = folded.delete(q) || unfolded;
    const before = rowOf.get(selected);
    selected = path;
    if (unfolded || !rowOf.has(path)) drawTree();
    else {
      if (before) before.classList.remove('picked');
      rowOf.get(path).classList.add('picked');
    }
    drawPanel();
    const row = rowOf.get(path);
    if (row) box.scrollTop = row.offsetTop - box.clientHeight / 2;  // the tree only, never the page
    told();
    if (fromTree) onPick(p);
  }

  const counts = {physics: physical.size, all: prims.length};
  const links = ['physics', 'all'].map(name => h('a', {href: '#', onclick: e => {
    e.preventDefault();
    mode = name;
    modeLinks();
    drawTree();
    told();
  }}, `${name === 'physics' ? 'Physics prims' : 'All prims'} (${counts[name]})`));
  const modeLinks = () => links.forEach((a, i) => a.classList.toggle('on', ['physics', 'all'][i] === mode));
  modeLinks();
  const search = h('input', {type: 'text', placeholder: 'Find a prim by name or type', 'aria-label': 'Find a prim by name or type',
    value: shown.find || '', oninput: e => { query = e.target.value.trim().toLowerCase(); drawTree(); told(); }});

  drawTree();
  drawPanel();
  const element = h('div', {class: 'usd'},
    h('div', {class: 'toolbar'}, h('span', {class: 'seg', role: 'group', 'aria-label': 'Show the prims'}, links), search),
    h('div', {class: 'usd-split'}, box, side));
  return {element, select: path => choose(path, false)};
}
