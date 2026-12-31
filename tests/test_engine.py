"""Runs the real engine thread with a fake game and fake devices. No real key is pressed."""
import csv
import json
import tempfile
import time
import tkinter
import unittest
import winsound
from pathlib import Path
from unittest import mock

from sim_cruise_control import app, config, engine
from sim_cruise_control.config import DEFAULTS
from sim_cruise_control.control import Frame, Pulser
from sim_cruise_control.games import GAMES
from sim_cruise_control.sounds import AWAY, BACK, OFF, ON

PEDAL = {"device": "0000:0000#0", "axis": "X", "released": 0, "pressed": 65535}


class World:
    """What the fakes share."""

    def __init__(self):
        self.frame = {"speed": 100.0, "gas": 0.3, "pedal": 0.0}
        self.game = self.focus = True
        self.presses, self.output = [], None
        world = self

        class FakeSticks:
            ids = {}

            def poll(self):
                pass

            def pedal(self, p):
                return p and world.frame["pedal"]

        class FakeButtons:
            def __init__(self, *_):
                pass

            def pressed(self, _now):
                presses, world.presses = world.presses, []
                return presses

            def stop_repeat(self):
                pass

        class FakeWindow:
            handle = 1

            def exists(self, _window):
                return True

            def current(self):
                return ("assettocorsaevo.exe" if world.focus else "other.exe"), ""

        class FakeTelemetry:
            game = None

            def __init__(self, _games):
                self.reader = mock.Mock(seen=True, game=GAMES[0])

            def read(self, _focus):
                self.game = GAMES[0] if world.game else None
                values = {k: v for k, v in world.frame.items() if k != "pedal"}
                self.reader.maps = [1] if world.game else []
                self.reader.last = Frame(**values) if world.game else None
                return self.reader.last

        class FakeKey:
            def __init__(self, scan, period):
                self.pulser, self.down, self.level = Pulser(period), False, 0.0
                if scan == DEFAULTS["throttle_scancode"]:
                    world.output = self

            def set(self, level, dt):
                self.level, self.down = level, self.pulser.step(level, dt)

            def close(self):
                self.level, self.down = 0.0, False

        class FakeVJoy(FakeKey):
            def __init__(self, cfg, _sticks):
                super().__init__(cfg["throttle_scancode"], cfg["pulse_period_s"])
        self.fakes = {"Sticks": FakeSticks, "Buttons": FakeButtons, "GameWindow": FakeWindow,
                      "Telemetry": FakeTelemetry, "PulsedKey": FakeKey,
                      "VJoyThrottle": FakeVJoy}


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.world = World()
        for name, fake in self.world.fakes.items():
            patch = mock.patch.object(engine, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def start(self, **settings):
        self.cfg = {**json.loads(json.dumps(DEFAULTS)), "pedal": PEDAL, **settings}
        self.engine = engine.Engine(self.cfg, GAMES)
        self.played = []
        self.engine.player = mock.Mock()
        self.engine.player.play = lambda sound, _reason: self.played.append(sound)
        self.engine.start()
        self.addCleanup(self.engine.stop)
        self.wait(lambda: self.engine.view["speed"])

    def wait(self, condition, seconds=2):
        end = time.perf_counter() + seconds
        while not condition():
            self.assertLess(time.perf_counter(), end, "nothing happened: "
                            + self.engine.view["message"] + self.engine.error)
            time.sleep(0.002)

    def switch_on(self):
        self.world.presses = ["toggle"]
        self.wait(lambda: self.engine.view["active"])
        self.wait(lambda: self.world.output.level > 0)

    def off(self):
        return not self.engine.view["active"]

    def test_every_way_of_turning_off_has_the_off_sound(self):
        self.start(clutch_action="cancel", pedal_action="cancel", pause_limit_s=0.05)
        for reason, change in (
                ("clutch", {"clutch": 0.0}), ("throttle pedal", {"pedal": 0.5}),
                ("brake", {"brake": 0.5}), ("handbrake", {"handbrake": 0.5}),
                ("reverse", {"gear": 0}), ("clutch or neutral for too long", {"gear": 1}),
                ("too slow", {"speed": 10.0}), ("game not live", {"live": False})):
            with self.subTest(reason):
                good = dict(self.world.frame)
                self.switch_on()
                time.sleep(0.03)
                self.played.clear()
                self.world.frame = {**good, **change}
                self.wait(lambda: self.off() and self.played)
                self.assertEqual(self.engine.view["message"], f"OFF ({reason})")
                self.assertEqual(self.played, [OFF])
                self.world.frame = good
                time.sleep(0.03)

    def test_button_and_closed_game_have_the_off_sound(self):
        self.start()
        for change in ({"presses": ["toggle"]}, {"game": False}):
            self.switch_on()
            self.played.clear()
            for name, value in change.items():
                setattr(self.world, name, value)
            self.wait(lambda: self.off() and self.played)
            self.assertEqual(self.played, [OFF])
            self.world.game = True
            time.sleep(0.03)

    def test_focus_has_the_pause_and_continue_sounds(self):
        self.start()
        self.switch_on()
        self.played.clear()
        self.world.focus = False
        time.sleep(0.25)
        self.assertEqual(self.played, [AWAY])
        self.world.focus = True
        time.sleep(0.6)
        self.assertEqual(self.played, [AWAY, BACK])
        self.assertTrue(self.engine.view["active"])

    def test_only_one_engine_can_run(self):
        self.start()
        second = engine.Engine(self.cfg, GAMES)
        with self.assertRaises(RuntimeError):
            second.start()
        self.assertFalse(second.is_alive() or second.player.is_alive())
        self.engine.stop()
        second.start()      # the first one has ended
        self.addCleanup(second.stop)

    def test_key_is_never_sent_for_the_pedal(self):
        for settings in ({"pedal_action": "override"},
                         {"pedal_action": "override", "output": "vjoy"}):
            self.start(**settings)
            self.world.frame["pedal"] = 0.0
            self.switch_on()
            self.world.frame["pedal"] = 0.6
            self.wait(lambda: self.engine.view["driver"])
            self.wait(lambda: self.world.output.level == 0)
            time.sleep(0.05)
            self.assertEqual(self.world.output.level, 0)
            self.engine.stop()

    def test_log(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(engine, "LOG_FILE", Path(folder) / "log.csv"):
            self.start(write_log=True)
            self.switch_on()
            self.world.frame["pedal"] = 0.6
            time.sleep(0.4)
            self.engine.stop()
            with open(Path(folder) / "log.csv", encoding="utf-8") as file:
                last = list(csv.DictReader(file))[-1]
        self.assertEqual((last["throttle"], last["pedal"], last["driver"]),
                         ("0.000", "0.600", "1"))


class CheckboxTest(unittest.TestCase):
    """Clicks the real checkbox, and listens to what the engine would play."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patches = [mock.patch.object(config, "CONFIG_FILE", Path(folder.name) / "c.json")]
        self.world = World()
        patches += [mock.patch.object(engine, n, f) for n, f in self.world.fakes.items()]
        # No real window over the game while the tests run.
        patches.append(mock.patch.object(app, "Overlay", lambda *_: mock.Mock(
            error="", changed=mock.Mock(is_set=lambda: False))))
        # Nor a warning, when the app itself runs on this PC.
        patches.append(mock.patch.object(app, "Watcher", lambda: mock.Mock(found="")))
        self.heard = []
        for name in ("Beep", "MessageBeep", "PlaySound"):       # everything that Windows offers
            patches.append(mock.patch.object(
                winsound, name, lambda *values, name=name: self.heard.append((name, *values))))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def open(self):
        root = tkinter.Tk()
        root.withdraw()
        window = app.App(root, config.load_config()[0], GAMES)
        self.addCleanup(window.engine.stop)     # also when a test fails
        return window

    def click(self, parent):
        for child in parent.winfo_children():
            if child.winfo_class() == "TCheckbutton" and child["text"] == "Play sounds":
                for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
                    child.event_generate(event, x=5, y=5)
            self.click(child)

    def sounds(self, window):
        self.heard.clear()
        window.engine.player.play(ON)
        time.sleep(0.05)
        return bool(self.heard)

    def test_sounds_can_be_turned_off_and_on(self):
        window = self.open()
        self.assertFalse(self.sounds(window))       # off at first
        self.click(window.root)
        self.assertTrue(self.sounds(window))
        window.close()
        window = self.open()        # after a restart
        self.assertTrue(self.sounds(window))
        self.click(window.root)
        self.assertFalse(self.sounds(window))
        window.close()

    def drive(self, window):
        """Everything that can make a sound. Returns which steps made one."""
        world, loud = self.world, []

        def step(name, *presses, wait=0.03, **changes):
            before = len(self.heard)
            for key, value in changes.items():
                if key in ("focus", "game"):
                    setattr(world, key, value)
                else:
                    world.frame = {**world.frame, key: value}
            world.presses = list(presses)
            end = time.perf_counter() + wait
            while time.perf_counter() < end:
                window.root.update()
                time.sleep(0.002)
            if len(self.heard) > before:
                loud.append(name)

        def active(wanted):
            self.assertEqual(window.engine.view["active"], wanted, window.engine.view)
        for setting in ("clutch_action", "pedal_action"):
            window._set(setting, config.DEFAULTS[setting])
        step("start", wait=0.1)
        for name, change, back in (
                ("button", {}, {}), ("brake", {"brake": 0.5}, {"brake": 0.0}),
                ("handbrake", {"handbrake": 0.5}, {"handbrake": 0.0}),
                ("game", {"game": False}, {"game": True}),
                ("live", {"live": False}, {"live": True}),
                ("speed", {"speed": 10.0}, {"speed": 100.0})):
            step("on", "toggle")
            active(True)
            step("off " + name, *([] if change else ["toggle"]), **change)
            active(False)
            step("back", **back)
        step("resume", "resume")
        step("faster", "faster")
        step("slower", "slower")
        step("clutch", clutch=0.0, wait=0.25)
        step("continue", clutch=1.0, wait=0.25)
        step("pedal", pedal=0.6, wait=0.25)
        step("pedal up", pedal=0.0, wait=0.25)
        step("window", focus=False, wait=0.25)
        step("window back", focus=True, wait=0.6)
        active(True)
        window.engine.ask("output")
        step("settings")
        active(False)
        for setting, change in (("clutch_action", {"clutch": 0.0}),
                                ("pedal_action", {"pedal": 0.6})):
            window._set(setting, "cancel")
            step("on", "toggle")
            step("off " + setting, **change)
            active(False)
            step("back", clutch=1.0, pedal=0.0)
        step("on", "toggle")
        before = len(self.heard)
        window.close()
        return loud + (["close"] if len(self.heard) > before else [])

    def choose(self, parent, text, other):
        """Pick `text` in the drop-down list that also has the entry `other`."""
        for child in parent.winfo_children():
            if child.winfo_class() == "TCombobox" and other in child["values"]:
                child.set(text)
                child.event_generate("<<ComboboxSelected>>")
            self.choose(child, text, other)

    def test_clutch_turns_it_off_and_then_the_brake_is_silent(self):
        """A driver heard the off sound at the brake, with sounds off."""
        config.save_config({**config.DEFAULTS, "pedal": PEDAL, "sounds": True})
        for sounds in (True, False):
            window = self.open()
            if not sounds:
                self.click(window.root)
            self.choose(window.root, "Turn cruise control off", "Pause, then continue")
            window.root.update()
            view, frames = [], self.world.frame
            self.heard.clear()
            for presses, change in (([], {}), (["toggle"], {}), ([], {"clutch": 0.0}),
                                    ([], {"clutch": 0.0, "brake": 0.5}), ([], {})):
                self.world.frame = {**frames, **change}
                self.world.presses = presses
                time.sleep(0.1)
                view.append((window.engine.view["active"], len(self.heard)))
            self.assertEqual(window.engine.view["message"], "OFF (clutch)")
            self.assertIs(window.engine.cfg, window.cfg)
            on, off = (2, 4) if sounds else (0, 0)      # each sound has two tones
            self.assertEqual(view, [(False, 0), (True, on), (False, off), (False, off),
                                    (False, off)])
            window.close()

    def test_pedals_are_learned_checked_and_cleared(self):
        window = self.open()
        for name, axis in (("pedal", "X"), ("brake_pedal", "Y")):
            window._finish_learning(name, {**PEDAL, "axis": axis})
            self.assertEqual(config.load_config()[0][name]["axis"], axis)
        window._set_braking(True)
        window._finish_learning("brake_pedal", {**PEDAL, "axis": "X"})
        self.assertIn("My throttle pedal", window.note)
        self.assertEqual(window.cfg["brake_pedal"]["axis"], "Y")
        window._finish_learning("brake_pedal", {**PEDAL, "axis": "Y", "pressed": 30000})
        self.assertEqual(window.cfg["brake_pedal"]["pressed"], 30000)
        window.engine.stop()
        window.engine.view = {**window.engine.view,
                              "levels": {"pedal": 0.25, "brake_pedal": None}}
        window._refresh()
        for text in ("Throttle 25%", "Brake not connected"):
            self.assertIn(text, window.detail["text"])
        for name in config.PEDALS:
            window._clear(name)
        self.assertEqual([config.load_config()[0][name] for name in config.PEDALS], [None] * 2)
        self.assertEqual(window.labels["brake_pedal"]["text"], "not set")
        window.close()

    def test_brake_settings_are_visible_only_with_braking(self):
        window = self.open()
        self.assertTrue(window.cfg["braking"])
        for on in (False, True, False):
            window._set_braking(on)
            self.assertTrue(window.labels["brake_pedal"].grid_info())       # always
            for label in (window.boxes["max_brake"].master,
                          window.boxes["brake_ki"].master, window.boxes["brake_pulse_s"].master):
                self.assertEqual(bool(label.grid_info()), on)
            self.assertEqual(config.load_config()[0]["braking"], on)
        window.close()

    def test_numbers_are_shown_in_friendly_units(self):
        window = self.open()
        self.assertEqual({name: box.get() for name, box in window.boxes.items()}, {
            "step_kmh": "5", "min_speed_kmh": "25", "max_speed_kmh": "300", "accel_kmh_s": "7",
            "max_throttle": "80", "brake_margin_kmh": "2", "decel_kmh_s": "15", "max_brake": "50",
            "kp": "0.08", "ki": "0.03", "pulse_period_s": "120",
            "brake_kp": "0.08", "brake_ki": "0.02", "brake_pulse_s": "120",
            "brake_cancel": "3", "overlay_size": "100", "overlay_panel": "0"})
        for name, text, value, shown in (
                ("max_throttle", "65", 0.65, "65"), ("max_throttle", "0.7", 0.2, "20"),
                ("pulse_period_s", "90", 0.09, "90"),
                ("brake_pulse_s", "80", 0.08, "80"), ("brake_ki", "0.03", 0.03, "0.03"),
                ("brake_cancel", "4,5", 0.045, "4.5"),
                ("brake_margin_kmh", "1", 1, "1"), ("brake_margin_kmh", "0.5", 1, "1"),
                ("max_brake", "x", 0.5, "50"), ("kp", "nan", 0.08, "0.08"),
                ("step_kmh", "999", 50, "50")):
            box = window.boxes[name]
            box.set(text)
            box.tk.call(box["command"])
            self.assertEqual((window.cfg[name], box.get()), (value, shown), name)
        self.assertEqual(config.load_config(), (window.cfg, ""))
        window.close()

    def test_a_number_that_nobody_changed_is_not_rounded(self):
        config.save_config({**config.DEFAULTS, "max_throttle": 0.123456789 + 0.5})
        window = self.open()
        box = window.boxes["max_throttle"]
        box.tk.call(box["command"])
        self.assertEqual(window.cfg["max_throttle"], 0.123456789 + 0.5)
        window.close()

    def test_reset_to_defaults_changes_only_fine_tuning(self):
        mine = {**config.DEFAULTS, "kp": 0.1, "ki": 0.1, "pulse_period_s": 0.2,
                "brake_kp": 0.1, "brake_ki": 0.1, "brake_pulse_s": 0.2,
                "brake_cancel": 0.2, "max_throttle": 0.5, "pedal": PEDAL, "step_kmh": 10,
                "throttle_scancode": 0x20, "buttons": {**DEFAULTS["buttons"], "toggle": None}}
        config.save_config(mine)
        window = self.open()
        window.reset.invoke()
        self.assertIn("Click again", window.reset["text"])
        self.assertEqual(config.load_config()[0], mine)
        window.reset.invoke()
        self.assertEqual(config.load_config()[0],
                         {**mine, **{name: DEFAULTS[name] for name in
                                    (*config.TUNING, *config.BRAKE_TUNING)}})
        self.assertEqual(window.boxes["pulse_period_s"].get(), "120")
        window.close()

    def test_licences(self):
        window = self.open()
        window._show_licences()
        shown = window.root.winfo_children()[-1]
        text = [w for w in shown.winfo_children() if w.winfo_class() == "Text"][0]
        self.assertIn("MIT License", text.get("1.0", "end"))
        with mock.patch.object(app.sys, "_MEIPASS", "missing folder", create=True):
            self.assertIn("Could not read", app.read_licences())
        window.close()

    def test_unplugged_brake_pedal_is_a_warning(self):
        window = self.open()
        window.engine.stop()
        window.engine.view = {**window.engine.view, "brake_problem": "Not connected."}
        window._refresh()
        self.assertEqual((window.warning["text"], window.warning.winfo_manager()),
                         ("Not connected.", "pack"))
        window.close()

    def test_new_user_gets_a_hint_and_no_warning(self):
        window = self.open()
        time.sleep(0.05)

        def shown():
            window._refresh()
            self.assertEqual(window.warning.winfo_manager(), "")
            return window.detail["text"]
        self.assertIn('Set "My throttle pedal" and "My brake pedal" in', shown())
        window._finish_learning("pedal", PEDAL)
        self.assertIn('Set "My brake pedal" in', shown())       # also after "Saved."
        window._finish_learning("brake_pedal", {**PEDAL, "axis": "Y"})
        self.assertEqual(window._hint(), "")
        window._set_braking(False)
        window._clear("brake_pedal")
        self.assertEqual(window._hint(), "")
        window._clear("pedal")
        self.assertIn("so your pedal can take over", shown())
        window.close()

    def test_throttle_and_brake_need_different_keys(self):
        window = self.open()
        window._finish_learning("brake_key", 0x20)
        window._finish_learning("throttle_key", 0x20)
        self.assertIn("different keys", window.note)
        window._finish_learning("brake_key", 0x11)
        self.assertEqual((window.cfg["throttle_scancode"], window.cfg["brake_scancode"]),
                         (0x11, 0x20))
        window.close()

    def test_the_checkbox_covers_every_sound(self):
        config.save_config({**config.DEFAULTS, "pedal": PEDAL, "sounds": True})
        window = self.open()
        loud = self.drive(window)
        self.assertEqual(set(loud), {
            "on", "off button", "off brake", "off handbrake", "off game",
            "off live", "off speed", "off clutch_action", "off pedal_action", "resume",
            "faster", "slower", "clutch", "continue", "pedal", "pedal up", "settings",
            "window", "window back"})
        config.save_config({**config.DEFAULTS, "pedal": PEDAL, "sounds": True})
        window = self.open()
        self.click(window.root)
        self.heard.clear()
        self.assertEqual(self.drive(window), [])
        window = self.open()        # after a restart
        self.assertEqual(self.drive(window), [])
        self.assertEqual(self.heard, [])
        self.assertEqual(window.engine.player.played, "none")
        self.assertNotEqual(window.engine.player.muted, "none")


if __name__ == "__main__":
    unittest.main()
