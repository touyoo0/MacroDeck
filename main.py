"""Deck Macros : enregistre et rejoue les entrées de la manette virtuelle Steam.

- Enregistrement : manette virtuelle Steam (evdev) et, en parallèle, rapports
  bruts du Deck (/dev/hidraw*), utilisés si la manette virtuelle reste muette.
- Lecture : événements injectés dans la manette virtuelle Steam ou, si elle est
  muette ou verrouillée, envoyés par une manette créée avec uinput.
"""
import asyncio
import errno
import fcntl
import glob
import hashlib
import json
import os
import re
import select
import ssl
import struct
import threading
import time
import urllib.request
import uuid

import decky

EVENT = struct.Struct("llHHi")
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
VALVE, VIRTUAL_PAD = "28de", "11ff"
DECK_HID = "000028DE:00001205"
MAX_EVENTS = 200_000
ANALOG = {0, 1, 2, 3, 4, 5}  # sticks et gâchettes
REFRESH = 0.008  # rappel de la position tenue
GUARD = 0.4  # ignore les rebonds du bouton juste après un démarrage
TRIGGER_DELAY = 0.3
OWN_PAD = "Deck Macros pad"
EVIOCGRAB = 0x40044590

# (octet, masque, code evdev) d'après drivers/hid/hid-steam.c
RAW_KEYS = [
    (8, 0x80, 304), (8, 0x20, 305), (8, 0x40, 307), (8, 0x10, 308),  # A B X Y
    (8, 0x08, 310), (8, 0x04, 311),  # L1 R1
    (9, 0x10, 314), (9, 0x40, 315),  # View Menu
    (10, 0x40, 317), (11, 0x04, 318),  # L3 R3
]
PAD_KEYS = [c for _, _, c in RAW_KEYS] + [316]
PAD_AXES = {0: (-32768, 32767), 1: (-32768, 32767), 3: (-32768, 32767), 4: (-32768, 32767),
            2: (0, 255), 5: (0, 255), 16: (-1, 1), 17: (-1, 1)}
DEADZONE = 3000  # environ 9 % de la course
STICK_STEP = 128


def raw_state(report):
    """Rapport du Deck -> {(type, code): valeur} au format manette Xbox."""
    st = {(EV_KEY, c): int(bool(report[b] & m)) for b, m, c in RAW_KEYS}
    d = report[9]
    st[EV_ABS, 16] = bool(d & 2) - bool(d & 4)
    st[EV_ABS, 17] = bool(d & 8) - bool(d & 1)
    lt, rt, lx, ly, rx, ry = struct.unpack_from("<HHhhhh", report, 44)
    st[EV_ABS, 2], st[EV_ABS, 5] = min(lt >> 7, 255), min(rt >> 7, 255)
    for cx, cy, x, y in ((0, 1, lx, -ly), (3, 4, rx, -ry)):
        if x * x + y * y < DEADZONE ** 2:
            x = y = 0
        # Arrondi : évite d'enregistrer le bruit du capteur
        st[EV_ABS, cx] = max(-32768, min(32767, round(x / STICK_STEP) * STICK_STEP))
        st[EV_ABS, cy] = max(-32768, min(32767, round(y / STICK_STEP) * STICK_STEP))
    return st


def count_presses(events):
    return sum(1 for _, t, c, v in events
               if v and (t == EV_KEY or (t == EV_ABS and c in (16, 17))))


# ---- édition : événements bruts <-> étapes lisibles
KEY_NAMES = {304: "A", 305: "B", 307: "X", 308: "Y", 310: "L1", 311: "R1",
             314: "VIEW", 315: "MENU", 316: "HOME", 317: "L3", 318: "R3"}
NAME_KEYS = {v: k for k, v in KEY_NAMES.items()}
DPAD = {(16, -1): "LEFT", (16, 1): "RIGHT", (17, -1): "UP", (17, 1): "DOWN"}
NAME_DPAD = {v: k for k, v in DPAD.items()}
TRIGGERS = {2: "L2", 5: "R2"}
NAME_TRIGGERS = {v: k for k, v in TRIGGERS.items()}
STICKS = {"LS": (0, 1), "RS": (3, 4)}
AXIS_STICK = {0: ("LS", 0), 1: ("LS", 1), 3: ("RS", 0), 4: ("RS", 1)}
MIN_HOLD, MIN_RELEASE, MAX_STEPS = 0.02, 0.03, 5000


def events_to_steps(events, duration):
    """Étapes {control, start, hold[, samples, span]} triées par début.

    samples : [[t, x, y]] pour un stick, [[t, valeur]] pour une gâchette,
    t étant relatif au début de l'étape et mesuré sur la durée span.
    """
    steps, open_steps = [], {}
    sticks = {"LS": [0, 0], "RS": [0, 0]}

    def begin(name, t, sample=None):
        step = {"control": name, "start": t, "hold": 0.0}
        if sample is not None:
            step["samples"] = [[0.0, *sample]]
        open_steps[name] = step
        steps.append(step)

    def end(name, t):
        step = open_steps.pop(name, None)
        if step:
            step["hold"] = round(max(MIN_HOLD, t - step["start"]), 4)
            if "samples" in step:
                step["span"] = step["hold"]
                step["samples"] = [x for x in step["samples"]
                                   if x[0] < step["hold"]] or step["samples"][:1]

    def analog(name, t, active, sample):
        step = open_steps.get(name)
        if not active:
            end(name, t)
        elif step is None:
            begin(name, t, sample)
        else:
            dt = round(t - step["start"], 4)
            if step["samples"][-1][0] == dt:  # X et Y du même instant
                step["samples"][-1] = [dt, *sample]
            else:
                step["samples"].append([dt, *sample])

    for t, etype, code, value in events:
        if etype == EV_KEY:
            name = KEY_NAMES.get(code, f"KEY{code}")
            if not value:
                end(name, t)
            elif name not in open_steps:
                begin(name, t)
        elif code in (16, 17):
            for sign in (-1, 1):
                name = DPAD[code, sign]
                if value != sign:
                    end(name, t)
                elif name not in open_steps:
                    begin(name, t)
        elif code in TRIGGERS:
            analog(TRIGGERS[code], t, value > 10, [value])
        elif code in AXIS_STICK:
            name, i = AXIS_STICK[code]
            pos = sticks[name]
            pos[i] = value
            analog(name, t, pos[0] ** 2 + pos[1] ** 2 >= DEADZONE ** 2, pos)
    for name in list(open_steps):
        end(name, duration)
    return steps


def steps_to_events(steps):
    if len(steps) > MAX_STEPS:
        raise ValueError("trop d'étapes")
    clean = []
    for s in steps:
        start, hold = float(s["start"]), float(s["hold"])
        if not (0 <= start < 86400 and 0 <= hold < 86400):
            raise ValueError("durée invalide")
        clean.append({**s, "start": start, "hold": max(MIN_HOLD, hold)})
    clean.sort(key=lambda s: s["start"])

    # Une même commande doit être relâchée avant d'être réactivée.
    def channel(name):
        return NAME_DPAD[name][0] if name in NAME_DPAD else name

    last = {}
    for s in clean:
        s["end"] = s["start"] + s["hold"]
        prev = last.get(channel(s["control"]))
        if prev and prev["end"] > s["start"] - MIN_RELEASE:
            prev["end"] = max(prev["start"], min(prev["end"], s["start"] - MIN_RELEASE))
        last[channel(s["control"])] = s

    out = []
    for s in clean:
        name, start, stop = s["control"], s["start"], s["end"]
        if stop <= start:
            continue
        if name in STICKS or name in NAME_TRIGGERS:
            codes = STICKS.get(name) or (NAME_TRIGGERS[name],)
            samples = s.get("samples") or [[0, 255]]
            scale = s["hold"] / (float(s.get("span") or 0) or s["hold"])
            prev = (0,) * len(codes)
            for sample in samples:
                t = start + float(sample[0]) * scale
                if t >= stop:
                    break
                values = [int(v) for v in sample[1:]]
                if len(values) != len(codes):
                    raise ValueError("mouvement invalide")
                for code, v, p in zip(codes, values, prev):
                    lo, hi = PAD_AXES[code]
                    if v != p:
                        out.append([t, EV_ABS, code, max(lo, min(hi, v))])
                prev = values
            out += [[stop, EV_ABS, c, 0] for c, p in zip(codes, prev) if p]
        elif name in NAME_DPAD:
            code, sign = NAME_DPAD[name]
            out += [[start, EV_ABS, code, sign], [stop, EV_ABS, code, 0]]
        else:
            code = NAME_KEYS.get(name)
            if code is None and name.startswith("KEY") and name[3:].isdigit():
                code = int(name[3:])
            if code is None or code > 0x2FF:
                raise ValueError(f"touche inconnue : {name}")
            out += [[start, EV_KEY, code, 1], [stop, EV_KEY, code, 0]]
    out.sort(key=lambda e: e[0])
    return [[round(t, 4), e, c, v] for t, e, c, v in out]


def create_uinput_pad():
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    try:
        for etype in (EV_KEY, EV_ABS):
            fcntl.ioctl(fd, 0x40045564, etype)  # UI_SET_EVBIT
        for code in PAD_KEYS:
            fcntl.ioctl(fd, 0x40045565, code)  # UI_SET_KEYBIT
        for code, (lo, hi) in PAD_AXES.items():
            fcntl.ioctl(fd, 0x40045567, code)  # UI_SET_ABSBIT
            fcntl.ioctl(fd, 0x401C5504, struct.pack("<HHiiiiii", code, 0, 0, lo, hi, 0, 0, 0))
        # Même identifiant que les manettes virtuelles Steam : les jeux lancés
        # par Steam ignorent les autres manettes.
        fcntl.ioctl(fd, 0x405C5503, struct.pack("<HHHH80sI", 3, 0x28DE, 0x11FF, 1,
                                                 OWN_PAD.encode(), 0))
        fcntl.ioctl(fd, 0x5501)  # UI_DEV_CREATE
    except OSError:
        os.close(fd)
        raise
    return fd


def is_grabbed(fd):
    """Vrai si un autre processus s'est réservé le périphérique."""
    try:
        fcntl.ioctl(fd, EVIOCGRAB, 1)
        fcntl.ioctl(fd, EVIOCGRAB, 0)
        return False
    except OSError as e:
        return e.errno == errno.EBUSY


def users_of(paths):
    """Processus qui ont ouvert ces périphériques."""
    out = {p: set() for p in paths}
    for link in glob.glob("/proc/[0-9]*/fd/*"):
        try:
            target = os.readlink(link)
        except OSError:
            continue
        if target in out:
            out[target].add(read_text("/proc/" + link.split("/")[2] + "/comm"))
    return out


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
        and read_text(p + "/device/name") != OWN_PAD
    ]


def find_hidraws():
    return [
        "/dev/" + os.path.basename(p)
        for p in glob.glob("/sys/class/hidraw/hidraw*")
        if DECK_HID in read_text(p + "/device/uevent").upper()
    ]


# ---- mises à jour
REPO = "touyoo0/MacroDeck"
MAX_ZIP = 20_000_000


def current_version():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "package.json")) as f:
            return json.load(f)["version"]
    except (OSError, ValueError, KeyError):
        return "0.0.0"


def parse_version(text):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(map(int, m.groups())) if m else None


def fetch(url, limit):
    try:
        import certifi
        cafile = certifi.where()
    except ImportError:
        cafile = None
    req = urllib.request.Request(url, headers={"User-Agent": "deck-macros"})
    with urllib.request.urlopen(req, timeout=20,
                                context=ssl.create_default_context(cafile=cafile)) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError("fichier trop gros")
    return data


def find_update(release, current):
    """Infos de mise à jour si la release est plus récente, sinon None."""
    new, cur = parse_version(release.get("tag_name")), parse_version(current)
    if not new or not cur or new <= cur:
        return None
    version = ".".join(map(str, new))
    for asset in release.get("assets", []):
        digest = asset.get("digest") or ""
        if (asset.get("name") == f"deck-macros-{version}.zip" and digest.startswith("sha256:")
                and asset.get("browser_download_url", "").startswith(
                    f"https://github.com/{REPO}/releases/download/")):
            return {"version": version, "url": asset["browser_download_url"],
                    "hash": digest[7:], "notes": (release.get("body") or "")[:1500]}
    return None


def check_update():
    data = fetch(f"https://api.github.com/repos/{REPO}/releases/latest", 1_000_000)
    return find_update(json.loads(data), current_version())


def download_update(update, folder):
    data = fetch(update["url"], MAX_ZIP)
    if hashlib.sha256(data).hexdigest() != update["hash"]:
        raise ValueError("fichier téléchargé corrompu")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "update.zip")
    with open(path, "wb") as f:
        f.write(data)
    return path


class Engine:
    def __init__(self, store_path, notify, log):
        self.store_path = store_path
        self.notify = notify
        self.log = log
        self.lock = threading.RLock()
        self.output = "auto"  # auto | steam | uinput
        self.macros = self._load()
        self.steam_silent = any(m.get("source") == "raw" for m in self.macros)
        self.uinput_fd = None
        self.pad_count = 0
        self.last_record = "aucun"
        self.last_play = "aucune"
        self.axis_lock = threading.Lock()
        self.axes = {}  # positions tenues par la macro en cours
        self.play_fd = None
        self.play_path = None
        self.axis_fixes = 0
        self.axis_max = 0
        self.raw_events = []
        self.raw_prev = None
        self.mode = "idle"  # idle | armed | recording | playing
        self.playing_id = None
        self.pads = {}  # chemin -> fd
        self.hids = {}
        self.active_pad = None
        self.held = set()
        self.combo = set()
        self.ignore_combo = False
        self.guard_until = 0.0
        self.last_back = "aucun"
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
                data = json.load(f)
            if data.get("output") in ("steam", "uinput"):
                self.output = data["output"]
            return data["macros"]
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError) as e:
            self.log.error(f"macros.json illisible, mis de côté : {e}")
            os.replace(self.store_path, self.store_path + ".bak")
            return []

    def save(self):
        tmp = self.store_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"macros": self.macros, "output": self.output}, f, ensure_ascii=False)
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
                "output": self.output,
                "macros": [
                    {
                        "id": m["id"],
                        "name": m["name"],
                        "trigger": m["trigger"],
                        "repeat": m["repeat"],
                        "duration": m["duration"],
                        "presses": count_presses(m["events"]),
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
        if self.uinput_fd is not None:
            os.close(self.uinput_fd)
            self.uinput_fd = None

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
                if held is None:
                    continue
                if held != self.held:
                    self.on_back(held)
                if self.mode == "recording" and len(data) >= 56:
                    self.on_raw(data)

    # ---- entrées
    def on_pad(self, path, data):
        with self.lock:
            if self.mode == "playing":
                if path == self.play_path:
                    self._hold_axes(data)
                return
            self.active_pad = path
            self.pad_count += 1
            self.steam_silent = False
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

    def _hold_axes(self, data):
        """Rétablit aussitôt un axe que Steam a remis à la position réelle."""
        seen = {c: v for _, _, t, c, v in EVENT.iter_unpack(data) if t == EV_ABS}
        with self.axis_lock:
            wrong = [c for c, v in self.axes.items() if v and c in seen and abs(seen[c] - v) > 64]
            if wrong and self.play_fd is not None:
                self.axis_fixes += 1
                self._write_axes({c: v for c, v in self.axes.items() if v})

    def _write_axes(self, axes):
        if axes:
            os.write(self.play_fd, b"".join(
                EVENT.pack(0, 0, EV_ABS, c, v) for c, v in axes.items())
                + EVENT.pack(0, 0, EV_SYN, 0, 0))

    def _wait_holding(self, until):
        """Attend jusqu'à `until` en rappelant la position des sticks tenus.

        Un jeu ne reçoit que les changements : la valeur oscille donc d'un
        écart imperceptible, comme un vrai stick. Renvoie vrai si arrêt demandé.
        """
        odd = False
        while True:
            left = until - time.monotonic()
            if not any(self.axes.values()):
                return self.stop_play.wait(max(0, left))
            if left <= 0:
                return self.stop_play.is_set()
            if self.stop_play.wait(min(left, REFRESH)):
                return True
            if until - time.monotonic() > 0:
                odd = not odd
                with self.axis_lock:
                    self._write_axes({
                        c: v - (1 if v > 0 else -1) * (32 if abs(v) > 255 else 1) * odd
                        for c, v in self.axes.items() if v})

    def on_raw(self, report):
        with self.lock:
            if self.mode != "recording":
                return
            now = raw_state(report)
            t = round(time.time() - self.rec_start, 4)
            prev = self.raw_prev or dict.fromkeys(now, 0)
            self.raw_events += [[t, e, c, v] for (e, c), v in now.items() if v != prev[e, c]]
            self.raw_prev = now
            if len(self.raw_events) > MAX_EVENTS:
                self._finish_recording()

    def on_back(self, held):
        """Déclenche au relâchement, pour distinguer L4 seul de L4+R4."""
        with self.lock:
            pressed = held - self.held
            self.held = held
            if pressed and time.monotonic() < self.guard_until:
                self.ignore_combo = True
            elif pressed and self.mode == "playing":
                self.last_back = "+".join(sorted(held)) + " : arrêt de la macro"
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
                return
            self.guard_until = time.monotonic() + GUARD
            if self.mode == "armed":
                self.mode = "recording"
                self.events, self.rec_pad = [], None
                self.raw_events, self.raw_prev = [], None
                self.rec_start = time.time()
                self.notify("Enregistrement en cours", "Bouton arrière pour terminer")
            elif self.mode == "idle":
                macro = next((m for m in self.macros if m["trigger"] == combo), None)
                if not macro:
                    self.last_back = f"{combo} : aucune macro assignée"
                elif self.play(macro["id"], TRIGGER_DELAY):
                    self.last_back = f"{combo} : {macro['name']} lancée"
                    self.notify(f"Macro lancée ({combo})", macro["name"])
                else:
                    self.last_back = f"{combo} : échec du lancement"
                self.log.info(f"Bouton arrière {self.last_back}")

    # ---- enregistrement
    def arm(self):
        with self.lock:
            if self.mode == "idle":
                self.mode = "armed"

    def _finish_recording(self):
        duration = time.time() - self.rec_start
        self.mode = "idle"
        pad, self.events = self.events, []
        raw, self.raw_events = self.raw_events, []
        n_pad, n_raw = count_presses(pad), count_presses(raw)
        self.last_record = f"Steam {n_pad} appuis, Deck {n_raw} appuis"
        self.log.info(f"Enregistrement : {self.last_record}")
        use_pad = bool(pad) and (n_pad > 0 or n_raw == 0)
        events = pad if use_pad else raw
        if not pad and n_raw:
            self.steam_silent = True
        if not events:
            self.notify("Rien d'enregistré", "Aucune touche reçue, voir Diagnostic")
            return
        # Supprime l'attente avant la première touche, garde celle de la fin
        # (utile quand la macro boucle après un chargement).
        t0 = events[0][0]
        macro = {
            "id": uuid.uuid4().hex,
            "name": f"Macro {len(self.macros) + 1}",
            "trigger": "",
            "source": "steam" if use_pad else "raw",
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
            try:
                fd, wait = self._open_output()
            except OSError as e:
                self.log.error(f"Sortie indisponible : {e}")
                self.notify("Lecture impossible", str(e))
                return False
            delay = max(delay, wait)
            self.mode, self.playing_id = "playing", macro_id
            self.stop_play.clear()
            self.player = threading.Thread(
                target=self._play, args=(fd, list(macro["events"]), macro["duration"],
                                         macro["repeat"], delay), daemon=True)
            self.player.start()
            return True

    def _open_output(self):
        """Renvoie (descripteur à fermer, délai avant la première touche)."""
        path = self.active_pad if self.active_pad in self.pads else next(iter(self.pads), None)
        steam = path is not None and (
            self.output == "steam"
            or self.output == "auto" and not self.steam_silent and not is_grabbed(self.pads[path]))
        if self.output == "steam" and path is None:
            raise OSError("manette virtuelle Steam introuvable")
        self.last_play = f"manette Steam {path}" if steam else "manette de secours"
        self.play_path = path if steam else None
        self.axis_fixes = self.axis_max = 0
        self.log.info(f"Lecture via {self.last_play}")
        if steam:
            return os.dup(self.pads[path]), 0.0
        wait = 0.0
        if self.uinput_fd is None:
            self.uinput_fd = create_uinput_pad()
            wait = 2.5  # le jeu doit détecter la nouvelle manette
        return os.dup(self.uinput_fd), wait

    def diagnostic(self):
        with self.lock:
            pads = {p: is_grabbed(fd) for p, fd in self.pads.items()}
            lines = [
                f"Version {current_version()}, sortie : {self.output}",
                f"Lecture directe du Deck : {len(self.hids)} interface(s)",
                f"Événements reçus de Steam : {self.pad_count}",
                f"Dernier enregistrement : {self.last_record}",
                f"Dernier bouton arrière : {self.last_back}",
                "Assignations : " + (", ".join(
                    f"{m['trigger']} = {m['name']}" for m in self.macros if m["trigger"]) or "aucune"),
                f"Dernière lecture : {self.last_play}",
                f"Sticks : poussée max {self.axis_max * 100 // 32767} %, "
                f"{self.axis_fixes} correction(s) face à Steam",
            ]
        nodes = {
            "/dev/input/" + os.path.basename(p): p + "/device"
            for p in glob.glob("/sys/class/input/event*") if glob.glob(p + "/device/js*")
        }
        users = users_of(nodes)
        lines.append(f"Manettes visibles : {len(nodes)}")
        for node, dev in sorted(nodes.items()):
            ids = read_text(dev + "/id/vendor") + ":" + read_text(dev + "/id/product")
            lock = " VERROUILLÉE" if pads.get(node) else ""
            lines.append(f"{os.path.basename(node)} {ids} {read_text(dev + '/name')}{lock}, "
                         f"ouverte par : {', '.join(sorted(users[node])) or 'personne'}")
        self.log.info("Diagnostic\n" + "\n".join(lines))
        return lines

    def set_output(self, output):
        with self.lock:
            if output in ("auto", "steam", "uinput"):
                self.output = output
                self.save()

    def _play(self, fd, events, duration, repeat, delay):
        touched = {(e, c) for _, e, c, _ in events}
        syn = EVENT.pack(0, 0, EV_SYN, 0, 0)

        def release():
            with self.axis_lock:
                self.axes = {}
                os.write(fd, b"".join(EVENT.pack(0, 0, e, c, 0) for e, c in touched) + syn)

        with self.axis_lock:
            self.play_fd, self.axes = fd, {}
        try:
            # Les événements simultanés partent ensemble : X et Y d'un stick
            # changent alors d'un seul coup, sans position intermédiaire.
            frames = []
            for t, etype, code, value in events:
                if not frames or frames[-1][0] != t:
                    frames.append((t, [], {}))
                frames[-1][1].append(EVENT.pack(0, 0, etype, code, value))
                if etype == EV_ABS and code in ANALOG:
                    frames[-1][2][code] = value
                    if code not in TRIGGERS:
                        self.axis_max = max(self.axis_max, min(32767, abs(value)))
            frames = [(t, b"".join(parts) + syn, axes) for t, parts, axes in frames]
            start = time.monotonic() + delay
            done = 0
            while not self.stop_play.is_set() and (repeat == 0 or done < repeat):
                for t, frame, axes in frames:
                    if self._wait_holding(start + t):
                        break
                    with self.axis_lock:
                        self.axes.update(axes)
                        os.write(fd, frame)
                else:
                    self._wait_holding(start + duration)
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
            with self.axis_lock:
                self.play_fd = None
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

    def get_steps(self, macro_id):
        with self.lock:
            macro = self.get(macro_id)
            if not macro:
                return None
            return {"steps": events_to_steps(macro["events"], macro["duration"]),
                    "duration": macro["duration"]}

    def set_steps(self, macro_id, steps, duration):
        events = steps_to_events(steps)
        with self.lock:
            macro = self.get(macro_id)
            if not macro:
                return False
            macro["events"] = events
            macro["duration"] = round(max(float(duration), events[-1][0] if events else 0), 4)
            self.save()
            return True

    def create(self):
        """Macro vide, à remplir dans l'éditeur."""
        with self.lock:
            macro = {"id": uuid.uuid4().hex, "name": f"Macro {len(self.macros) + 1}",
                     "trigger": "", "source": "edit", "repeat": 1, "duration": 0.0, "events": []}
            self.macros.append(macro)
            self.save()
            return macro["id"]

    def duplicate(self, macro_id):
        with self.lock:
            macro = self.get(macro_id)
            if not macro:
                return None
            copy = {**macro, "id": uuid.uuid4().hex, "trigger": "",
                    "name": (macro["name"] + " (copie)")[:60], "events": list(macro["events"])}
            self.macros.append(copy)
            self.save()
            return copy["id"]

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
        self.update_info = None
        self.update_task = loop.create_task(self._watch_updates())
        decky.logger.info(f"Deck Macros {current_version()} démarré")

    async def _watch_updates(self):
        delay = 15
        while True:
            await asyncio.sleep(delay)
            known = self.update_info
            result = await self.check_update()
            delay = 600 if "error" in result else 6 * 3600  # réseau absent : on réessaie
            info = result.get("update")
            if info and (not known or known["version"] != info["version"]):
                await decky.emit("deck_macros_toast", "Mise à jour disponible",
                                 f"Deck Macros {info['version']}")

    async def check_update(self):
        try:
            self.update_info = await asyncio.to_thread(check_update)
            return {"version": current_version(), "update": self.update_info}
        except Exception as e:
            decky.logger.warning(f"Vérification des mises à jour impossible : {e!r}")
            return {"version": current_version(), "update": self.update_info, "error": str(e)}

    async def get_update(self):
        return {"version": current_version(), "update": self.update_info}

    async def download_update(self):
        """Télécharge et vérifie le zip ; Decky demande ensuite confirmation."""
        info = self.update_info
        if not info:
            raise ValueError("aucune mise à jour connue")
        path = await asyncio.to_thread(download_update, info, decky.DECKY_PLUGIN_RUNTIME_DIR)
        return {"path": path, "version": info["version"], "hash": info["hash"]}

    async def _unload(self):
        self.update_task.cancel()
        self.engine.close()

    async def get_state(self):
        return self.engine.state()

    async def diagnostic(self):
        return await asyncio.to_thread(self.engine.diagnostic)

    async def set_output(self, output: str):
        self.engine.set_output(output)

    async def arm(self):
        self.engine.arm()

    async def stop(self):
        self.engine.stop()

    async def play(self, macro_id: str):
        return self.engine.play(macro_id, 1.5)

    async def get_steps(self, macro_id: str):
        return self.engine.get_steps(macro_id)

    async def set_steps(self, macro_id: str, steps: list, duration: float):
        return self.engine.set_steps(macro_id, steps, duration)

    async def create(self):
        return self.engine.create()

    async def duplicate(self, macro_id: str):
        return self.engine.duplicate(macro_id)

    async def update(self, macro_id: str, name=None, trigger=None, repeat=None):
        self.engine.update(macro_id, name, trigger, repeat)

    async def delete(self, macro_id: str):
        self.engine.delete(macro_id)
