import { parseMtl, parseTile, slopeFrom } from './obj.js';
let mtl, slope;
onmessage = async ({ data: d }) => {
  if (d.init) { mtl = parseMtl(d.mtl); slope = slopeFrom(d.H, d.W); return; }
  try {
    const r = await fetch(d.url); if (!r.ok) throw new Error(r.status);
    const out = parseTile(await r.text(), mtl, slope), tr = [];
    for (const k in out) for (const a in out[k]) tr.push(out[k][a].buffer);
    postMessage({ id: d.id, out }, tr);
  } catch (e) { postMessage({ id: d.id, error: String(e) }); }
};
