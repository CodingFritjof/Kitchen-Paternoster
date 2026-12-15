# Kitchen Paternoster – Architektur und Entwicklungsstand

Ziel: motorisiertes Umlaufregal für hohe Küchenräume, bedienbar über einen lokalen Touchscreen.

## Repository-Stand
- main: ursprüngliches README; master: Avalonia-Oberfläche.
- Python-Console/Backend existiert lokal, ist aber noch nicht im Repository vorhanden.
- UI: .NET 10, Avalonia 11.3.12, CommunityToolkit.Mvvm 8.2.1.
- Home, Manual und Status sind Platzhalter; Testbench hat eine JSON-Anbindung.

## Architektur
Touch-UI → gemeinsamer Befehls-/Statusdienst → Python-Steuerkern → RS485/Modbus (BLD-510B) → Motor.
Encoder A/B → GPIO des Raspberry Pi 3 B+ → Positions-/Geschwindigkeitsauswertung im Kern.
Die UI soll keine direkte Hardwaresteuerung übernehmen. Sicherheitsfunktionen müssen unabhängig von der UI wirksam sein.

## Aktuelle Schnittstelle (UI-seitig verifiziert)
Relative Pfade zum Arbeitsverzeichnis: ../tmp/Console/paternoster_status.json und ../tmp/Ui/paternoster_command.json.
Statusfelder: TimestampUtc, BackendState, ConnectionText, Wr8005, TargetOutputRpm, DriverOutputRpm, EncoderRpm, EncoderCounts, IndexCount, Direction, FaultHex, FaultText.
Befehle: start_forward, start_reverse, stop, set_raw, set_target_rpm; Felder Action, Wr8005, TargetOutputRpm, TimestampUtc.
Polling 250 ms. Quittierung, atomare Übergabe und Aktualitätsprüfung sind offene Aufgaben.

## Inbetriebnahme
Pi 3 B+, Debian Trixie laut Projektgespräch, Python 3.13 venv mit lgpio 0.2.2.0. Encoder GPIO17/27 (BCM), kein Z am aktuellen Encoder. 600 PPR ist zu verifizieren. Pegelwandler und Ausgangstyp prüfen; GPIO niemals mit ungeprüften 5 V verbinden.
Motorregister 0x8005 und 0x8018, Byte-Reihenfolge laut bisheriger Inbetriebnahme prüfen und dokumentieren.

UI aus Paternoster.UI auf Entwicklungsrechner veröffentlichen:
`dotnet publish -c Release -r linux-arm64 --self-contained true`
Nur bei 64-Bit-Pi-OS; Architektur vorher mit uname -m prüfen. Aus lokaler grafischer Sitzung starten. Arbeitsverzeichnis muss zur aktuellen JSON-Pfadstruktur passen. Backend-Start und Abhängigkeiten nach Import der Quellen verifizieren.

## Zielzustand
Referenzsensor, kalibrierte Fachpositionen, sichere Fahrprofile, Fehlerzustände und unabhängige physische Abschaltung. Kein automatischer Wiederanlauf. Software-STOP ersetzt keinen Not-Aus. Bis zur Hardwareprüfung nur beaufsichtigte Inbetriebnahme.

Siehe Issues #1–#6 und [Teileliste](PARTS.md).
