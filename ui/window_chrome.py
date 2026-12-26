"""Translucent workspace chrome and application-wide tooltip suppression."""
from PySide6.QtCore import QObject, QEvent, Qt, QRect
from PySide6.QtGui import QIcon, QPixmap
from ui.latency import LatencyLabel
from PySide6.QtWidgets import QVBoxLayout, QWidget, QHBoxLayout, QLabel, QPushButton, QToolTip, QGridLayout, QSizePolicy, QToolButton


def background_alpha(active, amount):
    # A nonzero alpha preserves hit testing on Windows layered windows.
    return max(1, round(255 * (1 - max(0, min(100, amount)) / 100))) if active else 255


class NoTooltips(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.ToolTip:
            QToolTip.hideText()
            event.accept()
            return True
        return super().eventFilter(watched, event)


def icon(path, color="#e1f1f2", fill="none"):
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 24 24" '
            f'stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" '
            f'fill="{fill}"><path d="{path}"/></svg>')
    image = QPixmap()
    image.loadFromData(data.encode(), "SVG")
    return QIcon(image)


GLYPHS = {
    "resume": "M5 2h9l5 5v15H5ZM14 2v6h5M8 12h8M8 16h6",
    "key": "M14 11a6 6 0 1 0-2-3L3 17v4h4v-3h3v-3Z",
    "keys": "M2 5h20v14H2ZM6 9h1m4 0h1m4 0h1M6 12h1m4 0h1m4 0h1M8 15h8",
    "appearance": "M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20ZM12 2v20",
    "history": "M3 5v6h6M3 11a9 9 0 1 1 2 7M12 7v5l4 2",
    "refresh": "M3 5v6h6M3 11a9 9 0 1 1 2 7",
    "back": "M20 12H4l7-7M4 12l7 7",
    "ask": "M3 3l18 9-18 9 4-9ZM7 12h14",
}


def glyph(name):
    return icon(GLYPHS[name])


class TitleBar(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setObjectName("windowTitleBar")
        self.setStyleSheet("QWidget#windowTitleBar { background: transparent; }")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 3, 5, 3)
        row.setSpacing(4)
        self.status = QLabel("Ready")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setMinimumWidth(0)
        self.status.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.latency = LatencyLabel(self)
        info = QVBoxLayout()
        info.setSpacing(1)
        info.addWidget(self.status)
        info.addWidget(self.latency)
        row.addLayout(info, 5)

        captions = {"Workspace and resume": "History", "Screen capture protection": "Privacy",
                    "Minimize": "Min", "Maximize or restore window": "Max", "Close application": "Close"}
        def button(icon, name, callback):
            control = QToolButton()
            control.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            control.setText(captions.get(name, name))
            control.setIcon(icon)
            control.setObjectName("tool")
            control.setFixedHeight(46)
            control.setMinimumWidth(34)
            control.setMaximumWidth(58)
            control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            control.setAccessibleName(name)
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.clicked.connect(callback)
            row.addWidget(control, 1)
            return control

        self.record = button(QIcon(), "Start recording", window._toggle_recording)
        self.record.setObjectName("record")
        self.set_recording(False)
        self.tools = button(glyph("history"), "Workspace and resume", window._toggle_tools)
        self.privacy = button(QIcon(), "Screen capture protection", window._toggle_capture_privacy)
        self.settings = button(icon("M10 2h4l.6 2.6 2 .9 2.5-1.1 2 3.5-2 2 .2 2.1-.2 2.1 2 2-2 3.5-2.5-1.1-2 .9L14 22h-4l-.6-2.6-2-.9-2.5 1.1-2-3.5 2-2L4.7 12l.2-2.1-2-2 2-3.5 2.5 1.1 2-.9ZM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0"), "Settings", window._open_settings)
        self.hide_control = button(icon("M3 3l18 18M9 5q8-2 13 7l-3 4M5 7l-3 5q6 10 15 6M10 10a3 3 0 0 0 4 4"), "Hide", window._toggle_window_visibility)
        button(icon("M4 12h16"), "Minimize", window._minimize_window)
        button(icon("M5 5h14v14H5Z"), "Maximize or restore window", self.toggle_maximize)
        button(icon("M5 5l14 14M5 19L19 5"), "Close application", window.close).setObjectName("exit")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        small = self.width() < 690
        compact = self.width() < 400
        self.layout().setSpacing(2 if compact else 4)
        for control in self.findChildren(QToolButton):
            control.setMinimumWidth(27 if compact else 34)
            control.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if small else
                                       Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            control.setFixedHeight(34 if small else 46)

    def set_recording(self, active):
        self.record.setText("Stop" if active else "Record")
        if active:
            self.record.setIcon(icon("M6 6h12v12H6Z", "white", "white"))
        else:
            self.record.setIcon(icon("M19 12a7 7 0 1 1-14 0 7 7 0 1 1 14 0", "#ff768b", "#ff768b"))

    def set_protection(self, state):
        mark, color = {"on": ("M8 12l3 3 5-6", "#76f5ba"),
                       "off": ("M8 12h8", "#ffc988"),
                       "unavailable": ("M12 8v5m0 3v.2", "#ff8592")}[state]
        self.privacy.setIcon(icon("M12 2l8 3v6q0 7-8 11-8-4-8-11V5Z" + mark, color))

    def toggle_maximize(self):
        if self.window.isMaximized():
            self.window.showNormal()
        else:
            self.window.showMaximized()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window.windowHandle()
            if handle is not None:
                handle.startSystemMove()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_maximize()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


def resized_geometry(original, delta, edges, minimum, maximum):
    """Resize from selected edges while keeping the opposite edge anchored."""
    x, y, w, h = original.x(), original.y(), original.width(), original.height()
    left = bool(edges & Qt.Edge.LeftEdge)
    right = bool(edges & Qt.Edge.RightEdge)
    top = bool(edges & Qt.Edge.TopEdge)
    bottom = bool(edges & Qt.Edge.BottomEdge)
    if left or right:
        width = max(minimum.width(), min(maximum.width(), w + (-delta.x() if left else delta.x())))
        if left:
            x += w - width
        w = width
    if top or bottom:
        height = max(minimum.height(), min(maximum.height(), h + (-delta.y() if top else delta.y())))
        if top:
            y += h - height
        h = height
    return QRect(x, y, w, h)


class ResizeHandle(QWidget):
    """A dedicated nontransparent resize target for frameless Windows."""
    def __init__(self, window, edges, parent=None):
        super().__init__(parent)
        self.window = window
        self.edges = edges
        self._start = None
        horizontal = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        vertical = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        if horizontal and vertical:
            same = bool(edges & Qt.Edge.LeftEdge) == bool(edges & Qt.Edge.TopEdge)
            cursor = Qt.CursorShape.SizeFDiagCursor if same else Qt.CursorShape.SizeBDiagCursor
        elif horizontal:
            cursor = Qt.CursorShape.SizeHorCursor
        else:
            cursor = Qt.CursorShape.SizeVerCursor
        self.setCursor(cursor)
        self.setObjectName("resizeHandle")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#resizeHandle { background-color: rgba(0, 0, 0, 4); }")
        if horizontal:
            self.setFixedWidth(9)
        if vertical:
            self.setFixedHeight(9)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.window.isMaximized():
            return super().mousePressEvent(event)
        handle = self.window.windowHandle()
        if handle is not None and handle.startSystemResize(self.edges):
            event.accept()
            return
        self._start = (event.globalPosition().toPoint(), self.window.geometry())
        self.grabMouse()
        event.accept()

    def mouseMoveEvent(self, event):
        if self._start is None:
            return super().mouseMoveEvent(event)
        if not event.buttons() & Qt.MouseButton.LeftButton:
            self._finish()
            return
        point, original = self._start
        minimum = self.window.minimumSize().expandedTo(self.window.minimumSizeHint())
        self.window.setGeometry(resized_geometry(original, event.globalPosition().toPoint() - point,
                                                  self.edges, minimum, self.window.maximumSize()))
        event.accept()

    def _finish(self):
        if self._start is not None:
            self._start = None
            self.releaseMouse()

    def mouseReleaseEvent(self, event):
        self._finish()
        super().mouseReleaseEvent(event)

    def hideEvent(self, event):
        self._finish()
        super().hideEvent(event)


class ResizableFrame(QWidget):
    def __init__(self, window, content):
        super().__init__(window)
        self.window = window
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        grid.addWidget(content, 1, 1)
        grid.setRowStretch(1, 1)
        grid.setColumnStretch(1, 1)
        self.handles = []
        for row, column, edges in (
            (0, 0, Qt.Edge.TopEdge | Qt.Edge.LeftEdge),
            (0, 1, Qt.Edge.TopEdge),
            (0, 2, Qt.Edge.TopEdge | Qt.Edge.RightEdge),
            (1, 0, Qt.Edge.LeftEdge),
            (1, 2, Qt.Edge.RightEdge),
            (2, 0, Qt.Edge.BottomEdge | Qt.Edge.LeftEdge),
            (2, 1, Qt.Edge.BottomEdge),
            (2, 2, Qt.Edge.BottomEdge | Qt.Edge.RightEdge),
        ):
            handle = ResizeHandle(window, edges, self)
            grid.addWidget(handle, row, column)
            self.handles.append(handle)
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.window and event.type() == QEvent.Type.WindowStateChange:
            visible = not (self.window.isMaximized() or self.window.isFullScreen())
            for handle in self.handles:
                handle.setVisible(visible)
        return super().eventFilter(watched, event)
