# -*- coding: utf-8 -*-
"""Download einzelner Rasterkacheln vom WCS des Landes Tirol."""
import uuid

import numpy as np
from osgeo import gdal

from qgis.core import QgsBlockingNetworkRequest
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

from . import core


class ServiceError(RuntimeError):
    """Der Server des Landes Tirol lieferte nichts Brauchbares (Netz, Dienst)."""


def coverage_url(coverage, epsg, bbox, width, height):
    x0, y0, x1, y1 = bbox
    return ("%s?service=WCS&version=1.0.0&request=GetCoverage&coverage=%s"
            "&crs=EPSG:%d&bbox=%.3f,%.3f,%.3f,%.3f&width=%d&height=%d"
            "&format=GeoTIFF" % (core.WCS_URL, coverage, epsg,
                                 x0, y0, x1, y1, width, height))


def fetch_chunk(coverage, epsg, bbox, width, height, feedback=None):
    """Lädt eine Kachel und gibt sie als float64-Array (NaN = keine Daten) zurück."""
    url = coverage_url(coverage, epsg, bbox, width, height)
    req = QgsBlockingNetworkRequest()
    err = req.get(QNetworkRequest(QUrl(url)), True, feedback)
    if err != QgsBlockingNetworkRequest.ErrorCode.NoError:
        raise ServiceError("Download fehlgeschlagen: %s" % req.errorMessage())
    content = req.reply().content().data()
    if not (content[:4] in (b"II*\x00", b"MM\x00*")):
        txt = content[:600].decode("utf-8", "replace")
        raise ServiceError("Der Server hat kein GeoTIFF geliefert:\n%s" % txt)

    path = "/vsimem/gelaende_tirol_%s.tif" % uuid.uuid4().hex
    gdal.FileFromMemBuffer(path, content)
    try:
        ds = gdal.Open(path)
        if ds is None:
            raise ServiceError("GeoTIFF konnte nicht gelesen werden.")
        if ds.RasterXSize != width or ds.RasterYSize != height:
            raise ServiceError("Unerwartete Kachelgröße %dx%d statt %dx%d."
                               % (ds.RasterXSize, ds.RasterYSize, width, height))
        gt = ds.GetGeoTransform()
        res_x = (bbox[2] - bbox[0]) / width
        if abs(gt[0] - bbox[0]) > res_x * 0.01 or abs(gt[3] - bbox[3]) > res_x * 0.01:
            raise ServiceError("Georeferenz der Kachel passt nicht zur Anfrage.")
        band = ds.GetRasterBand(1)
        arr = band.ReadAsArray()
        nodata = band.GetNoDataValue()
        ds = None
    finally:
        gdal.Unlink(path)
    return core.clean_nodata(arr, nodata)


def fetch_raster(zone, model, res, bbox, feedback=None, progress=None,
                 is_canceled=None):
    """Lädt die ganze Box kachelweise und setzt sie lückenlos zusammen."""
    z = core.ZONES[zone]
    coverage = core.coverage_for(zone, model, res)
    nrows, ncols, chunks = core.plan_chunks(bbox, res)
    raster = np.full((nrows, ncols), np.nan, dtype=np.float64)
    for i, (r0, r1, c0, c1, cb) in enumerate(chunks):
        if is_canceled and is_canceled():
            return None
        raster[r0:r1, c0:c1] = fetch_chunk(coverage, z["epsg"], cb,
                                           c1 - c0, r1 - r0, feedback)
        if progress:
            progress((i + 1) / len(chunks))
    return raster


ORTHO_TILE = 2000   # Kachelgröße in Pixeln, sicher unter üblichen Servergrenzen


def _fetch_ortho_tile(epsg, bbox, width, height, feedback=None):
    """Eine Orthofoto-Kachel als uint8-Array (3, h, w)."""
    x0, y0, x1, y1 = bbox
    url = ("%s?service=WMS&version=1.1.1&request=GetMap&layers=%s&styles="
           "&srs=EPSG:%d&bbox=%.3f,%.3f,%.3f,%.3f&width=%d&height=%d"
           "&format=image/jpeg" % (core.ORTHO_URL, core.ORTHO_LAYER, epsg,
                                   x0, y0, x1, y1, width, height))
    req = QgsBlockingNetworkRequest()
    err = req.get(QNetworkRequest(QUrl(url)), True, feedback)
    reply = req.reply()
    status = reply.attribute(
        QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    if err != QgsBlockingNetworkRequest.ErrorCode.NoError:
        raise ServiceError("Orthofoto-Download fehlgeschlagen (HTTP %s): %s"
                           % (status, req.errorMessage()))
    content = reply.content().data()
    if content[:3] != b"\xff\xd8\xff":
        txt = content[:300].decode("utf-8", "replace").strip()
        raise ServiceError(
            "Der Orthofoto-Dienst hat kein Bild geliefert (HTTP %s, %d Byte)%s"
            % (status, len(content), (":\n" + txt) if txt else "."))
    path = "/vsimem/ortho_%s.jpg" % uuid.uuid4().hex
    gdal.FileFromMemBuffer(path, content)
    try:
        ds = gdal.Open(path)
        if ds is None or ds.RasterXSize != width or ds.RasterYSize != height:
            raise ServiceError("Orthofoto-Kachel hat eine unerwartete Größe.")
        arr = ds.ReadAsArray()
        ds = None
    finally:
        gdal.Unlink(path)
    if arr.ndim == 2:
        arr = np.stack([arr] * 3)
    return arr[:3].astype(np.uint8)


def fetch_ortho_array(epsg, bbox, width, height, feedback=None):
    """Orthofoto als (3, h, w) uint8 für die Box in GK-Koordinaten. Große
    Bilder werden in Kacheln geladen und zusammengesetzt."""
    x0, y0, x1, y1 = bbox
    px = (x1 - x0) / width
    img = np.zeros((3, height, width), dtype=np.uint8)
    for r0 in range(0, height, ORTHO_TILE):
        h = min(ORTHO_TILE, height - r0)
        for c0 in range(0, width, ORTHO_TILE):
            if feedback is not None and feedback.isCanceled():
                raise RuntimeError("abgebrochen")
            w = min(ORTHO_TILE, width - c0)
            tb = (x0 + c0 * px, y1 - (r0 + h) * px,
                  x0 + (c0 + w) * px, y1 - r0 * px)
            img[:, r0:r0 + h, c0:c0 + w] = _fetch_ortho_tile(
                epsg, tb, w, h, feedback)
    return img


def fetch_ortho(epsg, bbox, width, height, feedback=None):
    """Orthofoto als JPEG (Bytes)."""
    from .textures import encode_jpeg
    return encode_jpeg(fetch_ortho_array(epsg, bbox, width, height,
                                         feedback))
