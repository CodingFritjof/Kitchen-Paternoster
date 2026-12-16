# Kitchen Paternoster

**Mehr Stauraum für hohe Küchen.**

Ein DIY-Projekt für einen motorisierten Küchenschrank, der seine Fächer wie ein Paternoster im Kreis bewegt. Statt auf einen Hocker zu steigen, soll man am Touchscreen ein Fach auswählen und die gewünschten Küchenutensilien auf bequemer Höhe erreichen.

Geplant sind acht Fächer und je nach Schrank eine oder zwei nebeneinanderliegende Türen.

![Fachumlauf mit acht Fächern in der Touch-Oberfläche](https://raw.githubusercontent.com/CodingFritjof/Kitchen-Paternoster/master/docs/images/fachumlauf.png)

*Aktueller Entwicklungsstand der Simulation (PR #10), hier mit einer Tür. Screenshot bei 800 × 480 Pixeln.*

## Was funktioniert bereits?

| Bereich | Stand |
| --- | --- |
| Motoransteuerung | Testbetrieb über den Raspberry Pi und BLD-510B; Drehzahlmessreihen liegen vor. |
| Bedienung | Kontrastreiche Touch-Oberfläche mit Fächern, manueller Steuerung, Status und Testbench. |
| Simulation | Motor, Drehzahl und Encoderwerte ohne angeschlossene Hardware testen. |
| Referenzfahrt | Suchablauf, Live-Anzeige und Abbruchlogik für Simulation und Hardware-Prototyp; reale Prüfung steht aus. |
| Fachumlauf & Einstellungen | Acht Standardfächer, animierter Umlauf, automatische simulierte Fachwahl und konfigurierbare Türen, Namen sowie Fachanzahl (in [PR #10](https://github.com/CodingFritjof/Kitchen-Paternoster/pull/10)). |

**Noch offen:** reale Prüfung der Encoder-Erfassung und Referenzfahrt, Kalibrierung der Fachpositionen, Sicherheitsfunktionen und mechanische Erprobung. Das Zwei-Türen-Modell muss noch an die nebeneinanderliegenden Öffnungen angepasst werden.

Das Projekt ist ein Entwicklungsprototyp, kein betriebsfertiger Küchenschrank. Der Software-STOP ersetzt keinen unabhängigen Not-Aus.

## Ohne Raspberry Pi ausprobieren

Benötigt werden Python 3 und das .NET 10 SDK. Unter Linux in einer grafischen Sitzung aus dem Repository starten:

```bash
git clone --branch master https://github.com/CodingFritjof/Kitchen-Paternoster.git
cd Kitchen-Paternoster
python3 Paternoster.Console/simulator.py
```

In einem zweiten Terminal (im gleichen Verzeichnis):

```bash
PATERNOSTER_MODE=simulation dotnet run --project Paternoster.UI
```

Die Simulation arbeitet mit einem eigenen Laufzeitordner; GPIO-Hardware ist dafür nicht nötig. Mit `--unreferenced` startet der Simulator ohne Nullpunkt. Unter **Status → Referenzfahrt starten** lässt sich die Suche ausprobieren.

## Aufbau und Dokumentation

- [Programmcode und Messdaten auf master](https://github.com/CodingFritjof/Kitchen-Paternoster/tree/master) – Python-Steuerkern, Avalonia-Oberfläche und Testskripte.
- [Architektur und Funktionsweise](https://github.com/CodingFritjof/Kitchen-Paternoster/blob/master/docs/ARCHITECTURE.md) – Einstieg in das Zusammenspiel der Komponenten.
- [Teileliste](https://github.com/CodingFritjof/Kitchen-Paternoster/blob/master/docs/PARTS.md) – Hardware und offene Beschaffungsfragen.
- [Start, Simulation und Hardware-Backend](https://github.com/CodingFritjof/Kitchen-Paternoster/blob/master/Paternoster.Console/README.md) – praktische Anleitung.
- [Referenzfahrt und Sensoranschlüsse](docs/REFERENCE_HOMING.md) – erster Test, Grenzen und Inbetriebnahme.
- [Technische Details](https://github.com/CodingFritjof/Kitchen-Paternoster/blob/master/docs/DEVELOPMENT.md) – Schnittstelle, Kalibrierung, Tests und Deployment.
- [Offene Aufgaben](https://github.com/CodingFritjof/Kitchen-Paternoster/issues) und [Pull Requests](https://github.com/CodingFritjof/Kitchen-Paternoster/pulls).

**Repository-Hinweis:** `main` ist derzeit die öffentliche Einstiegsseite; der fortlaufende Entwicklungsstand befindet sich auf `master`. Die Fachumlauf- und Einstellungsweiterentwicklung aus [PR #10](https://github.com/CodingFritjof/Kitchen-Paternoster/pull/10) ist auf `master` integriert.

## Lizenz

Eine Open-Source-Veröffentlichung ist vorgesehen. Eine endgültige Lizenz wurde noch nicht festgelegt. Eine öffentliche GitHub-Ablage allein ist keine Open-Source-Lizenz.
