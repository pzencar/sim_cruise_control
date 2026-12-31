"""Settings: where they are saved, their limits, and repair of damaged files."""
import json
import math
import re
import shutil
import sys
from collections import namedtuple
from pathlib import Path

from .devices import Sticks

# Next to the .exe, or in the current folder when it runs from source.
HERE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path.cwd()

CONFIG_FILE = HERE / "cruise_config.json"
BROKEN_FILE = HERE / "cruise_config.broken.json"
LOG_FILE = HERE / "cruise_log.csv"
GAMES_FILE = HERE / "games.json"

DEFAULTS = {
    "output": "keyboard",        # "keyboard" or "vjoy"
    "throttle_scancode": 0x11,   # W. Extended keys have 0xE000 added
    "brake_scancode": 0x1F,      # S
    "pulse_period_s": 0.12,      # throttle key: length of one on/off cycle
    "brake_pulse_s": 0.12,       # the same for the brake key
    "vjoy_device": 1,            # vJoy X axis is used
    "pedal": None,               # your real throttle, learned in the window
    "brake_pedal": None,         # the same for the brake, used only with "braking"
    "braking": True,             # slow down with the brakes
    "clutch_action": "pause",    # "pause" or "cancel"
    "pedal_action": "override",  # "override" (cruise resumes after) or "cancel"
    "sounds": False,
    "write_log": False,
    "notice_accepted": False,
    "overlay": True,             # the display over the game
    "overlay_locked": True,      # locked = the mouse goes through it
    "overlay_only_in_game": True,
    "overlay_size": 100,         # percent
    "overlay_panel": 0,          # opacity of the background, percent
    "overlay_x": None,           # screen position in pixels, None = not moved yet
    "overlay_y": None,
    "buttons": {
        "toggle": {"key": 0x75},  # F6
        "slower": {"key": 0x76},  # F7
        "faster": {"key": 0x77},  # F8
        "resume": {"key": 0x74},  # F5
    },
    "step_kmh": 5,
    "min_speed_kmh": 25,
    "max_speed_kmh": 300,
    "accel_kmh_s": 7.0,          # how fast it speeds up to a new target
    "max_throttle": 0.8,
    "kp": 0.08,                  # throttle per km/h of error
    "ki": 0.03,                  # throttle per km/h of error, per second
    "brake_margin_kmh": 2.0,     # it brakes when the car is this much too fast
    "decel_kmh_s": 15.0,         # how fast it slows down to a new target
    "max_brake": 0.5,
    "brake_kp": 0.08,            # brake per km/h of error
    "brake_ki": 0.02,            # brake per km/h of error, per second
    "brake_cancel": 0.03,
    "handbrake_cancel": 0.10,
    "clutch_released": 0.90,     # 1.0 = pedal up
    "pause_limit_s": 4.0,        # longest clutch/neutral time before it cancels
}

# Settings files of older versions do not have these. An update must not turn them on.
OLD_FILES = {"braking": False, "overlay": False, "overlay_locked": False}

PEDALS = {"pedal": "My throttle pedal", "brake_pedal": "My brake pedal"}

KEYS = {        # name while learning: (setting, text)
    "throttle_key": ("throttle_scancode", "Throttle key in the game"),
    "brake_key": ("brake_scancode", "Brake key in the game"),
}

CHOICES = {     # name: (text, options, help)
    "clutch_action": ("When I press the clutch", {
        "pause": "Pause, then continue", "cancel": "Turn cruise control off"},
        "Neutral always pauses it, so you can change gear."),
    "pedal_action": ("When I press the throttle", {
        "override": "Speed up, then continue", "cancel": "Turn cruise control off"},
        "Needs \"My throttle pedal\" in the Controls tab."),
    "output": ("Send throttle with", {"keyboard": "Keyboard key", "vjoy": "vJoy pedal"},
               "Keep the keyboard key, unless your game ignores it while you use pedals."),
}

# `low`, `high` and `step` are in the unit that the window shows. The saved value is the shown
# value divided by `scale`.
Number = namedtuple("Number", "text low high step unit help scale", defaults=(1,))

SPEED = {
    "step_kmh": Number("Speed step", 1, 50, 1, "km/h",
                       "Faster and Slower go to the next multiple of this."),
    "min_speed_kmh": Number("Lowest speed", 10, 100, 5, "km/h",
                            "It does not start below this, and turns off 8 km/h below it."),
    "max_speed_kmh": Number("Highest speed", 50, 400, 10, "km/h",
                            "You cannot set a higher speed than this."),
    "accel_kmh_s": Number("Speeding up", 1, 30, 1, "km/h per second",
                          "How quickly it goes to a higher speed. Lower is gentler."),
}

THROTTLE = {
    "max_throttle": Number("Most throttle it may use", 20, 100, 5, "%",
                           "Lower is gentler, but the car may get slower uphill.", 100),
}

BRAKING = {
    "brake_margin_kmh": Number("Start braking above target by", 1, 20, 1, "km/h",
                               "Below this, the car only rolls. Too low may tap the brake often."),
    "decel_kmh_s": Number("Slowing down", 2, 20, 1, "km/h per second",
                          "How quickly it goes to a lower speed. Higher brakes harder."),
    "max_brake": Number("Most brake it may use", 5, 60, 5, "%",
                        "Higher can hold steeper hills, but wheels may lock without ABS.", 100),
}

TUNING = {
    "kp": Number("Reaction strength", 0.01, 0.3, 0.01, "",
                 "Higher holds the speed more tightly, but the throttle moves more."),
    "ki": Number("Slow correction", 0, 0.2, 0.005, "",
                 "Helps to hold the speed on hills. Too high makes the speed swing."),
    "pulse_period_s": Number("Key pulse length", 40, 400, 10, "ms",
                             "One press and release. Shorter is smoother, but a game may miss it.",
                             1000),
    "brake_cancel": Number("Brake that turns it off", 1, 50, 1, "%",
                           "How far you press the brake. Make it higher for a noisy pedal.", 100),
}

BRAKE_TUNING = {
    "brake_kp": Number("Brake strength", 0.01, 0.2, 0.01, "",
                       "Higher brakes harder when the car is too fast. Too high feels jerky."),
    "brake_ki": Number("Slow correction", 0, 0.1, 0.005, "",
                       "Helps to hold the speed downhill. Too high makes the speed swing."),
    "brake_pulse_s": Number("Key pulse length", 40, 400, 10, "ms",
                            "The same as above, but for the brake key.", 1000),
}

OVERLAY = {
    "overlay_size": Number("Size", 50, 250, 10, "%",
                           "The mouse wheel over the overlay does the same."),
    "overlay_panel": Number("Dark background", 0, 100, 10, "%",
                            "0 is fully transparent, 100 is solid."),
}

LIMITS = {      # also for cruise_config.json, which people edit by hand
    **{name: (spec.low / spec.scale, spec.high / spec.scale) for name, spec in
       {**SPEED, **THROTTLE, **BRAKING, **TUNING, **BRAKE_TUNING,
        **OVERLAY}.items()},
    "vjoy_device": (1, 16), "handbrake_cancel": (0.01, 1),
    "clutch_released": (0.5, 0.99), "pause_limit_s": (0.5, 20),
}


def is_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:       # a whole number with hundreds of digits
        return False


def is_whole(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def is_device(name):
    return isinstance(name, str) and re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{4}#\d{1,2}", name)


def fix_button(b):
    if b is None:
        return None
    if isinstance(b, dict) and is_whole(b.get("key"), 1, 254):
        return {"key": b["key"]}
    if isinstance(b, dict) and is_device(b.get("device")) and is_whole(b.get("button"), 0, 31):
        return {"device": b["device"], "button": b["button"]}
    raise ValueError


def fix_setting(name, value):
    """Return a safe value, or raise ValueError when nothing can be kept."""
    if name in LIMITS and is_number(value):
        low, high = LIMITS[name]
        value = min(high, max(low, value))
        return int(value) if name == "vjoy_device" else value
    if name in CHOICES and isinstance(value, str) and value in CHOICES[name][1]:
        return value
    if isinstance(DEFAULTS[name], bool) and isinstance(value, bool):
        return value
    if name in ("throttle_scancode", "brake_scancode") and is_whole(value, 1, 0xE1FF):
        if value & 0xFF and value >> 8 in (0, 0xE0, 0xE1):
            return value
    if name in ("overlay_x", "overlay_y"):
        if value is None or is_whole(value, -100000, 100000):
            return value
    if name in PEDALS:
        if value is None:
            return None
        if (isinstance(value, dict) and is_device(value.get("device"))
                and value.get("axis") in list(Sticks.AXES)
                and all(is_whole(value.get(k), 0, 65535) for k in ("released", "pressed"))
                and abs(value["pressed"] - value["released"]) > 1000):
            return {k: value[k] for k in ("device", "axis", "released", "pressed")}
    raise ValueError


def same_axis(cfg, name, pedal):
    """Return the other pedal that already uses this axis, or None."""
    for other in PEDALS:
        if other != name and pedal and cfg[other] and all(
                cfg[other][k] == pedal[k] for k in ("device", "axis")):
            return other
    return None


def clean_config(saved):
    """Return (config, names of settings that were wrong). Unknown settings are ignored."""
    cfg = json.loads(json.dumps(DEFAULTS))
    wrong = []
    if saved.get("pedal_action") == "mirror":       # an option of 1.1.1 to 1.1.3
        saved = {**saved, "pedal_action": "override"}
    buttons = saved.get("buttons", {})
    if not isinstance(buttons, dict):
        buttons = {}
        wrong.append("buttons")
    for part, values, fix in (
            (cfg, {k: v for k, v in saved.items() if k != "buttons"}, fix_setting),
            (cfg["buttons"], buttons, lambda _name, b: fix_button(b))):
        for name, value in values.items():
            if name not in part:
                continue
            try:
                part[name] = fix(name, value)
                if part[name] != value:
                    wrong.append(name)
            except ValueError:
                wrong.append(name)
    if same_axis(cfg, "brake_pedal", cfg["brake_pedal"]):
        cfg["brake_pedal"] = None
        wrong.append("brake_pedal")
    if cfg["brake_scancode"] == cfg["throttle_scancode"]:       # never one key for both
        if "brake_scancode" in saved:
            wrong.append("brake_scancode")
        cfg["brake_scancode"] = next(DEFAULTS[k] for k in ("brake_scancode", "throttle_scancode")
                                     if DEFAULTS[k] != cfg["throttle_scancode"])
    return cfg, wrong


def load_config():
    """Return (config, problem). A damaged file never stops the app."""
    try:
        saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        if not isinstance(saved, dict):
            raise ValueError
    except FileNotFoundError:
        return clean_config({})[0], ""
    except OSError as problem:
        return clean_config({})[0], f"Could not read cruise_config.json: {problem}"
    except (ValueError, RecursionError):
        problem = "cruise_config.json was damaged, so the default settings are used."
        try:
            shutil.copyfile(CONFIG_FILE, BROKEN_FILE)
            problem += f" The old file is kept as {BROKEN_FILE.name}."
        except OSError:
            pass
        return clean_config({})[0], problem
    cfg, wrong = clean_config({**OLD_FILES, **saved})
    return cfg, f"Corrected wrong settings: {', '.join(wrong)}." if wrong else ""


def save_config(cfg):
    temporary = CONFIG_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    temporary.replace(CONFIG_FILE)
