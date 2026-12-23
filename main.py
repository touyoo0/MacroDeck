"""Deck Macros : enregistre et rejoue les entrées de la manette virtuelle Steam.

- Boutons arrière : lus dans les rapports bruts du Deck (/dev/hidraw*).
- Macro : événements evdev de la manette virtuelle Steam, celle que voit le jeu.
  La lecture réécrit ces mêmes événements dans le même périphérique.
"""
import asyncio
import glob
import json
import os
import select
import struct
import threading
import time
import uuid

import decky

EVENT = struct.Struct("llHHi")
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
VALVE, VIRTUAL_PAD = "28de", "11ff"
DECK_HID = "000028DE:00001205"
MAX_EVENTS = 200_000


def back_buttons(report):
    """Boutons arrière enfoncés, ou None si ce n'est pas un rapport d'état du Deck."""
    if len(report) < 15 or report[0] != 1 or report[1] != 0 or report[2] != 9:
        return None
    held = set()
    if report[13] & 0x02:
        held.add("L4")
    if report[9] & 0x80:
        held.add("L5")
    if report[13] & 0x04:
        held.add("R4")
    if report[10] & 0x01:
        held.add("R5")
    return held


def read_text(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def find_pads():
    return [
        "/dev/input/" + os.path.basename(p)
        for p in glob.glob("/sys/class/input/event*")
        if read_text(p + "/device/id/vendor") == VALVE
        and read_text(p + "/device/id/product") == VIRTUAL_PAD
    ]


def find_hidraws():
    return [
        "/dev/" + os.path.basename(p)
        for p in glob.glob("/sys/class/hidraw/hidraw*")
        if DECK_HID in read_text(p + "/device/uevent").upper()
    ]


class Engine:
    def __init__(self, store_path, notify, log):
        self.store_path = store_path
        self.notify = notify
        self.log = log
        self.lock = threading.RLock()
        self.macros = self._load()
        self.mode = "idle"  # idle | armed | recording | playing
        self.playing_id = None
        self.pads = {}  # chemin -> fd
        self.hids = {}
        self.active_pad = None
        self.held = set()
        self.combo = set()
        self.ignore_combo = False
        self.events = []
        self.rec_start = 0.0
        self.rec_pad = None
        self.closing = threading.Event()
        self.stop_play = threading.Event()
        self.player = None
        self.thread = None

    # ---- stockage
    def _load(self):
        try:
            with open(self.store_path, encoding="utf-8") as f:
                return json.load(f)["macros"]
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError) as e:
            self.log.error(f"macros.json illisible, mis de côté : {e}")
            os.replace(self.store_path, self.store_path + ".bak")
            return []

    def save(self):
        tmp = self.store_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"macros": self.macros}, f, ensure_ascii=False)
        os.replace(tmp, self.store_path)

    def get(self, macro_id):
        return next((m for m in self.macros if m["id"] == macro_id), None)

    def state(self):
        with self.lock:
            return {
                "mode": self.mode,
                "playing": self.playing_id,
                "pad": bool(self.pads),
                "deck": bool(self.hids),
                "macros": [
                    {
                        "id": m["id"],
                        "name": m["name"],
                        "trigger": m["trigger"],
                        "repeat": m["repeat"],
                        "duration": m["duration"],
                        "presses": sum(
                            1 for _, t, c, v in m["events"]
                            if v and (t == EV_KEY or (t == EV_ABS and c in (16, 17)))
                        ),
                    }
                    for m in self.macros
                ],
            }

    # ---- cycle de vie
    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def close(self):
        self.stop()
        player = self.player
        if player:
            player.join(2)
        self.closing.set()
        if self.thread:
            self.thread.join(2)
        for fd in [*self.pads.values(), *self.hids.values()]:
            os.close(fd)
        self.pads, self.hids = {}, {}

    def _sync(self, table, paths, flags):
        with self.lock:
            for path in list(table):
                if path not in paths:
                    os.close(table.pop(path))
            for path in paths:
                if path not in table:
                    try:
                        table[path] = os.open(path, flags | os.O_NONBLOCK)
                    except OSError as e:
                        self.log.warning(f"Ouverture de {path} impossible : {e}")

    def _drop(self, table, path):
        with self.lock:
            fd = table.pop(path, None)
            if fd is not None:
                os.close(fd)

    def _run(self):
        next_scan = 0.0
        while not self.closing.is_set():
            try:
                if time.monotonic() >= next_scan:
                    next_scan = time.monotonic() + 2
                    self._sync(self.pads, find_pads(), os.O_RDWR)
                    self._sync(self.hids, find_hidraws(), os.O_RDONLY)
                self._poll()
            except Exception as e:  # le thread ne doit jamais mourir
                self.log.error(f"Erreur de lecture : {e!r}")
                self.closing.wait(0.5)

    def _poll(self):
        fds = {fd: (self.pads, p) for p, fd in self.pads.items()}
        fds.update({fd: (self.hids, p) for p, fd in self.hids.items()})
        if not fds:
            self.closing.wait(0.2)
            return
        for fd in select.select(list(fds), [], [], 0.2)[0]:
            table, path = fds[fd]
            is_pad = table is self.pads
            try:
                data = os.read(fd, EVENT.size * 64 if is_pad else 64)
            except BlockingIOError:
                continue
            except OSError:
                data = b""
            if not data:
                self._drop(table, path)
            elif is_pad:
                self.on_pad(path, data)
            else:
                held = back_buttons(data)
                if held is not None and held != self.held:
                    self.on_back(held)

    # ---- entrées
    def on_pad(self, path, data):
        with self.lock:
            if self.mode == "playing":
                return  # écho de notre propre lecture
            self.active_pad = path
            if self.mode != "recording":
                return
            if self.rec_pad is None:
                self.rec_pad = path
            if path != self.rec_pad:
                return
            for sec, usec, etype, code, value in EVENT.iter_unpack(data):
                if etype not in (EV_KEY, EV_ABS) or value == 2 and etype == EV_KEY:
                    continue
                t = sec + usec / 1e6 - self.rec_start
                if t >= 0:
                    self.events.append([round(t, 4), etype, code, value])
            if len(self.events) > MAX_EVENTS:
                self._finish_recording()

    def on_back(self, held):
        """Déclenche au relâchement, pour distinguer L4 seul de L4+R4."""
        with self.lock:
            pressed = held - self.held
            self.held = held
            if pressed and self.mode == "playing":
                self.stop()
                self.ignore_combo = True
            elif pressed and self.mode == "recording":
                self._finish_recording()
                self.ignore_combo = True
            self.combo |= held
            if held:
                return
            combo, self.combo = "+".join(sorted(self.combo)), set()
            if self.ignore_combo:
                self.ignore_combo = False
            elif self.mode == "armed":
                self.mode = "recording"
                self.events, self.rec_pad = [], None
                self.rec_start = time.time()
                self.notify("Enregistrement en cours", "Bouton arrière pour terminer")
            elif self.mode == "idle":
                macro = next((m for m in self.macros if m["trigger"] == combo), None)
                if macro:
                    self.play(macro["id"])

    # ---- enregistrement
    def arm(self):
        with self.lock:
            if self.mode == "idle":
                self.mode = "armed"

    def _finish_recording(self):
        duration = time.time() - self.rec_start
        self.mode = "idle"
        events, self.events = self.events, []
        if not events:
            self.notify("Rien d'enregistré", "Aucune touche reçue du jeu")
            return
        # Supprime l'attente avant la première touche, garde celle de la fin
        # (utile quand la macro boucle après un chargement).
        t0 = events[0][0]
        macro = {
            "id": uuid.uuid4().hex,
            "name": f"Macro {len(self.macros) + 1}",
            "trigger": "",
            "repeat": 1,
            "duration": round(max(duration, events[-1][0]) - t0, 3),
            "events": [[round(t - t0, 4), e, c, v] for t, e, c, v in events],
        }
        self.macros.append(macro)
        self.save()
        self.notify("Macro enregistrée", macro["name"])

    # ---- lecture
    def play(self, macro_id, delay=0.0):
        with self.lock:
            macro = self.get(macro_id)
            if not macro or self.mode != "idle":
                return False
            if not self.pads:
                self.notify("Lecture impossible", "Manette virtuelle Steam introuvable")
                return False
            path = self.active_pad if self.active_pad in self.pads else next(iter(self.pads))
            # Descripteur à part : la boucle de lecture peut fermer le sien.
            try:
                fd = os.dup(self.pads[path])
            except OSError as e:
                self.notify("Lecture impossible", str(e))
                return False
            self.mode, self.playing_id = "playing", macro_id
            self.stop_play.clear()
            self.player = threading.Thread(
                target=self._play, args=(fd, list(macro["events"]), macro["duration"],
                                         macro["repeat"], delay), daemon=True)
            self.player.start()
            return True

    def _play(self, fd, events, duration, repeat, delay):
        touched = {(e, c) for _, e, c, _ in events}
        syn = EVENT.pack(0, 0, EV_SYN, 0, 0)

        def release():
            os.write(fd, b"".join(EVENT.pack(0, 0, e, c, 0) for e, c in touched) + syn)

        try:
            start = time.monotonic() + delay
            done = 0
            while not self.stop_play.is_set() and (repeat == 0 or done < repeat):
                for t, etype, code, value in events:
                    if self.stop_play.wait(max(0, start + t - time.monotonic())):
                        break
                    os.write(fd, EVENT.pack(0, 0, etype, code, value) + syn)
                else:
                    self.stop_play.wait(max(0, start + duration - time.monotonic()))
                    release()
                    # Au moins 50 ms entre deux tours
                    self.stop_play.wait(0.05)
                    start = time.monotonic()
                    done += 1
        except OSError as e:
            self.log.error(f"Lecture interrompue : {e}")
            self.notify("Macro interrompue", "La manette virtuelle a disparu")
        finally:
            try:
                release()
            except OSError:
                pass
            # Laisse passer l'écho des derniers événements
            time.sleep(0.05)
            os.close(fd)
            with self.lock:
                self.mode, self.playing_id = "idle", None

    def stop(self):
        with self.lock:
            if self.mode == "playing":
                self.stop_play.set()
            elif self.mode == "recording":
                self._finish_recording()
            elif self.mode == "armed":
                self.mode = "idle"

    # ---- gestion
    def update(self, macro_id, name=None, trigger=None, repeat=None):
        with self.lock:
            macro = self.get(macro_id)
            if not macro:
                return
            if name is not None and name.strip():
                macro["name"] = name.strip()[:60]
            if trigger is not None:
                trigger = "+".join(sorted(trigger.split("+"))) if trigger else ""
                for other in self.macros:
                    if trigger and other["trigger"] == trigger:
                        other["trigger"] = ""
                macro["trigger"] = trigger
            if repeat is not None:
                macro["repeat"] = max(0, int(repeat))
            self.save()

    def delete(self, macro_id):
        with self.lock:
            if self.playing_id == macro_id:
                self.stop()
            self.macros = [m for m in self.macros if m["id"] != macro_id]
            self.save()


class Plugin:
    async def _main(self):
        loop = asyncio.get_running_loop()

        def notify(title, body):
            asyncio.run_coroutine_threadsafe(decky.emit("deck_macros_toast", title, body), loop)

        os.makedirs(decky.DECKY_PLUGIN_SETTINGS_DIR, exist_ok=True)
        self.engine = Engine(
            os.path.join(decky.DECKY_PLUGIN_SETTINGS_DIR, "macros.json"), notify, decky.logger)
        self.engine.start()
        decky.logger.info("Deck Macros démarré")

    async def _unload(self):
        self.engine.close()

    async def get_state(self):
        return self.engine.state()

    async def arm(self):
        self.engine.arm()

    async def stop(self):
        self.engine.stop()

    async def play(self, macro_id: str):
        return self.engine.play(macro_id, 1.5)

    async def update(self, macro_id: str, name=None, trigger=None, repeat=None):
        self.engine.update(macro_id, name, trigger, repeat)

    async def delete(self, macro_id: str):
        self.engine.delete(macro_id)
