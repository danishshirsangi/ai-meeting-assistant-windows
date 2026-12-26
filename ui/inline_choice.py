"""Choice lists are child widgets so they share the main window's display affinity."""
from PySide6.QtCore import QEvent, QPoint, Qt, Signal, QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QListWidget, QWidget, QAbstractItemView


class InlineChoice(QComboBox):
    popup_closed = Signal()
    def __init__(self, parent=None):
        super().__init__(parent)
        self.options = None
        self._opening = False

    def mousePressEvent(self, event):
        # Own the whole click. QComboBox's native popup handling can restore
        # the old selection on release after a custom list was opened.
        if event.button() == Qt.MouseButton.LeftButton:
            self._opening = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            opening, self._opening = self._opening, False
            if opening and self.rect().contains(event.position().toPoint()):
                QTimer.singleShot(0, self.showPopup)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def showPopup(self):
        if self.options is not None or not self.count() or not self.isEnabled() or not self.isVisible():
            return
        root = self.window()
        # Release the implicit grab from the opening mouse press so the list receives clicks.
        if QWidget.mouseGrabber() is self:
            self.releaseMouse()
        choices = self.options = QListWidget(root)
        choices.setObjectName("choiceList")
        choices.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        choices.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        choices.setAccessibleName(self.accessibleName() + " options")
        choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        choices.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        choices.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        choices.addItems([self.itemText(i) for i in range(self.count())])
        choices.setCurrentRow(max(0, self.currentIndex()))
        point = self.mapTo(root, QPoint(0, 0))
        width = min(root.width() - 20, max(220, self.width()))
        x = max(10, min(point.x(), root.width() - width - 10))
        below = point.y() + self.height() + 4
        available = root.height() - below - 10
        above = point.y() - 14
        height = min(260, choices.sizeHintForRow(0) * self.count() + 16, max(available, above))
        if height < 40:
            height = min(260, max(40, root.height() - 20))
        y = max(10, min(below if available >= height else point.y() - height - 4,
                        root.height() - height - 10))
        choices.setGeometry(x, y, width, height)
        choices.itemClicked.connect(self._choose)
        choices.itemActivated.connect(self._choose)
        choices.show()
        choices.raise_()
        choices.setFocus()
        choices.scrollToItem(choices.currentItem())
        QApplication.instance().installEventFilter(self)

    def _choose(self, item):
        if self.options is None:
            return
        index = self.options.row(item)
        self.hidePopup()
        if 0 <= index < self.count():
            self.setCurrentIndex(index)
            self.activated.emit(index)
            self.textActivated.emit(self.itemText(index))
        self.setFocus()

    def hidePopup(self):
        if self.options is not None:
            QApplication.instance().removeEventFilter(self)
            choices, self.options = self.options, None
            choices.hide()
            choices.deleteLater()
            QTimer.singleShot(0, self.popup_closed.emit)


    def eventFilter(self, obj, event):
        options = self.options
        if options is None:
            return False
        kind = event.type()
        inside = isinstance(obj, QWidget) and (obj is options or options.isAncestorOf(obj))
        # Qt may deliver mouse events to the window before its child viewport.
        if not inside and kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease) and hasattr(event, "globalPosition"):
            inside = options.rect().contains(options.mapFromGlobal(event.globalPosition().toPoint()))
        if kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.hidePopup()
            self.setFocus()
            return True
        if kind == QEvent.Type.MouseButtonPress and not inside:
            self.hidePopup()
            return obj is self
        if kind == QEvent.Type.Wheel and not inside:
            if options.rect().contains(options.mapFromGlobal(event.globalPosition().toPoint())):
                # A wheel event delivered to the root instead of the list must
                # still scroll the visible choices, never dismiss the popup.
                scroll = options.verticalScrollBar()
                delta = event.pixelDelta().y()
                if not delta:
                    delta = round(event.angleDelta().y() / 120 * max(1, choices_step(options)))
                scroll.setValue(scroll.value() - delta)
                event.accept()
                return True
            self.hidePopup()
            return False
        if kind == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.hidePopup()
            self.setFocus()
            self.focusNextPrevChild(event.key() == Qt.Key.Key_Tab)
            return True
        if kind in (QEvent.Type.Hide, QEvent.Type.Resize, QEvent.Type.Move,
                    QEvent.Type.WindowDeactivate, QEvent.Type.WindowStateChange) and (
                        obj is self or obj is self.window()):
            self.hidePopup()
        return False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_F4 or (event.key() == Qt.Key.Key_Down and event.modifiers() & Qt.KeyboardModifier.AltModifier):
            self.showPopup()
            event.accept()
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event):
        event.ignore()


def choices_step(options):
    return max(1, options.sizeHintForRow(0)) * 3

