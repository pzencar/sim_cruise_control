"""The overlay: a transparent window over the game that never takes the focus."""
import ctypes as C
import threading
import time
from collections import namedtuple

from .config import LIMITS
from .drawing import Painter, size_at

# What the overlay shows. `state` is "on", "pedal", "paused" or "off".
Look = namedtuple("Look", "state label target speed note dim")

PREVIEW = Look("on", "ON", "120", "118", "Drag to move, then lock it", False)
MOVE_NOTE = "Drag to move, wheel for size"


class Display:
    """Turns the values of the engine into a Look."""

    NOTE_S = 3.0        # how long the reason for switching off is shown

    def __init__(self):
        self.message = None
        self.was_active = False
        self.note, self.note_until = "", 0.0

    def look(self, view, now):
        active, message = view["active"], view["message"]
        if active:
            self.note = ""
        elif self.message is not None and (self.was_active or message != self.message):
            self.note, self.note_until = self._reason(message), now + self.NOTE_S
        elif now >= self.note_until:
            self.note = ""
        self.was_active, self.message = active, message

        speed = "---" if view["speed"] is None else f"{view['speed']:.0f}"
        if active:
            state, label = (("paused", "PAUSED") if view["paused"] else
                            ("pedal", "PEDAL") if view["driver"] else ("on", "ON"))
            return Look(state, label, f"{view['target']:.0f}", speed, "", False)
        last = view["last_target"]
        return Look("off", "OFF", f"{last:.0f}" if last else "---", speed, self.note, True)

    @staticmethod
    def _reason(message):
        """"OFF (brake)" becomes "Brake"."""
        if message.startswith("OFF (") and message.endswith(")"):
            message = message[5:-1]
        return message[:1].upper() + message[1:]


def is_wanted(cfg, view):
    """Should the overlay be visible now? While it is unlocked, always."""
    return cfg["overlay"] and (not cfg["overlay_locked"] or not cfg["overlay_only_in_game"]
                               or view["front"])


def fit(x, y, size, monitors, snap=0):
    """Keep the overlay fully on one monitor. Snap to its edges and its horizontal centre.

    `monitors` are (left, top, right, bottom), the main one first.
    """
    width, height = size
    centre_x, centre_y = x + width / 2, y + height / 2

    def distance(area):
        left, top, right, bottom = area
        return (max(left - centre_x, 0, centre_x - right) ** 2
                + max(top - centre_y, 0, centre_y - bottom) ** 2)
    left, top, right, bottom = min(monitors, key=distance)
    last_x, last_y = max(left, right - width), max(top, bottom - height)
    x, y = max(left, min(last_x, x)), max(top, min(last_y, y))
    for goal in (left, last_x, (left + right - width) // 2):
        if abs(goal - x) <= snap:
            x = goal
            break
    for goal in (top, last_y):
        if abs(goal - y) <= snap:
            y = goal
            break
    return x, y


def find_position(x, y, size, monitors):
    """Return where to put the overlay: the saved position, if it is still on a monitor."""
    width, height = size
    if x is not None and y is not None:
        for left, top, right, bottom in monitors:
            if (min(x + width, right) - max(x, left) >= min(40, width)
                    and min(y + height, bottom) - max(y, top) >= min(30, height)):
                return fit(x, y, size, monitors)
    left, top, right, bottom = monitors[0]
    return fit((left + right - width) // 2, bottom - height - (bottom - top) // 20,
               size, monitors)


# --------------------------------------------------------------------- Windows

class Point(C.Structure):
    _fields_ = [("x", C.c_int32), ("y", C.c_int32)]


class Rect(C.Structure):
    _fields_ = [(n, C.c_int32) for n in ("left", "top", "right", "bottom")]


class Message(C.Structure):
    _fields_ = [("window", C.c_void_p), ("message", C.c_uint32), ("w", C.c_size_t),
                ("l", C.c_ssize_t), ("time", C.c_uint32), ("point", Point), ("private", C.c_uint32)]


class MonitorInfo(C.Structure):
    _fields_ = [("size", C.c_uint32), ("all", Rect), ("work", Rect), ("flags", C.c_uint32)]


class Blend(C.Structure):
    _fields_ = [(n, C.c_uint8) for n in ("operation", "flags", "opacity", "format")]


WindowProcedure = C.WINFUNCTYPE(C.c_ssize_t, C.c_void_p, C.c_uint32, C.c_size_t, C.c_ssize_t)
MonitorProcedure = C.WINFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p, C.c_void_p, C.c_ssize_t)


class WindowClass(C.Structure):
    _fields_ = [("size", C.c_uint32), ("style", C.c_uint32), ("procedure", WindowProcedure),
                ("extra1", C.c_int), ("extra2", C.c_int), ("instance", C.c_void_p),
                ("icon", C.c_void_p), ("cursor", C.c_void_p), ("background", C.c_void_p),
                ("menu", C.c_wchar_p), ("name", C.c_wchar_p), ("small_icon", C.c_void_p)]


def load_user32():
    u = C.WinDLL("user32", use_last_error=True)
    handle, whole, number = C.c_void_p, C.c_int, C.c_uint32
    for name, result, *types in (
            ("SetThreadDpiAwarenessContext", handle, handle),
            ("LoadCursorW", handle, handle, handle),
            ("RegisterClassExW", C.c_uint16, C.POINTER(WindowClass)),
            ("UnregisterClassW", whole, C.c_wchar_p, handle),
            ("CreateWindowExW", handle, number, C.c_wchar_p, C.c_wchar_p, number,
             whole, whole, whole, whole, handle, handle, handle, handle),
            ("DestroyWindow", whole, handle),
            ("DefWindowProcW", C.c_ssize_t, handle, number, C.c_size_t, C.c_ssize_t),
            ("ShowWindow", whole, handle, whole),
            ("SetWindowPos", whole, handle, handle, whole, whole, whole, whole, number),
            ("GetWindowRect", whole, handle, C.POINTER(Rect)),
            ("GetWindowLongPtrW", C.c_ssize_t, handle, whole),
            ("SetWindowLongPtrW", C.c_ssize_t, handle, whole, C.c_ssize_t),
            ("GetDpiForWindow", number, handle),
            ("UpdateLayeredWindow", whole, handle, handle, C.POINTER(Point), C.POINTER(Point),
             handle, C.POINTER(Point), number, C.POINTER(Blend), number),
            ("MsgWaitForMultipleObjects", number, number, handle, whole, number, number),
            ("PeekMessageW", whole, C.POINTER(Message), handle, number, number, number),
            ("DispatchMessageW", C.c_ssize_t, C.POINTER(Message)),
            ("GetCursorPos", whole, C.POINTER(Point)),
            ("GetAsyncKeyState", C.c_int16, whole),
            ("SetCapture", handle, handle), ("ReleaseCapture", whole),
            ("EnumDisplayMonitors", whole, handle, handle, MonitorProcedure, C.c_ssize_t),
            ("GetMonitorInfoW", whole, handle, C.POINTER(MonitorInfo))):
        function = getattr(u, name)
        function.argtypes, function.restype = types, result
    return u


POPUP = 0x80000000
LAYERED, TOPMOST, TOOL, NO_ACTIVATE, CLICK_THROUGH = 0x80000, 0x8, 0x80, 0x8000000, 0x20
NO_SIZE, NO_MOVE, NO_ORDER, KEEP_FOCUS = 0x1, 0x2, 0x4, 0x10


class Overlay(threading.Thread):
    """The window, in its own thread. An error here never reaches the engine."""

    CLASS = "SimCruiseControlOverlay"
    REDRAW_S = 0.05
    RAISE_S = 1.0
    SNAP = 10

    def __init__(self, cfg, get_view):
        super().__init__(daemon=True)
        self.cfg, self.get_view = cfg, get_view
        self.changed = threading.Event()    # new position or size, the main window saves it
        self.place = True                   # go to the position in cfg
        self.error = ""
        self.window = None
        self.redraws = 0
        self.stopping = threading.Event()

    def stop(self):
        self.stopping.set()
        self.join(2)

    def run(self):
        painter = None
        try:
            self.u = load_user32()
            self.u.SetThreadDpiAwarenessContext(C.c_void_p(-4))    # real pixels on every monitor
            painter = Painter()
            self._create()
            self._loop(painter)
        except Exception as problem:
            self.error = f"The overlay stopped: {problem}"
        finally:
            self._destroy()
            if painter:
                painter.close()

    def _create(self):
        k = C.WinDLL("kernel32")
        k.GetModuleHandleW.argtypes, k.GetModuleHandleW.restype = [C.c_wchar_p], C.c_void_p
        self.instance = k.GetModuleHandleW(None)
        self.drag = None        # where the mouse holds the window
        self.wheel = 0
        self.procedure = WindowProcedure(self._on_message)      # Windows does not keep it alive
        kind = WindowClass(C.sizeof(WindowClass), 0, self.procedure, 0, 0, self.instance)
        kind.cursor = self.u.LoadCursorW(None, C.c_void_p(32646))   # four arrows
        kind.name = self.CLASS
        if not self.u.RegisterClassExW(C.byref(kind)):
            raise C.WinError(C.get_last_error())
        self.window = self.u.CreateWindowExW(
            LAYERED | TOPMOST | TOOL | NO_ACTIVATE | CLICK_THROUGH, self.CLASS,
            "Sim Cruise Control overlay", POPUP, 0, 0, 1, 1, None, None, self.instance, None)
        if not self.window:
            raise C.WinError(C.get_last_error())

    def _destroy(self):
        if self.window:
            self.u.DestroyWindow(self.window)
            self.window = None
        if getattr(self, "instance", None):
            self.u.UnregisterClassW(self.CLASS, self.instance)

    def _loop(self, painter):
        display, message = Display(), Message()
        shown, through, drawn, size = False, None, None, None
        next_draw = next_raise = 0.0
        while not self.stopping.is_set():
            # Messages are handled at once, so dragging is as smooth as the mouse.
            self.u.MsgWaitForMultipleObjects(0, None, False, int(self.REDRAW_S * 1000), 0x4FF)
            while self.u.PeekMessageW(C.byref(message), None, 0, 0, 1):
                self.u.DispatchMessageW(C.byref(message))
            now = time.perf_counter()
            if now < next_draw:
                continue
            next_draw = now + self.REDRAW_S

            view = self.get_view()
            look = display.look(view, now)
            wanted = is_wanted(self.cfg, view)
            locked = self.cfg["overlay_locked"]
            quick = locked and shown and wanted and self._move_keys()
            if through != (locked and not quick):
                through = locked and not quick
                self._set_click_through(through)
            if not wanted:
                if shown:
                    self._end_drag()
                    self.u.ShowWindow(self.window, 0)
                    shown = False
                continue
            if size != self.cfg["overlay_size"]:
                size, self.place = self.cfg["overlay_size"], True
            if self.place and not self.drag:
                self.place = False
                self._place()
            if quick:
                look = look._replace(note=MOVE_NOTE)
            picture = (look if locked else PREVIEW, self._scale(),
                       self.cfg["overlay_panel"] / 100, not through)
            if picture != drawn:
                with painter.paint(*picture) as painted:
                    self._show_picture(painted)
                drawn = picture
                self.redraws += 1
            if not shown:
                self.u.ShowWindow(self.window, 4)       # show without activating
                shown, next_raise = True, 0.0
            if now >= next_raise:       # some games put themselves on top again
                next_raise = now + self.RAISE_S
                self.u.SetWindowPos(self.window, C.c_void_p(-1), 0, 0, 0, 0,
                                    NO_SIZE | NO_MOVE | KEEP_FOCUS)

    def _move_keys(self):
        """Are Ctrl and Shift held? Then a locked overlay can be moved without unlocking it."""
        return all(self.u.GetAsyncKeyState(key) & 0x8000 for key in (0x11, 0x10))

    def _mouse(self):
        point = Point()
        self.u.GetCursorPos(C.byref(point))
        return point.x, point.y

    def _scale(self):
        return self.cfg["overlay_size"] / 100 * (self.u.GetDpiForWindow(self.window) or 96) / 96

    def _set_click_through(self, on):
        style = self.u.GetWindowLongPtrW(self.window, -20)
        style = style | CLICK_THROUGH if on else style & ~CLICK_THROUGH
        self.u.SetWindowLongPtrW(self.window, -20, style)
        if on:
            self._end_drag()

    def _monitors(self):
        found = []

        def add(monitor, _dc, _rect, _data):
            info = MonitorInfo(C.sizeof(MonitorInfo))
            if self.u.GetMonitorInfoW(monitor, C.byref(info)):
                a = info.all
                found.append((not info.flags & 1, (a.left, a.top, a.right, a.bottom)))
            return 1
        self.u.EnumDisplayMonitors(None, None, MonitorProcedure(add), 0)
        return [area for _, area in sorted(found)] or [(0, 0, 1280, 720)]

    def _place(self):
        """Go to the saved position. Twice, because another monitor can change the size."""
        for _ in range(2):
            x, y = find_position(self.cfg["overlay_x"], self.cfg["overlay_y"],
                                 size_at(self._scale()), self._monitors())
            self._move(x, y)

    def _move(self, x, y):
        self.u.SetWindowPos(self.window, None, x, y, 0, 0, NO_SIZE | NO_ORDER | KEEP_FOCUS)

    def _show_picture(self, picture):
        size, start = Point(picture.width, picture.height), Point(0, 0)
        blend = Blend(0, 0, 255, 1)
        if not self.u.UpdateLayeredWindow(self.window, None, None, C.byref(size), picture.dc,
                                          C.byref(start), 0, C.byref(blend), 2):
            raise C.WinError(C.get_last_error())

    def _on_message(self, window, message, w, l):
        if message == 0x21:         # WM_MOUSEACTIVATE: take the click, not the focus
            return 3
        if message == 0x201:        # left button down
            mouse, area = self._mouse(), self._area()
            self.drag = (mouse[0] - area.left, mouse[1] - area.top)
            self.u.SetCapture(window)
            return 0
        if message == 0x200 and self.drag:      # mouse move
            mouse, area = self._mouse(), self._area()
            snap = round(self.SNAP * (self.u.GetDpiForWindow(window) or 96) / 96)
            self._move(*fit(mouse[0] - self.drag[0], mouse[1] - self.drag[1],
                            (area.right - area.left, area.bottom - area.top),
                            self._monitors(), snap))
            return 0
        if message in (0x202, 0x215) and self.drag:     # button up, or the mouse was taken away
            self._end_drag()
            return 0
        if message == 0x20A and not self.drag:          # mouse wheel
            self._turn_wheel(C.c_int16(w >> 16 & 0xFFFF).value)
            return 0
        if message == 0x7E:         # the monitors changed
            self.place = True
        if message == 0x2E0:        # other DPI: the next redraw uses the new size
            return 0
        return self.u.DefWindowProcW(window, message, w, l)

    def _area(self):
        area = Rect()
        self.u.GetWindowRect(self.window, C.byref(area))
        return area

    def _end_drag(self):
        if self.drag:
            self.drag = None
            self.u.ReleaseCapture()
            area = self._area()
            self.cfg["overlay_x"], self.cfg["overlay_y"] = area.left, area.top
            self.changed.set()

    def _turn_wheel(self, amount):
        """One notch is 120. The overlay grows and shrinks around its centre."""
        self.wheel += amount
        notches = int(self.wheel / 120)
        self.wheel -= notches * 120
        low, high = LIMITS["overlay_size"]
        size = max(low, min(high, self.cfg["overlay_size"] + 10 * notches))
        if size == self.cfg["overlay_size"]:
            return
        area = self._area()
        old = area.right - area.left, area.bottom - area.top
        new = size_at(self._scale() * size / self.cfg["overlay_size"])
        self.cfg["overlay_x"], self.cfg["overlay_y"] = fit(
            area.left + (old[0] - new[0]) // 2, area.top + (old[1] - new[1]) // 2,
            new, self._monitors())
        self.cfg["overlay_size"] = size
        self.changed.set()
