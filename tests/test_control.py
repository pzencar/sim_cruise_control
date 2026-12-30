import unittest

from sim_cruise_control.config import DEFAULTS
from sim_cruise_control.control import Cruise, Frame, Pulser, mirror_level

DT = 0.005


def make(speed=100, **settings):
    cruise = Cruise({**DEFAULTS, **settings})
    cruise.engage(Frame(speed, pedal=0.0))
    return cruise


def drive(cruise, speed, seconds, pedal=lambda t: 0.0):
    """Simple car, 200 kW and 1400 kg. Returns (time, km/h, cruise throttle)."""
    v, result = speed / 3.6, []
    for i in range(int(seconds / DT)):
        t = i * DT
        throttle = cruise.step(Frame(v * 3.6, pedal=pedal(t)), DT)
        gas = max(throttle, pedal(t))
        force = gas * min(200e3 / max(v, 5), 8400) - (1 - gas) * 490 - 0.4 * v * v - 168
        v += force / 1400 * DT
        result.append((t, v * 3.6, throttle))
    return result


class CruiseTest(unittest.TestCase):
    def test_holds_speed(self):
        speeds = [s for t, s, _ in drive(make(), 100, 40) if t > 20]
        self.assertGreater(min(speeds), 99)
        self.assertLess(max(speeds), 101)

    def test_faster_moves_to_next_step(self):
        cruise = make(102)
        cruise.change(1)
        self.assertEqual(cruise.target, 105)
        self.assertAlmostEqual(drive(cruise, 102, 40)[-1][1], 105, delta=1)

    def test_too_slow_to_start(self):
        self.assertFalse(make(20).active)

    def test_brake_handbrake_and_pause_cancel(self):
        for change in ({"brake": 0.1}, {"handbrake": 0.5}, {"live": False}, {"gear": 0}):
            cruise = make()
            self.assertEqual(cruise.step(Frame(100, **change), DT), 0)
            self.assertFalse(cruise.active, change)

    def test_sudden_stop_cancels(self):
        cruise = make()
        for speed in range(100, 60, -5):
            cruise.step(Frame(speed), 0.02)
        self.assertFalse(cruise.active)

    def test_clutch(self):
        cruise = make()
        self.assertEqual(cruise.step(Frame(100, clutch=0.0), DT), 0)
        self.assertTrue(cruise.active)
        cruise = make(clutch_action="cancel")
        cruise.step(Frame(100, clutch=0.0), DT)
        self.assertFalse(cruise.active)

    def test_pedal_overrides_and_cruise_resumes(self):
        cruise = make()
        log = drive(cruise, 100, 60, lambda t: 1.0 if 10 < t < 14 else 0.0)
        self.assertTrue(all(th == 0 for t, _, th in log if 10.1 < t < 13.9))
        self.assertGreater(max(s for _, s, _ in log), 120)
        self.assertTrue(cruise.active)
        self.assertAlmostEqual(log[-1][1], 100, delta=1)

    def test_pedal_can_cancel(self):
        cruise = make(pedal_action="cancel")
        cruise.step(Frame(100, pedal=0.0), DT)
        cruise.step(Frame(100, pedal=0.5), DT)
        self.assertFalse(cruise.active)

    def test_pulses_match_throttle(self):
        for level in (0.05, 0.5, 0.9):
            pulser = Pulser(0.12)
            on = sum(pulser.step(level, DT) for _ in range(20000)) / 20000
            self.assertAlmostEqual(on, level, delta=0.03)

    def test_unknown_clutch_direction(self):
        for up in (0.0, 1.0):
            cruise = Cruise(dict(DEFAULTS))
            cruise.engage(Frame(100, clutch=up, pedal=0.0, clutch_up=None))
            self.assertTrue(cruise.active)
            cruise.step(Frame(100, clutch=up, clutch_up=None), DT)
            self.assertEqual(cruise.paused, 0)
            cruise.step(Frame(100, clutch=1 - up, clutch_up=None), DT)
            self.assertGreater(cruise.paused, 0)
            cruise.step(Frame(100, clutch=up, clutch_up=None), DT)
            self.assertEqual(cruise.paused, 0)
            self.assertTrue(cruise.active)


class MirrorTest(unittest.TestCase):
    """pedal_action "mirror": the key follows the pedal while cruise is on."""

    STEP = 0.06     # one 5 ms step in a 120 ms pulse, and a pulse cut off at the end

    def drive(self, pedal, change=lambda t, frame: None, button_off=99):
        """Cruise holds a speed that needs 30 % throttle. Rows: time, level, key down."""
        self.cruise = Cruise({**DEFAULTS, "pedal_action": "mirror"})
        pulser = Pulser(DEFAULTS["pulse_period_s"])
        self.cruise.engage(Frame(100, gas=0.3, pedal=0.0))
        self.rows = []
        for i in range(int(6 / DT)):
            t = i * DT
            if t >= button_off:
                self.cruise.cancel("button")
            frame = Frame(100, pedal=pedal(t))
            change(t, frame)
            level = mirror_level(self.cruise, self.cruise.step(frame, DT), frame.pedal)
            self.rows.append((t, level, pulser.step(level, DT)))

    def key(self, start, end):
        """How much of the time the key is down."""
        keys = [key for t, _, key in self.rows if start <= t < end]
        return sum(keys) / len(keys)

    def test_pedal_and_return_to_cruise(self):
        for pedal, expected in ((0.6, 0.6), (0.96, 1.0), (1.0, 1.0)):
            self.drive(lambda t: pedal if 2 <= t < 4 else 0.0)
            self.assertAlmostEqual(self.key(0, 2), 0.3, delta=self.STEP)
            self.assertAlmostEqual(self.key(2.15, 4), expected, delta=self.STEP)
            self.assertAlmostEqual(self.key(4.15, 6), 0.3, delta=self.STEP)
            self.assertTrue(self.cruise.active)

    def test_smaller_pedal_changes_nothing(self):
        self.drive(lambda t: 0.2)
        self.assertAlmostEqual(self.key(0, 6), 0.3, delta=self.STEP)

    def test_clutch(self):
        def clutch(t, frame):
            frame.clutch = 0.0 if 2 <= t < 3 else 1.0
        self.drive(lambda t: 0.5 if t >= 1 else 0.0, clutch)
        self.assertAlmostEqual(self.key(2, 3), 0.5, delta=self.STEP)
        self.drive(lambda t: 0.0, clutch)
        self.assertEqual(self.key(2.01, 3), 0)

    def test_nothing_is_sent_after_cruise_is_off(self):
        def brake(t, frame):
            frame.brake = 0.5 if t >= 2 else 0.0
        for pedal in (0.5, 1.0):
            for options in ({"button_off": 2}, {"change": brake}):
                self.drive(lambda t: pedal if t >= 1 else 0.0, **options)
                self.assertGreater(self.key(1.2, 2), 0.4)
                self.assertFalse(self.cruise.active)
                self.assertEqual(self.key(2, 6), 0)

    def test_no_pedal_set(self):
        self.drive(lambda t: None)
        self.assertAlmostEqual(self.key(0, 6), 0.3, delta=self.STEP)


if __name__ == "__main__":
    unittest.main()
