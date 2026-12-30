"""Draws the overlay with GDI+, into a picture with smooth, transparent edges."""
import ctypes as C
import math

WIDTH, HEIGHT = 196, 128        # at 100 percent
PANEL = (6, 6, 184, 84)         # x, y, width, height
RADIUS = 14

COLOURS = {"on": 0x3DDC84, "pedal": 0x58B0FF, "paused": 0xFFB52E, "off": 0xE2E6EA}
WHITE = 0xFFFFFF
SHADOW = ((7.0, 0x26), (4.6, 0x48), (2.6, 0x90))     # width and strength, from soft to dark


class RectF(C.Structure):
    _fields_ = [(n, C.c_float) for n in ("x", "y", "width", "height")]


class StartupInput(C.Structure):
    _fields_ = [("version", C.c_uint32), ("callback", C.c_void_p),
                ("no_thread", C.c_int), ("no_codecs", C.c_int)]


class BitmapInfo(C.Structure):
    _fields_ = [("size", C.c_uint32), ("width", C.c_int32), ("height", C.c_int32),
                ("planes", C.c_uint16), ("bits", C.c_uint16), ("compression", C.c_uint32),
                ("rest", C.c_uint32 * 6)]


def size_at(scale):
    return math.ceil(WIDTH * scale), math.ceil(HEIGHT * scale)


def argb(colour, strength=1.0):
    return round(255 * strength) << 24 | colour


def load_gdiplus():
    g = C.WinDLL("gdiplus")
    pointer, real, whole = C.c_void_p, C.c_float, C.c_int
    out = C.POINTER(C.c_void_p)
    for name, *types in (
            ("GdiplusStartup", C.POINTER(C.c_size_t), pointer, pointer),
            ("GdipCreateBitmapFromScan0", whole, whole, whole, whole, pointer, out),
            ("GdipGetImageGraphicsContext", pointer, out),
            ("GdipGraphicsClear", pointer, C.c_uint32),
            ("GdipSetSmoothingMode", pointer, whole),
            ("GdipSetPixelOffsetMode", pointer, whole),
            ("GdipScaleWorldTransform", pointer, real, real, whole),
            ("GdipCreateFontFamilyFromName", C.c_wchar_p, pointer, out),
            ("GdipGetGenericFontFamilySansSerif", out),
            ("GdipCreateStringFormat", whole, C.c_uint16, out),
            ("GdipSetStringFormatAlign", pointer, whole),
            ("GdipCreatePath", whole, out),
            ("GdipAddPathString", pointer, C.c_wchar_p, whole, pointer, whole, real,
             C.POINTER(RectF), pointer),
            ("GdipAddPathArc", pointer, real, real, real, real, real, real),
            ("GdipAddPathLine", pointer, real, real, real, real),
            ("GdipStartPathFigure", pointer), ("GdipClosePathFigure", pointer),
            ("GdipCreatePen1", C.c_uint32, real, whole, out),
            ("GdipSetPenLineJoin", pointer, whole),
            ("GdipSetPenLineCap197819", pointer, whole, whole, whole),
            ("GdipSetPenDashStyle", pointer, whole),
            ("GdipCreateSolidFill", C.c_uint32, out),
            ("GdipFillPath", pointer, pointer, pointer),
            ("GdipDrawPath", pointer, pointer, pointer),
            ("GdipFlush", pointer, whole),
            ("GdipDeletePath", pointer), ("GdipDeletePen", pointer),
            ("GdipDeleteBrush", pointer), ("GdipDeleteGraphics", pointer),
            ("GdipDisposeImage", pointer), ("GdipDeleteFontFamily", pointer),
            ("GdipDeleteStringFormat", pointer)):
        function = getattr(g, name)
        function.argtypes = types
        function.restype = whole
        function.errcheck = check
    g.GdiplusShutdown.argtypes = [C.c_size_t]
    g.GdiplusShutdown.restype = None
    return g


def check(status, function, _arguments):
    if status:
        raise OSError(f"Windows could not draw the overlay ({function.__name__}: {status})")


class Picture:
    """A 32-bit picture in memory that Windows can show as a transparent window."""

    def __init__(self, width, height):
        self.width, self.height = width, height
        g = self.gdi = C.WinDLL("gdi32")
        g.CreateCompatibleDC.argtypes = [C.c_void_p]
        g.CreateCompatibleDC.restype = C.c_void_p
        g.CreateDIBSection.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32,
                                       C.POINTER(C.c_void_p), C.c_void_p, C.c_uint32]
        g.CreateDIBSection.restype = C.c_void_p
        g.SelectObject.argtypes = [C.c_void_p, C.c_void_p]
        g.SelectObject.restype = C.c_void_p
        g.DeleteObject.argtypes = g.DeleteDC.argtypes = [C.c_void_p]
        self.bits, self.bitmap = C.c_void_p(), None
        self.dc = g.CreateCompatibleDC(None)
        # A negative height means that the first line is the top one.
        info = BitmapInfo(40, width, -height, 1, 32, 0)
        if self.dc:
            self.bitmap = g.CreateDIBSection(self.dc, C.byref(info), 0, C.byref(self.bits),
                                             None, 0)
        if not self.bitmap:
            self.close()
            raise OSError("Windows has no memory for the overlay picture")
        self.old = g.SelectObject(self.dc, self.bitmap)

    def close(self):
        if self.bitmap:
            self.gdi.SelectObject(self.dc, self.old)
            self.gdi.DeleteObject(self.bitmap)
        if self.dc:
            self.gdi.DeleteDC(self.dc)
        self.bitmap = self.dc = None

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.close()


class Painter:
    """Draws a Look (see overlay.py). Use it in one thread, and close it at the end."""

    def __init__(self):
        self.g = load_gdiplus()
        self.token = C.c_size_t()
        self.g.GdiplusStartup(C.byref(self.token), C.byref(StartupInput(1)), None)
        self.fonts, self.formats = {}, []
        try:
            for name in ("Segoe UI", "Segoe UI Semibold"):
                self.fonts[name] = self._font(name)
            for align in range(3):      # left, centre, right
                made = self._new("GdipCreateStringFormat", 0, 0)
                self.formats.append(made)
                self.g.GdipSetStringFormatAlign(made, align)
        except Exception:
            self.close()
            raise

    def _new(self, function, *arguments):
        made = C.c_void_p()
        getattr(self.g, function)(*arguments, C.byref(made))
        return made

    def _font(self, name):
        try:
            return self._new("GdipCreateFontFamilyFromName", name, None)
        except OSError:
            return self._new("GdipGetGenericFontFamilySansSerif")

    def close(self):
        for font in self.fonts.values():
            self.g.GdipDeleteFontFamily(font)
        for made in self.formats:
            self.g.GdipDeleteStringFormat(made)
        self.fonts, self.formats = {}, []
        if self.token:
            self.g.GdiplusShutdown(self.token)
            self.token = None

    def paint(self, look, scale, panel=0.0, frame=False):
        """Return a new Picture. `panel` is the opacity of the background, 0 to 1.

        With `frame` it can be moved, so the mouse can hold it everywhere.
        """
        picture = Picture(*size_at(scale))
        image = self.canvas = None
        try:
            # 0xE200B: 32 bits, colours already multiplied with the opacity.
            image = self._new("GdipCreateBitmapFromScan0", picture.width, picture.height,
                              picture.width * 4, 0xE200B, picture.bits)
            self.canvas = self._new("GdipGetImageGraphicsContext", image)
            self.g.GdipSetSmoothingMode(self.canvas, 4)
            self.g.GdipSetPixelOffsetMode(self.canvas, 4)
            self.g.GdipScaleWorldTransform(self.canvas, scale, scale, 0)
            self._draw(look, panel, frame)
            self.g.GdipFlush(self.canvas, 1)
        except Exception:
            picture.close()
            raise
        finally:
            if self.canvas:
                self.g.GdipDeleteGraphics(self.canvas)
            if image:
                self.g.GdipDisposeImage(image)
        return picture

    # Shapes. Each one is a path that is filled or drawn as a line.

    def _fill(self, path, colour):
        brush = self._new("GdipCreateSolidFill", colour)
        try:
            self.g.GdipFillPath(self.canvas, brush, path)
        finally:
            self.g.GdipDeleteBrush(brush)

    def _line(self, path, colour, width, dashed=False):
        pen = self._new("GdipCreatePen1", colour, width, 0)
        try:
            self.g.GdipSetPenLineJoin(pen, 2)
            self.g.GdipSetPenLineCap197819(pen, 2, 2, 0)
            if dashed:
                self.g.GdipSetPenDashStyle(pen, 1)
            self.g.GdipDrawPath(self.canvas, pen, path)
        finally:
            self.g.GdipDeletePen(pen)

    def _shape(self, build, colour, strength=1.0, line=0.0):
        """Draw a shape with a soft dark edge, so that it is readable on any background."""
        path = self._new("GdipCreatePath", 0)
        try:
            build(path)
            for width, dark in SHADOW:
                self._line(path, argb(0x05080C, dark / 255 * max(strength, 0.85)), width + line)
            if line:
                self._line(path, argb(colour, strength), line)
            else:
                self._fill(path, argb(colour, strength))
        finally:
            self.g.GdipDeletePath(path)

    def _text(self, text, box, size, colour, align=1, bold=True, strength=1.0):
        font = self.fonts["Segoe UI" if bold else "Segoe UI Semibold"]
        self._shape(lambda path: self.g.GdipAddPathString(
            path, text, -1, font, int(bold), size, C.byref(RectF(*box)), self.formats[align]),
            colour, strength)

    def _rounded(self, box, radius, colour, strength, edge=None):
        x, y, w, h = box
        d = radius * 2
        path = self._new("GdipCreatePath", 0)
        try:
            for px, py, angle in ((x, y, 180), (x + w - d, y, 270),
                                  (x + w - d, y + h - d, 0), (x, y + h - d, 90)):
                self.g.GdipAddPathArc(path, px, py, d, d, angle, 90)
            self.g.GdipClosePathFigure(path)
            if strength > 0:
                self._fill(path, argb(colour, strength))
            if edge:
                self._line(path, argb(WHITE, 0.95), edge, dashed=True)
        finally:
            self.g.GdipDeletePath(path)

    def _icon(self, x, y, r, colour, strength):
        """The cruise control sign: a speedometer with an arrow that points at the scale."""
        g = self.g

        def at(angle, distance):
            a = math.radians(angle)
            return x + distance * math.cos(a), y + distance * math.sin(a)

        def dial(path):
            g.GdipAddPathArc(path, x - r, y - r, 2 * r, 2 * r, 150, 240)
            for angle in (180, 225, 270, 0):
                g.GdipStartPathFigure(path)
                g.GdipAddPathLine(path, *at(angle, r * 0.74), *at(angle, r))
            g.GdipStartPathFigure(path)
            g.GdipAddPathLine(path, x, y + r * 0.1, *at(315, r * 0.62))

        def arrow(path):
            tip, left, right = at(315, r * 1.14), at(304, r * 1.72), at(326, r * 1.72)
            g.GdipAddPathLine(path, *tip, *left)
            g.GdipAddPathLine(path, *left, *right)
            g.GdipClosePathFigure(path)
        self._shape(dial, colour, strength, line=2.4)
        self._shape(arrow, colour, strength)

    def _draw(self, look, panel, frame):
        if frame:
            # Windows sends the mouse through pixels that are fully transparent.
            self.g.GdipGraphicsClear(self.canvas, 0x01000000)
            panel = max(panel, 0.45)
        if panel > 0:
            self._rounded(PANEL, RADIUS, 0x0B0F14, panel, 1.6 if frame else None)
        colour = COLOURS[look.state]
        strength = 0.85 if look.state == "off" else 1.0
        self._icon(42, 41, 18, colour, strength)
        self._text(look.label, (6, 64, 72, 20), 13, colour, strength=strength)
        self._text(look.target, (70, 2, 114, 60), 46, colour, align=2,
                   strength=0.55 if look.dim else 1.0)
        self._text(look.speed, (68, 59, 78, 28), 20, WHITE, align=2, bold=False)
        self._text("km/h", (143, 66, 44, 20), 12, WHITE, align=0, bold=False, strength=0.9)
        if look.note:
            if panel > 0:
                self._rounded((6, 93, 184, 34), 10, 0x0B0F14, panel)
            self._text(look.note, (6, 93, 184, 34), 12.5, WHITE, bold=False)
