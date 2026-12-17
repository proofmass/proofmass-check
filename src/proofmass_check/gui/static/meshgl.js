// SPDX-FileCopyrightText: 2026 Paweł Kikta
// SPDX-License-Identifier: Apache-2.0
'use strict';
/* The render meshes of an asset in the 3D view, with WebGL 2 (docs/gui.md, section 6.6): what the asset
   looks like, which no check reads. A robot from CAD has hundreds of thousands of triangles, too many for
   the 2D canvas of viewer3d.js, which sorts and fills each one. Here the graphics card draws them, on a
   canvas that is never on the page: the 3D view copies it under its own drawing at each frame, so the
   colliders, joints and marks stay as viewer3d.js draws them.

   Each mesh is in the frame of the body it belongs to, so a replay moves it with its body. */

// The file of `inspect --render-meshes` (render_meshes.py): {header, points, triangles}.
function parseRenderMeshes(buffer) {
  const bytes = new Uint8Array(buffer);
  if (new TextDecoder().decode(bytes.subarray(0, 8)) !== 'PMMESHES') throw new Error('this is not a file of render meshes');
  const view = new DataView(buffer);
  const format = view.getUint32(8, true);
  if (format !== 1) throw new Error(`the render meshes are of format ${format}: this page reads format 1`);
  const n = view.getUint32(12, true);
  const header = JSON.parse(new TextDecoder().decode(bytes.subarray(16, 16 + n)));
  const points = new Float32Array(buffer, 16 + n, 3 * header.points);
  const triangles = new Uint32Array(buffer, 16 + n + 12 * header.points, 3 * header.triangles);
  return {header, points, triangles};
}

// The page shows one 3D view at a time. A new layer frees the one before: the browser would keep its
// meshes on the graphics card (83 MB for a rover) until it collects the canvas.
let releaseLayer = () => {};

// The meshes on the graphics card. part: the colour of a mesh with none, [r, g, b] 0 to 255.
// Gives {canvas, draw(frame)}, or {reason} when this browser has no WebGL 2.
function makeMeshLayer(meshes, part) {
  releaseLayer();
  const canvas = document.createElement('canvas');
  const gl = canvas.getContext('webgl2', {alpha: true, antialias: true, premultipliedAlpha: true, preserveDrawingBuffer: true});
  if (!gl) return {reason: 'this browser has no WebGL 2'};
  let lost = false;
  canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); lost = true; });
  releaseLayer = () => {
    lost = true;
    const lose = gl.getExtension('WEBGL_lose_context');
    if (lose) lose.loseContext();
  };

  // A mesh's colour as the file gives it, in linear RGB, to the screen's sRGB, a little lifted so that a
  // black part still shows its shape.
  const srgb = c => (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055);
  const shade = rgb => rgb.map(c => Math.round(255 * (0.12 + 0.88 * srgb(Math.min(Math.max(c, 0), 1)))));
  const {header, points, triangles} = meshes;
  const colours = new Uint8Array(4 * header.points);
  // The triangles of each body together, so that one draw takes each body with its pose. Each mesh's
  // indices count from its own first point: here they count from the first point of all.
  const indices = new Uint32Array(triangles.length);
  const groups = new Map();  // body path (or '' for none) → meshes
  let first = 0, start = 0;
  header.meshes.forEach(m => {
    const [r, g, b] = m.color ? shade(m.color) : part;
    for (let o = 4 * first; o < 4 * (first + m.points); o += 4) { colours[o] = r; colours[o + 1] = g; colours[o + 2] = b; colours[o + 3] = 255; }
    const key = m.body || '';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push({first, start, count: 3 * m.triangles});
    first += m.points;
    start += 3 * m.triangles;
  });
  const bodies = [];
  let at = 0;
  for (const [body, parts] of groups) {
    const from = at;
    for (const p of parts) {
      for (let k = 0; k < p.count; k++) indices[at + k] = triangles[p.start + k] + p.first;
      at += p.count;
    }
    bodies.push({body: body || null, start: from, count: at - from});
  }

  const shader = (type, text) => {
    const s = gl.createShader(type);
    gl.shaderSource(s, text);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  };
  const program = gl.createProgram();
  // A face is lit by how much it faces the camera, as viewer3d.js lights the colliders. The face's normal
  // comes from the slopes of its points on the screen, so the file needs no normals.
  gl.attachShader(program, shader(gl.VERTEX_SHADER, `#version 300 es
    layout(location = 0) in vec3 position;
    layout(location = 1) in vec4 colour;
    uniform mat4 model, project;
    out vec3 place;
    out vec4 tone;
    void main() {
      vec4 world = model * vec4(position, 1.0);
      place = world.xyz;
      tone = colour;
      gl_Position = project * world;
    }`));
  gl.attachShader(program, shader(gl.FRAGMENT_SHADER, `#version 300 es
    precision highp float;
    in vec3 place;
    in vec4 tone;
    uniform vec3 eye, tint;
    uniform float tinted;
    out vec4 pixel;
    void main() {
      vec3 normal = normalize(cross(dFdx(place), dFdy(place)));
      float light = 0.35 + 0.65 * abs(dot(normal, normalize(eye - place)));
      pixel = vec4(mix(tone.rgb, tint, tinted) * light, 1.0);
    }`));
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return {reason: gl.getProgramInfoLog(program)};
  const where = Object.fromEntries(['model', 'project', 'eye', 'tint', 'tinted'].map(n => [n, gl.getUniformLocation(program, n)]));

  const array = gl.createVertexArray();
  gl.bindVertexArray(array);
  const upload = (target, data) => { const b = gl.createBuffer(); gl.bindBuffer(target, b); gl.bufferData(target, data, gl.STATIC_DRAW); };
  upload(gl.ARRAY_BUFFER, points);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
  upload(gl.ARRAY_BUFFER, colours);
  gl.enableVertexAttribArray(1);
  gl.vertexAttribPointer(1, 4, gl.UNSIGNED_BYTE, true, 0, 0);
  upload(gl.ELEMENT_ARRAY_BUFFER, indices);
  gl.bindVertexArray(null);

  // Rows [r0 r1 r2 t] to a 4x4 matrix in the column order WebGL takes.
  const columns = m => [m[0][0], m[1][0], m[2][0], 0, m[0][1], m[1][1], m[2][1], 0, m[0][2], m[1][2], m[2][2], 0, m[0][3], m[1][3], m[2][3], 1];
  const ONE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];

  // frame: {width, height (CSS px), ratio, camera: {eye, right, up, forward}, focal (px), near, far,
  // poseOf(body path) → rows or undefined, tintOf(body path) → [r, g, b] 0 to 255 or undefined}.
  // The projection is the one viewer3d.js draws with, so the meshes sit under its marks. False, with
  // nothing drawn, when the graphics card dropped the meshes or the view has no size.
  function draw(f) {
    const w = Math.round(f.width * f.ratio), h = Math.round(f.height * f.ratio);
    if (lost || gl.isContextLost() || !w || !h) return false;  // a view of no size: a hidden page, or one closed
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    const {eye, right, up, forward} = f.camera;
    const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    // The view's coordinates: along right, up and forward from the eye. On the screen, x = focal v0 / v2,
    // y = focal v1 / v2, from the middle, as viewer3d.js puts them; depth from near to far.
    const sx = (2 * f.focal) / f.width, sy = (2 * f.focal) / f.height;
    const a = (f.far + f.near) / (f.far - f.near), b = (-2 * f.far * f.near) / (f.far - f.near);
    const rows = [
      [sx * right[0], sx * right[1], sx * right[2], -sx * dot(right, eye)],
      [sy * up[0], sy * up[1], sy * up[2], -sy * dot(up, eye)],
      [a * forward[0], a * forward[1], a * forward[2], -a * dot(forward, eye) + b],
      [forward[0], forward[1], forward[2], -dot(forward, eye)],
    ];
    gl.useProgram(program);
    gl.uniformMatrix4fv(where.project, false, [0, 1, 2, 3].flatMap(c => rows.map(r => r[c])));
    gl.uniform3fv(where.eye, eye);
    gl.bindVertexArray(array);
    for (const g of bodies) {
      const pose = g.body && f.poseOf(g.body);
      gl.uniformMatrix4fv(where.model, false, pose ? columns(pose) : ONE);
      const tint = g.body && f.tintOf(g.body);
      gl.uniform3fv(where.tint, tint ? tint.map(c => c / 255) : [0, 0, 0]);
      gl.uniform1f(where.tinted, tint ? 0.55 : 0);
      gl.drawElements(gl.TRIANGLES, g.count, gl.UNSIGNED_INT, 4 * g.start);
    }
    gl.bindVertexArray(null);
    return true;
  }

  return {canvas, draw, triangles: header.triangles};
}
