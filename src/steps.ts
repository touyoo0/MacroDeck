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

export function removeAt(steps: EditStep[], i: number): EditStep[] {
  const placed = place(steps);
  const out = steps.filter((_, j) => j !== i);
  // Une étape qui chevauchait celle supprimée garde sa position.
  if (i < out.length && out[i].gap < 0) {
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
