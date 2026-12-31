import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sim_cruise_control import config as app
from sim_cruise_control.config import DEFAULTS, OLD_FILES

OLD = {**DEFAULTS, **OLD_FILES}      # what a file without these settings gives


class ConfigTest(unittest.TestCase):
    """Uses a temporary folder in place of the real one."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("CONFIG_FILE", "BROKEN_FILE"):
            patch = mock.patch.object(app, name, Path(folder.name) / name)
            patch.start()
            self.addCleanup(patch.stop)

    def config(self, content):
        text = content if isinstance(content, str) else json.dumps(content)
        app.CONFIG_FILE.write_text(text, encoding="utf-8")
        return app.load_config()

    def test_first_start(self):
        self.assertEqual(app.load_config(), (DEFAULTS, ""))
        self.assertFalse(DEFAULTS["notice_accepted"])

    def test_old_config_still_works(self):
        old = json.loads(json.dumps(DEFAULTS))
        del old["notice_accepted"]
        old["vjoy_dll"] = "C:\\evil.dll"
        old["pedal"] = {"device": "044f:b371#0", "axis": "Z", "released": 65535, "pressed": 0}
        old["buttons"]["toggle"] = {"device": "1234:abcd#1", "button": 31}
        old["buttons"]["resume"] = None
        old["step_kmh"] = 10.0
        cfg, problem = self.config(old)
        self.assertEqual(problem, "")
        self.assertNotIn("vjoy_dll", cfg)
        del old["vjoy_dll"]
        self.assertEqual(cfg, {**old, "notice_accepted": False})

    def test_removed_mirror_option(self):
        other = {**DEFAULTS, "clutch_action": "cancel", "sounds": False, "step_kmh": 10}
        cfg, problem = self.config({**other, "pedal_action": "mirror"})
        self.assertEqual((cfg, problem), ({**other, "pedal_action": "override"}, ""))

    def test_brake_pedal(self):
        pedal = {"device": "044f:b371#0", "axis": "Z", "released": 65535, "pressed": 0}
        brake = {**pedal, "axis": "X"}
        good = {"pedal": pedal, "brake_pedal": brake}
        self.assertEqual(self.config(good), ({**OLD, **good}, ""))
        for bad in (5, "X", {}, {**brake, "axis": "Q"}, {**brake, "device": "x"},
                    {**brake, "pressed": 65000}, {**brake, "axis": "Z"}):
            cfg, problem = self.config({**good, "brake_pedal": bad})
            self.assertEqual(cfg, {**OLD, **good, "brake_pedal": None})
            self.assertIn("brake_pedal", problem)

    def test_removed_clutch_pedal(self):
        pedal = {"device": "044f:b371#0", "axis": "Z", "released": 65535, "pressed": 0}
        for old in (pedal, None, "damaged"):
            self.assertEqual(self.config({"pedal": pedal, "clutch_pedal": old}),
                             ({**OLD, "pedal": pedal}, ""))

    def test_braking_settings(self):
        good = {"braking": True, "brake_margin_kmh": 5, "decel_kmh_s": 10, "max_brake": 0.6,
                "brake_kp": 0.1, "brake_ki": 0.05, "brake_pulse_s": 0.2,
                "brake_scancode": 0xE050}
        self.assertEqual(self.config(good), ({**OLD, **good}, ""))
        for margin in (1, 2, 3.0):      # a saved value stays, also the old default 3
            self.assertEqual(self.config({"brake_margin_kmh": margin})[0]["brake_margin_kmh"],
                             margin)
        cfg, problem = self.config({"braking": 1, "max_brake": 1, "brake_scancode": 0})
        self.assertEqual(cfg, {**OLD, "braking": True, "max_brake": 0.6})
        for name in ("braking", "max_brake", "brake_scancode"):
            self.assertIn(name, problem)

    def test_an_update_turns_nothing_on_and_changes_no_value(self):
        """A file of 1.1.1 has no braking and no overlay. A file of 1.2.2 has everything."""
        new = ("braking", "overlay", "overlay_locked")
        old = {name: value for name, value in DEFAULTS.items() if name not in new}
        old.update(sounds=True, kp=0.06, ki=0.025, min_speed_kmh=30, max_speed_kmh=250)
        self.assertEqual(self.config(old), ({**old, **dict.fromkeys(new, False)}, ""))
        for on in (False, True):
            full = {**old, **dict.fromkeys(new, on), "max_brake": 0.3, "decel_kmh_s": 7.0}
            self.assertEqual(self.config(full), (full, ""))

    def test_throttle_values_of_1_2_0_are_not_used_for_the_brake(self):
        cfg, problem = self.config({"ki": 0.1, "pulse_period_s": 0.3, "brake_kp": 0.1})
        self.assertEqual((cfg, problem), ({**OLD, "ki": 0.1, "pulse_period_s": 0.3,
                                           "brake_kp": 0.1}, ""))
        self.assertEqual((cfg["brake_ki"], cfg["brake_pulse_s"]), (0.02, 0.12))
        cfg, problem = self.config({"brake_ki": 5, "brake_pulse_s": 0})
        self.assertEqual((cfg["brake_ki"], cfg["brake_pulse_s"]), (0.1, 0.04))
        self.assertIn("brake_ki, brake_pulse_s", problem)

    def test_one_key_is_never_used_for_both(self):
        cfg, problem = self.config({"throttle_scancode": 0x1F})     # from an older version
        self.assertEqual((cfg["throttle_scancode"], cfg["brake_scancode"], problem),
                         (0x1F, 0x11, ""))
        cfg, problem = self.config({"throttle_scancode": 0x20, "brake_scancode": 0x20})
        self.assertEqual((cfg["throttle_scancode"], cfg["brake_scancode"]), (0x20, 0x1F))
        self.assertIn("brake_scancode", problem)

    def test_save_and_load(self):
        cfg = {**DEFAULTS, "notice_accepted": True, "kp": 0.1}
        app.save_config(cfg)
        self.assertEqual(app.load_config(), (cfg, ""))

    def test_wrong_values_are_repaired(self):
        cfg, problem = self.config(
            '{"kp": 99, "ki": NaN, "step_kmh": "5", "max_throttle": -1, "brake_cancel": 1e999,'
            ' "output": ["vjoy"], "clutch_action": "x", "sounds": 1, "vjoy_device": 1.5,'
            ' "min_speed_kmh": 1' + "0" * 400 + ', "pedal": {"device": 5}, "accel_kmh_s": 9,'
            ' "throttle_scancode": 256, "buttons": {"toggle": {"key": "F6"}, "faster":'
            ' {"device": "044f:b371#0", "button": 40}, "slower": {"key": 65}, "x": 1}}')
        self.assertEqual(cfg, {**OLD, "kp": 0.3, "max_throttle": 0.2, "accel_kmh_s": 9,
                               "buttons": {**DEFAULTS["buttons"], "slower": {"key": 65}}})
        for name in ("kp", "ki", "output", "pedal", "toggle", "faster"):
            self.assertIn(name, problem)
        self.assertEqual(self.config({"pedal": {"device": "044f:b371#0", "axis": "X",
                                                "released": 9, "pressed": 9}})[0], OLD)
        self.assertEqual(self.config({"buttons": 3})[0], OLD)

    def test_overlay_settings(self):
        good = {"overlay": True, "overlay_locked": True, "overlay_only_in_game": False,
                "overlay_size": 150, "overlay_panel": 40, "overlay_x": -2000, "overlay_y": 0}
        self.assertEqual(self.config(good), ({**OLD, **good}, ""))
        cfg, problem = self.config({"overlay": 1, "overlay_size": 9999, "overlay_panel": -5,
                                    "overlay_x": 1.5, "overlay_y": 10 ** 9})
        self.assertEqual(cfg, {**OLD, "overlay": True, "overlay_size": 250})
        for name in ("overlay,", "overlay_size", "overlay_panel", "overlay_x", "overlay_y"):
            self.assertIn(name, problem)

    def test_unreadable_config_is_kept(self):
        for content in ("{oops", "", "[1]", "null", "[" * 100000):
            cfg, problem = self.config(content)
            self.assertEqual(cfg, DEFAULTS)
            self.assertIn("damaged", problem)
            self.assertEqual(app.BROKEN_FILE.read_text(encoding="utf-8"), content)

    def test_defaults_are_inside_the_limits(self):
        for name, (low, high) in app.LIMITS.items():
            self.assertTrue(low <= DEFAULTS[name] <= high, name)


if __name__ == "__main__":
    unittest.main()
