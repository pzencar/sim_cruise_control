"""Game profiles, games.json, and reading the game's shared memory."""
import ctypes as C
import json
import math
import re
import struct
import time

from .config import GAMES_FILE, is_number, is_whole
from .control import Frame

# How to read each game. A field is: which map, byte offset, "i" (int32) or "f" (float32).
# Speed is in km/h. Gear is 0 = reverse, 1 = neutral, 2 = first. Pedals are 0 to 1.
# "clutch_up" is the clutch value with the pedal up. None = unknown, so it is learned.
# "live" and "paused" are values of the status. Any other value means that the drive has ended.
# Without "paused", every value that is not "live" counts as a pause.
# "title" is used only when Windows hides the name of the game's .exe.
GAMES = [
    {"name": "Assetto Corsa EVO", "exe": ["assettocorsaevo.exe"], "title": "assetto corsa evo",
     "physics": r"Local\acevo_pmf_physics", "graphics": r"Local\acevo_pmf_graphics",
     "fields": {"packet_id": ["physics", 0, "i"], "gas": ["physics", 4, "f"],
                "brake": ["physics", 8, "f"], "gear": ["physics", 16, "i"],
                "speed": ["physics", 28, "f"], "clutch": ["physics", 364, "f"],
                "status": ["graphics", 4, "i"], "handbrake": ["graphics", 84, "f"]},
     "live": 2, "paused": 3, "clutch_up": 1.0, "tested": True},
    {"name": "Assetto Corsa", "exe": ["acs.exe"],
     "physics": r"Local\acpmf_physics", "graphics": r"Local\acpmf_graphics",
     "fields": {"packet_id": ["physics", 0, "i"], "gas": ["physics", 4, "f"],
                "brake": ["physics", 8, "f"], "gear": ["physics", 16, "i"],
                "speed": ["physics", 28, "f"], "clutch": ["physics", 364, "f"],
                "status": ["graphics", 4, "i"]},
     "live": 2, "paused": 3, "clutch_up": None, "tested": False},
]
FIELDS = ("packet_id", "speed", "gear", "brake", "gas", "clutch", "handbrake", "status")
REQUIRED_FIELDS = FIELDS[:4]


def check_game(raw):
    """Return a clean copy of a profile from games.json, or raise ValueError."""
    def need(ok, text):
        if not ok:
            raise ValueError(text)

    def is_map(value):
        return isinstance(value, str) and re.fullmatch(r"(Local\\)?[\w .$-]{1,100}", value)

    need(isinstance(raw, dict), "a game must be written in { }")
    known = ("name", "exe", "physics", "graphics", "fields", "live", "paused",
             "clutch_up", "tested")
    for key in raw:
        need(key in known, f"unknown entry \"{key[:40]}\"")
    name, exe, fields = raw.get("name"), raw.get("exe"), raw.get("fields")
    need(isinstance(name, str) and name.isprintable() and 0 < len(name.strip()) <= 60,
         "\"name\" must be a text of 1 to 60 characters")
    need(isinstance(exe, list) and 0 < len(exe) <= 10 and all(
        isinstance(e, str) and re.fullmatch(r"[^\\/:*?\"<>|]{1,100}\.exe", e.lower())
        for e in exe), "\"exe\" must be a list of file names such as [\"game.exe\"]")
    need(is_map(raw.get("physics")), "\"physics\" must be the name of a shared memory map")
    need(raw.get("graphics") is None or is_map(raw["graphics"]),
         "\"graphics\" must be the name of a shared memory map, or null")
    need(isinstance(fields, dict), "\"fields\" must be written in { }")
    for field in REQUIRED_FIELDS:
        need(field in fields, f"the field \"{field}\" is missing")
    for field, place in fields.items():
        need(field in FIELDS, f"unknown field \"{field[:40]}\"")
        need(isinstance(place, list) and len(place) == 3,
             f"field \"{field}\" must look like [\"physics\", 28, \"f\"]")
        need(place[0] in ("physics", "graphics") and raw.get(place[0]),
             f"field \"{field}\": the map must be \"physics\" or \"graphics\", and have a name")
        need(is_whole(place[1], 0, 65535) and place[1] % 4 == 0,
             f"field \"{field}\": the offset must be 0 to 65535 and a multiple of 4")
        need(place[2] in ("i", "f"), f"field \"{field}\": the type must be \"i\" or \"f\"")
    need("status" not in fields or is_whole(raw.get("live"), -2**31, 2**31 - 1),
         "\"live\" must be a whole number when there is a \"status\" field")
    need(raw.get("paused") is None or is_whole(raw["paused"], -2**31, 2**31 - 1),
         "\"paused\" must be a whole number, or null")
    need(raw.get("paused") is None or raw["paused"] != raw.get("live"),
         "\"paused\" and \"live\" must be different")
    up = raw.get("clutch_up")
    need(up is None or is_number(up) and 0 <= up <= 1, "\"clutch_up\" must be 0 to 1, or null")
    need(isinstance(raw.get("tested", False), bool), "\"tested\" must be true or false")
    return {"name": name.strip(), "exe": [e.lower() for e in exe], "physics": raw["physics"],
            "graphics": raw.get("graphics"), "fields": fields, "live": raw.get("live"),
            "paused": raw.get("paused"), "clutch_up": up, "tested": raw.get("tested", False)}


def load_games():
    """Return (profiles, problem). Profiles from games.json come first, so they win."""
    try:
        text = GAMES_FILE.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return GAMES, ""
    except (OSError, ValueError) as problem:
        return GAMES, f"games.json is not used: {problem}"
    where = ""
    try:
        raw = json.loads(text)
        if not isinstance(raw, list) or len(raw) > 50:
            raise ValueError("it must be a list [ ] of at most 50 games")
        extra = []
        for number, game in enumerate(raw, 1):
            where = f"game {number}: "
            extra.append(check_game(game))
    except (ValueError, RecursionError) as problem:
        return GAMES, f"games.json is not used: {where}{problem}"
    return extra + GAMES, ""


def in_focus(game, focus):
    """Is this game in front? `focus` is (exe name or None, window title)."""
    exe, title = focus
    if exe is None:
        return bool(game.get("title")) and game["title"] in title.lower()
    return exe in game["exe"]


class SharedMemory:
    """Opens shared memory of a game, read only."""

    READ = 4

    def __init__(self):
        k = self.k = C.WinDLL("kernel32", use_last_error=True)
        k.OpenFileMappingW.argtypes = [C.c_uint32, C.c_int, C.c_wchar_p]
        k.OpenFileMappingW.restype = C.c_void_p
        k.MapViewOfFile.argtypes = [C.c_void_p, C.c_uint32, C.c_uint32, C.c_uint32, C.c_size_t]
        k.MapViewOfFile.restype = C.c_void_p
        k.UnmapViewOfFile.argtypes = [C.c_void_p]
        k.CloseHandle.argtypes = [C.c_void_p]

    def open(self, name, size):
        """Return a map, or None. Windows refuses a size larger than the real map."""
        handle = self.k.OpenFileMappingW(self.READ, 0, name)
        if not handle:
            return None
        view = self.k.MapViewOfFile(handle, self.READ, 0, 0, size)
        if not view:
            self.k.CloseHandle(handle)
            return None
        return handle, view, size

    def read(self, opened):
        return C.string_at(opened[1], opened[2])

    def close(self, opened):
        self.k.UnmapViewOfFile(opened[1])
        self.k.CloseHandle(opened[0])


class GameReader:
    """Reads one game."""

    STALE_S = 0.3
    FROZEN_S = 0.5

    def __init__(self, game, memory):
        self.game, self.memory = game, memory
        self.sizes = {}
        for where, offset, _type in game["fields"].values():
            self.sizes[where] = max(self.sizes.get(where, 0), offset + 4)
        self.maps = {}
        self.next_try = 0.0
        self.seen = False       # the game's own window was in front at least once
        self.last = None        # what the memory says now, also when the game stopped writing

    def _open(self, now):
        self.next_try = now + 1
        for where, size in self.sizes.items():
            opened = self.memory.open(self.game[where], size)
            if not opened:
                self.close()
                return False
            self.maps[where] = opened
        self.last_id, self.changed, self.moving = None, now, False
        self.speed, self.speed_changed = None, now
        return True

    def close(self):
        for opened in self.maps.values():
            self.memory.close(opened)
        self.maps = {}
        self.seen = False
        self.last = None

    def read(self, now):
        """Return a Frame, or None when the game sends no fresh data."""
        if not self.maps and (now < self.next_try or not self._open(now)):
            return None
        data = {where: self.memory.read(opened) for where, opened in self.maps.items()}
        v = {name: struct.unpack_from("<" + kind, data[where], offset)[0]
             for name, (where, offset, kind) in self.game["fields"].items()}
        self.last = self._frame(v)
        if self.last_id is None:
            self.last_id = v["packet_id"]
            return None
        if v["packet_id"] != self.last_id:
            self.last_id, self.changed, self.moving = v["packet_id"], now, True
        elif not self.moving or now - self.changed > self.STALE_S:
            if now - self.changed > 5:
                self.close()        # the game may have restarted, or ended
                self._open(now)
            return None
        if self.last:
            self._check_frozen(self.last, now)
        return self.last

    def _check_frozen(self, frame, now):
        """For games that do not tell about a pause: a real speed always changes a little."""
        if frame.speed != self.speed:
            self.speed, self.speed_changed = frame.speed, now
        frame.frozen = (self.game.get("paused") is None and self.game["fields"]["speed"][2] == "f"
                        and now - self.speed_changed > self.FROZEN_S)

    def _frame(self, v):
        """Return a Frame, or None for values that make no sense."""
        if not all(math.isfinite(x) for x in v.values()) or not 0 <= v["speed"] < 600:
            return None
        return Frame(v["speed"], v.get("gas", 0.0), v["brake"], v.get("clutch", 1.0),
                     v.get("handbrake", 0.0), int(v["gear"]),
                     "status" not in v or v["status"] == self.game["live"],
                     clutch_up=self.game["clutch_up"] if "clutch" in v else 1.0,
                     halted="status" in v and v["status"] != self.game["live"]
                     and self.game.get("paused") in (None, v["status"]))


class Telemetry:
    """Finds the running game and reads it."""

    def __init__(self, games=GAMES, memory=None):
        memory = memory or SharedMemory()
        self.readers = [GameReader(game, memory) for game in games]
        self.reader = None      # the one in use

    @property
    def game(self):
        return self.reader and self.reader.game

    def read(self, focus=(None, ""), now=None):
        now = time.perf_counter() if now is None else now
        fresh = []
        for reader in self.readers:
            frame = reader.read(now)
            if frame:
                fresh.append((reader, frame))
        if not fresh:
            self.reader = None
            return None
        # Prefer the game in front, then the one already in use.
        self.reader, frame = max(fresh, key=lambda x: (in_focus(x[0].game, focus),
                                                       x[0] is self.reader))
        if in_focus(self.reader.game, focus):
            self.reader.seen = True
        return frame
