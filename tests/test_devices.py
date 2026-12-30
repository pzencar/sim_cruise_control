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

    def test_key_is_pressed_and_released_by_scan_code(self):
        key = app.PulsedKey(0xE050, 0.12)
        sent = []

        def send(_count, event, _size):
            sent.append((event._obj.u.key.scan, event._obj.u.key.flags))
            return 1
        key.u = mock.Mock(SendInput=send)
        key.set(1.0, 0.005)
        key.set(1.0, 0.005)
        key.close()
        key.close()
        self.assertEqual(sent, [(0x50, 0x9), (0x50, 0xB)])


if __name__ == "__main__":
    unittest.main()
