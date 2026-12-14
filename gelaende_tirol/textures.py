# -*- coding: utf-8 -*-
"""Texturen für den OBJ-Export: Orthofoto, Schummerung, Hangneigung,
Kartenansicht. Alle Bilder liegen achsparallel in Landeskoordinaten über der
Hülle des Ausschnitts (wie das Orthofoto), damit core.texture_uv für alle
gleich funktioniert."""
import math
import uuid

import numpy as np
from osgeo import gdal

from . import core

NONE = "none"
ORTHO = "ortho"
SHADE = "shade"
ORTHO_SHADE = "ortho_shade"
SLOPE = "slope"
MAPVIEW = "map"

NAMES = {NONE: "Keine", ORTHO: "Orthofoto", SHADE: "Schummerung",
         ORTHO_SHADE: "Orthofoto mit Schummerung", SLOPE: "Hangneigung",
         MAPVIEW: "Kartenansicht aus QGIS"}
SHORT = {NONE: "", ORTHO: "Orthofoto", SHADE: "Schummerung",
         ORTHO_SHADE: "Orthofoto mit Schummerung", SLOPE: "Hangneigung",
         MAPVIEW: "Kartenansicht"}

CALC_MAX_PX = 4000          # berechnete Texturen: höchstens so viele Pixel
AZIMUTH = 315.0             # Licht aus Nordwesten
ALTITUDE = 45.0

# Hangneigung in Prozent: (bis, Farbe, Beschriftung)
SLOPE_CLASSES = [
    (5, (26, 152, 80), "unter 5 %"),
    (15, (145, 207, 96), "5 bis 15 %"),
    (25, (217, 239, 139), "15 bis 25 %"),
    (35, (254, 224, 139), "25 bis 35 %"),
    (50, (252, 141, 89), "35 bis 50 %"),
    (1e9, (215, 48, 39), "über 50 %"),
]


def request(corners, mode, res):
    """Bildausschnitt (bbox), Pixelzahl und Pixelgröße der Textur."""
    if mode in (ORTHO, ORTHO_SHADE, MAPVIEW):
        return core.ortho_request(corners)
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    x0, y0 = min(xs), min(ys)
    w, h = max(xs) - x0, max(ys) - y0
    px = max(res / 2.0, max(w, h) / CALC_MAX_PX)
    nx = max(1, int(math.ceil(w / px)))
    ny = max(1, int(math.ceil(h / px)))
    return (x0, y0, x0 + nx * px, y0 + ny * px), nx, ny, px


def heights_on_image(U, V, H, p, bbox, nx, ny):
    """Höhen des gedrehten Exportgitters auf das achsparallele Bildraster
    umrechnen (bilinear, am Rand geklemmt). Zeile 0 = oben (Norden)."""
    x0, y0, x1, y1 = bbox
    px = (x1 - x0) / nx
    a = math.radians(p["angle"])
    ca, sa = math.cos(a), math.sin(a)
    u0, du = U[0, 0], U[0, 1] - U[0, 0]
    v0, dv = V[0, 0], V[1, 0] - V[0, 0]
    nv, nu = H.shape
    xs = x0 + (np.arange(nx) + 0.5) * px - p["cx"]
    out = np.empty((ny, nx), dtype=np.float32)
    for r in range(ny):
        y = y1 - (r + 0.5) * px - p["cy"]
        u = xs * ca + y * sa
        v = -xs * sa + y * ca
        fu = np.clip((u - u0) / du, 0, nu - 1.0001)
        fv = np.clip((v - v0) / dv, 0, nv - 1.0001)
        j = fu.astype(int)
        i = fv.astype(int)
        tx, ty = fu - j, fv - i
        out[r] = ((1 - tx) * (1 - ty) * H[i, j] + tx * (1 - ty) * H[i, j + 1]
                  + (1 - tx) * ty * H[i + 1, j] + tx * ty * H[i + 1, j + 1])
    return out


def _gradients(Z, px):
    gy, gx = np.gradient(Z.astype(np.float64), px)
    return gx, -gy          # Zeilen laufen nach Süden, y zeigt nach Norden


def hillshade(Z, px):
    """Schummerung 0..1 (Licht aus Nordwesten, 45° hoch)."""
    gx, gy = _gradients(Z, px)
    az, alt = math.radians(AZIMUTH), math.radians(ALTITUDE)
    lx, ly, lz = (math.sin(az) * math.cos(alt), math.cos(az) * math.cos(alt),
                  math.sin(alt))
    norm = np.sqrt(gx * gx + gy * gy + 1.0)
    hs = (-gx * lx - gy * ly + lz) / norm
    return np.clip(hs, 0.0, 1.0).astype(np.float32)


def slope_percent(Z, px):
    gx, gy = _gradients(Z, px)
    return (np.hypot(gx, gy) * 100.0).astype(np.float32)


def shade_rgb(hs):
    """Grauwerte wie eine übliche Schummerung: eben etwa 190, Schatten
    dunkel, besonnte Hänge hell."""
    g = np.clip(30 + 225 * hs, 0, 255).astype(np.uint8)
    return np.stack([g, g, g])


def slope_rgb(sl):
    out = np.zeros((3,) + sl.shape, dtype=np.uint8)
    lo = -1.0
    for hi, col, _ in SLOPE_CLASSES:
        m = (sl > lo) & (sl <= hi)
        for k in range(3):
            out[k][m] = col[k]
        lo = hi
    return out


def blend(ortho, hs):
    """Orthofoto mit Schummerung überlagern (multiplizieren)."""
    f = np.clip(0.35 + 0.9 * hs, 0.0, 1.25)     # eben etwa 1,0
    return np.clip(ortho.astype(np.float32) * f, 0, 255).astype(np.uint8)


def encode_jpeg(rgb, quality=88):
    """(3, h, w) uint8 als JPEG-Bytes."""
    _, h, w = rgb.shape
    mem = gdal.GetDriverByName("MEM").Create("", w, h, 3, gdal.GDT_Byte)
    for i in range(3):
        mem.GetRasterBand(i + 1).WriteArray(rgb[i])
    path = "/vsimem/tex_%s.jpg" % uuid.uuid4().hex
    gdal.GetDriverByName("JPEG").CreateCopy(path, mem,
                                            options=["QUALITY=%d" % quality])
    mem = None
    try:
        f = gdal.VSIFOpenL(path, "rb")
        gdal.VSIFSeekL(f, 0, 2)
        size = gdal.VSIFTellL(f)
        gdal.VSIFSeekL(f, 0, 0)
        data = gdal.VSIFReadL(1, size, f)
        gdal.VSIFCloseL(f)
    finally:
        gdal.Unlink(path)
    return bytes(data)


def read_image(path, nx, ny):
    """Bilddatei (z. B. gerenderte Kartenansicht) als (3, ny, nx) uint8."""
    ds = gdal.Open(path)
    if ds is None:
        raise RuntimeError("Die Kartenansicht konnte nicht gelesen werden.")
    arr = ds.ReadAsArray()
    ds = None
    if arr.ndim == 2:
        arr = np.stack([arr] * 3)
    arr = arr[:3]
    if arr.shape[1:] != (ny, nx):
        raise RuntimeError("Die Kartenansicht hat eine unerwartete Größe.")
    return arr.astype(np.uint8)


def write_slope_legend(path):
    """Kleines Legendenbild (PNG) zur Hangneigung."""
    from qgis.PyQt.QtCore import QRect, Qt
    from qgis.PyQt.QtGui import QColor, QFont, QImage, QPainter
    w, row = 260, 28
    h = 44 + row * len(SLOPE_CLASSES) + 10
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(255, 255, 255))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    f = QFont("Helvetica")
    f.setPixelSize(16)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(0, 0, 0))
    p.drawText(QRect(12, 8, w - 24, 28), Qt.AlignmentFlag.AlignLeft |
               Qt.AlignmentFlag.AlignVCenter, "Hangneigung")
    f.setBold(False)
    f.setPixelSize(14)
    p.setFont(f)
    y = 44
    for _hi, col, label in SLOPE_CLASSES:
        p.fillRect(QRect(12, y + 4, 34, row - 8), QColor(*col))
        p.setPen(QColor(120, 120, 120))
        p.drawRect(QRect(12, y + 4, 34, row - 8))
        p.setPen(QColor(0, 0, 0))
        p.drawText(QRect(56, y, w - 64, row), Qt.AlignmentFlag.AlignLeft |
                   Qt.AlignmentFlag.AlignVCenter, label)
        y += row
    p.end()
    img.save(path, "PNG")
