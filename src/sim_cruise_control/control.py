"""Control logic for the throttle and the brake. No Windows calls here, so it can be simulated."""
import math
from collections import deque


class Frame:
    """The telemetry values that the controller needs."""

    def __init__(self, speed=0.0, gas=0.0, brake=0.0, clutch=1.0, handbrake=0.0,
                 gear=2, live=True, pedal=None, clutch_up=1.0, halted=False):
        self.speed, self.gas, self.brake = speed, gas, brake
        self.clutch, self.handbrake = clutch, handbrake
        self.gear, self.live = gear, live   # gear: 0 = R, 1 = N, 2 = first
        self.pedal = pedal                  # the driver's own throttle, None = unknown
        self.clutch_up = clutch_up          # clutch value with the pedal up, None = unknown
        self.halted = halted                # not live, but it can continue: the game is paused
        self.frozen = False                 # the speed is exactly the same for some time


class Cruise:
    """Decides the throttle and the brake.

    `step` returns the throttle. The brake is in `brake`, and is used only when the option is on.
    """

    PEDAL_UP = 0.03
    PEDAL_CANCEL = 0.08
    READY_S = 0.35      # after waiting, everything must be fine for this long
    GAP_S = 0.15        # between the throttle and the brake
    BRAKE_KI = 0.02     # brake per km/h that it is too fast, per second
    CRASH_KMH = 13      # lost within 0.35 s

    def __init__(self, cfg):
        self.cfg = cfg
        self.active = False
        self.target = 0.0       # speed the driver asked for
        self.last_target = 0.0
        self.clutch_up = 1.0
        self.message = ""
        self.waiting = ""       # why it may not drive now, for example during a pause
        self.steady = 0.0
        self.brake = 0.0        # 0 to 1
        self.since_throttle = self.since_brake = 1e9     # seconds
        self._reset(0.0, 0.0)

    def _reset(self, speed, throttle):
        self.reference = speed  # target after smoothing
        self.integral = throttle
        self.paused = 0.0
        self.behind = 0.0
        self.history = deque()
        self.driver = False         # the driver's own pedal is in charge
        self.pedal_was_up = False
        self.braking = False        # it uses the brake, perhaps with short breaks
        self.coasting = False       # after the brake: no throttle before the car is too slow
        self.brake_integral = 0.0

    def _clutch_pressed(self, f):
        return abs(f.clutch - self.clutch_up) > 1 - self.cfg["clutch_released"]

    def engage(self, frame, target=None):
        c = self.cfg
        # In a game with an unknown clutch direction, the value at the start is "pedal up".
        self.clutch_up = frame.clutch if frame.clutch_up is None else frame.clutch_up
        if not frame.live:
            self.message = "Game is not live"
        elif frame.speed < c["min_speed_kmh"]:
            self.message = f"Too slow, needs {c['min_speed_kmh']:g} km/h"
        elif frame.gear < 2 or self._clutch_pressed(frame):
            self.message = "Select a forward gear first"
        elif frame.brake > c["brake_cancel"] or frame.handbrake > c["handbrake_cancel"]:
            self.message = "Release the brake first"
        else:
            self.target = self._limit(round(frame.speed) if target is None else target)
            self.last_target = self.target
            self._reset(frame.speed, min(frame.gas, c["max_throttle"]))
            # The foot is usually still on the throttle here, so start with the pedal.
            self.driver = (frame.pedal or 0.0) > self.PEDAL_UP
            self.active, self.waiting = True, ""
            self.message = f"ON {self.target:.0f} km/h"
        return self.active

    def cancel(self, reason):
        if self.active:
            self.active, self.waiting = False, ""
            self._release_brake()
            self.message = f"OFF ({reason})"

    def change(self, direction):
        """Move the target to the next multiple of the step."""
        if not self.active:
            return
        step = self.cfg["step_kmh"]
        if direction > 0:
            value = (math.floor(self.target / step) + 1) * step
        else:
            value = (math.ceil(self.target / step) - 1) * step
        self.target = self.last_target = self._limit(value)
        self.message = f"Target {self.target:.0f} km/h"

    def _limit(self, speed):
        return float(max(self.cfg["min_speed_kmh"], min(self.cfg["max_speed_kmh"], speed)))

    def _crashed(self, speed, dt):
        """More than about 1.1 g of slowing down without the brake pedal."""
        self.history.append((dt, speed))
        while len(self.history) > 1 and sum(d for d, _ in self.history) > 0.35:
            self.history.popleft()
        limit = self.CRASH_KMH
        if self.since_brake < 1:        # a strong car loses 31 km/h with the full brake
            limit += 31 * self.cfg["max_brake"]
        return self.history[0][1] - speed > limit

    def _pedal_cancels(self, f):
        if self.cfg["pedal_action"] != "cancel" or f.pedal is None:
            return False
        if f.pedal < self.PEDAL_UP:
            self.pedal_was_up = True    # a new press counts only after a release
        return self.pedal_was_up and f.pedal > self.PEDAL_CANCEL

    def _driver_in_charge(self, f, wanted):
        """The larger throttle wins, like in a real car.

        While the driver's pedal is in charge, the key is released, so the game
        sees only the pedal.
        """
        if f.pedal is None or f.pedal < self.PEDAL_UP:
            self.driver = False
        elif self.driver:
            self.driver = f.pedal > wanted - 0.05
        else:
            self.driver = f.pedal > max(wanted, self.PEDAL_UP)
        return self.driver

    def wait(self, problem, dt):
        """Wait while there is a `problem`, then continue. Call it before every step.

        While `waiting` is set, no throttle may be sent, and everything that the driver does
        is ignored. The first step after it checks all of that again.
        """
        if problem:
            self._release_brake()
            self.waiting, self.steady = problem, 0.0
            self.message = f"Waiting ({problem})"
        elif self.waiting:
            self.steady += dt
            if self.steady >= self.READY_S:
                self.waiting = ""
                self.message = f"ON {self.target:.0f} km/h"
                # The gap must not look like a crash or like a car that is too slow.
                self.reference = None
                self.paused = self.behind = 0.0
                self.history.clear()

    def _release_brake(self):
        self.brake = self.brake_integral = 0.0
        self.braking = self.coasting = False

    def _slow_down(self, f, dt):
        """Set the brake. Return True while the throttle must stay released.

        The car first slows down by itself. The brake starts at the margin above the smoothed
        target. It aims at a third of the margin, so that it can hold the speed downhill.
        The throttle comes back only below the target, so they do not follow each other quickly.
        """
        c = self.cfg
        margin = c["brake_margin_kmh"]
        above = f.speed - self.reference
        foot = f.pedal is None or f.pedal > self.PEDAL_UP      # never against the driver
        if foot or f.speed <= c["min_speed_kmh"] or above < -0.5:
            self._release_brake()
            return False
        if self.braking and above < margin * 0.1:
            self._release_brake()
            self.coasting = True
        if not self.braking and above <= margin:
            return self.coasting
        self.braking = True
        if self.since_throttle < self.GAP_S:
            return True
        error = above - margin / 3
        most = c["max_brake"]
        self.brake_integral += self.BRAKE_KI * error * dt
        self.brake_integral = max(0.0, min(most, self.brake_integral))
        self.brake = max(0.0, min(most, c["brake_kp"] * error + self.brake_integral))
        return True

    def step(self, f, dt, can_brake=False):
        """Return the throttle, 0 to 1. `brake` is set only with `can_brake`."""
        if not self.active:
            return 0.0
        throttle = self._throttle(f, dt, can_brake)
        self.since_brake = 0.0 if self.brake > 0 else self.since_brake + dt
        if self.since_brake < self.GAP_S:
            throttle = 0.0
        self.since_throttle = 0.0 if self.driver or throttle > 0 else self.since_throttle + dt
        return throttle

    def _throttle(self, f, dt, can_brake):
        c = self.cfg
        self.brake = 0.0
        if not can_brake:
            self._release_brake()
        if not f.live:
            self.cancel("game not live")
        elif f.brake > c["brake_cancel"]:
            self.cancel("brake")
        elif f.handbrake > c["handbrake_cancel"]:
            self.cancel("handbrake")
        elif f.gear == 0:
            self.cancel("reverse")
        elif f.speed < c["min_speed_kmh"] - 8:
            self.cancel("too slow")
        elif self._crashed(f.speed, dt):
            self.cancel("sudden stop")
        elif c["clutch_action"] == "cancel" and self._clutch_pressed(f):
            self.cancel("clutch")
        elif self._pedal_cancels(f):
            self.cancel("throttle pedal")
        if not self.active:
            return 0.0

        if self.reference is None:      # it continues from the speed of now
            self.reference = f.speed
        if self._clutch_pressed(f) or f.gear == 1:   # changing gear
            self._release_brake()
            self.paused += dt
            self.reference = f.speed
            if self.paused > c["pause_limit_s"]:
                self.cancel("clutch or neutral for too long")
            return 0.0
        self.paused = 0.0

        # Move the smoothed target towards the real one.
        if self.reference < self.target:
            self.reference = min(self.target, self.reference + c["accel_kmh_s"] * dt)
        elif can_brake:
            # Not above the speed of the car, because it may slow down by itself.
            self.reference = max(self.target, min(f.speed, self.reference
                                                  - c["decel_kmh_s"] * dt))
        else:
            self.reference = max(self.target, self.reference - c["accel_kmh_s"] * dt)

        error = self.reference - f.speed
        if self._driver_in_charge(f, c["kp"] * error + self.integral):
            self.reference = min(self.target, max(self.reference, f.speed))
            if can_brake:       # later, it slows down from the speed of the overtake
                self.reference = max(self.reference, f.speed)
            self._release_brake()
            self.behind = 0.0
            return 0.0
        self.behind = self.behind + dt if error > 20 else 0.0
        if self.behind > 3:
            self.cancel("cannot reach the speed, try a lower gear")
            return 0.0

        wanted = c["kp"] * error + self.integral
        # Do not wind up at the limits, or while the driver overtakes on their own pedal.
        at_limit = (wanted >= c["max_throttle"] and error > 0) or (wanted <= 0 and error < 0)
        if not at_limit and error > -8:
            self.integral += c["ki"] * error * dt
            self.integral = max(0.0, min(c["max_throttle"], self.integral))
        if can_brake and self._slow_down(f, dt):
            return 0.0
        return max(0.0, min(c["max_throttle"], c["kp"] * error + self.integral))


class Pulser:
    """Turns a throttle of 0 to 1 into key down / key up."""

    def __init__(self, period, shortest=0.015):
        self.period, self.shortest = period, shortest
        self.phase = 0.0
        self.on_time = 0.0
        self.carry = 0.0

    def step(self, level, dt):
        if level <= 0:
            self.phase = self.on_time = self.carry = 0.0
            return False
        if level >= 0.99:
            return True
        self.phase -= dt
        if self.phase <= 0:
            self.phase = self.period
            self.carry += level * self.period
            self.on_time = self.carry if self.carry >= self.shortest else 0.0
            if self.period - self.on_time < self.shortest:
                self.on_time = self.period
            self.carry -= self.on_time
        return self.period - self.phase < self.on_time - 1e-9
