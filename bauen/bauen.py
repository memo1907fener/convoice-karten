"""Baut die Datenpakete eines Landes und legt sie im Release "pakete" ab.

Aufruf: python3 bauen/bauen.py at

Schritte: Auszug von Geofabrik laden, das Straßennetz für die Routenberechnung bauen (Valhalla),
die Suchdatei bauen, beides hochladen und das Verzeichnis index.json ergänzen.
"""

import hashlib
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import suche  # noqa: E402

HIER = os.path.dirname(os.path.abspath(__file__))
ARBEIT = os.path.abspath("arbeit")
RELEASE = "pakete"
# Dieselbe Fassung des Routenprogramms wie in der App, damit die Dateien zusammenpassen.
VALHALLA = ["ghcr.io/valhalla/valhalla:3.9.2", "ghcr.io/valhalla/valhalla:latest"]


def lauf(*befehl, **mehr):
    print("+", " ".join(befehl), flush=True)
    subprocess.run(befehl, check=True, **mehr)


def pruefsumme(pfad):
    summe = hashlib.sha256()
    with open(pfad, "rb") as datei:
        for block in iter(lambda: datei.read(1 << 20), b""):
            summe.update(block)
    return summe.hexdigest()


def auszug(land):
    """Lädt die Auszüge des Landes und fügt sie, wenn es mehrere sind, zu einem zusammen."""
    teile = []
    for nummer, name in enumerate(land["auszug"]):
        ziel = os.path.join(ARBEIT, "teil%d.osm.pbf" % nummer)
        # Der Server nimmt nicht jede Verbindung sofort an: mehrmals versuchen, mit Pause dazwischen.
        lauf("curl", "-fsSL", "--retry", "10", "--retry-all-errors", "--retry-delay", "20", "--connect-timeout", "30",
             "-o", ziel, "https://download.geofabrik.de/%s-latest.osm.pbf" % name)
        teile.append(ziel)
    ganz = os.path.join(ARBEIT, "land.osm.pbf")
    if len(teile) == 1:
        os.replace(teile[0], ganz)
    else:
        lauf("osmium", "merge", "-o", ganz, *teile)
        for teil in teile:
            os.remove(teil)
    return ganz


def strassennetz(kuerzel):
    """Baut das Straßennetz für die Routenberechnung und packt es in eine Datei."""
    bild = None
    for kandidat in VALHALLA:
        if subprocess.run(["docker", "pull", "-q", kandidat]).returncode == 0:
            bild = kandidat
            break
    if bild is None:
        raise SystemExit("Das Routenprogramm ließ sich nicht laden.")
    kerne = str(os.cpu_count() or 2)
    schritte = " && ".join([
        "cd /data",
        "valhalla_build_config --mjolnir-tile-dir /data/tiles --mjolnir-tile-extract /data/route.tar "
        "--mjolnir-admin /data/admins.sqlite --mjolnir-timezone /data/tz.sqlite --mjolnir-concurrency " + kerne + " > valhalla.json",
        # Die Ländergrenzen sagen dem Routenprogramm, welche Regeln wo gelten. Fehlen sie, rechnet es trotzdem.
        "(valhalla_build_admins -c valhalla.json land.osm.pbf || echo 'ohne Laendergrenzen')",
        "valhalla_build_tiles -c valhalla.json land.osm.pbf",
        "valhalla_build_extract -c valhalla.json -v",
        "valhalla_service --version || true",
    ])
    lauf("docker", "run", "--rm", "-u", "0", "-v", ARBEIT + ":/data", "--entrypoint", "/bin/bash", bild, "-c", schritte)
    lauf("sudo", "chown", "-R", "%d:%d" % (os.getuid(), os.getgid()), ARBEIT)
    ziel = os.path.join(ARBEIT, kuerzel + "-route.tar")
    os.replace(os.path.join(ARBEIT, "route.tar"), ziel)
    lauf("rm", "-r", os.path.join(ARBEIT, "tiles"))
    return ziel, bild


def suchdatei(kuerzel, pbf):
    """Baut die Suchdatei: erst das Nötige aus dem Auszug holen, dann daraus die Datenbank."""
    gefiltert = os.path.join(ARBEIT, "suche.osm.pbf")
    zeilen = os.path.join(ARBEIT, "suche.geojsonseq")
    lauf("osmium", "tags-filter", "--overwrite", "-o", gefiltert, pbf,
         "n/place", "w/highway", "nwr/amenity", "nwr/shop", "nwr/tourism", "nwr/leisure", "nwr/historic",
         "nwr/office", "nwr/craft", "nwr/railway=station,halt,tram_stop", "nwr/aeroway=aerodrome,terminal", "nwr/healthcare")
    lauf("osmium", "export", "--overwrite", "-f", "geojsonseq", "-o", zeilen, gefiltert)
    ziel = os.path.join(ARBEIT, kuerzel + "-suche.db")
    print("Suchdatei:", suche.bauen(zeilen, ziel), flush=True)
    os.remove(gefiltert)
    os.remove(zeilen)
    return ziel


def ablegen(kuerzel, land, dateien, bild):
    """Lädt die Dateien ins Release und trägt das Paket ins Verzeichnis ein."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if subprocess.run(["gh", "release", "view", RELEASE], capture_output=True).returncode != 0:
        lauf("gh", "release", "create", RELEASE, "--title", "Datenpakete", "--notes",
             "Die Datenpakete für Convoice. Daten: © OpenStreetMap-Mitwirkende, ODbL.")
    index = {"stand": 1, "pakete": {}}
    alt = subprocess.run(["gh", "release", "download", RELEASE, "-p", "index.json", "-O", "-"], capture_output=True)
    if alt.returncode == 0:
        try:
            index = json.loads(alt.stdout.decode("utf-8"))
        except ValueError:
            pass
    eintrag = {"name": land["name"], "rahmen": land["rahmen"], "gebaut": int(time.time()), "routenprogramm": bild, "dateien": {}}
    for art, pfad in dateien.items():
        name = os.path.basename(pfad)
        eintrag["dateien"][art] = {
            "name": name,
            "url": "https://github.com/%s/releases/download/%s/%s" % (repo, RELEASE, name),
            "bytes": os.path.getsize(pfad),
            "sha256": pruefsumme(pfad),
        }
        lauf("gh", "release", "upload", RELEASE, pfad, "--clobber")
    index.setdefault("pakete", {})[kuerzel] = eintrag
    pfad = os.path.join(ARBEIT, "index.json")
    with open(pfad, "w", encoding="utf-8") as datei:
        json.dump(index, datei, ensure_ascii=False, indent=1)
    lauf("gh", "release", "upload", RELEASE, pfad, "--clobber")
    print(json.dumps(eintrag, ensure_ascii=False, indent=1), flush=True)


def main():
    kuerzel = sys.argv[1].strip().lower()
    with open(os.path.join(HIER, "laender.json"), encoding="utf-8") as datei:
        laender = json.load(datei)
    if kuerzel not in laender:
        raise SystemExit("Unbekanntes Land: %s. Bekannt sind: %s" % (kuerzel, ", ".join(sorted(laender))))
    land = laender[kuerzel]
    os.makedirs(ARBEIT, exist_ok=True)
    pbf = auszug(land)
    such = suchdatei(kuerzel, pbf)
    netz, bild = strassennetz(kuerzel)
    ablegen(kuerzel, land, {"route": netz, "suche": such}, bild)


if __name__ == "__main__":
    main()
