import time
import unittest

from sim_cruise_control.sounds import AWAY, BACK, OFF, ON, Player, StateSounds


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
        player.play(((1, 0), (2, 0), (3, 0)))
        time.sleep(0.02)
        player.play(((4, 0),))
        player.play(((5, 0),))
        time.sleep(0.2)
        self.assertEqual(heard, [1, 5])


if __name__ == "__main__":
    unittest.main()
