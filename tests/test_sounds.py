import re
import time
import unittest
from pathlib import Path

from sim_cruise_control.sounds import AWAY, BACK, OFF, ON, Player, Sound, StateSounds


class StateSoundsTest(unittest.TestCase):
    def tones(self, *steps):
        """Steps are (time, active, away), checked every 5 ms like in the engine."""
        sounds, result = StateSounds(), []
        for i in range(round(steps[-1][0] / 0.005) + 1):
            now = i * 0.005
            _, active, away = [s for s in steps if s[0] <= now + 1e-6][-1]
            result.append(sounds.update(active, away, now))
        return [t for t in result if t]

    def test_takeover_and_return(self):
        self.assertEqual(self.tones((0, True, False), (1, True, True), (2, True, False),
                                    (3, False, False), (4, False, False)), [ON, AWAY, BACK, OFF])

    def test_no_sound_for_the_pedal_at_the_start(self):
        self.assertEqual(self.tones((0, True, True), (1, True, False), (2, True, True),
                                    (3, True, False), (4, True, False)), [ON, AWAY, BACK])

    def test_flicker_is_silent(self):
        steps = [(0, True, False)] + [(1 + i * 0.1, True, i % 2 == 0) for i in range(10)]
        self.assertEqual(self.tones(*steps, (3, True, False)), [ON])

    def test_off_while_paused(self):
        self.assertEqual(self.tones((0, True, False), (1, True, True), (2, False, True),
                                    (3, False, True)), [ON, AWAY, OFF])


class PlayerTest(unittest.TestCase):
    def test_new_sound_replaces_the_old_one(self):
        heard = []

        def beep(hz, _ms):
            heard.append(hz)
            time.sleep(0.05)
        player = Player(lambda: True, beep)
        player.start()
        player.play(Sound("a", ((1, 0), (2, 0), (3, 0))))
        time.sleep(0.02)
        player.play(Sound("b", ((4, 0),)))
        player.play(Sound("c", ((5, 0),)))
        time.sleep(0.2)
        self.assertEqual(heard, [1, 5])

    def test_turning_sounds_off_stops_the_rest_and_what_waits(self):
        heard, setting = [], {"on": True}

        def beep(hz, _ms):
            heard.append(hz)
            time.sleep(0.05)
        player = Player(lambda: setting["on"], beep)
        player.start()
        player.play(Sound("a", ((1, 0), (2, 0))))
        time.sleep(0.02)
        player.play(Sound("b", ((3, 0),)), "why")       # waits for the first tone
        setting["on"] = False
        player.silence()
        setting["on"] = True        # also when it is turned on again at once
        time.sleep(0.15)
        self.assertEqual(heard, [1])
        setting["on"] = False
        player.play(Sound("b", ((3, 0),)), "why")
        time.sleep(0.03)
        self.assertEqual(heard, [1])
        self.assertRegex(player.muted, r"^b, \d\d:\d\d:\d\d, why$")
        self.assertRegex(player.played, r"^a, \d\d:\d\d:\d\d$")


class OnePlaceTest(unittest.TestCase):
    """Only Player makes sounds. Message boxes also have one, so they are only for the start."""

    def test_no_other_sound_calls(self):
        folder = Path(__file__).parents[1] / "src" / "sim_cruise_control"
        found = {}
        for path in folder.glob("*.py"):
            code = path.read_text(encoding="utf-8")
            if path.name == "app.py":
                code = code[:code.index("def main():")]
            calls = re.findall(r"winsound|\bBeep|MessageBeep|PlaySound|mciSend|\bbell\b"
                               r"|messagebox|MessageBox|\.beep\(", code)
            if calls:
                found[path.name] = calls
        self.assertEqual(found, {"sounds.py": ["winsound", "Beep", ".beep("]})


if __name__ == "__main__":
    unittest.main()
