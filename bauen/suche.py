"""Baut aus einem OpenStreetMap-Auszug die Suchdatei eines Landes.

Hinein kommen Orte (Städte, Dörfer, Ortsteile), Straßen mit Namen und benannte Stellen wie
Geschäfte, Lokale, Tankstellen oder Sehenswürdigkeiten. Jede Zeile kennt ihren Namen, den Ort,
in dem sie liegt, ihre Lage und, soweit bekannt, Anschrift, Öffnungszeiten, Telefon und Webseite.

Die Datei ist eine SQLite-Datenbank mit Volltextsuche (FTS4), wie Android sie von Haus aus lesen kann.
"""

import json
import math
import os
import sqlite3
import sys

# Wie wichtig eine Art von Ort ist: Größere stehen in der Suche weiter oben und "ziehen" Straßen
# und Stellen aus einem größeren Umkreis an sich.
ORTE = {"city": (90, 3.0), "town": (80, 2.0), "village": (70, 1.0), "suburb": (60, 0.8), "hamlet": (50, 0.7),
        "quarter": (45, 0.6), "neighbourhood": (40, 0.5), "locality": (20, 0.4)}
STRASSEN = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
            "living_street", "pedestrian", "service", "road"}
STELLEN = ("amenity", "shop", "tourism", "leisure", "historic", "office", "craft", "railway", "aeroway", "healthcare")
UNNUETZ = {"bench", "waste_basket", "parking_space", "vending_machine", "recycling", "post_box", "telephone",
           "hunting_stand", "shelter", "bicycle_parking", "parking_entrance", "information", "picnic_table",
           "pitch", "playground", "garden", "swimming_pool", "track", "yes", "level_crossing", "switch",
           "buffer_stop", "signal", "crossing", "taxiway", "runway", "gate", "holding_position"}
MEHR = (("opening_hours", "hours"), ("phone", "phone"), ("contact:phone", "phone"), ("website", "website"),
        ("contact:website", "website"), ("addr:street", "street"), ("addr:housenumber", "number"),
        ("addr:postcode", "postcode"), ("addr:city", "city"))


def mitte(geometry):
    """Die Mitte einer Stelle: der Punkt selbst, die Mitte einer Linie oder der Schwerpunkt der Ecken."""
    kind = geometry.get("type")
    coords = geometry.get("coordinates")
    if kind == "Point":
        return coords[1], coords[0]
    if kind == "LineString":
        point = coords[len(coords) // 2]
        return point[1], point[0]
    if kind == "Polygon":
        ring = coords[0]
    elif kind == "MultiPolygon":
        ring = coords[0][0]
    elif kind == "MultiLineString":
        line = coords[0]
        point = line[len(line) // 2]
        return point[1], point[0]
    else:
        return None
    lat = sum(p[1] for p in ring) / len(ring)
    lon = sum(p[0] for p in ring) / len(ring)
    return lat, lon


class Orte:
    """Findet zu einer Stelle den Ort, in dem sie liegt: den nächsten, wobei größere Orte weiter reichen."""

    ZELLE = 0.1

    def __init__(self):
        self.gitter = {}

    def dazu(self, lat, lon, name, reichweite):
        self.gitter.setdefault((int(lat / self.ZELLE), int(lon / self.ZELLE)), []).append((lat, lon, name, reichweite))

    def bei(self, lat, lon):
        best = ""
        kleinste = 1e9
        breite = math.cos(math.radians(lat))
        y0 = int(lat / self.ZELLE)
        x0 = int(lon / self.ZELLE)
        for y in range(y0 - 1, y0 + 2):
            for x in range(x0 - 1, x0 + 2):
                for la, lo, name, reichweite in self.gitter.get((y, x), ()):
                    d = math.hypot((la - lat) * 111.0, (lo - lon) * 111.0 * breite)
                    if d > 12.0 * reichweite:
                        continue
                    wert = d / reichweite
                    if wert < kleinste:
                        kleinste = wert
                        best = name
        return best


def bauen(quelle, ziel):
    orte = Orte()
    zeilen = []  # (name, sub, art, lat, lon, rang, mehr)
    strassen = {}  # (name, grobe Lage) -> [Summe lat, Summe lon, Anzahl, Rang]
    stellen = []

    with open(quelle, encoding="utf-8") as datei:
        for roh in datei:
            roh = roh.strip().lstrip("\x1e")
            if not roh:
                continue
            try:
                ding = json.loads(roh)
            except ValueError:
                continue
            tags = ding.get("properties") or {}
            name = (tags.get("name") or "").strip()
            if not name or len(name) > 120:
                continue
            lage = mitte(ding.get("geometry") or {})
            if lage is None:
                continue
            lat, lon = lage
            art = tags.get("place")
            if art in ORTE:
                rang, reichweite = ORTE[art]
                if art not in ("locality",):
                    orte.dazu(lat, lon, name, reichweite)
                zeilen.append([name, tags.get("is_in") or "", "ort", lat, lon, rang, ""])
                continue
            strasse = tags.get("highway")
            if strasse in STRASSEN:
                # Eine Straße besteht aus vielen Stücken; alle Stücke in derselben Gegend zählen als eine.
                key = (name, round(lat / 0.03), round(lon / 0.045))
                eintrag = strassen.get(key)
                if eintrag is None:
                    strassen[key] = [lat, lon, 1, 30 if strasse in ("residential", "living_street", "pedestrian", "service", "unclassified", "road") else 35]
                else:
                    eintrag[0] += lat
                    eintrag[1] += lon
                    eintrag[2] += 1
                continue
            for schluessel in STELLEN:
                wert = tags.get(schluessel)
                if wert and wert not in UNNUETZ:
                    mehr = {}
                    for tag, feld in MEHR:
                        if tags.get(tag) and feld not in mehr:
                            mehr[feld] = tags[tag][:200]
                    stellen.append([name, schluessel + "=" + wert, lat, lon, mehr])
                    break

    for (name, _, _), (lat, lon, anzahl, rang) in strassen.items():
        lat /= anzahl
        lon /= anzahl
        zeilen.append([name, orte.bei(lat, lon), "strasse", lat, lon, rang, ""])
    for name, art, lat, lon, mehr in stellen:
        ort = mehr.get("city") or orte.bei(lat, lon)
        strasse = " ".join(part for part in (mehr.get("street"), mehr.get("number")) if part)
        sub = ", ".join(part for part in (strasse, ort) if part)
        zeilen.append([name, sub, art, lat, lon, 10, json.dumps(mehr, ensure_ascii=False, separators=(",", ":")) if mehr else ""])
    # Orte ohne Angabe, wozu sie gehören, bekommen den nächsten größeren Ort dazu.
    for zeile in zeilen:
        if zeile[2] == "ort" and not zeile[1]:
            nahe = orte.bei(zeile[3], zeile[4])
            zeile[1] = "" if nahe == zeile[0] else nahe

    if os.path.exists(ziel):
        os.remove(ziel)
    db = sqlite3.connect(ziel)
    db.execute("PRAGMA page_size=4096")
    db.execute("CREATE TABLE ort(id INTEGER PRIMARY KEY, name TEXT, sub TEXT, art TEXT, lat REAL, lon REAL, rang INTEGER, mehr TEXT)")
    db.execute("CREATE VIRTUAL TABLE suche USING fts4(text, tokenize=unicode61)")
    zeilen.sort(key=lambda z: (-z[5], z[0]))
    for nummer, (name, sub, art, lat, lon, rang, mehr) in enumerate(zeilen, start=1):
        db.execute("INSERT INTO ort VALUES(?,?,?,?,?,?,?,?)", (nummer, name, sub, art, round(lat, 6), round(lon, 6), rang, mehr))
        db.execute("INSERT INTO suche(rowid, text) VALUES(?,?)", (nummer, name + " " + sub))
    db.execute("CREATE INDEX ort_name ON ort(name)")
    db.execute("INSERT INTO suche(suche) VALUES('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()
    arten = {}
    for zeile in zeilen:
        grob = zeile[2] if zeile[2] in ("ort", "strasse") else "stelle"
        arten[grob] = arten.get(grob, 0) + 1
    return arten


if __name__ == "__main__":
    print(bauen(sys.argv[1], sys.argv[2]))
