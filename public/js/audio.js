// Allt ljud syntetiseras: motor, vind, regn, steg och åska.
export class Sound {
  constructor() { this.on = false; }
  start() {
    if (this.c) { this.c.resume(); this.on = true; return; }
    const A = window.AudioContext || window.webkitAudioContext; if (!A) return; const c = this.c = new A(), n = c.createBuffer(1, c.sampleRate * 3, c.sampleRate), d = n.getChannelData(0); let b = 0; for (let i = 0; i < d.length; i++) { const w = Math.random() * 2 - 1; b = .97 * b + .03 * w; d[i] = w * .35 + b * 3; } this.n = n;
    this.out = c.createGain(); this.out.gain.value = .6; this.out.connect(c.destination);
    const noise = (type, f, q = .6) => { const s = c.createBufferSource(); s.buffer = n; s.loop = true; const l = c.createBiquadFilter(); l.type = type; l.frequency.value = f; l.Q.value = q; const g = c.createGain(); g.gain.value = 0; s.connect(l).connect(g).connect(this.out); s.start(); return { l, g }; };
    this.wind = noise('bandpass', 320, .5); this.rain = noise('highpass', 1800); this.tire = noise('bandpass', 700, .7);
    this.eng = [1, .5, 1.51].map((m, i) => { const o = c.createOscillator(); o.type = i ? 'triangle' : 'sawtooth'; o.start(); return { o, m }; }); this.ef = c.createBiquadFilter(); this.ef.type = 'lowpass'; this.eg = c.createGain(); this.eg.gain.value = 0; for (const e of this.eng) e.o.connect(this.ef); this.ef.connect(this.eg).connect(this.out); this.on = true;
  }
  toggle() { if (this.on) { this.c.suspend(); this.on = false; } else this.start(); return this.on; }
  burst(f, t, g, delay = 0) { if (!this.on) return; const c = this.c, s = c.createBufferSource(); s.buffer = this.n; const l = c.createBiquadFilter(); l.type = 'lowpass'; l.frequency.value = f; const v = c.createGain(), T = c.currentTime + delay; v.gain.setValueAtTime(0, T); v.gain.linearRampToValueAtTime(g, T + .015); v.gain.exponentialRampToValueAtTime(.001, T + t); s.connect(l).connect(v).connect(this.out); s.start(T, Math.random() * 2); s.stop(T + t); }
  update(p, e, k) {
    if (!this.on) return; const T = this.c.currentTime, set = (a, v) => a.setTargetAtTime(v, T, .12), v = p.speed || 0; set(this.wind.g.gain, .02 + e.wind * .03 + Math.min(v / 60, 1) ** 1.5 * .22); set(this.wind.l.frequency, 260 + v * 11); set(this.rain.g.gain, e.rain * .12); set(this.tire.g.gain, p.mode === 'car' ? Math.min(v / 40, 1) * .16 + Math.min(p.car.slip / 6, 1) * .2 : 0);
    let f = 40, g = 0, l = 300; if (p.mode === 'car') { const gear = [0, 9, 17, 26, 37, 60], i = gear.findIndex(x => v < x), a = gear[Math.max(0, i - 1)] || 0, b = gear[i] || 60, r = (v - a) / (b - a); f = 30 + (i < 2 ? r * 75 : 48 + r * 52); g = .07 + .09 * Math.abs(k.y); l = 260 + f * 5 + 500 * Math.abs(k.y); } if (p.mode === 'plane') { f = 34 + p.plane.thr * 62; g = .10 + p.plane.thr * .13; l = 500 + p.plane.thr * 900; }
    for (const o of this.eng) set(o.o.frequency, f * o.m); set(this.eg.gain, g); set(this.ef.frequency, l); if (p.mode === 'walk' && p.step) this.burst(e.snow > .4 ? 2600 : 900, .09, .13); if (p.crash) this.burst(500, .5, Math.min(p.crash / 8, 1) * .9);
  }
}
