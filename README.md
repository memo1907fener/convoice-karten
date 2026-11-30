# Convoice-Karten

Datenpakete für die App Convoice: Damit rechnet und sucht die App auch ohne Internet.

Je Land gibt es zwei Dateien:

- `<land>-route.tar` – das Straßennetz für die Routenberechnung (Format des Routenprogramms Valhalla)
- `<land>-suche.db` – Orte, Straßen und benannte Stellen (Geschäfte, Lokale, Tankstellen …) zum Suchen, samt Öffnungszeiten und Anschrift, soweit bekannt

Die fertigen Dateien liegen im Release [`pakete`](../../releases/tag/pakete), zusammen mit `index.json`, dem Verzeichnis aller Pakete. Die App lädt sie von dort.

## Woher die Daten kommen

Alles stammt aus [OpenStreetMap](https://www.openstreetmap.org/copyright), © OpenStreetMap-Mitwirkende, veröffentlicht unter der Open Database License (ODbL). Die Auszüge je Land kommen von [Geofabrik](https://download.geofabrik.de/).

## Pakete bauen

Unter **Actions → Pakete bauen → Run workflow** das Kürzel des Landes eingeben (zum Beispiel `at`). Welche Länder es gibt, steht in `bauen/laender.json`. Der Lauf lädt den Auszug, baut beide Dateien und legt sie im Release ab.

In diesem Projekt liegt nur das Bauprogramm, kein Code der App.
