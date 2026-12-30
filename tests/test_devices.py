import unittest
from unittest import mock

from sim_cruise_control import devices as app
from sim_cruise_control.config import DEFAULTS


class DevicesTest(unittest.TestCase):
    def test_vjoy_has_a_fixed_place(self):
        with mock.patch.object(app.C, "WinDLL", side_effect=OSError) as load:
            with self.assertRaises(RuntimeError):
                app.VJoyThrottle({**DEFAULTS, "vjoy_dll": "evil.dll"}, None)
        self.assertTrue(load.call_args[0][0].endswith(r"\vJoy\x64\vJoyInterface.dll"))


if __name__ == "__main__":
    unittest.main()
