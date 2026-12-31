"""Finds other running copies. Two copies press the same key, and each has its own sounds."""
import ctypes as C
import os
import re
import threading

EXE_NAMES = ("sim-cruise-control", "sim cruise control", "evo cruise control")
# python cruise.py, pythonw "C:\some folder\cruise.pyw", python -m sim_cruise_control
SCRIPT = re.compile(r'(^|[\\/\s"])cruise\.pyw?("|\s|$)|\s-m\s+sim_cruise_control(\s|$)', re.I)
OLD_TITLE = "EVO cruise control"        # the window of the first version


class Entry(C.Structure):
    _fields_ = [("size", C.c_uint32), ("usage", C.c_uint32), ("pid", C.c_uint32),
                ("heap", C.c_size_t), ("module", C.c_uint32), ("threads", C.c_uint32),
                ("parent", C.c_uint32), ("priority", C.c_long), ("flags", C.c_uint32),
                ("name", C.c_wchar * 260)]


class Text(C.Structure):
    _fields_ = [("bytes", C.c_uint16), ("size", C.c_uint16), ("text", C.c_void_p)]


class System:
    def __init__(self):
        self.k, self.n = C.WinDLL("kernel32"), C.WinDLL("ntdll")
        self.k.CreateToolhelp32Snapshot.restype = self.k.OpenProcess.restype = C.c_void_p
        self.k.CloseHandle.argtypes = [C.c_void_p]
        for function in (self.k.Process32FirstW, self.k.Process32NextW):
            function.argtypes = [C.c_void_p, C.c_void_p]
        self.n.NtQueryInformationProcess.argtypes = [
            C.c_void_p, C.c_int, C.c_void_p, C.c_uint32, C.c_void_p]

    def processes(self):
        """Return {process id: (parent id, name)}."""
        result = {}
        entry = Entry(C.sizeof(Entry))
        snapshot = self.k.CreateToolhelp32Snapshot(2, 0)
        more = self.k.Process32FirstW(snapshot, C.byref(entry))
        while more:
            result[entry.pid] = entry.parent, entry.name
            more = self.k.Process32NextW(snapshot, C.byref(entry))
        self.k.CloseHandle(snapshot)
        return result

    def command_line(self, pid):
        """Works without administrator rights. Return "" when Windows does not allow it."""
        process = self.k.OpenProcess(0x1000, 0, pid)    # only limited information
        if not process:
            return ""
        data = C.create_string_buffer(66000)
        failed = self.n.NtQueryInformationProcess(process, 60, data, len(data), None)
        self.k.CloseHandle(process)
        text = Text.from_buffer(data)
        return "" if failed or not text.text else C.wstring_at(text.text, text.bytes // 2)

    def old_window(self):
        return bool(C.WinDLL("user32").FindWindowW(None, OLD_TITLE))


def find_other(system, own):
    """Return a short description of another copy, or ""."""
    processes = system.processes()
    ours = set()        # this app, and the programs that started it
    while own in processes and own not in ours:
        ours.add(own)
        own = processes[own][0]
    for pid, (_, name) in processes.items():
        if pid in ours:
            continue
        if name.lower().startswith(EXE_NAMES) or (
                name.lower().startswith("py") and SCRIPT.search(system.command_line(pid))):
            return f"{name}, process {pid}"
    return "a window with the title " + OLD_TITLE if system.old_window() else ""


class Watcher(threading.Thread):
    """Looks every 10 seconds, away from the control loop."""

    def __init__(self):
        super().__init__(daemon=True)
        self.found = ""
        self.stopping = threading.Event()

    def run(self):
        system = System()
        while True:
            self.found = find_other(system, os.getpid())
            if self.stopping.wait(10):
                return
