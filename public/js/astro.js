// Sol, måne, årstid och väder för Lidköping, helt beräknat från datum och klockslag.
const R = Math.PI / 180, LAT = 58.504, LON = 13.158;
const sin = d => Math.sin(d * R), cos = d => Math.cos(d * R), mod = (a, n) => ((a % n) + n) % n;
const smooth = (a, b, x) => { x = Math.max(0, Math.min(1, (x - a) / (b - a))); return x * x * (3 - 2 * x); };
const lerp = (a, b, t) => a + (b - a) * t;

// Svensk lokal tid -> UTC, med rätt sommartid
const fmt = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Stockholm', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
export function toLocal(utc) { const p = Object.fromEntries(fmt.formatToParts(utc).map(x => [x.type, x.value])); return { date: `${p.year}-${p.month}-${p.day}`, min: +p.hour * 60 + +p.minute }; }
export function toUTC(date, min) {
  const g = Date.parse(date + 'T00:00:00Z') + min * 60000, l = toLocal(new Date(g - 3600000)), off = Date.parse(l.date + 'T00:00:00Z') + l.min * 60000 - (Math.floor(g / 60000) * 60000 - 3600000);
  return new Date(g - off);
}
export const dayOfYear = date => (Date.parse(date + 'T00:00:00Z') - Date.UTC(+date.slice(0, 4), 0, 1)) / 864e5 + 1;

function horiz(ra, dec, lst) {      // -> riktning i världen (x öster, y upp, z söder)
  const H = lst - ra, y = sin(LAT) * sin(dec) + cos(LAT) * cos(dec) * cos(H), e = -cos(dec) * sin(H), n = cos(LAT) * sin(dec) - sin(LAT) * cos(dec) * cos(H);
  return [e, y, -n];
}
export function sky(utc) {
  const d = utc / 864e5 + 2440587.5 - 2451545, g = 357.529 + .98560028 * d, L = 280.459 + .98564736 * d, l = L + 1.915 * sin(g) + .02 * sin(2 * g), e = 23.439 - 3.6e-7 * d;
  const lst = mod(280.46062 + 360.98564737 * d + LON, 360), ra = Math.atan2(cos(e) * sin(l), cos(l)) / R, dec = Math.asin(sin(e) * sin(l)) / R;
  const mL = 218.316 + 13.176396 * d, mM = 134.963 + 13.064993 * d, mF = 93.272 + 13.22935 * d, ml = mL + 6.289 * sin(mM) - 1.274 * sin(mM - 2 * (mL - L)) + .658 * sin(2 * (mL - L)), mb = 5.128 * sin(mF);
  const mra = Math.atan2(sin(ml) * cos(e) - Math.tan(mb * R) * sin(e), cos(ml)) / R, mdec = Math.asin(sin(mb) * cos(e) + cos(mb) * sin(e) * sin(ml)) / R;
  const sun = horiz(ra, dec, lst), moon = horiz(mra, mdec, lst);
  return { sun, moon, alt: Math.asin(sun[1]) / R, phase: (1 - cos(ml - l)) / 2, lst };
}
export function sunTimes(date) {    // minuter efter midnatt, eller null
  let up = null, down = null, prev = null;
  for (let m = 0; m <= 1440; m += 4) { const a = sky(toUTC(date, m)).alt + .833; if (prev !== null) { if (prev < 0 && a >= 0) up = m; if (prev >= 0 && a < 0) down = m; } prev = a; }
  return { up, down };
}

// ---- klimat: ett påhittat men konsekvent väder per datum, format efter Lidköpings normaler
const rnd = (n, k) => { let h = Math.imul(n ^ 0x9e3779b9, 374761393) ^ Math.imul(k + 17, 668265263); h = Math.imul(h ^ (h >>> 13), 1274126177); return ((h ^ (h >>> 16)) >>> 0) / 4294967296; };
const dayNo = date => Math.round(Date.parse(date + 'T00:00:00Z') / 864e5);
const meanT = doy => 7.4 - 9.4 * Math.cos((doy - 22) / 365.25 * 2 * Math.PI);
const day = (n, doy) => {
  const T = meanT(doy) + (rnd(n, 1) - .5) * 5 + (rnd(Math.floor(n / 5), 2) - .5) * 9, w = rnd(n, 3), wet = lerp(.30, .36, Math.max(0, Math.cos((doy - 330) / 365 * 6.283))), cl = lerp(.35, .72, .5 + .5 * Math.cos((doy - 350) / 365 * 6.283));
  const type = w < wet ? (T < .6 ? 'snow' : doy > 135 && doy < 250 && rnd(n, 4) < .22 ? 'storm' : 'rain') : w < wet + .05 && (doy > 250 || doy < 90) ? 'fog' : rnd(n, 5) < cl ? (rnd(n, 6) < .5 ? 'overcast' : 'partly') : rnd(n, 7) < .5 ? 'partly' : 'clear';
  return { T, type };
};
export const WEATHER = {
  clear: { name: 'Klart', cloud: .08, over: 0, haze: .5, wind: .5 }, partly: { name: 'Halvklart', cloud: .48, over: .05, haze: .8, wind: 1 },
  overcast: { name: 'Mulet', cloud: .9, over: .9, haze: 1.6, wind: 1.1 }, rain: { name: 'Regn', cloud: .97, over: 1, haze: 8, rain: .7, wind: 1.6 },
  storm: { name: 'Åska', cloud: 1, over: 1.15, haze: 9, rain: 1, wind: 2.6, storm: 1 }, snow: { name: 'Snöfall', cloud: .97, over: .93, haze: 20, snow: 1, wind: 1 }, fog: { name: 'Dimma', cloud: .9, over: .95, haze: 170, wind: .2 }
};
export function season(doy) { return doy < 60 || doy >= 335 ? 'Vinter' : doy < 152 ? 'Vår' : doy < 244 ? 'Sommar' : 'Höst'; }

const cache = {};
/** Allt som datumet styr: väder, temperatur, snötäcke, is, lövsprickning, höstfärger, åkrar. */
export function nature(date, min, choice) {
  const doy = dayOfYear(date), n = dayNo(date);
  let c = cache[date];
  if (!c) {                         // snö och is byggs upp av de föregående veckorna
    let snow = 0, ice = 0;
    for (let k = 75; k >= 1; k--) { const q = mod(doy - k - 1, 365) + 1, d = day(n - k, q); if (d.type === 'snow') snow += 5; if (d.T > 0) snow = Math.max(0, snow - d.T * 1.8 - (d.type === 'rain' ? 3 : 0)); else snow *= .97; ice = Math.max(0, ice - d.T * (d.T > 0 ? 1.3 : 1)); }
    c = cache[date] = { ...day(n, doy), snow, ice };
  }
  const type = choice === 'auto' ? c.type : choice, w = { rain: 0, snow: 0, storm: 0, ...WEATHER[type] };
  const amp = lerp(1.5, 5.5, smooth(40, 130, doy) * (1 - smooth(240, 320, doy))) * (type === 'clear' ? 1.3 : type === 'partly' ? 1 : .4);
  let T = c.T - amp * Math.cos((min / 60 - 3.5) / 24 * 6.283); if (type === 'snow') T = Math.min(T, -.5); else if (type === 'rain' || type === 'storm') T = Math.max(T, 1.5);
  const leaf = smooth(116, 143, doy) * (1 - smooth(279, 312, doy)), autumn = smooth(254, 287, doy), spring = 1 - smooth(140, 175, doy);
  const green = smooth(95, 135, doy) * (1 - .55 * smooth(290, 330, doy));
  const cov = Math.max(smooth(.5, 7, c.snow), type === 'snow' ? .92 : 0);
  const mix = (...s) => { let a = s[0]; for (const b of s) { if (doy >= b[0]) a = b; else { const t = (doy - a[0]) / (b[0] - a[0]); return a[1].map((v, i) => lerp(v, b[1][i], t)); } } return a[1]; };
  const soil = [.20, .145, .10], young = [.16, .27, .06], grown = [.17, .26, .07], gold = [.62, .46, .18], stub = [.50, .41, .22], ley = [.14, .22, .06], dull = [.22, .22, .11], rape = [.72, .62, .04];
  const crops = [mix([1, dull], [90, dull], [125, young], [180, grown], [205, gold], [232, gold], [240, stub], [262, soil], [290, young], [330, dull]), mix([1, soil], [118, soil], [145, young], [188, grown], [215, gold], [240, gold], [250, stub], [285, soil]),
    mix([1, dull], [100, dull], [130, ley], [165, ley], [172, [.3, .32, .13]], [190, ley], [290, ley], [330, dull]), mix([1, dull], [105, dull], [132, young], [142, rape], [166, rape], [176, grown], [212, stub], [245, soil], [275, young], [335, dull])];
  return { ...w, type, temp: T, doy, season: season(doy), leaf, autumn, spring, green, snowCover: cov, ice: smooth(35, 80, c.ice), crops, wet: w.rain ? 1 : type === 'fog' ? .35 : (T > 0 && cov > .02 && cov < .7 ? .4 : 0) };
}
