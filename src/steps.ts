import type { Step } from "./api";

/** Étape côté éditeur : `gap` est l'attente depuis la fin de l'étape précédente.
 *  Négatif, il indique que les deux étapes se chevauchent. */
export interface EditStep extends Omit<Step, "start"> { key: number; gap: number }
export interface Doc { steps: EditStep[]; tail: number }
export interface Placed extends EditStep { start: number; end: number }

let nextKey = 1;
export const newKey = () => nextKey++;
export const round = (n: number) => Math.round(n * 1000) / 1000;

export function toDoc(steps: Step[], duration: number): Doc {
  let prevEnd = 0;
  let last = 0;
  const out = steps.map(({ start, ...s }) => {
    const step = { ...s, key: newKey(), gap: start - prevEnd };
    prevEnd = start + s.hold;
    last = Math.max(last, prevEnd);
    return step;
  });
  return { steps: out, tail: Math.max(0, duration - last) };
}

export function place(steps: EditStep[]): Placed[] {
  let prevEnd = 0;
  let prevStart = 0;
  return steps.map((s) => {
    // Jamais avant le début de l'étape précédente : l'ordre affiché reste vrai.
    const start = Math.max(prevStart, prevEnd + s.gap);
    prevStart = start;
    prevEnd = start + s.hold;
    return { ...s, start, end: prevEnd };
  });
}

export const endOf = (placed: Placed[]) => placed.reduce((m, s) => Math.max(m, s.end), 0);

export function fromDoc(doc: Doc): { steps: Step[]; duration: number } {
  const placed = place(doc.steps);
  return {
    steps: placed.map(({ key: _k, gap: _g, end: _e, ...s }) => s),
    duration: endOf(placed) + doc.tail,
  };
}

/** Remplace une étape sans déplacer ce qui la chevauche. */
export function replaceStep(steps: EditStep[], s: EditStep): EditStep[] {
  const i = steps.findIndex((x) => x.key === s.key);
  if (i < 0) return steps;
  const before = place(steps);
  const out = steps.map((x) => (x.key === s.key ? s : x));
  const next = out[i + 1];
  if (!next) return out;
  const end = place(out)[i].end;
  if (next.gap < 0 || (steps[i].gap < 0 && s.gap < 0)) {
    out[i + 1] = { ...next, gap: before[i + 1].start - end };
  } else if (s.gap < 0 && i > 0) {
    // L'étape passe « pendant » la précédente : la suite attend la fin de tout
    // ce qu'elle attendait déjà, y compris un long mouvement de stick.
    const longest = endOf(before.slice(0, i));
    const ref = before[i + 1].start >= longest ? longest : before[i - 1].end;
    out[i + 1] = { ...next, gap: Math.max(ref, end) + next.gap - end };
  }
  return out;
}

export function insertAt(steps: EditStep[], i: number, s: EditStep): EditStep[] {
  const out = [...steps.slice(0, i), s, ...steps.slice(i)];
  if (s.gap < 0 && i < steps.length) {
    out[i + 1] = { ...out[i + 1], gap: place(steps)[i].start - place(out)[i].end };
  }
  return out;
}

export function removeAt(steps: EditStep[], i: number): EditStep[] {
  const placed = place(steps);
  const out = steps.filter((_, j) => j !== i);
  // Une étape qui chevauchait celle supprimée garde sa position.
  if (i < out.length && (out[i].gap < 0 || steps[i].gap < 0)) {
    out[i] = { ...out[i], gap: placed[i + 1].start - (i > 0 ? placed[i - 1].end : 0) };
  }
  return out;
}

export function move(steps: EditStep[], i: number, dir: -1 | 1): EditStep[] {
  const j = i + dir;
  if (j < 0 || j >= steps.length) return steps;
  const out = [...steps];
  [out[i], out[j]] = [out[j], out[i]];
  // Les chevauchements n'ont plus de sens une fois l'ordre changé.
  for (const k of [Math.min(i, j), Math.max(i, j), Math.max(i, j) + 1]) {
    if (out[k] && out[k].gap < 0) out[k] = { ...out[k], gap: 0 };
  }
  return out;
}

export const scaleWaits = (doc: Doc, f: number): Doc => ({
  steps: doc.steps.map((s) => (s.gap > 0 ? { ...s, gap: round(s.gap * f) } : s)),
  tail: round(doc.tail * f),
});

export const setHolds = (doc: Doc, hold: number): Doc => ({
  ...doc, steps: doc.steps.map((s) => (s.samples ? s : { ...s, hold })),
});

export function fmt(s: number): string {
  const a = Math.abs(s);
  if (a < 0.9995) return `${Math.round(a * 1000)} ms`;
  if (a < 60) return `${a.toFixed(2).replace(/0$/, "").replace(".", ",")} s`;
  return `${Math.floor(a / 60)} min ${Math.round(a % 60)} s`;
}

export const isStick = (c: string) => c === "LS" || c === "RS";

/** Direction moyenne d'un mouvement de stick, entre -1 et 1 (y vers le bas). */
export function vector(s: { samples?: number[][] }): [number, number] {
  const pts = s.samples ?? [];
  if (!pts.length || pts[0].length < 3) return [0, 0];
  const best = pts.reduce((m, p) => (Math.hypot(p[1], p[2]) > Math.hypot(m[1], m[2]) ? p : m));
  const len = Math.max(1, Math.hypot(best[1], best[2]) / 32767);
  return [best[1] / 32767 / len, best[2] / 32767 / len];
}

/** Portion d'un mouvement de stick : t relatif au segment, positions brutes. */
export interface Segment { samples: number[][]; dur: number }
const FULL = 32767;
const MIN_SEGMENT = 0.06;

/** Angle moyen (0 = haut, sens horaire) et force moyenne (0 à 1) d'un segment. */
export function measure(seg: Segment): { angle: number; force: number } {
  let x = 0, y = 0, mag = 0, total = 0;
  seg.samples.forEach((p, i) => {
    const w = Math.max(1e-6, (seg.samples[i + 1]?.[0] ?? seg.dur) - p[0]);
    x += p[1] * w; y += p[2] * w; mag += Math.hypot(p[1], p[2]) * w; total += w;
  });
  const angle = (Math.atan2(x, -y) * 180) / Math.PI;
  return { angle: (Math.round(angle) + 360) % 360, force: Math.min(1, mag / total / FULL) };
}

/** Découpe un mouvement à chaque changement net de direction ou de force. */
export function toSegments(s: { samples?: number[][]; span?: number; hold: number }): Segment[] {
  const k = s.span ? s.hold / s.span : 1;
  const pts = (s.samples ?? []).map(([t, x, y]) => [t * k, x, y]).filter((p) => p[0] < s.hold);
  if (!pts.length) return [];
  const groups: number[][][] = [];
  for (const p of pts) {
    const g = groups[groups.length - 1];
    const ref = g?.[0];
    const len = Math.hypot(p[1], p[2]);
    const refLen = ref ? Math.hypot(ref[1], ref[2]) : 0;
    const cos = ref && len && refLen ? (p[1] * ref[1] + p[2] * ref[2]) / len / refLen : 1;
    if (g && cos > Math.cos((25 * Math.PI) / 180) && Math.abs(len - refLen) < 0.2 * FULL) g.push(p);
    else groups.push([p]);
  }
  // Les passages très brefs (poussée, relâchement) rejoignent le segment voisin.
  const out: number[][][] = [];
  let pending: number[][] = [];
  groups.forEach((g, i) => {
    const all = [...pending, ...g];
    const end = groups[i + 1]?.[0][0] ?? s.hold;
    if (end - all[0][0] < MIN_SEGMENT && i < groups.length - 1) { pending = all; return; }
    pending = [];
    if (end - all[0][0] < MIN_SEGMENT && out.length) out[out.length - 1].push(...all);
    else out.push(all);
  });
  return out.map((g, i) => ({
    samples: g.map(([t, x, y]) => [t - g[0][0], x, y]),
    dur: (out[i + 1]?.[0][0] ?? s.hold) - g[0][0],
  }));
}

export function fromSegments(segs: Segment[]): { samples: number[][]; span: number; hold: number } {
  let t = 0;
  const samples: number[][] = [];
  for (const seg of segs) {
    for (const p of seg.samples) samples.push([Math.round((t + p[0]) * 1e4) / 1e4, p[1], p[2]]);
    t += seg.dur;
  }
  return { samples, span: t, hold: t };
}

const mapPoints = (seg: Segment, fn: (x: number, y: number) => [number, number]): Segment => ({
  ...seg, samples: seg.samples.map(([t, x, y]) => {
    const [a, b] = fn(x, y);
    // Reste dans le cercle du stick, sans changer l'angle.
    const k = Math.min(1, FULL / (Math.hypot(a, b) || 1));
    return [t, Math.round(a * k), Math.round(b * k)];
  }),
});

export function setAngle(seg: Segment, angle: number): Segment {
  const r = ((angle - measure(seg).angle) * Math.PI) / 180;
  return mapPoints(seg, (x, y) => [x * Math.cos(r) - y * Math.sin(r), x * Math.sin(r) + y * Math.cos(r)]);
}
export function setForce(seg: Segment, force: number): Segment {
  const k = force / (measure(seg).force || 1);
  return mapPoints(seg, (x, y) => [x * k, y * k]);
}
export const setDuration = (seg: Segment, dur: number): Segment => ({
  dur, samples: seg.samples.map(([t, x, y]) => [(t * dur) / seg.dur, x, y]),
});
export function straight(angle: number, force: number, dur: number): Segment {
  const a = (angle * Math.PI) / 180;
  return { dur, samples: [[0, Math.round(Math.sin(a) * force * FULL), Math.round(-Math.cos(a) * force * FULL)]] };
}
export function unit(angle: number, force = 1): [number, number] {
  const a = (angle * Math.PI) / 180;
  return [Math.sin(a) * force, -Math.cos(a) * force];
}

export const LABELS: Record<string, string> = {
  A: "A", B: "B", X: "X", Y: "Y", UP: "Haut", DOWN: "Bas", LEFT: "Gauche", RIGHT: "Droite",
  L1: "L1", R1: "R1", L2: "L2", R2: "R2", L3: "Clic stick gauche", R3: "Clic stick droit",
  VIEW: "Affichage", MENU: "Menu", HOME: "Guide", LS: "Stick gauche", RS: "Stick droit",
};
export const CONTROLS = ["A", "B", "X", "Y", "UP", "DOWN", "LEFT", "RIGHT", "L1", "R1", "L2",
  "R2", "LS", "RS", "L3", "R3", "VIEW", "MENU"];

export function colorOf(c: string): string {
  if (["A", "B", "X", "Y"].includes(c)) return "#4aa8ff";
  if (["UP", "DOWN", "LEFT", "RIGHT"].includes(c)) return "#8e7bff";
  if (["L1", "R1", "L2", "R2"].includes(c)) return "#ffb454";
  if (isStick(c) || c === "L3" || c === "R3") return "#3ddc97";
  return "#b8bcc4";
}
