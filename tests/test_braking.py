"""The option to slow down with the brakes. Uses the real control loop of test_waiting.py."""
import unittest

from sim_cruise_control.config import DEFAULTS
from sim_cruise_control.control import Cruise, Frame, Pulser
from test_waiting import AWAY, BACK, DOWN, SLOWER, TOGGLE, UP, SimulationTest

DT = 0.005
REST = {"X": 0, "Y": 60000}         # both feet off the pedals
CARS = {"light": (900, 140e3, 1.0), "heavy": (2600, 220e3, 0.8), "race": (1200, 400e3, 2.0)}


class LoopTest(SimulationTest):
    """The car is 6 km/h too fast from second 1.5, so the brake key is used from then on."""

    def brake_with(self, *script, seconds=6, **settings):
        settings = {"braking": True, "pedal": UP, "brake_pedal": DOWN, **settings}
        self.run_with((0, {"axes": REST}), (1.5, {"speed": 106.0}), *script, seconds=seconds,
                      **settings)
        return self.sim

    def no_brake(self, start, end=99):
        self.assertFalse(self.sim.braked(start, end))

    def test_brakes_when_it_is_too_fast(self):
        sim = self.brake_with()
        self.assertTrue(sim.braked(2, 6))
        self.assertFalse(sim.pressed(2, 6))
        self.assertTrue(sim.view(3)["braking"])
        last = max(now for now, key, _ in sim.rows if key)
        first = min(now for now, key in sim.brakes if key)
        self.assertGreater(first - last, 0.149)

    def test_throttle_and_brake_have_separate_settings(self):
        """Other values for one of them never change the key of the other one."""
        throttle = {"kp": 0.1, "ki": 0.1, "pulse_period_s": 0.3, "max_throttle": 0.5}
        brake = {"brake_kp": 0.1, "brake_ki": 0.1, "brake_pulse_s": 0.3, "max_brake": 0.5}

        def keys(speed, **settings):
            sim = self.brake_with((3, {"speed": speed}), **settings)
            return ([key for _, key, _ in sim.rows], [key for _, key in sim.brakes])
        normal = keys(98.0)
        self.assertTrue(any(normal[0][600:]) and any(normal[1]))
        other = keys(98.0, **brake)
        self.assertEqual(other[0], normal[0])
        self.assertNotEqual(other[1], normal[1])
        other = keys(98.0, **throttle)
        self.assertNotEqual(other[0], normal[0])
        self.assertEqual(other[1], normal[1])

    def test_pulse_length_of_each_key(self):
        for name, first, second in (("pulse_period_s", 0.3, 0.12), ("brake_pulse_s", 0.12, 0.3)):
            sim = self.brake_with((1.5, {"speed": 98.0}), (4, {"speed": 106.0}), seconds=8,
                                  **{name: 0.3})
            for rows, start, wanted in (([(t, key) for t, key, _ in sim.rows], 2, first),
                                        (sim.brakes, 5, second)):
                rows = [row for row in rows if start < row[0] < start + 1.9]
                presses = [now for (now, key), (_, before) in zip(rows[1:], rows) if key > before]
                self.assertGreater(len(presses), 3)
                for a, b in zip(presses, presses[1:]):
                    self.assertAlmostEqual(b - a, wanted, delta=0.011)

    def test_never_without_the_option(self):
        self.brake_with(braking=False)
        self.no_brake(0)
        self.assertEqual(self.sim.view(5)["brake_problem"], "")

    def test_small_difference_is_left_to_the_car(self):
        self.brake_with((1.5, {"speed": 101.9}))
        self.no_brake(0)

    def test_the_drivers_brake_turns_it_off_and_releases_the_key_at_once(self):
        down = 0
        for i in range(30):
            t = 3 + i * 0.005
            sim = self.brake_with((t, {"axes": {"X": 0, "Y": 55000}}), seconds=3.5)
            keys = [key for now, key in sim.brakes if now >= t - 1e-6]
            down += keys[0]
            self.assertFalse(any(keys[1:]))
            self.is_off(t + 0.01, "brake")
        self.assertGreater(down, 3)

    def test_our_own_braking_in_the_game_value_does_not_turn_it_off(self):
        self.brake_with((1.7, {"brake": 0.6}))
        self.assertTrue(self.sim.braked(4, 6))

    def test_every_way_out_releases_both_keys(self):
        for change, reason in (
                ({"held": {TOGGLE}}, "button"), ({"handbrake": 0.5}, "handbrake"),
                ({"gear": 0}, "reverse"), ({"clutch": 0.0}, "clutch"),
                ({"status": 0}, "game not live"), ({"window": False}, "game closed"),
                ({"speed": 10.0}, "too slow"), ({"other_game": True, "gone": True}, None),
                ({"request": "output"}, "settings changed"),
                ({"request": "rescan"}, "settings changed")):
            with self.subTest(change):
                self.brake_with((3, change), clutch_action="cancel")
                self.assertTrue(self.sim.braked(2, 3))
                if reason:
                    self.is_off(3.02, reason)
                    self.no_brake(3.011)

    def test_waiting_releases_both_keys_and_continues(self):
        for away, back, wait in ((AWAY, BACK, 0.011), ({"status": 3}, {"status": 2}, 0.011),
                                 ({"moving": False}, {"moving": True}, 0.33)):
            with self.subTest(away):
                self.brake_with((3, away), (4, back), seconds=8)
                self.no_brake(3 + wait, 4.34)
                self.waits(3 + wait, 4.34)
                self.assertFalse(self.sim.view(3.5)["braking"])
                self.assertTrue(self.sim.braked(4.4, 8))

    def test_lock_screen(self):
        sim = self.brake_with((3, {**AWAY, "locked": True}), (3.5, {"locked": False}))
        self.assertTrue(sim.braked(2, 3))
        self.no_brake(3.52)

    def test_clutch_and_neutral_pause_the_brake(self):
        for change, back in (({"clutch": 0.0}, {"clutch": 1.0}), ({"gear": 1}, {"gear": 4})):
            self.brake_with((3, change), (4, back))
            self.no_brake(3.011, 4)
            self.assertTrue(self.sim.view(3.5)["paused"])
        # The reference starts again at the speed of the car and goes down to the target.
        self.assertTrue(self.sim.braked(4.2, 6))

    def test_any_throttle_of_the_driver_stops_the_brake(self):
        for level in (4000, 65535):
            self.brake_with((3, {"axes": {**REST, "X": level}}))
            self.assertTrue(self.sim.braked(2, 3))
            self.no_brake(3.011)
            self.assertTrue(self.sim.view(6)["active"])

    def test_below_the_lowest_speed(self):
        self.brake_with((3, {"speed": 29.0}), min_speed_kmh=30)
        self.no_brake(3.011)

    def test_pedal_that_is_not_set_or_not_connected(self):
        """Cruise control works normally then, and only a missing device is a problem."""
        for settings, axes, text in (
                ({"brake_pedal": None}, REST, ""), ({"pedal": None}, REST, ""),
                ({"pedal": None, "brake_pedal": None}, REST, ""),
                ({}, {"X": 0}, '"My brake pedal" is not connected'),
                ({}, {"Y": 60000}, '"My throttle pedal" is not connected')):
            with self.subTest((settings, text)):
                self.brake_with((0.1, {"axes": axes}), (6, {"speed": 98.0}), seconds=9,
                                **settings)
                self.no_brake(0)
                self.drives(7, 9)
                problem = self.sim.view(5)["brake_problem"]
                self.assertTrue(problem.startswith(text) if text else not problem, problem)

    def test_without_the_pedal_the_brake_of_the_game_counts(self):
        for settings in ({"brake_pedal": None}, {"brake_pedal": None, "pedal": None}):
            self.brake_with((3, {"brake": 0.2}), **settings)
            self.is_off(3.02, "brake")

    def test_unplugged_while_braking(self):
        """The game's value counts again, but only after our own braking has faded."""
        gone = {"axes": {"X": 0}}
        self.brake_with((1.7, {"brake": 0.3}), (3, gone), (3.6, {"brake": 0.0}))
        self.no_brake(3.011)
        self.assertTrue(self.sim.view(6)["active"])
        self.brake_with((1.7, {"brake": 0.3}), (3, gone))
        self.no_brake(3.011)
        self.assertTrue(self.sim.view(3.9)["active"])
        self.is_off(4.1, "brake")

    def test_lower_target_is_reached_slowly(self):
        """Never a sudden brake: the smoothed target goes down from the speed of now."""
        self.run_with((0, {"axes": REST}), (2, {"held": {SLOWER}}), (4, {"held": set()}),
                      seconds=6, braking=True, pedal=UP, brake_pedal=DOWN)
        self.assertLess(self.sim.view(5)["target"], 80)
        self.no_brake(0, 2.1)
        self.assertTrue(self.sim.braked(2.1, 6))

    def test_buttons_for_binding_press_only_their_key(self):
        for key, throttle, brake in (("throttle_key", True, False), ("brake_key", False, True)):
            self.sim = None
            sim = self.brake_with((2, {"request": ("push", key)}), seconds=9)
            self.assertEqual((sim.pressed(7.1, 8.4), sim.braked(7.1, 8.4)), (throttle, brake))
            self.assertFalse(sim.pressed(8.52, 9) or sim.braked(8.52, 9))
            self.assertFalse(sim.pressed(2.02, 6.9) or sim.braked(2.02, 6.9))


class CrashTest(unittest.TestCase):
    def test_own_braking_is_no_crash_but_a_crash_is(self):
        for lost, active in ((18, True), (40, False)):       # km/h in 0.35 s
            cruise = Cruise({**DEFAULTS, "braking": True})
            cruise.engage(Frame(150, pedal=0.0), 100)
            for _ in range(400):
                cruise.step(Frame(150, pedal=0.0), DT, True)
            self.assertGreater(cruise.brake, 0)
            for i in range(70):
                cruise.step(Frame(150 - lost * i / 70, pedal=0.0), DT, True)
            self.assertEqual(cruise.active, active, cruise.message)


class CarTest(unittest.TestCase):
    """Simple cars with slow and fast key smoothing in the game."""

    def drive(self, car, rate, seconds, slope=0, change=None):
        mass, power, brakes = CARS[car]
        cruise = Cruise({**DEFAULTS, "braking": True})
        cruise.engage(Frame(100, gas=0.3, pedal=0.0))
        keys = [Pulser(DEFAULTS[name]) for name in ("pulse_period_s", "brake_pulse_s")]
        v, felt, speeds, changes, last = 100 / 3.6, [0.3, 0.0], [], 0, None
        for i in range(int(seconds / DT)):
            if change and i == int(10 / DT):
                cruise.target = change
            throttle = cruise.step(Frame(v * 3.6, pedal=0.0), DT, True)
            self.assertTrue(cruise.active, cruise.message)
            self.assertFalse(throttle > 0 and cruise.brake > 0)
            used = 0 if throttle > 0 else 1 if cruise.brake > 0 else last
            changes += last is not None and used != last
            last = used
            for n, level in enumerate((throttle, cruise.brake)):
                goal = float(keys[n].step(level, DT))
                felt[n] += max(-rate * DT, min(rate * DT, goal - felt[n]))
            weight = mass * 9.81
            force = (felt[0] * min(power / v, 0.7 * weight) - (1 - felt[0]) * 0.035 * weight
                     - 0.42 * v * v - 0.012 * weight - felt[1] * brakes * weight
                     + (weight * slope / 100 if i * DT > 10 else 0))
            v += force / mass * DT
            speeds.append(v * 3.6)
        return speeds, changes, cruise

    def test_flat_road_does_not_brake(self):
        """Only a few short taps in the first seconds, when a game reacts at once to the keys."""
        for car in CARS:
            for rate in (2, 6, 50):
                speeds, changes, cruise = self.drive(car, rate, 40)
                self.assertLessEqual(changes, 4 if rate == 50 else 0)
                self.assertGreater(cruise.since_brake, 30)
                self.assertLess(max(abs(s - 100) for s in speeds[6000:]), 1 if rate > 2 else 2)

    def test_holds_the_speed_downhill(self):
        for car in CARS:
            for rate in (6, 50):
                speeds, changes, _ = self.drive(car, rate, 50, slope=8)
                self.assertLess(max(speeds[7000:]), 102.5)
                self.assertGreater(min(speeds[7000:]), 99)
                self.assertLessEqual(changes, 5 if rate == 50 else 2)

    def test_lower_target(self):
        for car in CARS:
            for rate in (6, 50):
                speeds, changes, _ = self.drive(car, rate, 35, change=70)
                self.assertGreater(min(speeds), 67)
                self.assertLess(abs(speeds[-1] - 70), 1)
                self.assertLessEqual(changes, 6 if rate == 50 else 2)
                steepest = max(speeds[i] - speeds[i + 200] for i in range(2000, 6800))
                self.assertLess(steepest, 18)       # km/h in one second


if __name__ == "__main__":
    unittest.main()
