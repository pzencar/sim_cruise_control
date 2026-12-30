"""Runs the real engine thread with a fake game and fake devices. No real key is pressed."""
import csv
import json
import tempfile
import time
import tkinter
import unittest
from pathlib import Path
from unittest import mock

from sim_cruise_control import app, config, engine
from sim_cruise_control.config import DEFAULTS
from sim_cruise_control.control import Frame, Pulser
from sim_cruise_control.games import GAMES
from sim_cruise_control.sounds import OFF, ON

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

            def pedal(self, _p):
                return world.frame["pedal"]

        class FakeButtons:
            def __init__(self, *_):
                pass

            def pressed(self, _now):
                presses, world.presses = world.presses, []
                return presses

        class FakeWindow:
            def current(self):
                return ("assettocorsaevo.exe" if world.focus else "other.exe"), ""

        class FakeTelemetry:
            game, reader = None, mock.Mock(seen=True)

            def __init__(self, _games):
                pass

            def read(self, _focus):
                self.game = GAMES[0] if world.game else None
                values = {k: v for k, v in world.frame.items() if k != "pedal"}
                return Frame(**values) if world.game else None

        class FakeKey:
            needs_focus = True

            def __init__(self, cfg, _sticks):
                self.pulser, self.down, self.level = Pulser(cfg["pulse_period_s"]), False, 0.0
                world.output = self

            def set(self, level, dt):
                self.level, self.down = level, self.pulser.step(level, dt)

            def close(self):
                self.level, self.down = 0.0, False

        class FakeVJoy(FakeKey):
            needs_focus = False
        self.fakes = {"Sticks": FakeSticks, "Buttons": FakeButtons, "GameWindow": FakeWindow,
                      "Telemetry": FakeTelemetry, "KeyboardThrottle": FakeKey,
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
        self.engine.player.play = self.played.append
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
                ("too slow", {"speed": 10.0}), ("game paused or not live", {"live": False})):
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

    def test_button_focus_and_lost_data_have_the_off_sound(self):
        self.start()
        for change in ({"presses": ["toggle"]}, {"focus": False}, {"game": False}):
            self.switch_on()
            self.played.clear()
            for name, value in change.items():
                setattr(self.world, name, value)
            self.wait(lambda: self.off() and self.played)
            self.assertEqual(self.played, [OFF])
            self.world.focus = self.world.game = True
            time.sleep(0.03)

    def test_key_is_never_sent_for_the_pedal_without_mirror(self):
        for settings in ({"pedal_action": "override"},
                         {"pedal_action": "mirror", "output": "vjoy"}):
            self.start(**settings)
            self.world.frame["pedal"] = 0.0
            self.switch_on()
            self.world.frame["pedal"] = 0.6
            self.wait(lambda: self.engine.view["driver"])
            self.wait(lambda: self.world.output.level == 0)
            time.sleep(0.05)
            self.assertEqual(self.world.output.level, 0)
            self.engine.stop()

    def test_mirror_stops_at_once(self):
        self.start(pedal_action="mirror")
        for change in ("button", "brake", "focus", "game", "live"):
            with self.subTest(change):
                good = {"speed": 100.0, "gas": 0.3, "pedal": 0.0}
                self.world.frame = dict(good)
                self.switch_on()
                self.world.frame["pedal"] = 1.0
                self.wait(lambda: self.world.output.level == 1 and self.world.output.down)
                self.assertTrue(self.engine.view["driver"])
                if change == "button":
                    self.world.presses = ["toggle"]
                elif change in ("focus", "game"):
                    setattr(self.world, change, False)
                else:
                    self.world.frame.update({"brake": 0.5} if change == "brake"
                                            else {"live": False})
                self.wait(lambda: not self.world.output.down, 0.2)
                self.wait(self.off)
                self.world.focus = self.world.game = True
                time.sleep(0.05)
                self.assertEqual(self.world.output.level, 0)    # the pedal is still down
        self.world.frame = dict(good)
        self.switch_on()
        self.world.frame["pedal"] = 1.0
        self.wait(lambda: self.world.output.down and self.world.output.level == 1)
        self.engine.stop()
        self.assertFalse(self.world.output.down)

    def test_log_has_the_level_that_was_sent(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(engine, "LOG_FILE", Path(folder) / "log.csv"):
            self.start(write_log=True, pedal_action="mirror")
            self.switch_on()
            self.world.frame["pedal"] = 0.6
            time.sleep(0.4)
            self.engine.stop()
            with open(Path(folder) / "log.csv", encoding="utf-8") as file:
                last = list(csv.DictReader(file))[-1]
        self.assertEqual((last["throttle"], last["level_sent"], last["driver"]),
                         ("0.000", "0.600", "1"))


class CheckboxTest(unittest.TestCase):
    """Clicks the real checkbox, and listens to what the engine would play."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patches = [mock.patch.object(config, "CONFIG_FILE", Path(folder.name) / "c.json")]
        patches += [mock.patch.object(engine, n, f) for n, f in World().fakes.items()]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def open(self):
        root = tkinter.Tk()
        root.withdraw()
        window = app.App(root, config.load_config()[0], GAMES)
        self.heard = []
        window.engine.player.beep = lambda hz, ms: self.heard.append(hz)
        return window

    def click(self, parent):
        for child in parent.winfo_children():
            if child.winfo_class() == "TCheckbutton" and child["text"] == "Play sounds":
                child.invoke()
            self.click(child)

    def sounds(self, window):
        self.heard.clear()
        window.engine.player.play(ON)
        time.sleep(0.05)
        return bool(self.heard)

    def test_sounds_can_be_turned_off_and_on(self):
        window = self.open()
        self.assertTrue(self.sounds(window))
        self.click(window.root)
        self.assertFalse(self.sounds(window))
        window.close()
        window = self.open()        # after a restart
        self.assertFalse(self.sounds(window))
        self.click(window.root)
        self.assertTrue(self.sounds(window))
        window.close()


if __name__ == "__main__":
    unittest.main()
