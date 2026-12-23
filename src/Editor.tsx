import {
  ConfirmModal, DialogButton, DropdownItem, Focusable, Navigation, TextField, showModal, useParams,
} from "@decky/ui";
import { toaster } from "@decky/api";
import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { FaClock, FaCog, FaLink, FaPlay, FaPlus, FaUndo } from "react-icons/fa";
import { Macro, REPEATS, TRIGGERS, getState, getSteps, play, setSteps, update } from "./api";
import { Combo, Glyph } from "./Glyph";
import {
  CONTROLS, Doc, EditStep, LABELS, Placed, colorOf, endOf, fmt, fromDoc, isStick, move, newKey,
  place, removeAt, round, scaleWaits, setHolds, toDoc, vector,
} from "./steps";

export const EDITOR_ROUTE = "/deck-macros/edit/:id";

const row: CSSProperties = { display: "flex", alignItems: "center", gap: 8 };
const muted: CSSProperties = { color: "#9aa3b0", fontSize: 13 };
const small: CSSProperties = {
  minWidth: 0, width: "auto", flex: "0 0 auto", height: 36, padding: "0 12px", fontSize: 13,
  display: "flex", alignItems: "center", justifyContent: "center", gap: 6,
};

const CSS = `
.dm-step { border: 2px solid transparent; transition: background .12s, border-color .12s; }
.dm-focus { border-color: #fff !important; background: #323a46 !important; }
.dm-pick { border: 2px solid transparent; border-radius: 10px; padding: 3px; }
.dm-pick.dm-on { background: #1a9fff55; border-color: #1a9fff; }
`;

function Stepper({ label, value, min, onChange, note }: {
  label: string; value: number; min: number; onChange: (v: number) => void; note?: string;
}) {
  const button = (d: number, text: string) => (
    <DialogButton style={{ ...small, flex: "1 1 0", padding: 0 }}
      onClick={() => onChange(round(Math.max(min, value + d)))}>{text}</DialogButton>
  );
  return (
    <div style={{ marginTop: 14 }}>
      <div style={{ ...row, justifyContent: "space-between", marginBottom: 6 }}>
        <span>{label} {note && <span style={muted}>{note}</span>}</span>
        <b style={{ fontSize: 18 }}>{value < 0 ? "−" : ""}{fmt(value)}</b>
      </div>
      <Focusable flow-children="row" style={{ display: "flex", gap: 6 }}>
        {button(-1, "−1 s")}{button(-0.1, "−100 ms")}{button(-0.01, "−10 ms")}
        {button(0.01, "+10 ms")}{button(0.1, "+100 ms")}{button(1, "+1 s")}
      </Focusable>
    </div>
  );
}

function Picker({ children }: { children: ReactNode }) {
  return (
    <Focusable flow-children="row" style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
      {children}
    </Focusable>
  );
}

function Pick({ on, onPick, children }: { on: boolean; onPick: () => void; children: ReactNode }) {
  return (
    <Focusable className={`dm-pick${on ? " dm-on" : ""}`} focusClassName="dm-focus" noFocusRing
      onActivate={onPick} onClick={onPick}>{children}</Focusable>
  );
}

const DIRECTIONS: [number, number][] =
  [[0, -1], [1, -1], [1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1]];

function StepModal({ initial, first, title, onSave, closeModal }: {
  initial: EditStep; first: boolean; title: string;
  onSave: (s: EditStep) => void; closeModal?: () => void;
}) {
  const [step, setStep] = useState(initial);
  const vec = vector(step);
  const force = Math.min(1, Math.hypot(...vec));

  const setStick = (control: string, [x, y]: [number, number], strength: number) => {
    const len = Math.hypot(x, y) || 1;
    const k = (32767 * strength) / len;
    setStep({ ...step, control, span: step.hold, samples: [[0, Math.round(x * k), Math.round(y * k)]] });
  };
  const pick = (control: string) => {
    if (control === step.control) return;
    if (!isStick(control)) setStep({ ...step, control, samples: undefined, span: undefined });
    else if (isStick(step.control)) setStep({ ...step, control });
    else setStick(control, [0, -1], 1);
  };

  return (
    <ConfirmModal strTitle={title} strOKButtonText="Valider" strCancelButtonText="Annuler"
      closeModal={closeModal} onOK={() => onSave(step)}>
      <style>{CSS}</style>
      <Picker>
        {CONTROLS.map((c) => (
          <Pick key={c} on={c === step.control} onPick={() => pick(c)}>
            <Glyph control={c} vec={c === step.control ? vec : [0, 0]} size={42} />
          </Pick>
        ))}
      </Picker>
      <div style={{ ...muted, marginTop: 4 }}>{LABELS[step.control] ?? step.control}</div>
      {isStick(step.control) && (
        <div style={{ marginTop: 10 }}>
          <div style={{ marginBottom: 4 }}>
            Direction <span style={muted}>
              {(step.samples?.length ?? 0) > 1
                ? "mouvement enregistré, choisir une direction le remplace"
                : `force ${Math.round(force * 100)} %`}
            </span>
          </div>
          <Picker>
            {DIRECTIONS.map((d) => {
              const n = Math.hypot(...d);
              const on = step.samples?.length === 1 && force > 0
                && (d[0] * vec[0] + d[1] * vec[1]) / n / force > 0.99;
              return (
                <Pick key={d.join()} on={on} onPick={() => setStick(step.control, d, force || 1)}>
                  <Glyph control={step.control} vec={[d[0] / n, d[1] / n]} size={36} />
                </Pick>
              );
            })}
            {step.samples?.length === 1 && [0.25, 0.5, 0.75, 1].map((f) => (
              <DialogButton key={f} style={small} onClick={() => setStick(step.control, vec, f)}>
                {f * 100} %
              </DialogButton>
            ))}
          </Picker>
        </div>
      )}
      <Stepper label={first ? "Attente au départ" : "Attente avant"} value={step.gap}
        min={first ? 0 : Math.min(0, initial.gap)} onChange={(gap) => setStep({ ...step, gap })}
        note={step.gap < 0 ? "commence pendant l'étape précédente" : undefined} />
      <Stepper label="Durée de l'appui" value={step.hold} min={0.02}
        onChange={(hold) => setStep({ ...step, hold })} />
    </ConfirmModal>
  );
}

function SettingsModal({ macro, doc, onSave, closeModal }: {
  macro: Macro; doc: Doc; closeModal?: () => void;
  onSave: (m: Macro, d: Doc) => void;
}) {
  const [m, setM] = useState(macro);
  const [d, setD] = useState(doc);
  return (
    <ConfirmModal strTitle="Réglages de la macro" strOKButtonText="Valider" strCancelButtonText="Annuler"
      closeModal={closeModal} onOK={() => onSave(m, d)}>
      <TextField label="Nom" value={m.name} onChange={(e) => setM({ ...m, name: e.target.value })} />
      <DropdownItem label="Bouton" rgOptions={TRIGGERS} selectedOption={m.trigger}
        onChange={(o) => setM({ ...m, trigger: o.data })} />
      <DropdownItem label="Répétitions" rgOptions={REPEATS} selectedOption={m.repeat}
        onChange={(o) => setM({ ...m, repeat: o.data })} />
      <Stepper label="Pause à la fin" note="avant la répétition suivante" value={d.tail} min={0}
        onChange={(tail) => setD({ ...d, tail })} />
      <div style={{ margin: "14px 0 6px" }}>
        Toutes les attentes <span style={muted}>total {fmt(fromDoc(d).duration)}</span>
      </div>
      <Focusable flow-children="row" style={{ display: "flex", gap: 6 }}>
        {[[0.5, "÷ 2"], [0.9, "−10 %"], [1.1, "+10 %"], [2, "× 2"]].map(([f, label]) => (
          <DialogButton key={label} style={{ ...small, flex: "1 1 0" }}
            onClick={() => setD(scaleWaits(d, f as number))}>{label}</DialogButton>
        ))}
      </Focusable>
      <div style={{ margin: "14px 0 6px" }}>
        Même durée pour tous les appuis <span style={muted}>hors sticks et gâchettes</span>
      </div>
      <Focusable flow-children="row" style={{ display: "flex", gap: 6 }}>
        {[0.05, 0.08, 0.1, 0.15, 0.2].map((h) => (
          <DialogButton key={h} style={{ ...small, flex: "1 1 0" }}
            onClick={() => setD(setHolds(d, h))}>{fmt(h)}</DialogButton>
        ))}
      </Focusable>
    </ConfirmModal>
  );
}

/** Frise à l'échelle ; les étapes simultanées sont réparties sur plusieurs lignes. */
function Timeline({ placed, total, focused }: { placed: Placed[]; total: number; focused: number }) {
  const lanes: number[] = [];
  const bars = placed.map((s) => {
    let lane = lanes.findIndex((end) => end <= s.start + 1e-6);
    if (lane < 0) lane = lanes.length < 3 ? lanes.push(0) - 1 : 2;
    lanes[lane] = Math.max(lanes[lane], s.end);
    return { s, lane };
  });
  const height = Math.max(1, lanes.length) * 13 + 7;
  return (
    <div>
      <div style={{ position: "relative", height, background: "#12161c", borderRadius: 6, overflow: "hidden" }}>
        {bars.map(({ s, lane }, i) => (
          <div key={s.key} style={{
            position: "absolute", top: 5 + lane * 13, height: 10, borderRadius: 3, minWidth: 4,
            left: `${(s.start / (total || 1)) * 100}%`, width: `${(s.hold / (total || 1)) * 100}%`,
            background: i === focused ? "#fff" : colorOf(s.control),
          }} />
        ))}
      </div>
      <div style={{ ...muted, display: "flex", justifyContent: "space-between", fontSize: 11, marginTop: 2 }}>
        <span>0</span><span>{fmt(total / 2)}</span><span>{fmt(total)}</span>
      </div>
    </div>
  );
}

export function EditorPage() {
  const { id } = useParams<{ id: string }>();
  const [macro, setMacro] = useState<Macro | null>(null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [missing, setMissing] = useState(false);
  const [undoCount, setUndoCount] = useState(0);
  const [focused, setFocused] = useState(-1);
  const history = useRef<Doc[]>([]);
  const current = useRef<Doc | null>(null);
  const saving = useRef<Promise<unknown>>(Promise.resolve());

  const show = (d: Doc) => { current.current = d; setDoc(d); };
  const loadMacro = async () => {
    const m = (await getState()).macros.find((x) => x.id === id);
    setMacro(m ?? null);
    return m;
  };

  useEffect(() => {
    (async () => {
      const [m, data] = await Promise.all([loadMacro(), getSteps(id)]);
      if (m && data) show(toDoc(data.steps, data.duration));
      else setMissing(true);
    })().catch((e) => { console.error(e); setMissing(true); });
  }, [id]);

  // Les enregistrements se suivent dans l'ordre, sans se doubler.
  const save = (d: Doc) => {
    const { steps, duration } = fromDoc(d);
    saving.current = saving.current.then(() => setSteps(id, steps, duration)).catch((e) => {
      console.error(e);
      toaster.toast({ title: "Modification non enregistrée", body: String(e?.message ?? e) });
    });
  };
  const change = (fn: (d: Doc) => Doc) => {
    const before = current.current;
    if (!before) return;
    const after = fn(before);
    if (after === before) return;
    history.current.push(before);
    setUndoCount(history.current.length);
    show(after);
    save(after);
  };
  const undo = () => {
    const d = history.current.pop();
    if (!d) return;
    setUndoCount(history.current.length);
    show(d);
    save(d);
  };

  // Selon la version de Steam, onActivate et onClick peuvent partir ensemble.
  const lastOpen = useRef(0);
  const editStep = (i: number) => {
    if (Date.now() - lastOpen.current < 300) return;
    lastOpen.current = Date.now();
    const step = current.current!.steps[i];
    showModal(<StepModal initial={step} first={i === 0} title={`Étape ${i + 1}`}
      onSave={(s) => change((d) => ({ ...d, steps: d.steps.map((x) => (x.key === s.key ? s : x)) }))} />);
  };
  const addAt = (i: number) => showModal(
    <StepModal first={i === 0} title="Nouvelle étape"
      initial={{ key: newKey(), control: "A", gap: i === 0 ? 0 : 0.3, hold: 0.1 }}
      onSave={(s) => change((d) => ({ ...d, steps: [...d.steps.slice(0, i), s, ...d.steps.slice(i)] }))} />
  );
  const copyAt = (i: number) => change((d) => ({
    ...d, steps: [...d.steps.slice(0, i + 1),
      { ...d.steps[i], key: newKey(), gap: Math.max(0.1, d.steps[i].gap) }, ...d.steps.slice(i + 1)],
  }));

  const test = async () => {
    await saving.current;
    if (!(await play(id))) return;
    const ui = (window as any).SteamUIStore;
    if (ui?.BCanNavigateToRunningApp?.()) ui.NavigateToRunningApp(false);
    else Navigation.NavigateBack();
  };

  const page: CSSProperties = {
    position: "absolute", top: 40, bottom: 40, left: 0, right: 0, padding: "14px 28px 0",
    display: "flex", flexDirection: "column", gap: 10, boxSizing: "border-box",
    background: "#1b2028", color: "#e8ebf0",
  };
  if (missing) return (
    <div style={page}>
      Macro introuvable.
      <DialogButton style={small} onClick={() => Navigation.NavigateBack()}>Retour</DialogButton>
    </div>
  );
  if (!macro || !doc) return <div style={page}>Chargement…</div>;

  const placed = place(doc.steps);
  const total = endOf(placed) + doc.tail;

  return (
    <div style={page}>
      <style>{CSS}</style>
      <div style={{ ...row, justifyContent: "space-between" }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontSize: 22, fontWeight: 700, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
            {macro.name}
          </div>
          <div style={{ ...muted, ...row, height: 28 }}>
            {macro.trigger ? <Combo value={macro.trigger} size={24} /> : "Sans bouton"}
            <span>· {macro.repeat === 0 ? "en boucle" : `${macro.repeat} fois`} · {doc.steps.length} étapes · {fmt(total)}</span>
          </div>
        </div>
        <Focusable flow-children="row" style={{ display: "flex", gap: 8, flexShrink: 0 }}>
          <DialogButton style={small} onClick={test}><FaPlay /> Tester</DialogButton>
          <DialogButton style={small} onClick={() => addAt(doc.steps.length)}><FaPlus /> Ajouter</DialogButton>
          <DialogButton style={small} disabled={!undoCount} onClick={undo}><FaUndo /> Annuler</DialogButton>
          <DialogButton style={small} onClick={() => showModal(
            <SettingsModal macro={macro} doc={doc} onSave={async (m, d) => {
              if (d !== doc) change(() => d);
              await update(id, m.name, m.trigger, m.repeat);
              await loadMacro();
            }} />
          )}><FaCog /> Réglages</DialogButton>
        </Focusable>
      </div>
      <Timeline placed={placed} total={total} focused={focused} />
      <Focusable flow-children="column" style={{ flex: 1, minHeight: 0, overflowY: "auto", paddingBottom: 16 }}>
        {placed.length === 0 && <div style={muted}>Aucune étape. Choisis « Ajouter » pour commencer.</div>}
        {placed.map((s, i) => (
          <div key={s.key}>
            <div style={{ ...row, ...muted, height: 24, paddingLeft: 26, gap: 6 }}>
              {s.gap < -0.0005
                ? <><FaLink size={11} /> pendant l'étape précédente</>
                : <><FaClock size={11} /> {s.gap < 0.0005 ? "sans attente" : fmt(s.gap)}</>}
            </div>
            <Focusable flow-children="row" className="dm-row" style={{ display: "flex", gap: 6 }}>
              <Focusable className="dm-step" focusClassName="dm-focus" noFocusRing
                onActivate={() => editStep(i)} onClick={() => editStep(i)}
                onOKActionDescription="Modifier"
                onSecondaryButton={() => copyAt(i)} onSecondaryActionDescription="Dupliquer"
                onOptionsButton={() => addAt(i + 1)} onOptionsActionDescription="Insérer après"
                onGamepadFocus={() => setFocused(i)} onGamepadBlur={() => setFocused(-1)}
                style={{ ...row, flex: 1, minWidth: 0, gap: 14, background: "#262d38", borderRadius: 10, padding: "5px 14px" }}>
                <span style={{ ...muted, width: 24, textAlign: "right" }}>{i + 1}</span>
                <Glyph control={s.control} vec={vector(s)} size={42} />
                <span style={{ width: 170, fontWeight: 600 }}>{LABELS[s.control] ?? s.control}</span>
                <div style={{ flex: 1, height: 8, background: "#171c23", borderRadius: 4 }}>
                  <div style={{
                    height: 8, borderRadius: 4, background: colorOf(s.control), minWidth: 6,
                    width: `${Math.min(100, Math.sqrt(s.hold / 3) * 100)}%`,
                  }} />
                </div>
                <span style={{ width: 76, textAlign: "right", fontWeight: 600 }}>{fmt(s.hold)}</span>
                <span style={{ ...muted, width: 84, textAlign: "right" }}>à {fmt(s.start)}</span>
              </Focusable>
              <DialogButton style={{ ...small, height: "auto" }} disabled={i === 0}
                onClick={() => change((d) => ({ ...d, steps: move(d.steps, i, -1) }))}>↑</DialogButton>
              <DialogButton style={{ ...small, height: "auto" }} disabled={i === placed.length - 1}
                onClick={() => change((d) => ({ ...d, steps: move(d.steps, i, 1) }))}>↓</DialogButton>
              <DialogButton style={{ ...small, height: "auto" }}
                onClick={() => change((d) => ({ ...d, steps: removeAt(d.steps, i) }))}>✕</DialogButton>
            </Focusable>
          </div>
        ))}
        {doc.tail > 0.0005 && (
          <div style={{ ...row, ...muted, height: 28, paddingLeft: 26, gap: 6 }}>
            <FaClock size={11} /> {fmt(doc.tail)} de pause à la fin
          </div>
        )}
      </Focusable>
    </div>
  );
}
