# Technische Entwicklungsdetails

[Projektübersicht](../README.md) · [Architektur](ARCHITECTURE.md)

Ziel: motorisiertes Umlaufregal für hohe Küchenräume, bedienbar über einen lokalen Touchscreen.

## Repository-Stand

- `master`: Avalonia-Oberfläche, Python-Hardwarekern, Simulator, Messdaten und Doku.
- `main`: öffentliche Einstiegsseite; Hauptbranch-Konsolidierung bleibt offen (#6).
- Die neueren Fachumlauf- und Einstellungsfunktionen sind in PR #10 dokumentiert.
- UI: .NET 10, Avalonia 11.3.12, CommunityToolkit.Mvvm 8.2.1.

## Architektur

Touch-UI → gemeinsamer BackendClient / BackendViewModel → Python-Steuerkern → RS485/Modbus (BLD-510B) → Motor.
Encoder A/B → GPIO des Raspberry Pi 3 B+ → Positions-/Geschwindigkeitsauswertung im Kern.
Die UI übernimmt keine direkte Hardwaresteuerung. Sicherheitsfunktionen müssen unabhängig von der UI wirksam sein.

## Schnittstelle

- Hardware-Root: `~/paternoster/tmp` bzw. Repository-`tmp`.
- Simulation: `PATERNOSTER_MODE=simulation` und separates `tmp/simulation`.
- Abweichende Root: `PATERNOSTER_TMP_ROOT` (absolute Pfade), Simulator: `--tmp-root`.
- Relative Dateien **innerhalb** der Root: `Console/paternoster_status.json`, `Ui/paternoster_command.json`.
- Statusfelder: TimestampUtc, BackendState, ConnectionText, Wr8005, TargetOutputRpm,
  DriverOutputRpm, EncoderRpm, EncoderCounts, IndexCount, Direction, FaultHex, FaultText,
  LastCommandInfo, Warnings, Simulation, SessionId, LastCommandId, LastCommandResult.
- Befehle: start_forward, start_reverse, stop, set_raw, set_target_rpm;
  Felder Action, Wr8005, TargetOutputRpm, TimestampUtc, CommandId, SessionId.
  Der Kern akzeptiert STOP auch ohne gültige Sitzungs-ID; andere Befehle benötigen
  die aktuelle Backend-Sitzung, eine nicht wiederholte Befehls-ID und höchstens
  fünf Sekunden alte UTC-Zeit. Beide Backends ignorieren beim Start alte Dateien.
- UI-Polling 250 ms, asynchron; ab 3 Sekunden fehlenden/früheren Daten Sperre
  neuer Fahrbefehle. JSON bleibt atomar via temporäre Datei und Umbenennen.
- ACK mit ID und Resultat = verarbeitet oder Fehler. Keine sicherheitsgerichtete
  Bestätigung von Drehmoment, Bewegung oder Abschaltung. Ein Schreibfehler,
  Backend-Ausfall oder externer konkurrierender Writer kann STOP verhindern.
  Der Einzeldatei-Kanal ist kein zuverlässiger Mehrnutzer-Transport.

## Bedienung

Fächer: konfigurierte Namen, Systemzustand, noch keine automatische Fahrt.
Optional kann unter `tmp/Ui/slots.json` (Simulation: `tmp/simulation/Ui/slots.json`)
ein JSON-Array mit 1–32 Namen stehen, zum Beispiel `["Tassen","Teller","Vorräte"]`.
Wird beim Start gelesen. Ohne Datei werden vier Beispiel-Fächer angezeigt.
Aktuelles/Zielfach bleiben ausdrücklich unbekannt, bis #4 umgesetzt ist.

Manuell: RPM (0,5–20), Fahrtrichtung, laufende Fahrt bis STOP. Testbench: zusätzlich
Raw 1–20 (gemessener Low-range-Bereich), Soll-/Treiber-/Encoder-RPM, Counts und
Differenz der RPM-Beträge. Keine direkten Rohregister in der Küchenbedienung.
Die Grenzen sind UI-Eingabegrenzen, **keine mechanischen Sicherheitsgrenzen**.
Die UI verlangt vor dem ersten Start und nach Richtungswechsel/Verbindungsverlust
einen verarbeiteten STOP und Null-Drehzahl (Toleranz 0,1 RPM, Raw=0).
Fehlende oder falsche Encoderwerte können dabei einen Stillstand vortäuschen.
Sicheres Jog-Loslassen, Kalibrierung und Referenzfahrt sind nicht implementiert.
Status: Verbindung, Warnungen und letzte Befehlsmeldung. Globaler Software-STOP
außerhalb des scrollbar dargestellten Seiteninhalts. Auf kleinen Displays wird
das Fenster automatisch an die verfügbare Desktopfläche maximiert.

## Inbetriebnahme

Pi 3 B+, Debian Trixie laut Projektgespräch, Python 3.13 venv mit lgpio 0.2.2.0.
Encoder GPIO17/27 (BCM), kein Z am aktuellen Encoder. 600 PPR ist zu verifizieren.
Pegelwandler und Ausgangstyp prüfen; GPIO niemals mit ungeprüften 5 V verbinden.
Motorregister 0x8005 und 0x8018, Byte-Reihenfolge laut bisheriger Inbetriebnahme prüfen.
Aktueller Hardwarekern hat offene GPIO- und Sicherheitsbefunde (#1, #2).

UI aus Paternoster.UI auf Entwicklungsrechner veröffentlichen:
`dotnet publish -c Release -r linux-arm64 --self-contained true`
Nur bei 64-Bit-Pi-OS; Architektur vorher mit uname -m prüfen. Aus lokaler grafischer
Sitzung starten. Beide Backend-Dateien und die UI zusammen deployen.

## GUI-Prüfliste

1. Build mit .NET 10; Simulator gemäß Console-README starten.
2. Bei 1024×600 und 800×480 prüfen, auch mit Fensterdekoration und Touch-Skalierung.
3. Navigation und STOP müssen jederzeit erreichbar sein. Seiteninhalt darf scrollen.
4. Kontrast normal, gedrückt, Hover und deaktiviert prüfen.
5. Simulierte Fahrt, STOP, Gegenrichtung, Raw-/RPM-Änderung, Offline,
   Neustart und fehlerhafte Statusdatei prüfen. Keine echten Motorbefehle beim Sim-Test.
6. Hardware erst getrennt und beaufsichtigt prüfen; Encoder und physische
   Schutzmaßnahmen sind noch nicht verifiziert.

## Zielzustand

Referenzsensor, kalibrierte Fachpositionen, sichere Fahrprofile, Fehlerzustände und
unabhängige physische Abschaltung. Kein automatischer Wiederanlauf. Software-STOP
ersetzt keinen Not-Aus.

Siehe Issues #1–#6 und [Teileliste](PARTS.md).
