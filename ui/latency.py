"""Monotonic time from the user action to the first visible answer text."""
import time
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QLabel, QSizePolicy


class LatencyLabel(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setAccessibleName("Time to first answer text")
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.refresh)
        self.reset()

    def reset(self):
        self.timer.stop()
        self.started = None
        self.seconds = None
        self.failed = False
        self.hide()

    def begin(self):
        if self.timer.isActive():
            return
        self.started = time.monotonic()
        self.seconds = None
        self.failed = False
        self.show()
        self.timer.start()
        self.refresh()

    def first_text(self):
        if self.timer.isActive():
            self.seconds = time.monotonic() - self.started
            self.timer.stop()
            self.refresh()

    def fail(self):
        self.timer.stop()
        self.failed = True
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def refresh(self):
        if self.started is None:
            return
        elapsed = self.seconds if self.seconds is not None else time.monotonic() - self.started
        if self.failed:
            label, color = ("Interrupted" if self.seconds is not None else "Failed"), "#ff939d"
        elif self.seconds is None:
            label, color = ("Waiting", "#c1d4df") if elapsed < 4 else ("Slow", "#ff939d")
        elif elapsed <= 1.5:
            label, color = "Fast", "#74edb6"
        elif elapsed < 4:
            label, color = "Moderate", "#ffcf77"
        else:
            label, color = "Slow", "#ff939d"
        value = f"{elapsed:.1f}s"
        if self.failed and self.seconds is None:
            value = ""
        if self.width() >= 195 and self.seconds is not None:
            caption = f"First text  ·  {value}  ·  {label}"
        elif self.width() >= 116:
            caption = f"{label}  {value}"
        else:
            caption = value or "Error"
        self.setText("●  " + caption)
        self.setAccessibleDescription(f"{label} {value}")
        if self.property("tone") != color:
            self.setProperty("tone", color)
            self.setStyleSheet(f"color:{color}; font-size:12px; font-weight:600;")
