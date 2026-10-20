"""Main window: holds the start, controls and settings screens and the menu bar."""
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QStackedWidget

from screens.controls_screen import ControlsScreen
from screens.settings_screen import SettingsScreen
from screens.start_screen import StartScreen


class MainWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setWindowTitle("MicroPDV Auto Alignment")
        self.resize(1200, 780)
        self.setMinimumSize(1000, 680)
        self._apply_style()

        self.start_screen = StartScreen(controller)
        self.controls_screen = ControlsScreen(controller)
        self.settings_screen = SettingsScreen(controller)
        self.stack = QStackedWidget()
        for screen in (self.start_screen, self.controls_screen, self.settings_screen):
            self.stack.addWidget(screen)
        self.setCentralWidget(self.stack)
        self._return_screen = self.start_screen

        self.start_screen.start_requested.connect(self._start_session)
        self.start_screen.settings_requested.connect(self._show_settings)
        self.start_screen.quit_requested.connect(self.close)
        self.settings_screen.back_requested.connect(lambda: self.stack.setCurrentWidget(self._return_screen))
        controller.hardware_error.connect(
            lambda message: QMessageBox.warning(self, "Hardware problem", message, QMessageBox.Ok))

        menu = self.menuBar().addMenu("Menu")
        for text, handler in (("Settings…", self._show_settings),
                              ("Back to start screen", self._back_to_start),
                              ("Quit", self.close)):
            action = QAction(text, self)
            action.triggered.connect(handler)
            menu.addAction(action)

    def _apply_style(self):
        c = self.controller.settings.get("colors")
        self.setStyleSheet(
            f"QMainWindow, QWidget {{ background: {c['window_bg']}; color: {c['text']}; }}"
            f"QPushButton {{ background: {c['button_bg']}; border: 1px solid {c['button_border']}; padding: 4px; }}"
            f"QPushButton:pressed, QPushButton:checked {{ background: #cfcfcf; border: 2px solid black; }}"
            f"QPushButton:disabled {{ color: #999999; }}"
        )

    def _start_session(self, project):
        ok, message = self.controller.start_session(project)
        if not ok:
            QMessageBox.critical(self, "Could not start", message, QMessageBox.Ok)
            return
        self.controls_screen.on_session_started()
        self.stack.setCurrentWidget(self.controls_screen)

    def _show_settings(self):
        self._return_screen = self.stack.currentWidget()
        if self._return_screen is self.settings_screen:
            return
        self.stack.setCurrentWidget(self.settings_screen)

    def _back_to_start(self):
        self.controller.end_session()
        self.stack.setCurrentWidget(self.start_screen)

    def closeEvent(self, event):
        self.controller.shutdown()
        super().closeEvent(event)
        QApplication.quit()
