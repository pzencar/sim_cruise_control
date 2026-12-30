"""Short tones, so that the driver does not have to look at the display."""
import threading

ON = ((700, 80), (1050, 120))       # (Hz, milliseconds)
OFF = ((1050, 80), (600, 160))
AWAY = ((520, 50),)         # the clutch or the driver's pedal took over
BACK = ((780, 50),)         # cruise control continues


class StateSounds:
    """Decides which tone belongs to a change of the cruise state."""

    SETTLE_S = 0.15     # a shorter change makes no sound

    def __init__(self):
        self.active = False
        self.away = self.told = False
        self.since = 0.0

    def update(self, active, away, now):
        """`away` = paused, or the driver's pedal is in charge. Return tones or None."""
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
    """Plays tones without blocking. A new sound replaces the one before it."""

    def __init__(self, enabled, beep=None):
        super().__init__(daemon=True)
        if beep is None:
            from winsound import Beep as beep
        self.enabled, self.beep = enabled, beep
        self.tones = None
        self.wake = threading.Event()

    def play(self, tones):
        if self.enabled():
            self.tones = tones
            self.wake.set()

    def run(self):
        while True:
            self.wake.wait()
            self.wake.clear()
            for hz, ms in self.tones:
                if self.wake.is_set() or not self.enabled():
                    break
                try:
                    self.beep(hz, ms)
                except RuntimeError:        # no sound device
                    break
