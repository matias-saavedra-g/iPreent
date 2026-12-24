"""iPreent for Windows: main window, tray menu, global hotkey and the print-dialog bridge."""
import ctypes
import ctypes.wintypes
import io
import json
import os
import secrets
import shutil
import socket
import sys
import time
import winreg
from pathlib import Path

from PIL import Image
from PySide6.QtCore import (QAbstractAnimation, QAbstractNativeEventFilter, QBuffer, QEasingCurve,
                            QIODevice, QLibraryInfo, QPoint, QPointF, QProcess, QRectF, QSettings, QSize, Qt, QTimer,
                            QTranslator, QUrl, QVariantAnimation, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QBrush, QColor, QDesktopServices, QFont, QFontDatabase,
                           QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPixmap, QShortcut)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QSlider, QSpinBox, QStackedWidget,
                               QSystemTrayIcon, QTableWidget, QTableWidgetItem, QToolButton,
                               QVBoxLayout, QWidget)

from .. import api, busy, config, convert, features, imaging, protocol, receipt, ruler, search, templates
from ..cli import ENERGY_PRESETS
from ..models import details, lookup
from .. import i18n
from ..i18n import tr, trn
from . import spool
from .code_editor import CodeEditor
from .gallery import ANY_HEIGHT, TemplateGallery, thumb_qimage
from .server import Server
from .worker import Worker

APP = "iPreent"
HERE = Path(__file__).parent
DARKNESS = list(ENERGY_PRESETS.values())          # slider 1..5
DARKNESS_NAMES = [tr("Lightest"), tr("Lighter"), tr("Normal"), tr("Darker"), tr("Darkest")]
# key: (label, Segoe Fluent / MDL2 icon glyph). The nav order comes from features.DESKTOP.
MODES = {"photo": (tr("Photo"), "\uE91B"), "document": (tr("Document"), "\uE8A5"), "text": (tr("Text"), "\uE8D2"),
         "receipt": (tr("Receipt"), "\uE719"), "list": (tr("Checklist"), "\uE9D5"), "qr": (tr("QR code"), "\uED14"),
         "banner": (tr("Banner"), "\uE7C1"), "barcode": (tr("Barcode"), "\uE8EC"), "template": (tr("Templates"), "\uEB52"),
         "ruler": (tr("Measurements"), "\uED5E")}
OLD_MODES = ["photo", "text", "list", "banner", "qr", "barcode", "receipt"]   # saved as a row number before 0.5
GLYPH_SETTINGS, GLYPH_PRINTER = "\uE713", "\uE749"
ICON_FONTS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

# Fluent look: Qt's "windows11" style draws the controls; this adds Mica-friendly panels and
# uses the system accent colour, so light/dark and accent follow Windows settings live.
STYLE = """
QMainWindow, QWidget#central { background: transparent; }
QWidget#side, QWidget#settings { background: transparent; }
QFrame#card { background: palette(base); border: 1px solid palette(midlight); border-radius: 8px; }
QLabel#section { font-weight: 600; color: palette(placeholder-text); padding-top: 8px; }
QLabel#drop { background: palette(base); border: 1px dashed palette(mid); border-radius: 8px; padding: 18px; }
QListWidget#nav, QListWidget#queue { border: none; background: transparent; }
QListWidget#queue::item { padding: 4px 6px; border-radius: 4px; }
QFrame#card:hover { border-color: palette(mid); }
QToolButton#gear { border: none; border-radius: 4px; padding: 4px; }
QToolButton#gear:hover { background: palette(midlight); }
QLabel#subtle { color: palette(placeholder-text); }
QListWidget#nav::item { height: 36px; padding-left: 8px; border-radius: 4px; margin: 1px 0; }
QListWidget#nav::item:hover { background: palette(midlight); }
QListWidget#nav::item:selected { background: palette(midlight); color: palette(text); font-weight: 600;
                                 border-left: 3px solid palette(accent); }
QPushButton#print { background: palette(accent); color: palette(button-text); border: none;
                    border-radius: 4px; font-size: 14px; font-weight: 600; min-height: 40px; }
QPushButton#print:hover { background: palette(highlight); }
QPushButton#print:disabled { background: palette(midlight); color: palette(placeholder-text); }
QScrollArea#paperArea, QWidget#paperView, QWidget#paperHolder { background: transparent; border: none; }
QListWidget#gallery { background: transparent; border: none; }
QListWidget#gallery::item { border-radius: 6px; padding: 4px; }
QListWidget#gallery::item:selected { background: palette(midlight); color: palette(text);
                                     border: 2px solid palette(accent); }
"""


def windows_build():
    return sys.getwindowsversion().build


def accent_text():
    """Black or white text on the accent colour, whichever reads better (like Windows does)."""
    c = QGuiApplication.palette().accent().color()
    return "black" if 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue() > 150 else "white"


def mica_supported():
    return windows_build() >= 22621


def fluent_window(widget):
    """Mica backdrop and a title bar that matches the light/dark setting (Windows 11)."""
    hwnd = int(widget.winId())
    dwm = ctypes.windll.dwmapi
    dark = ctypes.c_int(int(QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark))
    dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), 4)          # immersive dark mode
    if mica_supported():
        mica = ctypes.c_int(2)                                          # DWMSBT_MAINWINDOW
        dwm.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(mica), 4)
        margins = (ctypes.c_int * 4)(-1, -1, -1, -1)                    # backdrop under the whole client area
        dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))


def icon_font(size=12):
    """Windows' own icon font (Fluent on 11, MDL2 on 10), or None where it isn't installed."""
    have = set(QFontDatabase.families())
    for fam in ICON_FONTS:
        if fam in have:
            f = QFont(fam)
            f.setPixelSize(size)
            return f
    return None


def glyph_icon(glyph, size=20, color=None):
    font = icon_font(size)
    if font is None:
        return QIcon()
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setFont(font)
    qp.setPen(color or QGuiApplication.palette().text().color())
    qp.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, glyph)
    qp.end()
    return QIcon(pm)


def ticket_pixmap(color, w=26, h=34):
    """A little paper slip, the thing that flies from Print to the queue."""
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    qp = QPainter(pm)
    qp.setRenderHint(QPainter.Antialiasing)
    qp.setPen(Qt.NoPen)
    qp.setBrush(color)
    qp.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 4, 4)
    qp.setBrush(QColor(255, 255, 255, 220))
    for i, frac in enumerate((0.7, 0.5, 0.6)):
        qp.drawRoundedRect(QRectF(6, 8 + i * 7, (w - 12) * frac, 3), 1.5, 1.5)
    qp.end()
    return pm


class ClickFrame(QFrame):
    """A card that does something when clicked anywhere on it."""
    def __init__(self, on_click, **kw):
        super().__init__(**kw)
        self.on_click = on_click
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.on_click()
        super().mouseReleaseEvent(e)


def icon():
    ic = QIcon(str(HERE / "icons" / "icon.svg"))
    ic.addFile(str(HERE / "icons" / "icon-small.svg"))
    return ic


def qimage_from_rows(rows, width):
    h = max(1, len(rows))
    data = bytes(0 if v else 255 for r in rows for v in r) or bytes([255] * width)
    return QImage(data, width, h, width, QImage.Format_Grayscale8).copy()


def pil_from_qimage(qimg):
    buf = QBuffer()
    buf.open(QIODevice.ReadWrite)
    qimg.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data()))).copy()


def parse_pages(spec):
    pages = set()
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        a, _, b = part.partition("-")
        pages.update(range(int(a), int(b or a) + 1))
    return pages or None


def pdf_images(path, width, pages=None, trim=False):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path if isinstance(path, bytes) else str(path))
    for i in range(len(doc)):
        if pages and i + 1 not in pages:
            continue
        page = doc[i]
        # Trimming keeps only part of the page, so render bigger to stay sharp after scaling up.
        target = width * (5 if trim else 2)
        img = page.render(scale=target / page.get_width()).to_pil()
        if trim:
            img = imaging.trim(img)
            if img is None:      # blank page
                continue
        yield img


# ---- global hotkey (Ctrl+Alt+P) ----------------------------------------------------------------

class HotkeyFilter(QAbstractNativeEventFilter):
    WM_HOTKEY = 0x0312

    def __init__(self, callback):
        super().__init__()
        self.callback = callback
        ok = ctypes.windll.user32.RegisterHotKey(None, 1, 0x0001 | 0x0002 | 0x4000, ord("P"))
        self.registered = bool(ok)

    def nativeEventFilter(self, etype, message):
        if etype == b"windows_generic_MSG" or etype == "windows_generic_MSG":
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == self.WM_HOTKEY and msg.wParam == 1:
                QTimer.singleShot(0, self.callback)
                return True, 0
        return False, 0


# ---- choose printer --------------------------------------------------------------------------

class PrinterDialog(QDialog):
    def __init__(self, worker, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Choose printer"))
        self.worker = worker
        self.list = QListWidget()
        self.info = QLabel(tr("Turn the printer on and close the phone app, then scan."))
        self.info.setWordWrap(True)
        scan = QPushButton(tr("Scan"))
        scan.clicked.connect(self.scan)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.list.itemDoubleClicked.connect(lambda *_: self.accept())
        lay = QVBoxLayout(self)
        for w in (self.info, self.list, scan, buttons):
            lay.addWidget(w)
        worker.found.connect(self.show_found)
        self.resize(380, 320)
        self.scan()

    def scan(self):
        self.list.clear()
        self.info.setText(tr("Scanning…"))
        self.worker.scan()

    def show_found(self, found):
        self.list.clear()
        for name, addr, model in found:
            it = QListWidgetItem(f"{name or '(no name)'}   ·   {model}   ·   {addr}")
            it.setData(Qt.UserRole, (name, addr))
            self.list.addItem(it)
        self.info.setText(tr("Found {0} printer(s).", len(found)) if found else
                          tr("No printers found. Is it on, and not connected to the phone?"))
        if found:
            self.list.setCurrentRow(0)

    def chosen(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None


# ---- main window -----------------------------------------------------------------------------

class WidthPage(QWidget):
    """Says when its width changes: texts wrap differently, so it needs another height."""
    width_changed = Signal()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if e.size().width() != e.oldSize().width():
            self.width_changed.emit()


class MainWindow(QMainWindow):
    def __init__(self, worker, settings):
        super().__init__()
        self.worker, self.settings = worker, settings
        self.sources = {"photo": [], "document": []}     # [(label, path or PIL image)] per mode
        self._cache = {}                                  # mode -> (key, images)
        self.rows = []
        self.jobs = {}               # job id -> what the queue shows (see job_queued)
        try:
            self.usage = json.loads(settings.value("usage", "{}"))
        except (TypeError, ValueError):
            self.usage = {}
        self.setWindowTitle(APP)
        self.setWindowIcon(icon())
        self.setAcceptDrops(True)
        self.resize(1180, 760)
        self.debounce = QTimer(self, singleShot=True, interval=150, timeout=self.render)

        root = QWidget(objectName="central")
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._left())
        lay.addWidget(self._center(), 1)
        lay.addWidget(self._right())
        self.setCentralWidget(root)
        if mica_supported():
            self.setAttribute(Qt.WA_TranslucentBackground)

        QShortcut(QKeySequence.Paste, self, activated=self.paste)
        QShortcut(QKeySequence.Find, self, activated=self.focus_template_search)
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self.print_now)
        QShortcut(QKeySequence.Open, self, activated=self.open_files)

        mode = settings.value("mode_key")
        if mode not in MODES:
            try:
                mode = OLD_MODES[int(settings.value("mode", 0))]
            except (TypeError, ValueError, IndexError):
                mode = None
        self.set_mode(mode or self.order[0])
        self.update_printer({})
        self.schedule()
        self.ticker = QTimer(self, interval=1000, timeout=self.refresh_queue)
        self.ticker.start()

    # -- layout --

    def _section(self, text):
        lab = QLabel(text.upper())
        lab.setObjectName("section")
        return lab

    def _left(self):
        w = QWidget(objectName="side")
        w.setFixedWidth(260)
        lay = QVBoxLayout(w)
        # Printer card: the whole card and its gear open the printer settings (darkness, status,
        # change, feed, forget), so it reads as something you can click.
        card = ClickFrame(self.printer_menu, objectName="card")
        card.setToolTip(tr("Printer settings"))
        cl = QVBoxLayout(card)
        top = QHBoxLayout()
        self.p_icon = QLabel()
        self.p_name = QLabel()
        self.p_name.setStyleSheet("font-weight: 600; font-size: 14px")
        self.gear = QToolButton(objectName="gear", toolTip=tr("Printer settings"), cursor=Qt.PointingHandCursor)
        if icon_font():
            self.gear.setIcon(glyph_icon(GLYPH_SETTINGS, 18))
            self.gear.setIconSize(QSize(18, 18))
            self.p_icon.setPixmap(glyph_icon(GLYPH_PRINTER, 18).pixmap(18, 18))
        else:
            self.gear.setText("\u2699")
        self.gear.clicked.connect(self.printer_menu)
        top.addWidget(self.p_icon)
        top.addWidget(self.p_name, 1)
        top.addWidget(self.gear)
        self.p_state = QLabel(wordWrap=True)
        self.p_dark = QLabel(objectName="subtle")
        self.pick = QPushButton(tr("Choose printer…"))
        self.pick.clicked.connect(self.choose_printer)
        cl.addLayout(top)
        cl.addWidget(self.p_state)
        cl.addWidget(self.p_dark)
        cl.addWidget(self.pick)
        lay.addWidget(card)

        # Tools, most likely first. The order is worked out once at start-up (features.py) so
        # nothing moves while you're using it.
        lay.addWidget(self._section(tr("Create")))
        self.nav = QListWidget(objectName="nav")
        self.order = features.ranked(features.DESKTOP, self.usage)
        self.nav.setIconSize(QSize(18, 18))
        for key in self.order:
            label, glyph = MODES[key]
            it = QListWidgetItem(glyph_icon(glyph, 18), label)
            it.setData(Qt.UserRole, key)
            self.nav.addItem(it)
        self.nav.setFixedHeight(len(MODES) * 38 + 6)
        self.nav.currentRowChanged.connect(self.mode_changed)
        lay.addWidget(self.nav)

        head = QHBoxLayout()
        head.addWidget(self._section(tr("Queue")))
        head.addStretch(1)
        self.queue_summary = QLabel(objectName="subtle")
        self.queue_summary.setStyleSheet("padding-top: 8px")
        head.addWidget(self.queue_summary)
        lay.addLayout(head)
        self.queue = QListWidget(objectName="queue", wordWrap=True)
        lay.addWidget(self.queue, 1)
        return w

    def printer_menu(self):
        m = QMenu(self)
        dark = m.addMenu(tr("Darkness"))
        group = QActionGroup(dark)
        for i, name in enumerate(DARKNESS_NAMES, 1):
            a = dark.addAction(name)
            a.setCheckable(True)
            a.setChecked(self.dark.value() == i)
            a.triggered.connect(lambda _=False, i=i: self.dark.setValue(i))
            group.addAction(a)
        m.addAction(tr("Check status and battery"), self.worker.refresh)
        details = m.addAction(tr("Printer details…"), self.show_details)
        details.setEnabled(bool(config.load().get("name")))
        m.addAction(tr("Change printer…"), self.choose_printer)
        m.addAction(tr("Feed paper"), self.worker.feed)
        # Hidden debug settings: hold Shift while opening this menu (they stay listed afterwards).
        if (QApplication.keyboardModifiers() & Qt.ShiftModifier
                or self.settings.value("debug_unlocked", False, bool)):
            self.settings.setValue("debug_unlocked", True)
            m.addAction(tr("Debug settings…"), self.debug_settings)
        m.addSeparator()
        forget = m.addAction(tr("Forget this printer"), self.forget_printer)
        forget.setEnabled(bool(config.load().get("name")))
        m.popup(self.gear.mapToGlobal(QPoint(0, self.gear.height())))
        return m

    def show_details(self):
        """Paper to buy, print width, resolution and speed of the remembered printer."""
        cfg = config.load()
        m = self.model()
        rows = "".join(f"<tr><td style='padding-right:12px'><b>{label}</b></td><td>{value}</td></tr>"
                       for label, value in details(m))
        QMessageBox.information(self, tr("Printer details"),
                                tr("<p>{0} ({1} profile)</p><table>{2}</table>", cfg.get('name', m.name), m.name, rows))

    def debug_settings(self):
        """Paper speed used for time estimates (shared with `ipreent settings paper-speed`) and the language
        override (shared with `ipreent settings language`); the language applies after the app restarts."""
        d = QDialog(self)
        d.setWindowTitle(tr("Debug settings"))
        lay = QVBoxLayout(d)
        note = (tr(("Time estimates assume the printer's slowest nominal speed, {0:g} mm/s, at every "
                     "darkness. Change it only to test another figure; it's shared with the command "
                     "line."), protocol.NOMINAL_MM_PER_S))
        seen = api.last_measured_speed()
        if seen:
            note += tr(("<br><br>The last timed print looked like about {0:.1f} mm/s (not used: not "
                         "reliable yet)."), seen)
        info = QLabel(note, wordWrap=True)
        lay.addWidget(info)
        form = QFormLayout()
        spin = QDoubleSpinBox(decimals=1, singleStep=0.5, suffix=" mm/s")
        spin.setRange(protocol.MIN_MM_PER_S, protocol.MAX_MM_PER_S)
        spin.setValue(api.known_speed())
        form.addRow(tr("Paper speed"), spin)
        lang = QComboBox()
        for c in i18n.CHOICES:
            lang.addItem(i18n.language_name(c), c)
        lang.setCurrentIndex(max(0, lang.findData(i18n.choice())))
        lang.setToolTip(tr("Overrides the system language; for testing translations. The app restarts to apply it."))
        form.addRow(tr("Language"), lang)
        lay.addLayout(form)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Reset)
        box.button(QDialogButtonBox.Reset).setText(tr("Nominal ({0:g} mm/s)", protocol.NOMINAL_MM_PER_S))
        box.button(QDialogButtonBox.Reset).clicked.connect(lambda: spin.setValue(protocol.NOMINAL_MM_PER_S))
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        lay.addWidget(box)
        if d.exec() != QDialog.Accepted:
            return None
        v = spin.value()
        api.set_debug_speed(None if abs(v - protocol.NOMINAL_MM_PER_S) < 1e-9 else v)
        self.update_length()
        if lang.currentData() != i18n.choice():
            i18n.set_choice(lang.currentData())
            QApplication.instance().restart_to_apply_language()
        return v

    def forget_printer(self):
        config.forget()
        self.update_printer({})

    def _center(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 16, 16, 8)
        self.editors = QStackedWidget()

        self.editor_of = {}

        def add(key, widget):
            self.editor_of[key] = self.editors.addWidget(widget)

        # Photo and Document: the two most used, each with its own file list and defaults
        self.files_label = {}
        add("photo", self._files_editor("photo", tr("Drop photos or pictures here, or paste one with Ctrl+V")))
        add("document", self._files_editor("document", tr("Drop PDFs or text files here, or print from any app\n"
                                                       "with File › Print › iPreent")))

        # Text
        self.text = QPlainTextEdit(placeholderText=tr("Type something to print…"))
        self.text_size = QSpinBox(minimum=12, maximum=120, value=28, suffix=" px")
        add("text", self._editor(self.text, (tr("Size"), self.text_size)))

        # Checklist
        self.list_title = QLineEdit(placeholderText=tr("Title (optional)"))
        self.list_items = QPlainTextEdit(placeholderText=tr("One item per line"))
        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.list_title)
        cl.addWidget(self.list_items)
        add("list", cw)

        # Banner
        self.banner = QLineEdit(placeholderText=tr("Banner text (prints along the paper)"))
        add("banner", self._editor(self.banner))

        # QR code, barcode: the same editor over the two halves of codes.json
        self.code_editors = {}
        for mode, group in (("qr", "qr"), ("barcode", "bar")):
            try:
                saved = json.loads(self.settings.value("code_" + group, "{}"))
            except (TypeError, ValueError):
                saved = {}
            e = self.code_editors[mode] = CodeEditor(group, saved if isinstance(saved, dict) else {})
            e.changed.connect(self.schedule)
            e.kind_box.currentIndexChanged.connect(self.fit_editor)
            add(mode, e)
        add("receipt", self._receipt_editor())
        add("template", self._template_editor())
        add("ruler", self._ruler_editor())
        for e in (self.text, self.list_items):
            e.textChanged.connect(self.schedule)
        for e in (self.list_title, self.banner):
            e.textChanged.connect(self.schedule)
        self.text_size.valueChanged.connect(self.schedule)
        self.editors.setMaximumHeight(200)
        lay.addWidget(self.editors)

        self.paper = QLabel(alignment=Qt.AlignHCenter | Qt.AlignTop)
        self.paper.setStyleSheet("background: white; color: #555; padding: 12px 5px 20px 5px; "
                                 "border: 1px solid rgba(0,0,0,0.12); border-radius: 2px;")
        area = QScrollArea(objectName="paperArea", widgetResizable=True)
        area.viewport().setObjectName("paperView")     # by name: a rule for every child would undress the scroll bars
        holder = QWidget(objectName="paperHolder")
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 9, 0, 9)              # 48 mm paper fits across a 1000-pixel window
        hl.addWidget(self.paper, 0, Qt.AlignHCenter | Qt.AlignTop)
        hl.addStretch(1)
        area.setWidget(holder)
        self.paper_area = area
        lay.addWidget(area, 1)
        self.caption = QLabel(alignment=Qt.AlignCenter)
        self.caption.setStyleSheet("font-family: Consolas, monospace; font-size: 11px")
        lay.addWidget(self.caption)
        return w

    def _files_editor(self, kind, hint):
        w = QWidget()
        fl = QVBoxLayout(w)
        fl.setContentsMargins(0, 0, 0, 0)
        drop = QLabel(hint, objectName="drop", alignment=Qt.AlignCenter)
        fr = QHBoxLayout()
        self.files_label[kind] = QLabel(wordWrap=True)
        openb = QPushButton(tr("Open…"))
        openb.clicked.connect(self.open_files)
        clear = QPushButton(tr("Clear"))
        clear.clicked.connect(lambda: (self.sources[kind].clear(), self.schedule()))
        fr.addWidget(self.files_label[kind], 1)
        fr.addWidget(openb)
        fr.addWidget(clear)
        fl.addWidget(drop)
        fl.addLayout(fr)
        return w

    def _receipt_editor(self):
        """Business details on the left, products table on the right. All remembered."""
        s = self.settings
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        self.r_business = QLineEdit(s.value("receipt_business", ""), placeholderText=tr("Business name"))
        self.r_address = QLineEdit(s.value("receipt_address", ""), placeholderText=tr("Street, city"))
        self.r_url = QLineEdit(s.value("receipt_url", ""), placeholderText="example.cl")
        self.r_footer = QLineEdit(s.value("receipt_footer", receipt.DEFAULT_FOOTER),
                                  placeholderText=tr("Message at the bottom"))
        form.addRow(tr("Business"), self.r_business)
        form.addRow(tr("Address"), self.r_address)
        form.addRow(tr("Website"), self.r_url)
        form.addRow(tr("Footer"), self.r_footer)
        self.r_total = QLabel()
        self.r_total.setStyleSheet("font-weight: 700; font-size: 18px")
        self.r_error = QLabel(wordWrap=True)
        self.r_error.setStyleSheet("color: palette(placeholder-text)")
        form.addRow(self.r_total)
        form.addRow(self.r_error)
        lay.addLayout(form, 2)

        side = QVBoxLayout()
        self.r_items = QTableWidget(0, 3)
        self.r_items.setHorizontalHeaderLabels([tr("Product"), tr("Qty"), tr("Price (CLP)")])
        head = self.r_items.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        for col, width in ((1, 56), (2, 100)):
            head.setSectionResizeMode(col, QHeaderView.Fixed)
            self.r_items.setColumnWidth(col, width)
        self.r_items.verticalHeader().setDefaultSectionSize(28)
        self.r_items.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.r_items.setEditTriggers(QAbstractItemView.AllEditTriggers)
        try:
            rows = json.loads(s.value("receipt_items", "[]"))
        except ValueError:
            rows = []
        for name, qty, price in rows or [("", "1", "")]:
            self.add_receipt_row(name, qty, price, focus=False)
        self.r_items.itemChanged.connect(self.schedule)
        buttons = QHBoxLayout()
        add = QPushButton(tr("Add product"))
        add.clicked.connect(lambda: self.add_receipt_row())
        remove = QPushButton(tr("Remove"))
        remove.clicked.connect(self.remove_receipt_rows)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        side.addWidget(self.r_items, 1)
        side.addLayout(buttons)
        lay.addLayout(side, 3)
        for e in (self.r_business, self.r_address, self.r_url, self.r_footer):
            e.textChanged.connect(self.schedule)
        return w

    def add_receipt_row(self, name="", qty="1", price="", focus=True):
        t = self.r_items
        r = t.rowCount()
        t.blockSignals(True)
        t.insertRow(r)
        for col, value in enumerate((name, qty, price)):
            item = QTableWidgetItem(str(value))
            if col:
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            t.setItem(r, col, item)
        t.blockSignals(False)
        if focus:
            t.setCurrentCell(r, 0)
            t.editItem(t.item(r, 0))
            self.schedule()

    def remove_receipt_rows(self):
        t = self.r_items
        rows = sorted({i.row() for i in t.selectedIndexes()} or {t.currentRow()}, reverse=True)
        for r in rows:
            if r >= 0:
                t.removeRow(r)
        if not t.rowCount():
            self.add_receipt_row(focus=False)
        self.schedule()

    def receipt_rows(self):
        """[(name, qty, price)] as typed, empty rows left out."""
        t = self.r_items
        out = []
        for r in range(t.rowCount()):
            cells = [(t.item(r, c).text().strip() if t.item(r, c) else "") for c in range(3)]
            if cells[0] or cells[2]:
                out.append(tuple(cells))
        return out

    def receipt(self):
        """Receipt from the editor, or None (with the reason shown) when it can't be made yet."""
        self.r_error.setText("")
        self.r_total.setText("")
        items = []
        for n, (name, qty, price) in enumerate(self.receipt_rows(), 1):
            try:
                if not name:
                    raise ValueError(tr("no product name"))
                if not price:
                    raise ValueError(tr("no price"))
                items.append(receipt.Item(name, price, qty or 1))
            except ValueError as e:
                self.r_error.setText(tr("Row {0}: {1}", n, e))
                return None
        r = receipt.Receipt(self.r_business.text(), self.r_address.text(), self.r_url.text(), items,
                            self.r_footer.text())
        self.r_total.setText(tr("Total {0}", receipt.clp(r.total)) if items else "")
        if not items:
            self.r_error.setText(tr("Add products with their quantity and price."))
            return None
        return r

    # -- templates: search and categories, a strip of thumbnails (gallery.py), the chosen one's text boxes --

    def _template_editor(self):
        try:
            self.tpl_values = json.loads(self.settings.value("template_values", "{}"))   # id -> {key: text}
        except (TypeError, ValueError):
            self.tpl_values = {}
        self.tpl_current = None
        self.tpl_loaded = False
        w = self.tpl_page = WidthPage()
        w.width_changed.connect(self.fit_editor, Qt.QueuedConnection)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        # One row: search, category, the whole collection as a grid, your own files.
        self.tpl_items, self.tpl_index = [], None
        self.tpl_recent = [x for x in str(self.settings.value("template_recent") or "").split(",") if x]
        self.tpl_search = QLineEdit(placeholderText=tr("Search: wedding, gift, school…"), clearButtonEnabled=True)
        self.tpl_search.setMinimumWidth(110)
        self.tpl_search.setToolTip(tr("Finds templates by their words and by what they mean, in English or Spanish (Ctrl+F)"))
        self.tpl_typing = QTimer(self, interval=120, singleShot=True)
        self.tpl_typing.timeout.connect(self.search_templates)
        self.tpl_search.textChanged.connect(self.tpl_typing.start)
        self.tpl_search.returnPressed.connect(self.choose_first_template)
        self.tpl_category = QComboBox(toolTip=tr("Category"), sizeAdjustPolicy=QComboBox.AdjustToContents)
        self.tpl_category.setMinimumWidth(80)               # may shrink, so it doesn't set the window's minimum width
        self.tpl_category.setMaxVisibleItems(20)
        self.tpl_category.currentIndexChanged.connect(self.category_chosen)
        self.tpl_expand = QPushButton(tr("Show all"), checkable=True, toolTip=tr("See the templates as a full page"))
        self.tpl_expand.toggled.connect(self.expand_templates)
        # One button for both, so the search box keeps its room in a small window.
        own = QPushButton(tr("Mine"), toolTip=tr("Add your own SVG files as templates, or open their folder"))
        menu = QMenu(own)
        menu.addAction(tr("Add SVG…"), lambda: self.add_template_files())
        menu.addAction(tr("Open the folder with your own templates"), self.open_template_folder)
        own.setMenu(menu)
        top = QHBoxLayout()
        top.addWidget(self.tpl_search, 1)
        for b in (self.tpl_category, self.tpl_expand, own):
            top.addWidget(b)
        v.addLayout(top)
        self.tpl_status = QLabel(objectName="subtle", wordWrap=True, visible=False)
        v.addWidget(self.tpl_status)
        self.gallery = TemplateGallery()
        self.gallery.currentItemChanged.connect(self.template_chosen)
        self.gallery.itemClicked.connect(lambda _: self.tpl_expand.setChecked(False))
        self.gallery.itemActivated.connect(lambda _: self.tpl_expand.setChecked(False))
        v.addWidget(self.gallery, 1)
        QShortcut(QKeySequence(Qt.Key_Escape), w, context=Qt.WidgetWithChildrenShortcut,
                  activated=lambda: self.tpl_expand.setChecked(False))
        self.tpl_form_box = QWidget(objectName="paperHolder")
        self.tpl_form = QFormLayout(self.tpl_form_box)
        self.tpl_form.setContentsMargins(0, 4, 0, 0)
        # Designs with many boxes (a week plan, a bingo) scroll here instead of squeezing the preview out.
        self.tpl_form_area = QScrollArea(objectName="paperArea", widgetResizable=True, frameShape=QFrame.NoFrame)
        self.tpl_form_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tpl_form_area.viewport().setObjectName("paperView")
        self.tpl_form_area.setWidget(self.tpl_form_box)
        v.addWidget(self.tpl_form_area)
        self.tpl_bottom = QWidget()
        bottom = QHBoxLayout(self.tpl_bottom)
        bottom.setContentsMargins(0, 0, 0, 0)
        self.tpl_note = QLabel(objectName="subtle", wordWrap=True)
        reset = QPushButton(tr("Example text"), toolTip=tr("Put the template's example text back"))
        reset.clicked.connect(self.reset_template_text)
        bottom.addWidget(self.tpl_note, 1)
        bottom.addWidget(reset)
        v.addWidget(self.tpl_bottom)
        return w

    def load_templates(self, select=None):
        """Reads the collection the first time Templates is opened (and after adding files)."""
        today = time.localtime()
        self.tpl_items = templates.gallery_order(templates.all_templates(), today.tm_mon, today.tm_mday)
        self.tpl_index = None
        self.tpl_loaded = True
        want = select or self.settings.value("template_id") or ""
        chosen = next((t for t in self.tpl_items if t.id == want), self.tpl_items[0] if self.tpl_items else None)
        self.clear_template_search()
        self.fill_categories("mine" if select else "all")
        self.gallery.show_templates(self.templates_in(self.tpl_category.currentData()), chosen and chosen.id)
        self.show_template(chosen)

    def fill_categories(self, select=None):
        """The category list with how many templates each has: recent ones, those in season, then the rest."""
        select = select or self.tpl_category.currentData()
        today = time.localtime()
        keys = ["all", *(["recent"] if self.templates_in("recent") else []),
                *templates.category_order(self.tpl_items, today.tm_mon, today.tm_mday)]
        self.tpl_category.blockSignals(True)
        self.tpl_category.clear()
        for key in keys:
            label = tr("All") if key == "all" else tr("Recent") if key == "recent" else templates.category_name(key)
            self.tpl_category.addItem(f"{label} ({len(self.templates_in(key))})", key)
        self.tpl_category.setCurrentIndex(max(0, self.tpl_category.findData(select)))
        self.tpl_category.blockSignals(False)

    def templates_in(self, key):
        if key == "recent":
            by_id = {t.id: t for t in self.tpl_items}
            return [by_id[i] for i in self.tpl_recent if i in by_id]
        return [t for t in self.tpl_items if key == "all" or key in t.categories]

    def category_chosen(self, *_):
        self.clear_template_search()
        self.search_templates()

    def clear_template_search(self):
        """Empties the search box without searching again."""
        self.tpl_search.clear()              # its signals stay on: they also hide the box's own clear button
        self.tpl_typing.stop()
        self.tpl_status.hide()

    def search_templates(self):
        """What the gallery shows: search results over the whole collection, or the chosen category."""
        text = self.tpl_search.text().strip()
        note = ""
        if text:
            if self.tpl_index is None:
                self.tpl_index = search.Index(self.tpl_items, templates.category_name)
            hits = self.tpl_index.search(text)
            items = [h.template for h in hits]
            self.tpl_category.blockSignals(True)
            self.tpl_category.setCurrentIndex(0)
            self.tpl_category.blockSignals(False)
            if not hits:
                note = tr("Nothing found for “{0}”. Try another word, or pick a category.", text)
            elif hits[0].similar:
                note = tr("No template has the words “{0}”. These are the most similar:", text)
        else:
            items = self.templates_in(self.tpl_category.currentData() or "all")
        self.tpl_status.setText(note)
        self.tpl_status.setVisible(bool(note))
        self.gallery.show_templates(items, self.tpl_current and self.tpl_current.id)
        self.fit_editor()

    def focus_template_search(self):
        if self.mode() == "template":
            self.tpl_search.setFocus()
            self.tpl_search.selectAll()

    def choose_first_template(self):
        self.tpl_typing.stop()
        self.search_templates()
        if self.tpl_search.text().strip() and self.gallery.count():
            self.gallery.setCurrentRow(0)
            self.tpl_expand.setChecked(False)

    def expand_templates(self, on):
        """The gallery as a full page (choosing a template goes back to its boxes and the preview)."""
        for w in (self.tpl_form_area, self.tpl_bottom, self.paper_area, self.caption):
            w.setVisible(not on)
        self.gallery.set_expanded(on)
        self.fit_editor()

    def fit_editor(self, *_):
        """The editor takes what it needs and the preview gets the rest."""
        mode = self.mode()
        if mode in self.code_editors:
            height = self.code_editors[mode].wanted_height()
        elif mode != "template":
            height = {"receipt": 280, "ruler": 440}.get(mode, 200)
        elif self.tpl_expand.isChecked():
            height = ANY_HEIGHT
        else:
            self.tpl_page.layout().invalidate()
            height = self.tpl_page.layout().totalHeightForWidth(self.tpl_page.width())    # notes may take two lines
            if height <= 0:
                height = self.tpl_page.sizeHint().height()
        self.editors.setMaximumHeight(height)

    def template_printed(self, t):
        """Remembers the last templates printed, for the Recent category."""
        self.tpl_recent = [t.id, *(i for i in self.tpl_recent if i != t.id)][:12]
        self.settings.setValue("template_recent", ",".join(self.tpl_recent))
        self.fill_categories()
        if self.tpl_category.currentData() == "recent":
            self.search_templates()

    def template_chosen(self, item, _prev=None):
        if item is not None:
            self.show_template(item.data(Qt.UserRole))

    def show_template(self, t):
        self.tpl_current = t
        while self.tpl_form.rowCount():
            self.tpl_form.removeRow(0)
        if t is None:
            self.schedule()
            return
        values = self.tpl_values.get(t.id, {})
        for f in t.fields:
            text = values.get(f.key, f.default)
            if f.multiline:
                e = QPlainTextEdit(text, placeholderText=f.default)
                e.setFixedHeight(84 if f.list != "none" else 46 if f.lines == 2 else 58)
                e.textChanged.connect(lambda e=e, k=f.key: self.template_text(k, e.toPlainText()))
            else:
                e = QLineEdit(text, placeholderText=f.default)
                e.textChanged.connect(lambda v, k=f.key: self.template_text(k, v))
            self.tpl_form.addRow(f.label, e)
            for box in (self.tpl_form.labelForField(e), e):    # a layout doesn't count new widgets until they show
                box.ensurePolished()
                box.show()
        self.tpl_form.invalidate()
        self.tpl_form_area.setFixedHeight(min(190, self.tpl_form.sizeHint().height() + 4))
        self.tpl_form_area.verticalScrollBar().setValue(0)
        notes = []
        if not t.fields:
            notes.append(tr("No text boxes: prints the picture as it is."))
        if any(f.list != "none" for f in t.fields):
            notes.append(tr("One item per line."))
        if t.stretch is not None:
            notes.append(tr("Grows longer when the text needs room."))
        self.tpl_note.setText(" ".join(notes) or tr("Text shrinks to fit the design."))
        self.fit_editor()
        self.schedule()

    def template_text(self, key, text):
        if self.tpl_current is not None:
            self.tpl_values.setdefault(self.tpl_current.id, {})[key] = text
            self.schedule()

    def reset_template_text(self):
        if self.tpl_current is not None:
            self.tpl_values.pop(self.tpl_current.id, None)
            self.show_template(self.tpl_current)

    def open_template_folder(self):
        d = templates.user_dir()
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def add_template_files(self, paths=None):
        if not paths:
            paths, _ = QFileDialog.getOpenFileNames(self, tr("Add SVG templates"), "", tr("SVG pictures (*.svg)"))
        added = None
        for p in paths:
            try:
                t = templates.parse(Path(p).read_text(encoding="utf-8"), templates._id(p))
                templates.svg_image(t.svg, 16, max(1, round(16 * t.height / t.width)))    # can resvg draw it?
                d = templates.user_dir()
                d.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, d / Path(p).name)
                added = t.id
            except (OSError, UnicodeDecodeError, templates.TemplateError) as e:
                QMessageBox.warning(self, APP, tr("Can't use {0} as a template:\n{1}", Path(p).name, e))
        if added:
            self.set_mode("template")
            self.tpl_expand.setChecked(False)
            self.load_templates(select=added)

    # -- measurements: a strip of thumbnails (measuring templates, then drilling guides), the chosen one's sizes below --

    MEASURE_NAMES = {
        "ruler": "Ruler", "grid": "Grid (graph paper)", "rectangle": "Rectangle", "protractor": "Protractor",
        "holes": "Hole & bolt gauge", "rings": "Ring sizer", "hole": "One hole", "pair": "Two holes",
        "row": "Row of holes", "corners": "Four corners", "circle": "Bolt circle", "holegrid": "Hole grid"}
    # Drilling fields: key → (label, kind of box, low, high). The box's value is saved as QSettings "drill_<key>".
    DRILL_FIELDS = {
        "d": ("Hole Ø", "mm", ruler.MIN_D, ruler.MAX_D), "pair": ("Distance", "mm", 0, ruler.MAX_MM),
        "count": ("Holes", "n", 2, 50), "pitch": ("Distance", "mm", 0, ruler.MAX_MM),
        "across": ("Across", "mm", 0, ruler.MAX_MM), "along": ("Along", "mm", 0, ruler.MAX_MM),
        "pcd": ("Circle Ø (through the hole centres)", "mm", 1, ruler.MAX_MM), "bolts": ("Holes", "n", 2, 24),
        "cols": ("Columns", "n", 1, 20), "rows": ("Rows", "n", 1, 50),
        "step_x": ("Spacing across", "mm", 0, ruler.MAX_MM), "step_y": ("Spacing along", "mm", 0, ruler.MAX_MM),
        "centre": ("Centre hole Ø (0 = none)", "mm", 0, ruler.MAX_D),
        "edge": ("From the side (0 = centred)", "mm", 0, ruler.MAX_MM),
        "start": ("From the top (0 = no line)", "mm", 0, ruler.MAX_MM),
        "gauge_from": ("From Ø", "mm", ruler.MIN_D, ruler.MAX_D), "gauge_to": ("To Ø", "mm", ruler.MIN_D, ruler.MAX_D)}
    KIND_FIELDS = {
        "ruler": ("length",), "grid": ("length",), "rectangle": ("width", "height"),
        "holes": ("gauge_from", "gauge_to"), "hole": ("d", "edge", "start"),
        "pair": ("d", "pair", "mode", "edge", "start"), "row": ("d", "count", "pitch", "mode", "edge", "start"),
        "corners": ("d", "across", "along", "mode", "centre"), "circle": ("d", "pcd", "bolts", "centre", "turn"),
        "holegrid": ("d", "cols", "rows", "step_x", "step_y")}
    KIND_MODES = {"pair": ("centres", "edges", "outside"), "row": ("centres", "span", "outside", "edges"),
                  "corners": ("centres", "edges", "outside")}
    MODE_NAMES = {"centres": "Centre to centre", "edges": "Gap between edges", "outside": "Outside edges",
                  "span": "First to last centre"}

    def _ruler_editor(self):
        """Measurements: the gallery strip, then the chosen kind's sizes and the feed correction measured from a
        printed 100 mm (all remembered)."""
        s = self.settings
        self.ruler_kind_key = s.value("ruler_kind", "ruler")
        if self.ruler_kind_key not in ruler.KINDS:
            self.ruler_kind_key = "ruler"
        self.ruler_mm = QSpinBox(minimum=ruler.MIN_MM, maximum=ruler.MAX_MM, singleStep=10, suffix=" mm")
        self.ruler_mm.setValue(int(s.value("ruler_mm", ruler.DEFAULT_MM)))
        self.rect_w = QDoubleSpinBox(minimum=ruler.MIN_SIDE, maximum=200, decimals=1, singleStep=1, suffix=" mm")
        self.rect_w.setValue(float(s.value("ruler_rect_w", ruler.DEFAULT_RECT[0])))
        self.rect_h = QDoubleSpinBox(minimum=ruler.MIN_SIDE, maximum=ruler.MAX_MM, decimals=1, singleStep=1,
                                     suffix=" mm")
        self.rect_h.setValue(float(s.value("ruler_rect_h", ruler.DEFAULT_RECT[1])))
        self.ruler_measured = QDoubleSpinBox(minimum=ruler.MIN_MEASURED, maximum=ruler.MAX_MEASURED, decimals=1,
                                             singleStep=0.1, suffix=" mm")
        self.ruler_measured.setValue(ruler.clamp_measured(s.value("ruler_100mm", ruler.DEFAULT_MEASURED)))
        default = ruler.DEFAULT_DRILL
        self.drill_boxes = {}
        for key, (_, box, lo, hi) in self.DRILL_FIELDS.items():
            num = int if box == "n" else float
            b = QSpinBox(minimum=lo, maximum=hi) if box == "n" else                 QDoubleSpinBox(minimum=lo, maximum=hi, decimals=1, singleStep=1, suffix=" mm")
            try:
                b.setValue(num(s.value("drill_" + key, getattr(default, key))))
            except (TypeError, ValueError):
                b.setValue(getattr(default, key))
            self.drill_boxes[key] = b
        self.drill_mode = QComboBox()
        self.drill_turn = QCheckBox(tr("Turn half a step (a gap on the centre line, not a hole)"))
        self.drill_turn.setChecked(s.value("drill_turn", "false") in (True, "true", "1"))
        self.ruler_help = QLabel(objectName="subtle", wordWrap=True)
        self.drill_problem = QLabel(wordWrap=True)
        self.drill_problem.setStyleSheet("color: #c0392b")
        self.drill_problem.setVisible(False)

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.measure_strip = QListWidget(objectName="gallery", viewMode=QListWidget.IconMode,
                                         flow=QListWidget.LeftToRight, movement=QListWidget.Static, wrapping=False,
                                         uniformItemSizes=True)
        self.measure_strip.setIconSize(QSize(96, 96))
        self.measure_strip.setGridSize(QSize(118, 128))
        self.measure_strip.setFixedHeight(150)
        self.measure_strip.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.measure_loaded = False
        v.addWidget(self.measure_strip)
        form_box = QWidget()
        self.ruler_form = QFormLayout(form_box)
        self.ruler_form.setContentsMargins(0, 4, 0, 0)
        self.ruler_rows = {}
        rows = [("length", tr("Length"), self.ruler_mm), ("width", tr("Width across"), self.rect_w),
                ("height", tr("Length along"), self.rect_h)]
        for k in ("d", "pair", "count", "pitch", "across", "along", "mode", "pcd", "bolts", "cols", "rows", "step_x",
                  "step_y", "centre", "edge", "start", "gauge_from", "gauge_to"):
            rows.append(("mode", tr("Measured"), self.drill_mode) if k == "mode"
                        else (k, tr(self.DRILL_FIELDS[k][0]), self.drill_boxes[k]))
        rows += [("turn", "", self.drill_turn), ("measured", tr("A printed 100 mm measures"), self.ruler_measured)]
        for key, label, field in rows:
            self.ruler_form.addRow(label, field)
            self.ruler_rows[key] = field
        v.addWidget(form_box)
        v.addWidget(self.drill_problem)
        v.addWidget(self.ruler_help)
        v.addStretch(1)
        self._ruler_kind_changed()                       # before the signals: nothing to save yet
        self.measure_strip.currentItemChanged.connect(self.measure_chosen)
        self.drill_mode.currentIndexChanged.connect(self.schedule)
        self.drill_turn.toggled.connect(self.schedule)
        for spin in (self.ruler_mm, self.rect_w, self.rect_h, self.ruler_measured, *self.drill_boxes.values()):
            spin.valueChanged.connect(self.schedule)
        return w

    def load_measure_strip(self):
        """Thumbnails for the gallery strip, made the first time Measurements is opened."""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            m = self.model()
            self.measure_strip.blockSignals(True)
            self.measure_strip.clear()
            pick = None
            for section, kinds in ruler.GALLERY:
                where = tr("Drilling guides") if section == "drill" else tr("Measure")
                for kind in kinds:
                    rs = ruler.thumb_rows(kind, m.width, m.dpi)
                    img = Image.new("L", (m.width, len(rs)), 255)
                    img.putdata([0 if px else 255 for row in rs for px in row])
                    img.thumbnail((192, 192))
                    name = tr(self.MEASURE_NAMES[kind])
                    it = QListWidgetItem(QIcon(QPixmap.fromImage(thumb_qimage(img))), name)
                    it.setData(Qt.UserRole, kind)
                    it.setToolTip(f"{name} · {where}")
                    self.measure_strip.addItem(it)
                    if kind == self.ruler_kind_key:
                        pick = it
            self.measure_loaded = True
            self.measure_strip.blockSignals(False)
            if pick is not None:
                self.measure_strip.setCurrentItem(pick)
                self.measure_strip.scrollToItem(pick)
        finally:
            QApplication.restoreOverrideCursor()

    def measure_chosen(self, item, _prev=None):
        if item is None:
            return
        self.ruler_kind_key = item.data(Qt.UserRole)
        self._ruler_kind_changed()
        self.schedule()

    RULER_HELP = {
        "ruler": "A tick every millimetre, placed one by one so the error never builds up (under 1/16 mm). "
                 "To time the printer, film the paper coming out and count millimetres between frames: "
                 "speed = mm ÷ (frames ÷ frame rate). If a printed 100 mm measures differently on a good "
                 "ruler, enter what you read below.",
        "grid": "Graph paper across the whole print head: dotted lines every millimetre, solid every 5 mm, "
                "thick and numbered every centimetre.",
        "rectangle": "Outer edges exactly this size, with a centre cross: for cutting, marking out or checking "
                     "a size. Up to {0} mm across (the print head), any length along the paper.",
        "holes": "Circles for drill bits, bolts (M6 = 6 mm), pins and tubes, from 1 to 24 mm or only the sizes you "
                 "choose: the white inside the line is the size, so lay the part on it and find the circle it just "
                 "covers.",
        "rings": "Lay a ring that fits on the circles: the right one fills the white inside the line exactly. "
                 "Each shows its US size and its EU size (the inside circumference in mm).",
        "protractor": "A half protractor: put the corner on the centre and one side along the straight edge, "
                      "then read the angle where the other side crosses the scale. A tick every degree.",
        "hole": "Tape it where the hole goes and drill through the cross: the white inside the circle is the size of "
                "the bit. To place it from an edge or a corner, give the distance from the side or the top, cut along "
                "that solid line and butt it against the edge.",
        "pair": "Two holes along the paper, any distance apart: cabinet handles (64, 96, 128, 160, 192 mm between "
                "centres), towel rails, shelf brackets, picture hangers. Measure between centres, across the gap "
                "between the holes or over their outside edges; the printed number is always centre to centre. "
                "Level the dashed line.",
        "row": "Evenly spaced holes along the paper: shelf pins (5 mm holes every 32 mm), hooks, pegs. Give the "
               "distance between neighbours, or the length from the first centre to the last and it is shared out "
               "evenly.",
        "corners": "Four holes on the corners of a rectangle, with an optional fifth in the middle: junction boxes, "
                   "small fans (a 40 mm fan: 32 mm), mounting plates, feet. The dotted diagonals cross at the "
                   "centre. The narrow side goes across the paper, the long side along it.",
        "circle": "Holes spaced evenly round a circle measured through their centres (the PCD): flanges, round "
                  "light fittings, speakers, turntables. Optional hole in the middle; turning half a step puts a gap "
                  "instead of a hole on the centre line.",
        "holegrid": "Rows and columns of holes, centre to centre: pegboards, perforated panels, LED and switch "
                    "panels.",
    }

    def _ruler_kind_changed(self, *_):
        kind = self.ruler_kind_key
        shown = self.KIND_FIELDS.get(kind, ())
        for key, field in self.ruler_rows.items():
            self.ruler_form.setRowVisible(field, key in shown or key == "measured")
        modes = self.KIND_MODES.get(kind, ())
        want = self.settings.value("drill_mode", "centres")
        self.drill_mode.blockSignals(True)
        self.drill_mode.clear()
        for key in modes:
            self.drill_mode.addItem(tr(self.MODE_NAMES[key]), key)
        self.drill_mode.setCurrentIndex(max(0, self.drill_mode.findData(want)))
        self.drill_mode.blockSignals(False)
        m = self.model()
        widest = ruler.clamp_side(1e9, ruler.head_mm(m.width, m.dpi))
        self.rect_w.setMaximum(widest)                   # the print head; the drawing clamps it too
        head = ruler.mm_text(widest)
        self.ruler_help.setText(tr(self.RULER_HELP[kind], head) if kind == "rectangle" else tr(self.RULER_HELP[kind]))

    def drill(self):
        """The drilling fields as a ruler.Drill (the way of measuring only if the chosen kind offers it)."""
        b = {k: box.value() for k, box in self.drill_boxes.items()}
        return ruler.Drill(d=b["d"], edge=b["edge"], start=b["start"], mode=self.drill_mode.currentData() or "centres",
                           pair=b["pair"], count=b["count"], pitch=b["pitch"], across=b["across"], along=b["along"],
                           centre=b["centre"], pcd=b["pcd"], bolts=b["bolts"], turn=self.drill_turn.isChecked(),
                           cols=b["cols"], rows=b["rows"], step_x=b["step_x"], step_y=b["step_y"],
                           gauge_from=b["gauge_from"], gauge_to=b["gauge_to"]).clamped()

    def drill_problem_text(self):
        """Why the chosen drilling guide can't print as set (also shown under the fields), or ''."""
        kind = self.ruler_kind_key
        if kind not in self.KIND_MODES and kind not in ("hole", "circle", "holegrid"):
            return ""
        m = self.model()
        p = ruler.drill_check(kind, self.drill(), m.width, m.dpi)
        if p is None:
            return ""
        if p[0] == "overlap":
            return tr("The holes run into each other: make the distance bigger or the holes smaller.")
        if p[0] == "wide":
            return tr("Too wide for the paper: it needs {0} mm across and the print head prints {1} mm. Turn it so "
                      "the long side runs along the paper.", ruler.mm_text(p[1]), ruler.mm_text(p[2]))
        return tr("Too long: the holes can span up to {0} mm along the paper.", ruler.MAX_MM)

    def ruler_label(self):
        kind = self.ruler_kind_key
        dr = self.drill()
        if kind == "ruler":
            return tr("Ruler {0} mm", self.ruler_mm.value())
        if kind == "grid":
            return tr("Grid {0} mm", self.ruler_mm.value())
        if kind == "rectangle":
            m = self.model()
            w, h = ruler.clamp_rect(self.rect_w.value(), self.rect_h.value(), m.width, m.dpi)
            return tr("Rectangle {0} x {1} mm", ruler.mm_text(w), ruler.mm_text(h))
        if kind == "hole":
            return tr("Hole Ø{0} mm", ruler.mm_text(dr.d))
        if kind == "pair":
            return tr("2 holes {0} mm apart", ruler.mm_text(ruler.spacing(dr.pair, dr.mode, dr.d, 2)))
        if kind == "row":
            return tr("{0} holes every {1} mm", dr.count, ruler.mm_text(ruler.spacing(dr.pitch, dr.mode, dr.d, dr.count)))
        if kind == "corners":
            return tr("4 holes {0} x {1} mm", ruler.mm_text(ruler.spacing(dr.across, dr.mode, dr.d, 2)),
                      ruler.mm_text(ruler.spacing(dr.along, dr.mode, dr.d, 2)))
        if kind == "circle":
            return tr("{0} holes on Ø{1} mm", dr.bolts, ruler.mm_text(dr.pcd))
        if kind == "holegrid":
            return tr("{0} x {1} holes", dr.cols, dr.rows)
        return tr(self.MEASURE_NAMES[kind])

    def _editor(self, widget, *extra):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(widget)
        for label, field in extra:
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            row.addWidget(field)
            row.addStretch(1)
            lay.addLayout(row)
        if isinstance(widget, QLineEdit):
            lay.addStretch(1)
        return w

    def _right(self):
        s = self.settings
        w = QWidget(objectName="settings")
        w.setFixedWidth(300)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 16, 16, 16)
        title = QLabel(tr("Print settings"))
        title.setStyleSheet("font-weight: 700; font-size: 16px")
        lay.addWidget(title)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)

        self.dither = QComboBox()
        for k, v in imaging.DITHERS.items():
            self.dither.addItem(v, k)
        self.dither.setCurrentIndex(max(0, self.dither.findData(s.value("dither", "atkinson"))))
        self.dark = QSlider(Qt.Horizontal, minimum=1, maximum=5, value=int(s.value("darkness", 3)))
        self.dark_label = QLabel()
        self.bright = QSlider(Qt.Horizontal, minimum=-50, maximum=50, value=int(s.value("brightness", 0)))
        self.contrast = QSlider(Qt.Horizontal, minimum=50, maximum=200, value=int(s.value("contrast", 100)))
        self.pages = QLineEdit(placeholderText=tr("All pages (e.g. 1-2,5)"))
        self.rotate = QCheckBox(tr("Rotate wide pictures to fit"))
        self.rotate.setChecked(s.value("rotate", "true") == "true")
        self.trim = QCheckBox(tr("Trim white margins of PDF pages"))
        self.trim.setChecked(s.value("trim", "true") == "true")
        self.doc_look = QComboBox()
        self.doc_look.addItem(tr("Sharp (text, line art)"), "threshold")
        self.doc_look.addItem(tr("Dithered (pictures)"), "dither")
        self.doc_look.setCurrentIndex(max(0, self.doc_look.findData(s.value("doc_look", "threshold"))))
        self.copies = QSpinBox(minimum=1, maximum=50, value=1)
        self.dialog_quality = QComboBox()
        self.dialog_quality.addItem(tr("Sharp (text, receipts)"), "threshold")
        self.dialog_quality.addItem(tr("Photo (dithered)"), "atkinson")
        self.dialog_quality.setCurrentIndex(max(0, self.dialog_quality.findData(
            s.value("dialog_quality", "threshold"))))

        form.addRow(tr("Look"), self.doc_look)
        form.addRow(tr("Dithering"), self.dither)
        form.addRow(self.dark_label, self.dark)
        form.addRow(tr("Brightness"), self.bright)
        form.addRow(tr("Contrast"), self.contrast)
        form.addRow(tr("Pages"), self.pages)
        form.addRow(self.rotate)
        form.addRow(self.trim)
        form.addRow(tr("Copies"), self.copies)
        form.addRow(tr("Jobs from the Windows print dialog"), self.dialog_quality)
        lay.addLayout(form)
        self.form = form
        # Rows that only mean something for some modes; hidden elsewhere to keep the pane short.
        photo, doc = {"photo"}, {"document"}
        self.mode_rows = {self.doc_look: doc, self.dither: photo, self.bright: photo, self.contrast: photo,
                          self.rotate: photo, self.pages: doc, self.trim: doc}
        lay.addStretch(1)
        self.length = QLabel()
        lay.addWidget(self.length)
        self.print_btn = QPushButton(tr("Print"), objectName="print")
        self.print_btn.clicked.connect(self.print_now)
        lay.addWidget(self.print_btn)
        self.api_label = QLabel()
        self.api_label.setStyleSheet("color: palette(placeholder-text); font-size: 11px")
        self.api_label.setWordWrap(True)
        self.api_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        api = QPushButton(tr("API settings…"), flat=True)
        api.clicked.connect(lambda: QApplication.instance().api_dialog())
        lay.addWidget(self.api_label)
        lay.addWidget(api)

        for sig in (self.dither.currentIndexChanged, self.bright.valueChanged,
                    self.contrast.valueChanged, self.pages.textChanged, self.rotate.toggled,
                    self.trim.toggled, self.doc_look.currentIndexChanged):
            sig.connect(self.schedule)
        for sig in (self.dark.valueChanged, self.copies.valueChanged, self.dialog_quality.currentIndexChanged):
            sig.connect(self.save_settings)
        self.dark.valueChanged.connect(self.update_labels)
        self.dark.valueChanged.connect(lambda *_: self.update_printer({}, keep_state=True))
        self.copies.valueChanged.connect(self.update_labels)
        return w

    # -- state --

    def model(self):
        cfg = config.load()
        return lookup(cfg.get("model") or cfg.get("name", ""))

    def energy(self):
        return DARKNESS[self.dark.value() - 1]

    def save_settings(self, *_):
        s = self.settings
        s.setValue("dither", self.dither.currentData())
        s.setValue("darkness", self.dark.value())
        s.setValue("brightness", self.bright.value())
        s.setValue("contrast", self.contrast.value())
        s.setValue("rotate", "true" if self.rotate.isChecked() else "false")
        s.setValue("trim", "true" if self.trim.isChecked() else "false")
        s.setValue("dialog_quality", self.dialog_quality.currentData())
        s.setValue("doc_look", self.doc_look.currentData())
        s.setValue("mode_key", self.mode())
        if hasattr(self, "ruler_mm"):
            s.setValue("ruler_kind", self.ruler_kind_key)
            for key, box in self.drill_boxes.items():
                s.setValue("drill_" + key, box.value())
            if self.drill_mode.currentData():
                s.setValue("drill_mode", self.drill_mode.currentData())
            s.setValue("drill_turn", self.drill_turn.isChecked())
            s.setValue("ruler_mm", self.ruler_mm.value())
            s.setValue("ruler_rect_w", self.rect_w.value())
            s.setValue("ruler_rect_h", self.rect_h.value())
            s.setValue("ruler_100mm", self.ruler_measured.value())
        if getattr(self, "tpl_current", None) is not None:
            s.setValue("template_id", self.tpl_current.id)
        for e in getattr(self, "code_editors", {}).values():
            s.setValue("code_" + e.group, json.dumps(e.state(), ensure_ascii=False))
        if hasattr(self, "tpl_values"):
            s.setValue("template_values", json.dumps(self.tpl_values, ensure_ascii=False))
        if hasattr(self, "r_items"):
            s.setValue("receipt_business", self.r_business.text())
            s.setValue("receipt_address", self.r_address.text())
            s.setValue("receipt_url", self.r_url.text())
            s.setValue("receipt_footer", self.r_footer.text())
            s.setValue("receipt_items", json.dumps(self.receipt_rows(), ensure_ascii=False))

    def mode(self):
        it = self.nav.currentItem()
        return it.data(Qt.UserRole) if it else self.order[0]

    def set_mode(self, key):
        self.nav.setCurrentRow(self.order.index(key))

    def mode_changed(self, row):
        key = self.mode()
        self.editors.setCurrentIndex(self.editor_of[key])
        self.tpl_expand.setChecked(False)
        if key == "template" and not self.tpl_loaded:
            self.load_templates()
        self.fit_editor()
        if key == "ruler" and not self.measure_loaded:
            self.load_measure_strip()
        for widget, modes in self.mode_rows.items():
            self.form.setRowVisible(widget, key in modes)
        self.schedule()

    def schedule(self, *_):
        self.save_settings()
        self.debounce.start()

    def update_labels(self, *_):
        self.dark_label.setText(tr("Darkness: {0}", DARKNESS_NAMES[self.dark.value() - 1]))
        n = self.copies.value()
        self.print_btn.setText(tr("Print") if n == 1 else tr("Print {0} copies", n))
        self.print_btn.setEnabled(bool(self.rows))
        self.update_length()

    def update_length(self):
        """Paper and time under the preview; follows the copies (time at the nominal or debug speed)."""
        m = getattr(self, "_preview_model", None)
        if not self.rows or m is None:
            return
        n = self.copies.value()
        mm = protocol.paper_mm(len(self.rows), m.dpi) * n
        secs = api.estimate(len(self.rows), m, n, energy=self.energy())
        self.length.setText(tr("About {0:.0f} mm of paper, {1} to print", mm, protocol.format_eta(secs)))

    # -- content --

    def file_images(self, kind, width):
        """Source pictures for Photo or Document, cached because PDF rendering is slow.

        Documents print sharp (threshold) unless their Look says dithered; photos are dithered.
        """
        doc = kind == "document"
        try:
            pages = parse_pages(self.pages.text()) if doc else None
        except ValueError:
            pages = None
        sharp = doc and self.doc_look.currentData() == "threshold"
        trim = doc and self.trim.isChecked()
        key = (tuple(id(s) if not isinstance(s, (str, Path)) else str(s) for _, s in self.sources[kind]),
               width, pages, trim, sharp)
        if self._cache.get(kind, (None,))[0] != key:
            out = []
            for label, src in self.sources[kind]:
                try:
                    if not isinstance(src, (str, Path)):
                        out.append((src, sharp))
                    elif convert.kind(src) == "pdf":
                        out += [(im, sharp) for im in pdf_images(src, width, pages, trim)]
                    else:
                        out += [(im, t or sharp) for im, t in convert.to_images(src, width)]
                except Exception as e:
                    QMessageBox.warning(self, APP, tr("Can't open {0}:\n{1}", label, e))
            self._cache[kind] = (key, out)
        return self._cache[kind][1]

    def items(self, width):
        """[(PIL image, sharp)] for the current mode."""
        mode = self.mode()
        if mode in ("photo", "document"):
            return self.file_images(mode, width)
        if mode == "text":
            t = self.text.toPlainText()
            return [(imaging.text_image(t, width, size=self.text_size.value()), True)] if t.strip() else []
        if mode == "list":
            lines = self.list_items.toPlainText().splitlines()
            if not any(l.strip() for l in lines) and not self.list_title.text().strip():
                return []
            return [(imaging.checklist_image(self.list_title.text(), lines, width), True)]
        if mode == "banner":
            t = self.banner.text().strip()
            return [(imaging.banner_image(t, width), True)] if t else []
        if mode in self.code_editors:
            code = self.code_editors[mode].make(width, self.model().dpi)
            return [(code.image, True)] if code else []
        if mode == "receipt":
            r = self.receipt()
            return [(r.image(width), True)] if r else []
        if mode == "ruler":
            m = self.model()
            problem = self.drill_problem_text()
            self.drill_problem.setText(problem)
            self.drill_problem.setVisible(bool(problem))
            if problem:
                return []
            return [(ruler.shape_image(self.ruler_kind_key, width, m.dpi, self.ruler_mm.value(),
                                       (self.rect_w.value(), self.rect_h.value()), self.ruler_measured.value(),
                                       self.drill()), True)]
        if mode == "template":
            t = self.tpl_current
            if t is None:
                return []
            try:
                return [(templates.render(t, self.tpl_values.get(t.id, {}), width), True)]
            except templates.TemplateError as e:
                self.tpl_note.setText(tr("Can't draw this template: {0}", e))
                return []
        return []

    def snapshot(self, method=None):
        """Current image settings. Taken on the UI thread; jobs build rows on the worker thread."""
        return dict(method=method or self.dither.currentData(), rotate=self.rotate.isChecked(),
                    brightness=self.bright.value() / 100, contrast=self.contrast.value() / 100)

    @staticmethod
    def build(items, width, method, rotate, brightness, contrast):
        """Items → (rows, mode)."""
        rows, sharp_only = [], True
        for img, sharp in items:
            sharp_only &= sharp
            if sharp:
                rows += imaging.bw_rows(imaging.gray(img, width, auto_rotate=False), "threshold")
            else:
                rows += imaging.bw_rows(imaging.gray(img, width, rotate, brightness, contrast), method)
        return rows, protocol.MODE_TEXT if sharp_only and items else protocol.MODE_IMAGE

    def render(self):
        m = self.model()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.rows, _ = self.build(self.items(m.width), m.width, **self.snapshot())
        finally:
            QApplication.restoreOverrideCursor()
        for kind, label in self.files_label.items():
            names = [l for l, _ in self.sources[kind]]
            label.setText(", ".join(names) if names else tr("Nothing added yet."))
        if self.rows:
            self.paper.setPixmap(QPixmap.fromImage(qimage_from_rows(self.rows, m.width)))
            mm = protocol.paper_mm(len(self.rows), m.dpi)
            self.caption.setText(tr("{0} × {1} dots · {2:.0f} × {3:.0f} mm", m.width, len(self.rows), protocol.paper_mm(m.width, m.dpi), mm))
            self._preview_model = m
            self.update_length()
        else:
            self.paper.setPixmap(QPixmap())
            self.paper.setText(tr("Preview appears here"))
            self.caption.setText("")
            self.length.setText("")
        self.update_labels()

    def add_sources(self, paths=(), images=(), kind=None):
        """Pictures go to Photo, PDFs and text to Document (unless `kind` says where)."""
        first = None
        svgs = [p for p in paths if str(p).lower().endswith(".svg")]
        if svgs:                                   # SVG files become templates (Mine)
            self.add_template_files(svgs)
            paths = [p for p in paths if p not in svgs]
        for p in paths:
            try:
                k = kind or ("photo" if convert.kind(p) == "image" else "document")
            except (OSError, convert.Unsupported):
                k = kind or "document"
            self.sources[k].append((Path(p).name, str(p)))
            first = first or k
        for img in images:
            self.sources[kind or "photo"].append((tr("Pasted picture"), img))
            first = first or kind or "photo"
        if first:
            self.set_mode(first)
        self.schedule()

    def open_files(self):
        kind = self.mode() if self.mode() in ("photo", "document") else None
        filters = {"photo": tr("Pictures (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.tif *.tiff);;All files (*)"),
                   "document": tr("PDFs and text (*.pdf *.txt *.md);;All files (*)")}
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Open"), "", filters.get(kind, tr("Images, PDFs, text (*.png "
                                                "*.jpg *.jpeg *.gif *.bmp *.webp *.tif *.tiff *.pdf *.txt *.md);;All files (*)")))
        if paths:
            self.add_sources(paths, kind=kind)

    def paste(self):
        if isinstance(self.focusWidget(), (QLineEdit, QPlainTextEdit)):   # also the receipt table's cells
            self.focusWidget().paste()
            return
        md = QApplication.clipboard().mimeData()
        if md.hasImage():
            self.add_sources(images=[pil_from_qimage(QApplication.clipboard().image())])
        elif md.hasUrls():
            self.add_sources([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        elif md.hasText():
            self.set_mode("text")
            self.text.setPlainText(md.text())

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        if md.hasUrls():
            self.add_sources([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
        elif md.hasImage():
            self.add_sources(images=[pil_from_qimage(QImage(md.imageData()))])

    # -- printing --

    def print_now(self):
        if not self.rows:
            return
        mode = self.mode()
        items = list(self.items(self.model().width))
        snapshot = self.snapshot()
        label = MODES[mode][0]
        src = self.sources.get(mode)
        if src:
            label = src[0][0] + (f" +{len(src) - 1}" if len(src) > 1 else "")
        if mode == "receipt":
            label = self.r_total.text().replace(tr("Total"), tr("Receipt"))
        if mode == "template" and self.tpl_current is not None:
            label = self.tpl_current.name
            self.template_printed(self.tpl_current)
        if mode == "ruler":
            label = self.ruler_label()
        if mode in self.code_editors:
            label = self.code_editors[mode].kind.name
        if not self.confirm_busy(label):
            return

        def build(width):
            return self.build(items, width, **snapshot)
        self.usage = features.record_use(self.usage, mode)
        self.settings.setValue("usage", json.dumps(self.usage))
        self.fly_to_queue()
        self.worker.print_job(label, build, self.energy(), self.copies.value(), lines=len(self.rows))

    # -- busy printer: ask first, and show the job flying into the queue --

    def active_jobs(self):
        return [j for j in self.jobs.values() if j["state"] in ("waiting", "printing")]

    def job_left(self, j, now=None):
        """Seconds left on a job; a fresh guess for jobs whose size isn't known yet."""
        now = time.monotonic() if now is None else now
        est = j["est"] if j["est"] is not None else protocol.CONNECT_S + protocol.COPY_OVERHEAD_S
        return est if j["t0"] is None else max(0.0, est - (now - j["t0"]))

    def queue_left(self, now=None):
        return sum(self.job_left(j, now) for j in self.active_jobs())

    def confirm_busy(self, label):
        """True to go ahead. When something is already printing (here or in another program), ask."""
        mine = self.active_jobs()
        other = busy.current()
        if other and other.get("pid") == os.getpid():
            other = None
        if not mine and not other:
            return True
        if mine:
            cur = next((j for j in mine if j["state"] == "printing"), mine[0])
            left = self.job_left(cur)
            what = tr("“{0}” is printing: ", cur['label']) + (tr("about {0} left.", protocol.format_eta(left)) if left
                                                        else tr("almost done."))
            if len(mine) > 1:
                what += tr(" {0} more waiting.", len(mine) - 1)
            start = self.queue_left()
        else:
            what = busy.describe(other) + "."
            start = busy.queue_remaining(other)
        return self.ask(tr("The printer is busy"), what,
                        tr("Add “{0}” to the queue? It should start in about {1}.", label, protocol.format_eta(start)),
                        tr("Add to queue"))

    def ask(self, title, text, info, yes):
        box = QMessageBox(QMessageBox.Question, title, text, parent=self)
        box.setInformativeText(info)
        ok = box.addButton(yes, QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(ok)
        box.exec()
        return box.clickedButton() is ok

    def fly_to_queue(self):
        """A paper slip flies from the Print button into the queue, so you see the job go in."""
        root = self.centralWidget()
        a = QPointF(self.print_btn.mapTo(root, self.print_btn.rect().center()))
        b = QPointF(self.queue.mapTo(root, QPoint(self.queue.width() // 2, 14)))
        c = QPointF((a.x() + b.x()) / 2, min(a.y(), b.y()) - 140)       # arc over the preview
        slip = QLabel(root)
        slip.setPixmap(ticket_pixmap(QGuiApplication.palette().accent().color()))
        slip.setAttribute(Qt.WA_TransparentForMouseEvents)
        slip.resize(26, 34)
        slip.move((a - QPointF(13, 17)).toPoint())
        slip.show()
        slip.raise_()
        anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=700,
                                 easingCurve=QEasingCurve.InOutCubic)

        def step(t):
            p = a * (1 - t) ** 2 + c * (2 * (1 - t) * t) + b * t * t
            slip.move(int(p.x()) - 13, int(p.y()) - 17)
        anim.valueChanged.connect(step)
        anim.finished.connect(slip.deleteLater)
        anim.finished.connect(self.flash_newest_job)
        anim.start(QAbstractAnimation.DeleteWhenStopped)
        self._fly = anim

    def flash_newest_job(self):
        it = self.queue.item(0)
        if it is None:
            return
        c = QGuiApplication.palette().accent().color()
        c.setAlpha(70)
        it.setBackground(c)
        QTimer.singleShot(900, lambda: self.queue.row(it) >= 0 and it.setBackground(QBrush()))

    def choose_printer(self):
        d = PrinterDialog(self.worker, self)
        if d.exec() and d.chosen():
            name, addr = d.chosen()
            config.forget()
            m = lookup(name)
            from ..api import BLE_VERIFIED
            ble = not m.use_spp or m.name in BLE_VERIFIED
            config.save(name=name, address=addr, transport="ble" if ble else None)
            self.update_printer({})
            self.schedule()
            self.worker.refresh()

    def update_printer(self, st, keep_state=False):
        cfg = config.load()
        name = st.get("name") or cfg.get("name")
        self.p_name.setText(name or tr("No printer yet"))
        self.pick.setVisible(not name)
        self.p_dark.setText(tr("Darkness: {0}", DARKNESS_NAMES[self.dark.value() - 1]))
        if keep_state:
            return
        if st:
            parts = [st.get("state") or "connected"]
            if st.get("battery") is not None:
                parts.append(tr("{0}% battery", st['battery']))
            self.p_state.setText(" · ".join(parts).capitalize())
        elif name:
            how = cfg.get("port") or ("Bluetooth LE" if cfg.get("transport") == "ble" else "Bluetooth")
            self.p_state.setText(f"{self.model().name} · {how}")
        else:
            self.p_state.setText(tr("Found automatically on first print, or pick one."))

    def job_queued(self, jid, label):
        it = QListWidgetItem()
        self.queue.insertItem(0, it)
        info = getattr(self.worker, "jobs", {}).get(jid, {})
        est = info.get("seconds") if isinstance(info, dict) else None
        self.jobs[jid] = {"label": label, "state": "waiting", "est": est, "t0": None, "pct": 0,
                          "note": "", "item": it, "end": None, "error": ""}
        while self.queue.count() > 30:
            old = self.queue.takeItem(self.queue.count() - 1)
            for k in [k for k, j in self.jobs.items() if j["item"] is old]:
                del self.jobs[k]
        self.refresh_queue()

    def _job(self, jid, **changes):
        j = self.jobs.get(jid)
        if j:
            j.update(changes)
            self.refresh_queue()

    def job_started(self, jid):
        self._job(jid, state="printing", t0=time.monotonic(), note=tr("connecting…"))

    def job_estimate(self, jid, seconds):
        self._job(jid, est=seconds, t0=time.monotonic(), note="")      # countdown restarts once laid out

    def job_progress(self, jid, pct):
        self._job(jid, pct=pct)

    def job_blocked(self, jid, text):
        self._job(jid, note=text)

    def job_finished(self, jid, err):
        self._job(jid, state="failed" if err else "done", error=err, end=time.strftime("%H:%M"), note="")

    def refresh_queue(self):
        now = time.monotonic()
        ahead = 0.0
        for j in sorted(self.jobs.values(), key=lambda j: -self.queue.row(j["item"])):   # oldest first
            if j["state"] == "waiting":
                status = j["note"] or tr("waiting · starts in about {0}", protocol.format_eta(ahead))
            elif j["state"] == "printing":
                left = self.job_left(j, now)
                status = j["note"] or (tr("printing {0}% · about {1} left", j['pct'], protocol.format_eta(left))
                                       if left else tr("printing {0}% · finishing", j['pct']))
            elif j["state"] == "done":
                status = tr("printed at {0}", j['end'])
            else:
                status = tr("failed: {0}", j['error'])
            if j["state"] in ("waiting", "printing"):
                ahead += self.job_left(j, now)
            j["item"].setText(f"{j['label']}\n{status}")
        n = len(self.active_jobs())
        self.queue_summary.setText(tr("{0} · done in about {1}", n, protocol.format_eta(ahead)) if n else "")

    def showEvent(self, e):
        super().showEvent(e)
        self.restyle()

    def restyle(self, *_):
        # Windows sends the scheme change before Qt has the new palette; let it settle first.
        QTimer.singleShot(150, self._restyle)

    def _restyle(self):
        # palette(...) in stylesheets is resolved once, when the sheet is set, so on a light/dark
        # switch rebuild the style (fresh system palette) and re-set every sheet that uses it.
        app = QApplication.instance()
        app.setStyleSheet("")
        app.setStyle("windows11")
        app.setStyleSheet(STYLE)
        for w in app.allWidgets():
            ss = w.styleSheet()
            if ss:
                w.setStyleSheet("")
                w.setStyleSheet(ss)
        fluent_window(self)
        self.print_btn.setStyleSheet(f"QPushButton#print:enabled {{ color: {accent_text()}; }}")
        # Glyph icons are drawn in the text colour, which changes with light/dark.
        self.gear.setIcon(glyph_icon(GLYPH_SETTINGS, 18))
        self.p_icon.setPixmap(glyph_icon(GLYPH_PRINTER, 18).pixmap(18, 18))
        for i in range(self.nav.count()):
            it = self.nav.item(i)
            it.setIcon(glyph_icon(MODES[it.data(Qt.UserRole)][1], 18))

    def closeEvent(self, e):
        # Keep running in the tray so the print dialog and hotkey keep working.
        e.ignore()
        self.hide()
        if not self.settings.value("told_tray"):
            self.settings.setValue("told_tray", 1)
            QApplication.instance().tray.showMessage(
                APP, tr("Still running in the tray, so “iPreent” keeps working in print dialogs."), icon(), 4000)


# ---- tray + app ------------------------------------------------------------------------------

def local_ip():
    """This PC's address on the local network (the one other devices would use)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("192.168.0.1", 9))     # no packet is sent; just picks the LAN interface
            return sk.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def exe_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --tray'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pyw}" -m ipreent.desktop --tray'


def autostart(enable=None):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if enable is True:
            winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, exe_command())
        elif enable is False:
            try:
                winreg.DeleteValue(k, APP)
            except OSError:
                pass
        try:
            winreg.QueryValueEx(k, APP)
            return True
        except OSError:
            return False


class App(QApplication):
    def __init__(self, argv):
        super().__init__(argv)
        self.setApplicationName(APP)
        self.qt_translator = QTranslator()      # Qt's own texts (OK, Cancel, file dialogs); English if not shipped
        if i18n.language() != i18n.DEFAULT and self.qt_translator.load(
                "qtbase_" + i18n.language(), QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            self.installTranslator(self.qt_translator)
        self.setQuitOnLastWindowClosed(False)
        self.local_server = None            # the single-instance socket, set by main()
        self.setWindowIcon(icon())
        self.setStyle("windows11")
        f = QFont("Segoe UI Variable Text")
        f.setPointSizeF(9.5)
        self.setFont(f)
        self.setStyleSheet(STYLE)
        self.settings = QSettings(APP, APP)
        self.worker = Worker()
        self.win = MainWindow(self.worker, self.settings)
        self.styleHints().colorSchemeChanged.connect(self.win.restyle)

        w = self.worker
        w.queued.connect(self.win.job_queued)
        w.started.connect(self.win.job_started)
        w.progress.connect(self.win.job_progress)
        w.estimate.connect(self.win.job_estimate)
        w.blocked.connect(self.win.job_blocked)
        w.finished.connect(self.job_finished)
        w.status.connect(self.status)

        self.tray = QSystemTrayIcon(icon(), self)
        self.tray.setToolTip(APP)
        menu = QMenu()
        self.status_action = menu.addAction(tr("Printer: not checked yet"))
        self.status_action.setEnabled(False)
        menu.addSeparator()
        menu.addAction(tr("Print clipboard\tCtrl+Alt+P"), self.print_clipboard)
        menu.addAction(tr("Print file…"), self.print_file_dialog)
        menu.addAction(tr("Quick note…"), self.quick_note)
        menu.addAction(tr("Feed paper"), self.worker.feed)
        menu.addSeparator()
        self.dialog_action = menu.addAction(tr("Add “iPreent” to print dialogs"), self.toggle_printer)
        self.autostart_action = QAction(tr("Start with Windows"), menu, checkable=True)
        self.autostart_action.setChecked(autostart())
        self.autostart_action.toggled.connect(lambda on: autostart(on))
        menu.addAction(self.autostart_action)
        menu.addSeparator()
        self.api_action = QAction(tr("HTTP API"), menu, checkable=True)
        self.api_action.toggled.connect(self.toggle_api)
        menu.addAction(self.api_action)
        menu.addAction(tr("API settings…"), self.api_dialog)
        menu.addAction(tr("Open {0}", APP), self.show_window)
        menu.addAction(tr("Quit"), self.quit)
        menu.aboutToShow.connect(self.refresh_menu)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self.show_window() if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()
        self._menu = menu

        self.hotkey = HotkeyFilter(self.print_clipboard)
        self.installNativeEventFilter(self.hotkey)

        self.spool_jobs = set()
        for old in spool.leftover_jobs():
            if time.time() - old.stat().st_mtime > 3600:
                old.unlink(missing_ok=True)
            else:
                self.print_spooled(old)
        self.spool_timer = QTimer(self, interval=1000, timeout=self.poll_spool)
        self.spool_timer.start()
        self._printer_installed = None

        if not self.settings.value("api_token"):
            self.settings.setValue("api_token", secrets.token_urlsafe(18))
        self.server = Server(self.worker, self.api_print, self.api_defaults)
        self.start_api()

    def show_window(self):
        self.win.showNormal()
        self.win.raise_()
        self.win.activateWindow()

    def refresh_menu(self):
        self.api_action.blockSignals(True)
        self.api_action.setChecked(self.api_settings()[0])
        self.api_action.blockSignals(False)
        if self._printer_installed is None:
            self._printer_installed = spool.installed()
        self.dialog_action.setText(tr("Remove “iPreent” from print dialogs") if self._printer_installed
                                   else tr("Add “iPreent” to print dialogs"))

    def toggle_printer(self):
        on = spool.installed()
        ok = spool.uninstall() if on else spool.install()
        self._printer_installed = spool.installed()
        if not ok:
            self.tray.showMessage(APP, tr("That didn't work (admin permission is needed once)."),
                                  QSystemTrayIcon.Warning, 5000)
        elif not on:
            self.tray.showMessage(APP, tr("Done. Choose “iPreent” in any app's Print dialog. "
                                  "Keep this app running in the tray."), icon(), 6000)

    def job_finished(self, jid, err):
        self.win.job_finished(jid, err)
        if err:
            self.tray.showMessage(APP, tr("Print failed: {0}", err), QSystemTrayIcon.Warning, 5000)

    def status(self, st):
        self.win.update_printer(st)
        parts = [st.get("name") or st.get("model"), st.get("state") or "connected"]
        if st.get("battery") is not None:
            parts.append(f"{st['battery']}%")
        self.status_action.setText(" · ".join(p for p in parts if p))

    # -- quick actions --

    def print_items(self, label, make_items, method=None):
        snap = self.win.snapshot(method)
        self.worker.print_job(label, lambda w: MainWindow.build(make_items(w), w, **snap), self.win.energy())

    def print_clipboard(self):
        cb = self.clipboard()
        md = cb.mimeData()
        if md.hasImage():
            img = pil_from_qimage(cb.image())
            self.print_items(tr("Clipboard picture"), lambda w: [(img, False)])
        elif md.hasUrls():
            for u in md.urls():
                if u.isLocalFile():
                    self.print_path(u.toLocalFile())
        elif md.hasText() and md.text().strip():
            text = md.text()
            self.print_items(tr("Clipboard text"), lambda w: [(imaging.text_image(text, w), True)])
        else:
            self.tray.showMessage(APP, tr("The clipboard is empty."), icon(), 3000)

    def print_path(self, path, on_done=None, method=None, trim=None):
        trim = self.win.trim.isChecked() if trim is None else trim

        def items(width):
            if convert.kind(path) == "pdf":
                return [(im, False) for im in pdf_images(path, width, trim=trim)]
            return list(convert.to_images(path, width))

        snap = self.win.snapshot(method)
        self.worker.print_job(Path(path).name, lambda w: MainWindow.build(items(w), w, **snap),
                              self.win.energy(), on_done=on_done)

    def print_file_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(None, tr("Print file"), "")
        for p in paths:
            self.print_path(p)

    def quick_note(self):
        text, ok = QInputDialog.getMultiLineText(None, tr("Quick note"), tr("Text to print:"))
        if ok and text.strip():
            self.print_items(tr("Quick note"), lambda w: [(imaging.text_image(text, w), True)])

    # -- print dialog bridge --

    def poll_spool(self):
        job = spool.take_job()
        if job:
            self.tray.showMessage(APP, tr("Printing from the print dialog…"), icon(), 2000)
            self.print_spooled(job)

    def print_spooled(self, path):
        if path in self.spool_jobs:
            return
        self.spool_jobs.add(path)

        def done():
            path.unlink(missing_ok=True)
            self.spool_jobs.discard(path)
        self.print_path(str(path), on_done=done, method=self.win.dialog_quality.currentData(), trim=True)

    # -- HTTP API --

    def api_defaults(self):
        s = QSettings(APP, APP)    # own instance: called from server threads
        return {"dither": s.value("dither", "atkinson"), "darkness": int(s.value("darkness", 3)),
                "brightness": int(s.value("brightness", 0)), "contrast": int(s.value("contrast", 100)),
                "trim": s.value("trim", "true") == "true", "rotate": s.value("rotate", "true") == "true"}

    def api_print(self, label, make_items, o):
        snap = dict(method=o["method"], rotate=o["rotate"], brightness=o["brightness"], contrast=o["contrast"])
        return self.worker.print_job(label, lambda w: MainWindow.build(make_items(w), w, **snap),
                                     DARKNESS[o["darkness"] - 1], o["copies"])

    def api_settings(self):
        s = self.settings
        return (s.value("api_enabled", "false") == "true", int(s.value("api_port", 8787)),
                s.value("api_lan", "false") == "true", s.value("api_token"))

    def toggle_api(self, on):
        self.settings.setValue("api_enabled", "true" if on else "false")
        self.start_api()
        if on and not self.server.running:
            self.tray.showMessage(APP, tr("The API couldn't start: {0}", self.server.error), QSystemTrayIcon.Warning, 5000)

    def start_api(self):
        on, port, lan, token = self.api_settings()
        self.server.stop()
        if on:
            self.server.start("0.0.0.0" if lan else "127.0.0.1", port, token)
        self.win.api_label.setText(self.api_summary())

    def api_summary(self):
        on, port, lan, _ = self.api_settings()
        if not on:
            return tr("API off")
        if not self.server.running:
            return tr("API not running ({0})", self.server.error)
        host = local_ip() if lan else "127.0.0.1"
        return tr("API on http://{0}:{1}", host, port) + (tr(" (token needed)") if lan else "")

    def api_dialog(self):
        on, port, lan, token = self.api_settings()
        d = QDialog(self.win if self.win.isVisible() else None)
        d.setWindowTitle(tr("API settings"))
        enabled = QCheckBox(tr("Accept print jobs from other programs"), checked=on)
        port_box = QSpinBox(minimum=1024, maximum=65535, value=port)
        lan_box = QCheckBox(tr("Allow other devices on my network (needs the token)"), checked=lan)
        tok = QLineEdit(token, readOnly=True)
        new = QPushButton(tr("New token"))
        new.clicked.connect(lambda: tok.setText(secrets.token_urlsafe(18)))
        help_ = QLabel()
        help_.setTextInteractionFlags(Qt.TextSelectableByMouse)
        help_.setStyleSheet("font-family: Consolas, monospace; font-size: 11px")

        def update_help():
            host = local_ip() if lan_box.isChecked() else "127.0.0.1"
            auth = f' -H "Authorization: Bearer {tok.text()}"' if lan_box.isChecked() else ""
            url = f"http://{host}:{port_box.value()}"
            help_.setText(f'curl{auth} -X POST {url}/text -d "Hello"\n'
                          f'curl{auth} -X POST {url}/print --data-binary @photo.jpg\n'
                          "All endpoints: README > Windows app > API")
        for sig in (lan_box.toggled, port_box.valueChanged, tok.textChanged):
            sig.connect(update_help)
        update_help()
        form = QFormLayout(d)
        form.addRow(enabled)
        form.addRow(tr("Port"), port_box)
        form.addRow(lan_box)
        row = QHBoxLayout()
        row.addWidget(tok, 1)
        row.addWidget(new)
        form.addRow(tr("Token"), row)
        form.addRow(help_)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec():
            s = self.settings
            s.setValue("api_enabled", "true" if enabled.isChecked() else "false")
            s.setValue("api_port", port_box.value())
            s.setValue("api_lan", "true" if lan_box.isChecked() else "false")
            s.setValue("api_token", tok.text())
            self.start_api()
            if enabled.isChecked() and not self.server.running:
                QMessageBox.warning(None, APP, tr("The API couldn't start: {0}", self.server.error))

    def restart_to_apply_language(self):
        """The windows are built with their texts, so a new language needs a new process (a print in progress
        is never interrupted: then the language applies the next time the app starts)."""
        if self.win.active_jobs():
            QMessageBox.information(self.win, APP, tr("The language changes the next time the app starts "
                                                      "(a print is in progress)."))
            return
        if self.local_server is not None:               # let the new process become the one that is running
            self.local_server.close()
            QLocalServer.removeServer("ipreent-desktop")
        self.server.stop()
        self.tray.hide()
        args = [] if getattr(sys, "frozen", False) else ["-m", "ipreent.desktop"]
        if QProcess.startDetached(sys.executable, args):
            self.quit()
        else:
            QMessageBox.information(self.win, APP, tr("The language changes the next time the app starts."))

    # -- other instances hand their arguments to us --

    def handle_args(self, args):
        tray_only = "--tray" in args
        files = [a for a in args if not a.startswith("--") and Path(a).exists()]
        if files:
            self.win.add_sources(files)
        if files or not tray_only:
            self.show_window()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("iPreent.Desktop")

    app = App(sys.argv[:1])
    sock = QLocalSocket()
    sock.connectToServer("ipreent-desktop")
    if sock.waitForConnected(300):           # already running: pass the arguments on
        sock.write("\0".join(args or ["--show"]).encode())
        sock.waitForBytesWritten(1000)
        return 0
    server = QLocalServer()
    QLocalServer.removeServer("ipreent-desktop")
    server.listen("ipreent-desktop")
    app.local_server = server

    def incoming():
        c = server.nextPendingConnection()

        def read():
            app.handle_args(bytes(c.readAll()).decode().split("\0"))
        c.readyRead.connect(read)
    server.newConnection.connect(incoming)
    app.handle_args(args)
    return app.exec()
