"""GUI.py - the user level interface: what each screen looks like and how the screens flow.

Screens: LogoScreen (first), ControlScreen (after Start), InfoScreen (Settings and
Explain Controls placeholders). Widgets come from GUI_utils.py, every request goes to
the AppController, and every user input is reported to the verbose terminal.
"""
from __future__ import annotations

import signal

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

import GUI_utils as gu


def _logged_button(settings, logger, name: str, message: str, action) -> QPushButton | None:
    """Create a settings-controlled button that reports `message` to the terminal, then runs `action`."""
    button = gu.make_button(settings, name)
    if button is None:
        return None

    def on_click() -> None:
        logger.info("GUI", message)
        action()

    button.clicked.connect(on_click)
    return button


def _centered_label(text: str, object_name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(object_name)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


class LogoScreen(gu.Screen):
    """First screen: logos, Settings, Start and the Verbose Terminal check box."""

    start_requested = Signal()
    settings_requested = Signal()
    verbose_toggled = Signal(bool)

    def __init__(self, settings, logger, verbose: bool):
        spec = settings.get("gui.screens.logo")
        super().__init__(settings, spec)
        logo_height = settings.get("visuals.sizes.logo_height_start")

        self.body.addStretch(2)
        for key in spec["logos"]:
            self.body.addWidget(gu.make_logo_label(settings, key, logo_height))
        self.body.addSpacing(10)
        self.body.addWidget(_centered_label(spec["title"], "Title"))
        self.body.addWidget(_centered_label(spec["subtitle"], "Subtitle"))
        self.body.addStretch(3)

        self.settings_button = _logged_button(settings, logger, "settings", "Settings button pressed",
                                              self.settings_requested.emit)
        self.start_button = _logged_button(settings, logger, "start", "Start button pressed",
                                           self.start_requested.emit)
        self.verbose_checkbox = gu.make_checkbox(settings, "verbose_terminal")
        if self.verbose_checkbox is not None:
            self.verbose_checkbox.setChecked(verbose)
            self.verbose_checkbox.toggled.connect(self.verbose_toggled.emit)

        row = QHBoxLayout()
        row.setSpacing(settings.get("visuals.sizes.spacing") * 2)
        row.addStretch(1)
        for widget in (self.settings_button, self.start_button, self.verbose_checkbox):
            if widget is not None:
                row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        self.body.addLayout(row)


class ControlScreen(gu.Screen):
    """Main screen: slide / jog controls with cur_pos readouts, camera feed and action buttons."""

    settings_requested = Signal()
    explain_requested = Signal()
    power_off_requested = Signal()
    verbose_toggled = Signal(bool)

    def __init__(self, settings, logger, controller):
        spec = settings.get("gui.screens.control")
        super().__init__(settings, spec)
        self.settings = settings
        self.log = logger
        self.controller = controller
        self.sizes = settings.get("visuals.sizes")
        self.axes = {axis["id"]: axis for axis in controller.axes}
        self.sliders: dict[str, gu.AxisSlider] = {}
        self.readouts: dict[str, gu.AxisReadout] = {}
        self.jog_buttons: dict[str, list[gu.JogButton]] = {}
        self.buttons: dict[str, QPushButton] = {}
        self.camera_view: gu.CameraView | None = None
        self.status_label: QLabel | None = None
        self.verbose_checkbox = None
        self._status_key = controller.status
        self._connections_text = settings.get("gui.status.connections_untested")
        self._power = controller.power

        top = QHBoxLayout()
        top.setSpacing(self.sizes["spacing"] * 2)
        top.addLayout(self._build_axis_panel(), 5)
        top.addLayout(self._build_right_panel(), 4)
        self.body.addLayout(top, 1)
        self.body.addLayout(self._build_bottom_bar())

        self._connect_controller()
        self._sync_from_controller()

    # ------------------------------------------------------------------ construction
    def _add_button(self, name: str, message: str, action) -> QPushButton | None:
        button = _logged_button(self.settings, self.log, name, message, action)
        if button is not None:
            self.buttons[name] = button
        return button

    def _build_axis_panel(self) -> QVBoxLayout:
        sliders_on = self.settings.control_enabled("axis_sliders")
        jog_on = self.settings.control_enabled("jog_buttons")
        grid = QGridLayout()
        grid.setHorizontalSpacing(self.sizes["spacing"])
        grid.setVerticalSpacing(self.sizes["spacing"] - 4)
        grid.setColumnStretch(0, 1)

        for row, axis in enumerate(self.controller.axes):
            if sliders_on:
                slider = gu.AxisSlider(axis, self.settings.get("gui.slider_commit_delay_ms"),
                                       self.sizes["slider_row_height"])
                slider.setMinimumWidth(self.sizes["slider_min_width"])
                slider.previewed.connect(self._on_slider_previewed)
                slider.committed.connect(self._on_slider_committed)
                self.sliders[axis["id"]] = slider
                grid.addWidget(slider, row, 0)
            readout = gu.AxisReadout(axis, self.sizes["readout_width"])
            self.readouts[axis["id"]] = readout
            grid.addWidget(readout, row, 1)
            if jog_on:
                grid.addLayout(self._build_jog_row(axis), row, 2)

        caption_row = len(self.controller.axes)
        if sliders_on:
            grid.addWidget(gu.make_caption(self.settings.get("gui.controls.axis_sliders.caption")), caption_row, 0)
        if jog_on:
            grid.addWidget(gu.make_caption(self.settings.get("gui.controls.jog_buttons.caption")), caption_row, 2)

        layout = QVBoxLayout()
        layout.addLayout(grid)
        layout.addStretch(1)
        return layout

    def _build_jog_row(self, axis: dict) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        color = self.settings.color("text")
        disabled_color = self.settings.color("text_disabled")
        buttons = []
        for spec in self.settings.get("gui.controls.jog_buttons.buttons"):
            delta = spec["direction"] * axis[spec["step"]]
            button = gu.JogButton(axis["id"], delta, spec["glyph"], self.sizes["jog_button"], color, disabled_color,
                                  f"{spec['tooltip']}: {delta:+g} {axis['unit']}")
            button.jog_requested.connect(self._on_jog)
            row.addWidget(button)
            buttons.append(button)
        self.jog_buttons[axis["id"]] = buttons
        return row

    def _build_right_panel(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(self.sizes["spacing"])

        if self.settings.control_enabled("camera_feed"):
            panel = QFrame()
            panel.setObjectName("CameraPanel")
            panel.setMinimumSize(self.sizes["camera_min_width"], self.sizes["camera_min_height"])
            panel_layout = QVBoxLayout(panel)
            inset = self.sizes["border_width"] + 4
            panel_layout.setContentsMargins(inset, inset, inset, inset)
            panel_layout.setSpacing(0)
            caption = QLabel(self.settings.get("gui.controls.camera_feed.caption"))
            caption.setObjectName("Caption")
            self.camera_view = gu.CameraView(self.settings.color("camera_background"))
            panel_layout.addWidget(caption)
            panel_layout.addWidget(self.camera_view, 1)
            layout.addWidget(panel, 1)

        status_row = QHBoxLayout()
        status_row.setSpacing(self.sizes["spacing"])
        if self.settings.control_enabled("status_readout"):
            self.status_label = QLabel()
            self.status_label.setObjectName("StatusText")
            status_row.addWidget(self.status_label, 1)
        else:
            status_row.addStretch(1)
        test_button = self._add_button("test_connections", "Test Connections button pressed",
                                       self.controller.test_connections)
        if test_button is not None:
            status_row.addWidget(test_button)
        layout.addLayout(status_row)

        if self.settings.control_enabled("compressed_logos"):
            logos = QHBoxLayout()
            logos.setSpacing(self.sizes["spacing"] * 2)
            logos.addStretch(1)
            for key in self.settings.get("gui.controls.compressed_logos.logos"):
                logos.addWidget(gu.make_logo_label(self.settings, key, self.sizes["logo_height_control"]))
            logos.addStretch(1)
            layout.addLayout(logos)
        return layout

    def _build_bottom_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(self.sizes["spacing"])

        for name, message, action in (
            ("center", "Center button pressed", self.controller.center),
            ("align", "Align button pressed", self.controller.align),
        ):
            button = self._add_button(name, message, action)
            if button is not None:
                bar.addWidget(button, 3)

        stack = QVBoxLayout()
        stack.setSpacing(self.sizes["spacing"])
        for name, message, action in (
            ("explain_controls", "Explain Controls button pressed", self.explain_requested.emit),
            ("settings", "Settings button pressed", self.settings_requested.emit),
        ):
            button = self._add_button(name, message, action)
            if button is not None:
                stack.addWidget(button)
        bar.addLayout(stack, 2)

        self.verbose_checkbox = gu.make_checkbox(self.settings, "verbose_terminal")
        if self.verbose_checkbox is not None:
            self.verbose_checkbox.toggled.connect(self.verbose_toggled.emit)
            bar.addWidget(self.verbose_checkbox, 0, Qt.AlignmentFlag.AlignVCenter)
        bar.addStretch(1)

        power_off = self._add_button("power_off", "Power Off button pressed", self.power_off_requested.emit)
        if power_off is not None:
            bar.addWidget(power_off, 2)
        return bar

    def _connect_controller(self) -> None:
        self.controller.position_changed.connect(self.on_position_changed)
        self.controller.frame_ready.connect(self.on_frame)
        self.controller.power_changed.connect(self.on_power)
        self.controller.connections_checked.connect(self.on_connections)
        self.controller.status_changed.connect(self.on_status)
        self.controller.busy_changed.connect(self.on_busy)

    def _sync_from_controller(self) -> None:
        for axis_id, value in self.controller.cur_pos.items():
            self.on_position_changed(axis_id, value)
        gu.set_checked_silently(self.verbose_checkbox, self.controller.verbose)
        self.on_busy(self.controller.is_busy)
        self._refresh_status()

    # ------------------------------------------------------------------ user input
    @Slot(str, float)
    def _on_slider_previewed(self, axis_id: str, value: float) -> None:
        self.readouts[axis_id].set_value(value)

    @Slot(str, float)
    def _on_slider_committed(self, axis_id: str, value: float) -> None:
        axis = self.axes[axis_id]
        self.log.info("GUI", f"Slider {axis['label']} released at {value:+g} {axis['unit']}")
        self.controller.move_axis_to(axis_id, value)

    @Slot(str, float)
    def _on_jog(self, axis_id: str, delta: float) -> None:
        axis = self.axes[axis_id]
        self.log.info("GUI", f"Jog {axis['label']} pressed: {delta:+g} {axis['unit']}")
        self.controller.jog_axis(axis_id, delta)

    # ------------------------------------------------------------------ updates from the controller
    @Slot(str, float)
    def on_position_changed(self, axis_id: str, value: float) -> None:
        if axis_id in self.readouts:
            self.readouts[axis_id].set_value(value)
        slider = self.sliders.get(axis_id)
        if slider is not None and not slider.is_dragging:
            slider.set_value(value)

    @Slot(object)
    def on_frame(self, frame) -> None:
        if self.camera_view is not None:
            self.camera_view.show_frame(frame)

    @Slot(float)
    def on_power(self, power: float) -> None:
        self._power = power
        self._refresh_status()

    @Slot(object)
    def on_connections(self, results: dict) -> None:
        text = self.settings.get("gui.status")
        failed = ", ".join(name for name, ok in results.items() if not ok)
        template = text["connections_failed"] if failed else text["connections_ok"]
        self._connections_text = template.format(ok=sum(results.values()), total=len(results), failed=failed)
        self._refresh_status()

    @Slot(str)
    def on_status(self, key: str) -> None:
        self._status_key = key
        self._refresh_status()

    @Slot(bool)
    def on_busy(self, busy: bool) -> None:
        """Lock the motion controls and long-task buttons while a long task runs."""
        for name in ("center", "align", "test_connections"):
            if name in self.buttons:
                self.buttons[name].setEnabled(not busy)
        for slider in self.sliders.values():
            slider.setEnabled(not busy)
        for buttons in self.jog_buttons.values():
            for button in buttons:
                button.setEnabled(not busy)

    def _refresh_status(self) -> None:
        if self.status_label is None:
            return
        text = self.settings.get("gui.status")
        self.status_label.setText("\n".join([
            f"{text['label']}: {text.get(self._status_key, self._status_key)}",
            f"{text['connections_label']}: {self._connections_text}",
            f"{text['power_label']}: {self._power:.3f} {self.controller.power_units}",
        ]))


class InfoScreen(gu.Screen):
    """Placeholder screen that only shows its message (Settings, Explain Controls)."""

    def __init__(self, settings, screen_name: str):
        spec = settings.get(f"gui.screens.{screen_name}")
        super().__init__(settings, spec)
        self.setWindowFlag(Qt.WindowType.Dialog, True)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.body.addWidget(_centered_label(spec["message"], "InfoMessage"), 1)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)


class MicroPDVApp:
    """Owns the QApplication and the screen flow: logo -> control, with dialogs on top."""

    def __init__(self, settings, logger, controller):
        self.settings = settings
        self.log = logger
        self.controller = controller
        self.app = gu.create_application(settings)
        self._signal_timer = QTimer()  # lets Python handle Ctrl+C while Qt runs its event loop

        self.logo_screen = LogoScreen(settings, logger, controller.verbose)
        self.control_screen = ControlScreen(settings, logger, controller)
        self.settings_screen = InfoScreen(settings, "settings")
        self.explain_screen = InfoScreen(settings, "explain_controls")
        self._active_screen = self.logo_screen

        for screen in (self.logo_screen, self.control_screen):
            screen.settings_requested.connect(self.show_settings)
            screen.verbose_toggled.connect(self.set_verbose)
        self.logo_screen.start_requested.connect(self.start_session)
        self.control_screen.explain_requested.connect(self.show_explain_controls)
        self.control_screen.power_off_requested.connect(self.power_off)

    def run(self) -> int:
        self.app.aboutToQuit.connect(self.controller.shutdown)
        signal.signal(signal.SIGINT, lambda *_: self.app.quit())
        self._signal_timer.timeout.connect(lambda: None)
        self._signal_timer.start(250)
        self.logo_screen.show()
        return self.app.exec()

    @Slot()
    def start_session(self) -> None:
        self.log.info("GUI", "Closing the logo screen and opening the control screen")
        self.controller.start()
        gu.center_on(self.control_screen, self.logo_screen)
        self.control_screen.show()
        self._active_screen = self.control_screen
        self.logo_screen.close()

    @Slot()
    def show_settings(self) -> None:
        self._show_dialog(self.settings_screen)

    @Slot()
    def show_explain_controls(self) -> None:
        self._show_dialog(self.explain_screen)

    @Slot(bool)
    def set_verbose(self, enabled: bool) -> None:
        self.controller.set_verbose(enabled)
        for screen in (self.logo_screen, self.control_screen):
            gu.set_checked_silently(screen.verbose_checkbox, enabled)

    @Slot()
    def power_off(self) -> None:
        self.controller.power_off()
        self.app.quit()

    def _show_dialog(self, dialog: InfoScreen) -> None:
        self.log.info("GUI", f"Opening screen: {dialog.windowTitle()}")
        gu.center_on(dialog, self._active_screen)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
