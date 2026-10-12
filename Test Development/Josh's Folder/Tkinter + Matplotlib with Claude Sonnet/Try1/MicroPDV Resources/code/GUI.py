"""User-level GUI: what each screen looks like and how the user interacts with it.

Screens (all colors, sizes, labels and feature switches come from settings.json):
  - LogoScreen          first screen: logos, Settings, Start and the Verbose Terminal checkbox
  - ControlScreen       sliders, jog buttons, camera feed, Center/Align and the rest of the controls
  - SettingsScreen      pop-up placeholder ("Settings set here")
  - ExplainControlsScreen  pop-up placeholder ("Explain controls here")

The GUI never talks to hardware: it calls the AppController and displays what the controller reports.
Reusable widgets (buttons, sliders, checkbox, camera view) live in GUI_utils.py.
"""
from __future__ import annotations

import sys
import tkinter as tk
import traceback

import GUI_utils as gu
import settings_utils as su


# ----------------------------------------------------------------------------- pop-up screens
class InfoScreen(gu.PopupWindow):
    """Pop-up with one line of text and a Close button."""

    def __init__(self, app: "MicroPDVApp", title_key: str, body_key: str, on_close):
        theme, labels = app.theme, app.labels
        window = app.settings.get("visuals.windows.popup")
        super().__init__(app.root, theme, labels[title_key], window["width"], window["height"], on_close=on_close)
        tk.Label(self.body, text=labels[body_key], font=theme.font("message"), fg=theme.color("text"),
                 bg=theme.color("background")).pack(expand=True)
        self.close_button = gu.RoundedButton(self.body, theme, text=labels["close"], style="secondary",
                                             width=140, height=44, command=self.close)
        self.close_button.pack(pady=(0, theme.px(24)))


class SettingsScreen(InfoScreen):
    def __init__(self, app, on_close):
        super().__init__(app, "settings_screen_title", "settings_screen_body", on_close)


class ExplainControlsScreen(InfoScreen):
    def __init__(self, app, on_close):
        super().__init__(app, "explain_screen_title", "explain_screen_body", on_close)


# ----------------------------------------------------------------------------- main screens
class Screen(tk.Frame):
    """Base for the full-window screens: themed background with an accent border."""

    def __init__(self, app: "MicroPDVApp"):
        theme = app.theme
        super().__init__(app.root, bg=theme.color("background"), highlightthickness=theme.metric("border_width"),
                         highlightbackground=theme.color("border"), highlightcolor=theme.color("border"))
        self.app = app
        self.theme = theme

    def refresh(self) -> None:
        """Called on every GUI tick (main thread) to show the newest controller data."""

    def on_task_finished(self, payload: dict) -> None:
        """Called when a background task (connect, center, align, ...) finishes."""

    def add_logos(self, parent: tk.Misc, size_name: str, **pack_options) -> None:
        """Pack the logos (or their titles if an image cannot be loaded) into ``parent``."""
        for key in self.app.logo_keys:
            image = self.app.logo_image(key, size_name)
            if image is not None:
                label = tk.Label(parent, image=image, bg=self.theme.color("background"), bd=0)
            else:
                label = tk.Label(parent, text=self.app.settings.get(f"visuals.logos.{key}.title"),
                                 font=self.theme.font("heading"), fg=self.theme.color("text"),
                                 bg=self.theme.color("background"))
            label.pack(**pack_options)


class LogoScreen(Screen):
    """Start screen: logos, application title, Settings, Start and Verbose Terminal."""

    def __init__(self, app):
        super().__init__(app)
        theme, labels, features = self.theme, app.labels, app.features
        background = theme.color("background")

        bottom = tk.Frame(self, bg=background)
        bottom.pack(side="bottom", pady=theme.px(34))
        if features["settings_button"]:
            self.settings_button = gu.RoundedButton(bottom, theme, text=labels["settings"], style="secondary",
                                                    width=190, height=60, command=app.open_settings)
            self.settings_button.pack(side="left", padx=theme.px(14))
        self.start_button = gu.RoundedButton(bottom, theme, text=labels["start"], style="success",
                                             font="button_large", width=230, height=60, command=app.start)
        self.start_button.pack(side="left", padx=theme.px(14))
        if features["verbose_checkbox"]:
            self.verbose_checkbox = gu.ThemedCheckbox(bottom, theme, labels["verbose_terminal"], app.verbose_var)
            self.verbose_checkbox.pack(side="left", padx=theme.px(14))

        middle = tk.Frame(self, bg=background)
        middle.pack(expand=True)
        self.add_logos(middle, "logo_screen", pady=theme.px(14))
        tk.Label(middle, text=app.settings.get("app.title"), font=theme.font("title"), fg=theme.color("text"),
                 bg=background).pack(pady=(theme.px(18), 0))
        tk.Label(middle, text=app.settings.get("app.subtitle"), font=theme.font("subtitle"),
                 fg=theme.color("text_muted"), bg=background).pack()


class ControlScreen(Screen):
    """Main control screen: axis sliders and jog buttons, camera feed and the action buttons."""

    def __init__(self, app):
        super().__init__(app)
        theme, features = self.theme, app.features
        self.controller = app.controller
        self.rows: list[gu.AxisRow] = []
        self.camera: gu.CameraView | None = None
        self.test_button = self.center_button = self.align_button = None
        self.verbose_checkbox = self.power_button = None
        self._task: str | None = None
        self._frame_version = -1

        padding = theme.metric("screen_padding")
        body = tk.Frame(self, bg=theme.color("background"))
        body.pack(fill="both", expand=True, padx=padding, pady=padding)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=11, uniform="main")
        body.grid_columnconfigure(1, weight=9, uniform="main")
        self._build_axes(body)
        self._build_right_panel(body)
        self._build_bottom_bar(body)

        self._busy_buttons = {
            kind: (button, idle_key, busy_key)
            for kind, button, idle_key, busy_key in (
                ("center", self.center_button, "center", "center_busy"),
                ("align", self.align_button, "align", "align_busy"),
            ) if button is not None
        }
        self._task_buttons = [b for b in (self.center_button, self.align_button, self.test_button) if b is not None]

    # -- layout
    def _build_axes(self, body: tk.Frame) -> None:
        theme, labels = self.theme, self.app.labels
        background, gap = theme.color("background"), theme.metric("gap")
        panel = tk.Frame(body, bg=background)
        panel.grid(row=0, column=0, sticky="nsew", padx=(0, gap))
        panel.grid_columnconfigure(0, weight=1)
        commit_delay = self.app.settings.get("gui.slider_commit_delay_ms")
        settle = self.app.settings.get("gui.slider_settle_s")
        axes = self.controller.axes
        for index, axis in enumerate(axes):
            panel.grid_rowconfigure(index, weight=1, uniform="axis", minsize=theme.px(64))
            self.rows.append(gu.AxisRow(panel, index, theme, axis, self._on_slide, self._on_jog, commit_delay, settle))
        caption = dict(font=theme.font("caption"), fg=theme.color("text_muted"), bg=background)
        tk.Label(panel, text=labels["slide_caption"], **caption).grid(row=len(axes), column=0, pady=(gap, 0))
        tk.Label(panel, text=labels["jog_caption"], **caption).grid(row=len(axes), column=2, columnspan=4, pady=(gap, 0))

    def _build_right_panel(self, body: tk.Frame) -> None:
        theme, labels, features = self.theme, self.app.labels, self.app.features
        background, gap = theme.color("background"), theme.metric("gap")
        panel = tk.Frame(body, bg=background)
        panel.grid(row=0, column=1, sticky="nsew")
        panel.grid_rowconfigure(0, weight=1)
        panel.grid_columnconfigure(0, weight=1)
        if features["camera_feed"]:
            camera = self.app.settings.get("gui.camera")
            self.camera = gu.CameraView(panel, theme, labels["camera_placeholder"], tuple(camera["blank_frame_size"]),
                                        camera["placeholder_font_size"])
            self.camera.grid(row=0, column=0, sticky="nsew", pady=(0, gap))
        footer = tk.Frame(panel, bg=background)
        footer.grid(row=1, column=0, sticky="ew")
        footer.grid_columnconfigure(0, weight=1)
        if features["compact_logos"]:
            logos = tk.Frame(footer, bg=background)
            logos.grid(row=0, column=0, sticky="w")
            self.add_logos(logos, "control_screen", side="top", anchor="w", pady=theme.px(3))
        if features["test_connections"]:
            self.test_button = gu.RoundedButton(footer, theme, text=labels["test_connections"], style="info",
                                                width=210, height=52, command=self._on_test_connections)
            self.test_button.grid(row=0, column=1, sticky="e")

    def _build_bottom_bar(self, body: tk.Frame) -> None:
        theme, labels, features = self.theme, self.app.labels, self.app.features
        background, gap = theme.color("background"), theme.metric("gap")
        bar = tk.Frame(body, bg=background)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(gap * 2, 0))
        for column, weight in enumerate((6, 6, 4, 5, 4)):
            bar.grid_columnconfigure(column, weight=weight, uniform="bar")
        bar.grid_rowconfigure(0, weight=1)
        if features["center_button"]:
            self.center_button = gu.RoundedButton(bar, theme, text=labels["center"], style="primary",
                                                  font="button_large", width=200, height=96, command=self._on_center)
            self.center_button.grid(row=0, column=0, sticky="nsew", padx=(0, gap))
        if features["align_button"]:
            self.align_button = gu.RoundedButton(bar, theme, text=labels["align"], style="primary",
                                                 font="button_large", width=200, height=96, command=self._on_align)
            self.align_button.grid(row=0, column=1, sticky="nsew", padx=(0, gap))
        stack = tk.Frame(bar, bg=background)
        stack.grid(row=0, column=2, sticky="nsew", padx=(0, gap))
        stack.grid_columnconfigure(0, weight=1)
        stack_row = 0
        for feature, key, handler in (("explain_controls_button", "explain_controls", self.app.open_explain_controls),
                                      ("settings_button", "settings", self.app.open_settings)):
            if features[feature]:
                stack.grid_rowconfigure(stack_row, weight=1, uniform="stack")
                gu.RoundedButton(stack, theme, text=labels[key], style="secondary", width=130, height=44,
                                 command=handler).grid(row=stack_row, column=0, sticky="nsew",
                                                       pady=(0 if stack_row == 0 else gap // 2, 0))
                stack_row += 1
        if features["verbose_checkbox"]:
            self.verbose_checkbox = gu.ThemedCheckbox(bar, theme, labels["verbose_terminal"], self.app.verbose_var)
            self.verbose_checkbox.grid(row=0, column=3, sticky="w", padx=(gap, 0))
        if features["power_off_button"]:
            self.power_button = gu.RoundedButton(bar, theme, text=labels["power_off"], style="danger",
                                                 font="button_large", width=130, height=96, command=self.app.power_off)
            self.power_button.grid(row=0, column=4, sticky="nsew", padx=(gap, 0))

    # -- user input (every handler reports to the terminal, then asks the controller to act)
    def _on_slide(self, axis, value: float) -> None:
        self.app.reporter.report(f"Slider {axis.label} set to {axis.format_amount(value, signed=False)}", "GUI")
        self.controller.move_axis_to(axis.id, value)

    def _on_jog(self, axis, delta: float, kind: str) -> None:
        self.app.reporter.report(f"Jog {axis.label} {kind} step {axis.format_amount(delta)}", "GUI")
        self.controller.jog_axis(axis.id, delta)

    def _on_center(self) -> None:
        self.app.reporter.report("CENTER pressed", "GUI")
        self.controller.center()

    def _on_align(self) -> None:
        self.app.reporter.report("ALIGN pressed", "GUI")
        self.controller.align()

    def _on_test_connections(self) -> None:
        self.app.reporter.report("Test Connections pressed", "GUI")
        self.controller.test_connections()

    # -- live updates
    def refresh(self) -> None:
        self._show_busy(self.controller.active_task)
        positions = self.controller.latest_positions()
        for row in self.rows:
            row.show_position(positions.get(row.axis.id))
        if self.camera is not None:
            frame, version = self.controller.latest_frame()
            if version != self._frame_version:
                self._frame_version = version
                self.camera.update_frame(frame)

    def _show_busy(self, task: str | None) -> None:
        """While a task runs, grey out the axis controls and task buttons (Power Off stays active)."""
        if task == self._task:
            return
        self._task = task
        for row in self.rows:
            row.set_enabled(task is None)
        for button in self._task_buttons:
            button.set_enabled(task is None)
        labels = self.app.labels
        for kind, (button, idle_key, busy_key) in self._busy_buttons.items():
            button.set_text(labels[busy_key if task == kind else idle_key])

    def on_task_finished(self, payload: dict) -> None:
        if payload["task"] == "test_connections" and self.test_button is not None:
            results = payload["result"] or {}
            healthy = payload["ok"] and bool(results) and all(results.values())
            self.test_button.flash("success" if healthy else "danger", self.app.settings.get("gui.connection_flash_ms"))


# ----------------------------------------------------------------------------- application
class MicroPDVApp:
    """Owns the Tk root, switches screens and relays user actions to the controller."""

    SCREENS = {"logo_screen": LogoScreen, "control_screen": ControlScreen}

    def __init__(self, settings, controller, reporter):
        gu.enable_high_dpi()  # must happen before the first Tk window exists
        self.settings = settings
        self.controller = controller
        self.reporter = reporter
        self.labels = settings.get("gui.labels")
        self.features = settings.get("gui.features")
        self.logo_keys = list(settings.get("visuals.logos"))
        self.refresh_ms = settings.get("gui.refresh_ms")

        self.root = tk.Tk()
        self.root.withdraw()
        self.theme = gu.Theme(self.root, settings.get("visuals"))
        gu.ensure_visual_assets(settings, reporter)
        self.root.title(settings.get("app.title"))
        self.root.configure(bg=self.theme.color("background"))
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)
        self.root.report_callback_exception = self._on_callback_exception
        self._set_icon()

        self.verbose_var = tk.BooleanVar(master=self.root, value=reporter.enabled)
        self.verbose_var.trace_add("write", self._on_verbose_toggled)

        self.screen: Screen | None = None
        self.screen_name: str | None = None
        self._popups: dict[str, gu.PopupWindow] = {}
        self._logo_cache: dict[tuple[str, str], tk.PhotoImage | None] = {}
        self._pump_id = None
        self._closed = False

    # -- lifecycle
    def run(self) -> None:
        """Show the logo screen and run the Tk event loop until the application closes."""
        self.show_screen("logo_screen")
        self.root.deiconify()
        self._pump_id = self.root.after(self.refresh_ms, self._pump)
        self.root.mainloop()

    def start(self) -> None:
        """Start button: connect hardware, then swap the logo screen for the control screen."""
        self.reporter.report("Start pressed: connecting hardware and opening the Controls screen", "GUI")
        self.controller.start()
        self.show_screen("control_screen")

    def power_off(self, confirm: bool | None = None) -> None:
        """Power Off button: ask for confirmation (unless disabled in settings), then shut everything down."""
        self.reporter.report("Power Off pressed", "GUI")
        needs_confirmation = self.settings.get("app.confirm_power_off") if confirm is None else confirm
        if needs_confirmation:
            labels = self.labels
            window = self.settings.get("visuals.windows.popup")
            self._open_popup("confirm", lambda on_close: gu.ConfirmPopup(
                self.root, self.theme, labels["confirm_title"], labels["confirm_power_off"], labels["yes"],
                labels["no"], self.shutdown, window["width"], window["height"], on_close=on_close))
        else:
            self.shutdown()

    def shutdown(self) -> None:
        """Stop the controller's threads and hardware, then close the window."""
        if self._closed:
            return
        self._closed = True
        self.reporter.report("Closing application", "GUI")
        if self._pump_id is not None:
            self.root.after_cancel(self._pump_id)
            self._pump_id = None
        self.controller.shutdown()
        self.root.destroy()

    # -- screens and pop-ups
    def show_screen(self, name: str) -> None:
        """Replace the current screen and resize/center the window for the new one."""
        if self.screen is not None:
            self.screen.destroy()
        window = self.settings.get(f"visuals.windows.{name}")
        theme = self.theme
        width, height = gu.center_window(self.root, theme.px(window["width"]), theme.px(window["height"]))
        self.root.minsize(min(theme.px(window["min_width"]), width), min(theme.px(window["min_height"]), height))
        self.screen = self.SCREENS[name](self)
        self.screen_name = name
        margin = theme.metric("screen_margin")
        self.screen.pack(fill="both", expand=True, padx=margin, pady=margin)

    def open_settings(self) -> None:
        self.reporter.report("Settings pressed: opening the Settings screen", "GUI")
        self._open_popup("settings", lambda on_close: SettingsScreen(self, on_close))

    def open_explain_controls(self) -> None:
        self.reporter.report("Explain Controls pressed: opening the Explain Controls screen", "GUI")
        self._open_popup("explain", lambda on_close: ExplainControlsScreen(self, on_close))

    def _open_popup(self, key: str, factory) -> None:
        popup = self._popups.get(key)
        if popup is None or not popup.winfo_exists():
            popup = self._popups[key] = factory(lambda: self._popups.pop(key, None))
        popup.show()

    # -- assets
    def logo_image(self, key: str, size_name: str) -> tk.PhotoImage | None:
        """Logo scaled for the given screen (cached so Tk keeps the image alive)."""
        cache_key = (key, size_name)
        if cache_key not in self._logo_cache:
            size = self.settings.get(f"visuals.logo_sizes.{size_name}")
            path = su.visual_path(self.settings.get(f"visuals.logos.{key}.file"))
            self._logo_cache[cache_key] = gu.load_logo_photo(
                self.root, path, self.theme.px(size["max_width"]), self.theme.px(size["max_height"]),
                self.theme.color("background"))
        return self._logo_cache[cache_key]

    def _set_icon(self) -> None:
        path = su.visual_path(self.settings.get("visuals.icon"))
        try:
            self._icon = tk.PhotoImage(master=self.root, file=str(path))
            self.root.iconphoto(True, self._icon)
        except tk.TclError:
            self.reporter.error(f"Could not load the window icon: {path.name}", "GUI")

    # -- internals
    def _on_verbose_toggled(self, *_args) -> None:
        self.controller.set_verbose(self.verbose_var.get())

    def _pump(self) -> None:
        """Main-thread timer: handle controller events and refresh the visible screen."""
        self._pump_id = None
        if self._closed:
            return
        try:
            for event in self.controller.drain_events():
                if event.name == "task_finished" and self.screen is not None:
                    self.screen.on_task_finished(event.payload)
            if self.screen is not None:
                self.screen.refresh()
        except Exception:
            self._on_callback_exception(*sys.exc_info())
        finally:
            if not self._closed:
                self._pump_id = self.root.after(self.refresh_ms, self._pump)

    def _on_callback_exception(self, exc_type, exc_value, exc_tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        self.reporter.error(f"Unhandled GUI error:\n{text}", "GUI")
