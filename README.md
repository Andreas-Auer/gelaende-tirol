# Geländemodell Tirol

QGIS plugin that exports airborne laser scanning elevation data of the Austrian state of Tyrol (Land Tirol) for a freely rotated extent: as 3D terrain model for CAD, for 3D printing, as contour plan or as layered model for laser cutting.

QGIS-Plugin, das Laserscan-Höhendaten des Landes Tirol für einen frei gedrehten Ausschnitt exportiert: als 3D-Geländemodell für CAD, für den 3D-Druck, als Höhenlinienplan oder als Schichtenmodell zum Laserschneiden.

![Panel](gelaende_tirol/docs/panel_export.png)

## Installation

In QGIS: **Plugins › Manage and Install Plugins**, search for **Geländemodell Tirol**, then **Install Plugin**.

Manual installation: download the ZIP from [Releases](https://github.com/Andreas-Auer/gelaende-tirol/releases), then **Plugins › Manage and Install Plugins › Install from ZIP**.

## Features

| | 3D model | Contours |
|---|---|---|
| CAD | 3D terrain model: surface or closed solid, OBJ, STL, XYZ | contour plan: open lines, DXF (3D), SVG, PDF |
| Model making | 3D print: closed solid with base, 3MF, STL, OBJ | layered model for laser cutting: base plate and layers, SVG, PDF, DXF |

- Digital terrain model (DTM) and digital surface model (DSM), up to 0.5 m resolution
- Vertical exaggeration (factor 1.0 to 3.0) for flat terrain or small scales
- Textures for OBJ: orthophoto, hillshade, orthophoto with hillshade, slope (with legend), current QGIS map view
- Extents drawn on the map with a rotating rectangle tool, all shown at once and saved in the QGIS project
- DXF layers with layer colours, all objects „By Layer“

## Restrictions

- Works only within the state of Tyrol (Austria)
- Needs internet access to the public services of the Land Tirol and basemap.at
- The user interface is in German
- QGIS 3.34 to 4.x on Windows, macOS and Linux, no additional Python packages

## Documentation

A detailed German guide is in [gelaende_tirol/README.md](gelaende_tirol/README.md).

## Data sources

- Elevation data and orthophoto: „Datenquelle: Land Tirol - data.tirol.gv.at“, licence CC BY 4.0
- Background maps: „Datenquelle: basemap.at“, licence CC BY 4.0

## Issues

Please report problems and ideas under [Issues](https://github.com/Andreas-Auer/gelaende-tirol/issues).

## Licence

© 2026 Andreas Auer, Innsbruck · [www.andreasauer.at](https://www.andreasauer.at) · GNU General Public License version 3 or later with additional terms under section 7 (author attribution must be retained, modified versions must be marked as modified, the name and logo are not licensed), see [LICENSE](LICENSE). Versions up to 1.1 were released under GPL version 2 or later.
