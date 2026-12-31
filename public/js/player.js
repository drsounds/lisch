import * as THREE from 'three';
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), lerp = (a, b, t) => a + (b - a) * t, damp = (a, b, k, dt) => lerp(a, b, 1 - Math.exp(-k * dt));
const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));

export class Player {
  constructor(world, scene, env) {
    this.w = world; this.env = env; this.mode = 'walk'; this.p = new THREE.Vector3(); this.vy = 0; this.yaw = 0; this.pitch = 0; this.bob = 0; this.look = { yaw: 0, pitch: 0, t: 0 }; this.cam = new THREE.Vector3(); this.view = { car: 0, plane: 0 }; this.msg = () => {};
    const M = world.M, L = this.lights = { uBeam: { value: 0 }, uBrake: { value: 0 } };
    const car = this.car = { g: new THREE.Group(), x: 0, y: 0, z: 0, h: 0, vx: 0, vz: 0, steer: 0, pitch: 0, roll: 0, spin: 0, on: false }; car.body = world.object(M.bil, { lights: L, k: 'v', snow: 1 }); car.g.add(car.body); car.g.rotation.order = 'YXZ';
    car.wheels = [[1.42, .79], [1.42, -.79], [-1.38, .79], [-1.38, -.79]].map(([x, z]) => { const s = new THREE.Group(); s.position.set(x, .335, z); const w = world.object(M.hjul, { lights: L, k: 'v' }); s.add(w); s.rotation.order = 'YXZ'; car.g.add(s); return { s, w }; }); scene.add(car.g); car.g.visible = false;
    const pl = this.plane = { g: new THREE.Group(), p: new THREE.Vector3(), h: 0, pitch: 0, roll: 0, v: 0, vs: 0, thr: 0, ground: true, on: false }; pl.g.add(world.object(M.flygplan, { lights: L, k: 'v' })); pl.prop = world.object(M.propeller, { lights: L, k: 'v' }); pl.prop.position.set(3.2, .1, 0); pl.g.add(pl.prop); pl.g.rotation.order = 'YZX'; scene.add(pl.g);
    const [ax, az, bx, bz] = world.W.runway; this.rw = { x: ax, z: az, h: Math.atan2(-(bz - az), bx - ax), dx: (bx - ax), dz: (bz - az) }; this.parkPlane();
    const sp = this.spot = new THREE.SpotLight(0xfff0d8, 0, 90, .62, .55, 1.3); sp.castShadow = false; scene.add(sp, sp.target);
  }
  parkPlane() { const q = this.plane, r = this.rw, t = .06; q.p.set(r.x + r.dx * t, 0, r.z + r.dz * t); q.p.y = this.w.height(q.p.x, q.p.z) + 1.25; q.h = r.h; q.pitch = q.roll = q.v = q.vs = q.thr = 0; q.ground = true; this.posePlane(0); }
  get pos() { return this.mode === 'walk' ? this.p : this.mode === 'car' ? this._c.set(this.car.x, this.car.y, this.car.z) : this.plane.p; }
  _c = new THREE.Vector3();
  heading() { return this.mode === 'walk' ? this.yaw : this.mode === 'car' ? this.car.h : this.plane.h; }

  teleport(x, z, h = 0) { if (this.mode !== 'walk') this.set('walk'); this.p.set(x, 0, z); this.w.collide(this.p, .6); const s = this.w.surface(this.p.x, this.p.z); this.p.y = s.water ? s.level : s.y; this.vy = 0; this.yaw = h; this.pitch = 0; }
  placeCar(x, z, near) { const r = this.w.nearestRoad(x, z, true), c = this.car; let h = Math.atan2(-r.dz, r.dx); if (Math.abs(wrap(h - (near ?? h))) > Math.PI / 2) h += Math.PI; const L = Math.hypot(r.dx, r.dz) || 1, s = Math.cos(h) * r.dx > 0 || (Math.abs(r.dx) < .01 && -Math.sin(h) * r.dz > 0) ? 1 : -1; c.x = r.x - r.dz / L * 1.6 * s; c.z = r.z + r.dx / L * 1.6 * s; c.h = h; c.vx = c.vz = c.steer = 0; c.y = this.w.surface(c.x, c.z).y; c.on = true; c.g.visible = true; this.poseCar(1); }
  set(m) {
    if (m === this.mode) return; const from = this.pos.clone(), h = this.heading();
    if (this.mode === 'plane' && !this.plane.ground) { this.plane.air = true; }
    if (m === 'walk') { if (this.mode === 'plane' && !this.plane.ground) this.parkPlane(); this.mode = 'walk'; const s = -Math.sin(h + Math.PI / 2), c = Math.cos(h + Math.PI / 2); this.p.set(from.x + c * 1.9, 0, from.z + s * 1.9); this.w.collide(this.p, .4); const g = this.w.surface(this.p.x, this.p.z); this.p.y = g.water ? g.level : g.y; this.vy = 0; this.yaw = h; this.pitch = 0; }
    if (m === 'car') { if (this.mode === 'plane' && !this.plane.ground) this.parkPlane(); if (!this.car.on || Math.hypot(this.car.x - from.x, this.car.z - from.z) > 25) this.placeCar(from.x, from.z, h); this.mode = 'car'; }
    if (m === 'plane') { const q = this.plane; if (Math.hypot(q.p.x - from.x, q.p.z - from.z) > 40) { q.p.set(from.x, Math.max(this.w.height(from.x, from.z), 0) + 220, from.z); q.h = h; q.pitch = .02; q.roll = 0; q.v = 52; q.thr = .7; q.ground = false; } this.mode = 'plane'; }
    this.look.yaw = 0; this.look.pitch = 0; this.snap = true;
  }
  startRunway() { this.parkPlane(); this.mode = 'plane'; this.snap = true; this.look.yaw = this.look.pitch = 0; }

  mouse(dx, dy) { if (this.mode === 'walk') { this.yaw -= dx * .0023; this.pitch = clamp(this.pitch - dy * .0023, -1.5, 1.5); } else { this.look.yaw -= dx * .003; this.look.pitch = clamp(this.look.pitch - dy * .003, -.9, 1.1); this.look.t = 2.2; } }

  update(dt, k, camera) { const e = this.env(); if (this.mode === 'walk') this.walk(dt, k, camera, e); else if (this.mode === 'car') this.drive(dt, k, camera, e); else this.fly(dt, k, camera, e); if (this.mode !== 'plane' && this.plane.v) this.plane.v = 0; this.beam(e); }

  walk(dt, k, camera, e) {
    const s = this.w.surface(this.p.x, this.p.z), ice = e.ice > .55, swim = s.water && !ice && this.p.y < s.level + .2, sp = (k.run ? 8.5 : 3.4) * (swim ? .35 : 1) * (1 - .25 * e.snow); let f = k.y, r = k.x; const l = Math.hypot(f, r); if (l > 1) { f /= l; r /= l; }
    const cx = Math.cos(this.yaw), sx = -Math.sin(this.yaw), tx = (cx * f - sx * r) * sp, tz = (sx * f + cx * r) * sp; this.wx = damp(this.wx || 0, tx, 11, dt); this.wz = damp(this.wz || 0, tz, 11, dt); this.p.x += this.wx * dt; this.p.z += this.wz * dt; this.w.collide(this.p, .38, this.p.y); this.w.hitTree(this.p, .3);
    const g = this.w.surface(this.p.x, this.p.z); let gy = g.water ? (ice ? g.level : g.level - 1.05) : g.y; if (k.jump && this.grounded && !swim) { this.vy = 4.6; this.grounded = false; }
    this.vy -= 9.8 * dt; this.p.y += this.vy * dt; if (this.p.y <= gy || (this.grounded && this.p.y - gy < .5)) { this.p.y = g.water && !ice ? damp(this.p.y, gy, 6, dt) : damp(this.p.y, gy, 25, dt); if (this.p.y < gy) this.p.y = gy; this.vy = 0; this.grounded = true; } else this.grounded = false;
    const v = Math.hypot(this.wx, this.wz); this.speed = v; const b0 = this.bob; this.bob += v * dt * (k.run ? .95 : 1.35); this.step = this.grounded && !g.water && Math.floor(b0 / Math.PI) !== Math.floor(this.bob / Math.PI); const a = Math.min(v / 4, 1) * .035;
    camera.position.set(this.p.x, this.p.y + 1.7 + Math.abs(Math.sin(this.bob)) * a * 1.4, this.p.z); camera.rotation.set(this.pitch, this.yaw - Math.PI / 2, Math.cos(this.bob) * a * .06, 'YXZ'); this.fov = k.run && v > 5 ? 72 : 66;
  }

  drive(dt, k, camera, e) {
    const c = this.car, n = Math.max(1, Math.ceil(dt / .01)), h = dt / n; let hit = 0; const road = this.onRoad ?? true;
    for (let i = 0; i < n; i++) {
      const fx = Math.cos(c.h), fz = -Math.sin(c.h); let vf = c.vx * fx + c.vz * fz, vl = -c.vx * fz + c.vz * fx; const grip = lerp(1, .42, Math.max(e.snow * .8, e.ice * (c.wet ? 1 : 0))) * (1 - .18 * e.wet) * (road ? 1 : .75);
      const lim = lerp(.62, .09, clamp(Math.abs(vf) / 34, 0, 1)); c.steer = damp(c.steer, -k.x * lim, Math.abs(k.x) > .1 ? 5 : 9, h); let a = 0; const gas = k.y;
      if (gas > 0) a = vf < -.5 ? 9 * grip : gas * Math.min(5.2 * grip, 130 / Math.max(Math.abs(vf), 8)) * (vf > 52 ? 0 : 1); else if (gas < 0) a = vf > .5 ? 9.5 * grip * gas : (vf > -9 ? 3.2 * gas : 0);
      if (k.brake) a = -Math.sign(vf) * 7 * grip; const drag = (.0032 * vf * Math.abs(vf) + (road ? .12 : .55) * Math.sign(vf) * Math.min(1, Math.abs(vf))) ; if (k.brake && Math.abs(vf) < .25) { vf = 0; a = 0; } vf += (a - drag - Math.sin(c.gp || 0) * 9.8 * .6) * h; if (!gas && Math.abs(vf) < .12) vf = 0;
      let yr = vf * Math.tan(c.steer) / 2.8; const ay = Math.abs(yr * vf), mx = 8.6 * grip; if (ay > mx) yr *= mx / ay; if (k.brake && Math.abs(vf) > 6) yr *= 1.45; c.h = wrap(c.h + yr * h); vl = damp(vl, 0, (k.brake ? 1.6 : 9) * grip, h);
      const gx = Math.cos(c.h), gz = -Math.sin(c.h); c.vx = gx * vf - fz * vl; c.vz = gz * vf + fx * vl; if (Math.abs(vl) < .001 && !vf) c.vx = c.vz = 0; c.x += c.vx * h; c.z += c.vz * h; c.a = a; c.lat = yr * vf; c.vf = vf; c.slip = Math.abs(vl);
      for (const o of [1.45, -1.35]) { const q = { x: c.x + gx * o, z: c.z + gz * o }, x = q.x, z = q.z, t = this.w.collide(q, .98) || this.w.hitTree(q, .85); if (t) { c.x += q.x - x; c.z += q.z - z; const vn = c.vx * t.nx + c.vz * t.nz; if (vn < 0) { hit = Math.max(hit, -vn); c.vx -= 1.25 * vn * t.nx; c.vz -= 1.25 * vn * t.nz; c.vx *= .96; c.vz *= .96; } } }
      c.spin -= vf * h / .335;
    }
    this.crash = hit > 2 ? hit : 0; const s = this.w.surface(c.x, c.z); c.wet = s.water; if (s.water && e.ice < .55) { c.y = damp(c.y, s.level - .75, 2, dt); c.vx *= Math.exp(-2.5 * dt); c.vz *= Math.exp(-2.5 * dt); this.msg('Bilen ligger i vattnet. Tryck R för att ställa den på vägen.'); }
    if (k.reset) this.placeCar(c.x, c.z, c.h);
    this.speed = Math.abs(c.vf || 0); this.poseCar(dt); this.lights.uBrake.value = k.y < 0 && c.vf > .5 || k.brake ? 1 : 0;
    const L = this.look; L.t -= dt; if (L.t < 0) { L.yaw = damp(L.yaw, 0, 2.5, dt); L.pitch = damp(L.pitch, 0, 2.5, dt); }
    const v = this.view.car; if (v === 1) { const f = new THREE.Vector3(.28, 1.24, -.36).applyEuler(c.g.rotation); camera.position.copy(c.g.position).add(f); camera.rotation.set(c.bp * .5 + L.pitch * .6, c.h - Math.PI / 2 + L.yaw, 0, 'YXZ'); this.fov = 70; }
    else { const vh = this.speed > 2 && c.vf > 0 ? Math.atan2(-c.vz, c.vx) : c.h; this.ch = this.snap ? c.h : c.vf < -1 ? damp(this.ch, this.ch + wrap(c.h - this.ch), 3, dt) : this.ch + wrap(lerp(c.h, c.h + wrap(vh - c.h), .5) - this.ch) * (1 - Math.exp(-4.5 * dt)); this.orbit(camera, c.x, c.y + 1.15, c.z, this.ch + L.yaw, .17 + L.pitch * .8, 5.6 + this.speed * .035); this.fov = 60 + Math.min(this.speed * .35, 16); }
    this.snap = false;
  }
  orbit(camera, x, y, z, h, p, d) { if (camera.aspect < 1) d *= 1.55; p = clamp(p, -.12, 1.35); const q = { x: x - Math.cos(h) * Math.cos(p) * d, z: z + Math.sin(h) * Math.cos(p) * d }; if (this.mode === 'car') this.w.collide(q, .35, y + Math.sin(p) * d); const gy = this.w.height(q.x, q.z) + .4; camera.position.set(q.x, Math.max(y + Math.sin(p) * d + .35, gy), q.z); camera.lookAt(x, y + .25, z); }
  poseCar(dt) {
    const c = this.car, fx = Math.cos(c.h), fz = -Math.sin(c.h), S = (a, b) => { const s = this.w.surface(c.x + fx * a - fz * b, c.z + fz * a + fx * b); return s.water ? s.level - .8 : s.y; }; const a = S(1.4, .8), b = S(1.4, -.8), d = S(-1.4, .8), e = S(-1.4, -.8), y = (a + b + d + e) / 4, gp = Math.atan2((a + b - d - e) / 2, 2.8), gr = Math.atan2((b + e - a - d) / 2, 1.6);
    if (!c.wet) c.y = Math.abs(c.y - y) > 2 ? y : damp(c.y, y, 18, dt); c.gp = damp(c.gp || 0, gp, 12, dt); c.gr = damp(c.gr || 0, gr, 12, dt); c.bp = damp(c.bp || 0, clamp(c.a || 0, -8, 6) * .0055, 6, dt); c.br = damp(c.br || 0, clamp(c.lat || 0, -9, 9) * .0075, 6, dt);
    c.g.position.set(c.x, c.y, c.z); c.g.rotation.set(0, 0, 0); c.g.quaternion.setFromEuler(new THREE.Euler(0, c.h, 0)).multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(c.gr, 0, c.gp))); c.body.rotation.set(c.br, 0, c.bp); c.wheels.forEach((w, i) => { w.s.rotation.y = i < 2 ? c.steer : 0; w.w.rotation.z = c.spin; });
  }

  fly(dt, k, camera, e) {
    const q = this.plane; q.thr = clamp(q.thr + k.y * dt * .5, 0, 1); const v = q.v, stall = !q.ground && v < 25; let a = q.thr * (6.2 - v * .042) - .00118 * v * v - (q.ground ? .25 : 0) - 9.8 * Math.sin(q.pitch) * .75; if (q.ground && q.thr < .05) a -= k.brake ? 5 : 1.2;
    q.v = Math.max(q.ground ? 0 : 12, v + a * dt); const au = clamp(q.v / 34, 0, 1), px = k.px, py = k.py;
    if (q.ground) { q.h = wrap(q.h - (k.x || px) * dt * clamp(q.v / 6, 0, 1) * .75); const lift = q.v > 27 ? py : Math.min(py, 0); q.pitch = damp(q.pitch, clamp(lift * .2, 0, .2), 3, dt); q.roll = damp(q.roll, 0, 6, dt); q.vs = 0; if (q.v > 27 && q.pitch > .05) { q.ground = false; q.vs = 1; } }
    else { q.roll = clamp(q.roll + px * dt * 1.5 * au, -1.25, 1.25); if (!px) q.roll = damp(q.roll, 0, .7, dt); q.pitch = clamp(q.pitch + py * dt * .75 * au, -1, .8); if (!py) q.pitch = damp(q.pitch, .015, .55, dt); if (stall) { q.pitch = damp(q.pitch, -.4, 1.1, dt); this.msg('Överstegring! Sänk nosen och ge mer gas.'); } q.h = wrap(q.h - (9.8 * Math.tan(q.roll) / Math.max(q.v, 20) + k.x * .35) * dt); }
    const g = e.wind * (q.ground ? 0 : 1), t = performance.now() / 1000; const sink = q.ground ? 0 : (1 - clamp(q.v / 30, 0, 1)) * 14 + (1 - Math.cos(q.roll)) * 2.5; q.vs = damp(q.vs, q.ground ? 0 : Math.sin(q.pitch) * q.v - sink, 3, dt); const hv = Math.cos(q.pitch) * q.v; q.p.x += Math.cos(q.h) * hv * dt; q.p.z -= Math.sin(q.h) * hv * dt; q.p.y += (q.vs + g * (Math.sin(t * 1.7) + Math.sin(t * 2.9)) * .22) * dt;
    const s = this.w.surface(q.p.x, q.p.z), gy = (s.water ? s.level : s.y) + 1.25; if (q.ground) q.p.y = damp(q.p.y, gy, 20, dt);
    else if (q.p.y <= gy) { if (s.water && e.ice < .5) this.reset('Plaskdamm! Planet står åter på Hovby flygplats.'); else if (q.vs < -6.5 || Math.abs(q.roll) > .5 || q.pitch < -.3) this.reset('Haveri! Planet står åter på Hovby flygplats.'); else { q.ground = true; q.p.y = gy; this.msg('Landad. Dra ner gasen med S.'); } }
    if (q.p.y < 130) { const c = { x: q.p.x, z: q.p.z }; if (this.w.collide(c, 2.2, q.p.y - 1)) this.reset('Krock! Planet står åter på Hovby flygplats.'); }
    if (k.reset) this.reset('Planet står på Hovby flygplats.'); this.speed = q.v; q.prop.rotation.x += dt * (8 + q.thr * 70); this.posePlane(dt);
    const L = this.look; L.t -= dt; if (L.t < 0) { L.yaw = damp(L.yaw, 0, 1.8, dt); L.pitch = damp(L.pitch, 0, 1.8, dt); }
    if (this.view.plane === 1) { camera.position.copy(new THREE.Vector3(.75, .93, 0).applyQuaternion(q.g.quaternion)).add(q.p); camera.quaternion.copy(q.g.quaternion).multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(L.pitch, L.yaw - Math.PI / 2, 0, 'YXZ'))); this.fov = 70; }
    else { this.ch = this.snap ? q.h : this.ch + wrap(q.h - this.ch) * (1 - Math.exp(-2.6 * dt)); this.cp = this.snap ? 0 : damp(this.cp || 0, q.pitch, 2, dt); this.orbit(camera, q.p.x, q.p.y + .6, q.p.z, this.ch + L.yaw, .16 - this.cp * .7 + L.pitch, 12.5); this.fov = 62 + q.v * .08; }
    this.snap = false;
  }
  reset(m) { this.parkPlane(); this.snap = true; this.msg(m); this.crash = 8; }
  posePlane() { const q = this.plane; q.g.position.copy(q.p); q.g.quaternion.setFromEuler(new THREE.Euler(0, q.h, 0)).multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, q.pitch))).multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(q.roll, 0, 0))); }

  beam(e) { const dark = e.dark, c = this.car, sp = this.spot, on = dark > .15; this.lights.uBeam.value = on ? 1 : (this.mode === 'car' ? .25 : 0); if (this.mode === 'car') { const fx = Math.cos(c.h), fz = -Math.sin(c.h); sp.position.set(c.x + fx * 2.5, c.y + .8, c.z + fz * 2.5); sp.target.position.set(c.x + fx * 22, c.y + (c.gp || 0) * 20 - .35, c.z + fz * 22); sp.intensity = on ? 5 : 0; } else if (this.mode === 'plane') { const q = this.plane, f = new THREE.Vector3(1, -.12, 0).applyQuaternion(q.g.quaternion); sp.position.copy(q.p).addScaledVector(f, 3.6); sp.target.position.copy(q.p).addScaledVector(f, 30); sp.intensity = on ? 9 : 0; } else sp.intensity = 0; }
}
