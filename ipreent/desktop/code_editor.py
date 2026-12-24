"""The QR code and Barcode editors: choose a kind, fill in its fields (from codes.json), size and text below."""
from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QCalendarWidget, QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QPlainTextEdit, QScrollArea, QVBoxLayout, QWidget, QWidgetAction)

from .. import codes
from ..i18n import tr


class DateEdit(QLineEdit):
    """A date and time as text (2027-03-20 19:30), with a calendar behind its button."""

    def __init__(self, text, hint):
        super().__init__(text, placeholderText=hint)
        self.hint = hint
        pick = QAction("\U0001F4C5", self, toolTip=tr("Choose the day"))
        pick.setIcon(self.style().standardIcon(self.style().StandardPixmap.SP_ArrowDown))
        pick.triggered.connect(self.open_calendar)
        self.addAction(pick, QLineEdit.TrailingPosition)

    def open_calendar(self):
        menu = QMenu(self)
        cal = QCalendarWidget()
        day = QDate.fromString(self.text()[:10], "yyyy-MM-dd")
        if day.isValid():
            cal.setSelectedDate(day)
        cal.clicked.connect(lambda d: (self.setText(d.toString("yyyy-MM-dd") + (self.text()[10:] or self.hint[10:])),
                                       menu.close()))
        action = QWidgetAction(menu)
        action.setDefaultWidget(cal)
        menu.addAction(action)
        menu.popup(self.mapToGlobal(self.rect().bottomLeft()))


class CodeEditor(QWidget):
    changed = Signal()

    def __init__(self, group, saved):
        """[saved] is what `state` returned last time."""
        super().__init__()
        self.group = group
        self.kinds = codes.kinds(group)
        self.values = {k: dict(v) for k, v in (saved.get("values") or {}).items() if isinstance(v, dict)}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.kind_box = QComboBox(maxVisibleItems=20)
        for k in self.kinds:
            self.kind_box.addItem(k.name, k.id)
        self.kind_box.setCurrentIndex(max(0, self.kind_box.findData(saved.get("kind"))))
        self.kind_box.setAccessibleName(codes.text("type"))
        self.help = QLabel(objectName="subtle", wordWrap=True)
        v.addWidget(self.kind_box)
        v.addWidget(self.help)

        columns = QHBoxLayout()
        box = QWidget(objectName="paperHolder")
        self.form = QFormLayout(box)
        self.form.setContentsMargins(0, 0, 8, 0)
        area = QScrollArea(objectName="paperArea", widgetResizable=True, frameShape=QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.viewport().setObjectName("paperView")
        area.setWidget(box)
        columns.addWidget(area, 3)
        options = QWidget()
        options.setMaximumWidth(250)                     # the fields need the room more
        side = QFormLayout(options)
        side.setContentsMargins(8, 0, 0, 0)
        self.size_box = QComboBox()
        for s in codes.SIZES:
            self.size_box.addItem(codes.text(s), s)
        self.size_box.setCurrentIndex(max(0, self.size_box.findData(
            saved.get("size") or ("medium" if group == "qr" else "large"))))
        side.addRow(codes.text("size"), self.size_box)
        self.level_box = QComboBox(toolTip=tr("How much of the code can be damaged and still scan; more makes it denser"))
        for level, share in zip(codes.LEVELS, (7, 15, 25, 30)):
            self.level_box.addItem(f"{level} · {share} %", level)
        self.level_box.setCurrentIndex(max(0, self.level_box.findData(saved.get("level") or "M")))
        self.details = QCheckBox(codes.text("details"))
        self.details.setChecked(saved.get("details", True) is True)
        self.along = QCheckBox(codes.text("turn"))
        self.along.setChecked(saved.get("along") is True)
        if group == "qr":
            side.addRow(codes.text("level"), self.level_box)
            side.addRow(self.details)
        else:
            side.addRow(self.along)
        self.caption = QLineEdit(str(saved.get("caption") or ""), placeholderText=codes.text("caption"))
        side.addRow(self.caption)
        columns.addWidget(options, 2, Qt.AlignTop)
        v.addLayout(columns, 1)
        self.message = QLabel(wordWrap=True)
        v.addWidget(self.message)

        self.fill()
        self.kind_box.currentIndexChanged.connect(self.fill)
        for sig in (self.size_box.currentIndexChanged, self.level_box.currentIndexChanged, self.details.toggled,
                    self.along.toggled, self.caption.textChanged):
            sig.connect(lambda *_: self.changed.emit())

    @property
    def kind(self):
        return codes.kind(self.kind_box.currentData())

    def fill(self, *_):
        """The fields of the chosen kind, with what was typed in them before."""
        k = self.kind
        self.help.setText(k.help)
        self.along.setVisible(self.group == "bar" and not k.square)
        while self.form.rowCount():
            self.form.removeRow(0)
        values = self.values.setdefault(k.id, {})
        self.rows = {}
        for f in k.fields:
            old = str(values.get(f.key) or "")
            if f.type == "choice":
                w = QComboBox()
                for key, name in f.options:
                    w.addItem(name, key)
                w.setCurrentIndex(max(0, w.findData(old)))
                values[f.key] = w.currentData()
                w.currentIndexChanged.connect(lambda _=0, w=w, key=f.key: self.put(key, w.currentData()))
            elif f.type == "check":
                w = QCheckBox(f.label)
                w.setChecked(old == "yes")
                w.toggled.connect(lambda on, key=f.key: self.put(key, "yes" if on else ""))
            elif f.type == "lines":
                w = QPlainTextEdit(old, placeholderText=f.hint, tabChangesFocus=True)
                w.setFixedHeight(64)
                w.textChanged.connect(lambda w=w, key=f.key: self.put(key, w.toPlainText()))
            else:
                w = DateEdit(old, f.hint) if f.type == "date" else QLineEdit(old, placeholderText=f.hint)
                w.textChanged.connect(lambda text, key=f.key: self.put(key, text))
            if f.type == "check":
                self.form.addRow(w)
            else:
                self.form.addRow(f.label, w)
            self.rows[f.key] = w
        self.show_rows()
        self.changed.emit()

    def show_rows(self):
        values = self.values[self.kind.id]
        for f in self.kind.fields:
            self.form.setRowVisible(self.rows[f.key], f.shown(values))

    def put(self, key, value):
        self.values[self.kind.id][key] = value
        self.show_rows()
        self.changed.emit()

    def make(self, width, dpi):
        """The Code to print, or None with the reason under the form."""
        try:
            code = codes.make(self.kind.id, self.values[self.kind.id], width, self.size_box.currentData(),
                              self.level_box.currentData(), self.caption.text(), self.along.isChecked(),
                              self.group == "qr" and self.details.isChecked())
        except codes.CodeError as e:
            unfinished = e.key in ("need", "need_name")         # still typing: no need to shout
            self.say(str(e), "palette(placeholder-text)" if unfinished else "#c0392b")
            return None
        self.say(code.note(dpi), "#b9770e")
        return code

    def wanted_height(self):
        """Room for the fields (more than about seven scroll) and never less than the options beside them need."""
        rows = sum(72 if f.type == "lines" else 34 for f in self.kind.fields)
        return 130 + min(230, max(140, rows))

    def say(self, text, color):
        self.message.setStyleSheet(f"color: {color}")
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def state(self):
        """What to remember: everything but passwords and secret keys."""
        secret = {k.id: {f.key for f in k.fields if f.type == "secret"} for k in self.kinds}
        return {"kind": self.kind.id, "size": self.size_box.currentData(), "level": self.level_box.currentData(),
                "details": self.details.isChecked(), "along": self.along.isChecked(), "caption": self.caption.text(),
                "values": {k: {key: x for key, x in v.items() if x and key not in secret[k]}
                           for k, v in self.values.items() if k in secret}}
