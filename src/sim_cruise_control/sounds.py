"""Short tones, so that the driver does not have to look at the display."""
import threading
import time
from collections import namedtuple

Sound = namedtuple("Sound", "name tones")       # tones = (Hz, milliseconds), ...

ON = Sound("on", ((700, 80), (1050, 120)))
OFF = Sound("off", ((1050, 80), (600, 160)))
AWAY = Sound("pause", ((520, 50),))         # the clutch or the driver's pedal took over
BACK = Sound("continue", ((780, 50),))      # cruise control continues
FASTER = Sound("faster", ((900, 40),))
SLOWER = Sound("slower", ((700, 40),))
TEST = Sound("test", ((700, 80), (1050, 120)))


class StateSounds:
    """Decides which sound belongs to a change of the cruise state."""

    SETTLE_S = 0.15     # a shorter change makes no sound

    def __init__(self):
        self.active = False
        self.away = self.told = False
        self.since = 0.0

    def update(self, active, away, now):
        """`away` = paused, or the driver's pedal is in charge. Return a sound or None."""
        if active != self.active:
            self.active = active
            self.away, self.told, self.since = away, away, now
            self.silent_start = away
            return ON if active else OFF
        if not active:
            return None
        if away != self.away:
            self.away, self.since = away, now
        if self.away == self.told or now - self.since < self.SETTLE_S:
            return None
        self.told = self.away
        if self.away:
            return AWAY
        # Switched on with the foot on the pedal: that was not announced, so its end is not too.
        silent, self.silent_start = self.silent_start, False
        return None if silent else BACK


class Player(threading.Thread):
    """The only place that makes a sound. A new sound replaces the one before it.

    It reads the setting again right before every tone.
    """

    def __init__(self, enabled, beep=None):
        super().__init__(daemon=True)
        if beep is None:
            from winsound import Beep as beep
        self.enabled, self.beep = enabled, beep
        self.waiting = None
        self.wake = threading.Event()
        self.played = self.muted = "none"       # the last ones, for the window

    def play(self, sound, reason=""):
        self.waiting = sound, reason
        self.wake.set()

    def silence(self):
        """Forget what is waiting. A tone that already plays ends within 0.16 seconds."""
        self.waiting = None
        self.wake.set()

    def run(self):
        while True:
            self.wake.wait()
            self.wake.clear()
            job = self.waiting
            if not job:
                continue
            (name, tones), reason = job
            note = f"{name}, {time.strftime('%H:%M:%S')}" + (f", {reason}" if reason else "")
            if not self.enabled():
                self.muted = note
                continue
            for hz, ms in tones:
                if self.wake.is_set() or not self.enabled():
                    break
                self.played = note
                try:
                    self.beep(hz, ms)
                except RuntimeError:        # no sound device
                    break
