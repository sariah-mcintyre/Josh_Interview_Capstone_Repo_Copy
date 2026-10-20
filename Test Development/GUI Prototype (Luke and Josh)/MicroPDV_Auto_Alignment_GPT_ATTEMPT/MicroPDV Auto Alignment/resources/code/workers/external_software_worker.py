"""Worker shell for non-blocking interaction with third-party software/DLLs."""
from PySide6.QtCore import QObject, Signal, Slot

class ExternalSoftwareWorker(QObject):
    completed = Signal(str, object)
    failed = Signal(str, str)

    @Slot(str, object)
    def execute(self, command, payload=None):
        try:
            # TODO: call vendor SDK/DLL here. Keep blocking vendor calls off the GUI thread.
            result = {"status": "placeholder", "command": command, "payload": payload}
            self.completed.emit(command, result)
        except Exception as exc:
            self.failed.emit(command, str(exc))
