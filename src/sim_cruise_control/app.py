"""The window, and the start of the app."""
import ctypes as C
import sys
from contextlib import contextmanager

from . import APP_NAME, __version__
from .config import (BRAKING, CHOICES, KEYS, NUMBERS, OVERLAY, PEDALS, TUNING, load_config,
                     same_axis, save_config)
from .devices import button_name, key_name
from .engine import Engine, keep_timer_accurate
from .games import load_games
from .others import Watcher
from .overlay import Overlay
from .sounds import TEST

NOTICE = """This is an unofficial tool. It is not made or approved by the developers of any game.

- Use it at your own risk. Nobody can promise that a game or server allows it.
- Check the rules of the server before you use it online.
- Do not use it in races, time attacks or ranked events.
- It is only for games. Never use it with a real vehicle.

Do you accept this?"""

BUTTON_TEXT = {"toggle": "On at current speed / off", "faster": "Faster",
               "slower": "Slower", "resume": "Resume last speed"}


class App:
    def __init__(self, root, cfg, games, problem=""):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.root, self.cfg = root, cfg
        self.labels, self.checks, self.boxes = {}, {}, {}
        self.brake_rows = []        # shown only while the brakes are used
        self.waiting = None
        self.note = ""
        self.problem = problem      # stays visible until the app is closed
        self.engine = Engine(cfg, games)
        self.overlay = None
        self.watcher = Watcher()
        root.title(f"{APP_NAME} {__version__}")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind_class("TCombobox", "<MouseWheel>", lambda _: "break")

        top = ttk.Frame(root, padding=(14, 12, 14, 4))
        top.pack(fill="x")
        header = ttk.Frame(top)
        header.pack(fill="x")
        self.state = ttk.Label(header, font=("Segoe UI", 20, "bold"))
        self.state.pack(side="left")
        self.detach = ttk.Button(header, width=16, command=lambda: self._show_overlay(
            not self.cfg["overlay"]))
        self.detach.pack(side="right")
        self.detail = ttk.Label(top, width=62, wraplength=470)
        self.detail.pack(anchor="w")
        self.warning = ttk.Label(top, wraplength=470, foreground="#b00020",
                                 font=("Segoe UI", 10, "bold"))

        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=12, pady=8)
        controls, behaviour, overlay, advanced = (ttk.Frame(tabs, padding=12) for _ in range(4))
        tabs.add(controls, text="Controls")
        tabs.add(behaviour, text="Behaviour")
        tabs.add(overlay, text="Overlay")
        tabs.add(advanced, text="Advanced")
        for tab in (controls, behaviour, overlay, advanced):
            tab.columnconfigure(1, weight=1)

        for name, text in BUTTON_TEXT.items():
            self._learn_row(controls, name, text)
        self._learn_row(controls, "pedal", PEDALS["pedal"])
        with self._brake_rows(controls):
            self._learn_row(controls, "brake_pedal", PEDALS["brake_pedal"])
        for name in ("clutch_action", "pedal_action"):
            self._choice_row(behaviour, name)
        for name, spec in NUMBERS.items():
            self._number_row(behaviour, name, spec)
        self._check_row(behaviour, "braking", "Slow down with the brakes", self._set_braking)
        with self._brake_rows(behaviour):
            for name, spec in BRAKING.items():
                self._number_row(behaviour, name, spec)
        self._check_row(behaviour, "sounds", "Play sounds", self._set_sounds)
        self._check_row(overlay, "overlay", "Show overlay", self._show_overlay)
        self._check_row(overlay, "overlay_locked", "Lock position (mouse clicks go to the game)")
        self._check_row(overlay, "overlay_only_in_game", "Show only while a game is in front")
        for name, spec in OVERLAY.items():
            self._number_row(overlay, name, spec)
        ttk.Label(overlay, foreground="#666666", wraplength=440, text=(
            "Drag the overlay with the mouse to move it. The mouse wheel over it changes the "
            "size. When the position is locked, hold Ctrl+Shift to do this. Run the game in "
            "borderless window mode, or the overlay stays behind it.")).grid(columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(overlay, text="Reset position", command=self._reset_overlay).grid(
            columnspan=3, sticky="w", pady=(8, 0))
        self._choice_row(advanced, "output")
        for key, (_, text) in KEYS.items():
            self._learn_row(advanced, key, text)
        for name, spec in TUNING.items():
            self._number_row(advanced, name, spec)
        self._check_row(advanced, "write_log", "Write cruise_log.csv for tuning")
        row = ttk.Frame(advanced)
        row.grid(columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(row, text="Press throttle in 5 s",
                   command=lambda: self._push("throttle_key")).pack(side="left")
        ttk.Button(row, text="Press brake in 5 s",
                   command=lambda: self._push("brake_key")).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Find devices again",
                   command=lambda: self.engine.ask("rescan")).pack(side="left", padx=6)
        ttk.Button(row, text="Test sound", command=self._test_sound).pack(side="left")
        self.sound_note = ttk.Label(advanced, foreground="#666666")
        self.sound_note.grid(columnspan=3, sticky="w", pady=(8, 0))

        self._show_brake_rows()
        self._show_names()
        self.engine.start()
        self.watcher.start()
        self._show_overlay(cfg["overlay"], save=False)
        self._refresh()

    @contextmanager
    def _brake_rows(self, tab):
        """Rows that are made inside of this are for the brakes."""
        before = tab.grid_slaves()
        yield
        self.brake_rows += [w for w in tab.grid_slaves() if w not in before]

    def _show_brake_rows(self):
        for widget in self.brake_rows:
            widget.grid() if self.cfg["braking"] else widget.grid_remove()

    def _row(self, tab, text):
        row = tab.grid_size()[1]
        self.ttk.Label(tab, text=text).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
        return row

    def _learn_row(self, tab, name, text):
        row = self._row(tab, text)
        self.labels[name] = self.ttk.Label(tab, width=30)
        self.labels[name].grid(row=row, column=1, sticky="w")
        self.ttk.Button(tab, text="Change", command=lambda: self._learn(name)).grid(
            row=row, column=2, sticky="e")
        if name in PEDALS:
            self.ttk.Button(tab, text="Clear", command=lambda: self._clear(name)).grid(
                row=row, column=3, sticky="e", padx=(6, 0))

    def _choice_row(self, tab, name):
        text, options = CHOICES[name]
        row = self._row(tab, text)
        box = self.ttk.Combobox(tab, state="readonly", values=list(options.values()), width=36)
        box.set(options[self.cfg[name]])
        box.grid(row=row, column=1, columnspan=2, sticky="w")

        def changed(_event):
            self._set(name, list(options)[box.current()])
            if name == "output":
                self.engine.ask("output")
            box.selection_clear()
        box.bind("<<ComboboxSelected>>", changed)

    def _number_row(self, tab, name, spec):
        text, low, high, step = spec
        row = self._row(tab, text)
        box = self.boxes[name] = self.ttk.Spinbox(tab, from_=low, to=high, increment=step, width=8)
        box.set(f"{self.cfg[name]:g}")
        box.grid(row=row, column=1, sticky="w")

        def changed(_event=None):
            try:
                value = float(box.get().replace(",", "."))
            except ValueError:
                value = self.cfg[name]
            if not low <= value <= high:        # also catches "nan"
                value = min(high, max(low, value)) if value == value else self.cfg[name]
            box.set(f"{value:g}")
            if value != self.cfg[name]:
                self._set(name, value)
                if name == "pulse_period_s":
                    self.engine.ask("pulse")
        box.configure(command=changed)
        box.bind("<Return>", changed)
        box.bind("<FocusOut>", changed)
        box.bind("<MouseWheel>", lambda _: "break")

    def _check_row(self, tab, name, text, changed=None):
        value = self.checks[name] = self.tk.BooleanVar(value=self.cfg[name])
        changed = changed or (lambda on: self._set(name, on))
        self.ttk.Checkbutton(tab, text=text, variable=value,
                             command=lambda: changed(value.get())).grid(
            row=tab.grid_size()[1], column=0, columnspan=3, sticky="w", pady=4)

    def _set(self, name, value):
        self.cfg[name] = value
        try:
            save_config(self.cfg)
            self.note = "Saved."
        except OSError as problem:
            self.note = f"Could not save: {problem}"

    def _set_sounds(self, on):
        self._set("sounds", on)
        if not on:
            self.engine.player.silence()

    def _set_braking(self, on):
        self._set("braking", on)
        self._show_brake_rows()
        self.engine.ask("output")       # releases both keys and turns cruise control off

    def _test_sound(self):
        self.engine.player.play(TEST, "Test sound button")
        self.note = "" if self.cfg["sounds"] else "\"Play sounds\" is off, so there is no sound."

    def _show_overlay(self, on, save=True):
        if save:
            self._set("overlay", on)
        self.checks["overlay"].set(on)
        self.detach.configure(text="Attach display" if on else "Detach display")
        if self.overlay:
            self.overlay.stop()
            self.overlay = None
        if on:
            self.overlay = Overlay(self.cfg, lambda: self.engine.view)
            self.overlay.start()

    def _reset_overlay(self):
        self.cfg["overlay_x"] = None
        self._set("overlay_y", None)
        if self.overlay:
            self.overlay.place = True

    def _save_overlay_changes(self):
        """After the overlay was moved or resized with the mouse."""
        if self.overlay and self.overlay.changed.is_set():
            self.overlay.changed.clear()
            self._set("overlay_size", self.cfg["overlay_size"])
            self.boxes["overlay_size"].set(f"{self.cfg['overlay_size']:g}")

    def _push(self, key):
        self.note = "Go to the game's control settings now. The key is pressed after 5 seconds."
        self.engine.ask("push", key)

    def _learn(self, name):
        self._show_names()
        self.waiting = name
        self.root.focus_set()       # so that Space does not press "Change" again
        self.labels[name].configure(text="Press firmly, then release..." if name == "brake_pedal"
                                    else "Press it fully, then release..." if name in PEDALS
                                    else "Press a key..." if name in KEYS
                                    else "Press a button or key...")
        self.note = ("Start with your foot off. You have 5 seconds. Do not move the wheel "
                     "or other pedals." if name in PEDALS else "")
        if name == "brake_pedal":
            self.note += " Press the brake as firmly as in normal driving."
        self.engine.ask("learn", name)

    def _clear(self, name):
        self.waiting = None
        self.engine.ask("learn", None)
        self._set(name, None)
        self.engine.ask("output")
        self._show_names()

    def _show_names(self):
        for name in BUTTON_TEXT:
            self.labels[name].configure(text=button_name(self.cfg["buttons"][name]))
        for name in PEDALS:
            pedal = self.cfg[name]
            self.labels[name].configure(
                text=f"Device {pedal['device'].split('#')[0]}: axis {pedal['axis']}"
                if pedal else "not set")
        for key, (setting, _) in KEYS.items():
            self.labels[key].configure(text=key_name(self.cfg[setting]))

    def _finish_learning(self, name, result):
        if name == self.waiting:
            self.waiting = None
        if (name == "pedal" and not self.cfg["braking"]
                and same_axis(self.cfg, name, result) == "brake_pedal"):
            self._set("brake_pedal", None)      # an old setting that is not visible now
        if not result:
            self.note = "Nothing was detected, so the old setting stays."
        elif name in PEDALS and same_axis(self.cfg, name, result):
            other = PEDALS[same_axis(self.cfg, name, result)]
            self.note = f"\"{other}\" already uses this axis, so the old setting stays."
        elif name in KEYS and any(result == self.cfg[setting] for key, (setting, _) in
                                  KEYS.items() if key != name):
            self.note = "The throttle and the brake need different keys, so the old one stays."
        elif name in BUTTON_TEXT:
            self._set("buttons", {**self.cfg["buttons"], name: result})
        else:
            self._set(name if name in PEDALS else KEYS[name][0], result)
            self.engine.ask("output")
        if not self.waiting:
            self._show_names()

    def _refresh(self):
        while not self.engine.results.empty():
            self._finish_learning(*self.engine.results.get())
        self._save_overlay_changes()
        v = self.engine.view
        if v["active"] and v["paused"]:
            state, colour = f"PAUSED  {v['target']:.0f} km/h", "#b36b00"
        elif v["speed"] is None:
            state, colour = "Waiting for a game", "#666666"
        elif v["active"]:
            state, colour = f"ON  {v['target']:.0f} km/h", "#11803a"
        else:
            state, colour = "OFF", "#333333"
        if v["active"] and v["driver"] and not v["paused"]:
            state += "  (your pedal)"
        self.state.configure(text=state, foreground=colour)
        parts = []
        if v["speed"] is not None:
            parts.append(f"Speed {v['speed']:.0f} km/h")
        parts.append(f"{v['devices']} USB devices")
        for name, text in (("pedal", "Throttle"), ("brake_pedal", "Brake")):
            if self.cfg[name] and (name == "pedal" or self.cfg["braking"]):
                level = v["levels"].get(name)
                parts.append(f"{text} not connected" if level is None else
                             f"{text} {level * 100:.0f}%")
        if v["message"]:
            parts.append(v["message"])
        hint = self.engine.error or self.note
        if not hint and not self.cfg["pedal"] and not v["brake_problem"]:
            hint = "Set \"My throttle pedal\" below, so your pedal can take over."
        lines = ["   |   ".join(parts), hint, v["brake_problem"], self.problem,
                 self.overlay.error if self.overlay else ""]
        if v["game"]:
            name = v["game"]["name"] + ("" if v["game"]["tested"] else " (untested)")
            lines.insert(0, f"Game: {name}" if v["seen"] else
                         f"Found data for {name}, but its window was not in front yet")
        self.detail.configure(text="\n".join(lines).rstrip())
        player = self.engine.player
        self.sound_note.configure(text=f"Last sound of this app: {player.played}\n"
                                       f"Last sound that was kept silent: {player.muted}")
        other = self.watcher.found
        if other:
            self.warning.configure(text=(
                "Another cruise control is running. Close it, because it also presses the "
                f"throttle key and makes its own sounds. ({other})"))
            self.warning.pack(anchor="w", pady=(4, 0))
        else:
            self.warning.pack_forget()
        self.root.after(100, self._refresh)

    def close(self):
        self.engine.stop()      # releases the throttle
        self.watcher.stopping.set()
        if self.overlay:
            self.overlay.stop()
        self._save_overlay_changes()
        self.root.destroy()


def main():
    if sys.platform != "win32":
        raise SystemExit("This app needs Windows.")
    import tkinter as tk
    from tkinter import messagebox
    try:
        C.WinDLL("shcore").SetProcessDpiAwareness(1)    # sharp text
    except OSError:
        pass
    root = tk.Tk()
    root.withdraw()
    kernel = C.WinDLL("kernel32", use_last_error=True)
    # The second name belongs to the first version. Two copies would press the same key.
    for name in ("sim_cruise_control", "evo_cruise_control"):
        kernel.CreateMutexW(None, 0, "Local\\" + name)     # freed when the app ends
        # 183 = it exists. 5 = it exists, but that copy runs as administrator.
        if C.get_last_error() in (183, 5):
            messagebox.showinfo(APP_NAME, "It is already running.")
            return
    try:
        cfg, problem = load_config()
        games, games_problem = load_games()
        problem = "\n".join(filter(None, (problem, games_problem)))
        if not cfg["notice_accepted"]:
            if not messagebox.askyesno(APP_NAME, NOTICE, icon="warning", default="no"):
                return
            cfg["notice_accepted"] = True
            try:
                save_config(cfg)
            except OSError as error:
                problem += f"\nCould not save the settings: {error}"
        keep_timer_accurate()
        App(root, cfg, games, problem.strip())
        root.deiconify()
    except Exception as error:
        messagebox.showerror(APP_NAME, f"Could not start: {error}")
        return
    root.mainloop()
