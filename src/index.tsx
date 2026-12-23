import {
  ButtonItem, ConfirmModal, DropdownItem, Field, Navigation, PanelSection,
  PanelSectionRow, TextField, showModal, staticClasses,
} from "@decky/ui";
import { addEventListener, callable, definePlugin, removeEventListener, toaster } from "@decky/api";
import { useEffect, useState } from "react";
import { FaGamepad } from "react-icons/fa";

interface Macro {
  id: string; name: string; trigger: string; repeat: number; duration: number; presses: number;
}
interface State {
  mode: "idle" | "armed" | "recording" | "playing";
  playing: string | null; pad: boolean; deck: boolean; output: string; macros: Macro[];
}

const getState = callable<[], State>("get_state");
const diagnostic = callable<[], string[]>("diagnostic");
const setOutput = callable<[output: string], void>("set_output");
const arm = callable<[], void>("arm");
const stop = callable<[], void>("stop");
const play = callable<[id: string], boolean>("play");
const update = callable<
  [id: string, name: string | null, trigger: string | null, repeat: number | null], void
>("update");
const remove = callable<[id: string], void>("delete");

const TRIGGERS = [
  { data: "", label: "Aucun" },
  ...["L4", "L5", "R4", "R5", "L4+L5", "L4+R4", "L4+R5", "L5+R4", "L5+R5", "R4+R5"]
    .map((t) => ({ data: t, label: t.replace("+", " + ") })),
];
const REPEATS = [1, 2, 3, 5, 10, 20, 50, 100, 0].map((n) => ({
  data: n, label: n === 0 ? "En boucle (jusqu'à l'arrêt)" : `${n} fois`,
}));

const OUTPUTS = [
  { data: "auto", label: "Automatique" },
  { data: "steam", label: "Manette Steam" },
  { data: "uinput", label: "Manette de secours" },
];

function RenameModal({ macro, done, closeModal }: {
  macro: Macro; done: () => void; closeModal?: () => void;
}) {
  const [name, setName] = useState(macro.name);
  return (
    <ConfirmModal
      strTitle="Renommer la macro" strOKButtonText="Enregistrer" strCancelButtonText="Annuler"
      closeModal={closeModal}
      onOK={async () => { await update(macro.id, name, null, null); done(); }}
    >
      <TextField label="Nom" value={name} onChange={(e) => setName(e.target.value)} />
    </ConfirmModal>
  );
}

const describe = (m: Macro) =>
  `${m.trigger ? m.trigger.replace("+", " + ") : "Sans bouton"} · ${m.presses} appuis · ${m.duration.toFixed(1)} s`;

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const refresh = () => getState().then(setState).catch(console.error);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 700);
    return () => clearInterval(timer);
  }, []);

  if (!state) return <PanelSection title="Chargement…" />;

  const macro = state.macros.find((m) => m.id === selected);

  if (state.mode !== "idle") {
    const text = {
      armed: "Prêt. Retourne en jeu, appuie sur un bouton arrière (L4, L5, R4 ou R5) pour commencer, puis de nouveau pour terminer.",
      recording: "Enregistrement en cours…",
      playing: `Lecture : ${state.macros.find((m) => m.id === state.playing)?.name ?? ""}`,
    }[state.mode];
    return (
      <PanelSection title="En cours">
        <PanelSectionRow><Field focusable description={text} /></PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => stop().then(refresh)}>
            {state.mode === "armed" ? "Annuler" : "Arrêter"}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  if (macro) {
    return (
      <PanelSection title={macro.name}>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => setSelected(null)}>← Retour</ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" description={describe(macro)} onClick={async () => {
            if (await play(macro.id)) Navigation.CloseSideMenus();
          }}>Lancer</ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <DropdownItem label="Bouton" rgOptions={TRIGGERS} selectedOption={macro.trigger}
            onChange={(o) => update(macro.id, null, o.data, null).then(refresh)} />
        </PanelSectionRow>
        <PanelSectionRow>
          <DropdownItem label="Répétitions" rgOptions={REPEATS} selectedOption={macro.repeat}
            onChange={(o) => update(macro.id, null, null, o.data).then(refresh)} />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below"
            onClick={() => showModal(<RenameModal macro={macro} done={refresh} />)}>
            Renommer
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => showModal(
            <ConfirmModal strTitle="Supprimer la macro ?" strDescription={macro.name}
              strOKButtonText="Supprimer" strCancelButtonText="Annuler" bDestructiveWarning
              onOK={async () => { await remove(macro.id); setSelected(null); refresh(); }} />
          )}>Supprimer</ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  return (
    <>
      <PanelSection title="Enregistrer">
        {!state.deck && (
          <PanelSectionRow>
            <Field focusable label="Attention" description="Boutons du Deck introuvables." />
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={!state.deck}
            description="Un bouton arrière démarre l'enregistrement, puis le termine."
            onClick={async () => { await arm(); Navigation.CloseSideMenus(); }}>
            Nouvelle macro
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
      <PanelSection title="Mes macros">
        {state.macros.length === 0 && (
          <PanelSectionRow><Field description="Aucune macro pour l'instant." /></PanelSectionRow>
        )}
        {state.macros.map((m) => (
          <PanelSectionRow key={m.id}>
            <ButtonItem layout="below" description={describe(m)} onClick={() => setSelected(m.id)}>
              {m.name}
            </ButtonItem>
          </PanelSectionRow>
        ))}
      </PanelSection>
      <PanelSection title="Réglages">
        <PanelSectionRow>
          <DropdownItem label="Envoi des touches" rgOptions={OUTPUTS} selectedOption={state.output}
            description="À changer si le jeu ne réagit pas à la macro."
            onChange={(o) => setOutput(o.data).then(refresh)} />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={async () => {
            const lines = await diagnostic();
            showModal(
              <ConfirmModal strTitle="Diagnostic" bAlertDialog strOKButtonText="Fermer"
                strDescription={<div style={{ fontSize: 13 }}>
                  {lines.map((l, i) => <div key={i}>{l}</div>)}
                </div>} />
            );
          }}>Diagnostic</ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </>
  );
}

export default definePlugin(() => {
  const listener = addEventListener<[title: string, body: string]>(
    "deck_macros_toast", (title, body) => { toaster.toast({ title, body, duration: 2500 }); });
  return {
    name: "Deck Macros",
    titleView: <div className={staticClasses.Title}>Deck Macros</div>,
    content: <Content />,
    icon: <FaGamepad />,
    onDismount() { removeEventListener("deck_macros_toast", listener); },
  };
});
