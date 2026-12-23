"""Simule le Deck avec des sockets : manette virtuelle et rapports hidraw."""
import logging, os, socket, struct, sys, tempfile, time, types, unittest
sys.modules["decky"] = types.ModuleType("decky")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main
from main import EVENT, Engine

BITS = {"L4": (13, 2), "R4": (13, 4), "L5": (9, 128), "R5": (10, 1)}

class T(unittest.TestCase):
    def setUp(self):
        self.pad, a = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.hid, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        main.find_pads, main.find_hidraws = lambda: ["pad"], lambda: ["hid"]
        self.dir = tempfile.TemporaryDirectory()
        self.toasts = []
        self.e = Engine(self.dir.name + "/macros.json", lambda *x: self.toasts.append(x), logging.getLogger())
        self.e.pads["pad"], self.e.hids["hid"] = a.detach(), b.detach()
        self.e.start()
        self.pad.settimeout(1)

    def tearDown(self):
        self.e.close(); self.pad.close(); self.hid.close(); self.dir.cleanup()

    def back(self, *names):
        r = bytearray(64); r[0], r[2], r[3] = 1, 9, 60
        for n in names: r[BITS[n][0]] |= BITS[n][1]
        self.hid.send(r); time.sleep(.03)

    def tap(self, *names): self.back(*names); self.back()

    def press(self, code, value, etype=1):
        t = time.time()
        self.pad.send(EVENT.pack(int(t), int(t % 1 * 1e6), etype, code, value) + EVENT.pack(int(t), 0, 0, 0, 0))

    def record(self):
        self.e.arm(); self.tap("R5")
        self.assertEqual(self.e.mode, "recording")
        time.sleep(.1); self.press(304, 1); time.sleep(.1); self.press(304, 0)
        time.sleep(.1); self.press(17, 1, 3); time.sleep(.05); self.press(17, 0, 3); time.sleep(.15)
        self.tap("R5")
        return self.e.macros[-1]

    def drain(self, wait):
        out, end = [], time.monotonic() + wait
        while time.monotonic() < end:
            self.pad.settimeout(max(.001, end - time.monotonic()))
            try: data = self.pad.recv(4096)
            except socket.timeout: break
            out += [(time.monotonic(), t, c, v) for _, _, t, c, v in EVENT.iter_unpack(data) if t]
        return out

    def test_record_and_replay(self):
        m = self.record()
        self.assertEqual([x[1:] for x in m["events"]], [[1,304,1],[1,304,0],[3,17,1],[3,17,0]])
        self.assertEqual(m["events"][0][0], 0)
        self.assertAlmostEqual(m["duration"], .4, delta=.08)
        self.assertEqual(self.e.mode, "idle")          # l'arrêt ne relance rien
        self.e.update(m["id"], trigger="R4", name="Don")
        self.tap("R4")
        got = self.drain(1.2)
        self.assertEqual([g[1:] for g in got[:4]], [(1,304,1),(1,304,0),(3,17,1),(3,17,0)])
        self.assertAlmostEqual(got[1][0] - got[0][0], .1, delta=.03)
        self.assertEqual(self.e.mode, "idle")
        self.assertEqual(Engine(self.e.store_path, None, None).macros[0]["name"], "Don")

    def test_loop_stops_and_releases(self):
        m = self.record(); self.e.update(m["id"], trigger="L4", repeat=0)
        self.tap("L4"); time.sleep(.9)
        self.assertEqual(self.e.mode, "playing")
        self.tap("L4"); time.sleep(.15)
        self.assertEqual(self.e.mode, "idle")          # pas de relance au relâchement
        last = {}
        for _, t, c, v in self.drain(.3): last[(t, c)] = v
        self.assertEqual(set(last.values()), {0})

    def test_combo_is_distinct(self):
        a = self.record(); b = self.record()
        self.e.update(a["id"], trigger="L4"); self.e.update(b["id"], trigger="R4+L4")
        self.back("L4"); self.back("L4", "R4"); self.back("R4"); self.back()
        self.assertEqual(self.e.playing_id, b["id"])
        self.e.update(a["id"], trigger="L4+R4")
        self.assertEqual(self.e.get(b["id"])["trigger"], "")

    def test_empty_recording_and_delete(self):
        self.e.arm(); self.tap("L5"); time.sleep(.45); self.tap("L5")
        self.assertEqual(self.e.macros, [])
        m = self.record(); self.e.delete(m["id"]); self.assertEqual(self.e.state()["macros"], [])

    def raw(self, *bits, lx=0, ly=0):
        r = bytearray(64); r[0], r[2], r[3] = 1, 9, 60
        for b, m in bits: r[b] |= m
        struct.pack_into("<hh", r, 48, lx, ly)
        self.hid.send(r); time.sleep(.05)

    def test_silent_steam_pad_uses_raw_and_fallback(self):
        self.e.arm(); self.tap("R5")
        time.sleep(.4)                                  # passé la protection anti-rebond
        self.raw((8, 0x80)); self.raw(); self.raw((9, 0x08)); self.raw()
        self.raw(lx=300, ly=-200)                       # bruit ignoré
        self.raw(lx=0, ly=32767); self.raw()            # haut = négatif
        self.tap("R5")
        m = self.e.macros[-1]
        self.assertEqual([x[1:] for x in m["events"]],
            [[1,304,1],[1,304,0],[3,17,1],[3,17,0],[3,1,-32768],[3,1,0]])
        out, inp = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        main.create_uinput_pad = lambda: inp.detach()
        self.assertTrue(self.e.play(m["id"]))
        out.settimeout(4)
        self.assertEqual(EVENT.unpack(out.recv(4096)[:24])[2:], (1, 304, 1))
        self.assertIn("secours", self.e.last_play)
        self.e.set_output("steam"); time.sleep(.8)
        self.assertEqual(self.e.mode, "idle")
        self.assertTrue(self.e.play(m["id"]))
        self.assertEqual(self.drain(.3)[0][1:], (1, 304, 1))
        self.assertTrue(self.e.diagnostic())
        out.close()

    def test_button_bounce(self):
        self.e.arm(); self.tap("L4"); self.tap("L4")     # rebond au démarrage
        self.assertEqual(self.e.mode, "recording")
        time.sleep(.4); self.press(304, 1); self.press(304, 0); time.sleep(.3); self.tap("L4")
        self.e.update(self.e.macros[-1]["id"], trigger="L4", repeat=0)
        time.sleep(.45); self.tap("L4"); self.tap("L4")  # rebond au lancement
        self.assertEqual(self.e.mode, "playing")
        self.assertIn("lancée", self.e.last_back)
        time.sleep(.5); self.tap("L4"); time.sleep(.15)
        self.assertEqual(self.e.mode, "idle")

    def test_edit_engine(self):
        m = self.e.create()
        self.e.set_steps(m, [{"control": "B", "start": 0, "hold": .1}], .5)
        c = self.e.duplicate(m)
        self.e.set_steps(c, [], 0)
        self.assertEqual(self.e.get_steps(m)["steps"][0]["control"], "B")
        self.assertTrue(self.e.play(m)); self.assertEqual(self.drain(.3)[0][1:], (1, 305, 1))
        time.sleep(.6)
        self.assertTrue(self.e.play(c)); time.sleep(.3); self.assertEqual(self.e.mode, "idle")

    def test_stick_with_buttons(self):
        """Cercle au stick, avec A et L3 pressés pendant le mouvement."""
        import math
        self.e.arm(); self.tap("R5"); time.sleep(.45)
        want = []
        for i in range(24):
            a = i * math.pi / 12
            x, y = round(30000 * math.cos(a)), round(30000 * math.sin(a))
            bits = [(8, 0x80)] if 6 <= i < 10 else [(10, 0x40)] if 14 <= i < 18 else []
            self.raw(*bits, lx=x, ly=-y); want.append((x, y))
        self.raw(); self.tap("R5")
        m = self.e.macros[-1]
        data = self.e.get_steps(m["id"]); st = data["steps"]
        self.assertEqual([s["control"] for s in st], ["LS", "A", "L3"])
        self.assertEqual(len(st[0]["samples"]), 24)
        for (_, x, y), (wx, wy) in zip(st[0]["samples"], want):
            self.assertLess(math.hypot(x - wx, y - wy), 100)
        self.assertTrue(st[1]["start"] > 0 and st[2]["start"] + st[2]["hold"] < st[0]["hold"])
        self.e.set_steps(m["id"], st, data["duration"])   # passage par l'éditeur
        self.e.set_output("steam"); self.assertTrue(self.e.play(m["id"]))
        pos, seen, keys, end = [0, 0], [], [], time.monotonic() + 2
        while time.monotonic() < end:
            try: frame = self.pad.recv(4096)
            except socket.timeout: break
            for _, _, t, c, v in EVENT.iter_unpack(frame):
                if t == 3 and c < 2: pos[c] = v
                if t == 1: keys.append((c, v))
            if not seen or seen[-1] != tuple(pos): seen.append(tuple(pos))
        # Chaque position voulue apparaît, dans l'ordre, au rappel (±32) près
        it = iter(seen)
        for _, x, y in st[0]["samples"]: self.assertIn((x, y), it)
        for sx, sy in seen[:-1]:
            self.assertTrue(any(abs(sx - x) <= 32 and abs(sy - y) <= 32
                                for _, x, y in st[0]["samples"]), (sx, sy))
        self.assertEqual(seen[-1], (0, 0))
        self.assertEqual(keys[:4], [(304, 1), (304, 0), (317, 1), (317, 0)])

    def test_stick_survives_steam_reset(self):
        """Steam renvoie « stick au centre » 250 fois par seconde."""
        import threading
        m = self.e.create()
        self.e.set_steps(m, [{"control": "LS", "start": 0, "hold": 1, "span": 1, "samples": [[0, 0, -30000]]}], 1.2)
        self.e.set_output("steam"); self.assertTrue(self.e.play(m))
        go = threading.Event()
        def steam():
            while not go.wait(.004):
                self.pad.send(EVENT.pack(0, 0, 3, 1, 0) + EVENT.pack(0, 0, 0, 0, 0))
        th = threading.Thread(target=steam); th.start()
        fixes = 0; last = None; end = time.monotonic() + 1.6
        while time.monotonic() < end:
            try: frame = self.pad.recv(4096)
            except socket.timeout: break
            for _, _, t, c, v in EVENT.iter_unpack(frame):
                if t == 3 and c == 1: fixes += 1; last = v
        go.set(); th.join()
        self.assertGreater(self.e.axis_fixes, 100)
        self.assertGreater(fixes, 200)
        self.assertEqual(last, 0)
        self.assertEqual(self.e.mode, "idle")

    def test_reads_1_0_file(self):
        import json
        p = self.dir.name + "/old.json"
        with open(p, "w") as f: json.dump({"macros": [{"id": "a", "name": "x", "trigger": "", "repeat": 1, "duration": 1, "events": []}]}, f)
        self.assertEqual(Engine(p, None, None).state()["macros"][0]["id"], "a")

class Updates(unittest.TestCase):
    def release(self, tag, name=None, digest="sha256:" + "a" * 64):
        v = tag.lstrip("v")
        return {"tag_name": tag, "assets": [{"name": name or f"deck-macros-{v}.zip", "digest": digest,
            "browser_download_url": f"https://github.com/{main.REPO}/releases/download/{tag}/x.zip"}]}

    def test_find(self):
        self.assertEqual(main.find_update(self.release("v1.10.0"), "1.9.9")["version"], "1.10.0")
        for r, cur in [(self.release("v1.4.0"), "1.4.0"), (self.release("v1.3.0"), "1.4.0"),
                       (self.release("v2.0.0", "autre.zip"), "1.0.0"), (self.release("v2.0.0", digest=None), "1.0.0"),
                       (self.release("beta"), "1.0.0"), ({}, "1.0.0")]:
            self.assertIsNone(main.find_update(r, cur))

    def test_corrupt_download_refused(self):
        real, main.fetch = main.fetch, lambda *a: b"zip"
        try:
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(ValueError): main.download_update({"url": "", "hash": "0"}, d)
                self.assertEqual(os.listdir(d), [])
        finally: main.fetch = real

class Steps(unittest.TestCase):
    EV = [[0,1,304,1],[.1,1,304,0],[.5,3,0,20000],[.5,3,1,-9000],[.6,3,0,32767],[.65,1,305,1],
          [.7,1,305,0],[.9,3,0,0],[.9,3,1,0],[1.2,3,17,1],[1.3,3,17,-1],[1.4,3,17,0],[1.5,3,5,255],[1.6,3,5,0]]

    def test_steps(self):
        st = main.events_to_steps(self.EV, 2)
        self.assertEqual([(s["control"], s["start"], s["hold"]) for s in st],
            [("A",0,.1),("LS",.5,.4),("B",.65,.05),("DOWN",1.2,.1),("UP",1.3,.1),("R2",1.5,.1)])
        self.assertEqual(st[1]["samples"], [[0,20000,-9000],[.1,32767,-9000]])

    def test_roundtrip(self):
        ev = main.steps_to_events(main.events_to_steps(self.EV, 2))
        self.assertEqual(sorted(e for e in ev if e[2] != 17), sorted(e for e in self.EV if e[2] != 17))
        self.assertEqual(main.steps_to_events(main.events_to_steps(ev, 2)), ev)

    def test_edit(self):
        ev = main.steps_to_events([
            {"control": "A", "start": 0, "hold": 5}, {"control": "A", "start": 1, "hold": .1},
            {"control": "LS", "start": 2, "hold": 2, "span": 1, "samples": [[0, 0, 100], [.5, 0, 200]]},
            {"control": "L2", "start": 5, "hold": .1}])
        self.assertEqual(ev, [[0,1,304,1],[.97,1,304,0],[1,1,304,1],[1.1,1,304,0],
            [2,3,1,100],[3,3,1,200],[4,3,1,0],[5,3,2,255],[5.1,3,2,0]])
        for bad in ({"control": "ZZ", "start": 0, "hold": 1}, {"control": "A", "start": -1, "hold": 1},
                    {"control": "A", "start": float("nan"), "hold": 1}):
            with self.assertRaises(ValueError): main.steps_to_events([bad])

unittest.main()
