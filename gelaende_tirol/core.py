# -*- coding: utf-8 -*-
"""
Kernlogik ohne QGIS-Abhängigkeit (nur numpy).

Koordinaten: Gauß-Krüger des gewählten Meridianstreifens (EPSG:31254 für M28,
EPSG:31255 für M31), Einheit Meter.

Drehwinkel: Grad, gegen den Uhrzeigersinn, 0° = Länge in Ost-West-Richtung
(entlang der GK-X-Achse).
"""
import math
import numpy as np

WCS_URL = ("https://gis.tirol.gv.at/arcgis/services/Service_Public/"
           "terrain/MapServer/WCSServer")

# Coverage-IDs laut GetCapabilities des Dienstes "terrain"
# fine = 50 cm, coarse = 5 m (nur M28)
ZONES = {
    "M28": {"epsg": 31254, "label": "M28 – Nordtirol West (EPSG:31254)",
            "fine": {"dgm": "7", "dom": "8"},
            "coarse": {"dgm": "1", "dom": "2"}},
    "M31": {"epsg": 31255, "label": "M31 – Osttirol / Ost (EPSG:31255)",
            "fine": {"dgm": "9", "dom": "10"},
            "coarse": None},
}
MODELS = {"dgm": "DGM (Gelände)",
          "dom": "DOM (mit Bewuchs und Gebäuden)"}
MODEL_TIPS = {"dgm": "Digitales Geländemodell: Erdoberfläche ohne Bewuchs "
                     "und Gebäude",
              "dom": "Digitales Oberflächenmodell: inkl. Bewuchs und "
                     "Gebäuden"}

RESOLUTIONS = [0.5, 1.0, 2.0, 5.0, 10.0]
MAX_CHUNK_PX = 2000          # max. Kantenlänge einer WCS-Anfrage in Pixel
MARGIN_PX = 2                # Rand um das Rechteck für die Interpolation

PLACE_GK = "gk"          # Originallage (GK-Koordinaten, Meereshöhe)
PLACE_CORNER = "corner"  # Ursprung 0/0/0, achsparallel, Unterkante z = 0

SCALES = [1, 200, 500, 1000, 2000, 2500, 5000, 10000, 25000, 50000]
DEFAULT_SCALE = 1
UNITS = {"m": 1.0, "cm": 100.0, "mm": 1000.0}

# Orthofoto (Land Tirol, WMS)
ORTHO_URL = ("https://gis.tirol.gv.at/arcgis/services/Service_Public/"
             "orthofoto/MapServer/WMSServer")
ORTHO_LAYER = "Image_Aktuell_RGB"
ORTHO_PX = 0.2          # Ziel-Bodenauflösung in m
ORTHO_MAX_PX = 6000     # Grenze des Dienstes


def coverage_for(zone, model, res):
    """Wählt die Coverage: ab 5 m das 5-m-Modell (falls vorhanden), sonst 50 cm."""
    z = ZONES[zone]
    if res >= 5.0 and z["coarse"]:
        return z["coarse"][model]
    return z["fine"][model]


def preview_resolution(length, width):
    """Grobe Rasterweite für die Höhenvorschau (ca. 250 Werte entlang der
    längeren Seite, mindestens 5 m, auf 5 m gerundet)."""
    r = max(length, width) / 250.0
    return max(5.0, math.ceil(r / 5.0) * 5.0)


def rect_corners(cx, cy, length, width, angle_deg):
    """Eckpunkte des gedrehten Rechtecks (gegen den Uhrzeigersinn)."""
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    hl, hw = length / 2.0, width / 2.0
    local = [(-hl, -hw), (hl, -hw), (hl, hw), (-hl, hw)]
    return [(cx + u * ca - v * sa, cy + u * sa + v * ca) for u, v in local]


def fetch_bbox(corners, res, margin_px=MARGIN_PX):
    """Achsparallele Download-Box um das gedrehte Rechteck, auf das Raster gerundet."""
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    m = margin_px * res
    x0 = math.floor((min(xs) - m) / res) * res
    y0 = math.floor((min(ys) - m) / res) * res
    x1 = math.ceil((max(xs) + m) / res) * res
    y1 = math.ceil((max(ys) + m) / res) * res
    return x0, y0, x1, y1


def plan_chunks(bbox, res, max_px=MAX_CHUNK_PX):
    """Teilt die Download-Box in Kacheln. Rückgabe: nrows, ncols, Liste von
    (r0, r1, c0, c1, (xmin, ymin, xmax, ymax)). Zeile 0 = Norden."""
    x0, y0, x1, y1 = bbox
    ncols = int(round((x1 - x0) / res))
    nrows = int(round((y1 - y0) / res))
    chunks = []
    for r0 in range(0, nrows, max_px):
        r1 = min(nrows, r0 + max_px)
        for c0 in range(0, ncols, max_px):
            c1 = min(ncols, c0 + max_px)
            chunks.append((r0, r1, c0, c1,
                           (x0 + c0 * res, y1 - r1 * res,
                            x0 + c1 * res, y1 - r0 * res)))
    return nrows, ncols, chunks


def grid_counts(length, width, res):
    """Anzahl Stützpunkte entlang Länge und Breite (Kanten exakt getroffen)."""
    nu = max(2, int(math.ceil(length / res - 1e-9)) + 1)
    nv = max(2, int(math.ceil(width / res - 1e-9)) + 1)
    return nu, nv


def estimate(length, width, res, solid, long_coords=False):
    """Schätzt Punkte, Dreiecke und Dateigrößen (STL exakt, OBJ ungefähr).
    long_coords: OBJ-Koordinaten mit vielen Stellen (GK in Metern)."""
    nu, nv = grid_counts(length, width, res)
    tris = 2 * (nu - 1) * (nv - 1)
    loop = 2 * (nu - 1) + 2 * (nv - 1)
    verts = nu * nv
    if solid:
        tris += 2 * loop + loop
        verts += loop + 1
    vline = 40 if long_coords else 30
    flen = len(str(verts)) + 1
    return {
        "nodes": nu * nv,
        "vertices": verts,
        "triangles": tris,
        "stl_bytes": 84 + 50 * tris,
        "obj_bytes": verts * vline + tris * (3 * flen + 3),
    }


def unit_factor(scale_n, unit):
    """Faktor von echten Metern zu Dateieinheiten."""
    return UNITS[unit] / float(scale_n)


def decimals_for(scale_n, unit):
    """Nachkommastellen, sodass 1 mm in der Natur erhalten bleibt."""
    p = 0.001 * unit_factor(scale_n, unit)
    return int(max(0, min(8, math.ceil(-math.log10(p) - 1e-9))))


def base_real(base_value, scale_n):
    """Sockelhöhe in echten Metern. Eingabe bei 1:1 in m, sonst in Modell-mm."""
    return base_value if scale_n == 1 else base_value / 1000.0 * scale_n


def output_dims(length, width, scale_n, unit, relief=None, exaggeration=1.0,
                solid=False, base=0.0):
    """Abmessungen X, Y, Z in Dateieinheiten (base in echten Metern)."""
    f = unit_factor(scale_n, unit)
    z = None
    if relief is not None:
        z = (relief * exaggeration + (base if solid else 0.0)) * f
    return length * f, width * f, z


def layer_interval(thickness, scale_n, exaggeration=1.0):
    """Höhenabstand der Schichten in echten Metern. thickness bei 1:1 in m,
    sonst Materialstärke in Modell-mm."""
    t_real = thickness if scale_n == 1 else thickness / 1000.0 * scale_n
    return t_real / exaggeration


def download_pixels(corners, res):
    bbox = fetch_bbox(corners, res)
    nrows, ncols, chunks = plan_chunks(bbox, res)
    return nrows * ncols, len(chunks)


def clean_nodata(arr, nodata=None):
    """Setzt NoData- und Füllwerte auf NaN. In Tirol liegt kein Gelände unter 0 m,
    Werte <= 0 stammen von Flächen außerhalb der Daten."""
    a = np.asarray(arr, dtype=np.float64).copy()
    bad = ~np.isfinite(a) | (a <= 0.0) | (a < -1e30)
    if nodata is not None:
        bad |= (a == nodata)
    a[bad] = np.nan
    return a


def bilinear(raster, x0, ytop, res, X, Y):
    """Bilineare Interpolation auf Pixelmittelpunkte. raster[0,0] ist die
    linke obere Zelle, Mittelpunkt bei (x0 + res/2, ytop - res/2)."""
    nrows, ncols = raster.shape
    fj = (X - x0) / res - 0.5
    fi = (ytop - Y) / res - 0.5
    j0 = np.clip(np.floor(fj).astype(np.int64), 0, ncols - 2)
    i0 = np.clip(np.floor(fi).astype(np.int64), 0, nrows - 2)
    tx = np.clip(fj - j0, 0.0, 1.0)
    ty = np.clip(fi - i0, 0.0, 1.0)
    z00 = raster[i0, j0]
    z01 = raster[i0, j0 + 1]
    z10 = raster[i0 + 1, j0]
    z11 = raster[i0 + 1, j0 + 1]
    return ((1 - tx) * (1 - ty) * z00 + tx * (1 - ty) * z01 +
            (1 - tx) * ty * z10 + tx * ty * z11)


def sample_heights(raster, bbox, res, cx, cy, length, width, angle_deg):
    """Tastet das gedrehte Rechteck auf einem eigenen Gitter ab.
    Rückgabe: U, V (lokal, Meter), X, Y (GK), H (Höhe), Form (nv, nu)."""
    nu, nv = grid_counts(length, width, res)
    u = np.linspace(-length / 2.0, length / 2.0, nu)
    v = np.linspace(-width / 2.0, width / 2.0, nv)
    U, V = np.meshgrid(u, v)
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    X = cx + U * ca - V * sa
    Y = cy + U * sa + V * ca
    x0, _, _, y1 = bbox
    H = bilinear(raster, x0, y1, res, X, Y)
    return U, V, X, Y, H


def _boundary_loop(nu, nv):
    """Randpunkte des Gitters gegen den Uhrzeigersinn (von oben gesehen)."""
    def idx(r, c):
        return r * nu + c
    loop = [idx(0, c) for c in range(nu)]
    loop += [idx(r, nu - 1) for r in range(1, nv)]
    loop += [idx(nv - 1, c) for c in range(nu - 2, -1, -1)]
    loop += [idx(r, 0) for r in range(nv - 2, 0, -1)]
    return np.array(loop, dtype=np.int64)


def build_mesh(PX, PY, PZ, solid, z_base=None):
    """Erzeugt Dreiecksnetz aus einem Gitter (nv, nu). Optional geschlossener
    Körper mit senkrechter Wand und ebenem Boden auf z_base.
    Rückgabe: Vertices (n,3) float64, Faces (m,3) int64, Normalen nach außen."""
    nv, nu = PZ.shape
    verts = np.column_stack([PX.ravel(), PY.ravel(), PZ.ravel()])

    r, c = np.meshgrid(np.arange(nv - 1), np.arange(nu - 1), indexing="ij")
    a = (r * nu + c).ravel()
    b = a + 1
    cc = a + nu + 1
    d = a + nu
    faces = [np.column_stack([a, b, cc]), np.column_stack([a, cc, d])]

    if solid:
        loop = _boundary_loop(nu, nv)
        L = len(loop)
        nt = len(verts)
        bottom = verts[loop].copy()
        bottom[:, 2] = z_base
        center = np.array([[PX.mean(), PY.mean(), z_base]])
        verts = np.vstack([verts, bottom, center])
        k = np.arange(L)
        k1 = (k + 1) % L
        t_k, t_k1 = loop[k], loop[k1]
        b_k, b_k1 = nt + k, nt + k1
        ci = nt + L
        faces.append(np.column_stack([t_k, b_k, b_k1]))
        faces.append(np.column_stack([t_k, b_k1, t_k1]))
        faces.append(np.column_stack([np.full(L, ci), b_k1, b_k]))

    return verts, np.vstack(faces).astype(np.int64)


def model_coords(U, V, X, Y, H, length, width, scale_n, unit, placement,
                 exaggeration=1.0, solid=True, base=5.0):
    """Koordinaten in Dateieinheiten.
    Originallage: X/Y in GK, Z = Meereshöhe (überhöht ab tiefstem Punkt).
    Ursprung 0/0/0: achsparallel, Ecke auf 0/0, Unterkante auf z = 0.
    base: Sockelhöhe in echten Metern. Rückgabe PX, PY, PZ, z_base."""
    f = unit_factor(scale_n, unit)
    zmin = float(np.nanmin(H))
    Hs = zmin + (H - zmin) * exaggeration
    if placement == PLACE_GK:
        return X * f, Y * f, Hs * f, (zmin - base) * f
    if placement != PLACE_CORNER:
        raise ValueError("Unbekannte Lage: %s" % placement)
    px = (U + length / 2.0) * f
    py = (V + width / 2.0) * f
    lift = base if solid else 0.0
    return px, py, (Hs - zmin + lift) * f, 0.0


def write_stl(path, verts, faces, name="Gelaende Tirol", progress=None,
              block=1_000_000):
    """Schreibt binäres STL blockweise (speicherschonend)."""
    dtype = np.dtype([("n", "<f4", (3,)), ("v", "<f4", (3, 3)), ("a", "<u2")])
    n = len(faces)
    header = (name.encode("ascii", "replace") + b" " * 80)[:80]
    with open(path, "wb") as f:
        f.write(header)
        f.write(np.uint32(n).tobytes())
        for s in range(0, n, block):
            fb = faces[s:s + block]
            tri = verts[fb]
            nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            ln = np.linalg.norm(nrm, axis=1)
            ln[ln == 0] = 1.0
            nrm /= ln[:, None]
            rec = np.zeros(len(fb), dtype=dtype)
            rec["n"] = nrm
            rec["v"] = tri
            rec.tofile(f)
            if progress:
                progress(min(1.0, (s + len(fb)) / max(n, 1)))


def write_obj(path, verts, faces, decimals=3, header=None, progress=None,
              block=500_000, uv=None, n_top_faces=None, mtl=None):
    """Schreibt Wavefront-OBJ (Text, volle Genauigkeit) blockweise.
    uv: Texturkoordinaten für die ersten len(uv) Vertices (Geländeoberfläche),
    n_top_faces: Anzahl der Oberflächen-Dreiecke (stehen am Anfang),
    mtl: Dateiname der Materialdatei. Ohne uv entsteht ein OBJ ohne Material."""
    fmt_v = "v %%.%df %%.%df %%.%df" % (decimals, decimals, decimals)
    nv, nf = len(verts), len(faces)
    total = max(nv + nf + (len(uv) if uv is not None else 0), 1)
    done = [0]

    def tick(n):
        done[0] += n
        if progress:
            progress(done[0] / total)

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for line in (header or []):
            f.write("# %s\n" % line)
        if uv is not None and mtl:
            f.write("mtllib %s\n" % mtl)
        f.write("o Gelaende\n")
        for s in range(0, nv, block):
            np.savetxt(f, verts[s:s + block], fmt=fmt_v)
            tick(min(block, nv - s))
        if uv is None:
            for s in range(0, nf, block):
                np.savetxt(f, faces[s:s + block] + 1, fmt="f %d %d %d")
                tick(min(block, nf - s))
            return
        for s in range(0, len(uv), block):
            np.savetxt(f, uv[s:s + block], fmt="vt %.6f %.6f")
            tick(min(block, len(uv) - s))
        top = faces[:n_top_faces] + 1
        f.write("usemtl gelaende\n")
        for s in range(0, len(top), block):
            t = top[s:s + block]
            np.savetxt(f, np.repeat(t, 2, axis=1), fmt="f %d/%d %d/%d %d/%d")
            tick(len(t))
        rest = faces[n_top_faces:] + 1
        if len(rest):
            f.write("usemtl sockel\n")
            for s in range(0, len(rest), block):
                np.savetxt(f, rest[s:s + block], fmt="f %d %d %d")
                tick(min(block, len(rest) - s))


def write_mtl(path, texture_name):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Geländemodell Tirol\n")
        f.write("newmtl gelaende\nKa 1 1 1\nKd 1 1 1\nKs 0 0 0\nillum 1\n"
                "map_Kd %s\n\n" % texture_name)
        f.write("newmtl sockel\nKa 0.6 0.6 0.6\nKd 0.6 0.6 0.6\nKs 0 0 0\n"
                "illum 1\n")


def write_xyz(path, PX, PY, PZ, decimals=3):
    """Punktliste der Geländeoberfläche, Leerzeichen getrennt."""
    pts = np.column_stack([PX.ravel(), PY.ravel(), PZ.ravel()])
    fmt = "%%.%df %%.%df %%.%df" % (decimals, decimals, decimals)
    with open(path, "w", encoding="ascii", newline="\n") as f:
        np.savetxt(f, pts, fmt=fmt)


def ortho_request(corners):
    """Bildausschnitt und Pixelzahl für das Orthofoto (quadratische Pixel)."""
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]
    x0, y0 = min(xs), min(ys)
    w, h = max(xs) - x0, max(ys) - y0
    px = max(ORTHO_PX, max(w, h) / ORTHO_MAX_PX)
    nx = max(1, int(math.ceil(w / px)))
    ny = max(1, int(math.ceil(h / px)))
    return (x0, y0, x0 + nx * px, y0 + ny * px), nx, ny, px


def texture_uv(X, Y, bbox):
    x0, y0, x1, y1 = bbox
    return np.column_stack([((X - x0) / (x1 - x0)).ravel(),
                            ((Y - y0) / (y1 - y0)).ravel()])
