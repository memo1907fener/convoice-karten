#!/usr/bin/env python3
"""Baut das Straßennetz für den eigenen Routendienst von Convoice: mehrere Länder in einem Stück,
damit Routen auch über Grenzen führen. Das Ergebnis ist eine Datei im Format des Routenprogramms
Valhalla. Weil ein Release höchstens 2 GB je Datei fasst, wird sie in Teile zerlegt abgelegt.

Aufruf: python3 bauen/server.py austria germany switzerland
(die Namen wie bei download.geofabrik.de unter europe/)
"""
import hashlib
import json
import os
import subprocess
import sys
import time

ARBEIT = os.path.abspath("arbeit-server")
BILD = "ghcr.io/valhalla/valhalla:3.9.2"
MARKE = "server"
TEIL = "1900m"


def lauf(*befehl, **mehr):
    print("+", " ".join(befehl), flush=True)
    subprocess.run(list(befehl), check=True, **mehr)


def pruefsumme(pfad):
    summe = hashlib.sha256()
    with open(pfad, "rb") as datei:
        for block in iter(lambda: datei.read(1 << 20), b""):
            summe.update(block)
    return summe.hexdigest()


def main():
    laender = [name.strip().lower() for name in sys.argv[1:] if name.strip()]
    if not laender:
        sys.exit("Bitte mindestens ein Land nennen, zum Beispiel: austria germany")
    os.makedirs(ARBEIT, exist_ok=True)
    dateien = []
    for land in laender:
        ziel = os.path.join(ARBEIT, land + ".osm.pbf")
        lauf("curl", "-fsSL", "--retry", "10", "--retry-all-errors", "--retry-delay", "20", "--connect-timeout", "30",
             "-o", ziel, "https://download.geofabrik.de/europe/%s-latest.osm.pbf" % land)
        print(land, round(os.path.getsize(ziel) / 1e6), "MB", flush=True)
        dateien.append(land + ".osm.pbf")
    lauf("df", "-h", ARBEIT)
    kerne = str(os.cpu_count() or 2)
    alle = " ".join(dateien)
    schritte = " && ".join([
        "cd /data",
        "valhalla_build_config --mjolnir-tile-dir /data/tiles --mjolnir-tile-extract /data/tiles.tar "
        "--mjolnir-admin /data/admins.sqlite --mjolnir-timezone /data/tz.sqlite --mjolnir-concurrency " + kerne + " > valhalla.json",
        "(valhalla_build_timezones > tz.sqlite || echo 'ohne Zeitzonen')",
        "(valhalla_build_admins -c valhalla.json " + alle + " || echo 'ohne Laendergrenzen')",
        "valhalla_build_tiles -c valhalla.json " + alle,
        # Die Auszüge werden nicht mehr gebraucht; der Platz reicht sonst nicht für die fertige Datei.
        "rm -f " + alle,
        "valhalla_build_extract -c valhalla.json -v",
        "rm -rf /data/tiles",
        "valhalla_service --version || true",
    ])
    beginn = time.time()
    lauf("docker", "run", "--rm", "-u", "0", "-v", ARBEIT + ":/data", "--entrypoint", "/bin/bash", BILD, "-c", schritte)
    print("Bauzeit:", round((time.time() - beginn) / 60), "Minuten", flush=True)
    fertig = os.path.join(ARBEIT, "tiles.tar")
    lauf("sudo", "chown", "-R", str(os.getuid()), ARBEIT)
    groesse = os.path.getsize(fertig)
    summe = pruefsumme(fertig)
    print("tiles.tar:", round(groesse / 1e6), "MB", summe, flush=True)
    lauf("split", "-b", TEIL, "-d", "-a", "2", fertig, os.path.join(ARBEIT, "tiles.tar.teil-"))
    os.remove(fertig)
    teile = sorted(name for name in os.listdir(ARBEIT) if name.startswith("tiles.tar.teil-"))
    inhalt = {
        "stand": time.strftime("%Y-%m-%d", time.gmtime()),
        "laender": laender,
        "valhalla": BILD,
        "groesse": groesse,
        "sha256": summe,
        "teile": [{"name": name, "groesse": os.path.getsize(os.path.join(ARBEIT, name))} for name in teile],
    }
    with open(os.path.join(ARBEIT, "server.json"), "w", encoding="utf-8") as datei:
        json.dump(inhalt, datei, ensure_ascii=False, indent=1)
    if subprocess.run(["gh", "release", "view", MARKE], capture_output=True).returncode != 0:
        lauf("gh", "release", "create", MARKE, "--title", "Straßennetz für den Routendienst",
             "--notes", "Das Straßennetz für den eigenen Routendienst von Convoice, in Teilen. Daten: © OpenStreetMap-Mitwirkende, ODbL.")
    for name in teile + ["server.json"]:
        lauf("gh", "release", "upload", MARKE, os.path.join(ARBEIT, name), "--clobber")
    print(json.dumps(inhalt, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
