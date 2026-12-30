"""Everything that talks to Windows: windows, keyboard, vJoy and USB game devices."""
import ctypes as C
import os

from .control import Pulser


class GameWindow:
    def __init__(self):
        self.u = C.WinDLL("user32")
        self.k = C.WinDLL("kernel32")
        self.u.GetForegroundWindow.restype = C.c_void_p
        self.u.GetWindowThreadProcessId.argtypes = [C.c_void_p, C.c_void_p]
        self.u.GetWindowTextW.argtypes = [C.c_void_p, C.c_wchar_p, C.c_int]
        self.k.OpenProcess.argtypes = [C.c_uint32, C.c_int, C.c_uint32]
        self.k.OpenProcess.restype = C.c_void_p
        self.k.QueryFullProcessImageNameW.argtypes = [C.c_void_p, C.c_uint32, C.c_wchar_p,
                                                      C.c_void_p]
        self.k.CloseHandle.argtypes = [C.c_void_p]
        self.u.IsWindow.argtypes = [C.c_void_p]
        self.last = (None, ("", ""))
        self.handle = None      # the window in front

    def exists(self, window):
        return bool(self.u.IsWindow(window))

    def current(self):
        """The window in front as (exe name, title). The exe is None when Windows hides it."""
        window = self.handle = self.u.GetForegroundWindow()
        if not window:
            return "", ""
        if window != self.last[0]:
            self.last = (window, self._describe(window))
        return self.last[1]

    def _describe(self, window):
        title = C.create_unicode_buffer(256)
        self.u.GetWindowTextW(window, title, 256)
        pid = C.c_uint32()
        self.u.GetWindowThreadProcessId(window, C.byref(pid))
        process = self.k.OpenProcess(0x1000, 0, pid.value)
        if not process:
            return None, title.value
        path = C.create_unicode_buffer(1024)
        size = C.c_uint32(1024)
        ok = self.k.QueryFullProcessImageNameW(process, 0, path, C.byref(size))
        self.k.CloseHandle(process)
        return path.value.lower().rsplit("\\", 1)[-1] if ok else "", title.value


class KeyInput(C.Structure):
    _fields_ = [("vk", C.c_uint16), ("scan", C.c_uint16), ("flags", C.c_uint32),
                ("time", C.c_uint32), ("extra", C.c_size_t)]


class MouseInput(C.Structure):      # only here to give the union its real size
    _fields_ = [("dx", C.c_int32), ("dy", C.c_int32), ("data", C.c_uint32),
                ("flags", C.c_uint32), ("time", C.c_uint32), ("extra", C.c_size_t)]


class InputUnion(C.Union):
    _fields_ = [("key", KeyInput), ("mouse", MouseInput)]


class Input(C.Structure):
    _fields_ = [("type", C.c_uint32), ("u", InputUnion)]


class KeyboardThrottle:
    """Pulses the game's keyboard throttle key."""

    needs_focus = True

    def __init__(self, cfg, _sticks):
        self.u = C.WinDLL("user32", use_last_error=True)
        self.u.SendInput.argtypes = [C.c_uint32, C.c_void_p, C.c_int]
        self.scan = cfg["throttle_scancode"]
        self.pulser = Pulser(cfg["pulse_period_s"])
        self.down = False

    def _send(self, down):
        event = Input(1)
        flags = 0x8 | (0 if down else 0x2) | (0x1 if self.scan > 0xFF else 0)
        event.u.key = KeyInput(0, self.scan & 0xFF, flags, 0, 0)
        if self.u.SendInput(1, C.byref(event), C.sizeof(Input)) != 1:
            raise OSError("Windows refused the key press. If the game runs as "
                          "administrator, start this app as administrator too.")
        self.down = down

    def set(self, level, dt):
        want = self.pulser.step(level, dt)
        if want != self.down:
            self._send(want)

    def close(self):
        if self.down:
            self._send(False)


class VJoyThrottle:
    """A virtual pedal: the larger of your real throttle and the cruise throttle."""

    needs_focus = False

    def __init__(self, cfg, sticks):
        # A fixed place on purpose: a shared config file must not be able to load a DLL.
        folder = os.environ.get("ProgramFiles", r"C:\Program Files")
        try:
            self.dll = C.WinDLL(folder + r"\vJoy\x64\vJoyInterface.dll")
        except OSError:
            raise RuntimeError("vJoy is not installed.")
        self.id = cfg["vjoy_device"]
        self.dll.SetAxis.argtypes = [C.c_long, C.c_uint, C.c_uint]
        if not self.dll.vJoyEnabled() or not self.dll.AcquireVJD(self.id):
            raise RuntimeError(f"vJoy device {self.id} is disabled or used by another app.")
        self.sticks, self.pedal = sticks, cfg["pedal"]
        if not self.pedal:
            self.close()
            raise RuntimeError("Set your throttle pedal first, vJoy needs it.")

    def set(self, level, _dt):
        real = self.sticks.pedal(self.pedal) or 0.0
        value = max(level, real)
        self.dll.SetAxis(1 + int(value * 0x7FFF), self.id, 0x30)

    def close(self):
        self.dll.SetAxis(1, self.id, 0x30)
        self.dll.RelinquishVJD(self.id)


class JoyInfo(C.Structure):
    _fields_ = [(n, C.c_uint32) for n in (
        "size", "flags", "X", "Y", "Z", "R", "U", "V", "buttons", "number", "pov", "r1", "r2")]


class JoyCaps(C.Structure):
    _fields_ = ([("vid", C.c_uint16), ("pid", C.c_uint16), ("name", C.c_wchar * 32)]
                + [(f"n{i}", C.c_uint32) for i in range(19)]
                + [("reg", C.c_wchar * 32), ("oem", C.c_wchar * 260)])


class Sticks:
    """All USB game devices. Windows' simple API: 6 axes and 32 buttons per device."""

    AXES = "XYZRUV"

    def __init__(self):
        self.w = C.WinDLL("winmm")
        self.w.joyConfigChanged(0)      # look for newly connected devices
        self.w.joyGetDevCapsW.argtypes = [C.c_size_t, C.c_void_p, C.c_uint32]
        self.w.joyGetPosEx.argtypes = [C.c_uint32, C.c_void_p]
        self.ids = {}       # "044f:b371#0" -> Windows device number
        for number in range(self.w.joyGetNumDevs()):
            caps = JoyCaps()
            if self.w.joyGetDevCapsW(number, C.byref(caps), C.sizeof(caps)):
                continue
            if self._read(number) is None or (caps.vid, caps.pid) == (0x1234, 0xBEAD):
                continue    # not connected, or vJoy itself
            base = f"{caps.vid:04x}:{caps.pid:04x}"
            copy = sum(name.startswith(base) for name in self.ids)
            self.ids[f"{base}#{copy}"] = number
        self.state = {}
        self.poll()

    def _read(self, number):
        info = JoyInfo(C.sizeof(JoyInfo), 0xFF)
        return None if self.w.joyGetPosEx(number, C.byref(info)) else info

    def poll(self):
        self.state = {name: self._read(number) for name, number in self.ids.items()}

    def button(self, device, index):
        info = self.state.get(device)
        return bool(info and info.buttons >> index & 1)

    def axis(self, device, axis):
        info = self.state.get(device)
        return None if info is None else getattr(info, axis)

    def pedal(self, p):
        """0 = released, 1 = pressed, None = not set or not connected."""
        raw = self.axis(p["device"], p["axis"]) if p else None
        if raw is None:
            return None
        level = (raw - p["released"]) / (p["pressed"] - p["released"])
        return max(0.0, min(1.0, (level - 0.02) / 0.96))    # small dead zones


class Buttons:
    KEYS = [k for k in range(8, 255) if k not in (0x10, 0x11, 0x12)]

    def __init__(self, cfg, sticks):
        self.u = C.WinDLL("user32")
        self.cfg, self.sticks = cfg, sticks
        self.was = {name: self._down(b) for name, b in cfg["buttons"].items()}
        self.repeat = {}

    def _down(self, b):
        if not b:
            return False
        if "key" in b:
            return bool(self.u.GetAsyncKeyState(b["key"]) & 0x8000)
        return self.sticks.button(b["device"], b["button"])

    def pressed(self, now):
        """Names of buttons pressed now. Faster and slower repeat while held."""
        result = []
        for name, b in self.cfg["buttons"].items():
            down = self._down(b)
            if down and not self.was[name]:
                result.append(name)
                self.repeat[name] = now + 0.6
            elif down and name in ("faster", "slower") and now >= self.repeat.get(name, 1e18):
                result.append(name)
                self.repeat[name] = now + 0.25
            self.was[name] = down
        return result

    def stop_repeat(self):
        """A button that is still held does nothing until it is pressed again."""
        self.repeat.clear()

    def all_down(self, sticks=True):
        """Everything that is held now, used to learn a new button."""
        down = {("key", k) for k in self.KEYS if self.u.GetAsyncKeyState(k) & 0x8000}
        for name, info in self.sticks.state.items() if sticks else ():
            if info:
                down |= {(name, i) for i in range(32) if info.buttons >> i & 1}
        return down

    def scancode(self, key):
        return self.u.MapVirtualKeyW(key, 4)    # 0xE0xx for extended keys


def key_name(code):
    """Name of a scan code, as Windows shows it."""
    text = C.create_unicode_buffer(64)
    value = (code & 0xFF) << 16 | (1 << 24 if code > 0xFF else 0)
    C.WinDLL("user32").GetKeyNameTextW(value, text, 64)
    return text.value or f"key {code:#x}"


def button_name(b):
    if not b:
        return "not set"
    if "key" in b:
        return "Keyboard: " + key_name(C.WinDLL("user32").MapVirtualKeyW(b["key"], 4))
    return f"Device {b['device'].split('#')[0]}: button {b['button'] + 1}"
