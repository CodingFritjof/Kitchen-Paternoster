# Technische Entwicklungsdetails

[Projektübersicht](../README.md) · [Architektur](ARCHITECTURE.md)

Ziel: motorisiertes Umlaufregal für hohe Küchenräume, bedienbar über einen lokalen Touchscreen.

## Repository-Stand

Der Standardbranch `main` enthält den Python-Steuerkern, die Avalonia-Oberfläche, den Simulator, die Messdaten und die Dokumentation. Die [Referenzfahrt](REFERENCE_HOMING.md) ist implementiert und in der Simulation getestet. Die Erprobung am realen Schrank steht noch aus.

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

Fächer: animierter Umlauf, Türpunkt, Zielfach und Fachwahl **in der Simulation**.
Unter **Status → Einstellungen** werden 1–32 Fächer (Standard 8), ein oder zwei
Türpositionen, Fachnamen und die Modellübersetzung eingestellt. Die UI speichert
`carousel_settings.json` atomar im jeweiligen `Ui/`-Laufzeitverzeichnis mit
`SlotCount`, `DoorCount`, `SlotNames`, `RevsPerLoop`. Der Simulator liest die
Datei beim Start und übernimmt Änderungen ausschließlich im Stillstand. Ungültige
Dateien werden gemeldet, das bisherige Modell bleibt aktiv. Bei einer geänderten
Fachanzahl oder Übersetzung wird der simulierte Ursprung zurückgesetzt.
Ein altes `slots.json` wird als Migrationspfad gelesen, solange keine neue
Konfiguration existiert. Auf echter Hardware bleibt die Position unbekannt,
bis die Fachpositionen real kalibriert sind (#4); die Referenzfahrt liefert einen relativen Encoder-Nullpunkt. Die konfigurierte Türanzahl muss mit den GPIO-Eingängen übereinstimmen. Keine Türfreigabe.
Die Konfiguration bei einem rsync mit `--delete` schützen.

### Simulationspositionen

Das optionale Statusobjekt `Carousel` enthält `Turns` (vorzeichenbehaftete,
nicht begrenzte Umläufe relativ zum Start), `Slots` (Namen in Reihenfolge),
`DoorSlot` (erste Tür, kompatibel), `DoorCount`, `DoorSlots` (1-basierte Fachnummer je Tür oder null), `TargetSlot` (1-basiert oder null),
`Moving`, `CanSelect`, `ReadyAtDoor` und `RevsPerLoop`.
Nur der Simulator sendet diese Daten. Das UI interpoliert zwischen empfangenen
Umlaufpositionen, ohne sie über den letzten Snapshot hinaus fortzuschreiben.
Bei Offline-/Sitzungswechsel verwirft es die Animation. Tür 1 liegt im Schema am unteren vorderen Strang. Tür 2 liegt eine Fachteilung weiter; bei sehr kleinen Fachzahlen ist das Schema rein logisch. Das ist keine mechanische Zeichnung. Der geplante reale Schrank besitzt zwei nebeneinanderliegende Türen; das Modell der zwei vertikal versetzten Öffnungen muss später entsprechend angepasst werden.

`move_to_slot` mit `SlotNumber` ist ein zusätzlicher **reiner Simulationsbefehl**
mit derselben Sitzungs-/ACK-Hülle. Die Fachwahl wird nur im Simulationsmodus
angeboten. Der Simulator berechnet die Position aus den integrierten Counts
und einer Modellübersetzung (`--revs-per-loop`, Standard 2). Fach 1 steht initial
an Tür 1; bei zwei Türen steht Fach 2 eine Fachteilung weiter an Tür 2. Positive Bewegung läuft im Schema vorne nach oben. Der kürzeste
Weg zu einer der konfigurierten Türen wird gewählt; bei Gleichstand vorwärts. Die Drehzahl wird
vor dem Ziel im Modell begrenzt, der letzte Integrationsschritt wird auf das
Ziel geklemmt. Das entspricht keinem vermessenen realen Bremsverhalten.
`DoorSlots` ist nur innerhalb ±6 % eines Fachabstands befüllt. `ReadyAtDoor`
gilt nur, wenn alle konfigurierten Öffnungen im ruhenden, fehlerfreien Modell ausgerichtet sind. STOP und Fehler löschen das
Fahrtziel. Simulationsneustart setzt den Ursprung zurück. Keine tatsächliche
Türentriegelung. Die Referenzfahrt kann zusätzlich im Modell ausgeführt werden.

Manuell: RPM (0,5–20), Fahrtrichtung, laufende Fahrt bis STOP. Testbench: zusätzlich
Raw 1–20 (gemessener Low-range-Bereich), Soll-/Treiber-/Encoder-RPM, Counts und
Differenz der RPM-Beträge. Keine direkten Rohregister in der Küchenbedienung.
Die Grenzen sind UI-Eingabegrenzen, **keine mechanischen Sicherheitsgrenzen**.
Die UI verlangt vor dem ersten Start und nach Richtungswechsel/Verbindungsverlust
einen verarbeiteten STOP und Null-Drehzahl (Toleranz 0,1 RPM, Raw=0).
Fehlende oder falsche Encoderwerte können dabei einen Stillstand vortäuschen.
Sicheres Jog-Loslassen und reale Fachkalibrierung sind offen. Hardware-Manuell ist ausschließlich im expliziten entkoppelten Prüfstandmodus verfügbar.
Status: Verbindung, Warnungen und letzte Befehlsmeldung. Globaler Software-STOP
außerhalb des scrollbar dargestellten Seiteninhalts. Auf kleinen Displays wird
das Fenster automatisch an die verfügbare Desktopfläche maximiert.

## Referenzfahrt

`home` verwendet dieselbe Sitzung und ACK-Hülle wie andere Befehle. `Homing` enthält `State`, `Active`, `Referenced`, `Available`, `CanStart`, `SensorActive`, `DoorsClosed`, `OriginCounts`, `RelativeCounts`, `TravelCounts`, `ElapsedSeconds`, `MaxCounts`, `TimeoutSeconds`, `Detail`. `DoorInputs` enthält die gemeldeten geschlossenen Kontakte. `ManualAllowed` steuert die manuelle UI; der Hardwarekern prüft die Freigabe selbst. `EncoderInvalidTransitions` zählt inkonsistente/redundante A/B-Ereignisse. Ein ACK ist nur die Befehlsannahme; der erfolgreiche Endzustand steht separat in `Homing`.

Gemeinsamer Automat: `unreferenced → clearing (optional) → seeking → settling → referenced`, Fehler und STOP führen zu `error`/`cancelled`. Timeout, kumulierter Fahrweg, fehlende oder falsche Encoderbewegung und offene Tür werden überwacht. Relative Counts beziehen sich auf die erkannte Marke, nicht auf den Punkt nach dem Nachlauf. Hardware-Referenz verfällt beim Neustart; reale Fachwahl bleibt gesperrt. Die GPIO-/Modbus-Schleife ist nicht sicherheitsgerichtet. [Inbetriebnahme und Grenzen](REFERENCE_HOMING.md).

## Inbetriebnahme

Pi 3 B+, Debian Trixie laut Projektgespräch, Python 3.13 venv mit lgpio 0.2.2.0.
Encoder GPIO17/27 (BCM), kein Z am aktuellen Encoder. 600 PPR ist zu verifizieren.
Pegelwandler und Ausgangstyp prüfen; GPIO niemals mit ungeprüften 5 V verbinden.
Motorregister 0x8005 und 0x8018, Byte-Reihenfolge laut bisheriger Inbetriebnahme prüfen.
Hardwarekern nutzt gpio_claim_alert und die empfangenen A/B-Flanken; die reale Erfassung und Sicherheitsbefunde (#1, #2) sind weiterhin zu prüfen.

UI aus Paternoster.UI auf Entwicklungsrechner veröffentlichen:
`dotnet publish -c Release -r linux-arm64 --self-contained true`
Nur bei 64-Bit-Pi-OS; Architektur vorher mit uname -m prüfen. Aus lokaler grafischer
Sitzung starten. Backend-Module und UI zusammen deployen.

## GUI-Prüfliste

1. Build mit .NET 10; Simulator gemäß Console-README starten.
2. Bei 1024×600 und 800×480 prüfen, auch mit Fensterdekoration und Touch-Skalierung.
3. Navigation und STOP müssen jederzeit erreichbar sein. Seiteninhalt darf scrollen.
4. Kontrast normal, gedrückt, Hover und deaktiviert prüfen.
5. Simulierte Fahrt, STOP, Gegenrichtung, Raw-/RPM-Änderung, Offline,
   Neustart und fehlerhafte Statusdatei prüfen. Keine echten Motorbefehle beim Sim-Test.
6. Fachwahl mit mindestens vier Namen, Bewegung über Umlaufgrenze, STOP zwischen Fächern, Zielankunft und Neustart kontrollieren.
7. Hardware erst getrennt und beaufsichtigt prüfen; Encoder und physische
   Schutzmaßnahmen sind noch nicht verifiziert.

## Zielzustand

Referenzsensor, kalibrierte Fachpositionen, sichere Fahrprofile, Fehlerzustände und
unabhängige physische Abschaltung. Kein automatischer Wiederanlauf. Software-STOP
ersetzt keinen Not-Aus.

Siehe Issues #1–#6 und [Teileliste](PARTS.md).
