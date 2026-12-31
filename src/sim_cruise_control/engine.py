"""The control loop, in its own thread."""
import atexit
import csv
import ctypes as C
import queue
import threading
import time

from .config import KEYS, LOG_FILE, PEDALS
from .control import Cruise
from .devices import Buttons, GameWindow, PulsedKey, Sticks, VJoyThrottle
from .games import Telemetry, in_focus
from .sounds import FASTER, SLOWER, Player, StateSounds


def keep_timer_accurate():
    """Windows 11 slows down apps whose window is hidden, for example behind the game."""
    class State(C.Structure):
        _fields_ = [("version", C.c_uint32), ("control", C.c_uint32), ("state", C.c_uint32)]
    k = C.WinDLL("kernel32")
    k.GetCurrentProcess.restype = C.c_void_p
    k.SetProcessInformation.argtypes = [C.c_void_p, C.c_int, C.c_void_p, C.c_uint32]
    for control in (0x1, 0x4):      # execution speed, timer resolution
        state = State(1, control, 0)
        k.SetProcessInformation(k.GetCurrentProcess(), 4, C.byref(state), C.sizeof(state))
    C.WinDLL("winmm").timeBeginPeriod(1)


class Engine(threading.Thread):
    """Owns the devices and the throttle. The window talks to it with `ask`."""

    FADE_S = 1.0        # until the game's brake value has no part of our own braking

    running = None      # two engines would press the same key and make their own sounds

    def __init__(self, cfg, games):
        super().__init__(daemon=True)
        self.cfg, self.games = cfg, games
        self.requests = queue.Queue()
        self.results = queue.Queue()        # (kind, value) for the window
        self.stopping = threading.Event()
        self.view = {"speed": None, "active": False, "target": 0, "driver": False,
                     "throttle": 0.0, "message": "", "pedal": None, "devices": 0,
                     "game": None, "seen": False, "paused": False, "last_target": 0,
                     "front": False, "levels": {}, "braking": False,
                     "brake_problem": ""}
        self.error = ""
        self.learning = self.log_file = None
        self.out = self.brake_out = None    # for the throttle and the brake
        self.player = Player(lambda: cfg["sounds"])

    def ask(self, kind, value=None):
        self.requests.put((kind, value))

    def start(self):
        if Engine.running and Engine.running.is_alive():
            raise RuntimeError("cruise control already runs in this app")
        Engine.running = self
        super().start()
        atexit.register(self.stop)      # releases the throttle, also after an error

    def stop(self):
        self.stopping.set()
        self.join(2)

    def run(self):
        self.player.start()
        try:
            self._loop()
        except Exception as problem:
            self.error = f"Stopped: {problem}. Restart the app."
            self.view = {**self.view, "speed": None, "active": False}
        finally:
            self._close_output()
            if self.log_file:
                self.log_file.close()

    def _close_output(self):
        for out in (self.out, self.brake_out):
            if out:
                try:
                    out.close()
                except OSError:
                    pass
        self.out = self.brake_out = None

    def _open_output(self):
        self._close_output()
        self.error = ""
        cfg = self.cfg
        try:
            self.out = (VJoyThrottle(cfg, self.sticks) if cfg["output"] == "vjoy" else
                        PulsedKey(cfg["throttle_scancode"], cfg["pulse_period_s"]))
            self.brake_out = PulsedKey(cfg["brake_scancode"], cfg["brake_pulse_s"])
        except (RuntimeError, OSError) as problem:
            self.error = str(problem)

    def _rescan(self):
        self.sticks = Sticks()
        self.buttons = Buttons(self.cfg, self.sticks)
        self._open_output()

    def _loop(self):
        cfg = self.cfg
        self._rescan()
        telemetry, window, cruise = Telemetry(self.games), GameWindow(), Cruise(cfg)
        last = time.perf_counter()
        next_log = push_from = push_until = 0.0
        push = None
        braked = -1e9       # when it last used the brake
        sounds = StateSounds()
        reader = game_window = None     # what cruise control drives with
        while not self.stopping.is_set():
            time.sleep(0.005)
            now = time.perf_counter()
            dt, last = min(now - last, 0.1), now
            while not self.requests.empty():
                kind, value = self.requests.get()
                if kind == "pulse":
                    self._open_output()
                    continue
                cruise.cancel("settings changed")
                if kind == "rescan":
                    self._rescan()
                elif kind == "output":
                    self._open_output()
                elif kind == "push":        # for binding a key in the game
                    push, push_from, push_until = value, now + 5, now + 6.5
                elif kind == "learn":
                    self._start_learning(value, now)

            self.sticks.poll()
            levels = {name: self.sticks.pedal(cfg[name]) for name in PEDALS}
            # Not connected = not pressed. The throttle pedal never comes from the game.
            pedal = (levels["pedal"] or 0.0) if cfg["pedal"] else None
            focus = window.current()
            frame = telemetry.read(focus)
            if telemetry.game and telemetry.reader is not reader:
                cruise.cancel("another game")
                reader = telemetry.reader
            game = reader.game if cruise.active else telemetry.game
            in_front = bool(game and in_focus(game, focus))
            presses = self.buttons.pressed(now)
            if self.learning:
                self._learn(now)
                presses = []
            brake_problem = self._brake_problem(levels)
            can_brake = cfg["braking"] and None not in levels.values()
            if frame:
                frame.pedal, game_brake = pedal, frame.brake
                if cfg["braking"] and levels["brake_pedal"] is not None:
                    frame.brake = levels["brake_pedal"]     # the game's value has our key in it
                elif now - braked < self.FADE_S:
                    frame.brake = 0.0
            if cruise.active:
                cruise.wait(self._problem(cruise, frame, reader, in_front,
                                          window.exists(game_window)), dt)
            if in_front and not cruise.waiting:
                self._handle(cruise, frame, presses)
            else:
                self.buttons.stop_repeat()
            drive = cruise.active and not cruise.waiting
            if drive:
                game_window = window.handle
            throttle = cruise.step(frame, dt, can_brake) if drive else 0.0
            brake = cruise.brake if drive else 0.0
            if brake > 0:
                braked = now
            wanted = [(self.out, throttle), (self.brake_out, brake)]
            if push_from <= now < push_until:
                cruise.cancel("settings changed")
                wanted = [(self.out, float(push == "throttle_key")),
                          (self.brake_out, float(push == "brake_key"))]
            if self.out:
                self._send(wanted, dt)
            else:
                cruise.cancel("no throttle output")

            paused = cruise.active and (cruise.paused > 0 or bool(cruise.waiting))
            sound = sounds.update(cruise.active, paused or cruise.driver, now)
            if sound:
                self.player.play(sound, cruise.message)
            self.view = {"speed": frame.speed if frame else None, "active": cruise.active,
                         "target": cruise.target, "driver": cruise.driver,
                         "throttle": throttle, "message": cruise.message,
                         "pedal": pedal, "devices": len(self.sticks.ids),
                         "game": game, "seen": bool(game and reader.seen),
                         "paused": paused, "levels": levels,
                         "braking": brake > 0, "brake_problem": brake_problem,
                         "last_target": cruise.last_target,
                         "front": any(in_focus(g, focus) for g in self.games)}
            if drive and cruise.active and cfg["write_log"] and now >= next_log:
                next_log = now + 0.1
                self._log(now, frame, cruise, throttle, game_brake)

    @staticmethod
    def _send(wanted, dt):
        failed = None
        for out, level in wanted:
            try:
                out.set(level, dt)
            except OSError as problem:      # on the lock screen, for example
                if level > 0:
                    failed = problem        # otherwise it tries again to release the key
        if failed:
            raise failed

    def _brake_problem(self, levels):
        """A pedal that was set is not connected, so it does not brake.

        It also does not brake when a pedal is not set yet. The window has a hint for that.
        Without your brake pedal, it could not tell your braking from its own. Without your
        throttle pedal, it could brake while you overtake.
        """
        for name, level in levels.items():
            if self.cfg["braking"] and self.cfg[name] and level is None:
                return f"\"{PEDALS[name]}\" is not connected, so the brakes are not used."
        return ""

    def _problem(self, cruise, frame, reader, in_front, window_exists):
        """Turn off when the drive has ended. Return why it must wait, or ""."""
        now = reader.last       # also known when the game does not send fresh data
        if not reader.maps or not window_exists:
            cruise.cancel("game closed")
        elif now and not now.live and not now.halted:
            cruise.cancel("game not live")
        elif not in_front:
            return "another window is in front"
        elif now and (now.halted or
                      now.frozen and now.speed >= self.cfg["min_speed_kmh"] - 8):
            return "game paused"
        elif not frame:
            return "no game data"
        return ""

    def _handle(self, cruise, frame, presses):
        for name in presses:
            if name == "toggle" and cruise.active:
                cruise.cancel("button")
            elif not frame:
                pass
            elif name == "toggle":
                cruise.engage(frame)
            elif name == "resume" and not cruise.active and cruise.last_target:
                cruise.engage(frame, cruise.last_target)
            elif name in ("faster", "slower") and cruise.active:
                cruise.change(1 if name == "faster" else -1)
                self.player.play(FASTER if name == "faster" else SLOWER, "button")

    def _log(self, now, frame, cruise, throttle, game_brake):
        if not self.log_file:
            self.log_file = LOG_FILE.open("w", newline="", encoding="utf-8")
            self.log = csv.writer(self.log_file)
            self.log.writerow(["time", "speed", "target", "reference", "throttle",
                               "game_gas", "pedal", "driver", "gear", "brake", "game_brake"])
        self.log.writerow([f"{now:.2f}", f"{frame.speed:.1f}", cruise.target,
                           f"{cruise.reference:.1f}", f"{throttle:.3f}", f"{frame.gas:.3f}",
                           "" if frame.pedal is None else f"{frame.pedal:.3f}",
                           int(cruise.driver), frame.gear - 1, f"{cruise.brake:.3f}",
                           f"{game_brake:.3f}"])

    # Learning: a pedal, a key of the game, or the name of a button.

    def _axes(self):
        return {(d, a): self.sticks.axis(d, a) for d in self.sticks.ids
                for a in self.sticks.AXES if self.sticks.axis(d, a) is not None}

    def _start_learning(self, what, now):
        if what is None:
            self.learning = None
            return
        self.sticks.poll()
        self.learning = {"what": what, "end": now + (5 if what in PEDALS else 15),
                         "held": self.buttons.all_down(what not in KEYS),
                         "start": self._axes(), "far": {}}

    def _learn(self, now):
        job = self.learning
        what = job["what"]
        if what in PEDALS:
            for key, value in self._axes().items():
                start = job["start"].get(key, value)
                if abs(value - start) > abs(job["far"].get(key, start) - start):
                    job["far"][key] = value
            if now < job["end"]:
                return
            moves = {k: abs(v - job["start"][k]) for k, v in job["far"].items()}
            result = None
            if moves and max(moves.values()) > 10000:
                device, axis = best = max(moves, key=moves.get)
                result = {"device": device, "axis": axis, "released": job["start"][best],
                          "pressed": job["far"][best]}
            self._learned(what, result)
            return
        held = self.buttons.all_down(what not in KEYS)
        new = held - job["held"]
        job["held"] = held
        if new:
            source, index = sorted(new)[0]
            if what in KEYS:
                self._learned(what, self.buttons.scancode(index))
            else:
                self._learned(what, {"key": index} if source == "key"
                              else {"device": source, "button": index})
        elif now > job["end"]:
            self._learned(what, None)

    def _learned(self, what, result):
        self.learning = None
        self.results.put((what, result))
