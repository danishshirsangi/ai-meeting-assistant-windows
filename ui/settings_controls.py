"""Settings controls that stay inside the main window."""
from pathlib import Path
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QLinearGradient
from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QVBoxLayout, QWidget
from ui.window_chrome import icon


class KeyField(QLineEdit):
    def __init__(self):
        super().__init__()
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setAccessibleName("API key")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.saved_suffix = ""
        self.has_saved_key = False
        self.eye = self.addAction(icon("M2 12Q12 -3 22 12Q12 27 2 12ZM15 12a3 3 0 1 0-6 0a3 3 0 0 0 6 0"),
                                  QLineEdit.ActionPosition.TrailingPosition)
        self.eye.setText("Reveal last six characters")
        self.eye.setCheckable(True)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self.eye.setChecked(False))
        self.eye.toggled.connect(self.toggle_suffix)
        self.textChanged.connect(self._sync_eye)
        self.set_saved(None)

    def set_saved(self, key):
        self.eye.setChecked(False)
        self.clear()
        self.has_saved_key = bool(key)
        self.saved_suffix = key[-6:] if key and len(key) > 6 else ""
        self.setPlaceholderText("************" if key else "Enter API key")
        self._sync_eye()

    def _sync_eye(self, *_):
        self.eye.setChecked(False)
        self.eye.setEnabled(bool(self.text()) or self.has_saved_key)
        self._eye_icon(False)

    def _eye_icon(self, checked):
        path = "M2 12Q12 -3 22 12Q12 27 2 12ZM15 12a3 3 0 1 0-6 0a3 3 0 0 0 6 0"
        self.eye.setIcon(icon(path if checked else path + "M3 3L21 21"))
        self.eye.setText("Hide key suffix" if checked else "Reveal last six characters")

    def toggle_suffix(self, checked):
        self._eye_icon(checked)
        if checked and not (self.text() or self.has_saved_key):
            self.eye.setChecked(False)
            return
        if checked:
            self.timer.start(6000)
        else:
            self.timer.stop()
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.eye.isChecked() and (self.text() or self.has_saved_key):
            value = self.text()
            tail = (value[-6:] if len(value) > 6 else "") if value else self.saved_suffix
            painter = QPainter(self)
            rect = self.rect().adjusted(4, 4, -32, -4)
            painter.fillRect(rect, QColor("#1d282c"))
            painter.setPen(QColor("#effff8"))
            painter.drawText(rect.adjusted(5, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, "******" + tail)
            painter.end()

    def hideEvent(self, event):
        self.eye.setChecked(False)
        super().hideEvent(event)


class ResumeDrop(QFrame):
    selected = Signal(str)
    rejected = Signal(str)

    def __init__(self, button):
        super().__init__()
        self.setAcceptDrops(True)
        self.setObjectName("dropZone")
        self.setStyleSheet("""
            QFrame#dropZone {background:#18282b; border:2px dashed #48726b; border-radius:14px;}
            QFrame#dropZone[hovering="true"] {background:#204539; border-color:#72e1b1;}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 22, 16, 22)
        title = QLabel("Drop your resume here")
        title.setStyleSheet("font-size:17px; font-weight:600;")
        for control in (title, QLabel("PDF, DOCX, TXT or MD   ·   Up to 12 MB"), button):
            layout.addWidget(control, alignment=Qt.AlignmentFlag.AlignCenter)

    def highlight(self, active):
        self.setProperty("hovering", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event):
        if self.isEnabled() and event.mimeData().hasUrls():
            self.highlight(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.highlight(False)

    def dropEvent(self, event):
        self.highlight(False)
        urls = event.mimeData().urls()
        if not self.isEnabled():
            return
        if len(urls) != 1 or not urls[0].isLocalFile():
            self.rejected.emit("Drop one local file at a time.")
            return
        path = Path(urls[0].toLocalFile())
        if path.suffix.lower() not in {".pdf", ".docx", ".txt", ".md"} or not path.is_file():
            self.rejected.emit("Choose a PDF, DOCX, TXT or MD file.")
            return
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        self.selected.emit(str(path))


class AppearancePreview(QWidget):
    def __init__(self):
        super().__init__()
        self.amount = 50
        self.setMinimumHeight(174)
        self.setAccessibleName("Live overlay preview")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        gradient = QLinearGradient(0, 0, w, h)
        gradient.setColorAt(0, QColor("#355574"))
        gradient.setColorAt(1, QColor("#397765"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawRoundedRect(self.rect(), 12, 12)
        p.setBrush(QColor(255, 255, 255, 35))
        for i in range(6):
            p.drawRoundedRect(23, 18 + i * 25, int(w * (.74 if i % 2 else .59)), 8, 4, 4)
        width = min(480, w - 36)
        x, y = (w - width) // 2, (h - 106) // 2
        p.setBrush(QColor(0, 0, 0, round(255 * (1 - self.amount / 100))))
        p.drawRoundedRect(x, y, width, 106, 12, 12)
        p.setPen(QColor("#afffda"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        p.drawText(x + 17, y + 26, "●   Live answer")
        p.setPen(QColor("#ffffff"))
        p.setFont(QFont("Segoe UI", 11))
        p.drawText(x + 17, y + 38, width - 34, 64, Qt.TextFlag.TextWordWrap,
                   "I’d start with the slowest query and check how much data it scans.")
        p.end()
