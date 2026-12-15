# -*- coding: utf-8 -*-
"""Darstellung der Ausschnitte auf der Karte.

Aktiver Ausschnitt: kräftiger blauer Rahmen, Schraffur, dünnes Kreuz in der
Mitte, Name links oben. Andere Ausschnitte: kräftiger grauer Rahmen und Name
links oben. Alles mit weißer Kontur, damit es auf Schummerung, Orthofoto und
Grundkarte gleich gut lesbar bleibt. Die Elemente sind Teil der Kartenansicht,
keine Layer: Sie erscheinen daher nicht in der Textur „Kartenansicht“.
"""
from qgis.core import QgsPointXY, QgsRectangle
from qgis.gui import QgsMapCanvasItem
from qgis.PyQt.QtCore import QPointF, Qt
from qgis.PyQt.QtGui import (QBrush, QColor, QFont, QFontMetricsF,
                             QPainterPath, QPen, QPolygonF)

BLUE = QColor(30, 100, 210)          # fest, unabhängig vom System
GREY = QColor(70, 70, 70)
WHITE = QColor(255, 255, 255, 230)
FRAME_W = 3.0                        # Rahmen
CASING_W = 5.0                       # weiße Kontur unter dem Rahmen
CROSS_W = 1.5                        # Kreuz
CROSS_SIZE = 20.0
TEXT_PX = 12
PAD = 6.0                            # Abstand des Namens zur Ecke
Z_OTHER = 10
Z_ACTIVE = 20


class CutItem(QgsMapCanvasItem):
    def __init__(self, canvas):
        super().__init__(canvas)
        self._canvas = canvas
        self._pts = []                   # Ecken in Kartenkoordinaten
        self._center = None
        self.active = False
        self.name = ""
        self.setZValue(Z_OTHER)

    # --- Daten
    def set_shape(self, pts, center=None, name="", active=False):
        self._pts = [QgsPointXY(p) for p in pts]
        self._center = QgsPointXY(center) if center is not None else None
        self.name = name
        self.active = active
        self.setZValue(Z_ACTIVE if active else Z_OTHER)
        self.updatePosition()
        self.update()

    def clear(self):
        self._pts = []
        self._center = None
        self.updatePosition()
        self.update()

    def points(self):
        return list(self._pts)

    # --- Lage in der Karte
    def updatePosition(self):  # noqa: N802
        if not self._pts:
            self.setRect(QgsRectangle())
            return
        r = QgsRectangle(self._pts[0], self._pts[0])
        for p in self._pts[1:]:
            r.combineExtentWith(p.x(), p.y())
        # Rand für Rahmen, Kreuz und Namen in Bildschirmpixeln
        mupp = self._canvas.mapUnitsPerPixel()
        r.grow(mupp * (CROSS_SIZE + CASING_W + 2))
        self.setRect(r)

    def _screen(self, p):
        return self.toCanvasCoordinates(p) - self.pos()

    # --- Zeichnen
    def paint(self, painter, option=None, widget=None):
        if len(self._pts) < 3:
            return
        poly = QPolygonF([self._screen(p) for p in self._pts])
        poly.append(poly[0])
        color = BLUE if self.active else GREY
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)

        if self.active:
            painter.setPen(Qt.PenStyle.NoPen)
            c = QColor(BLUE)
            c.setAlpha(110)
            painter.setBrush(QBrush(c, Qt.BrushStyle.BDiagPattern))
            painter.drawPolygon(poly)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        for col, w in ((WHITE, CASING_W), (color, FRAME_W)):
            pen = QPen(col, w)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            painter.setPen(pen)
            painter.drawPolygon(poly)

        if self.active and self._center is not None:
            c = self._screen(self._center)
            h = CROSS_SIZE / 2.0
            for col, w in ((WHITE, CROSS_W + 2.0), (BLUE, CROSS_W)):
                painter.setPen(QPen(col, w))
                painter.drawLine(QPointF(c.x() - h, c.y()),
                                 QPointF(c.x() + h, c.y()))
                painter.drawLine(QPointF(c.x(), c.y() - h),
                                 QPointF(c.x(), c.y() + h))

        if self.name:
            self._paint_name(painter, poly, color)

    def _paint_name(self, painter, poly, color):
        """Name waagrecht in der Ecke, die am Bildschirm links oben liegt,
        innerhalb des Rahmens. Ausgeblendet, wenn der Rahmen zu schmal ist."""
        corners = [poly[i] for i in range(poly.count() - 1)]
        xs = [p.x() for p in corners]
        ys = [p.y() for p in corners]
        font = QFont()
        font.setPixelSize(TEXT_PX)
        font.setBold(True)
        fm = QFontMetricsF(font)
        tw = fm.horizontalAdvance(self.name)
        if max(xs) - min(xs) < tw + 2 * PAD or \
                max(ys) - min(ys) < fm.height() + 2 * PAD:
            return
        corner = min(corners, key=lambda p: p.x() + p.y())
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        # Ecke um PAD Richtung Mitte verschieben, Text nach rechts unten
        dx, dy = cx - corner.x(), cy - corner.y()
        ln = max((dx * dx + dy * dy) ** 0.5, 1e-6)
        x = corner.x() + dx / ln * PAD * 1.4
        y = corner.y() + dy / ln * PAD * 1.4
        path = QPainterPath()
        path.addText(QPointF(x, y + fm.ascent()), font, self.name)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(WHITE, 3.0)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        painter.drawPath(path)
