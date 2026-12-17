# -*- coding: utf-8 -*-
"""Kartenwerkzeug für den Ausschnitt.

Klick                         → Mittelpunkt setzen
Ziehen auf freier Fläche      → neues Rechteck aufziehen (achsparallel),
                                mit gedrückter Shift-Taste ein Quadrat
Ziehen innerhalb des Rechtecks → Rechteck verschieben
Enter                         → übernehmen und beenden
Esc                           → abbrechen (Stand vor dem Einschalten)
"""
from qgis.gui import QgsMapTool
from qgis.PyQt.QtCore import QEvent, Qt
from qgis.PyQt.QtGui import QCursor

DRAG_PX = 4  # ab dieser Mausbewegung gilt ein Klick als Ziehen


class AreaTool(QgsMapTool):
    def __init__(self, canvas, dock):
        super().__init__(canvas)
        self.dock = dock
        self._reset()
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor))

    def _reset(self):
        self.press_px = None
        self.press_map = None
        self.action = None      # "move" | "new"
        self.dragging = False
        self.last_map = None

    def canvasPressEvent(self, e):  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.press_px = e.pos()
        self.press_map = e.mapPoint()
        self.action = "move" if self.dock.area_contains(self.press_map) else "new"
        self.dragging = False
        if self.action == "move":
            self.dock.begin_move()

    def canvasMoveEvent(self, e):  # noqa: N802
        if self.press_px is None:
            inside = self.dock.area_contains(e.mapPoint())
            self.canvas().setCursor(QCursor(
                Qt.CursorShape.SizeAllCursor if inside
                else Qt.CursorShape.CrossCursor))
            return
        if not self.dragging:
            if (e.pos() - self.press_px).manhattanLength() < DRAG_PX:
                return
            self.dragging = True
        self.last_map = e.mapPoint()
        if self.action == "move":
            self.dock.move_area(self.press_map, e.mapPoint())
        else:
            self.dock.draw_area(self.press_map, e.mapPoint(),
                                self._shift(e.modifiers()))

    @staticmethod
    def _shift(mods):
        return bool(mods & Qt.KeyboardModifier.ShiftModifier)

    def canvasReleaseEvent(self, e):  # noqa: N802
        if self.press_px is None or e.button() != Qt.MouseButton.LeftButton:
            return
        if not self.dragging:
            self.dock.set_center(e.mapPoint())
        elif self.action == "move":
            self.dock.move_area(self.press_map, e.mapPoint())
        else:
            self.dock.draw_area(self.press_map, e.mapPoint(),
                                self._shift(e.modifiers()))
        self._reset()

    def _shift_changed(self, e):
        """Shift während des Aufziehens gedrückt oder losgelassen: Vorschau
        sofort umschalten, ohne dass die Maus bewegt werden muss."""
        if (e.key() == Qt.Key.Key_Shift and self.dragging and
                self.action == "new" and self.last_map is not None):
            # gedrückt = Quadrat, losgelassen = Rechteck (die Modifier eines
            # Shift-Ereignisses selbst sind je nach Plattform uneinheitlich)
            self.dock.draw_area(self.press_map, self.last_map,
                                e.type() == QEvent.Type.KeyPress)
            return True
        return False

    def keyReleaseEvent(self, e):  # noqa: N802
        if self._shift_changed(e):
            e.accept()

    def keyPressEvent(self, e):  # noqa: N802
        if self._shift_changed(e):
            e.accept()
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            e.accept()
            self.dock.tool_confirm()
        elif e.key() == Qt.Key.Key_Escape:
            e.accept()
            self.dock.tool_cancel()

    def deactivate(self):
        self._reset()
        super().deactivate()
