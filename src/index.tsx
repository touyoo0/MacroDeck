import {
  ButtonItem, ConfirmModal, DropdownItem, Field, Navigation, PanelSection,
  PanelSectionRow, TextField, showModal, staticClasses,
} from "@decky/ui";
import { addEventListener, definePlugin, removeEventListener, routerHook, toaster } from "@decky/api";
import { useEffect, useState } from "react";
import { FaGamepad } from "react-icons/fa";
import {
  Macro, REPEATS, State, TRIGGERS, UpdateState, arm, checkUpdate, create, diagnostic, duplicate,
  getState, getUpdate, installUpdate, play, remove, setOutput, stop, update,
} from "./api";
import { EDITOR_ROUTE, EditorPage } from "./Editor";
import { Combo } from "./Glyph";

const openEditor = (id: string) => {
  Navigation.Navigate(EDITOR_ROUTE.replace(":id", id));
  Navigation.CloseSideMenus();
};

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

const describe = (m: Macro) => (
  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
    {m.trigger ? <Combo value={m.trigger} size={22} /> : "Sans bouton"}
    <span>· {m.presses} appuis · {m.duration.toFixed(1)} s</span>
  </span>
);

function Updates() {
  const [info, setInfo] = useState<UpdateState | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { getUpdate().then(setInfo).catch(console.error); }, []);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await action();
    } catch (e: any) {
      toaster.toast({ title: "Mise à jour impossible", body: String(e?.message ?? e) });
    }
    setBusy(false);
  };
  const update = info?.update;
  return (
    <PanelSection title="Mises à jour">
      <PanelSectionRow>
        {update ? (
          <ButtonItem layout="below" disabled={busy} onClick={() => run(installUpdate)}
            description={update.notes || undefined}>
            {busy ? "Téléchargement…" : `Mettre à jour vers ${update.version}`}
          </ButtonItem>
        ) : (
          <ButtonItem layout="below" disabled={busy} description={info ? `Version ${info.version}` : undefined}
            onClick={() => run(async () => {
              const result = await checkUpdate();
              setInfo(result);
              if (result.error) throw new Error(result.error);
              if (!result.update) toaster.toast({ title: "Deck Macros", body: "Déjà à jour" });
            })}>
            {busy ? "Vérification…" : "Rechercher une mise à jour"}
          </ButtonItem>
        )}
      </PanelSectionRow>
    </PanelSection>
  );
}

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
          <ButtonItem layout="below" onClick={() => openEditor(macro.id)}>Éditer les touches</ButtonItem>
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
          <ButtonItem layout="below" onClick={async () => {
            const id = await duplicate(macro.id);
            await refresh();
            if (id) setSelected(id);
          }}>Dupliquer</ButtonItem>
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
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={async () => openEditor(await create())}>
            Créer sans enregistrer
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
      <Updates />
    </>
  );
}

export default definePlugin(() => {
  const listener = addEventListener<[title: string, body: string]>(
    "deck_macros_toast", (title, body) => { toaster.toast({ title, body, duration: 2500 }); });
  routerHook.addRoute(EDITOR_ROUTE, EditorPage, { exact: true });
  return {
    name: "Deck Macros",
    titleView: <div className={staticClasses.Title}>Deck Macros</div>,
    content: <Content />,
    icon: <FaGamepad />,
    onDismount() {
      removeEventListener("deck_macros_toast", listener);
      routerHook.removeRoute(EDITOR_ROUTE);
    },
  };
});
