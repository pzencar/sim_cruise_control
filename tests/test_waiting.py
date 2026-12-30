"""Runs the real control loop with a fake clock, fake game memory and fake pedals.

It checks what happens when the game is paused or another window is in front.
"""
import json
import unittest
from unittest import mock

from sim_cruise_control import devices, engine, games
from sim_cruise_control.config import DEFAULTS
from sim_cruise_control.control import Pulser
from sim_cruise_control.games import GAMES
from test_games import AC, EVO, FakeMemory

TOGGLE, SLOWER, FASTER = 0x75, 0x76, 0x77
OTHER = ("notepad.exe", "")
AWAY = {"focus": OTHER}
BACK = {"focus": ("assettocorsaevo.exe", "")}
UP = {"device": "0000:0000#0", "axis": "X", "released": 0, "pressed": 65535}
DOWN = {**UP, "axis": "Y", "released": 60000, "pressed": 20000}     # an inverted axis


class Simulation:
    def __init__(self, script, seconds, game, settings):
        self.t, self.ticks, self.rows = 100.0, 0, []
        self.script, self.end = sorted(script, key=lambda event: event[0]), seconds
        self.game = game
        self.focus = (game["exe"][0], "")
        self.held, self.axes, self.window, self.moving = set(), {}, True, True
        self.locked = False     # Windows refuses key presses, like on the lock screen
        self.values = {"speed": 100.0, "gas": 0.3, "brake": 0.0, "gear": 4, "clutch": 1.0,
                       "handbrake": 0.0, "status": 2}
        self.jitter = 0.001     # a real speed always changes a little
        self.gone = self.other_game = False
        self.memory = FakeMemory()
        self.memory.add(game)
        find = self.memory.open
        self.memory.open = lambda name, size: None if self.gone else find(name, size)
        self.key = False
        sim = self

        class Sticks(devices.Sticks):
            def __init__(self):
                self.ids = self.state = {}

            def poll(self):
                pass

            def axis(self, _device, axis):
                return sim.axes.get(axis)

        class Buttons(devices.Buttons):
            def _down(self, button):
                return button["key"] in sim.held

        class Window:
            handle = 1

            def exists(self, _window):
                return sim.window

            def current(self):
                return sim.focus

        class Key(devices.KeyboardThrottle):
            def __init__(self, cfg, _sticks):
                self.pulser, self.down = Pulser(cfg["pulse_period_s"]), False

            def _send(self, down):
                if sim.locked:
                    raise OSError
                self.down = sim.key = down

        cfg = {**json.loads(json.dumps(DEFAULTS)), **settings}
        fakes = {"Sticks": Sticks, "Buttons": Buttons, "GameWindow": Window,
                 "KeyboardThrottle": Key, "time": self,
                 "Telemetry": lambda all_games: games.Telemetry(all_games, self.memory)}
        with mock.patch.multiple(engine, **fakes), mock.patch.object(games, "time", self):
            self.engine = engine.Engine(cfg, [game] if game not in GAMES else GAMES)
            self.engine.player = mock.Mock()
            self.engine.out = self.engine.log_file = None
            self.engine._loop()

    def perf_counter(self):
        return self.t

    def sleep(self, seconds):
        """One step of the loop has ended. Prepare the next one."""
        now = self.t - 100
        self.rows.append((now, self.key, dict(self.engine.view)))
        if now >= self.end:
            self.engine.stopping.set()
        self.t += seconds
        self.ticks += 1
        while self.script and self.script[0][0] <= now + 1e-6:
            for name, value in self.script.pop(0)[1].items():
                if name in self.values:
                    self.values[name] = value
                elif name == "request":
                    self.engine.ask(value)
                else:
                    assert hasattr(self, name), name
                    setattr(self, name, value)
        speed = self.values["speed"] + self.ticks % 2 * self.jitter
        self.memory.put(self.game, **{**self.values, "speed": speed})
        if self.moving:
            self.memory.put(self.game, packet_id=self.ticks)
        if self.other_game:
            self.memory.add(AC)
            self.memory.put(AC, packet_id=self.ticks, status=2, speed=100)

    def view(self, t):
        return [view for now, _, view in self.rows if now <= t][-1]

    def pressed(self, start, end):
        return any(key for now, key, _ in self.rows if start <= now <= end)


class SimulationTest(unittest.TestCase):
    def run_with(self, *script, seconds=8, game=EVO, **settings):
        """Cruise control is switched on after 0.5 s."""
        start = [(0.5, {"held": {TOGGLE}}), (0.6, {"held": set()})]
        self.sim = Simulation(start + list(script), seconds, game, settings)
        self.assertTrue(self.sim.view(1)["active"], self.sim.view(1)["message"])
        self.assertTrue(self.sim.pressed(0.7, 1))
        return self.sim

    def waits(self, start, end):
        """It is on, it shows a pause, and the key is up all the time."""
        self.assertFalse(self.sim.pressed(start, end))
        for now, _, view in self.sim.rows:
            if start <= now <= end:
                self.assertEqual((view["active"], view["paused"], view["target"]),
                                 (True, True, 100.0), (now, view["message"]))

    def drives(self, start, end):
        self.assertTrue(self.sim.pressed(start, end))
        view = self.sim.view(end)
        self.assertEqual((view["active"], view["paused"]), (True, False), view["message"])

    def is_off(self, t, reason):
        self.assertEqual(self.sim.view(t)["message"], f"OFF ({reason})")
        self.assertFalse(self.sim.pressed(t, 99))


class WaitingTest(SimulationTest):
    def test_other_window_and_pause(self):
        for away, back in ((AWAY, BACK), ({"status": 3}, {"status": 2}),
                           ({"status": 3, "moving": False}, {"status": 2, "moving": True})):
            self.run_with((2, away), (4, back))
            self.waits(2.011, 4.34)
            self.drives(4.4, 8)

    def test_data_that_stops(self):
        self.run_with((2, {"moving": False}), (4, {"moving": True}))
        self.waits(2.33, 4.34)
        self.drives(4.4, 8)

    def test_key_is_released_in_the_first_step(self):
        """Leave the game at many moments of the pulse, also while the key is down."""
        down = 0
        for i in range(30):
            sim = self.run_with((2 + i * 0.005, AWAY), seconds=2.5)
            keys = [key for now, key, _ in sim.rows if now >= 2 + i * 0.005 - 1e-6]
            down += keys[0]
            self.assertFalse(any(keys[1:]))
        self.assertGreater(down, 3)

    def test_long_pause(self):
        self.run_with((2, {"status": 3, "moving": False}), (900, {"status": 2, "moving": True}),
                      seconds=903)
        self.waits(2.011, 900.3)
        self.drives(900.5, 903)

    def test_flickering_focus(self):
        changes = [(2 + i * 0.2, BACK if i % 2 else AWAY) for i in range(20)]
        self.run_with(*changes)
        self.waits(2.011, 6.1)
        self.drives(6.2, 8)

    def test_driver_inputs_are_ignored_while_waiting(self):
        for away, back in ((AWAY, BACK), ({"status": 3}, {"status": 2})):
            for press, release in (
                    ({"brake": 1.0}, {"brake": 0.0}), ({"handbrake": 1.0}, {"handbrake": 0.0}),
                    ({"clutch": 0.0}, {"clutch": 1.0}), ({"gear": 0}, {"gear": 4}),
                    ({"axes": {"X": 65535}}, {"axes": {"X": 0}}),
                    ({"held": {TOGGLE}}, {"held": set()}), ({"held": {SLOWER}}, {"held": set()})):
                with self.subTest(press):
                    self.run_with((1, {"axes": {"X": 0}}), (2, away), (2.5, press), (3.5, release),
                                  (4, back), seconds=6, pedal=UP, clutch_action="cancel",
                                  pedal_action="cancel")
                    self.waits(2.011, 4.34)
                    self.drives(4.4, 6)

    def test_inputs_during_the_first_moment_after_the_return_are_ignored(self):
        self.run_with((2, AWAY), (4, BACK), (4.1, {"held": {TOGGLE}, "brake": 1.0}),
                      (4.2, {"held": set(), "brake": 0.0}))
        self.drives(4.4, 8)

    def test_pedals_that_are_held_on_return(self):
        for press, reason in (({"brake": 0.5}, "brake"), ({"handbrake": 0.5}, "handbrake"),
                              ({"clutch": 0.0}, "clutch"),
                              ({"gear": 0}, "reverse"), ({"speed": 10.0}, "too slow"),
                              ({"axes": {"X": 65535}}, "throttle pedal")):
            with self.subTest(reason):
                self.run_with((1, {"axes": {"X": 0}}), (2, AWAY), (3, press), (4, BACK),
                              pedal=UP, clutch_action="cancel", pedal_action="cancel")
                self.waits(2.011, 4.34)
                self.is_off(4.4, reason)
                self.assertFalse(self.sim.pressed(2.011, 8))
        self.run_with((2, AWAY), (3, {"clutch": 0.0}), (4, BACK), (5, {"clutch": 1.0}))
        self.waits(2.011, 5)
        self.drives(5.1, 8)

    def test_button_that_is_still_held_on_return_does_nothing(self):
        for key in (TOGGLE, SLOWER, FASTER):
            self.run_with((2, AWAY), (3.5, {"held": {key}}), (4, BACK))
            self.drives(4.4, 8)
            self.assertEqual(self.sim.view(8)["target"], 100)
        self.run_with((1.9, {"held": {FASTER}}), (2, AWAY), (4, BACK))      # held all the time
        self.assertEqual(self.sim.view(8)["target"], 105)
        self.run_with((2, AWAY), (4, BACK), (5, {"held": {TOGGLE}}))        # works again
        self.is_off(5.1, "button")

    def test_end_of_the_drive_turns_it_off(self):
        for change, reason in (({"window": False}, "game closed"), ({"status": 0}, "game not live"),
                               ({"status": 1}, "game not live")):
            for before in ({}, AWAY, {"status": 3, "moving": False}):
                with self.subTest((change, before)):
                    self.run_with((2, before), (3, change), (4, {"status": 2, **BACK}))
                    self.is_off(3.1, reason)

    def test_memory_goes_away(self):
        """Noticed within 5 seconds, when the app opens it again."""
        self.run_with((2, {"moving": False, "gone": True}))
        self.waits(2.33, 6.9)
        self.is_off(7.1, "game closed")

    def test_another_game(self):
        self.run_with((2, {"status": 3, "moving": False}), (3, {"other_game": True}))
        self.waits(2.33, 3)
        self.is_off(3.1, "another game")

    def test_gap_is_not_a_crash_and_continues_smoothly(self):
        sim = self.run_with((2, AWAY), (3, {"speed": 60.0}), (4, BACK), (4.5, {"speed": 60.0}))
        self.drives(4.4, 6)
        first = [view["throttle"] for now, _, view in sim.rows if 4.36 <= now <= 4.6]
        before = sim.view(1.9)["throttle"]
        self.assertLess(max(first) - before, 0.15)      # it does not jump to full throttle

    def test_simple_settings_and_output(self):
        self.run_with((2, AWAY), (3, {"request": "pulse"}), (4, BACK))
        self.waits(2.011, 4.34)
        self.drives(4.4, 8)
        self.run_with((2, AWAY), (3, {"request": "output"}), (4, BACK))
        self.is_off(3.1, "settings changed")

    def test_lock_screen(self):
        """Windows refuses to release the key there, so it is released as soon as possible."""
        stuck = 0
        for i in range(12):
            sim = self.run_with((2 + i * 0.01, {**AWAY, "locked": True}), (3, {"locked": False}),
                                (4, BACK), seconds=5)
            stuck += sim.pressed(2.5, 2.9)
            self.assertFalse(sim.pressed(3.02, 4.3))
            self.drives(4.4, 5)
        self.assertGreater(stuck, 0)

    def test_game_without_a_pause_value(self):
        game = games.check_game({**{k: v for k, v in EVO.items() if k != "title"},
                                 "paused": None})
        self.run_with((2, {"jitter": 0.0}), (4, {"jitter": 0.001}), game=game)
        self.waits(2.52, 4.34)
        self.drives(4.4, 8)
        self.run_with((2, {"status": 5}), (4, {"status": 2}), game=game)
        self.waits(2.011, 4.34)
        self.drives(4.4, 8)
        self.run_with((2, {"jitter": 0.0}))     # EVO has a pause value, so this is no pause
        self.drives(3, 8)


class PedalsTest(SimulationTest):
    """The driver's own brake and clutch pedals."""

    def test_brake(self):
        rest, half = {"Y": 60000}, {"Y": 50000}
        self.run_with((0, {"axes": rest}), (2, {"axes": half}), brake_pedal=DOWN)
        self.is_off(2.1, "brake")
        self.run_with((0, {"axes": rest}), (2, {"brake": 0.5}), brake_pedal=DOWN)
        self.is_off(2.1, "brake")       # the brake of the game still counts

    def test_not_connected(self):
        self.run_with(brake_pedal=DOWN, clutch_pedal=UP)
        self.drives(2, 8)
        self.assertEqual(self.sim.view(8)["levels"],
                         {"pedal": None, "brake_pedal": None, "clutch_pedal": None})
        self.run_with((2, {"clutch": 0.0}), clutch_pedal=UP, clutch_action="cancel")
        self.is_off(2.1, "clutch")

    def test_clutch(self):
        rest, small, pressed = {"X": 0}, {"X": 5000}, {"X": 12000}
        automatic = [(2 + i * 0.5, {"clutch": i % 2}) for i in range(8)]    # shift assists
        self.run_with((0, {"axes": rest}), *automatic, (7, {"axes": small}),
                      clutch_pedal=UP, clutch_action="cancel")
        self.drives(2, 8)
        self.run_with((0, {"axes": rest}), (2, {"axes": pressed}),
                      clutch_pedal=UP, clutch_action="cancel")
        self.is_off(2.1, "clutch")
        self.run_with((0, {"axes": rest}), (2, {"axes": pressed}), (3, {"axes": rest}),
                      clutch_pedal=UP)
        self.waits(2.011, 3)
        self.drives(3.1, 8)


if __name__ == "__main__":
    unittest.main()
