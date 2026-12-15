# -*- coding: utf-8 -*-
"""Höhenlinien und Schichtenmodell.

- offene Höhenlinien (Höhenlinienplan) oder geschlossene Schichten mit
  Grundplatte (Schichtenmodell zum Laserschneiden)
- Höhen auf runden Werten ab 0 m (Vielfache des Abstands)
- optionale Beschriftung entlang der Linien
- Ausgabe als DXF (Layer je Höhe), SVG (Ebene je Höhe) oder PDF
  (Höhenlinienplan: eine Seite, Schichtenmodell: eine Seite je Schicht)
"""
import math

import numpy as np
from osgeo import gdal, ogr

from . import core

CUT = (1.0, 0.0, 0.0)       # Schnittlinien rot
ENGRAVE = (0.0, 0.0, 1.0)   # Gravur/Beschriftung blau
NOTE = (0.0, 0.6, 0.0)      # Seitenbezeichnung grün
FRAME = (0.0, 0.0, 0.0)     # Rahmen schwarz
DIGIT_W = 0.556             # Breite einer Ziffer in Helvetica (× Schrifthöhe)

# Glättung: (Sigma der Weichzeichnung in Rasterzellen, Vereinfachung in
# Rasterzellen, kleinste Fläche am Modell in mm)
SMOOTH = {0: (0.0, 0.0, 0.0),      # Aus
          1: (0.75, 0.35, 1.0),    # Leicht
          2: (1.5, 0.7, 2.0),      # Mittel
          3: (2.5, 1.2, 3.0)}      # Stark


# ----------------------------------------------------------------------
# Höhen
# ----------------------------------------------------------------------
def levels(zmin, zmax, interval):
    """Basis (unter dem tiefsten Punkt) und Höhen als Vielfache des Abstands."""
    base = math.floor(zmin / interval + 1e-9) * interval
    lv = []
    k = 1
    while base + k * interval < zmax - 1e-9:
        lv.append(round(base + k * interval, 6))
        k += 1
    return base, lv


def count(zmin, zmax, interval):
    return len(levels(zmin, zmax, interval)[1])


# ----------------------------------------------------------------------
# Geometrie aus dem abgetasteten Gitter (lokale Koordinaten u/v)
# ----------------------------------------------------------------------
def blur(H, sigma):
    """Gauß-Weichzeichnung des Höhenrasters (getrennt nach Achsen, Rand
    gespiegelt). Glättet Messrauschen, ohne dass sich Linien kreuzen."""
    if sigma <= 0:
        return H
    r = int(math.ceil(3 * sigma))
    x = np.arange(-r, r + 1, dtype=float)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()
    out = np.pad(H, ((r, r), (r, r)), mode="reflect")
    out = np.apply_along_axis(lambda a: np.convolve(a, k, mode="valid"), 1,
                              out)
    out = np.apply_along_axis(lambda a: np.convolve(a, k, mode="valid"), 0,
                              out)
    return out


def _drop_small(geom, min_area):
    """Entfernt Flächen und Löcher unter min_area (Kleinstteile beim Laserschneiden)."""
    if geom is None or min_area <= 0:
        return geom
    out = ogr.Geometry(ogr.wkbMultiPolygon)
    polys = []
    t = ogr.GT_Flatten(geom.GetGeometryType())
    if t == ogr.wkbPolygon:
        polys = [geom]
    elif t in (ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
        polys = [geom.GetGeometryRef(i) for i in range(geom.GetGeometryCount())
                 if ogr.GT_Flatten(geom.GetGeometryRef(i).GetGeometryType())
                 == ogr.wkbPolygon]
    for poly in polys:
        if poly.GetArea() < min_area:
            continue
        np_ = ogr.Geometry(ogr.wkbPolygon)
        np_.AddGeometry(poly.GetGeometryRef(0))
        for i in range(1, poly.GetGeometryCount()):
            ring = poly.GetGeometryRef(i)
            hole = ogr.Geometry(ogr.wkbPolygon)
            hole.AddGeometry(ring)
            if hole.GetArea() >= min_area:
                np_.AddGeometry(ring)
        out.AddGeometry(np_)
    return out


def _on_frame(x, y, hl, hw, eps):
    return abs(abs(x) - hl) < eps or abs(abs(y) - hw) < eps


def _simplify_ring(pts, hl, hw, tol, eps):
    """Vereinfacht nur die Geländeabschnitte eines Rings. Punkte auf dem
    Rahmen (Kanten, Ecken, Anschlusspunkte) bleiben unverändert."""
    n = len(pts) - 1                      # letzter Punkt = erster Punkt
    on = [_on_frame(x, y, hl, hw, eps) for x, y in pts[:n]]
    if not any(on):
        line = ogr.Geometry(ogr.wkbLineString)
        for x, y in pts:
            line.AddPoint_2D(x, y)
        s = line.Simplify(tol)
        out = [s.GetPoint_2D(i) for i in range(s.GetPointCount())]
        return out if len(out) >= 4 else pts
    start = on.index(True)
    order = [(start + i) % n for i in range(n)] + [start]
    out = [pts[start]]
    chain = [pts[start]]
    for k in order[1:]:
        chain.append(pts[k])
        if on[k]:
            if len(chain) > 2:
                line = ogr.Geometry(ogr.wkbLineString)
                for x, y in chain:
                    line.AddPoint_2D(x, y)
                s = line.Simplify(tol)    # Endpunkte bleiben erhalten
                out += [s.GetPoint_2D(i) for i in range(1, s.GetPointCount())]
            else:
                out.append(chain[-1])
            chain = [pts[k]]
    return out


def _polygons(geom):
    if geom is None or geom.IsEmpty():
        return []
    t = ogr.GT_Flatten(geom.GetGeometryType())
    if t == ogr.wkbPolygon:
        return [geom]
    if t in (ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
        out = []
        for i in range(geom.GetGeometryCount()):
            out += _polygons(geom.GetGeometryRef(i))
        return out
    return []


def _simplify_inside(geom, length, width, tol):
    """Glättet nur die Geländelinie. Der umlaufende Rahmen mit seinen Ecken
    bleibt exakt rechteckig."""
    hl, hw = length / 2.0, width / 2.0
    eps = max(1e-6, 1e-7 * max(length, width))
    out = ogr.Geometry(ogr.wkbMultiPolygon)
    for poly in _polygons(geom):
        np_ = ogr.Geometry(ogr.wkbPolygon)
        for i in range(poly.GetGeometryCount()):
            r = poly.GetGeometryRef(i)
            pts = [r.GetPoint_2D(j) for j in range(r.GetPointCount())]
            ring = ogr.Geometry(ogr.wkbLinearRing)
            for x, y in _simplify_ring(pts, hl, hw, tol, eps):
                ring.AddPoint_2D(x, y)
            ring.CloseRings()
            np_.AddGeometry(ring)
        out.AddGeometry(np_)
    if not out.IsValid():
        out = out.MakeValid()
    return out.Intersection(_rect(length, width))


def _raster(U, V, H):
    nv, nu = H.shape
    u, v = U[0], V[:, 0]
    du, dv = u[1] - u[0], v[1] - v[0]
    ds = gdal.GetDriverByName("MEM").Create("", nu, nv, 1, gdal.GDT_Float64)
    ds.SetGeoTransform((u[0] - du / 2, du, 0, v[-1] + dv / 2, 0, -dv))
    ds.GetRasterBand(1).WriteArray(H[::-1])
    return ds


def _rect(length, width):
    hl, hw = length / 2.0, width / 2.0
    return ogr.CreateGeometryFromWkt(
        "POLYGON((%r %r,%r %r,%r %r,%r %r,%r %r))" % (
            -hl, -hw, hl, -hw, hl, hw, -hl, hw, -hl, -hw))


def _parts(geom, want):
    """Linien- bzw. Ringkoordinaten einer Geometrie als Arrays (n, 2)."""
    out = []
    if geom is None or geom.IsEmpty():
        return out
    t = ogr.GT_Flatten(geom.GetGeometryType())
    if t == ogr.wkbLineString and want == "line":
        out.append(np.array(geom.GetPoints())[:, :2])
    elif t == ogr.wkbPolygon and want == "ring":
        for i in range(geom.GetGeometryCount()):
            out.append(np.array(geom.GetGeometryRef(i).GetPoints())[:, :2])
    elif t in (ogr.wkbMultiLineString, ogr.wkbMultiPolygon,
               ogr.wkbGeometryCollection):
        for i in range(geom.GetGeometryCount()):
            out.extend(_parts(geom.GetGeometryRef(i), want))
    return out


def open_lines(U, V, H, length, width, lv, tol=0.0):
    """Offene Höhenlinien je Höhe, auf das Rechteck zugeschnitten."""
    result = {z: [] for z in lv}
    if not lv:
        return result
    ds = _raster(U, V, H)
    rect = _rect(length, width)
    mem = ogr.GetDriverByName("Memory").CreateDataSource("m")
    lyr = mem.CreateLayer("l", geom_type=ogr.wkbLineString)
    lyr.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
    lyr.CreateField(ogr.FieldDefn("z", ogr.OFTReal))
    gdal.ContourGenerateEx(ds.GetRasterBand(1), lyr, options=[
        "FIXED_LEVELS=" + ",".join(repr(z) for z in lv), "ID_FIELD=0",
        "ELEV_FIELD=1"])
    keys = np.array(lv)
    for feat in lyr:
        z = keys[np.argmin(np.abs(keys - feat["z"]))]
        g = feat.GetGeometryRef()
        if tol > 0:
            g = g.SimplifyPreserveTopology(tol)
        g = g.Intersection(rect)
        result[float(z)].extend(p for p in _parts(g, "line") if len(p) > 1)
    return result


def closed_layers(U, V, H, length, width, lv, tol=0.0, min_area=0.0):
    """Geschlossene Schichtflächen (alles oberhalb der Höhe) je Höhe."""
    result = {}
    if not lv:
        return result
    ds = _raster(U, V, H)
    rect = _rect(length, width)
    top = max(float(np.nanmax(H)), max(lv)) + 1.0     # immer über z
    mem = ogr.GetDriverByName("Memory").CreateDataSource("m")
    for z in lv:
        lyr = mem.CreateLayer("c", geom_type=ogr.wkbMultiPolygon)
        lyr.CreateField(ogr.FieldDefn("id", ogr.OFTInteger))
        lyr.CreateField(ogr.FieldDefn("lo", ogr.OFTReal))
        lyr.CreateField(ogr.FieldDefn("hi", ogr.OFTReal))
        # Flächen brauchen zwei Grenzen (ab GDAL 3.10 Pflicht): die Höhe
        # der Schicht und einen Wert über dem höchsten Punkt
        gdal.ContourGenerateEx(ds.GetRasterBand(1), lyr, options=[
            "FIXED_LEVELS=%r,%r" % (z, top), "POLYGONIZE=YES", "ID_FIELD=0",
            "ELEV_FIELD_MIN=1", "ELEV_FIELD_MAX=2"])
        geom = None
        for feat in lyr:
            if feat["lo"] >= z - 1e-9:
                g = feat.GetGeometryRef().Intersection(rect)
                geom = g if geom is None else geom.Union(g)
        if geom is not None and tol > 0:
            geom = _simplify_inside(geom, length, width, tol)
        geom = _drop_small(geom, min_area)
        rings = _parts(geom, "ring")
        if rings:
            result[z] = rings
        geom = None
        mem.DeleteLayer(0)
    return result


def rect_ring(length, width):
    hl, hw = length / 2.0, width / 2.0
    return np.array([[-hl, -hw], [hl, -hw], [hl, hw], [-hl, hw], [-hl, -hw]])


# ----------------------------------------------------------------------
# Lage, Maßstab, Einheit
# ----------------------------------------------------------------------
def to_output(arr, p):
    """Lokale u/v-Koordinaten in Ausgabekoordinaten."""
    f = core.unit_factor(p["scale_n"], p["unit"])
    u, v = arr[:, 0], arr[:, 1]
    if p["placement"] == core.PLACE_GK:
        a = math.radians(p["angle"])
        x = p["cx"] + u * math.cos(a) - v * math.sin(a)
        y = p["cy"] + u * math.sin(a) + v * math.cos(a)
    else:
        x = u + p["length"] / 2.0
        y = v + p["width"] / 2.0
    return np.column_stack([x * f, y * f])


def level_z(z, base, zmin, p):
    f = core.unit_factor(p["scale_n"], p["unit"])
    e = p["exaggeration"]
    if p["placement"] == core.PLACE_GK:
        return (zmin + (z - zmin) * e) * f
    return (z - base) * e * f


# ----------------------------------------------------------------------
# Beschriftung
# ----------------------------------------------------------------------
def place_labels(line, text, h, spacing):
    """Positionen (x, y, Winkel°) entlang einer Linie in Ausgabekoordinaten.
    Text steht mittig auf der Linie, immer lesbar (nicht kopfüber)."""
    d = np.hypot(*np.diff(line, axis=0).T)
    total = float(d.sum())
    tw = DIGIT_W * h * len(text)
    if total < 3 * tw:
        return []
    cum = np.concatenate([[0.0], np.cumsum(d)])

    def at(s):
        x = np.interp(s, cum, line[:, 0])
        y = np.interp(s, cum, line[:, 1])
        return x, y

    out = []
    n = max(1, int(total // spacing))
    step = total / n
    for k in range(n):
        s = step * (k + 0.5)
        x0, y0 = at(max(0.0, s - tw / 2))
        x1, y1 = at(min(total, s + tw / 2))
        ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
        if ang > 90:
            ang -= 180
        elif ang <= -90:
            ang += 180
        x, y = at(s)
        out.append((x, y, ang))
    return out


def label_text(z):
    return "%d" % round(z)


def _shift_uphill(labels, U, V, H, p, dist):
    """Verschiebt Beschriftungen um dist (Ausgabeeinheiten) senkrecht zur
    Linie auf die höhere Seite, damit die Gravur auf der Platte liegt und
    nicht auf der Schnittkante. Nur für Lage „Ursprung“."""
    f = core.unit_factor(p["scale_n"], p["unit"])
    u0, du = U[0, 0], U[0, 1] - U[0, 0]
    v0, dv = V[0, 0], V[1, 0] - V[0, 0]
    nv, nu = H.shape

    def h_at(x, y):
        u = x / f - p["length"] / 2.0
        v = y / f - p["width"] / 2.0
        fj = min(max((u - u0) / du, 0), nu - 1.001)
        fi = min(max((v - v0) / dv, 0), nv - 1.001)
        j, i = int(fj), int(fi)
        tx, ty = fj - j, fi - i
        return ((1 - tx) * (1 - ty) * H[i, j] + tx * (1 - ty) * H[i, j + 1] +
                (1 - tx) * ty * H[i + 1, j] + tx * ty * H[i + 1, j + 1])

    out = []
    for x, y, ang, txt in labels:
        r = math.radians(ang)
        nx, ny = -math.sin(r), math.cos(r)
        ahead = h_at(x + nx * dist, y + ny * dist)
        if ahead < h_at(x - nx * dist, y - ny * dist):
            nx, ny = -nx, -ny
        out.append((x + nx * dist, y + ny * dist, ang, txt))
    return out


# ----------------------------------------------------------------------
# Zusammenstellen
# ----------------------------------------------------------------------
def build_items(U, V, H, p, interval, closed, labels, text_h):
    """Erzeugt die Ausgabeelemente je Höhe.
    Rückgabe: Liste von dicts mit name, level, z, curves [(arr, closed)],
    labels [(x, y, ang, text)], label_layer."""
    sigma, tol_px, min_mm = SMOOTH.get(int(p.get("smooth", 0)), SMOOTH[0])
    cell = abs(U[0, 1] - U[0, 0])
    tol = tol_px * cell
    # Zuerst glätten, dann die Höhen festlegen: Die Glättung senkt Spitzen
    # ab, Schichten über dem geglätteten Höchstpunkt wären leer
    if sigma > 0:
        H = blur(H, sigma)
    zmin, zmax = float(np.nanmin(H)), float(np.nanmax(H))
    base, lv = levels(zmin, zmax, interval)
    lines = open_lines(U, V, H, p["length"], p["width"], lv, tol)
    spacing = 40.0 * text_h
    items = []
    digits = max(2, len(str(len(lv))))
    if closed:
        min_real = (min_mm / 1000.0 * p["scale_n"]) ** 2 if min_mm else 0.0
        rings = closed_layers(U, V, H, p["length"], p["width"], lv, tol,
                              min_real)
        items.append({"name": "Grundplatte",
                      "layer": "Grundplatte",
                      "color": CUT,
                      "level": base,
                      "z": level_z(base, base, zmin, p),
                      "curves": [(to_output(rect_ring(p["length"],
                                                      p["width"]), p), True)],
                      "labels": [], "label_layer": "Gravur"})
    for k, z in enumerate(lv, start=1):
        if closed and z not in rings:
            continue
        txt = label_text(z)
        out_lines = [to_output(a, p) for a in lines.get(z, [])]
        lab = []
        if labels:
            for ln in out_lines:
                lab += [(x, y, a, txt) for x, y, a in
                        place_labels(ln, txt, text_h, spacing)]
            if closed and p["placement"] == core.PLACE_CORNER:
                lab = _shift_uphill(lab, U, V, H, p, 0.9 * text_h)
        if closed:
            name = "Schicht_%0*d_%dm" % (digits, k, round(z))
            layer = "Schichten"
            curves = [(to_output(r, p), True) for r in rings[z]]
            lab_layer = "Gravur"
        else:
            name = "Hoehe_%dm" % round(z)
            layer = "Hoehenlinien"
            curves = [(ln, False) for ln in out_lines]
            lab_layer = "Beschriftung"
        items.append({"name": name, "layer": layer, "color": CUT,
                      "level": z,
                      "z": level_z(z, base, zmin, p), "curves": curves,
                      "labels": lab, "label_layer": lab_layer})
    if not closed:
        items.insert(0, {"name": "Rahmen", "layer": "Rahmen", "color": FRAME,
                         "level": base,
                         "z": level_z(base, base, zmin, p),
                         "curves": [(to_output(rect_ring(p["length"],
                                                         p["width"]), p),
                                     True)],
                         "labels": [], "label_layer": None})
    return items, base, lv


# ----------------------------------------------------------------------
# Writer
# ----------------------------------------------------------------------
# AutoCAD-Farbindex der Layer. Objekte selbst haben keine eigene Farbe
# (By Layer), damit sie sich in Rhino oder AutoCAD über den Layer steuern.
ACI = {CUT: 1, ENGRAVE: 5, FRAME: 7, NOTE: 3}


def write_dxf(path, items, text_h):
    """DXF (R12, ASCII) mit Layertabelle. Farben nur an den Layern, alle
    Linien und Texte „By Layer“. Linien als 3D-Polylinien auf ihrer Höhe."""
    layers = {}
    for it in items:
        layers.setdefault(it["layer"], ACI.get(tuple(it["color"]), 7))
        if it["labels"] and it["label_layer"]:
            layers.setdefault(it["label_layer"], ACI[ENGRAVE])
    out = []
    w = out.append

    def tags(*pairs):
        for code, value in pairs:
            w("%d\n%s\n" % (code, value))

    tags((0, "SECTION"), (2, "HEADER"))
    tags((9, "$ACADVER"), (1, "AC1009"))
    tags((0, "ENDSEC"))
    tags((0, "SECTION"), (2, "TABLES"))
    tags((0, "TABLE"), (2, "LTYPE"), (70, 1))
    tags((0, "LTYPE"), (2, "CONTINUOUS"), (70, 0), (3, "Solid line"))
    tags((72, 65), (73, 0), (40, "0.0"))
    tags((0, "ENDTAB"))
    tags((0, "TABLE"), (2, "LAYER"), (70, len(layers) + 1))
    for name, aci in [("0", 7)] + list(layers.items()):
        tags((0, "LAYER"), (2, name), (70, 0), (62, aci))
        tags((6, "CONTINUOUS"))
    tags((0, "ENDTAB"))
    tags((0, "ENDSEC"))
    tags((0, "SECTION"), (2, "ENTITIES"))
    for it in items:
        z = float(it["z"])
        for arr, closed in it["curves"]:
            pts = [(float(x), float(y)) for x, y in arr]
            if closed and len(pts) > 1 and pts[0] == pts[-1]:
                pts = pts[:-1]
            if len(pts) < 2:
                continue
            tags((0, "POLYLINE"), (8, it["layer"]), (66, 1))
            tags((10, "0.0"), (20, "0.0"), (30, "0.0"))
            tags((70, 9 if closed else 8))  # 8 = 3D, 1 = geschlossen
            for x, y in pts:
                tags((0, "VERTEX"), (8, it["layer"]))
                tags((10, "%.6f" % x), (20, "%.6f" % y), (30, "%.6f" % z))
                tags((70, 32))
            tags((0, "SEQEND"), (8, it["layer"]))
        for x, y, ang, txt in it["labels"]:
            tags((0, "TEXT"), (8, it["label_layer"]))
            tags((10, "%.6f" % x), (20, "%.6f" % y), (30, "%.6f" % z))
            tags((40, "%.6f" % text_h), (1, txt), (50, "%.3f" % ang))
            tags((72, 1))  # zentriert
            tags((11, "%.6f" % x), (21, "%.6f" % y), (31, "%.6f" % z))
            tags((73, 2))  # mittig
    tags((0, "ENDSEC"))
    tags((0, "EOF"))
    with open(path, "w", encoding="ascii", errors="replace",
              newline="\r\n") as f:
        f.write("".join(out))


def _rgb(c):
    return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in c)


def write_svg(path, items, width_mm, height_mm, text_h, closed):
    """SVG in mm, Ursprung links unten (y gespiegelt). Jede Höhe bzw. Schicht
    ist eine Inkscape-Ebene."""
    W, Hh = width_mm, height_mm
    lw = 0.1

    def pts(arr):
        return " ".join("%.3f,%.3f" % (x, Hh - y) for x, y in arr)

    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" '
           'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           'width="%.3fmm" height="%.3fmm" viewBox="0 0 %.3f %.3f">'
           % (W, Hh, W, Hh),
           '<!-- Geländemodell Tirol · Datenquelle: Land Tirol - '
           'data.tirol.gv.at (CC BY 4.0) -->']

    def text_el(x, y, ang, txt):
        return ('<text x="%.3f" y="%.3f" font-family="Helvetica, Arial, '
                'sans-serif" font-size="%.3f" fill="%s" text-anchor="middle" '
                'dominant-baseline="central" transform="rotate(%.2f %.3f %.3f)"'
                '>%s</text>' % (x, Hh - y, text_h, _rgb(ENGRAVE), -ang, x,
                                Hh - y, txt))

    groups = {}     # Layername -> Liste der SVG-Elemente, in Reihenfolge
    for it in items:
        g = groups.setdefault(it["name"] if closed else it["layer"], [])
        for arr, cl in it["curves"]:
            tag = "polygon" if cl else "polyline"
            g.append('<%s points="%s" fill="none" stroke="%s" '
                     'stroke-width="%.2f"/>' % (tag, pts(arr),
                                                _rgb(it["color"]), lw))
        if it["labels"]:
            target = g if closed else groups.setdefault("Beschriftung", [])
            target += [text_el(x, y, a, t) for x, y, a, t in it["labels"]]
    if "Beschriftung" in groups:
        groups["Beschriftung"] = groups.pop("Beschriftung")   # nach oben
    for name, els in groups.items():
        out.append('<g inkscape:groupmode="layer" inkscape:label="%s" '
                   'id="%s">' % (name, name))
        out += els
        out.append('</g>')
    out.append('</svg>')
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))


def _pdf_text(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path, pages, width_mm, height_mm, text_h):
    """Minimaler Vektor-PDF-Schreiber. Seitengröße = Modellgröße in mm.
    pages: Liste von (groups, caption). groups: Liste von (ebene, curves,
    labels); ebene = Name einer PDF-Ebene oder None (ohne Ebene).
    curves: (arr, closed[, farbe])."""
    k = 72.0 / 25.4
    Wp, Hp = width_mm * k, height_mm * k
    objs = []

    def add(b):
        objs.append(b)
        return len(objs)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    ocg = {}            # Ebenenname -> Objektnummer
    for groups, _cap in pages:
        for name, _c, _l in groups:
            if name and name not in ocg:
                ocg[name] = add(b"<< /Type /OCG /Name (%s) >>"
                                % _pdf_text(name).encode("latin-1", "replace"))
    oc_key = {name: "oc%d" % i for i, name in enumerate(ocg, start=1)}

    page_ids = []
    content_ids = []
    for groups, caption in pages:
        ops = ["%.3f w" % (0.1 * k), "1 J 1 j"]
        for name, curves, labels in groups:
            if name:
                ops.append("/OC /%s BDC" % oc_key[name])
            for cv in curves:
                arr, cl = cv[0], cv[1]
                ops.append("%.3f %.3f %.3f RG" % (cv[2] if len(cv) > 2
                                                  else CUT))
                a = arr * k
                ops.append("%.2f %.2f m" % (a[0, 0], a[0, 1]))
                ops += ["%.2f %.2f l" % (x, y) for x, y in a[1:]]
                ops.append("h S" if cl else "S")
            if labels:
                ops.append("%.3f %.3f %.3f rg" % ENGRAVE)
                size = text_h * k
                for x, y, ang, txt in labels:
                    r = math.radians(ang)
                    c, s_ = math.cos(r), math.sin(r)
                    tw = DIGIT_W * size * len(txt)
                    ox = x * k - c * tw / 2 + s_ * size * 0.35
                    oy = y * k - s_ * tw / 2 - c * size * 0.35
                    ops.append("BT /F1 %.2f Tf %.4f %.4f %.4f %.4f %.2f %.2f "
                               "Tm (%s) Tj ET" % (size, c, s_, -s_, c, ox, oy,
                                                  _pdf_text(txt)))
            if name:
                ops.append("EMC")
        if caption:
            ops.append("%.3f %.3f %.3f rg" % NOTE)
            ops.append("BT /F1 %.2f Tf %.2f %.2f Td (%s) Tj ET"
                       % (2.0 * k, 1.5 * k, 1.5 * k, _pdf_text(caption)))
        stream = "\n".join(ops).encode("latin-1", "replace")
        cid = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream
                  + b"\nendstream")
        content_ids.append(cid)
        page_ids.append(add(b""))   # Platzhalter, wird unten gefüllt
    pages_id = add(b"")
    props = b""
    if ocg:
        props = b" /Properties << %s >>" % b" ".join(
            b"/%s %d 0 R" % (oc_key[n].encode(), i) for n, i in ocg.items())
    for pid, cid in zip(page_ids, content_ids):
        objs[pid - 1] = (b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f "
                         b"%.2f] /Resources << /Font << /F1 %d 0 R >>%s >> "
                         b"/Contents %d 0 R >>" % (pages_id, Wp, Hp, font,
                                                   props, cid))
    objs[pages_id - 1] = (b"<< /Type /Pages /Kids [%s] /Count %d >>"
                          % (b" ".join(b"%d 0 R" % i for i in page_ids),
                             len(page_ids)))
    ocprops = b""
    if ocg:
        refs = b" ".join(b"%d 0 R" % i for i in ocg.values())
        ocprops = (b" /OCProperties << /OCGs [%s] /D << /Order [%s] /ON [%s] "
                   b">> >>" % (refs, refs, refs))
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R%s >>" % (pages_id,
                                                             ocprops))
    info = add(b"<< /Producer (Gelaendemodell Tirol) /Title "
               b"(Hoehenlinien) >>")

    with open(path, "wb") as f:
        f.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(objs, start=1):
            offsets.append(f.tell())
            f.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
        xref = f.tell()
        f.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
        for o in offsets:
            f.write(b"%010d 00000 n \n" % o)
        f.write(b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\n"
                b"startxref\n%d\n%%%%EOF\n" % (len(objs) + 1, catalog, info,
                                               xref))
