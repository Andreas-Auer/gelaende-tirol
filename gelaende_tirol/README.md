# Geländemodell Tirol (Version 1.2)

QGIS plugin that exports airborne laser scanning elevation data of the Austrian state of Tyrol for a freely rotated extent: as 3D terrain model for CAD, for 3D printing, as contour plan or as layered model for laser cutting.

![Panel](docs/panel_export.png)

## English summary

- **Data:** digital terrain model (DTM) and digital surface model (DSM) of the Land Tirol (tiris), up to 0.5 m resolution, loaded from the public WCS service.
- **Outputs:**

  | | 3D model | Contours |
  |---|---|---|
  | CAD | 3D terrain model: surface or closed solid, OBJ, STL, XYZ | contour plan: open lines, DXF (3D), SVG, PDF |
  | Model making | 3D print: closed solid with base, 3MF, STL, OBJ | layered model for laser cutting: base plate and layers, SVG, PDF, DXF |

- **Textures for OBJ:** orthophoto, hillshade, orthophoto with hillshade, slope (with legend), current QGIS map view.
- **Extents** are drawn on the map with a rotating rectangle tool, all shown at once (active one blue, others grey) and saved in the QGIS project.
- **Restrictions:** works only within the state of Tyrol and needs internet access to the services of the Land Tirol and basemap.at. The user interface is in German.
- **Requirements:** QGIS 3.34 to 4.x on Windows, macOS or Linux. No additional Python packages.
- **Installation:** Plugins › Manage and Install Plugins › search for „Geländemodell Tirol“.

## Datenquellen und Lizenzen

- Höhenmodelle und Orthofoto: „Datenquelle: Land Tirol - data.tirol.gv.at“, Lizenz CC BY 4.0 (https://www.tirol.gv.at/data/nutzungsbedingungen)
- Hintergrundkarten: „Datenquelle: basemap.at“, Lizenz CC BY 4.0 (https://basemap.at)
- Die Quellenangabe steht im Plugin, in den Kopfzeilen der exportierten Dateien und bei den Hintergrundkarten in den Layer-Eigenschaften.
- Plugin: © 2026 Andreas Auer, Innsbruck · www.andreasauer.at · andreas.j.auer@outlook.com · Lizenz GNU GPL Version 3 oder später mit Zusatzbedingungen nach § 7 (Datei LICENSE): Der Name des Autors muss in allen Kopien und veränderten Fassungen erhalten bleiben (Info-Fenster, metadata.txt, LICENSE), veränderte Fassungen müssen als solche gekennzeichnet sein und dürfen nicht als Original ausgegeben werden, Name „Geländemodell Tirol“ und Logo sind nicht mitlizenziert. Versionen bis 1.1 standen unter GPL Version 2 oder später.
- Quellcode und Fehlermeldungen: https://github.com/Andreas-Auer/gelaende-tirol

## Anleitung (Deutsch)

QGIS-Plugin, das Laserscan-Höhendaten des Landes Tirol für einen frei gedrehten Ausschnitt exportiert: als 3D-Geländemodell, für den 3D-Druck, als Höhenlinienplan oder als Schichtenmodell zum Laserschneiden.

![Ausschnitte](docs/panel_ausschnitt.png)

### Bedienfeld

Das Panel hat vier Boxen, darunter fest den Knopf **Exportieren …** und das Impressum (ⓘ).

**ANSICHT:** Hintergrundkarten von basemap.at für die Anzeige in QGIS. Auf den Export wirken sie nur über die Textur „Kartenansicht“.
- **Schummerung:** plastische Geländedarstellung. Folgt dem Höhenmodell: bei DGM die Geländeschummerung, bei DOM die Oberflächenschummerung.
- **Orthofoto:** Luftbild. Schummerung und Orthofoto schließen einander aus.
- **Beschriftung:** Orts-, Gipfel- und Straßennamen, immer obenauf.
- In einem leeren QGIS-Projekt (beim Start oder nach „Neues Projekt“) schaltet das Plugin das Orthofoto ein und zoomt auf Tirol. Projekte mit Layern bleiben unverändert.

**AUSSCHNITTE:** gespeicherte Ausschnitte des QGIS-Projekts mit ihren Einstellungen. Alle sichtbaren Ausschnitte stehen gleichzeitig auf der Karte: der aktive blau mit Schraffur und Kreuz, die anderen grau, jeder mit seinem Namen links oben.
- Spalten: **Auge** (auf der Karte ein- oder ausblenden), **Name**, **Lupe** (auf den Ausschnitt zoomen, ein ausgeblendeter wird dabei eingeblendet).
- Ein Klick markiert eine Zeile. Ein Doppelklick auf den Namen aktiviert den Ausschnitt: sein Name steht dann fett, seine Einstellungen stehen unten, jede Änderung wird automatisch in ihm gespeichert.
- Umbenennen mit einem langsamen zweiten Klick auf den markierten Namen oder über den Rechtsklick. Der Rechtsklick bietet außerdem **Duplizieren** (Kopie mit Lage und Einstellungen, wird aktiv).
- Die Reihenfolge lässt sich durch Ziehen einer Zeile ändern. Abgelegt wird nur zwischen den Zeilen.
- **+** legt sofort einen Eintrag „Ausschnitt N“ an (höchste vorhandene Nummer plus 1) und schaltet das Kartenwerkzeug ein. Der Name lässt sich gleich ändern. Solange noch kein Rechteck gesetzt ist, steht der Eintrag kursiv, Auge und Lupe sind ohne Wirkung und er wird nicht gespeichert. Endet das Werkzeug ohne Rechteck (Esc, Enter, anderes Werkzeug, Reiterwechsel, Eingabe im Panel), verschwindet der Eintrag wieder. Mit dem ersten Rechteck wird er ein gespeicherter Ausschnitt. Alle Werte der Reiter 2 und 3 starten mit den Standardwerten (z. B. CAD 1 : 1, 3D-Druck 1 : 200, Überhöhung 1,0, Koordinaten CAD Landeskoordinaten, Modellbau lokal). Der zuletzt gewählte Fall (z. B. 3D-Druck) bleibt. Nur **Duplizieren** übernimmt die Werte eines bestehenden Ausschnitts.
- Jedes Rechteck auf der Karte gehört zu einem Eintrag. Ist kein Ausschnitt aktiv, wirkt der Knopf „Ausschnitt auf der Karte erstellen oder bearbeiten“ wie **+**.
- **−** löscht den markierten Ausschnitt nach Rückfrage aus der Liste und von der Karte. Ein Projektwechsel räumt die Karte ebenso.
- Die Liste zeigt genau drei Zeilen und wird mit dem QGIS-Projekt gespeichert, auch die Sichtbarkeit.

**EINSTELLUNGEN**
- **1. Ausschnitt:** „Ausschnitt auf der Karte erstellen oder bearbeiten“ (Klick: Mittelpunkt, Ziehen auf freier Fläche: neues Rechteck, mit gedrückter Shift-Taste ein Quadrat in Landeskoordinaten, Ziehen im Rechteck: verschieben, Enter: übernehmen und beenden, Esc: zurück zum Stand vor dem Einschalten). Enter und Esc wirken, solange das Werkzeug aktiv ist, unabhängig davon, wo der Fokus liegt, außer in Texteingaben, Länge x, Breite y, Drehung (positiv gegen den Uhrzeigersinn). Das Schloss koppelt Länge und Breite und ist standardmäßig offen.
- **2. Gelände:** Höhenmodell (DGM oder DOM), Auflösung 0,5 bis 10,0 m (Faustregel im Tooltip, Warnung in der Modellinformation), Überhöhung (Faktor 1,0 bis 3,0, ab dem tiefsten Punkt des Ausschnitts, der Sockel wird nicht überhöht, für alle vier Fälle), Meridianstreifen (automatisch, M28 – Tirol West oder M31 – Tirol Ost). Ist die Überhöhung größer als 1,0, steht sie in der Modellinformation, in der Meldung nach dem Export und im Dateikopf. Höhenlinien und Schichten behalten ihre echten Höhenwerte, beim Schichtenmodell wird der Schichtabstand entsprechend feiner, beim Höhenlinienplan ändern sich nur die Z-Werte im DXF 3D.
- **3. Export:** Verwenden für (CAD oder Modellbau) und Exportieren als (3D-Modell oder Höhenlinien) ergeben vier Fälle:

| | 3D-Modell | Höhenlinien |
|---|---|---|
| **CAD** | 3D-Geländemodell: Fläche oder Volumenkörper, OBJ (wahlweise mit Textur), STL oder XYZ | Höhenlinienplan: offene Linien, DXF (3D), SVG oder PDF (2D) |
| **Modellbau** | 3D-Druck: Volumenkörper mit Sockel, 3MF (Standard), STL oder OBJ (wahlweise mit Textur) | Schichtenmodell: geschlossene Schichten mit Grundplatte zum Laserschneiden, SVG, PDF oder DXF |

Die Reihenfolge ist in allen vier Fällen gleich: Zweck, dann Maßstab, Einheit und Koordinaten, dann der Inhalt (Modellart und Sockelhöhe bzw. Höhenlinienabstand oder Materialstärke, Linienglättung und Beschriftung), zuletzt Dateiformat und Textur.
- **Maßstab:** CAD 1 : 1 bis 1 : 5.000, Modellbau 1 : 50 bis 1 : 10.000, weitere über Benutzerdefiniert. Jeder Fall merkt sich seinen Maßstab, Standard ist CAD 1 : 1 und Modellbau 1 : 200. Bei SVG und PDF ist 1 : 1 nicht wählbar, dort gilt 1 : 500.
- **Höhenlinienabstand** (Plan): 0,5 bis 10,0 m. **Materialstärke** (Schichtenmodell): 0,5 bis 2,5 mm, daraus ergibt sich die Schichthöhe in der Natur (2,0 mm bei 1 : 200 ergibt 0,4 m). Alle Linien liegen auf runden Höhen ab 0 m.
- **Linienglättung:** Aus, Leicht, Mittel, Stark. Glättet das Gelände vor der Linienberechnung und entfernt überflüssige Punkte, beim Schichtenmodell auch Kleinstteile.
- **Beschriftung:** Keine oder Schrifthöhe 1,5 bis 5,0 mm (bei 1 : 1 in m).
- **Einheit** (m, cm, mm) und **Koordinaten** (Landeskoordinaten GK oder lokal mit Ursprung 0/0/0) stehen immer da. Standard ist in CAD Meter bzw. Millimeter und Landeskoordinaten, im Modellbau Millimeter und lokal. Jeder Fall merkt sich seine Wahl. Nur bei SVG und PDF sind sie fest (Millimeter, lokal) und werden als Text angezeigt. Landeskoordinaten im Modellbau ergeben einen Hinweis in der Modellinformation.
- **3MF** (nur 3D-Druck): eine gepackte Datei, die Einheit steht in der Datei, der Slicer muss sie nicht raten. Ohne Textur.
- **Textur** (nur OBJ): Keine, Orthofoto (Standard), Schummerung, Orthofoto mit Schummerung, Hangneigung (mit Legende als eigenem Bild), Kartenansicht aus QGIS (alle sichtbaren Layer im Modellmaßstab gerendert, aufgelistet in der Modellinformation). Schummerung und Hangneigung werden aus den exportierten Höhen berechnet und passen damit zu DGM bzw. DOM. Beim 3D-Druck nur für Farbdrucker sinnvoll, abhängig vom Slicer.

Alle Felder, Knöpfe und Boxen haben feste Höhen und Positionen, beim Umschalten springt nichts. Alle Zahlenfelder nehmen Komma und Punkt an. Auswahl- und Zahlenfelder reagieren auf das Mausrad nur nach Anklicken. Jedes Element hat einen Tooltip (nach 1 Sekunde).

**MODELLINFORMATION:** Warnungen in Rot, dann Export, Höhenmodell und Maßstab in Kurzform, dann Modellgröße [x, y, z], Anzahl der Schichten bzw. Höhenlinien und Dateigröße (z und Anzahl geschätzt).

### Ausgabe

| Fall | DXF | SVG | PDF |
|---|---|---|---|
| Höhenlinienplan | Layer Rahmen (schwarz), Hoehenlinien (rot, je Linie auf ihrer Höhe), Beschriftung (blau) | Ebenen Rahmen, Hoehenlinien, Beschriftung, in mm | eine Seite, Ebenen Rahmen, Hoehenlinien, Beschriftung |
| Schichtenmodell | Layer Grundplatte, Schichten (je Schicht auf ihrer Höhe), Gravur | eine Ebene je Schicht mit Gravur, in mm | eine Seite je Schicht |

Schnittlinien rot, Gravur und Beschriftung blau. Seitengröße bei SVG und PDF = Modellgröße.

Dateinamen: `<Ausschnitt>_<Fall>_<Maßstab>_<Nummer>`, z. B. `Bergisel_Schichtenmodell_1-200_01.svg`. Die Nummer zählt fortlaufend (_01 bis _99, danach dreistellig), damit nichts überschrieben wird, auch Begleitdateien wie Material und Textur zählen. Vorgeschlagen wird der zuletzt verwendete Exportordner.

Während eines Exports wird der Knopf zu **Export abbrechen**. Auch die Esc-Taste bricht ab (nicht in Texteingaben und nicht bei offenem Dialog). Angefangene Dateien werden gelöscht.

### Voraussetzungen

QGIS 3.34 bis 4.x, Internetverbindung.
