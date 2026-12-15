# Console und Hardware-Simulation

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
die Simulation wieder mit Fach 1 an der Tür. Keine reale Türfreigabe!

Fachnamen unter `tmp/simulation/Ui/slots.json` konfigurieren, z. B.:
```json
["Tassen", "Teller", "Gläser", "Vorräte", "Schüsseln", "Vorrat"]
```
Der Simulator liest die Datei beim Start (1–32 Fächer, Standard: vier). Die UI
übernimmt die Namen und Positionen aus dem Backend. Der Faktor
`--revs-per-loop 2` ist die angenommene Anzahl Abtriebsumdrehungen pro vollem
Umlauf und kann für die Simulation geändert werden (0,25–100; Standard 2).
Das Modell setzt 2400 simulierte Counts je Abtriebsumdrehung voraus. Diese
Annahmen sind **nicht** für die tatsächlich vorhandene Mechanik kalibriert.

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

Die eigentliche GPIO-/Motorsteuerung bleibt unverändert. Encoder/Z-Kanal,
Port-Erkennung, Watchdog, sichere Zustandsmaschine und Hardware-Abschaltung
sind weiterhin offen (#1, #2). Bis zur Prüfung nur beaufsichtigte
Inbetriebnahme. Der Software-STOP hängt von Dateisystem und Backend ab,
eine Quittierung bestätigt keine physische Abschaltung.
