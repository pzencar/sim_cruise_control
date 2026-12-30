import unittest

from sim_cruise_control.config import DEFAULTS
from sim_cruise_control.control import Cruise, Frame, Pulser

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


if __name__ == "__main__":
    unittest.main()
