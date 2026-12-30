import copy
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sim_cruise_control import games as app
from sim_cruise_control.games import GAMES, Telemetry


class FakeMemory:
    """Shared memory made of byte arrays. Like Windows, it refuses a size that is too large."""

    def __init__(self):
        self.maps = {}

    def open(self, name, size):
        return name if len(self.maps.get(name, b"")) >= size else None

    def read(self, opened):
        return bytes(self.maps[opened])

    def close(self, opened):
        pass

    def add(self, game):
        for name in (game["physics"], game["graphics"]):
            self.maps[name] = bytearray(400)

    def put(self, game, **values):
        for name, value in values.items():
            where, offset, kind = game["fields"][name]
            struct.pack_into("<" + kind, self.maps[game[where]], offset, value)


EVO, AC = GAMES
EVO_FOCUS, AC_FOCUS = ("assettocorsaevo.exe", ""), ("acs.exe", "")


class TelemetryTest(unittest.TestCase):
    def setUp(self):
        self.memory = FakeMemory()
        self.telemetry = Telemetry(GAMES, self.memory)
        self.now = 10.0
        self.packet = 0

    def tick(self, *moving, focus=("other.exe", ""), seconds=0.01):
        self.now += seconds
        self.packet += 1
        for game in moving:
            self.memory.put(game, packet_id=self.packet)
        return self.telemetry.read(focus, self.now)

    def test_no_game(self):
        self.assertIsNone(self.tick())
        self.assertIsNone(self.telemetry.game)

    def test_reads_evo(self):
        self.memory.add(EVO)
        self.memory.put(EVO, speed=123.5, gas=0.25, brake=0.5, gear=4, clutch=1.0,
                        status=2, handbrake=0.75)
        self.tick(EVO)
        f = self.tick(EVO, focus=EVO_FOCUS)
        self.assertIs(self.telemetry.game, EVO)
        self.assertEqual((f.speed, f.gas, f.brake, f.gear, f.clutch, f.handbrake, f.live,
                          f.clutch_up), (123.5, 0.25, 0.5, 4, 1.0, 0.75, True, 1.0))
        self.memory.put(EVO, status=3)
        f = self.tick(EVO)
        self.assertEqual((f.live, f.halted), (False, True))
        for status in (0, 1, 7):
            self.memory.put(EVO, status=status)
            f = self.tick(EVO)
            self.assertEqual((f.live, f.halted), (False, False))

    def test_reads_ac_without_handbrake(self):
        self.memory.add(AC)
        self.memory.put(AC, speed=80, gear=3, status=2)
        self.tick(AC)
        f = self.tick(AC)
        self.assertIs(self.telemetry.game, AC)
        self.assertEqual((f.handbrake, f.clutch_up, f.live), (0.0, None, True))

    def test_only_a_changing_packet_id_counts(self):
        self.memory.add(EVO)
        self.memory.add(AC)
        self.tick(AC)
        self.tick(AC)
        self.assertIs(self.telemetry.game, AC)
        self.assertIsNotNone(self.tick(seconds=0.1))
        self.assertIsNone(self.tick(seconds=0.4))
        self.assertIsNone(self.telemetry.game)

    def test_found_again_after_a_restart(self):
        self.memory.add(EVO)
        self.tick(EVO)
        self.assertIsNotNone(self.tick(EVO))
        self.tick(seconds=6)
        self.tick(EVO, seconds=2)
        self.assertIsNotNone(self.tick(EVO))

    def test_prefers_the_game_in_front(self):
        self.memory.add(EVO)
        self.memory.add(AC)
        self.tick(EVO, AC)
        for focus, game in ((AC_FOCUS, AC), (("other.exe", ""), AC), (EVO_FOCUS, EVO)):
            self.tick(EVO, AC, focus=focus)
            self.assertIs(self.telemetry.game, game)

    def test_broken_numbers_and_small_maps_are_refused(self):
        self.memory.add(EVO)
        self.tick(EVO)
        for bad in (float("nan"), float("inf"), -5, 5000):
            self.memory.put(EVO, speed=bad)
            self.assertIsNone(self.tick(EVO))
        self.memory.maps[AC["physics"]] = bytearray(100)
        self.memory.maps[AC["graphics"]] = bytearray(400)
        self.assertIsNone(self.tick(seconds=2))

    def test_focus(self):
        self.assertTrue(app.in_focus(EVO, EVO_FOCUS))
        self.assertFalse(app.in_focus(EVO, AC_FOCUS))
        self.assertFalse(app.in_focus(AC, ("ac2-win64-shipping.exe", "Assetto Corsa")))
        self.assertTrue(app.in_focus(EVO, (None, "Assetto Corsa EVO")))
        self.assertFalse(app.in_focus(AC, (None, "Assetto Corsa")))
        self.assertFalse(app.in_focus(EVO, ("chrome.exe", "Assetto Corsa EVO")))

    def test_missing_optional_fields_are_safe(self):
        fields = {k: EVO["fields"][k] for k in app.REQUIRED_FIELDS}
        game = app.check_game({"name": "X", "exe": ["X.exe"], "physics": "x", "fields": fields})
        self.telemetry = Telemetry([game], self.memory)
        self.memory.maps["x"] = bytearray(32)
        self.memory.put(game, speed=100, gear=5)
        self.tick(game)
        f = self.tick(game, focus=("x.exe", ""))
        self.assertTrue(self.telemetry.reader.seen)
        self.assertEqual((f.gas, f.clutch, f.clutch_up, f.handbrake, f.live), (0, 1, 1, 0, True))


    def test_game_without_a_pause_value(self):
        game = app.check_game({**{k: v for k, v in EVO.items() if k != "title"},
                               "paused": None})
        self.telemetry = Telemetry([game], self.memory)
        self.memory.add(game)
        self.memory.put(game, speed=100, gear=5, status=2)
        for _ in range(40):
            f = self.tick(game)
        self.assertFalse(f.frozen)
        for _ in range(20):
            f = self.tick(game)
        self.assertTrue(f.frozen)
        self.memory.put(game, speed=100.001, status=0)
        f = self.tick(game)
        self.assertEqual((f.frozen, f.live, f.halted), (False, False, True))
        self.telemetry = Telemetry([EVO], self.memory)      # EVO tells about a pause
        for _ in range(100):
            f = self.tick(EVO)
        self.assertFalse(f.frozen)


class GamesFileTest(unittest.TestCase):
    """Uses a temporary folder in place of the real one."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("GAMES_FILE",):
            patch = mock.patch.object(app, name, Path(folder.name) / name)
            patch.start()
            self.addCleanup(patch.stop)

    def games(self, content):
        text = content if isinstance(content, str) else json.dumps(content)
        app.GAMES_FILE.write_text(text, encoding="utf-8")
        return app.load_games()

    def test_no_games_file(self):
        self.assertEqual(app.load_games(), (GAMES, ""))

    def test_example_is_valid(self):
        example = (Path(__file__).parents[1] / "games.example.json").read_text(encoding="utf-8")
        games, problem = self.games(example)
        self.assertEqual(problem, "")
        self.assertEqual(games[-2:], GAMES)
        self.assertEqual(len(games), 3)
        self.assertFalse(games[0]["tested"])

    def test_wrong_games_are_refused(self):
        def field(**fields):
            return lambda g: g["fields"].update(fields)

        def without(name):
            return lambda g: g["fields"].pop(name)
        changes = [
            field(speed=["physics", 30, "f"]), field(speed=["physics", -4, "f"]),
            field(speed=["physics", 65536, "f"]), field(speed=["physics", 28.0, "f"]),
            field(speed=["physics", True, "f"]), field(speed=["physics", 28, "d"]),
            field(speed=["other", 28, "f"]), field(speed=["physics", 28]), field(speed=28),
            field(speed=[["physics"], 28, "f"]), field(rpm=["physics", 20, "i"]),
            *(without(name) for name in app.REQUIRED_FIELDS),
            lambda g: g.update(graphics=None), lambda g: g.update(physics="C:\\x"),
            lambda g: g.update(exe="acs.exe"), lambda g: g.update(exe=[]),
            lambda g: g.update(exe=["a\\acs.exe"]), lambda g: g.update(name=""),
            lambda g: g.update(live="2"), lambda g: g.update(clutch_up=2),
            lambda g: g.update(paused="3"), lambda g: g.update(paused=2),
            lambda g: g.update(tested=1), lambda g: g.update(dll="x"),
        ]
        for number, change in enumerate(changes):
            game = copy.deepcopy(AC)
            change(game)
            games, problem = self.games([game])
            self.assertEqual(games, GAMES, number)
            self.assertIn("game 1: ", problem, number)
        self.assertEqual(self.games([copy.deepcopy(AC)])[1], "")

    def test_wrong_games_file(self):
        for content in ("", "{", "{}", "5", "[1]", "[" * 100000, [copy.deepcopy(AC)] * 51):
            games, problem = self.games(content)
            self.assertEqual(games, GAMES)
            self.assertIn("games.json is not used", problem)
        app.GAMES_FILE.write_bytes(b"\xff\xfe\x00")
        self.assertIn("not used", app.load_games()[1])


if __name__ == "__main__":
    unittest.main()
