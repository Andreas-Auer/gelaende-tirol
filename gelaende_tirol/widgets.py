# -*- coding: utf-8 -*-
"""Eigene Bedienelemente: Bügel mit Schloss und Auswahlfeld mit Vorschlägen."""
import os
import re

from qgis.PyQt.QtCore import (QEvent, QLocale, QObject, QPoint, QPointF,
                              QRect, QRectF, QSize, Qt, QTimer, pyqtSignal)
from qgis.PyQt.QtGui import (QColor, QIcon, QPainter, QPainterPath, QPalette,
                             QPen, QPixmap)
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import (QAbstractItemView, QAbstractSpinBox,
                                 QApplication, QComboBox, QDoubleSpinBox,
                                 QInputDialog, QLineEdit,
                                 QSizePolicy, QStyle,
                                 QStyleOptionComboBox, QStylePainter,
                                 QToolTip, QWidget)

GERMAN = QLocale(QLocale.Language.German, QLocale.Country.Austria)
GERMAN.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)


def fmt_num(v, dec=3):
    """Zahl mit Dezimalkomma, ohne überflüssige Nullen."""
    s = ("%.*f" % (dec, v)).rstrip("0").rstrip(".")
    return s.replace(".", ",")


def fmt_list(v):
    """Listenwert: mindestens eine Kommastelle (5,0), mehr nur wenn nötig."""
    s = fmt_num(v)
    return s if "," in s else s + ",0"


def parse_num(text):
    """Liest „2,5“ und „2.5“ gleichermaßen. None, wenn keine Zahl."""
    m = re.search(r"-?\d+(?:[.,]\d+)?", text or "")
    return float(m.group(0).replace(",", ".")) if m else None


class _UnitLineEdit(QLineEdit):
    """Texteingabe, die eine graue Einheit direkt hinter die Zahl zeichnet.
    Die Lage ergibt sich bei jedem Zeichnen aus der tatsächlichen
    Textposition (Cursor), daher stimmt sie auch während des Tippens."""

    GAP = 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.unit = ""

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        txt = self.text()
        if not self.unit or not txt:
            return
        fm = self.fontMetrics()
        pos = max(0, min(self.cursorPosition(), len(txt)))
        cur = self.cursorRect()
        end = (cur.center().x() + fm.horizontalAdvance(txt)
               - fm.horizontalAdvance(txt[:pos]))
        x = end + self.GAP
        w = fm.horizontalAdvance(self.unit)
        if x + w > self.width() - 2:
            return
        p = QPainter(self)
        col = self.palette().color(QPalette.ColorRole.Text)
        col.setAlpha(120)
        p.setPen(col)
        p.drawText(QRect(x, cur.top(), w + 2, cur.height()),
                   int(Qt.AlignmentFlag.AlignLeft |
                       Qt.AlignmentFlag.AlignVCenter), self.unit)
        p.end()


class UnitSpin(QDoubleSpinBox):
    """Zahlenfeld mit Dezimalkomma (Punkt wird umgewandelt) und grauer,
    nicht editierbarer Einheit direkt hinter der Zahl."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._edit = _UnitLineEdit(self)
        self.setLineEdit(self._edit)
        self.setLocale(GERMAN)
        self.setGroupSeparatorShown(False)
        self._unit_text = ""

    # Einheit statt Qt-Suffix: grau und nicht Teil des Textes
    def setSuffix(self, s):  # noqa: N802
        self._unit_text = (s or "").strip()
        self._edit.unit = self._unit_text
        self._edit.update()

    def suffix(self):
        return (" " + self._unit_text) if self._unit_text else ""

    def validate(self, text, pos):
        return super().validate(text.replace(".", ","), pos)

    def valueFromText(self, text):  # noqa: N802
        v = parse_num(text)
        return v if v is not None else self.value()

    def textFromValue(self, v):  # noqa: N802
        return GERMAN.toString(float(v), "f", self.decimals())


class LinkBracket(QWidget):
    """Schmaler Bügel zwischen zwei Feldern, Schloss links daneben."""

    toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._locked = True
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed,
                           QSizePolicy.Policy.Expanding)
        self._update_tip()

    def sizeHint(self):  # noqa: N802
        return QSize(26, 56)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(26, 40)

    def isChecked(self):  # noqa: N802
        return self._locked

    def setChecked(self, on):  # noqa: N802
        on = bool(on)
        if on != self._locked:
            self._locked = on
            self._update_tip()
            self.update()
            self.toggled.emit(on)

    def _update_tip(self):
        """Der Tooltip wird vom Bedienfeld gesetzt."""

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._locked)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        col = QColor(80, 80, 80) if self._locked else QColor(165, 165, 165)
        pen = QPen(col, 1.2)
        if not self._locked:
            pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        y1, y2 = h * 0.25, h * 0.75
        xv = w - 8.0
        p.drawLine(QPointF(xv, y1), QPointF(w - 1, y1))
        p.drawLine(QPointF(xv, y2), QPointF(w - 1, y2))
        p.drawLine(QPointF(xv, y1), QPointF(xv, y2))
        # Schloss links neben dem Bügel
        cx, cy = 7.0, h / 2.0
        p.setPen(QPen(col, 1.2))
        p.setBrush(col)
        p.drawRoundedRect(QRectF(cx - 3.5, cy - 0.5, 7, 5.5), 1, 1)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        sx = cx - 2.2 if self._locked else cx + 0.2
        path.moveTo(sx, cy - 0.5)
        path.lineTo(sx, cy - 2.6)
        path.arcTo(QRectF(sx, cy - 5.0, 4.4, 4.8), 180, -180)
        path.lineTo(sx + 4.4, cy - (0.5 if self._locked else 2.0))
        p.drawPath(path)
        p.end()


CUSTOM = "custom"


class ValueBox(QComboBox):
    """Auswahl aus festen Werten und „Benutzerdefiniert …“. Die Zahl steht mit
    Dezimalkomma, die Einheit grau dahinter. Eigene Werte über ein Fenster,
    das Komma und Punkt annimmt."""

    valueChanged = pyqtSignal(float)

    def __init__(self, presets, value, unit="", title="Eigener Wert",
                 parent=None, none_label=None):
        super().__init__(parent)
        self._none = none_label     # z. B. „Keine“: Wert 0 bedeutet aus
        self._unit = unit
        self._title = title
        self._presets = list(presets)
        self._value = float(value)
        self._shown = []
        self._refill()
        self.activated.connect(self._picked)

    def _refill(self):
        self.blockSignals(True)
        self.clear()
        vals = list(self._presets)
        if self._value > 0 and not any(abs(v - self._value) < 1e-9
                                       for v in vals):
            vals.append(self._value)        # eigener Wert als eigener Eintrag
            vals.sort()
        if self._none:
            vals = [0.0] + vals
        self._shown = vals
        for v in vals:
            if v == 0.0 and self._none:
                self.addItem(self._none, 0.0)
            else:
                self.addItem("%s %s" % (fmt_list(v), self._unit), v)
        self.addItem("Benutzerdefiniert …", CUSTOM)
        self._sync_index()
        self.blockSignals(False)
        self.update()

    def _sync_index(self):
        i = -1
        for k, v in enumerate(self._shown):
            if abs(v - self._value) < 1e-9:
                i = k
        self.setCurrentIndex(i)

    def setUnit(self, unit):  # noqa: N802
        self._unit = unit
        self._refill()

    def setPresets(self, presets):  # noqa: N802
        self._presets = list(presets)
        self._refill()

    def value(self):
        return self._value

    def setValue(self, v, emit=False):  # noqa: N802
        self._value = float(v)
        self._refill()
        if emit:
            self.valueChanged.emit(self._value)

    def _picked(self, index):
        data = self.itemData(index)
        if data == CUSTOM:
            txt, ok = QInputDialog.getText(
                self, self._title, "Wert in %s eingeben (Komma oder Punkt "
                "möglich):" % self._unit, text=fmt_num(self._value))
            v = parse_num(txt) if ok else None
            if v is None or v <= 0:
                self.setValue(self._value)
                return
            self.setValue(v, emit=True)
        elif data is not None:
            self.setValue(data, emit=True)

    def paintEvent(self, _e):  # noqa: N802
        p = QStylePainter(self)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        opt.currentText = ""
        p.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
        r = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt,
            QStyle.SubControl.SC_ComboBoxEditField, self)
        r = r.adjusted(3, 0, 0, 0)
        al = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        p.setPen(self.palette().color(QPalette.ColorRole.ButtonText))
        if self._none and self._value == 0.0:
            p.drawText(r, al, self._none)
            p.end()
            return
        num = fmt_list(self._value)
        p.drawText(r, al, num)
        if self._unit:
            p.setPen(QColor("gray"))
            p.drawText(r.adjusted(self.fontMetrics().horizontalAdvance(num)
                                  + 4, 0, 0, 0), al, self._unit)
        p.end()


class TipDelay(QObject):
    """Zeigt Tooltips der Plugin-Elemente erst nach TIP_DELAY ms Verweilen.
    Wird auf die einzelnen Widgets gesetzt (nicht anwendungsweit)."""

    TIP_DELAY = 1000
    QT_WAKEUP = 700         # Ersatzwert, falls der Stil keinen Wert liefert

    def __init__(self, parent=None):
        super().__init__(parent)
        # Qt meldet den Tooltip-Wunsch erst nach seiner eigenen Weckzeit.
        # Sie hängt vom Stil des Systems ab, daher von dort lesen.
        try:
            wake = QApplication.style().styleHint(
                QStyle.StyleHint.SH_ToolTip_WakeUpDelay)
            if wake > 0:
                self.QT_WAKEUP = wake
        except (AttributeError, RuntimeError):
            pass
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show)
        self._target = None
        self._pos = QPoint()
        self._shown = set()

    def watch(self, root):
        for w in [root] + root.findChildren(QWidget):
            if id(w) not in self._shown:
                w.installEventFilter(self)
                self._shown.add(id(w))
                w.destroyed.connect(lambda _=None, k=id(w):
                                    self._shown.discard(k))

    def _tip_for(self, w, pos):
        view = w.parent()
        if isinstance(view, QAbstractItemView) and w is view.viewport():
            idx = view.indexAt(pos)
            if idx.isValid():
                t = idx.data(Qt.ItemDataRole.ToolTipRole)
                if t:
                    return t
            return view.toolTip()
        return w.toolTip()

    def eventFilter(self, obj, ev):  # noqa: N802
        t = ev.type()
        if t == QEvent.Type.ToolTip:
            try:
                if not self._tip_for(obj, ev.pos()):
                    return False        # weiter an das übergeordnete Element
            except RuntimeError:
                return False
            self._target = obj
            self._pos = ev.pos()
            self._global = ev.globalPos()
            self._timer.start(max(0, self.TIP_DELAY - self.QT_WAKEUP))
            return True
        if t in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress,
                 QEvent.Type.Wheel, QEvent.Type.Hide):
            if obj is self._target:
                self._timer.stop()
                self._target = None
                QToolTip.hideText()
        return False

    def _show(self):
        w = self._target
        if w is None:
            return
        try:
            text = self._tip_for(w, self._pos)
        except RuntimeError:
            return
        if text:
            QToolTip.showText(self._global, text, w)


class WheelGuard(QObject):
    """Auswahl- und Zahlenfelder reagieren auf das Mausrad nur mit Fokus.
    Sonst geht das Mausrad an die Scrollleiste des Panels, damit beim
    Scrollen keine Werte versehentlich verändert werden."""

    def __init__(self, scrollbar, parent=None):
        super().__init__(parent)
        self._bar = scrollbar

    def watch(self, root):
        for w in root.findChildren((QComboBox, QAbstractSpinBox)):
            if not w.property("wheelguard"):
                w.setProperty("wheelguard", True)
                w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                w.installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Type.Wheel and not obj.hasFocus():
            QApplication.sendEvent(self._bar, ev)
            return True
        return False


# ----------------------------------------------------------------------
# Symbole der Ausschnittliste (SVG-Vorlagen im Ordner icons)
# ----------------------------------------------------------------------
ICON_DIR = os.path.join(os.path.dirname(__file__), "icons")
GREY = QColor(176, 176, 176)        # nicht aktiv bzw. ausgeblendet
DARK = QColor(94, 94, 94)           # Lupe


def accent_color(widget=None):
    """Akzentfarbe des Systems (wie die Schalter). Ist sie sehr hell, wird
    sie für Linien auf weißem Grund etwas abgedunkelt."""
    pal = widget.palette() if widget is not None else QApplication.palette()
    c = QColor(pal.color(QPalette.ColorRole.Highlight))
    lum = (0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF())
    if lum > 0.55:
        c = c.darker(150)
    return c


def svg_icon(name, c1, c2=None, size=16, selected=None):
    """Symbol aus einer SVG-Vorlage mit eingesetzten Farben, scharf auch auf
    hochauflösenden Bildschirmen. selected: Farbe in markierten Zeilen
    (sonst verschwände ein blaues Symbol auf der blauen Markierung)."""
    with open(os.path.join(ICON_DIR, name + ".svg"), encoding="utf-8") as fh:
        svg = fh.read()
    icon = QIcon()
    modes = [(QIcon.Mode.Normal, c1, c2 or c1)]
    if selected is not None:
        modes.append((QIcon.Mode.Selected, selected, selected))
    for mode, a, b in modes:
        rend = QSvgRenderer(svg.replace("{c1}", QColor(a).name()).replace(
            "{c2}", QColor(b).name()).encode("utf-8"))
        for scale in (1, 2, 3):
            pm = QPixmap(size * scale, size * scale)
            pm.fill(Qt.GlobalColor.transparent)
            pt = QPainter(pm)
            pt.setRenderHint(QPainter.RenderHint.Antialiasing)
            rend.render(pt)
            pt.end()
            pm.setDevicePixelRatio(scale)
            icon.addPixmap(pm, mode)
    return icon
