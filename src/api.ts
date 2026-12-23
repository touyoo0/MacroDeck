import { callable } from "@decky/api";

export interface Macro {
  id: string; name: string; trigger: string; repeat: number; duration: number; presses: number;
}
export interface State {
  mode: "idle" | "armed" | "recording" | "playing";
  playing: string | null; pad: boolean; deck: boolean; output: string; macros: Macro[];
}
export interface Step {
  control: string; start: number; hold: number; samples?: number[][]; span?: number;
}

export const getState = callable<[], State>("get_state");
export const diagnostic = callable<[], string[]>("diagnostic");
export const setOutput = callable<[output: string], void>("set_output");
export const arm = callable<[], void>("arm");
export const stop = callable<[], void>("stop");
export const play = callable<[id: string], boolean>("play");
export const update = callable<
  [id: string, name: string | null, trigger: string | null, repeat: number | null], void
>("update");
export const remove = callable<[id: string], void>("delete");
export const create = callable<[], string>("create");
export const duplicate = callable<[id: string], string | null>("duplicate");
export const getSteps = callable<[id: string], { steps: Step[]; duration: number } | null>("get_steps");
export const setSteps = callable<[id: string, steps: Step[], duration: number], boolean>("set_steps");

export interface UpdateState {
  version: string; error?: string;
  update: { version: string; notes: string } | null;
}
export const getUpdate = callable<[], UpdateState>("get_update");
export const checkUpdate = callable<[], UpdateState>("check_update");
const downloadUpdate = callable<[], { path: string; version: string; hash: string }>("download_update");

/** Télécharge puis ouvre la confirmation d'installation de Decky. */
export async function installUpdate() {
  const { path, version, hash } = await downloadUpdate();
  const UPDATE = 2; // PluginInstallType.UPDATE
  await (window as any).DeckyBackend.call(
    "utilities/install_plugin", `file://${path}`, "Deck Macros", version, hash, UPDATE);
}

export const TRIGGERS = [
  { data: "", label: "Aucun" },
  ...["L4", "L5", "R4", "R5", "L4+L5", "L4+R4", "L4+R5", "L5+R4", "L5+R5", "R4+R5"]
    .map((t) => ({ data: t, label: t.replace("+", " + ") })),
];
export const REPEATS = [1, 2, 3, 5, 10, 20, 50, 100, 0].map((n) => ({
  data: n, label: n === 0 ? "En boucle (jusqu'à l'arrêt)" : `${n} fois`,
}));
