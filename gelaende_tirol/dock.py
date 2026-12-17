# -*- coding: utf-8 -*-
"""Bedienfeld: Überschrift, Kartenknöpfe, Reiter 1. Ausschnitt / 2. Gelände /
3. Output, Exportieren."""
import copy
import json
import os
import re
import tempfile
import uuid
from datetime import datetime

import numpy as np

from qgis.core import (Qgis, QgsApplication, QgsBilinearRasterResampler,
                       QgsCoordinateReferenceSystem, QgsCubicRasterResampler,
                       QgsCoordinateTransform, QgsGeometry,
                       QgsMapRendererParallelJob, QgsMapSettings, QgsPointXY,
                       QgsMessageLog, QgsProject, QgsRasterLayer,
                       QgsRectangle, QgsSettings)
from qgis.PyQt.QtCore import (QEvent, QObject, QRect, QSize, Qt, QTimer,
                              pyqtSignal)
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QPalette
from qgis.PyQt.QtWidgets import (QAbstractSpinBox, QApplication,
                                 QButtonGroup, QComboBox, QLineEdit,
                                 QPlainTextEdit, QTextEdit,
                                 QDockWidget, QFileDialog,
                                 QFrame, QGridLayout, QHBoxLayout,
                                 QHeaderView, QInputDialog, QLabel,
                                 QMenu, QMessageBox, QTabBar, QToolButton,
                                 QTreeWidget, QTreeWidgetItem,
                                 QPushButton, QRadioButton, QScrollArea,
                                 QSizePolicy, QStyledItemDelegate,
                                 QTabWidget, QVBoxLayout,
                                 QWidget)

from . import boundary, core, isolines, textures
from .mapitems import CutItem
from .maptool import AreaTool
from .task import (RESULT_3D, RESULT_LINES, USE_CAD, USE_MODEL, ExportTask,
                   plain_name,
                   PreviewTask)
from .widgets import (DARK, GREY, LinkBracket, TipDelay, UnitSpin, ValueBox,
                      WheelGuard, accent_color, fmt_list, svg_icon)

TITLE = "Geländemodell Tirol"
ISSUES_URL = "https://github.com/Andreas-Auer/gelaende-tirol/issues"
AUTHOR = "Andreas Auer"
PLACE = "Innsbruck"
YEAR = 2026
WARN_TRIANGLES = 10_000_000
BASEMAP_PROP = "gelaende_tirol_export/basemap"
SETTINGS = "gelaende_tirol_export/"
BASE_EPSG = 31254
CUSTOM = "custom"
PROJECT_SCOPE = "gelaende_tirol_export"
PROJECT_KEY = "/ausschnitte"

FIELD_H = 28          # einheitliche Höhe aller Eingabefelder
LABEL_W = 110         # Mindestbreite der Beschriftungsspalte
ROW_GAP = 7           # Abstand zwischen Zeilen
COL_GAP = 10          # Abstand Beschriftung zu Feld
GROUP_GAP = 6         # zusätzlicher Abstand um Trennlinien
NARROW_W = 100        # schmale Felder mit grauem Hinweis rechts daneben

BASEMAPS = {
    "gelaende": ("basemap Schummerung Gelände",
                 "https://mapsneu.wien.gv.at/basemap/bmapgelaende/grau/"
                 "google3857/%7Bz%7D/%7By%7D/%7Bx%7D.jpeg", "bottom"),
    "gelaende_dom": ("basemap Schummerung Oberfläche",
                     "https://mapsneu.wien.gv.at/basemap/bmapoberflaeche/grau/"
                     "google3857/%7Bz%7D/%7By%7D/%7Bx%7D.jpeg", "bottom"),
    "ortho": ("basemap Orthofoto",
              "https://mapsneu.wien.gv.at/basemap/bmaporthofoto30cm/normal/"
              "google3857/%7Bz%7D/%7By%7D/%7Bx%7D.jpeg", "bottom"),
    "overlay": ("basemap Beschriftung",
                "https://mapsneu.wien.gv.at/basemap/bmapoverlay/normal/"
                "google3857/%7Bz%7D/%7By%7D/%7Bx%7D.png", "top"),
}

MODELS = {"dgm": "DGM – Gelände ohne Bewuchs und Gebäude",
          "dom": "DOM – Oberfläche mit Bewuchs und Gebäuden"}

UNIT_NAMES = {"m": "Meter [m]", "cm": "Zentimeter [cm]",
              "mm": "Millimeter [mm]"}

PLACE_NAMES = {core.PLACE_GK: "Landeskoordinaten (GK)",
               core.PLACE_CORNER: "Lokal (Ursprung 0/0/0)"}
PLACE_SHORT = {core.PLACE_GK: "Landeskoordinaten",
               core.PLACE_CORNER: "lokal"}

CAD_SCALES = [1, 10, 50, 100, 200, 500, 1000, 2000, 5000]
MODEL_SCALES = [50, 100, 200, 500, 1000, 2000, 5000, 10000]
CASES = ("cad3d", "plan", "print", "layers")
DEFAULT_SCALE = {"cad3d": 1, "plan": 1, "print": 200, "layers": 200}
DEFAULT_UNIT = {"cad3d": "m", "plan": "m", "print": "mm", "layers": "mm"}
DEFAULT_PLACE = {"cad3d": core.PLACE_GK, "plan": core.PLACE_GK,
                 "print": core.PLACE_CORNER, "layers": core.PLACE_CORNER}
PLAN_SCALE_2D = 500      # Ersatz für 1 : 1 bei SVG/PDF

# Spalten der Ausschnittliste
COL_EYE, COL_NAME, COL_ZOOM = 0, 1, 2
ICON_COL_W = 28

FORMATS = {
    "cad3d": [("obj", "OBJ – Mesh mit Textur"), ("stl", "STL – Mesh, kompakt"),
              ("xyz", "XYZ – Punktwolke")],
    "print": [("3mf", "3MF – Mesh mit Einheit"), ("stl", "STL – Mesh, kompakt"),
              ("obj", "OBJ – Mesh mit Textur")],
    "plan": [("dxf", "DXF – Linien mit Höhen (3D)"),
             ("svg", "SVG – 2D-Zeichnung"), ("pdf", "PDF – 2D-Plan")],
    "layers": [("svg", "SVG – 2D-Zeichnung, Ebene je Schicht"),
               ("pdf", "PDF – 2D-Plan, Seite je Schicht"),
               ("dxf", "DXF – Schichten mit Höhen (3D)")],
}

CASE_NAME = {"cad3d": "3D-Geländemodell", "print": "3D-Druck",
             "plan": "Höhenlinienplan", "layers": "Schichtenmodell"}
CASE_TEXT = {
    "cad3d": "3D-Geländemodell: Fläche oder Volumenkörper zum Weiterarbeiten "
             "im CAD",
    "print": "3D-Druck: geschlossener Körper mit Sockel zum 3D-Drucken",
    "plan": "Höhenlinienplan: offene Höhenlinien zum Weiterarbeiten im CAD",
    "layers": "Schichtenmodell: geschlossene Schichten mit Grundplatte zum "
              "Laserschneiden",
}
FILE_CASE = {"cad3d": "3D-Gelaendemodell", "print": "3D-Druck",
             "plan": "Hoehenlinienplan", "layers": "Schichtenmodell"}

# Tooltips: (Name der Funktion, Zeilen). Unpersönlich formuliert.
TIPS = {
    "gelaende": ("Schummerung", [
        "Blendet eine plastische Geländedarstellung von basemap.at als "
        "Hintergrund ein oder aus.",
        "Folgt dem Höhenmodell im Reiter 2: bei DGM die Geländeschummerung, "
        "bei DOM die Oberflächenschummerung mit Bäumen und Gebäuden.",
        "Schließt das Orthofoto aus.",
        "Wirkt nur auf die Anzeige in QGIS und auf die Textur "
        "„Kartenansicht“."]),
    "ortho": ("Orthofoto", [
        "Blendet das Luftbild von basemap.at als Hintergrund ein oder aus.",
        "Schließt die Schummerung aus.",
        "Wirkt nur auf die Anzeige in QGIS und auf die Textur "
        "„Kartenansicht“."]),
    "overlay": ("Beschriftung", [
        "Blendet Orts-, Gipfel- und Straßennamen von basemap.at ein oder "
        "aus.",
        "Liegt immer über dem Hintergrund.",
        "Wirkt nur auf die Anzeige in QGIS und auf die Textur "
        "„Kartenansicht“."]),
    "cuts": ("Ausschnitte", [
        "Gespeicherte Ausschnitte dieses QGIS-Projekts mit ihren "
        "Einstellungen.",
        "<b>Doppelklick:</b> Ausschnitt aktivieren, seine Einstellungen "
        "stehen unten. Der aktive Ausschnitt ist fett geschrieben.",
        "<b>Auge:</b> auf der Karte ein- oder ausblenden",
        "<b>Lupe:</b> auf den Ausschnitt zoomen",
        "<b>Ziehen:</b> Reihenfolge ändern",
        "<b>Langsamer zweiter Klick auf den Namen:</b> umbenennen",
        "<b>Rechtsklick:</b> umbenennen oder duplizieren",
        "Änderungen am aktiven Ausschnitt werden automatisch gespeichert.",
        "Die Liste wird mit dem QGIS-Projekt gespeichert."]),
    "cut_eye": ("Sichtbarkeit", [
        "Blendet den Ausschnitt auf der Karte ein oder aus.",
        "Wird mit dem QGIS-Projekt gespeichert."]),
    "cut_zoom": ("Zoomen", [
        "Zoomt die Karte auf diesen Ausschnitt. Ein ausgeblendeter "
        "Ausschnitt wird dabei eingeblendet."]),
    "cut_add": ("Neuer Ausschnitt", [
        "Legt sofort einen neuen Eintrag an und schaltet das Kartenwerkzeug "
        "ein. Solange noch kein Rechteck gesetzt ist, steht der Eintrag "
        "kursiv.",
        "Alle Werte der Reiter 2 und 3 starten mit den Standardwerten, der "
        "gewählte Fall (z. B. 3D-Druck) bleibt. Nur „Duplizieren“ übernimmt "
        "die Werte eines bestehenden Ausschnitts.",
        "Er heißt „Ausschnitt N“ mit der nächsten freien Nummer. Der Name "
        "lässt sich gleich ändern.",
        "Endet das Werkzeug, ohne dass ein Rechteck gesetzt wurde (Esc, "
        "Enter, anderes Werkzeug, andere Eingabe), verschwindet der Eintrag "
        "wieder."]),
    "cut_del": ("Ausschnitt löschen", [
        "Entfernt den markierten Ausschnitt nach einer Rückfrage aus der "
        "Liste und von der Karte.",
        "Die Werte in den Feldern bleiben als Ausgangswerte für den "
        "nächsten Ausschnitt."]),
    "tool": ("Ausschnitt auf der Karte erstellen oder bearbeiten", [
        "Schaltet das Kartenwerkzeug ein oder aus.",
        "<b>Klick:</b> Mittelpunkt setzen",
        "<b>Ziehen auf freier Fläche:</b> neues Rechteck aufziehen",
        "<b>Shift beim Ziehen:</b> Quadrat statt Rechteck",
        "<b>Ziehen im Rechteck:</b> Ausschnitt verschieben",
        "<b>Enter:</b> übernehmen und beenden",
        "<b>Esc:</b> abbrechen. Lage und Größe springen auf den Stand vor "
        "dem Einschalten zurück.",
        "Ist kein Ausschnitt aktiv, wirkt der Knopf wie „+“: Ein neuer "
        "Eintrag erscheint sofort in der Liste, mit den Standardwerten. "
        "Ohne gesetztes Rechteck verschwindet er wieder.",
        "Das Werkzeug beendet sich auch bei jeder anderen Eingabe."]),
    "length": ("Länge x", [
        "Ausdehnung des Ausschnitts in der Natur entlang der x-Achse des "
        "Modells."]),
    "width": ("Breite y", [
        "Ausdehnung des Ausschnitts in der Natur entlang der y-Achse des "
        "Modells."]),
    "lock": ("Seitenverhältnis", [
        "<b>Geschlossen:</b> Länge und Breite ändern sich gemeinsam.",
        "<b>Offen:</b> beide Werte sind unabhängig.",
        "Klick schaltet um."]),
    "angle": ("Drehung", [
        "Dreht den Ausschnitt um seinen Mittelpunkt, in Grad.",
        "Positive Werte drehen gegen den Uhrzeigersinn."]),
    "model": ("Höhenmodell", [
        "Laserscan-Daten des Landes Tirol, die exportiert werden.",
        "<b>DGM:</b> Gelände ohne Bewuchs und Gebäude",
        "<b>DOM:</b> Oberfläche mit Bäumen und Gebäuden"]),
    "res": ("Auflösung", [
        "Abstand der Höhenpunkte (Rasterweite) in der Natur.",
        "Feiner bedeutet genauer, aber größere Dateien und längere "
        "Downloads.",
        "Faustregel: etwa 0,5 mm am Modell genügen, z. B. 0,5 m bei "
        "1 : 1.000. Ist die Auflösung für den Maßstab zu grob, warnt die "
        "Modellinformation."]),
    "exag": ("Überhöhung", [
        "Skaliert das Gelände in der Höhe um einen Faktor, zum Beispiel 1,0 "
        "echte Höhe, 1,5 eineinhalbmal so hoch.",
        "Hilfreich bei flachem Gelände oder kleinem Maßstab, wo das Relief "
        "sonst kaum zur Geltung kommt. Das Gelände ist dann in der Höhe "
        "nicht mehr maßstäblich."]),
    "zone": ("Meridianstreifen", [
        "Gauß-Krüger-Streifen der Landeskoordinaten.",
        "<b>Automatisch:</b> M28 im Westen, M31 im Osten, je nach Lage des "
        "Ausschnitts",
        "Nur bei Ausschnitten an der Streifengrenze von Bedeutung."]),
    "source": ("Datenquelle", [
        "Höhenmodell und Orthofoto: Land Tirol, data.tirol.gv.at, Lizenz "
        "CC BY 4.0",
        "Hintergrundkarten: basemap.at",
        "Bei Veröffentlichung von Modellen ist die Quelle anzugeben."]),
    "use": ("Verwenden für", [
        "<b>CAD:</b> Datei zum Weiterarbeiten am Computer",
        "<b>Modellbau:</b> Datei für ein physisches Modell, fest in mm mit "
        "Ursprung 0/0/0"]),
    "result": ("Exportieren als", [
        "<b>3D-Modell:</b> Mesh bzw. Druckkörper",
        "<b>Höhenlinien:</b> Linienplan bzw. Schichten zum Laserschneiden"]),
    "scale": ("Maßstab", [
        "Verkleinerung des Modells gegenüber der Natur.",
        "<b>1 : 1</b> exportiert in Originalgröße (nur DXF und 3D-Formate).",
        "<b>Benutzerdefiniert …</b> erlaubt einen eigenen Maßstab.",
        "Jeder der vier Fälle merkt sich seinen Maßstab. Standard: CAD "
        "1 : 1, Modellbau 1 : 200, bei SVG und PDF 1 : 500."]),
    "modelart": ("Modellart", [
        "<b>Fläche:</b> nur die Geländeoberfläche, ohne Volumen",
        "<b>Volumenkörper mit Sockel:</b> geschlossener Körper mit "
        "senkrechten Wänden und ebenem Boden"]),
    "base": ("Sockelhöhe", [
        "Abstand vom tiefsten Geländepunkt bis zur Unterseite des Modells.",
        "Bei 1 : 1 in Metern, sonst in Millimetern am Modell."]),
    "interval": ("Höhenlinienabstand", [
        "Höhenunterschied zwischen zwei benachbarten Höhenlinien in der "
        "Natur (Äquidistanz).",
        "Die Linien liegen auf runden Höhen als Vielfache des Abstands ab "
        "0 m, z. B. 850, 852, 854 m bei 2,0 m Abstand.",
        "<b>Benutzerdefiniert …</b> erlaubt einen eigenen Wert."]),
    "thick": ("Materialstärke", [
        "Dicke der Platten, aus denen das Schichtenmodell gebaut wird, z. B. "
        "Graupappe.",
        "Jede Platte entspricht einer Schicht. Die Schichthöhe in der Natur "
        "ergibt sich aus Materialstärke und Maßstab.",
        "Beispiel: 2,0 mm bei 1 : 200 ergibt 0,4 m Schichthöhe.",
        "Die Schichten liegen auf runden Höhen als Vielfache der "
        "Schichthöhe ab 0 m.",
        "<b>Benutzerdefiniert …</b> erlaubt eine eigene Stärke."]),
    "smooth": ("Linienglättung", [
        "Glättet das Gelände vor dem Berechnen der Linien und entfernt "
        "überflüssige Punkte. Benachbarte Linien kreuzen sich dabei nicht.",
        "Beim Schichtenmodell fallen zusätzlich Kleinstteile und Löcher weg, "
        "die sich nicht schneiden lassen. Geglättet wird nur die "
        "Geländelinie, der Rand des Ausschnitts bleibt exakt rechteckig.",
        "Beim DOM werden auch Gebäude und Bäume abgerundet. Für reine "
        "Geländeformen DGM verwenden.",
        "<b>Aus · Leicht · Mittel · Stark</b>"]),
    "labels": ("Beschriftung", [
        "Schreibt die Höhe in Metern entlang der Linien. Der Wert ist die "
        "Schrifthöhe, bei 1 : 1 in Metern, sonst in Millimetern am Modell.",
        "<b>Keine:</b> ohne Beschriftung",
        "Im Plan auf eigener Ebene „Beschriftung“, beim Schichtenmodell als "
        "Gravur auf der jeweiligen Platte.",
        "<b>Benutzerdefiniert …</b> erlaubt eine eigene Schrifthöhe."]),
    "format": ("Dateiformat", [
        "<b>3MF:</b> Mesh mit Einheit in einer gepackten Datei, für "
        "3D-Druck",
        "<b>OBJ:</b> Mesh, wahlweise mit Textur",
        "<b>STL:</b> Mesh ohne Farbe, für 3D-Druck",
        "<b>XYZ:</b> Punktwolke als Text",
        "<b>DXF:</b> Linien mit Höhen (3D), für CAD",
        "<b>SVG/PDF:</b> 2D-Zeichnung in mm, zum Drucken, Laserschneiden "
        "und Gravieren"]),
    "unit": ("Einheit", [
        "Einheit der Zahlen in der Datei.",
        "Standard: CAD in Metern (bei 1 : 1), Modellbau in Millimetern. "
        "Bei SVG und PDF fest in Millimetern.",
        "OBJ, STL, XYZ und DXF speichern keine Einheit. Das importierende "
        "Programm muss dieselbe Einheit verwenden. 3MF speichert die "
        "Einheit mit.",
        "Stellt sich mit dem Maßstab um: 1 : 1 in Metern, sonst in "
        "Millimetern."]),
    "placement": ("Koordinaten", [
        "<b>Landeskoordinaten (GK):</b> x und y in Gauß-Krüger, z als "
        "Seehöhe. Passt zu anderen Landesdaten.",
        "<b>Lokal (Ursprung 0/0/0):</b> linke untere Ecke auf 0/0, "
        "Unterkante auf z = 0, achsparallel.",
        "Standard: CAD Landeskoordinaten, Modellbau lokal, weil Slicer und "
        "Lasersoftware das Modell am Nullpunkt erwarten. Bei SVG und PDF "
        "fest lokal."]),
    "texture": ("Textur", [
        "Bild, das beim OBJ-Export auf die Geländeoberfläche gelegt wird. Es "
        "wird als JPEG mit Materialdatei neben dem OBJ gespeichert. "
        "Seitenwände und Boden bleiben grau.",
        "<b>Keine:</b> nur das Mesh, ohne Bild",
        "<b>Orthofoto:</b> aktuelles Luftbild des Landes Tirol",
        "<b>Schummerung:</b> plastische Darstellung der Geländeform, aus "
        "den exportierten Höhen berechnet. Bei DOM mit Bäumen und Gebäuden.",
        "<b>Orthofoto mit Schummerung:</b> Luftbild mit Schummerung "
        "überlagert, für mehr räumliche Tiefe",
        "<b>Hangneigung:</b> Färbung nach Steilheit des Geländes. Eine "
        "Legende wird als eigenes Bild mitgespeichert.",
        "<b>Kartenansicht aus QGIS:</b> alle in QGIS sichtbaren Layer, so "
        "wie sie in der Karte erscheinen, etwa Flächenwidmung oder Kataster",
        "Beim 3D-Druck nur für Farbdrucker von Nutzen. Ob die Textur "
        "übernommen wird, hängt vom Slicer ab."]),
    "fmt2d": ("2D-Plan", [
        "SVG und PDF sind Zeichnungen in mm am Plan, ohne Höhen, Ursprung "
        "links unten.",
        "Für die Weiterarbeit in CAD-Programmen DXF verwenden."]),
    "sum_export": ("Export", ["Was erzeugt wird: Fall, wichtigste "
                              "Einstellung und Dateiformat."]),
    "sum_terrain": ("Höhenmodell", ["Daten, Auflösung und "
                                    "Meridianstreifen."]),
    "sum_layers": ("Layer der Kartenansicht", [
        "Diese in QGIS sichtbaren Layer werden als Textur gerendert, in der "
        "Reihenfolge der Layerliste."]),
    "sum_scale": ("Maßstab", ["Maßstab, Einheit und Koordinaten der "
                              "Datei."]),
    "estimate": ("Geschätzte Werte", [
        "z und Anzahl stammen aus einer groben Vorschau des Geländes.",
        "Die genauen Werte stehen nach dem Export in der Meldung."]),
    "file": ("Dateigröße", ["Geschätzte Größe der Datei."]),
    "export": ("Exportieren", [
        "Fragt nach dem Speicherort und erzeugt die Datei mit den aktuellen "
        "Einstellungen.",
        "Der Dateiname bekommt eine fortlaufende Nummer (_01, _02 …), damit "
        "nichts überschrieben wird. Vorgeschlagen wird der zuletzt "
        "verwendete Ordner.",
        "Der Export läuft im Hintergrund, der Fortschritt steht unten rechts "
        "in QGIS."]),
    "export_cancel": ("Export abbrechen", [
        "Bricht den laufenden Export ab, auch mit der Esc-Taste.",
        "Angefangene Dateien werden gelöscht."]),
    "info": ("Über dieses Plugin", ["Version, Autor, Lizenz und "
                                    "Datenquellen."]),
}


def tip(key, extra=None):
    """Tooltip im einheitlichen Format: Name fett, darunter Zeilen."""
    title, lines = TIPS[key]
    lines = list(lines) + ([extra] if extra else [])
    return ("<p style='white-space:pre-wrap'><b>%s</b><br>%s</p>"
            % (title, "<br>".join(lines)))


# ----------------------------------------------------------------------
# Hilfen für einheitliche Gestaltung
# ----------------------------------------------------------------------
def _n(x):
    return f"{int(round(x)):,}".replace(",", ".")


def _f(x, dec=1):
    if dec == 0:
        return _n(x)
    s = "%.*f" % (dec, x)
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", ",")


def _auto(x):
    ax = abs(x)
    if ax >= 100:
        return _f(x, 0)
    if ax >= 10:
        return _f(x, 1)
    return _f(x, 2)


def _scale_label(n):
    return "1 : %s" % _n(n)


def _field(w):
    """Einheitliche Höhe und Breitenverhalten für Eingabefelder."""
    w.setFixedHeight(FIELD_H)
    w.setMinimumWidth(90)
    w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    if isinstance(w, QComboBox):
        w.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        w.setMinimumContentsLength(4)
    return w


def _spin(lo, hi, val, dec=2, step=1.0, suffix=""):
    s = UnitSpin()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(val)
    if suffix:
        s.setSuffix(suffix)
    s.setKeyboardTracking(False)
    return _field(s)


ROW_LABELS = ("Verwenden für", "Exportieren als", "Meridianstreifen",
              "Überhöhung",
              "Höhenlinienabstand", "Materialstärke", "Linienglättung",
              "Koordinaten", "Modellgröße", "Höhenmodell", "Dateiformat",
              "Sockelhöhe", "Schrifthöhe")


def _fit_label_width():
    """Beschriftungsspalte an die Schrift des Systems anpassen."""
    global LABEL_W
    f = QLabel().font()
    f.setWeight(QFont.Weight.DemiBold)
    fm = QFontMetrics(f)
    LABEL_W = max(LABEL_W, max(fm.horizontalAdvance(t) for t in ROW_LABELS)
                  + 6)


def _label(text):
    lbl = QLabel(text)
    f = lbl.font()
    f.setWeight(QFont.Weight.DemiBold)
    lbl.setFont(f)
    lbl.setFixedWidth(LABEL_W)
    lbl.setFixedHeight(FIELD_H)
    lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return lbl


def _hint(text=""):
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    f = lbl.font()
    f.setPointSizeF(f.pointSizeF() * 0.92)
    lbl.setFont(f)
    lbl.setStyleSheet("color: gray;")
    lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return lbl


def _row(label, widget, tip=None):
    """Zeile: halbfette Beschriftung links, Feld rechts. Rückgabe: Zeile."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(COL_GAP)
    lab = _label(label) if isinstance(label, str) else label
    h.addWidget(lab, 0, Qt.AlignmentFlag.AlignTop)
    if isinstance(widget, QWidget):
        h.addWidget(widget, 1)
    else:
        h.addLayout(widget, 1)
    if tip:
        t = globals()["tip"](tip) if tip in TIPS else tip
        lab.setToolTip(t)
        if isinstance(widget, QWidget):
            widget.setToolTip(t)
    w.label = lab
    return w


def _with_note(field, note):
    """Schmales Feld, rechts daneben ein grauer Hinweis (bricht um)."""
    h = QHBoxLayout()
    h.setSpacing(10)
    field.setFixedWidth(NARROW_W)
    h.addWidget(field, 0, Qt.AlignmentFlag.AlignTop)
    note.setFixedHeight(FIELD_H)
    note.setAlignment(Qt.AlignmentFlag.AlignLeft |
                      Qt.AlignmentFlag.AlignVCenter)
    h.addWidget(note, 1)
    h.addStretch(0)         # hält das Feld links, auch wenn der Hinweis fehlt
    return h


class FixedValue(QLabel):
    """Fester Wert an Stelle einer Auswahlliste, immer einzeilig: mit
    vollem Zusatz, wenn er Platz hat, sonst nur „· fest“ (voller Text im
    Tooltip)."""

    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setWordWrap(False)
        self.setFixedHeight(FIELD_H)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,
                           QSizePolicy.Policy.Fixed)
        self._value, self._note = "", ""

    def set_parts(self, value, note):
        self._value, self._note = value, note
        self.setToolTip("%s · %s" % (value, note))
        self._refresh()

    def _refresh(self):
        fm = self.fontMetrics()
        grey = _soft_color(self)
        room = self.width() - 4
        for note in (self._note, "fest", ""):
            plain = self._value + (" · " + note if note else "")
            if fm.horizontalAdvance(plain) <= room or not note:
                break
        html = self._value.replace(" ", "&nbsp;")
        if note:
            html += ' <span style="color:%s">·&nbsp;%s</span>' % (
                grey, note.replace(" ", "&nbsp;"))
        self.setText(html)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._refresh()


class FitNote(QLabel):
    """Grauer Hinweis neben einem schmalen Feld, immer einzeilig: die
    längste Fassung, die Platz hat. Die volle Fassung steht im Tooltip."""

    def __init__(self, *variants):
        super().__init__()
        f = self.font()
        f.setPointSizeF(f.pointSizeF() * 0.92)
        self.setFont(f)
        self.setStyleSheet("color: gray;")
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,
                           QSizePolicy.Policy.Fixed)
        self._variants = list(variants)
        self._refresh()

    def set_variants(self, *variants):
        self._variants = list(variants)
        self.setToolTip(variants[0] if len(variants) > 1 else "")
        self._refresh()

    def _refresh(self):
        fm = self.fontMetrics()
        pick = ""
        for t in self._variants:
            pick = t
            if fm.horizontalAdvance(t) <= self.width():
                break
        QLabel.setText(self, pick)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._refresh()


def _attribute_basemap(lyr):
    """Namensnennung nach den Nutzungsbedingungen von basemap.at."""
    text, url = "Datenquelle: basemap.at", "https://basemap.at"
    try:
        md = lyr.metadata()
        md.setRights([text + ", Lizenz CC BY 4.0"])
        lyr.setMetadata(md)
    except Exception as e:  # noqa: BLE001
        QgsMessageLog.logMessage("Metadaten Hintergrundkarte: %s" % e,
                                 TITLE, Qgis.MessageLevel.Info)
    try:
        sp = lyr.serverProperties()
        sp.setAttribution(text)
        sp.setAttributionUrl(url)
    except AttributeError:          # QGIS vor 3.38
        try:
            lyr.setAttribution(text)
            lyr.setAttributionUrl(url)
        except AttributeError:
            pass


def _fixed_label():
    return FixedValue()


def _either(field, label):
    """Auswahlliste oder fester Wert im selben Platz."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    h.addWidget(field, 1)
    h.addWidget(label, 1)
    label.hide()
    return w


def _indent(widget):
    """Zeile ohne Beschriftung, bündig mit den Feldern."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(LABEL_W + COL_GAP, 0, 0, 0)
    h.addWidget(widget, 1)
    return w


def _segment(texts, tip=None):
    """Zwei gleich breite, sich ausschließende Umschaltknöpfe."""
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    grp = QButtonGroup(box)
    grp.setExclusive(True)
    btns = []
    for i, t in enumerate(texts):
        b = _toggle(QPushButton(t), "left" if i == 0 else "right")
        b.setFixedHeight(FIELD_H)
        b.setMinimumWidth(70)
        b.setSizePolicy(QSizePolicy.Policy.Ignored,
                        QSizePolicy.Policy.Fixed)
        if tip:
            b.setToolTip(globals()["tip"](tip) if tip in TIPS else tip)
        grp.addButton(b)
        h.addWidget(b, 1)
        btns.append(b)
    btns[0].setChecked(True)
    box.group = grp
    return box, btns


TOGGLE_CSS = """
QPushButton[toggle="true"] {
    border: 1px solid palette(mid);
    border-radius: 5px;
    background: palette(base);
    color: palette(text);
    padding: 0 8px;
}
QPushButton[toggle="true"]:hover { background: palette(alternate-base); }
QPushButton[toggle="true"]:checked {
    background: palette(highlight);
    border-color: palette(highlight);
    color: palette(highlighted-text);
}
QPushButton[seg="left"] {
    border-top-right-radius: 0; border-bottom-right-radius: 0;
}
QPushButton[seg="right"] {
    border-top-left-radius: 0; border-bottom-left-radius: 0;
    border-left: none;
}
QPushButton[seg="right"]:checked { border-left: none; }
"""


def _toggle(b, seg=None):
    """Schalter mit Zustand: aktiv in der Akzentfarbe des Systems."""
    b.setCheckable(True)
    b.setProperty("toggle", "true")
    if seg:
        b.setProperty("seg", seg)
    return b


BOX_CSS = """
QFrame#panelbox {
    border: 1px solid palette(mid);
    border-radius: 8px;
    background: rgba(0, 0, 0, 0.035);
}
"""


def _soft_color(w, share=0.62):
    """Textfarbe zwischen Schrift und Hintergrund (passt auch im Dark Mode)."""
    pal = w.palette()
    fg = pal.color(QPalette.ColorRole.WindowText)
    bg = pal.color(QPalette.ColorRole.Window)
    mix = [int(fg.red() * share + bg.red() * (1 - share)),
           int(fg.green() * share + bg.green() * (1 - share)),
           int(fg.blue() * share + bg.blue() * (1 - share))]
    return "rgb(%d, %d, %d)" % tuple(mix)


def _box(title):
    """Gerahmte Box mit Titel innen in kleinen Großbuchstaben.
    Rückgabe: (Box, Layout, Titel)."""
    box = QFrame()
    box.setObjectName("panelbox")
    v = QVBoxLayout(box)
    v.setContentsMargins(10, 8, 10, 13)
    v.setSpacing(ROW_GAP)
    lbl = QLabel(title.upper())
    f = lbl.font()
    f.setWeight(QFont.Weight.Bold)
    f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 105)
    lbl.setFont(f)
    lbl.setContentsMargins(0, 0, 0, 4)
    v.addWidget(lbl)
    return box, v, lbl


def _line():
    """Dünne Trennlinie zwischen Gruppen."""
    ln = QFrame()
    ln.setFrameShape(QFrame.Shape.HLine)
    ln.setFixedHeight(1)
    ln.setStyleSheet("background: %s; border: none;" % _soft_color(ln, 0.18))
    return ln


def _subtitle(text):
    """Zwischentitel einer Gruppe, normale Schreibweise, halbfett."""
    lbl = QLabel(text)
    f = lbl.font()
    f.setWeight(QFont.Weight.DemiBold)
    lbl.setFont(f)
    return lbl


def _safe_name(text):
    """Dateiname aus Buchstaben, Ziffern, Leerzeichen, Punkt, _ und -."""
    out = "".join(ch if (ch.isalnum() or ch in " ._-") else "_"
                  for ch in text).strip(" .")
    return out[:60]


def next_file_name(folder, base, ext):
    """Nächster freier Name „base_01.ext“, „base_02.ext“ … (ab 100
    dreistellig). Belegt ist eine Nummer auch, wenn nur eine Begleitdatei
    (Material, Textur, Legende) mit diesem Namen existiert."""
    try:
        names = {n.lower() for n in os.listdir(folder)}
    except OSError:
        names = set()
    n = 1
    while True:
        stem = "%s_%02d" % (base, n)
        plain = plain_name(stem)
        cand = (stem + "." + ext, plain + "." + ext, plain + ".mtl",
                plain + "_textur.jpg", plain + "_legende.png")
        if not any(c.lower() in names for c in cand):
            return stem + "." + ext
        n += 1


def _read_version():
    try:
        path = os.path.join(os.path.dirname(__file__), "metadata.txt")
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                if ln.startswith("version="):
                    return ln.split("=", 1)[1].strip()
    except OSError:
        pass
    return "?"


def _info_row(label, value):
    """Kompakte Textzeile ohne Feldhöhe, Wert fluchtet mit den Feldern."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(COL_GAP)
    lab = label if isinstance(label, QLabel) else QLabel(label)
    f = lab.font()
    f.setWeight(QFont.Weight.DemiBold)
    lab.setFont(f)
    lab.setFixedWidth(LABEL_W)
    lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    value.setWordWrap(True)
    value.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    value.setSizePolicy(QSizePolicy.Policy.Ignored,
                        QSizePolicy.Policy.Preferred)
    h.addWidget(lab)
    h.addWidget(value, 1)
    return w


def _size_text(nbytes, approx=True):
    if nbytes < 1e6:
        return "< 1 MB"
    pre = "ca. " if approx else ""
    if nbytes >= 1e9:
        return pre + "%s GB" % _f(nbytes / 1e9, 1)
    return pre + "%s MB" % _f(nbytes / 1e6, 1)


INFO = ' <span style="color: gray;">ⓘ</span>'


def _dims(vals, unit):
    """„100 m × 100 m × 41,7 m [x, y, z]“ (fehlende Werte als „…“)."""
    parts = [("%s %s" % (_auto(v), unit)) if v is not None else "…"
             for v in vals]
    axes = ["x", "y", "z"][:len(vals)]
    return "%s [%s]" % (" × ".join(parts), ", ".join(axes))


def _sep(v):
    """Trennlinie mit gleichem Abstand davor und danach, in allen Reitern."""
    v.addSpacing(GROUP_GAP)
    v.addWidget(_line())
    v.addSpacing(GROUP_GAP)


def _tab_layout(w):
    v = QVBoxLayout(w)
    v.setContentsMargins(2, 14, 2, 0)
    v.setSpacing(ROW_GAP)
    return v


class CutList(QTreeWidget):
    """Ausschnittliste: meldet eine neue Reihenfolge nach dem Ziehen."""
    reordered = pyqtSignal()

    def dropEvent(self, e):  # noqa: N802
        super().dropEvent(e)
        self.reordered.emit()


class NameDelegate(QStyledItemDelegate):
    """In der Ausschnittliste ist nur der Name editierbar, nicht die
    Symbolspalten."""

    def createEditor(self, parent, option, index):  # noqa: N802
        if index.column() != COL_NAME:
            return None
        return super().createEditor(parent, option, index)


class FullTabBar(QTabBar):
    """Reiterleiste über die ganze Breite: alle Reiter gleich breit. Über
    die Größenangabe der Reiter, damit es in jedem Stil (auch macOS) wirkt
    und die Reiter ihr gewohntes Aussehen behalten."""

    def tabSizeHint(self, index):  # noqa: N802
        size = super().tabSizeHint(index)
        owner = self.parentWidget()
        if owner is not None and self.count():
            share = owner.width() // self.count()
            size.setWidth(max(size.width(), share))
        return size

    def minimumTabSizeHint(self, index):  # noqa: N802
        return super().tabSizeHint(index)

    def relayout(self):
        """Nach einer Breitenänderung neu aufteilen (setIconSize setzt die
        zwischengespeicherte Aufteilung der Reiter zurück)."""
        self.setIconSize(self.iconSize())
        self.updateGeometry()


class ToolKeys(QObject):
    """Filter auf der ganzen Anwendung, nur solange das Kartenwerkzeug aktiv
    ist: Enter beendet, Esc verwirft und beendet. Auf dem Mac hat die Karte
    oft keinen Fokus, dann kämen die Tasten sonst nie beim Werkzeug an."""

    KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape)

    def __init__(self, dock):
        super().__init__(dock)
        self.dock = dock

    @staticmethod
    def _typing(w):
        """Texteingaben behalten Enter und Esc für sich."""
        if w is None:
            return False
        if isinstance(w, (QLineEdit, QTextEdit, QPlainTextEdit,
                          QAbstractSpinBox)):
            return True
        if isinstance(w, QComboBox) and w.isEditable():
            return True
        return w.inherits("QsciScintillaBase")

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            return False
        try:
            key = ev.key()
        except AttributeError:
            return False
        if key not in self.KEYS or ev.modifiers() not in (
                Qt.KeyboardModifier.NoModifier,
                Qt.KeyboardModifier.KeypadModifier):
            return False
        if (QApplication.activeModalWidget() is not None or
                QApplication.activePopupWidget() is not None or
                self._typing(QApplication.focusWidget())):
            return False
        ev.accept()
        if t == QEvent.Type.KeyPress and not ev.isAutoRepeat():
            if key == Qt.Key.Key_Escape:
                self.dock.tool_cancel()
            else:
                self.dock.tool_confirm()
        return True


class ExportKeys(ToolKeys):
    """Esc bricht einen laufenden Export ab, solange er läuft. Gleiche
    Regeln wie beim Kartenwerkzeug: nicht in Texteingaben, nicht bei
    offenem Dialog oder Menü."""

    KEYS = (Qt.Key.Key_Escape,)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            return False
        try:
            key = ev.key()
        except AttributeError:
            return False
        if key not in self.KEYS or ev.modifiers() not in (
                Qt.KeyboardModifier.NoModifier,
                Qt.KeyboardModifier.KeypadModifier):
            return False
        if (QApplication.activeModalWidget() is not None or
                QApplication.activePopupWidget() is not None or
                self._typing(QApplication.focusWidget())):
            return False
        ev.accept()
        if t == QEvent.Type.KeyPress and not ev.isAutoRepeat():
            self.dock._cancel_export()
        return True


class GelaendeDock(QDockWidget):
    def __init__(self, iface, parent=None):
        super().__init__(TITLE, parent)
        self.setObjectName("GelaendeTirolExportDock")
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.task = None
        self.preview_task = None
        self.generation = 0
        self.relief = None
        self.relief_range = None
        self.preview_grid = None
        self.preview_res = None
        self.relief_state = "none"
        self.relief_note = ""
        self.center = None
        self._move_start = None
        self._ratio = 1.0
        self._syncing = False
        self._scale = dict(DEFAULT_SCALE)      # je Fall gemerkt
        self._custom_scale = None
        self._base = {"m": 5.0, "mm": 5.0}
        self._text = {"m": 2.5, "mm": 2.5}
        self._interval = 5.0
        self._thick = 2.0
        self._fmt = {"cad3d": "obj", "print": "3mf", "plan": "dxf",
                     "layers": "svg"}
        self._unit = dict(DEFAULT_UNIT)        # je Fall gemerkt
        self._place = dict(DEFAULT_PLACE)
        self._auto_cut = None                   # beim Zeichnen angelegt
        self._len_unit = "m"
        self._labels = False
        self._cuts = []
        self._active_cut = None
        self._tool_backup = None
        self._keys = ToolKeys(self)
        self._keys_on = False
        self._export_keys = ExportKeys(self)
        self._export_keys_on = False
        self._exporting = False
        self._cancel_pending = False
        self._render_job = None
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(400)
        self._autosave_timer.timeout.connect(self._autosave)

        self.tool = AreaTool(self.canvas, self)
        self.band = CutItem(self.canvas)        # aktiver Ausschnitt
        self._others = {}                       # übrige Ausschnitte: id -> Item

        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(800)
        self.preview_timer.timeout.connect(self._start_preview)

        _fit_label_width()
        self._build_ui()
        # Werkseinstellungen, Grundlage für jeden neuen Ausschnitt
        self._factory = self._collect_settings(geometry=True)
        self._adding = False
        self._load_settings()
        self._connect()
        self._case_changed()
        self._freeze_layout()
        self._update_shade_tip()
        self._sync_basemap_buttons()
        self._load_cuts()
        self._area_changed()
        QTimer.singleShot(0, self._start_state)

    # ===================================================================
    # Aufbau
    # ===================================================================
    def _build_ui(self):
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        # ---- Ansicht
        box_view, bv, _ = _box("Ansicht")
        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_gelaende = QPushButton("Schummerung")
        self.btn_ortho = QPushButton("Orthofoto")
        self.btn_overlay = QPushButton("Beschriftung")
        for b, key in ((self.btn_gelaende, "gelaende"),
                       (self.btn_ortho, "ortho"),
                       (self.btn_overlay, "overlay")):
            _toggle(b)
            b.setToolTip(tip(key))
            b.setFixedHeight(FIELD_H)
            b.setMinimumWidth(80)
            b.setSizePolicy(QSizePolicy.Policy.Ignored,
                            QSizePolicy.Policy.Fixed)
            row.addWidget(b, 1)
        bv.addLayout(row)
        lay.addWidget(box_view)

        # ---- Ausschnitte
        box_cut, bc, _ = _box("Ausschnitte")
        self.cut_list = CutList()
        self.cut_list.setColumnCount(3)
        self.cut_list.setHeaderLabels(["", "Name", ""])
        self.cut_list.setRootIsDecorated(False)
        self.cut_list.setUniformRowHeights(True)
        self.cut_list.setAlternatingRowColors(True)
        self.cut_list.setIconSize(QSize(16, 16))
        # Umbenennen: langsamer zweiter Klick auf den markierten Namen
        self.cut_list.setEditTriggers(
            QTreeWidget.EditTrigger.SelectedClicked)
        # Platz der Bildlaufleiste immer frei: die Lupe springt nicht
        self.cut_list.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.cut_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cut_list.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.cut_list.setItemDelegate(NameDelegate(self.cut_list))
        # Reihenfolge per Ziehen, nur zwischen den Zeilen ablegen
        self.cut_list.setDragEnabled(True)
        self.cut_list.setAcceptDrops(True)
        self.cut_list.setDropIndicatorShown(True)
        self.cut_list.setDragDropMode(
            QTreeWidget.DragDropMode.InternalMove)
        self.cut_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        hd = self.cut_list.header()
        hd.setStretchLastSection(False)
        hd.setMinimumSectionSize(8)
        for col in (COL_EYE, COL_ZOOM):
            hd.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.cut_list.setColumnWidth(col, ICON_COL_W)
        hd.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        hd.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft |
                               Qt.AlignmentFlag.AlignVCenter)
        self.cut_list.setToolTip(tip("cuts"))
        self._fit_cut_list_height()
        bc.addWidget(self.cut_list)
        cb_row = QHBoxLayout()
        cb_row.setSpacing(4)
        self.btn_cut_add = QToolButton()
        self.btn_cut_del = QToolButton()
        for b, icon, txt, key in (
                (self.btn_cut_add, "/symbologyAdd.svg", "+", "cut_add"),
                (self.btn_cut_del, "/symbologyRemove.svg", "−", "cut_del")):
            ic = QgsApplication.getThemeIcon(icon)
            if ic.isNull():
                b.setText(txt)
            else:
                b.setIcon(ic)
            b.setToolTip(tip(key))
            b.setFixedSize(30, 26)
            cb_row.addWidget(b)
        cb_row.addStretch(1)
        bc.addLayout(cb_row)
        lay.addWidget(box_cut)

        # ---- Einstellungen
        box_set, bs, self.set_title = _box("Einstellungen")
        self.tabs = QTabWidget()
        self.tabs.setTabBar(FullTabBar())
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._tab_ausschnitt(), "1. Ausschnitt")
        self.tabs.addTab(self._tab_gelaende(), "2. Gelände")
        self.tabs.addTab(self._tab_output(), "3. Export")
        bs.addWidget(self.tabs)
        lay.addWidget(box_set)

        # ---- Modellinformation
        box_info, bi, _ = _box("Modellinformation")
        bi.setSpacing(4)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color: #c00000;")
        self.warn.setSizePolicy(QSizePolicy.Policy.Ignored,
                                QSizePolicy.Policy.Preferred)
        self.warn_wrap = QWidget()
        ww = QVBoxLayout(self.warn_wrap)
        ww.setContentsMargins(0, 0, 0, 0)
        ww.setSpacing(GROUP_GAP)
        ww.addWidget(self.warn)
        ww.addWidget(_line())
        bi.addWidget(self.warn_wrap)
        self.sum_export = QLabel()
        self.sum_terrain = QLabel()
        self.sum_scale = QLabel()
        self.sum_layers = QLabel()
        for lab, val, key in (("Export", self.sum_export, "sum_export"),
                              ("Kartenlayer", self.sum_layers, "sum_layers"),
                              ("Höhenmodell", self.sum_terrain,
                               "sum_terrain"),
                              ("Maßstab", self.sum_scale, "sum_scale")):
            r = _info_row(lab, val)
            r.setToolTip(tip(key))
            bi.addWidget(r)
            if key == "sum_layers":
                self.row_layers = r
        # Größen nur, wenn ein Ausschnitt markiert ist
        self.info_sizes = QWidget()
        bz = QVBoxLayout(self.info_sizes)
        bz.setContentsMargins(0, GROUP_GAP - 2, 0, 0)
        bz.setSpacing(4)
        bz.addWidget(_line())
        bz.addSpacing(GROUP_GAP - 2)
        self.val_size = QLabel()
        self.val_count = QLabel()
        self.val_file = QLabel()
        r = _info_row("Modellgröße", self.val_size)
        r.setToolTip(tip("estimate"))
        bz.addWidget(r)
        self.lab_count = QLabel()
        self.row_count = _info_row(self.lab_count, self.val_count)
        self.row_count.setToolTip(tip("estimate"))
        bz.addWidget(self.row_count)
        r = _info_row("Dateigröße", self.val_file)
        r.setToolTip(tip("file"))
        bz.addWidget(r)
        bi.addWidget(self.info_sizes)
        lay.addWidget(box_info)
        lay.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Platz der Bildlaufleiste immer frei: sonst ändert sich die Breite
        # der Boxen je nachdem, ob gerade gescrollt werden kann
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(root)
        self._scroll, self._root = scroll, root

        # ---- fester unterer Rand: Exportieren und Impressum
        outer = QWidget()
        ol = QVBoxLayout(outer)
        ol.setContentsMargins(10, 8, 10, 6)
        ol.setSpacing(6)
        ol.addWidget(scroll, 1)
        self.btn_export = QPushButton("Exportieren …")
        self.btn_export.setDefault(True)
        self.btn_export.setFixedHeight(36)
        self.btn_export.setToolTip(tip("export"))
        ol.addWidget(self.btn_export)
        foot = QHBoxLayout()
        foot.setSpacing(4)
        self.version = _read_version()
        credit = _hint("© %d %s, %s" % (YEAR, AUTHOR, PLACE))
        credit.setWordWrap(False)
        foot.addWidget(credit, 1)
        ver = _hint("Version %s" % ".".join(self.version.split(".")[:2]))
        ver.setWordWrap(False)
        ver.setSizePolicy(QSizePolicy.Policy.Fixed,
                          QSizePolicy.Policy.Preferred)
        foot.addWidget(ver)
        self.btn_info = QToolButton()
        self.btn_info.setText("ⓘ")
        self.btn_info.setAutoRaise(True)
        self.btn_info.setToolTip(tip("info"))
        foot.addWidget(self.btn_info)
        ol.addLayout(foot)

        outer.setStyleSheet(TOGGLE_CSS + BOX_CSS)
        self.setWidget(outer)
        self.tips = TipDelay(self)
        self.tips.watch(outer)
        self.wheel = WheelGuard(scroll.verticalScrollBar(), self)
        self.wheel.watch(outer)

    def _tab_ausschnitt(self):
        w = QWidget()
        v = _tab_layout(w)
        self.btn_tool = _toggle(QPushButton(
            "Ausschnitt auf der Karte erstellen oder bearbeiten"))
        self.btn_tool.setFixedHeight(FIELD_H)
        self.btn_tool.setSizePolicy(QSizePolicy.Policy.Ignored,
                                    QSizePolicy.Policy.Fixed)
        self.btn_tool.setToolTip(tip("tool"))
        v.addWidget(self.btn_tool)
        _sep(v)
        self.tool_hints = _hint("•  Klick: Mittelpunkt setzen\n"
                                "•  Ziehen auf freier Fläche: neues Rechteck "
                                "aufziehen, mit Shift ein Quadrat\n"
                                "•  Ziehen im Rechteck: Ausschnitt verschieben\n"
                                "•  Enter: übernehmen und beenden\n"
                                "•  Esc: zurück zum Stand davor")
        self.tool_hints.setContentsMargins(LABEL_W + COL_GAP, 0, 0, 0)

        self.length = _spin(1, 100000, 1000, 0, 100, " m")
        self.width = _spin(1, 100000, 1000, 0, 100, " m")
        self.angle = _spin(-360, 360, 0, 1, 5, " °")
        self.lock = LinkBracket()
        self.lock.setChecked(False)
        self.lock.setToolTip(tip("lock"))
        for wdg, key in ((self.length, "length"), (self.width, "width"),
                         (self.angle, "angle")):
            wdg.setToolTip(tip(key))
        g = QGridLayout()
        g.setHorizontalSpacing(0)
        g.setVerticalSpacing(ROW_GAP)
        bw = self.lock.sizeHint().width()
        lab_l, lab_b, lab_d = _label("Länge x"), _label("Breite y"), _label(
            "Drehung")
        for lab, key in ((lab_l, "length"), (lab_b, "width"),
                         (lab_d, "angle")):
            lab.setToolTip(tip(key))
        for lab in (lab_l, lab_b):
            lab.setFixedWidth(LABEL_W + COL_GAP - bw)
        lab_d.setFixedWidth(LABEL_W + COL_GAP)
        g.addWidget(lab_l, 0, 0)
        g.addWidget(lab_b, 1, 0)
        g.addWidget(lab_d, 2, 0, 1, 2)
        g.addWidget(self.lock, 0, 1, 2, 1)
        g.addWidget(self.length, 0, 2)
        g.addWidget(self.width, 1, 2)
        g.addWidget(self.angle, 2, 2)
        g.setColumnStretch(2, 1)
        v.addLayout(g)
        # Hinweise unter den Feldern, damit beim Einschalten nichts springt
        v.addSpacing(GROUP_GAP)
        v.addWidget(self.tool_hints)
        self.tool_hints.hide()
        v.addStretch(1)
        return w

    def _tab_gelaende(self):
        w = QWidget()
        v = _tab_layout(w)
        self.model = _field(QComboBox())
        for key, label in MODELS.items():
            self.model.addItem(label, key)
        v.addWidget(_row("Höhenmodell", self.model, "model"))
        self.res = _field(QComboBox())
        for r in core.RESOLUTIONS:
            self.res.addItem("%s m" % fmt_list(r), r)
        self.res.setCurrentIndex(core.RESOLUTIONS.index(5.0))
        v.addWidget(_row("Auflösung", self.res, "res"))
        self.exag = _spin(1.0, 3.0, 1.0, 1, 0.1, "×")
        self.exag.setToolTip(tip("exag"))
        v.addWidget(_row("Überhöhung", self.exag, "exag"))
        self.zone_combo = _field(QComboBox())
        self.zone_combo.addItem("Automatisch", "auto")
        for key, z in core.ZONES.items():
            self.zone_combo.addItem(z["label"], key)
        v.addWidget(_row("Meridianstreifen", self.zone_combo, "zone"))
        v.addStretch(1)
        v.addWidget(_line())
        v.addSpacing(GROUP_GAP)
        src = _hint("Datenquelle: Land Tirol - data.tirol.gv.at (CC BY 4.0)")
        src.setToolTip(tip("source"))
        v.addWidget(src)
        return w

    def _tab_output(self):
        w = QWidget()
        v = _tab_layout(w)

        # Zweck
        box_use, (self.btn_cad, self.btn_model) = _segment(
            ["CAD", "Modellbau"], "use")
        box_res, (self.btn_3d, self.btn_lines) = _segment(
            ["3D-Modell", "Höhenlinien"], "result")
        self.grp_use, self.grp_result = box_use.group, box_res.group
        v.addWidget(_row("Verwenden für", box_use, "use"))
        v.addWidget(_row("Exportieren als", box_res, "result"))
        self.case_hint = _hint()
        self.case_hint.setAlignment(Qt.AlignmentFlag.AlignLeft |
                                    Qt.AlignmentFlag.AlignTop)
        self.case_hint.setFixedHeight(
            QFontMetrics(self.case_hint.font()).lineSpacing() + 2)
        v.addWidget(self.case_hint)

        # Maßstab, Einheit, Koordinaten
        _sep(v)
        self.scale_combo = _field(QComboBox())
        self.scale_note = FitNote("Originalgröße", "1 : 1")
        v.addWidget(_row("Maßstab", _with_note(self.scale_combo,
                                               self.scale_note), "scale"))
        self.scale_combo.setToolTip(tip("scale"))
        self.unit = _field(QComboBox())
        for u, name in UNIT_NAMES.items():
            self.unit.addItem(name, u)
        self.unit_fixed = _fixed_label()
        self.row_unit = _row("Einheit", _either(self.unit, self.unit_fixed),
                             "unit")
        v.addWidget(self.row_unit)
        self.placement = _field(QComboBox())
        for key, name in PLACE_NAMES.items():
            self.placement.addItem(name, key)
        self.place_fixed = _fixed_label()
        self.row_place = _row("Koordinaten",
                              _either(self.placement, self.place_fixed),
                              "placement")
        v.addWidget(self.row_place)

        # Modell bzw. Höhenlinien
        _sep(v)

        self.rb_surface = QRadioButton("Fläche (ohne Volumen)")
        self.rb_solid = QRadioButton("Volumenkörper mit Sockel")
        self.rb_surface.setChecked(True)
        grp = QButtonGroup(self)
        grp.addButton(self.rb_surface)
        grp.addButton(self.rb_solid)
        ma = QVBoxLayout()
        ma.setSpacing(ROW_GAP)
        for rb in (self.rb_surface, self.rb_solid):
            rb.setFixedHeight(FIELD_H)
            rb.setToolTip(tip("modelart"))
            ma.addWidget(rb)
        self.xyz_note = _hint("XYZ enthält nur Geländepunkte, daher immer "
                              "Fläche.")
        ma.addWidget(self.xyz_note)
        self.row_modelart = _row("Modellart", ma, "modelart")
        v.addWidget(self.row_modelart)

        self.base = _spin(0.1, 100000, 5, 1, 1, " m")
        self.row_base = _row("Sockelhöhe", self.base, "base")
        v.addWidget(self.row_base)

        self.interval = _field(ValueBox([0.5, 1, 2.5, 5, 10], 5, "m",
                                        "Höhenlinienabstand festlegen"))
        self.row_interval = _row("Höhenlinienabstand", self.interval,
                                 "interval")
        v.addWidget(self.row_interval)
        self.thick = _field(ValueBox([0.5, 1, 1.5, 2, 2.5], 2, "mm",
                                     "Materialstärke festlegen"))
        self.lines_hint = FitNote()
        self.row_thick = _row("Materialstärke",
                              _with_note(self.thick, self.lines_hint),
                              "thick")
        self.thick.setToolTip(tip("thick"))
        v.addWidget(self.row_thick)
        self.smooth = _field(QComboBox())
        for k, name in ((0, "Aus"), (1, "Leicht"), (2, "Mittel"),
                        (3, "Stark")):
            self.smooth.addItem(name, k)
        self.row_smooth = _row("Linienglättung", self.smooth, "smooth")
        v.addWidget(self.row_smooth)
        self.text_h = _field(ValueBox([1.5, 2, 2.5, 3, 3.5, 4, 5], 2.5, "mm",
                                      "Schrifthöhe festlegen",
                                      none_label="Keine"))
        self.row_text = _row("Beschriftung", self.text_h, "labels")
        v.addWidget(self.row_text)

        # Datei
        _sep(v)
        self.fmt = _field(QComboBox())
        v.addWidget(_row("Dateiformat", self.fmt, "format"))
        self.texture = _field(QComboBox())
        for key in (textures.NONE, textures.ORTHO, textures.SHADE,
                    textures.ORTHO_SHADE, textures.SLOPE, textures.MAPVIEW):
            self.texture.addItem(textures.NAMES[key], key)
        self.texture.setCurrentIndex(self.texture.findData(textures.ORTHO))
        self.row_texture = _row("Textur", self.texture, "texture")
        v.addWidget(self.row_texture)
        self.fmt_hint = _hint("2D-Plan ohne Höhen. Für die Weiterarbeit in "
                              "CAD-Programmen DXF verwenden.")
        self.fmt_hint.setToolTip(tip("fmt2d"))
        v.addWidget(self.fmt_hint)

        v.addStretch(1)
        self._fill_scales()
        return w

    def _connect(self):
        self.btn_gelaende.clicked.connect(
            lambda on: self._basemap_clicked("gelaende", on))
        self.btn_ortho.clicked.connect(
            lambda on: self._basemap_clicked("ortho", on))
        self.btn_overlay.clicked.connect(
            lambda on: self._basemap_clicked("overlay", on))
        self.tabs.currentChanged.connect(self._stop_tool)
        self.btn_tool.toggled.connect(self._toggle_tool)
        self.length.valueChanged.connect(self._length_changed)
        self.width.valueChanged.connect(self._width_changed)
        self.lock.toggled.connect(self._lock_toggled)
        self.angle.valueChanged.connect(self._area_changed)
        self.model.currentIndexChanged.connect(self._model_changed)
        self.zone_combo.currentIndexChanged.connect(self._area_changed)
        self.res.currentIndexChanged.connect(self._update_info)
        self.exag.valueChanged.connect(self._update_info)
        self.grp_use.buttonClicked.connect(self._case_changed)
        self.grp_result.buttonClicked.connect(self._case_changed)
        self.rb_solid.toggled.connect(self._update_output_widgets)
        self.base.valueChanged.connect(self._update_info)
        self.interval.valueChanged.connect(self._update_info)
        self.thick.valueChanged.connect(self._update_info)
        self.smooth.currentIndexChanged.connect(self._update_info)
        self.scale_combo.activated.connect(self._scale_activated)
        self.unit.currentIndexChanged.connect(self._unit_changed)
        self.placement.currentIndexChanged.connect(self._place_changed)
        self.text_h.valueChanged.connect(self._labels_changed)
        self.fmt.currentIndexChanged.connect(self._fmt_changed)
        self.texture.currentIndexChanged.connect(self._update_info)
        self.btn_export.clicked.connect(self._export_clicked)
        self.btn_cut_add.clicked.connect(self._cut_add)
        self.btn_cut_del.clicked.connect(self._cut_delete)
        self.btn_info.clicked.connect(self._show_info)
        self.cut_list.itemClicked.connect(self._cut_clicked)
        self.cut_list.itemDoubleClicked.connect(self._cut_double)
        self.cut_list.itemChanged.connect(self._cut_renamed)
        self.cut_list.currentItemChanged.connect(self._cut_selection)
        self.cut_list.customContextMenuRequested.connect(self._cut_menu)
        self.cut_list.reordered.connect(self._cut_reordered)
        new_project = getattr(self.iface, "newProjectCreated", None)
        if new_project is not None:
            new_project.connect(self._start_state)
        QgsProject.instance().readProject.connect(self._load_cuts)
        QgsProject.instance().cleared.connect(self._load_cuts)
        # jede Eingabe beendet das Kartenwerkzeug
        for sp in (self.length, self.width, self.angle, self.base,
                   self.text_h, self.interval, self.thick, self.exag):
            sp.valueChanged.connect(self._stop_tool)
        for cb in (self.model, self.res, self.zone_combo, self.scale_combo,
                   self.unit, self.placement, self.fmt, self.smooth,
                   self.texture):
            cb.activated.connect(self._stop_tool)
        for b in (self.rb_surface, self.rb_solid,
                  self.btn_cad, self.btn_model, self.btn_3d,
                  self.btn_lines):
            b.clicked.connect(self._stop_tool)
        self.lock.toggled.connect(self._stop_tool)
        self.canvas.destinationCrsChanged.connect(self._redraw_all)
        self.canvas.mapToolSet.connect(self._tool_changed)
        proj = QgsProject.instance()
        proj.layersRemoved.connect(self._sync_basemap_buttons)
        proj.layerTreeRoot().visibilityChanged.connect(
            self._sync_basemap_buttons)

    # ===================================================================
    # Einstellungen merken
    # ===================================================================
    def _collect_settings(self, geometry=True):
        """Alle Einstellungen als dict (für QgsSettings und Ausschnitte)."""
        self._store_len_values()
        d = {
            "model": self.model.currentData(), "res": self.res.currentData(),
            "zone": self.zone_combo.currentData(),
            "exag": round(self.exag.value(), 1),
            "use": self._use(), "result": self._result(),
            "solid": self.rb_solid.isChecked(),

            "base_m": self._base["m"], "base_mm": self._base["mm"],
            "text_m": self._text["m"], "text_mm": self._text["mm"],
            "interval": self.interval.value(), "thick": self.thick.value(),
            "labels": self._labels,
            "texture_mode": self.texture.currentData(),
            "smooth": self.smooth.currentData() or 0,
        }
        for case, fmt in self._fmt.items():
            d["fmt_" + case] = fmt
        for case in CASES:
            d["scale_" + case] = self._scale[case]
            d["unit_" + case] = self._unit[case]
            d["place_" + case] = self._place[case]
        if geometry:
            d.update({"length": self.length.value(),
                      "width": self.width.value(),
                      "angle": self.angle.value(),
                      "lock": self.lock.isChecked()})
        return d

    def _apply_settings(self, d):
        """Setzt Einstellungen aus einem dict. Fehlende Werte bleiben."""
        def val(key, default, typ=float):
            try:
                return typ(d.get(key, default))
            except (TypeError, ValueError):
                return default

        def flag(key, default):
            return d.get(key, default) in (True, "true", "1", 1)

        def pick(cb, data):
            i = cb.findData(data)
            if i < 0 and data is not None:
                try:
                    i = cb.findData(float(data))
                except (TypeError, ValueError):
                    i = -1
            if i >= 0:
                cb.setCurrentIndex(i)

        if "length" in d:
            self.lock.blockSignals(True)
            self.lock.setChecked(False)
            self.lock.blockSignals(False)
            self._set_quiet(self.length, val("length", 1000.0))
            self._set_quiet(self.width, val("width", 1000.0))
            self._set_quiet(self.angle, val("angle", 0.0))
            self.lock.blockSignals(True)
            self.lock.setChecked(flag("lock", False))
            self.lock.blockSignals(False)
            self._ratio = self.length.value() / max(self.width.value(), 1e-9)
        for w in (self.model, self.res, self.zone_combo, self.smooth):
            w.blockSignals(True)
        pick(self.model, d.get("model", self.model.currentData()))
        pick(self.res, val("res", self.res.currentData()))
        pick(self.zone_combo, d.get("zone", self.zone_combo.currentData()))
        pick(self.smooth, val("smooth", 0, int))
        for w in (self.model, self.res, self.zone_combo, self.smooth):
            w.blockSignals(False)
        (self.btn_model if d.get("use", self._use()) == USE_MODEL
         else self.btn_cad).setChecked(True)
        (self.btn_lines if d.get("result", self._result()) == RESULT_LINES
         else self.btn_3d).setChecked(True)
        self.rb_solid.blockSignals(True)
        (self.rb_solid if flag("solid", self.rb_solid.isChecked()) else
         self.rb_surface).setChecked(True)
        self.rb_solid.blockSignals(False)
        # vor 0.93: ein Maßstab je Verwendung, Einheit/Lage nur für CAD
        old = {"cad3d": "scale_cad", "plan": "scale_cad",
               "print": "scale_model", "layers": "scale_model"}
        for case in CASES:
            self._scale[case] = max(1, val(
                "scale_" + case, val(old[case], self._scale[case], int), int))
            cad = case in ("cad3d", "plan")
            u = d.get("unit_" + case, d.get("unit") if cad else None)
            if u in UNIT_NAMES:
                self._unit[case] = u
            pl = d.get("place_" + case, d.get("placement") if cad else None)
            if pl in PLACE_NAMES:
                self._place[case] = pl
        self._base = {"m": val("base_m", self._base["m"]),
                      "mm": val("base_mm", self._base["mm"])}
        self._text = {"m": val("text_m", self._text["m"]),
                      "mm": val("text_mm", self._text["mm"])}
        self.interval.setValue(val("interval", self.interval.value()))
        self.thick.setValue(val("thick", self.thick.value()))
        # vor 1.1 gab es keine Überhöhung: fehlender Wert = 1,0
        self._set_quiet(self.exag, min(3.0, max(1.0, val("exag", 1.0))))
        for case in self._fmt:
            self._fmt[case] = d.get("fmt_" + case, self._fmt[case])
        self._labels = flag("labels", self._labels)
        mode = d.get("texture_mode")
        if mode is None and "texture" in d and not flag("texture", True):
            mode = textures.NONE        # alter Stand vor 0.92: Häkchen aus
        i = self.texture.findData(mode)
        if i >= 0:
            self.texture.blockSignals(True)
            self.texture.setCurrentIndex(i)
            self.texture.blockSignals(False)
        self._len_unit = None       # Sockel-/Schrifthöhe neu aus dem dict

    def _load_settings(self):
        s = QgsSettings()
        keys = [k[len(SETTINGS):] for k in s.allKeys()
                if k.startswith(SETTINGS)]
        self._apply_settings({k: s.value(SETTINGS + k) for k in keys})

    def _save_settings(self):
        s = QgsSettings()
        for k, v in self._collect_settings().items():
            s.setValue(SETTINGS + k, v)

    # ===================================================================
    # Startzustand
    # ===================================================================
    def _start_state(self, *_):
        """Leeres QGIS-Projekt (Start oder „Neues Projekt“): Orthofoto
        einschalten und auf Tirol zoomen. Projekte mit Layern bleiben
        unverändert."""
        if QgsProject.instance().mapLayers():
            return
        self._set_basemap("ortho", True)
        self._sync_basemap_buttons()
        QTimer.singleShot(0, self._zoom_tirol)

    def _zoom_tirol(self):
        """Auf Nord- und Osttirol (Datenbereiche M28 und M31) mit Rand."""
        xs = [x for rings in boundary.AREAS.values() for ring in rings
              for x, _y in ring]
        ys = [y for rings in boundary.AREAS.values() for ring in rings
              for _x, y in ring]
        rect = QgsRectangle(min(xs), min(ys), max(xs), max(ys))
        rect.scale(1.08)
        try:
            tr = self._tr(self._crs(BASE_EPSG), self._canvas_crs())
            self.canvas.setExtent(tr.transformBoundingBox(rect))
            self.canvas.refresh()
        except Exception as e:  # noqa: BLE001
            QgsMessageLog.logMessage("Zoom auf Tirol: %s" % e, TITLE,
                                     Qgis.MessageLevel.Info)

    # ===================================================================
    # Lage und Streifen
    # ===================================================================
    @staticmethod
    def _crs(epsg):
        return QgsCoordinateReferenceSystem("EPSG:%d" % epsg)

    def _tr(self, src, dst):
        return QgsCoordinateTransform(src, dst, QgsProject.instance())

    def _canvas_crs(self):
        return self.canvas.mapSettings().destinationCrs()

    def _detected_zone(self):
        if self.center is None:
            return None
        return boundary.detect_zone(self.center.x(), self.center.y())

    def _zone(self):
        sel = self.zone_combo.currentData()
        if sel != "auto":
            return sel
        return self._detected_zone() or "M28"

    def _zone_epsg(self):
        return core.ZONES[self._zone()]["epsg"]

    def _zone_center(self):
        if self.center is None:
            return None
        epsg = self._zone_epsg()
        if epsg == BASE_EPSG:
            return QgsPointXY(self.center)
        return self._tr(self._crs(BASE_EPSG),
                        self._crs(epsg)).transform(self.center)

    # ===================================================================
    # Fall (Verwendung × Ergebnis)
    # ===================================================================
    def _use(self):
        return USE_MODEL if self.btn_model.isChecked() else USE_CAD

    def _result(self):
        return RESULT_LINES if self.btn_lines.isChecked() else RESULT_3D

    def _case(self):
        cad = self._use() == USE_CAD
        if self._result() == RESULT_3D:
            return "cad3d" if cad else "print"
        return "plan" if cad else "layers"

    def _scale_n(self):
        """Maßstab des aktuellen Falls. 1 : 1 gilt bei SVG und PDF nicht,
        dort ersetzt 1 : 500 den gemerkten Wert, ohne ihn zu ändern."""
        n = self._scale[self._case()]
        if n == 1 and self._no_full_scale():
            return PLAN_SCALE_2D
        return n

    def _forced_mm(self):
        """Feste Einheit mm und Lage Ursprung: nur SVG und PDF."""
        return self.fmt.currentData() in ("svg", "pdf")

    def _params(self):
        c = self._zone_center() or QgsPointXY(0, 0)
        case = self._case()
        fmt = self.fmt.currentData() or self._fmt[case]
        forced = self._forced_mm()
        unit = "mm" if forced else self.unit.currentData()
        place = core.PLACE_CORNER if forced else self.placement.currentData()
        scale_n = self._scale_n()
        solid = (case == "print" or
                 (case == "cad3d" and fmt != "xyz" and
                  self.rb_solid.isChecked()))
        if case == "layers":
            interval = core.layer_interval(self.thick.value(), scale_n,
                                           self.exag.value())
        else:
            interval = self.interval.value()
        th = self._text.get("m" if scale_n == 1 else "mm", 2.5)
        if self._labels and self.text_h.value() > 0:
            th = self.text_h.value()
        text_real = th if scale_n == 1 else th / 1000.0 * scale_n
        return {
            "case": case, "use": self._use(), "result": self._result(),
            "zone": self._zone(), "model": self.model.currentData(),
            "cx": c.x(), "cy": c.y(),
            "length": self.length.value(), "width": self.width.value(),
            "angle": self.angle.value(), "res": self.res.currentData(),
            "exaggeration": self.exag.value(), "scale_n": scale_n,
            "unit": unit,
            "placement": place, "solid": solid, "base": self.base.value(),
            "interval": interval, "labels": self._labels,
            "smooth": self.smooth.currentData() or 0,
            "text_out": text_real * core.unit_factor(scale_n, unit),
            "format": fmt,
            "texture": (self.texture.currentData() if fmt == "obj" and
                        self._result() == RESULT_3D else textures.NONE),
        }

    # ===================================================================
    # Kartenknöpfe
    # ===================================================================
    def _find_basemap(self, key):
        for lyr in QgsProject.instance().mapLayers().values():
            if lyr.customProperty(BASEMAP_PROP) == key:
                return lyr
        return None

    def _basemap_clicked(self, key, on):
        self._stop_tool()
        if on and key in ("gelaende", "ortho"):
            self._set_basemap("ortho" if key == "gelaende" else "gelaende",
                              False)
        self._set_basemap(key, on)
        self._sync_basemap_buttons()

    def _shade_variant(self):
        return "gelaende_dom" if self.model.currentData() == "dom" \
            else "gelaende"

    def _basemap_source(self, key):
        """(Name, URI, Lage, Variante) einer Hintergrundkarte."""
        variant = self._shade_variant() if key == "gelaende" else key
        name, url, pos = BASEMAPS[variant]
        uri = "type=xyz&url=%s&zmax=19&zmin=0" % url
        if key == "overlay":
            # feste Kachelauflösung: auf hochauflösenden Bildschirmen wählt
            # QGIS sonst zu feine Kacheln und die Schrift wird winzig
            uri += "&tilePixelRatio=1"
        return name, uri, pos, variant

    def _set_basemap(self, key, on):
        proj = QgsProject.instance()
        root = proj.layerTreeRoot()
        lyr = self._find_basemap(key)
        name, uri, pos, variant = self._basemap_source(key)
        if lyr is None:
            if not on:
                return
            lyr = QgsRasterLayer(uri, name, "wms")
            if not lyr.isValid():
                self.iface.messageBar().pushWarning(
                    TITLE, "Die Karte „%s“ konnte nicht geladen werden. "
                    "Internetverbindung prüfen." % name)
                return
            lyr.setCustomProperty(BASEMAP_PROP, key)
            lyr.setCustomProperty(BASEMAP_PROP + "_variant", variant)
            _attribute_basemap(lyr)
            proj.addMapLayer(lyr, False)
            root.insertLayer(0 if pos == "top" else len(root.children()), lyr)
        elif on:
            self._update_basemap_source(lyr, key)
            _attribute_basemap(lyr)
        if key == "overlay":
            self._smooth(lyr)
        node = root.findLayer(lyr.id())
        if node is not None:
            node.setItemVisibilityChecked(on)

    def _update_basemap_source(self, lyr, key):
        """Quelle tauschen, wenn sie nicht mehr passt (Modell, alte Version)."""
        name, uri, _pos, variant = self._basemap_source(key)
        if lyr.source() == uri:
            return
        lyr.setDataSource(uri, name, "wms")
        lyr.setCustomProperty(BASEMAP_PROP + "_variant", variant)
        lyr.triggerRepaint()

    @staticmethod
    def _smooth(lyr):
        """Vergrößerte Kacheln weich statt pixelig darstellen (Schrift)."""
        rf = lyr.resampleFilter()
        if rf is None:
            return
        if not isinstance(rf.zoomedInResampler(), QgsCubicRasterResampler):
            rf.setZoomedInResampler(QgsCubicRasterResampler())
            rf.setZoomedOutResampler(QgsBilinearRasterResampler())
            rf.setMaxOversampling(2.0)
            lyr.triggerRepaint()

    def _model_changed(self, *_):
        lyr = self._find_basemap("gelaende")
        if lyr is not None:
            self._update_basemap_source(lyr, "gelaende")
        self._update_shade_tip()
        self._area_changed()

    def _update_shade_tip(self):
        which = ("Oberflächenschummerung (DOM)" if self._shade_variant() ==
                 "gelaende_dom" else "Geländeschummerung (DGM)")
        self.btn_gelaende.setToolTip(tip("gelaende",
                                         "<b>Derzeit:</b> %s" % which))

    def _sync_basemap_buttons(self, *_):
        root = QgsProject.instance().layerTreeRoot()
        for key, btn in (("gelaende", self.btn_gelaende),
                         ("ortho", self.btn_ortho),
                         ("overlay", self.btn_overlay)):
            lyr = self._find_basemap(key)
            node = root.findLayer(lyr.id()) if lyr else None
            btn.blockSignals(True)
            btn.setChecked(bool(node and node.isVisible()))
            btn.blockSignals(False)

    # ===================================================================
    # 1. Ausschnitt
    # ===================================================================
    def _lock_toggled(self, on):
        if on:
            self._ratio = self.length.value() / max(self.width.value(), 1e-9)

    def _length_changed(self, *_):
        if self._syncing:
            return
        if self.lock.isChecked():
            self._syncing = True
            self.width.setValue(self.length.value() / self._ratio)
            self._syncing = False
        self._area_changed()

    def _width_changed(self, *_):
        if self._syncing:
            return
        if self.lock.isChecked():
            self._syncing = True
            self.length.setValue(self.width.value() * self._ratio)
            self._syncing = False
        self._area_changed()

    @staticmethod
    def _set_quiet(spin, value):
        spin.blockSignals(True)
        spin.setValue(value)
        spin.blockSignals(False)

    def _toggle_tool(self, on):
        if on and self._active_cut is None and not self._adding:
            # ohne aktiven Ausschnitt wie „+“: Eintrag sofort anlegen
            self.btn_tool.blockSignals(True)
            self.btn_tool.setChecked(False)
            self.btn_tool.blockSignals(False)
            self._cut_add()
            return
        if on:
            self._remember_before_tool()
            c = self._cut_by_id(self._active_cut) if self._active_cut else None
            if c is not None and not c.get("visible", True):
                self._set_visible(c, True)
            self.canvas.setMapTool(self.tool)
        elif self.canvas.mapTool() == self.tool:
            self.canvas.unsetMapTool(self.tool)
        self.tool_hints.setVisible(on)
        self._key_filter(on)

    def _key_filter(self, on):
        """Enter und Esc gelten, solange das Werkzeug aktiv ist, egal wo der
        Fokus liegt (Karte, Panel, Liste). Nur Texteingaben behalten sie."""
        app = QApplication.instance()
        if app is None:
            return
        if on and not self._keys_on:
            app.installEventFilter(self._keys)
            self._keys_on = True
        elif not on and self._keys_on:
            app.removeEventFilter(self._keys)
            self._keys_on = False

    def _remember_before_tool(self):
        """Stand vor dem Einschalten des Werkzeugs, für Esc."""
        import copy
        self._flush_autosave()
        c = self._cut_by_id(self._active_cut) if self._active_cut else None
        self._auto_cut = None
        self._tool_backup = (
            QgsPointXY(self.center) if self.center is not None else None,
            self.length.value(), self.width.value(), self.angle.value(),
            copy.deepcopy(c) if c is not None else None)

    def tool_confirm(self):
        """Enter: übernehmen und beenden (gespeichert ist schon)."""
        self._flush_autosave()
        self._stop_tool()

    def tool_cancel(self):
        """Esc: Änderungen seit dem Einschalten verwerfen und beenden."""
        backup = getattr(self, "_tool_backup", None)
        self._autosave_timer.stop()
        self._stop_tool()
        if backup is None:
            return
        center, length, width, angle, cut = backup
        auto = self._auto_cut
        self._auto_cut = None
        if cut is not None and cut.get("provisional"):
            # neuer Ausschnitt nach „+“: ohne Rechteck hat _stop_tool den
            # Eintrag schon entfernt, mit Rechteck bleibt er bestehen
            self._flush_autosave()
            return
        if cut is None and auto is not None and auto == self._active_cut:
            c = self._cut_by_id(auto)
            if c is not None:
                self._cuts.remove(c)
            self._active_cut = None
            self._store_cuts()
            self._fill_cut_list()
            self._update_cut_state()
        if cut is not None:
            for i, c in enumerate(self._cuts):
                if c["id"] == cut["id"]:
                    self._cuts[i] = cut
            self._store_cuts()
            self._refresh_cut_item(cut)
        self.center = center if self._active_cut is not None else None
        self._set_quiet(self.length, length)
        self._set_quiet(self.width, width)
        self._set_quiet(self.angle, angle)
        self._ratio = length / max(width, 1e-9)
        self._area_changed()

    def _stop_tool(self, *_):
        self._drop_provisional()
        if self.canvas.mapTool() == self.tool:
            self.canvas.unsetMapTool(self.tool)
        if self.btn_tool.isChecked():
            self.btn_tool.blockSignals(True)
            self.btn_tool.setChecked(False)
            self.btn_tool.blockSignals(False)
        self.tool_hints.hide()
        self._key_filter(False)

    def _tool_changed(self, new_tool, *_):
        active = new_tool is self.tool
        if not active:
            self._drop_provisional()
        if self.btn_tool.isChecked() != active:
            self.btn_tool.blockSignals(True)
            self.btn_tool.setChecked(active)
            self.btn_tool.blockSignals(False)
        self.tool_hints.setVisible(active)
        self._key_filter(active)

    def _to_base(self, canvas_point):
        return self._tr(self._canvas_crs(), self._crs(BASE_EPSG)).transform(
            QgsPointXY(canvas_point))

    def area_contains(self, canvas_point):
        if self.center is None:
            return False
        pts = self.band.points()
        if len(pts) < 3:
            return False
        g = QgsGeometry.fromPolygonXY([pts + [pts[0]]])
        return g.contains(QgsGeometry.fromPointXY(QgsPointXY(canvas_point)))

    def _edit_name(self, cid):
        it = self._item_for(cid)
        if it is not None:
            self.cut_list.editItem(it, COL_NAME)

    def set_center(self, canvas_point):
        self.center = self._to_base(canvas_point)
        self._area_changed()

    def begin_move(self):
        self._move_start = QgsPointXY(self.center)

    def move_area(self, press_point, cur_point):
        if self._move_start is None:
            return
        a = self._to_base(press_point)
        b = self._to_base(cur_point)
        self.center = QgsPointXY(self._move_start.x() + b.x() - a.x(),
                                 self._move_start.y() + b.y() - a.y())
        self._area_changed()

    def draw_area(self, p1, p2, square=False):
        """Rechteck vom Startpunkt p1 zum Punkt p2 (Kartenkoordinaten).
        square: Quadrat in Landeskoordinaten (Shift), Seite = längere Seite,
        vom Startpunkt aus in Zugrichtung."""
        self.center = self._to_base(QgsPointXY((p1.x() + p2.x()) / 2,
                                               (p1.y() + p2.y()) / 2))
        epsg = self._zone_epsg()
        tr = self._tr(self._canvas_crs(), self._crs(epsg))
        a = tr.transform(QgsPointXY(p1))
        b = tr.transform(QgsPointXY(p2))
        if square:
            dx, dy = b.x() - a.x(), b.y() - a.y()
            side = max(abs(dx), abs(dy))
            b = QgsPointXY(a.x() + (side if dx >= 0 else -side),
                           a.y() + (side if dy >= 0 else -side))
        length = max(1.0, abs(b.x() - a.x()))
        width = max(1.0, abs(b.y() - a.y()))
        zc = QgsPointXY((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
        self.center = (zc if epsg == BASE_EPSG else
                       self._tr(self._crs(epsg),
                                self._crs(BASE_EPSG)).transform(zc))
        self._set_quiet(self.length, length)
        self._set_quiet(self.width, width)
        self._set_quiet(self.angle, 0.0)
        self._ratio = length / width
        self._area_changed()

    def _area_changed(self, *_):
        if (self.center is not None and self._active_cut is None and
                not getattr(self, "_restoring", False)):
            # Jedes Rechteck gehört zu einem Eintrag der Liste,
            # neue Einträge starten mit den Standardwerten
            self._reset_to_defaults(keep_geometry=True)
            self._auto_cut = self._new_cut(defaults=False)["id"]
        c = self._cut_by_id(self._active_cut) if self._active_cut else None
        if c is not None and c.get("provisional") and self.center is not None:
            # erstes Rechteck nach „+“: jetzt ein richtiger Ausschnitt
            del c["provisional"]
            c.update(self._cut_snapshot())
            self._store_cuts()
            self._refresh_cut_item(c)
        self.generation += 1
        self.relief = None
        self.relief_state = "none"
        if self.center is not None:
            self.relief_state = "busy"
            self.preview_timer.start()
        self._update_zone_label()
        self._update_band()
        self._update_info()

    def _update_zone_label(self):
        if self.center is None:
            text = "Automatisch"
        else:
            det = self._detected_zone()
            text = ("Automatisch (erkannt: %s)" % det if det
                    else "Automatisch (außerhalb der Daten)")
        self.zone_combo.setItemText(0, text)

    def _redraw_all(self, *_):
        self._draw_others()
        self._update_band()

    def _update_band(self, *_):
        """Aktiven Ausschnitt aus dem aktuellen Stand zeichnen."""
        c = self._cut_by_id(self._active_cut) if self._active_cut else None
        hidden = (c is not None and not c.get("visible", True) and
                  not self.btn_tool.isChecked())
        if self.center is None or hidden:
            self.band.clear()
            return
        zc = self._zone_center()
        corners = core.rect_corners(zc.x(), zc.y(), self.length.value(),
                                    self.width.value(), self.angle.value())
        try:
            tr = self._tr(self._crs(self._zone_epsg()), self._canvas_crs())
            pts = [tr.transform(QgsPointXY(x, y)) for x, y in corners]
            self.band.set_shape(pts, tr.transform(zc),
                                c.get("name", "") if c else "", active=True)
        except Exception:  # noqa: BLE001
            self.band.clear()

    def _draw_others(self):
        """Alle sichtbaren, nicht aktiven Ausschnitte grau zeichnen."""
        if not hasattr(self, "_others"):
            return
        want = {c["id"]: c for c in self._cuts
                if c["id"] != self._active_cut and c.get("center") and
                c.get("visible", True)}
        for cid in list(self._others):
            if cid not in want:
                self._drop_item(self._others.pop(cid))
        for cid, c in want.items():
            item = self._others.get(cid)
            if item is None:
                item = self._others[cid] = CutItem(self.canvas)
            try:
                item.set_shape(self._cut_polygon(c), name=c.get("name", ""),
                               active=False)
            except Exception:  # noqa: BLE001
                item.clear()

    def _drop_item(self, item):
        try:
            self.canvas.scene().removeItem(item)
        except RuntimeError:
            pass

    # ===================================================================
    # Höhenvorschau
    # ===================================================================
    def _start_preview(self):
        if self.center is None:
            return
        if self.preview_task is not None:
            try:
                self.preview_task.cancel()
            except RuntimeError:
                pass
        t = PreviewTask(self._params(), self.generation, self._preview_done)
        self.preview_task = t
        QgsApplication.taskManager().addTask(t)

    def _preview_done(self, task, ok):
        if task is self.preview_task:
            self.preview_task = None
        if task.generation != self.generation:
            return
        if ok and task.zmin is not None:
            self.preview_grid = task.grid
            self.preview_res = task.grid_res
            self.relief = task.zmax - task.zmin
            self.relief_range = (task.zmin, task.zmax)
            self.relief_state = "ok"
            self.relief_note = task.error or ""
        else:
            self.relief = None
            self.relief_state = "error"
            self.relief_note = task.error or "nicht verfügbar"
        self._update_info()

    # ===================================================================
    # 3. Output
    # ===================================================================
    def _case_changed(self, *_):
        self._fill_formats()
        self._fill_scales()
        self._apply_len_unit()
        self._update_output_widgets()

    def _fill_formats(self):
        case = self._case()
        self.fmt.blockSignals(True)
        self.fmt.clear()
        for key, name in FORMATS[case]:
            self.fmt.addItem(name, key)
        i = self.fmt.findData(self._fmt[case])
        self.fmt.setCurrentIndex(max(0, i))
        self.fmt.blockSignals(False)

    def _fmt_changed(self, *_):
        self._fmt[self._case()] = self.fmt.currentData()
        self._fill_scales()
        self._apply_len_unit()
        self._update_output_widgets()

    def _no_full_scale(self):
        """SVG und PDF sind Pläne in mm: 1 : 1 ergäbe Kilometer-Seiten."""
        return self.fmt.currentData() in ("svg", "pdf")

    def _scale_list(self):
        lst = CAD_SCALES if self._use() == USE_CAD else MODEL_SCALES
        if self._no_full_scale():
            lst = [n for n in lst if n != 1]
        return lst

    def _fill_scales(self):
        n = self._scale_n()
        lst = self._scale_list()
        self.scale_combo.blockSignals(True)
        self.scale_combo.clear()
        for k in sorted(set(lst + [n])):
            self.scale_combo.addItem(_scale_label(k), k)
        self.scale_combo.addItem("Benutzerdefiniert …", CUSTOM)
        self.scale_combo.setCurrentIndex(self.scale_combo.findData(n))
        self.scale_combo.blockSignals(False)
        self.scale_note.setVisible(n == 1)

    def _scale_activated(self, index):
        data = self.scale_combo.itemData(index)
        if data is None:
            return
        if data == CUSTOM:
            n, ok = QInputDialog.getInt(
                self, "Maßstab festlegen", "Maßstabszahl eingeben (1 : …):",
                self._scale_n(), 2 if self._no_full_scale() else 1,
                10_000_000, 100)
            if not ok:
                self._fill_scales()
                return
            data = n
        self._set_scale(int(data))

    def _set_scale(self, n):
        case = self._case()
        old = self._scale_n()
        self._scale[case] = n
        self._fill_scales()
        if case in ("cad3d", "plan") and (old == 1) != (n == 1):
            self._unit[case] = "m" if n == 1 else "mm"
        self._apply_len_unit()
        self._update_output_widgets()

    def _unit_changed(self, *_):
        if not self._forced_mm():
            self._unit[self._case()] = self.unit.currentData()
        self._update_info()

    def _place_changed(self, *_):
        if not self._forced_mm():
            self._place[self._case()] = self.placement.currentData()
        self._update_info()

    def _store_len_values(self):
        if self._len_unit is None:
            return
        self._base[self._len_unit] = self.base.value()
        if self.text_h.value() > 0:
            self._text[self._len_unit] = self.text_h.value()

    def _apply_len_unit(self):
        """Sockelhöhe und Schrifthöhe: bei 1:1 in m, sonst in Modell-mm."""
        new = "m" if self._scale_n() == 1 else "mm"
        if new != self._len_unit:
            self._store_len_values()
            self._len_unit = new
        self.base.blockSignals(True)
        self.base.setSuffix(" " + new)
        self.base.setValue(self._base[new])
        self.base.blockSignals(False)
        self.text_h.blockSignals(True)
        self.text_h.setUnit(new)
        self.text_h.setValue(self._text[new] if self._labels else 0.0)
        self.text_h.blockSignals(False)

    def _labels_changed(self, v):
        self._labels = v > 0
        if v > 0 and self._len_unit:
            self._text[self._len_unit] = v
        self._update_output_widgets()

    def _update_output_widgets(self, *_):
        case = self._case()
        fmt = self.fmt.currentData()
        lines = case in ("plan", "layers")
        self.case_hint.setText(CASE_TEXT[case])
        self.row_modelart.setVisible(case == "cad3d")
        xyz = case == "cad3d" and fmt == "xyz"
        if xyz and self.rb_solid.isChecked():
            self.rb_surface.setChecked(True)
        self.rb_solid.setEnabled(not xyz)
        self.xyz_note.setVisible(xyz)
        self.row_base.setVisible(case == "print" or
                                 (case == "cad3d" and
                                  self.rb_solid.isChecked() and not xyz))
        self.row_interval.setVisible(case == "plan")
        self.row_thick.setVisible(case == "layers")
        self.row_smooth.setVisible(lines)
        self.fmt_hint.setVisible(case == "plan" and fmt in ("svg", "pdf"))
        self.row_text.setVisible(lines)
        forced = self._forced_mm()
        if forced:
            why = "fest bei SVG und PDF"
            self.unit_fixed.set_parts(UNIT_NAMES["mm"], why)
            self.place_fixed.set_parts("Lokal (Ursprung links unten)", why)
        for cb, lab in ((self.unit, self.unit_fixed),
                        (self.placement, self.place_fixed)):
            cb.setVisible(not forced)
            lab.setVisible(forced)
        QTimer.singleShot(0, self._fit_width)
        for cb, want, keep in ((self.unit, "mm", self._unit[case]),
                               (self.placement, core.PLACE_CORNER,
                                self._place[case])):
            cb.blockSignals(True)
            cb.setCurrentIndex(cb.findData(want if forced else keep))
            cb.setEnabled(not forced)
            cb.blockSignals(False)
        self.row_texture.setVisible(not lines and fmt == "obj")
        self._update_info()

    def _each_state(self, visit):
        """Alle Reiterinhalte durchspielen (Fälle, Formate, Modellart,
        Werkzeughinweise) und danach den Stand unverändert wiederherstellen.
        Das automatische Speichern ruht dabei."""
        self._measuring = True
        save = self._collect_settings()
        hints = self.tool_hints.isHidden()
        self.tool_hints.setVisible(True)
        try:
            for use in (self.btn_cad, self.btn_model):
                for res in (self.btn_3d, self.btn_lines):
                    use.setChecked(True)
                    res.setChecked(True)
                    self._case_changed()
                    for i in range(self.fmt.count()):
                        self.fmt.setCurrentIndex(i)
                        for solid in (False, True):
                            self.rb_solid.setChecked(solid)
                            visit()
        finally:
            self.tool_hints.setHidden(hints)
            self._apply_settings(save)
            self._case_changed()
            self._measuring = False
            self._autosave_timer.stop()

    def _freeze_layout(self):
        """Feste Abmessungen: Panelbreite nach dem breitesten Inhalt, Höhe
        der Box EINSTELLUNGEN nach dem längsten (siehe _fit_height)."""
        need = [0]

        def visit():
            need[0] = max(need[0], self._root.minimumSizeHint().width())
        self._each_state(visit)
        self._need_w = need[0]
        self._fit_width()
        self._fit_w_done = None
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.setInterval(120)
        self._fit_timer.timeout.connect(self._fit_height)
        self.tabs.installEventFilter(self)
        self._fit_height()

    def eventFilter(self, obj, ev):  # noqa: N802
        if (obj is getattr(self, "tabs", None) and
                ev.type() == QEvent.Type.Resize):
            bar = self.tabs.tabBar()
            if isinstance(bar, FullTabBar):
                bar.relayout()
            self._fit_timer.start()
        return False

    def _fit_height(self):
        """Box EINSTELLUNGEN genau so hoch wie ihr längster Inhalt bei der
        aktuellen Breite. Im längsten Fall ist der Abstand zur Unterkante
        dann gleich wie oben, in allen anderen Fällen bleibt die Höhe gleich.
        Der Falltext bekommt so viele Zeilen, wie der längste braucht."""
        page = self.tabs.currentWidget()
        width = page.width() if page.width() > 50 else self.tabs.width()
        if width <= 50 or width == self._fit_w_done:
            return
        self._fit_w_done = width
        m = page.layout().contentsMargins()
        hw = max(50, width - m.left() - m.right())
        fm = QFontMetrics(self.case_hint.font())
        lines = max(fm.boundingRect(QRect(0, 0, hw, 100000),
                                    int(Qt.TextFlag.TextWordWrap), t).height()
                    for t in CASE_TEXT.values())
        self.case_hint.setFixedHeight(max(lines, fm.lineSpacing()) + 2)
        pages = [self.tabs.widget(i) for i in range(self.tabs.count())]
        for pg in pages:
            pg.setMinimumHeight(0)
        need = [0]

        def visit():
            for pg in pages:
                lay = pg.layout()
                lay.activate()
                h = lay.totalHeightForWidth(width)
                if h < 0:
                    h = lay.totalSizeHint().height()
                need[0] = max(need[0], h)
        self._each_state(visit)
        for pg in pages:
            pg.setMinimumHeight(need[0])
        # Reiterleiste plus Inhalt, sonst gibt das Reiterfeld ein paar
        # Pixel dazu und der Abstand unten wird größer als oben
        self.tabs.setFixedHeight(self.tabs.tabBar().sizeHint().height() +
                                 need[0])

    def _fit_width(self):
        """Das Panel nie schmäler als sein breitester Inhalt werden lassen.
        Der Wert ist fest, damit sich die Breite beim Umschalten nicht
        ändert."""
        try:
            need = (max(getattr(self, "_need_w", 0),
                        self._root.minimumSizeHint().width()) +
                    self._scroll.verticalScrollBar().sizeHint().width() + 4)
        except RuntimeError:
            return
        self._need_w = need - self._scroll.verticalScrollBar(
        ).sizeHint().width() - 4
        self._scroll.setMinimumWidth(need)

    def _summary(self, p):
        """Kurzfassung der wesentlichen Einstellungen für die Infobox."""
        case = p["case"]
        fmt = p["format"].upper()
        if p["texture"] != textures.NONE:
            fmt += " mit Textur " + textures.SHORT[p["texture"]]
        if p["labels"] and p["result"] == RESULT_LINES:
            fmt += ", beschriftet"
        if case == "cad3d":
            key = ("Punktwolke" if p["format"] == "xyz" else
                   "Volumenkörper" if p["solid"] else "Fläche")
        elif case == "print":
            key = "Sockel %s%s" % (fmt_list(p["base"]), self.base.suffix())
        elif case == "plan":
            key = "Abstand %s m" % fmt_list(p["interval"])
        else:
            key = "Material %s mm" % fmt_list(self.thick.value())
        if p["result"] == RESULT_LINES and p["smooth"]:
            key += ", geglättet"
        self.sum_export.setText(" · ".join([CASE_NAME[case], key, fmt]))
        terrain = ["DGM" if p["model"] == "dgm" else "DOM",
                   "%s m" % fmt_list(p["res"]), p["zone"]]
        if abs(p["exaggeration"] - 1.0) > 1e-9:
            terrain.append("%s-fach überhöht" % _f(p["exaggeration"], 1))
        names = self._map_layer_names() \
            if p["texture"] == textures.MAPVIEW else []
        self.sum_layers.setText(", ".join(names) if names
                                else "keine sichtbaren Layer")
        self.row_layers.setVisible(p["texture"] == textures.MAPVIEW)
        self.sum_terrain.setText(" · ".join(terrain))
        self.sum_scale.setText("%s · %s · %s" % (
            _scale_label(p["scale_n"]), p["unit"],
            PLACE_SHORT[p["placement"]]))

    def _warnings(self, p, est=None):
        w = []
        if self.center is None:
            w.append("Noch kein Ausschnitt festgelegt. Im Reiter "
                     "„1. Ausschnitt“ auf der Karte wählen.")
        elif (self.zone_combo.currentData() == "auto" and
              self._detected_zone() is None):
            w.append("Der Ausschnitt liegt außerhalb der Daten des Landes "
                     "Tirol. Ausschnitt verschieben.")
        if self.relief_state == "error":
            w.append("Höhen konnten nicht ermittelt werden (%s). "
                     "Internetverbindung prüfen." % (
                         self.relief_note or "Server nicht erreichbar"))
        if est is not None and est["triangles"] > WARN_TRIANGLES:
            w.append("Sehr großes Modell. Export und Weiterbearbeitung werden "
                     "langsam. Im Reiter „2. Gelände“ eine gröbere Auflösung "
                     "wählen.")
        if (p["use"] == USE_MODEL and p["placement"] == core.PLACE_GK and
                not self._forced_mm()):
            w.append("Mit Landeskoordinaten liegt das Modell weit vom "
                     "Nullpunkt entfernt. Slicer und Lasersoftware setzen es "
                     "dann oft außerhalb der Druckplatte.")
        if (p["texture"] == textures.MAPVIEW and
                not self.canvas.layers()):
            w.append("Für die Textur „Kartenansicht“ ist in QGIS kein Layer "
                     "sichtbar. Layer einblenden oder eine andere Textur "
                     "wählen.")
        n = p["scale_n"]
        if n != 1 and p["case"] in ("cad3d", "print"):
            limit = 0.0005 * n
            fitting = [r for r in core.RESOLUTIONS if r <= limit + 1e-9]
            rec = max(fitting) if fitting else min(core.RESOLUTIONS)
            if p["res"] > rec + 1e-9:
                w.append("Die Auflösung %s m ist für %s zu grob, im Modell "
                         "werden Stufen sichtbar. Im Reiter „2. Gelände“ "
                         "%s m wählen." % (fmt_list(p["res"]),
                                           _scale_label(n), fmt_list(rec)))
        self.warn.setText("\n".join("⚠  " + t for t in w))
        self.warn_wrap.setVisible(bool(w))

    def _update_info(self, *_):
        p = self._params()
        self._summary(p)
        self.info_sizes.setVisible(self.center is not None)
        unit = p["unit"]
        case = p["case"]
        f = core.unit_factor(p["scale_n"], unit)

        if case in ("plan", "layers"):
            iv = p["interval"]
            if case == "layers":
                v = fmt_list(iv)
                self.lines_hint.set_variants(
                    "ergibt %s m Schichthöhe" % v, "%s m Schichthöhe" % v,
                    "= %s m" % v)
            if self.relief_state == "ok":
                n = isolines.count(*self.relief_range, iv)
                if case == "layers":
                    stack = (n + 1) * self.thick.value() if p["scale_n"] != 1 \
                        else (n + 1) * iv * p["exaggeration"] * f
                    self.val_size.setText(_dims(
                        [p["length"] * f, p["width"] * f, stack], unit) + INFO)
                    self.lab_count.setText("Schichten")
                    self.val_count.setText("%d" % (n + 1) + INFO)
                else:
                    self.val_size.setText(_dims(
                        [p["length"] * f, p["width"] * f], unit) + INFO)
                    self.lab_count.setText("Höhenlinien")
                    self.val_count.setText("%d" % n + INFO)
                self.row_count.show()
            else:
                self.val_size.setText(_dims(
                    [p["length"] * f, p["width"] * f], unit) + " · " +
                    self._z_state())
                self.row_count.hide()
            self.val_file.setText(_size_text(self._lines_bytes(p)))
            self.val_file.setToolTip("")
            self._warnings(p)
            self._update_cut_state()
            return

        base_r = core.base_real(p["base"], p["scale_n"])
        X, Y, Z = core.output_dims(p["length"], p["width"], p["scale_n"],
                                   unit, self.relief, p["exaggeration"],
                                   p["solid"], base_r)
        self.row_count.hide()
        if self.relief_state == "ok":
            size = _dims([X, Y, Z], unit) + INFO
            if self.relief_note:
                size += " (%s)" % self.relief_note
        else:
            size = _dims([X, Y], unit) + " · " + self._z_state()
        self.val_size.setText(size)

        est = core.estimate(p["length"], p["width"], p["res"], p["solid"])
        nbytes = core.file_bytes(
            p["format"], p["length"], p["width"], p["res"], p["solid"],
            p["scale_n"], unit, p["placement"],
            zrange=self._z_range(p),
            base=base_r, center=(p["cx"], p["cy"]),
            texture=p["texture"] != textures.NONE)
        txt = _size_text(nbytes)
        tip = "%s Punkte, %s Dreiecke" % (_n(est["nodes"]),
                                          _n(est["triangles"]))
        if p["texture"] != textures.NONE:
            corners = core.rect_corners(0, 0, p["length"], p["width"],
                                        p["angle"])
            _, nx, ny, px = textures.request(corners, p["texture"], p["res"])
            txt += " + Textur " + _size_text(nx * ny * 0.3).replace(
                "ca. ", "")
            tip += ("\nTextur: %s × %s Pixel, %s cm pro Pixel"
                    % (_n(nx), _n(ny), _f(px * 100, 0)))
        self.val_file.setText(txt)
        self.val_file.setToolTip(tip)
        self._warnings(p, None if p["format"] == "xyz" else est)
        self._update_cut_state()

    def _z_range(self, p):
        """Höhenbereich für die Größenschätzung, überhöht ab tiefstem
        Punkt."""
        if self.relief_state != "ok" or not self.relief_range:
            return None
        lo, hi = self.relief_range
        return lo, lo + (hi - lo) * p["exaggeration"]

    def _lines_bytes(self, p):
        """Grobe Dateigröße der Linien aus der Höhenvorschau: Zahl der
        Linienschnitte mit den Rasterkanten ergibt die Linienlänge."""
        G = self.preview_grid
        if G is None or self.relief_state != "ok":
            return 0
        iv = p["interval"]
        base = isolines.levels(*self.relief_range, iv)[0]
        k = lambda a: np.floor((a - base) / iv)  # noqa: E731
        cross = 0.0
        for a, b in ((G[:, :-1], G[:, 1:]), (G[:-1, :], G[1:, :])):
            ok = ~(np.isnan(a) | np.isnan(b))
            cross += np.abs(k(a[ok]) - k(b[ok])).sum()
        length = cross * self.preview_res * 0.8          # m Linie gesamt
        verts = length / max(p["res"], 0.5)
        per = {"dxf": 75, "svg": 18, "pdf": 20}.get(p["format"], 30)
        return verts * per

    def _z_state(self):
        if self.center is None:
            return "Z nach Wahl des Ausschnitts"
        if self.relief_state == "busy":
            return "Z wird ermittelt …"
        return "Z: %s" % (self.relief_note or "nicht verfügbar")

    # ===================================================================
    # Gespeicherte Ausschnitte (im QGIS-Projekt)
    # ===================================================================
    def _load_cuts(self, *_):
        txt, ok = QgsProject.instance().readEntry(PROJECT_SCOPE, PROJECT_KEY,
                                                  "")
        try:
            data = json.loads(txt) if ok and txt else []
        except ValueError:
            data = []
        if hasattr(self, "_autosave_timer"):
            self._autosave_timer.stop()
        # Einträge ohne Lage (aus früheren Versionen) still weglassen
        self._cuts = [c for c in data if isinstance(c, dict) and "id" in c
                      and c.get("center")]
        self._active_cut = None
        self._fill_cut_list()
        if hasattr(self, "band"):
            self._clear_area()
            self._draw_others()

    def _clear_area(self):
        """Kein Ausschnitt markiert: Rechteck, Kreuz und Höhenvorschau weg,
        Modellinformation zurückgesetzt. Die Feldwerte bleiben als
        Ausgangswerte für den nächsten Ausschnitt."""
        self._stop_tool()
        self.preview_timer.stop()
        if self.preview_task is not None:
            try:
                self.preview_task.cancel()
            except RuntimeError:
                pass
        self.center = None
        self.preview_grid = None
        self.relief_range = None
        self._area_changed()

    def _store_cuts(self):
        """Im Projekt speichern. Ein vorläufiger Eintrag (nach „+“, noch
        ohne Rechteck) wird nicht gespeichert."""
        proj = QgsProject.instance()
        keep = [c for c in self._cuts if not c.get("provisional")]
        proj.writeEntry(PROJECT_SCOPE, PROJECT_KEY,
                        json.dumps(keep, ensure_ascii=False))
        proj.setDirty(True)

    def _drop_provisional(self):
        """Vorläufigen Eintrag ohne Rechteck entfernen (Werkzeug beendet,
        ohne dass ein Ausschnitt gesetzt wurde)."""
        prov = [c for c in self._cuts if c.get("provisional")]
        if not prov:
            return
        for c in prov:
            self._cuts.remove(c)
            if c["id"] == self._active_cut:
                self._active_cut = None
        self._fill_cut_list()
        self._update_cut_state()

    def _cut_row_height(self):
        """Zeilenhöhe der Ausschnittliste: Text oder Symbol, je nachdem was
        höher ist. Alle Zeilen bekommen genau diese Höhe."""
        return max(self.cut_list.fontMetrics().height() + 8, 24)

    def _fit_cut_list_height(self):
        """Liste so hoch, dass genau drei Ausschnitte Platz haben."""
        lst = self.cut_list
        self._row_h = self._cut_row_height()
        lst.ensurePolished()
        head = lst.header().sizeHint().height()
        lst.setFixedHeight(head + 3 * self._row_h + 2 * lst.frameWidth())

    def _icon(self, name, c1, c2=None):
        sel = self.cut_list.palette().color(QPalette.ColorRole.HighlightedText)
        key = (name, QColor(c1).name(), QColor(c2 or c1).name(), sel.name())
        cache = self.__dict__.setdefault("_icons", {})
        if key not in cache:
            cache[key] = svg_icon(name, c1, c2, selected=sel)
        return cache[key]

    def _set_item_icons(self, it, c):
        """Symbole und Tooltips einer Zeile nach dem Zustand des Ausschnitts."""
        acc = accent_color(self.cut_list)
        name = c.get("name", "")
        active = c["id"] == self._active_cut
        visible = c.get("visible", True)
        new = bool(c.get("provisional"))
        font = it.font(COL_NAME)
        font.setBold(active)            # aktiver Ausschnitt fett
        font.setItalic(new)             # noch ohne Rechteck: kursiv
        it.setFont(COL_NAME, font)
        if new:
            it.setIcon(COL_EYE, self._icon("eye", GREY))
            it.setIcon(COL_ZOOM, self._icon("zoom", GREY))
        else:
            it.setIcon(COL_EYE, self._icon("eye", acc) if visible
                       else self._icon("eye_off", GREY))
            it.setIcon(COL_ZOOM, self._icon("zoom", DARK, acc))
        it.setToolTip(COL_EYE, tip("cut_eye"))
        it.setToolTip(COL_ZOOM, tip("cut_zoom", "Ausschnitt „%s“" % name))
        if new:
            it.setToolTip(COL_NAME, "<b>%s</b><br>noch nicht auf der Karte "
                          "gesetzt" % name)
            return
        info = "%s m × %s m · Drehung %s °" % (
            _f(c.get("length", 0), 0), _f(c.get("width", 0), 0),
            _f(c.get("angle", 0.0), 1))
        date = self._cut_date(c)
        it.setToolTip(COL_NAME, "<b>%s</b><br>%s%s" % (
            name, info, "<br>Zuletzt gespeichert: %s" % date if date else ""))

    def _fill_cut_list(self):
        lst = self.cut_list
        lst.blockSignals(True)
        keep = self._selected_cut_id() or self._active_cut
        lst.clear()
        for c in self._cuts:
            it = QTreeWidgetItem(["", c.get("name", ""), ""])
            it.setData(COL_NAME, Qt.ItemDataRole.UserRole, c["id"])
            flags = (it.flags() | Qt.ItemFlag.ItemIsEditable) & \
                ~Qt.ItemFlag.ItemIsDropEnabled   # nicht verschachteln
            if c.get("provisional"):
                flags &= ~Qt.ItemFlag.ItemIsDragEnabled
            it.setFlags(flags)
            it.setSizeHint(COL_NAME, QSize(0, self._row_h))
            self._set_item_icons(it, c)
            lst.addTopLevelItem(it)
            if c["id"] == keep:
                lst.setCurrentItem(it)
        lst.blockSignals(False)
        self._update_del_button()
        if hasattr(self, "tips"):
            self.tips.watch(lst)

    def _refresh_icons(self):
        """Symbole, Schrift und Tooltips neu setzen (ohne itemChanged)."""
        blocked = self.cut_list.blockSignals(True)
        for i in range(self.cut_list.topLevelItemCount()):
            it = self.cut_list.topLevelItem(i)
            c = self._cut_by_id(it.data(COL_NAME, Qt.ItemDataRole.UserRole))
            if c is not None:
                self._set_item_icons(it, c)
        self.cut_list.blockSignals(blocked)

    def _selected_cut_id(self):
        it = self.cut_list.currentItem()
        if it is None or not it.isSelected():
            return None
        cid = it.data(COL_NAME, Qt.ItemDataRole.UserRole)
        return cid if self._cut_by_id(cid) is not None else None

    def _update_del_button(self):
        self.btn_cut_del.setEnabled(self._selected_cut_id() is not None or
                                    self._active_cut is not None)

    def _cut_selection(self, *_):
        self._update_del_button()

    @staticmethod
    def _cut_date(c):
        try:
            return datetime.fromisoformat(c["date"]).strftime("%d.%m.%Y %H:%M")
        except (KeyError, ValueError, TypeError):
            return ""

    def _cut_by_id(self, cid):
        for c in self._cuts:
            if c["id"] == cid:
                return c
        return None

    def _item_for(self, cid):
        for i in range(self.cut_list.topLevelItemCount()):
            it = self.cut_list.topLevelItem(i)
            if it.data(COL_NAME, Qt.ItemDataRole.UserRole) == cid:
                return it
        return None

    # --- Zustand eines Ausschnitts und ungespeicherte Änderungen
    def _cut_snapshot(self):
        return {"center": ([self.center.x(), self.center.y()]
                           if self.center is not None else None),
                "length": self.length.value(), "width": self.width.value(),
                "angle": self.angle.value(),
                "settings": self._collect_settings(geometry=False)}

    @staticmethod
    def _norm(v):
        if isinstance(v, float):
            return round(v, 3)
        if isinstance(v, dict):
            return {k: GelaendeDock._norm(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [GelaendeDock._norm(x) for x in v]
        return v

    def _cut_dirty(self):
        c = self._cut_by_id(self._active_cut) if self._active_cut else None
        if c is None:
            return False
        keys = ("center", "length", "width", "angle", "settings")
        stored = {k: c.get(k) for k in keys}
        return self._norm(stored) != self._norm(self._cut_snapshot())

    def _update_cut_state(self):
        if not hasattr(self, "_autosave_timer") or getattr(
                self, "_measuring", False):
            return
        c = self._cut_by_id(self._active_cut) if self._active_cut else None
        self._update_del_button()
        title = "EINSTELLUNGEN"
        if c is not None:
            title += " · %s" % c.get("name", "")
        self.set_title.setText(title)
        if self._cut_dirty():
            self._autosave_timer.start()

    def _flush_autosave(self):
        """Ausstehendes automatisches Speichern sofort ausführen."""
        if not hasattr(self, "_autosave_timer"):
            return
        self._autosave_timer.stop()
        self._autosave()

    def _autosave(self):
        """Markierten Ausschnitt mit dem aktuellen Stand überschreiben."""
        if self._cut_dirty():
            self._cut_save()

    def _refresh_cut_item(self, c):
        """Zeile in der Liste nachführen, ohne sie neu aufzubauen (ein
        offener Namenseditor bleibt so erhalten)."""
        it = self._item_for(c["id"])
        if it is None:
            self._fill_cut_list()
            return
        self.cut_list.blockSignals(True)
        self._set_item_icons(it, c)
        self.cut_list.blockSignals(False)

    # --- Knöpfe
    def _next_name(self):
        """„Ausschnitt N“ mit der höchsten vorhandenen Nummer plus 1, damit
        eine Nummer nie zwei verschiedene Ausschnitte bezeichnet."""
        nums = [int(m.group(1)) for m in
                (re.fullmatch(r"Ausschnitt (\d+)", c.get("name", ""))
                 for c in self._cuts) if m]
        return "Ausschnitt %d" % (max(nums, default=0) + 1)

    def _new_cut(self, defaults=True, provisional=False):
        """Neuen Ausschnitt aus dem aktuellen Stand anlegen und markieren.
        Koordinaten auf Standard: CAD Landeskoordinaten, Modellbau lokal."""
        self.lock.blockSignals(True)
        self.lock.setChecked(False)
        self.lock.blockSignals(False)
        if defaults:
            self._place = dict(DEFAULT_PLACE)
        c = {"id": uuid.uuid4().hex, "name": self._next_name(),
             "date": datetime.now().isoformat(timespec="seconds"),
             "visible": True}
        if provisional:
            c["provisional"] = True
        self._active_cut = c["id"]
        self._update_output_widgets()
        c.update(self._cut_snapshot())
        self._cuts.append(c)
        self._store_cuts()
        self._fill_cut_list()
        self._update_cut_state()
        return c

    def _cut_add(self):
        """+: legt sofort einen vorläufigen Eintrag an und schaltet das
        Kartenwerkzeug ein. Mit dem ersten Rechteck wird er ein richtiger
        Ausschnitt. Endet das Werkzeug ohne Rechteck, verschwindet er."""
        self._stop_tool()
        self._flush_autosave()
        self.tabs.setCurrentIndex(0)
        self._active_cut = None
        self._reset_to_defaults()
        self._clear_area()
        self._new_cut(defaults=False, provisional=True)
        self._refresh_icons()
        self._draw_others()
        self._update_del_button()
        self._adding = True
        try:
            self.btn_tool.setChecked(True)
        finally:
            self._adding = False
        cid = self._active_cut
        it = self._item_for(cid)
        if it is not None:
            self.cut_list.setCurrentItem(it)
            QTimer.singleShot(0, lambda: self._edit_name(cid))

    def _reset_to_defaults(self, keep_geometry=False):
        """Alle Werte der Reiter auf die Werkseinstellungen, der gewählte
        Fall („Verwenden für“, „Exportieren als“) bleibt stehen."""
        d = dict(self._factory)
        d["use"], d["result"] = self._use(), self._result()
        if keep_geometry:
            for k in ("length", "width", "angle", "lock"):
                d.pop(k, None)
        was = getattr(self, "_restoring", False)
        self._restoring = True      # kein Auto-Eintrag während des Setzens
        try:
            self._apply_settings(d)
            self._place = dict(DEFAULT_PLACE)
            self._case_changed()
            self._model_changed()
            self._update_output_widgets()
        finally:
            self._restoring = was

    def _cut_save(self):
        c = self._cut_by_id(self._active_cut) if self._active_cut else None
        if c is None:
            return
        c.update(self._cut_snapshot())
        c["date"] = datetime.now().isoformat(timespec="seconds")
        self._store_cuts()
        self._refresh_cut_item(c)
        self._update_cut_state()

    def _cut_delete(self):
        """−: markierten Ausschnitt löschen (sonst den aktiven)."""
        self._stop_tool()
        cid = self._selected_cut_id() or self._active_cut
        c = self._cut_by_id(cid) if cid else None
        if c is None:
            return
        ans = QMessageBox.question(
            self, "Ausschnitt löschen", "Ausschnitt „%s“ aus der Liste "
            "löschen?\nDas lässt sich nicht rückgängig machen."
            % c.get("name", ""))
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._cuts.remove(c)
        if cid == self._active_cut:
            self._autosave_timer.stop()
            self._active_cut = None
            self._store_cuts()
            self._fill_cut_list()
            self._clear_area()
        else:
            self._store_cuts()
            self._fill_cut_list()
        self._draw_others()
        self._update_del_button()

    def _cut_renamed(self, it, col):
        if col != COL_NAME:
            return
        c = self._cut_by_id(it.data(COL_NAME, Qt.ItemDataRole.UserRole))
        if c is None:
            return
        name = it.text(COL_NAME).strip()
        if not name:
            self._fill_cut_list()
            return
        if name != c.get("name"):
            c["name"] = name
            self._store_cuts()
            self._fill_cut_list()
            self._update_cut_state()
            self._redraw_all()

    def _cut_double(self, it, col):
        """Doppelklick auf den Namen aktiviert (Auge und Lupe reagieren schon
        auf den einfachen Klick)."""
        if col == COL_NAME:
            self._cut_activate(it.data(COL_NAME, Qt.ItemDataRole.UserRole))

    def _cut_clicked(self, it, col):
        """Einfacher Klick markiert nur. Auf den Symbolen: Auge blendet ein
        und aus, Lupe zoomt."""
        cid = it.data(COL_NAME, Qt.ItemDataRole.UserRole)
        c = self._cut_by_id(cid)
        if c is None or c.get("provisional"):
            return
        if col == COL_EYE:
            self._set_visible(c, not c.get("visible", True))
        elif col == COL_ZOOM:
            self._cut_zoom(cid)
        self._update_del_button()

    def _set_visible(self, c, on):
        if c.get("visible", True) == on:
            return
        c["visible"] = on
        self._store_cuts()
        self._refresh_cut_item(c)
        self._redraw_all()

    def _cut_menu(self, pos):
        """Rechtsklick: Umbenennen, Duplizieren."""
        it = self.cut_list.itemAt(pos)
        if it is None:
            return
        self.cut_list.setCurrentItem(it)
        cid = it.data(COL_NAME, Qt.ItemDataRole.UserRole)
        menu = QMenu(self.cut_list)
        a_ren = menu.addAction("Umbenennen")
        a_dup = menu.addAction("Duplizieren")
        c = self._cut_by_id(cid)
        a_dup.setEnabled(c is not None and not c.get("provisional"))
        act = menu.exec(self.cut_list.viewport().mapToGlobal(pos))
        if act is a_ren:
            self.cut_list.editItem(it, COL_NAME)
        elif act is a_dup:
            self._cut_duplicate(cid)

    def _cut_reordered(self):
        """Nach dem Ziehen: Reihenfolge der Liste übernehmen und speichern."""
        order = []
        for i in range(self.cut_list.topLevelItemCount()):
            it = self.cut_list.topLevelItem(i)
            c = self._cut_by_id(it.data(COL_NAME, Qt.ItemDataRole.UserRole))
            if c is not None and c not in order:
                order.append(c)
        order += [c for c in self._cuts if c not in order]
        self._cuts = order
        self._store_cuts()
        self._fill_cut_list()

    def _copy_name(self, name):
        names = {c.get("name", "") for c in self._cuts}
        cand = "%s Kopie" % name
        k = 2
        while cand in names:
            cand = "%s Kopie %d" % (name, k)
            k += 1
        return cand

    def _cut_duplicate(self, cid):
        """Kopie mit Lage und Einstellungen, direkt unter dem Original. Die
        Kopie wird aktiv."""
        self._stop_tool()
        self._flush_autosave()
        c = self._cut_by_id(cid)
        if c is None:
            return
        new = copy.deepcopy(c)
        new.update({"id": uuid.uuid4().hex,
                    "name": self._copy_name(c.get("name", "")),
                    "date": datetime.now().isoformat(timespec="seconds"),
                    "visible": True})
        self._cuts.insert(self._cuts.index(c) + 1, new)
        self._store_cuts()
        self._fill_cut_list()
        self._cut_activate(new["id"])
        return new

    def _cut_activate(self, cid):
        """Ausschnitt aktivieren: Einstellungen laden, auf der Karte blau."""
        c = self._cut_by_id(cid)
        if c is None:
            return
        if cid != self._active_cut:
            self._stop_tool()
            self._flush_autosave()
            self._active_cut = c["id"]
            d = dict(c.get("settings", {}))
            d.update({"length": c["length"], "width": c["width"],
                      "angle": c.get("angle", 0.0),
                      "lock": d.get("lock", False)})
            self._apply_settings(d)
            self.center = (QgsPointXY(*c["center"]) if c.get("center")
                           else None)
            self._case_changed()
            self._model_changed()
            # Stand aus älteren Versionen still angleichen, ohne neues Datum
            self._autosave_timer.stop()
            if self._cut_dirty():
                c.update(self._cut_snapshot())
                self._store_cuts()
        if not c.get("visible", True):
            c["visible"] = True
            self._store_cuts()
        it = self._item_for(cid)
        if it is not None:
            self.cut_list.blockSignals(True)
            self.cut_list.setCurrentItem(it)
            self.cut_list.blockSignals(False)
        self._refresh_icons()
        self._redraw_all()
        self._update_cut_state()

    def _cut_pick(self, cid, zoom=False):
        """Aktivieren, optional zoomen (für ältere Aufrufe)."""
        self._cut_activate(cid)
        if zoom:
            self._cut_zoom(cid)

    def _cut_polygon(self, c):
        """Ecken eines gespeicherten Ausschnitts in Kartenkoordinaten."""
        center = QgsPointXY(*c["center"])
        zone = c.get("settings", {}).get("zone", "auto")
        if zone not in core.ZONES:
            zone = boundary.detect_zone(center.x(), center.y()) or "M28"
        epsg = core.ZONES[zone]["epsg"]
        if epsg != BASE_EPSG:
            center = self._tr(self._crs(BASE_EPSG),
                              self._crs(epsg)).transform(center)
        corners = core.rect_corners(center.x(), center.y(), c["length"],
                                    c["width"], c.get("angle", 0.0))
        tr = self._tr(self._crs(epsg), self._canvas_crs())
        return [tr.transform(QgsPointXY(x, y)) for x, y in corners]

    def _cut_zoom(self, cid):
        """Nur zoomen, nicht aktivieren. Ausgeblendete werden eingeblendet."""
        c = self._cut_by_id(cid)
        if c is None or not c.get("center"):
            return
        if not c.get("visible", True):
            self._set_visible(c, True)
        try:
            pts = self._cut_polygon(c)
        except Exception:  # noqa: BLE001
            return
        rect = QgsGeometry.fromPolygonXY([pts + [pts[0]]]).boundingBox()
        rect.scale(1.4)
        self.canvas.setExtent(rect)
        self.canvas.refresh()

    def _remember_in_cut(self):
        """Still: beim Export die Einstellungen im aktiven Ausschnitt ablegen,
        wenn dessen Lage unverändert ist."""
        c = self._cut_by_id(self._active_cut) if self._active_cut else None
        if c is None or self.center is None or not c.get("center"):
            return
        snap = self._cut_snapshot()
        geo = ("center", "length", "width", "angle")
        if self._norm({k: c.get(k) for k in geo}) == self._norm(
                {k: snap[k] for k in geo}):
            c["settings"] = snap["settings"]
            self._store_cuts()
            self._update_cut_state()

    # ===================================================================
    # Über dieses Plugin
    # ===================================================================
    def _show_info(self):
        QMessageBox.about(self, "Über %s" % TITLE, (
            "<h3>%s</h3>"
            "<p>Version %s</p>"
            "<p>© %d %s, %s<br>"
            "<a href='https://www.andreasauer.at'>www.andreasauer.at</a></p>"
            "<p>Exportiert Laserscan-Höhendaten des Landes Tirol als "
            "3D-Geländemodell, für den 3D-Druck, als Höhenlinienplan oder "
            "als Schichtenmodell zum Laserschneiden.</p>"
            "<p><b>Lizenz:</b> GNU General Public License, Version 3 oder "
            "später, mit Zusatzbedingungen nach § 7: Der Name des Autors "
            "muss erhalten bleiben, veränderte Fassungen müssen als solche "
            "gekennzeichnet sein, Name und Logo sind nicht mitlizenziert "
            "(Datei LICENSE)<br>Quellcode und Fehlermeldungen: "
            "<a href='https://github.com/Andreas-Auer/gelaende-tirol'>"
            "github.com/Andreas-Auer/gelaende-tirol</a></p>"
            "<p><b>Datenquellen:</b><br>Höhenmodelle und Orthofoto: "
            "Datenquelle: Land Tirol - "
            "<a href='https://data.tirol.gv.at'>data.tirol.gv.at</a>, "
            "Lizenz CC BY 4.0<br>Hintergrundkarten: Datenquelle: "
            "<a href='https://basemap.at'>basemap.at</a>, Lizenz CC BY 4.0"
            "</p>") % (TITLE, self.version, YEAR, AUTHOR, PLACE))

    # ===================================================================
    # Export
    # ===================================================================
    def _export(self):
        self._stop_tool()
        if self.task is not None:
            self.iface.messageBar().pushInfo(
                TITLE, "Es läuft bereits ein Export. Bitte warten, bis er "
                "fertig ist.")
            return
        if self.center is None:
            QMessageBox.information(
                self, "Kein Ausschnitt", "Es ist noch kein Ausschnitt "
                "festgelegt.\nIm Reiter „1. Ausschnitt“ auf „Ausschnitt auf "
                "der Karte erstellen oder bearbeiten“ klicken und den "
                "Ausschnitt in der Karte wählen.")
            return
        p = self._params()
        if p["result"] == RESULT_3D and p["format"] != "xyz":
            est = core.estimate(p["length"], p["width"], p["res"], p["solid"])
            if est["triangles"] > WARN_TRIANGLES:
                ans = QMessageBox.question(
                    self, "Sehr großes Modell", "Das Modell hat über %s "
                    "Millionen Dreiecke. Export und Weiterbearbeitung in CAD- "
                    "oder 3D-Programmen werden langsam.\nEine gröbere Auflösung im Reiter "
                    "„2. Gelände“ verkleinert das Modell.\n\nTrotzdem "
                    "exportieren?" % _n(est["triangles"] / 1e6))
                if ans != QMessageBox.StandardButton.Yes:
                    return
        ext = p["format"]
        c = self._cut_by_id(self._active_cut) if self._active_cut else None
        base = _safe_name(c.get("name", "")) if c else ""
        folder = self._export_dir()
        name = next_file_name(folder, "%s_%s_1-%d" % (
            base or "Gelaende", FILE_CASE[p["case"]], p["scale_n"]), ext)
        start = os.path.join(folder, name)
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportieren als %s" % CASE_NAME[p["case"]], start,
            "%s (*.%s)" % (ext.upper(), ext))
        if not path:
            return
        if not path.lower().endswith("." + ext):
            path += "." + ext
        p["path"] = path
        QgsSettings().setValue(SETTINGS + "export_dir",
                               os.path.dirname(path))
        self._save_settings()
        self._remember_in_cut()
        self._export_running(True)
        if p["texture"] == textures.MAPVIEW:
            self._render_map(p)
        else:
            self._start_export(p)

    def _export_dir(self):
        """Zuletzt verwendeter Exportordner, sonst der Schreibtisch."""
        d = QgsSettings().value(SETTINGS + "export_dir", "")
        if d and os.path.isdir(d):
            return d
        desk = os.path.expanduser("~/Desktop")
        return desk if os.path.isdir(desk) else os.path.expanduser("~")

    # ----- Export läuft: Knopf wird zu „Export abbrechen“, Esc bricht ab
    def _export_running(self, on):
        self._exporting = on
        self.btn_export.setText("Export abbrechen" if on else
                                "Exportieren …")
        self.btn_export.setToolTip(tip("export_cancel" if on else "export"))
        self.btn_export.setEnabled(True)
        app = QApplication.instance()
        if app is not None:
            if on and not self._export_keys_on:
                app.installEventFilter(self._export_keys)
                self._export_keys_on = True
            elif not on and self._export_keys_on:
                app.removeEventFilter(self._export_keys)
                self._export_keys_on = False

    def _export_clicked(self):
        if getattr(self, "_exporting", False):
            self._cancel_export()
        else:
            self._export()

    def _cancel_export(self):
        """Laufenden Export abbrechen (Knopf oder Esc)."""
        if not getattr(self, "_exporting", False):
            return
        self.btn_export.setEnabled(False)
        self.btn_export.setText("Wird abgebrochen …")
        if self._render_job is not None:
            # Kartenansicht wird noch gerendert: Export gar nicht starten
            self._cancel_pending = True
            self._render_job.cancel()
            return
        if self.task is not None:
            self.task.cancel()

    def _start_export(self, p):
        if getattr(self, "_cancel_pending", False):
            self._cancel_pending = False
            tmp = p.get("map_texture")
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            self._export_running(False)
            self.iface.messageBar().pushInfo(TITLE, "Export abgebrochen.")
            return
        p["started"] = datetime.now().timestamp()
        self.task = ExportTask(p, self._export_done)
        QgsApplication.taskManager().addTask(self.task)
        self.iface.messageBar().pushInfo(
            TITLE, "Export läuft. Der Fortschritt steht unten rechts in "
            "QGIS.")

    def _map_layer_names(self):
        return [lyr.name() for lyr in self.canvas.layers()]

    def _map_uses_basemap(self):
        return any(lyr.customProperty(BASEMAP_PROP)
                   for lyr in self.canvas.layers())

    def _render_map(self, p):
        """Textur „Kartenansicht“: sichtbare Layer im Modellmaßstab rendern,
        achsparallel in Landeskoordinaten wie das Orthofoto."""
        corners = core.rect_corners(p["cx"], p["cy"], p["length"],
                                    p["width"], p["angle"])
        tb, nx, ny, px = textures.request(corners, textures.MAPVIEW, p["res"])
        scale = p["scale_n"] if p["scale_n"] >= 100 else 1000
        ms = QgsMapSettings()
        ms.setLayers(self.canvas.layers())
        ms.setDestinationCrs(self._crs(core.ZONES[p["zone"]]["epsg"]))
        ms.setTransformContext(QgsProject.instance().transformContext())
        ms.setBackgroundColor(QColor(255, 255, 255))
        ms.setOutputSize(QSize(nx, ny))
        ms.setOutputDpi(scale * 0.0254 / px)
        ms.setExtent(QgsRectangle(*tb))
        ms.setFlag(Qgis.MapSettingsFlag.Antialiasing, True)
        ms.setFlag(Qgis.MapSettingsFlag.DrawLabeling, True)
        job = QgsMapRendererParallelJob(ms)
        self._render_job = job

        def done():
            self._render_job = None
            img = job.renderedImage()
            fd, tmp = tempfile.mkstemp(suffix=".png", prefix="gte_map_")
            os.close(fd)
            if img.isNull() or not img.save(tmp, "PNG"):
                p["texture_note"] = "Kartenansicht konnte nicht gerendert " \
                    "werden"
                p["map_texture"] = None
            else:
                p["map_texture"] = tmp
            self._start_export(p)

        p["map_layers"] = self._map_layer_names()
        p["map_basemap"] = self._map_uses_basemap()
        job.finished.connect(done)
        self.iface.messageBar().pushInfo(
            TITLE, "Kartenansicht wird für die Textur gerendert …")
        job.start()

    def _remove_partial(self, p):
        """Beim Abbruch angefangene Dateien entfernen (nur solche, die
        während dieses Exports geschrieben wurden)."""
        path = p.get("path")
        if not path:
            return
        folder = os.path.dirname(path)
        stem = os.path.join(folder, plain_name(
            os.path.splitext(os.path.basename(path))[0]))
        t0 = p.get("started", 0) - 2
        for f in (path, stem + ".mtl", stem + "_textur.jpg",
                  stem + "_legende.png"):
            try:
                if os.path.isfile(f) and os.path.getmtime(f) >= t0:
                    os.remove(f)
            except OSError:
                pass

    def _export_done(self, task, ok):
        self.task = None
        self._export_running(False)
        tmp = task.p.get("map_texture")
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass
        bar = self.iface.messageBar()
        if ok:
            p, sm = task.p, task.summary
            unit = p["unit"]
            f = core.unit_factor(p["scale_n"], unit)
            files = ", ".join(os.path.basename(x) for x in task.files)
            what = CASE_NAME[p["case"]]
            if p["result"] == RESULT_LINES:
                ex = sm["extent"]
                dims = _dims([ex[0], ex[1]] + ([ex[2]] if sm["closed"]
                                               else []), unit)
                if sm["closed"]:
                    count = "%d Schichten, Schichthöhe %s m" % (
                        sm["levels"] + 1, fmt_list(sm["interval"]))
                else:
                    count = "%d Höhenlinien, Abstand %s m" % (
                        sm["levels"], fmt_list(sm["interval"]))
                msg = "%s gespeichert: %s · %s · %s" % (
                    what, files, dims, count)
            else:
                z = sm["extent"][2]
                dims = _dims([p["length"] * f, p["width"] * f, z], unit)
                msg = "%s gespeichert: %s · %s" % (what, files, dims)
            if abs(p["exaggeration"] - 1.0) > 1e-9:
                msg += " · Höhen %s-fach überhöht" % _f(p["exaggeration"], 1)
            if task.texture_error:
                bar.pushWarning(TITLE, msg + " · Ohne Textur, weil sie "
                                "nicht erstellt werden konnte: "
                                + task.texture_error)
            else:
                bar.pushSuccess(TITLE, msg)
        elif task.error:
            self._show_export_error(task)
        else:
            self._remove_partial(task.p)
            bar.pushInfo(TITLE, "Export abgebrochen.")

    def _show_export_error(self, task):
        """Ein verständlicher Satz je Fehlerart. Technische Einzelheiten
        stehen hinter dem Details-Knopf zum Kopieren."""
        if task.error_kind == "service":
            text = ("Die Daten konnten nicht vom Server des Landes Tirol "
                    "geladen werden.")
            info = ("Bitte die Internetverbindung prüfen und es in einigen "
                    "Minuten erneut versuchen.")
        elif task.error_kind == "data":
            text = task.error
            info = ""
        else:
            text = "Beim Berechnen ist ein Fehler aufgetreten."
            info = ("Bitte über den Details-Knopf die Einzelheiten kopieren "
                    "und als Fehlermeldung schicken: " + ISSUES_URL)
        box = QMessageBox(QMessageBox.Icon.Warning, "Export fehlgeschlagen",
                          text, QMessageBox.StandardButton.Ok, self)
        if info:
            box.setInformativeText(info)
        if task.error_kind != "data":
            box.setDetailedText("%s\n\n%s" % (task.error, task.details))
        box.exec()

    def closeEvent(self, e):  # noqa: N802
        self._stop_tool()
        self._save_settings()
        super().closeEvent(e)

    def cleanup(self):
        self._flush_autosave()
        self._key_filter(False)
        app = QApplication.instance()
        if app is not None and self._export_keys_on:
            app.removeEventFilter(self._export_keys)
            self._export_keys_on = False
        self._save_settings()
        self.preview_timer.stop()
        for t in (self.preview_task, self.task):
            if t is not None:
                try:
                    t.cancel()
                except RuntimeError:
                    pass
        try:
            self.canvas.mapToolSet.disconnect(self._tool_changed)
            self.canvas.destinationCrsChanged.disconnect(self._redraw_all)
            proj = QgsProject.instance()
            proj.layersRemoved.disconnect(self._sync_basemap_buttons)
            proj.readProject.disconnect(self._load_cuts)
            proj.cleared.disconnect(self._load_cuts)
            proj.layerTreeRoot().visibilityChanged.disconnect(
                self._sync_basemap_buttons)
        except (TypeError, RuntimeError) as e:
            # nicht (mehr) verbunden: beim Entladen ohne Folgen
            QgsMessageLog.logMessage("Trennen beim Entladen: %s" % e, TITLE,
                                     Qgis.MessageLevel.Info)
        if self.canvas.mapTool() == self.tool:
            self.canvas.unsetMapTool(self.tool)
        self._drop_item(self.band)
        for item in self._others.values():
            self._drop_item(item)
        self._others = {}
