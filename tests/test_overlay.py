import unittest

from sim_cruise_control.config import DEFAULTS, OVERLAY
from sim_cruise_control.drawing import size_at
from sim_cruise_control.overlay import Display, find_position, fit, is_wanted

VIEW = {"active": False, "message": "", "speed": 118.4, "target": 120.0, "last_target": 0.0,
        "paused": False, "driver": False, "front": True, "braking": False}
MAIN = (0, 0, 1920, 1080)
LEFT = (-2560, -200, 0, 1240)       # a second monitor with negative coordinates
SIZE = (200, 100)


class DisplayTest(unittest.TestCase):
    def setUp(self):
        self.display = Display()

    def look(self, now=0.0, **changes):
        return self.display.look({**VIEW, **changes}, now)

    def test_states(self):
        on = self.look(active=True)
        self.assertEqual((on.state, on.label, on.target, on.speed, on.dim),
                         ("on", "ON", "120", "118", False))
        self.assertEqual(self.look(active=True, driver=True).label, "PEDAL")
        self.assertEqual(self.look(active=True, braking=True).label, "BRAKING")
        self.assertEqual(self.look(active=True, paused=True).label, "PAUSED")
        self.assertEqual(self.look(active=True, paused=True, driver=True).label, "PAUSED")

    def test_off_shows_the_last_target_dimmed(self):
        off = self.look(last_target=90.0, driver=True, paused=True)
        self.assertEqual((off.state, off.target, off.dim), ("off", "90", True))
        off = self.look(speed=None)
        self.assertEqual((off.target, off.speed), ("--", "--"))

    def test_reason_is_shown_for_three_seconds(self):
        self.look(0, active=True, message="ON 120 km/h")
        for now, note in ((1, "Brake"), (3.9, "Brake"), (4.1, "")):
            self.assertEqual(self.look(now, message="OFF (brake)").note, note)
        self.look(5, active=True, message="ON 120 km/h")
        self.assertEqual(self.look(6, message="OFF (brake)").note, "Brake")
        self.assertEqual(self.look(7, active=True, message="ON 120 km/h").note, "")

    def test_reason_for_not_starting(self):
        self.look(0)
        self.assertEqual(self.look(1, message="Too slow, needs 30 km/h").note,
                         "Too slow, needs 30 km/h")

    def test_old_message_is_not_shown_at_the_start(self):
        self.assertEqual(self.look(0, message="OFF (brake)").note, "")

    def test_when_it_is_visible(self):
        cfg = {**DEFAULTS, "overlay": True, "overlay_locked": True}
        self.assertTrue(is_wanted(cfg, VIEW))
        away = {**VIEW, "front": False}
        self.assertFalse(is_wanted(cfg, away))
        self.assertTrue(is_wanted({**cfg, "overlay_only_in_game": False}, away))
        self.assertTrue(is_wanted({**cfg, "overlay_locked": False}, away))
        self.assertFalse(is_wanted({**cfg, "overlay": False}, VIEW))


class PositionTest(unittest.TestCase):
    def test_stays_where_it_is(self):
        self.assertEqual(fit(500, 300, SIZE, [MAIN], 10), (500, 300))

    def test_snaps_to_edges_and_centre(self):
        for x, y, result in ((9, 300, (0, 300)), (11, 300, (11, 300)), (1712, 300, (1720, 300)),
                             (853, 300, (860, 300)), (868, 300, (860, 300)), (871, 300, (871, 300)),
                             (500, 8, (500, 0)), (500, 971, (500, 980)), (500, 969, (500, 969)),
                             (4, 975, (0, 980))):
            self.assertEqual(fit(x, y, SIZE, [MAIN], 10), result)
        self.assertEqual(fit(9, 8, SIZE, [MAIN]), (9, 8))

    def test_stays_on_a_monitor(self):
        self.assertEqual(fit(-90, -50, SIZE, [MAIN]), (0, 0))
        self.assertEqual(fit(5000, 5000, SIZE, [MAIN]), (1720, 980))
        self.assertEqual(fit(300, 300, (3000, 2000), [MAIN]), (0, 0))

    def test_second_monitor_with_negative_coordinates(self):
        both = [MAIN, LEFT]
        self.assertEqual(fit(-1000, -100, SIZE, both, 10), (-1000, -100))
        self.assertEqual(fit(-2700, -300, SIZE, both), (-2560, -200))
        self.assertEqual(fit(-2555, 1135, SIZE, both, 10), (-2560, 1140))
        self.assertEqual(fit(-1385, 0, SIZE, both, 10), (-1380, 0))
        # The monitor changes when more than half of the overlay is on the other one.
        self.assertEqual(fit(-99, 300, SIZE, both), (0, 300))
        self.assertEqual(fit(-101, 300, SIZE, both), (-200, 300))

    def test_saved_position(self):
        self.assertEqual(find_position(-2000, 50, SIZE, [MAIN, LEFT]), (-2000, 50))
        self.assertEqual(find_position(1800, 300, SIZE, [MAIN]), (1720, 300))

    def test_lost_position_goes_to_the_main_monitor(self):
        bottom_centre = (860, 926)
        for x, y in ((-2000, 50), (1900, 300), (500, 1075), (None, None), (5, None), (99999, 0)):
            self.assertEqual(find_position(x, y, SIZE, [MAIN]), bottom_centre)

    def test_default_position_fits_for_every_size(self):
        for percent in (OVERLAY["overlay_size"].low, OVERLAY["overlay_size"].high):
            width, height = size_at(percent / 100 * 2)
            x, y = find_position(None, None, (width, height), [MAIN])
            self.assertTrue(0 <= x <= 1920 - width and 0 <= y <= 1080 - height)


if __name__ == "__main__":
    unittest.main()
