import os
import subprocess
import sys
import unittest

from sim_cruise_control.others import System, find_other


class Fake:
    def __init__(self, *programs, window=False):
        self.programs, self.window = programs, window

    def processes(self):
        return {pid: (parent, name) for pid, parent, name, _ in self.programs}

    def command_line(self, pid):
        return next(line for number, _, _, line in self.programs if number == pid)

    def old_window(self):
        return self.window


ME = (10, 9, "Sim-Cruise-Control.exe", "")
STARTER = (9, 1, "Sim-Cruise-Control.exe", "")      # the single .exe runs as two processes


class FindTest(unittest.TestCase):
    def found(self, *programs, **more):
        return find_other(Fake(ME, STARTER, *programs, **more), 10)

    def test_this_app_is_not_another_copy(self):
        self.assertEqual(self.found(), "")

    def test_other_copies(self):
        for name, line in (
                ("Sim Cruise Control.exe", ""), ("Sim Cruise Control (1).exe", ""),
                ("EVO Cruise Control.exe", ""), ("Sim-Cruise-Control.exe", ""),
                ("Sim-Cruise-Control (1).exe", ""), ("sim-cruise-control.exe", ""),
                ("python.exe", "python cruise.py drive"), ("py.exe", "py cruise.py"),
                ("pythonw.exe", r'"C:\Python\pythonw.exe" "D:\my games\cruise.pyw"'),
                ("python.exe", r"C:\a\python.exe -m sim_cruise_control")):
            with self.subTest(line or name):
                self.assertEqual(self.found((20, 1, name, line)), f"{name}, process 20")

    def test_other_programs(self):
        for name, line in (
                ("python.exe", "python test_cruise.py"), ("notepad.exe", "notepad cruise.py"),
                ("python.exe", "python -m PyInstaller src/sim_cruise_control/__main__.py"),
                ("python.exe", "")):
            with self.subTest(line):
                self.assertEqual(self.found((20, 1, name, line)), "")

    def test_old_window(self):
        self.assertIn("EVO cruise control", self.found(window=True))

    def test_real_process(self):
        with subprocess.Popen([sys.executable, "-c", "input()", "cruise.py"],
                              stdin=subprocess.PIPE) as process:
            system = System()
            self.assertIn(process.pid, system.processes())
            line = system.command_line(process.pid)
            parent = system.processes()[process.pid][0]
            process.communicate(b"\n")
        self.assertIn("input()", line)
        self.assertTrue(line.endswith("cruise.py"))
        self.assertEqual(parent, os.getpid())


if __name__ == "__main__":
    unittest.main()
