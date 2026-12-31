"""The window, and the start of the app."""
import ctypes as C
import sys
from contextlib import contextmanager
from pathlib import Path

from . import APP_NAME, __version__
from .config import (BRAKE_TUNING, BRAKING, CHOICES, DEFAULTS, KEYS, OVERLAY, PEDALS, SPEED,
                     THROTTLE, TUNING, load_config, same_axis, save_config)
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

GREY = "#666666"
RESET = "Reset to defaults"
NUMBERS = {**SPEED, **THROTTLE, **BRAKING, **TUNING, **BRAKE_TUNING, **OVERLAY}

BUTTON_TEXT = {"toggle": "On at current speed / off", "faster": "Faster",
               "slower": "Slower", "resume": "Resume last speed"}


def read_licences():
    """The build puts all licences into the .exe. From source, only the one of this app is there."""
    inside = getattr(sys, "_MEIPASS", None)
    file = (Path(inside) / "licences.txt" if inside
            else Path(__file__).resolve().parents[2] / "LICENSE")
    try:
        return file.read_text(encoding="utf-8")
    except OSError as problem:
        return f"Could not read the licences: {problem}"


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
        self.wide = round(root.winfo_fpixels("1i") / 96 * 700)      # pixels
        self.detail = ttk.Label(top, wraplength=self.wide)
        self.detail.pack(anchor="w")
        self.warning = ttk.Label(top, wraplength=self.wide, foreground="#b00020",
                                 font=("Segoe UI", 10, "bold"))

        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=12, pady=8)
        controls, behaviour, overlay, advanced = (ttk.Frame(tabs, padding=(12, 4, 12, 10))
                                                  for _ in range(4))
        for tab, text in ((controls, "Controls"), (behaviour, "Behaviour"), (overlay, "Overlay"),
                          (advanced, "Advanced")):
            tabs.add(tab, text=text)
            tab.columnconfigure(2, weight=1)        # the help texts

        self._heading(controls, "Buttons")
        for name, text in BUTTON_TEXT.items():
            self._learn_row(controls, name, text)
        self._heading(controls, "Pedals")
        self._learn_row(controls, "pedal", PEDALS["pedal"])
        with self._brake_rows(controls):
            self._learn_row(controls, "brake_pedal", PEDALS["brake_pedal"])
        self._help(controls, "The app needs your real pedals to notice when you take over. "
                             "Everything else comes from the game.")

        self._heading(behaviour, "Speed")
        self._number_rows(behaviour, SPEED)
        self._heading(behaviour, "Throttle")
        for name in ("pedal_action", "clutch_action"):
            self._choice_row(behaviour, name)
        self._number_rows(behaviour, THROTTLE)
        self._heading(behaviour, "Brakes")
        self._check_row(behaviour, "braking", "Slow down with the brakes (experimental)",
                        self._set_braking,
                        "Taps the brake key. It is not an emergency brake and sees no traffic.")
        with self._brake_rows(behaviour):
            self._number_rows(behaviour, BRAKING)
        self._heading(behaviour, "Sounds")
        self._check_row(behaviour, "sounds", "Play sounds", self._set_sounds,
                        "Short tones when it turns on, off, pauses or changes the speed.")

        self._heading(overlay, "Display over the game")
        self._check_row(overlay, "overlay", "Show overlay", self._show_overlay)
        self._check_row(overlay, "overlay_locked", "Lock position",
                        text="Mouse clicks go to the game. Hold Ctrl+Shift to move it.")
        self._check_row(overlay, "overlay_only_in_game", "Only while a game is in front",
                        text="Works when the position is locked.")
        self._number_rows(overlay, OVERLAY)
        ttk.Button(overlay, text="Reset position", command=self._reset_overlay).grid(
            columnspan=5, sticky="w", pady=(8, 4))
        self._help(overlay, "Drag the overlay with the mouse to move it. Run the game in "
                            "borderless window mode, or the overlay stays behind it.")

        self._heading(advanced, "Fine tuning")
        self._number_rows(advanced, TUNING)
        with self._brake_rows(advanced):
            self._heading(advanced, "Fine tuning: brakes")
            self._number_rows(advanced, BRAKE_TUNING)
        self.reset = ttk.Button(advanced, text=RESET, width=26, command=self._reset_tuning)
        self.reset.grid(columnspan=2, sticky="w", pady=(4, 2))
        self._help(advanced, "Only the fine tuning values. Buttons, pedals and keys stay.",
                   self.reset.grid_info()["row"])
        self._heading(advanced, "Keys")
        self._choice_row(advanced, "output")
        self._learn_row(advanced, "throttle_key", KEYS["throttle_key"][1])
        with self._brake_rows(advanced):
            self._learn_row(advanced, "brake_key", KEYS["brake_key"][1])
        row = ttk.Frame(advanced)
        row.grid(columnspan=5, sticky="w", pady=(4, 2))
        ttk.Label(row, text="Press it for the game in 5 s:").pack(side="left")
        for key, text in (("throttle_key", "Throttle"), ("brake_key", "Brake")):
            button = ttk.Button(row, text=text, command=lambda key=key: self._push(key))
            button.pack(side="left", padx=(6, 0))
        ttk.Label(row, text="Use this to bind the key in the settings of the game.",
                  foreground=GREY).pack(side="left", padx=(12, 0))
        self._heading(advanced, "Troubleshooting")
        self._check_row(advanced, "write_log", "Write cruise_log.csv",
                        text="Saves driving data next to the app while it is on.")
        row = ttk.Frame(advanced)
        row.grid(columnspan=5, sticky="w", pady=(4, 2))
        ttk.Button(row, text="Find devices again",
                   command=lambda: self.engine.ask("rescan")).pack(side="left")
        ttk.Button(row, text="Test sound", command=self._test_sound).pack(side="left", padx=6)
        ttk.Button(row, text="Licences", command=self._show_licences).pack(side="left")
        self.sound_note = ttk.Label(row, foreground=GREY)
        self.sound_note.pack(side="left", padx=(6, 0))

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

    # Columns of a tab: name, setting, help, and two for buttons.

    def _heading(self, tab, text):
        self.ttk.Label(tab, text=text, font=("Segoe UI", 10, "bold")).grid(
            columnspan=5, sticky="w", pady=(8, 2))

    def _help(self, tab, text, row=None):
        """A grey text, next to a setting or in its own row."""
        label = self.ttk.Label(tab, text=text, foreground=GREY, wraplength=self.wide)
        if row is None:
            label.grid(columnspan=5, sticky="w", pady=(4, 0))
        else:
            label.grid(row=row, column=2, columnspan=3, sticky="w", padx=(12, 0))
        return label

    def _row(self, tab, text):
        row = tab.grid_size()[1]
        self.ttk.Label(tab, text=text).grid(row=row, column=0, sticky="w", pady=2, padx=(0, 12))
        return row

    def _learn_row(self, tab, name, text):
        row = self._row(tab, text)
        self.labels[name] = self.ttk.Label(tab, width=30)
        self.labels[name].grid(row=row, column=1, columnspan=2, sticky="w")
        self.ttk.Button(tab, text="Change", command=lambda: self._learn(name)).grid(
            row=row, column=3, sticky="e")
        if name in PEDALS:
            self.ttk.Button(tab, text="Clear", command=lambda: self._clear(name)).grid(
                row=row, column=4, sticky="e", padx=(6, 0))

    def _choice_row(self, tab, name):
        text, options, help_text = CHOICES[name]
        row = self._row(tab, text)
        box = self.ttk.Combobox(tab, state="readonly", values=list(options.values()), width=24)
        box.set(options[self.cfg[name]])
        box.grid(row=row, column=1, sticky="w")
        self._help(tab, help_text, row)

        def changed(_event):
            self._set(name, list(options)[box.current()])
            if name == "output":
                self.engine.ask("output")
            box.selection_clear()
        box.bind("<<ComboboxSelected>>", changed)

    def _show_number(self, name):
        spec = NUMBERS[name]
        self.boxes[name].set(f"{self.cfg[name] * spec.scale:g}")

    def _number_rows(self, tab, specs):
        for name, spec in specs.items():
            self._number_row(tab, name, spec)

    def _number_row(self, tab, name, spec):
        row = self._row(tab, spec.text)
        frame = self.ttk.Frame(tab)
        frame.grid(row=row, column=1, sticky="w")
        box = self.boxes[name] = self.ttk.Spinbox(
            frame, from_=spec.low, to=spec.high, increment=spec.step, width=7)
        box.pack(side="left")
        self.ttk.Label(frame, text=spec.unit).pack(side="left", padx=(6, 0))
        self._help(tab, spec.help, row)
        self._show_number(name)

        def changed(_event=None):
            old = self.cfg[name]
            try:
                shown = float(box.get().replace(",", "."))
            except ValueError:
                shown = float("nan")
            if shown == shown and f"{shown:g}" != f"{old * spec.scale:g}":
                value = min(spec.high, max(spec.low, shown)) / spec.scale
                if value != old:
                    self._set(name, value)
                    if name in ("pulse_period_s", "brake_pulse_s"):
                        self.engine.ask("pulse")
            self._show_number(name)
        box.configure(command=changed)
        box.bind("<Return>", changed)
        box.bind("<FocusOut>", changed)
        box.bind("<MouseWheel>", lambda _: "break")

    def _check_row(self, tab, name, title, changed=None, text=""):
        value = self.checks[name] = self.tk.BooleanVar(value=self.cfg[name])
        changed = changed or (lambda on: self._set(name, on))
        row = tab.grid_size()[1]
        self.ttk.Checkbutton(tab, text=title, variable=value,
                             command=lambda: changed(value.get())).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=2)
        self._help(tab, text, row)

    def _reset_tuning(self):
        """The first click asks. A message box could make a sound of Windows."""
        question = "Sure? Click again to reset"
        if self.reset["text"] != question:
            self.reset.configure(text=question)
            self.root.after(4000, lambda: self.reset.configure(text=RESET))
            return
        self.reset.configure(text=RESET)
        names = [*TUNING, *BRAKE_TUNING]
        for name in names:
            self.cfg[name] = DEFAULTS[name]
        self._set("kp", DEFAULTS["kp"])     # saves all of them
        for name in names:
            self._show_number(name)
        self.engine.ask("pulse")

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

    def _show_licences(self):
        window = self.tk.Toplevel(self.root)
        window.title("Licences")
        bar = self.ttk.Scrollbar(window)
        bar.pack(side="right", fill="y")
        text = self.tk.Text(window, width=84, height=32, wrap="word", padx=12, pady=8,
                            font=("Segoe UI", 9), yscrollcommand=bar.set)
        text.pack(side="left", fill="both", expand=True)
        bar.configure(command=text.yview)
        text.insert("1.0", read_licences())
        text.configure(state="disabled")
        window.bind("<Escape>", lambda _: window.destroy())
        text.focus_set()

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
            self._show_number("overlay_size")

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
        lines = ["   |   ".join(parts), hint, self.problem,
                 self.overlay.error if self.overlay else ""]
        if v["game"]:
            name = v["game"]["name"] + ("" if v["game"]["tested"] else " (untested)")
            lines.insert(0, f"Game: {name}" if v["seen"] else
                         f"Found data for {name}, but its window was not in front yet")
        self.detail.configure(text="\n".join(filter(None, lines)))
        player = self.engine.player
        self.sound_note.configure(text=f"Last sound of this app: {player.played}\n"
                                       f"Last sound that was kept silent: {player.muted}")
        warnings = [v["brake_problem"]] if v["brake_problem"] else []
        if self.watcher.found:
            warnings.append(
                "Another cruise control is running. Close it, because it also presses the "
                f"throttle key and makes its own sounds. ({self.watcher.found})")
        if warnings:
            self.warning.configure(text="\n".join(warnings))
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
