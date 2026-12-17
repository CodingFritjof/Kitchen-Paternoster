# Console und Hardware-Simulation

[Projektübersicht](../README.md) · [Architektur](../docs/ARCHITECTURE.md) · [Technische Details](../docs/DEVELOPMENT.md)

## Ohne Raspberry Pi testen

Vom Repository-Wurzelverzeichnis in zwei Terminals:
```sh
python3 Paternoster.Console/simulator.py
```
```sh
PATERNOSTER_MODE=simulation dotnet run --project Paternoster.UI
```

Der Simulator verwendet standardmäßig `tmp/simulation`, das Hardware-Backend
`tmp`. Beide Prozesse müssen denselben Modus und Datenpfad verwenden.
Für einen anderen Pfad beim Simulator `--tmp-root /absoluter/pfad` und bei
der UI zusätzlich `PATERNOSTER_TMP_ROOT=/absoluter/pfad` angeben.
Der Kopf der Oberfläche zeigt SIMULATION bzw. HARDWARE. Nie zwei Backends
oder mehrere schreibende UI-Instanzen auf demselben Pfad betreiben.

### Fachumlauf ausprobieren

Bei ONLINE auf der Startseite ein Fach antippen. Der Simulator wählt den kürzesten
Weg und fährt das Fach mit modellierter Beschleunigung/Abbremsung zur Tür.
Im Schema bewegen sich die Fächer auch beim manuellen Vorwärts-/Rückwärtslauf.
Die Türanzeige nennt nur ein wirklich im Modell ausgerichtetes Fach; zwischen den
Fächern bleibt sie leer. STOP bricht die Fachfahrt ab. Nach einem Neustart startet
die Simulation wieder mit Fach 1 an Tür 1 (bei zwei Türen zusätzlich Fach 2 an Tür 2). Keine reale Türfreigabe!

Unter **Status → Einstellungen** sind Fachanzahl (1–32, Standard 8), eine oder
zwei Türen, Fachnamen und die Modellübersetzung einstellbar. Speichern übernimmt
die Einstellungen im Simulator automatisch im Stillstand; geänderte
Fachanzahl/Übersetzung setzt den simulierten Ursprung auf Fach 1 zurück.
Im aktuellen Simulationsmodell liegen zwei benachbarte Öffnungen im Abstand eines
Fachplatzes vertikal versetzt. Der reale Schrank soll zwei nebeneinanderliegende Türen haben; die Abbildung wird später angepasst. Beide Fächer können gleichzeitig ausgerichtet sein. Die Fachwahl
fährt die kürzeste Strecke zu einer der beiden Türen.

Die Konfiguration wird atomar unter `tmp/simulation/Ui/carousel_settings.json`
gespeichert (Hardware-Modus: `tmp/Ui/carousel_settings.json`, Fachkonfiguration und Anzahl der erwarteten Türkontakte).
Beispiel:
```json
{"SlotCount": 8, "DoorCount": 2, "SlotNames": ["Tassen", "Teller", "Gläser", "Vorräte", "Schüsseln", "Besteck", "Töpfe", "Sonstiges"], "RevsPerLoop": 2}
```
Ältere `slots.json`-Dateien werden beim Start weiterhin gelesen, solange keine
neue Einstellungsdatei existiert. Vorhandene Fachnamen bleiben so erhalten.
`--revs-per-loop 2` überschreibt die Übersetzung beim Start; nach Speichern
übernimmt der Simulator die eingestellte Übersetzung. Die beiden Türpositionen
sind Modellannahmen und keine realen Sensoren oder Türfreigaben. Die Mechanik
und die tatsächliche Übersetzung müssen noch kalibriert werden.
Bei Deployment `tmp/` vom löschenden rsync ausschließen oder die Konfiguration
separat sichern.

### Referenzfahrt

`python3 Paternoster.Console/simulator.py --unreferenced` startet ohne gültigen Nullpunkt. In **Status → Referenzfahrt starten** wird der virtuelle Magnet gesucht; die Fachwahl ist bis zum Erfolg gesperrt. `--missing-reference` testet die Abbruchgrenzen. Details: [Referenzfahrt](../docs/REFERENCE_HOMING.md).

### Manuell und Testbench

1. Testbench oder Manuell auswählen. Auf ONLINE warten.
2. STOP drücken und auf die Rückmeldung und Null-Drehzahl warten.
3. Drehzahl einstellen, Start-Richtung wählen oder in Testbench Raw aktivieren.
4. Während einer laufenden Fahrt kann dort RPM oder Raw geändert werden.
5. STOP drücken; vor einem Richtungswechsel auf die Anzeige warten.
6. Simulator beenden: UI zeigt OFFLINE, neue Fahrbefehle sind gesperrt.

Tests: `cd Paternoster.Console && python3 -m unittest -v`

Keine GPIO-, Modbus- oder sonstigen Python-Pakete erforderlich. Der Simulator verwendet alle 21 gemessenen Low-range-Punkte vom 11.03.2026 (out_rpm_sw), simuliert Rampen, Richtung, signed Encoder-RPM, 2400 Counts/Umdrehung (Annahme), Stop und Bremsen. Kein Z-Kanal. High-range-Messung 24800–32992 zeigt ein Plateau um 21 RPM; der ungemessene Zwischenbereich wird nicht interpoliert. Raw >20 und RPM >21.04 werden abgelehnt. Rampendynamik ist modelliert, nicht gemessen. Fault-Werte der CSV sind nicht als Normalzustand übernommen. Kein physikalisches Lastmodell.

## Hardware-Backend

Einstieg: `paternoster_testbench_backend.py` mit der vorhandenen Python-venv auf dem Pi.
Standardpfad: `~/paternoster/tmp`; abweichend: `PATERNOSTER_TMP_ROOT` für Backend und UI.
UI und Console gemeinsam aktualisieren: Nicht-STOP-Befehle benötigen die
aktuelle Backend-Sitzungs-ID, eine Befehls-ID und einen gültigen UTC-Zeitstempel.
Alte UI-Versionen können deshalb nicht mehr starten.

Der Standardstart ist jetzt Diagnosebetrieb ohne Fahrfreigabe. `--bench` ist nur für den entkoppelten, beaufsichtigten Motorprüfstand bestimmt; Referenzfahrt wird ausschließlich mit `--enable-homing` und einer gemessenen `--home-max-counts` Grenze freigegeben. Der neue GPIO-Test `reference_inputs.py` funktioniert auch ohne angeschlossenen Motor. [Schritt-für-Schritt-Anleitung und Pinbelegung](../docs/REFERENCE_HOMING.md).

Der A/B-Encoder verwendet jetzt lgpio-Alerts; Z bleibt deaktiviert. Reale Parametrierung, zuverlässige Encoder-Erfassung, Bremsweg, Watchdog und unabhängige Hardware-Abschaltung sind weiterhin zu prüfen (#1, #2, #4). Software-STOP hängt von Dateisystem und Backend ab; eine Quittierung bestätigt keine physische Abschaltung.
