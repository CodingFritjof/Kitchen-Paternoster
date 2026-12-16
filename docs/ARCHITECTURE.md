# Architektur und Funktionsweise

[Zur Projektübersicht](../README.md) · [Teileliste](PARTS.md) · [Technische Details](DEVELOPMENT.md)

Der Küchenschrank soll seine Fächer auf Wunsch automatisch zu einer gut erreichbaren Öffnung bewegen. Bedienung und Motorsteuerung sind bewusst getrennt, sodass sich die Oberfläche ohne Raspberry Pi testen lässt.

## Drei Hauptbausteine

```mermaid
flowchart LR
    UI["Touchscreen<br/>Avalonia / .NET"] <-->|"JSON-Status und Befehle"| Core["Python-Steuerkern"]
    Core <-->|"RS485 / Modbus"| Driver["Motorcontroller<br/>BLD-510B"]
    Driver --> Motor["Motor und Fachumlauf"]
    Encoder["Encoder A/B"] --> Core
    Sensors["Referenzsensor + Türkontakte"] --> Core
    UI <-.->|"alternativer Modus"| Simulator["Python-Simulator"]
```

| Baustein | Aufgabe |
| --- | --- |
| Oberfläche (`Paternoster.UI`) | Fächer auswählen, Drehzahl und Systemstatus anzeigen, Wartung und Einstellungen. |
| Steuerkern (`Paternoster.Console`) | Motorbefehle verarbeiten, Messwerte erfassen und Rückmeldungen liefern. |
| Simulator (`simulator.py`) | Motorverhalten und Encoderwerte nachbilden; keine echte Hardware ansteuern. |

Der Datenaustausch erfolgt lokal über JSON-Dateien. Die Simulation nutzt einen getrennten Ordner. Der Raspberry Pi 3 B+ soll später sowohl Steuerkern als auch Oberfläche ausführen.

## Bedienung

- **Fächer:** Übersicht; im erweiterten Simulator auch animierte Bewegung und Auswahl eines Fachs.
- **Manuell:** Richtung und Drehzahl für die Inbetriebnahme.
- **Status:** Verbindung, Fehler, Referenzfahrt, Magnet- und Türzustand sowie Encoder-Nullpunkt.
- **Testbench:** Soll-, Treiber- und Encoderwerte vergleichen.
- **Status → Einstellungen:** Fachanzahl, Fachnamen, eine oder zwei Türen und Modellübersetzung (PR #10).

## Mechanik und Positionierung

Das Ziel ist ein umlaufendes Regal mit standardmäßig acht Fächern. Zwei Türen sollen **nebeneinander** liegen und den Zugang zu zwei Fächern ermöglichen. Die Animation in PR #10 modelliert zurzeit zwei vertikal versetzte Positionen. Das ist eine vorläufige Modellannahme und wird später korrigiert.

Im Simulator wird die Position aus der modellierten Bewegung ermittelt. Der Referenzablauf ist als gemeinsamer Zustandsautomat für Simulation und Hardware vorbereitet. Er sucht einen Magneten bei geschlossenen Türen und speichert den Encoder-Nullpunkt erst nach bestätigtem Stillstand. Vor der echten Fachwahl müssen Encoder, Sensor, Übersetzung, Nachlauf und Fachpositionen noch vermessen werden. [Referenzfahrt vorbereiten](REFERENCE_HOMING.md).

## Entwicklungsstand und Sicherheit

Der Prototyp ist für Entwicklung und beaufsichtigte Tests gedacht. Eine ausgerichtete Position im Simulator bedeutet keine echte Türfreigabe. Unabhängige Abschaltung, Schutz vor Quetschstellen und sichere Motorzustände sind noch nicht umgesetzt bzw. überprüft. Der Software-STOP ersetzt keinen Not-Aus.

Weiterführend: [Startanleitung](../Paternoster.Console/README.md), [Entwicklungsdetails](DEVELOPMENT.md) und [offene Aufgaben](https://github.com/CodingFritjof/Kitchen-Paternoster/issues).
