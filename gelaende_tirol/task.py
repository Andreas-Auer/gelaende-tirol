# -*- coding: utf-8 -*-
"""Hintergrund-Tasks: Export (3D-Modell oder Schichtenmodell) und
Höhenvorschau."""
import datetime
import os
import traceback

import numpy as np
from qgis.core import QgsTask, QgsFeedback

from . import core, isolines, textures, wcs


def plain_name(text):
    """Dateiname nur aus ASCII-Buchstaben, Ziffern, _ und -."""
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"),
                 ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss")):
        text = text.replace(a, b)
    out = "".join(ch if (ch.isascii() and (ch.isalnum() or ch in "_-"))
                  else "_" for ch in text)
    return out.strip("_") or "gelaende"


class DataError(RuntimeError):
    """Problem mit dem Ausschnitt selbst, verständlich für Anwender."""


RESULT_3D = "3d"
RESULT_LINES = "lines"
USE_CAD = "cad"
USE_MODEL = "model"


def _sample(p, res, feedback, progress=None, is_canceled=None):
    corners = core.rect_corners(p["cx"], p["cy"], p["length"], p["width"],
                                p["angle"])
    bbox = core.fetch_bbox(corners, res)
    raster = wcs.fetch_raster(p["zone"], p["model"], res, bbox,
                              feedback=feedback, progress=progress,
                              is_canceled=is_canceled)
    if raster is None:
        return None
    return core.sample_heights(raster, bbox, res, p["cx"], p["cy"],
                               p["length"], p["width"], p["angle"])


def scale_text(n):
    return "1:1 (Originalgröße)" if n == 1 else "1:%d" % n


class ExportTask(QgsTask):
    def __init__(self, params, on_done):
        super().__init__("Geländemodell Tirol: Export", QgsTask.Flag.CanCancel)
        self.p = params
        self.on_done = on_done
        self.error = None
        self.error_kind = None          # "service", "data" oder "internal"
        self.details = ""
        self.summary = None
        self.files = []
        self.texture_error = None
        self.feedback = QgsFeedback()

    def cancel(self):
        self.feedback.cancel()
        super().cancel()

    def _header(self):
        p = self.p
        z = core.ZONES[p["zone"]]
        lines = [
            "Geländemodell Tirol",
            "Datenquelle: Land Tirol - data.tirol.gv.at (CC BY 4.0)",
            "Modell: %s, Auflösung %g m" % (p["model"].upper(), p["res"]),
        ] + ([
            "Höhen %s-fach überhöht, nicht maßstäblich"
            % ("%g" % round(p["exaggeration"], 1)).replace(".", ","),
        ] if abs(p.get("exaggeration", 1.0) - 1.0) > 1e-9 else []) + ([
            "Textur Kartenansicht aus QGIS, Layer: %s"
            % ", ".join(p.get("map_layers") or []),
        ] if p.get("texture") == "map" else []) + ([
            "Hintergrundkarten: Datenquelle: basemap.at (CC BY 4.0)",
        ] if p.get("map_basemap") and p.get("texture") == "map" else []) + [
            "Ausschnitt: Mittelpunkt EPSG:%d %.2f / %.2f, %g x %g m, Drehung %g°"
            % (z["epsg"], p["cx"], p["cy"], p["length"], p["width"],
               p["angle"]),
            "Maßstab: %s, Einheit %s" % (scale_text(p["scale_n"]), p["unit"]),
            "Lage: %s" % ("Originallage (GK-Koordinaten, Meereshöhe)"
                          if p["placement"] == core.PLACE_GK else
                          "Ursprung 0/0/0, achsparallel"),
            "Modellart: %s" % ("Volumenkörper mit Sockel" if p["solid"]
                               else "Fläche (ohne Volumen)"),
            "Verwendung: %s" % ("CAD" if p["use"] == USE_CAD
                                else "Modellbau"),
            "Erstellt: %s" % datetime.date.today().isoformat(),
        ]
        return lines

    def run(self):
        p = self.p
        try:
            res = _sample(p, p["res"], self.feedback,
                          progress=lambda f: self.setProgress(60.0 * f),
                          is_canceled=self.isCanceled)
            if res is None or self.isCanceled():
                return False
            U, V, X, Y, H = res
            missing = int(np.isnan(H).sum())
            if missing:
                raise DataError(
                    "%d von %d Punkten haben keine Höhendaten. Der Ausschnitt "
                    "liegt (teilweise) außerhalb der Daten. Prüfe die Lage "
                    "und den Meridianstreifen." % (missing, H.size))
            self.setProgress(62)
            zmin, zmax = float(np.nanmin(H)), float(np.nanmax(H))
            if p["result"] == RESULT_LINES:
                self._export_lines(U, V, H)
            else:
                self._export_3d(U, V, X, Y, H)
            if self.summary is None or self.isCanceled():
                return False
            self.summary["zmin"], self.summary["zmax"] = zmin, zmax
            return True
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.details = traceback.format_exc()
            self.error_kind = ("service" if isinstance(e, wcs.ServiceError)
                               else "data" if isinstance(e, DataError)
                               else "internal")
            return False

    def _export_3d(self, U, V, X, Y, H):
        p = self.p
        solid = p["solid"] and p["format"] != "xyz"
        b = core.base_real(p["base"], p["scale_n"])
        PX, PY, PZ, zb = core.model_coords(
            U, V, X, Y, H, p["length"], p["width"], p["scale_n"], p["unit"],
            p["placement"], p["exaggeration"], solid, b)
        dec = core.decimals_for(p["scale_n"], p["unit"])
        prog = lambda f: self.setProgress(75 + 25 * f)  # noqa: E731

        if p["format"] == "xyz":
            core.write_xyz(p["path"], PX, PY, PZ, dec)
            self.files = [p["path"]]
            pts = np.column_stack([PX.ravel(), PY.ravel(), PZ.ravel()])
            ext = pts.max(axis=0) - pts.min(axis=0)
            self.summary = {"extent": ext.tolist(), "count": pts.shape[0]}
            return

        verts, faces = core.build_mesh(PX, PY, PZ, solid, zb)
        self.setProgress(70)
        if p["format"] == "obj":
            uv = mtl = ntop = None
            mode = p.get("texture") or textures.NONE
            img = None
            if mode != textures.NONE:
                corners = core.rect_corners(p["cx"], p["cy"], p["length"],
                                            p["width"], p["angle"])
                tb, nx, ny, px = textures.request(corners, mode, p["res"])
                try:
                    img = self._texture_image(mode, U, V, H, tb, nx, ny, px)
                except Exception as e:  # noqa: BLE001
                    if self.isCanceled():
                        raise
                    img = None
                    self.texture_error = str(e).splitlines()[0]
            if img is not None:
                # Material- und Bilddatei ohne Leerzeichen und Umlaute: Rhino
                # und andere Programme finden sonst das Bild nicht
                folder, name = os.path.split(p["path"])
                stem = os.path.join(folder, plain_name(
                    os.path.splitext(name)[0]))
                tex = stem + "_textur.jpg"
                mtl_path = stem + ".mtl"
                with open(tex, "wb") as fh:
                    fh.write(textures.encode_jpeg(img))
                core.write_mtl(mtl_path, os.path.basename(tex))
                uv = core.texture_uv(X, Y, tb)
                mtl = os.path.basename(mtl_path)
                ntop = 2 * (H.shape[0] - 1) * (H.shape[1] - 1)
                self.files = [p["path"], mtl_path, tex]
                if mode == textures.SLOPE:
                    leg = stem + "_legende.png"
                    textures.write_slope_legend(leg)
                    self.files.append(leg)
            self.setProgress(75)
            core.write_obj(p["path"], verts, faces, decimals=dec,
                           header=self._header(), progress=prog, uv=uv,
                           n_top_faces=ntop, mtl=mtl)
            if not self.files:
                self.files = [p["path"]]
        elif p["format"] == "3mf":
            core.write_3mf(p["path"], verts, faces, unit=p["unit"],
                           decimals=dec, header=self._header(),
                           progress=prog)
            self.files = [p["path"]]
        else:
            core.write_stl(p["path"], verts, faces, progress=prog)
            self.files = [p["path"]]
        ext = verts.max(axis=0) - verts.min(axis=0)
        self.summary = {"extent": ext.tolist(), "triangles": len(faces)}

    def _texture_image(self, mode, U, V, H, tb, nx, ny, px):
        p = self.p
        if mode == textures.MAPVIEW:
            if not p.get("map_texture"):
                raise RuntimeError(p.get("texture_note") or
                                   "Kartenansicht fehlt")
            return textures.read_image(p["map_texture"], nx, ny)
        ortho = None
        if mode in (textures.ORTHO, textures.ORTHO_SHADE):
            ortho = wcs.fetch_ortho_array(core.ZONES[p["zone"]]["epsg"], tb,
                                          nx, ny, self.feedback)
            if mode == textures.ORTHO:
                return ortho
        Z = textures.heights_on_image(U, V, H, p, tb, nx, ny)
        if mode == textures.SLOPE:
            return textures.slope_rgb(textures.slope_percent(Z, px))
        hs = textures.hillshade(Z, px)
        if mode == textures.SHADE:
            return textures.shade_rgb(hs)
        return textures.blend(ortho, hs)

    def _export_lines(self, U, V, H):
        p = self.p
        closed = p["use"] == USE_MODEL
        iv = p["interval"]
        items, base, lv = isolines.build_items(
            U, V, H, p, iv, closed, p["labels"], p["text_out"])
        self.setProgress(88)
        if self.isCanceled():
            return
        f = core.unit_factor(p["scale_n"], p["unit"])
        W, Hh = p["length"] * f, p["width"] * f
        if p["format"] == "dxf":
            isolines.write_dxf(p["path"], items, p["text_out"])
        elif p["format"] == "svg":
            isolines.write_svg(p["path"], items, W, Hh, p["text_out"], closed)
        else:
            if closed:
                pages = [([(None, it["curves"], it["labels"])],
                          "%s · %d m" % (it["name"], round(it["level"])))
                         for it in items]
            else:
                groups = {}
                for it in items:
                    groups.setdefault(it["layer"], ([], []))[0].extend(
                        (c[0], c[1], it["color"]) for c in it["curves"])
                    if it["labels"]:
                        groups.setdefault(it["label_layer"], ([], []))[1] \
                            .extend(it["labels"])
                pages = [([(n, c, lb) for n, (c, lb) in groups.items()], "")]
            isolines.write_pdf(p["path"], pages, W, Hh, p["text_out"])
        self.setProgress(100)
        self.files = [p["path"]]
        stack = (len(lv) + 1) * iv * p["exaggeration"] * f
        self.summary = {"extent": [W, Hh, stack], "levels": len(lv),
                        "interval": iv, "closed": closed}

    def finished(self, result):
        self.on_done(self, result)


class PreviewTask(QgsTask):
    """Holt ein grobes Raster und bestimmt min./max. Höhe im Rechteck."""

    def __init__(self, params, generation, on_done):
        super().__init__("Geländemodell Tirol: Höhenvorschau",
                         QgsTask.Flag.CanCancel | QgsTask.Flag.Silent)
        self.p = params
        self.generation = generation
        self.on_done = on_done
        self.zmin = self.zmax = None
        self.grid = None
        self.grid_res = None
        self.error = None
        self.feedback = QgsFeedback()

    def cancel(self):
        self.feedback.cancel()
        super().cancel()

    def run(self):
        try:
            res = core.preview_resolution(self.p["length"], self.p["width"])
            out = _sample(self.p, res, self.feedback,
                          is_canceled=self.isCanceled)
            if out is None or self.isCanceled():
                return False
            H = out[4]
            if np.isnan(H).all():
                self.error = "keine Höhendaten"
                return False
            self.zmin = float(np.nanmin(H))
            self.zmax = float(np.nanmax(H))
            self.grid = H
            self.grid_res = res
            if np.isnan(H).any():
                self.error = "teilweise außerhalb der Daten"
            return True
        except Exception as e:  # noqa: BLE001
            self.error = str(e).splitlines()[0]
            return False

    def finished(self, result):
        self.on_done(self, result)
