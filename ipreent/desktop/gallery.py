"""The template gallery of the Windows app: a one-line strip of thumbnails that opens into a full grid.

Thumbnails are drawn one at a time on a background thread, and only for templates in view, so the list appears at once
and the window never freezes, however many templates there are and however slow the PC is."""
from concurrent.futures import ThreadPoolExecutor

from PIL import Image
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QStyledItemDelegate

from .. import templates

STRIP_HEIGHT = 150
CELL = QSize(118, 128)            # one template in the strip; the grid has room for a second line of text
GRID_CELL = QSize(118, 146)
ANY_HEIGHT = 16777215             # Qt's QWIDGETSIZE_MAX


def thumb_qimage(img):
    """A thumbnail on a square white card, so tall and short designs line up in the strip."""
    side = max(img.width, img.height) + 8
    card = Image.new("L", (side, side), 255)
    card.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    return QImage(card.tobytes(), side, side, side, QImage.Format_Grayscale8).copy()


class CellDelegate(QStyledItemDelegate):
    """Every template takes its whole cell, so long names have room for a second line in the grid."""
    def sizeHint(self, option, index):
        return self.parent().gridSize() - QSize(8, 4)


class TemplateGallery(QListWidget):
    drawn = Signal(object, object)       # key, QImage (None if it can't be drawn); comes from the drawing thread

    def __init__(self):
        super().__init__(objectName="gallery", viewMode=QListWidget.IconMode, flow=QListWidget.LeftToRight,
                         movement=QListWidget.Static, resizeMode=QListWidget.Adjust, uniformItemSizes=True)
        self.setIconSize(QSize(96, 96))
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setItemDelegate(CellDelegate(self))
        self._icons = {}
        blank = QPixmap(96, 96)
        blank.fill(Qt.white)
        self._blank = QIcon(blank)
        self._drawing = False
        self._artist = ThreadPoolExecutor(1, "thumbnails")
        self.drawn.connect(self._show_drawn)
        self._timer = QTimer(self, interval=0, singleShot=True)
        self._timer.timeout.connect(self._draw_next)
        for bar in (self.horizontalScrollBar(), self.verticalScrollBar()):
            bar.valueChanged.connect(self._wake)
        self.set_expanded(False)

    def set_expanded(self, on):
        """False: one line that scrolls sideways. True: a grid that fills the space it is given."""
        self.expanded = on
        self.setWrapping(on)
        self.setWordWrap(on)
        # Always there in the grid: a bar that comes and goes would change the columns that make it come and go.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn if on else Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff if on else Qt.ScrollBarAsNeeded)
        self._fit_columns()
        self.setMinimumHeight(STRIP_HEIGHT)
        self.setMaximumHeight(ANY_HEIGHT if on else STRIP_HEIGHT)
        if self.currentItem():
            QTimer.singleShot(0, lambda: self.currentItem() and self.scrollToItem(self.currentItem()))
        self._wake()

    def _fit_columns(self):
        """The grid's columns share the whole width; the strip keeps its own size."""
        size = CELL
        if self.expanded:
            width = self.viewport().width() - 2
            size = QSize(max(GRID_CELL.width(), width // max(1, width // GRID_CELL.width())), GRID_CELL.height())
        if size != self.gridSize():
            self.setGridSize(size)

    def show_templates(self, items, current_id=None):
        """Lists these templates in this order. The chosen one stays marked if it is among them; nothing is announced."""
        self.blockSignals(True)
        self.clear()
        for t in items:
            it = QListWidgetItem(self._icons.get(self._key(t)) or self._blank, t.name)
            it.setData(Qt.UserRole, t)
            it.setToolTip(f"{t.name} · {', '.join(map(templates.category_name, t.categories))}")
            self.addItem(it)
            if t.id == current_id:
                self.setCurrentItem(it)
        self.blockSignals(False)
        self.scrollToItem(self.currentItem()) if self.currentItem() else self.scrollToTop()
        self._wake()

    def templates(self):
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())]

    @staticmethod
    def _key(t):
        return t.id, hash(t.svg)

    def _wake(self, *_):
        if hasattr(self, "_timer"):                          # Qt already lays out while __init__ runs
            self._timer.start()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_columns()
        self._wake()

    def updateGeometries(self):
        """Qt calls this after placing the items: others may be in view now."""
        super().updateGeometries()
        self._wake()

    def showEvent(self, e):
        super().showEvent(e)
        self._wake()

    def _draw_next(self):
        """Sends one missing thumbnail that is in view to the drawing thread; _show_drawn asks for the next one."""
        if self._drawing or not self.isVisible():
            return
        self.executeDelayedItemsLayout()                     # or the places of new items are still the old ones
        view = self.viewport().rect()
        for i in range(self.count()):
            it = self.item(i)
            t = it.data(Qt.UserRole)
            key = self._key(t)
            if key not in self._icons and self.visualItemRect(it).intersects(view):
                self._drawing = True
                self._artist.submit(self._draw, key, t)
                return

    def _draw(self, key, t):
        """On the drawing thread: no widgets or pixmaps here."""
        try:
            image = thumb_qimage(templates.thumbnail(t, 192))
        except Exception:
            image = None                                     # a blank card; choosing it says what is wrong
        try:
            self.drawn.emit(key, image)
        except RuntimeError:
            pass                                             # the window was closed meanwhile

    def _show_drawn(self, key, image):
        self._drawing = False
        icon = self._icons[key] = QIcon(QPixmap.fromImage(image)) if image is not None else self._blank
        for i in range(self.count()):
            if self._key(self.item(i).data(Qt.UserRole)) == key:
                self.item(i).setIcon(icon)
        self._wake()
