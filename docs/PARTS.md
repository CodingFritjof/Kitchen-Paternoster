# Teileliste

[Zur Projektübersicht](../README.md) · [Architektur](ARCHITECTURE.md)

Die Liste dokumentiert den bisherigen Planungs- und Teststand. Sie ist noch keine vollständige Einkaufsliste; offene Maße, Mengen und elektrische Kenndaten müssen vor der Bestellung bzw. Inbetriebnahme geprüft werden.

## Steuerung und Antrieb

| Bauteil | Anzahl | Stand |
| --- | ---: | --- |
| Raspberry Pi 3 B+ | 1 | Vorhanden |
| Touchdisplay | 1 | Vorhanden, Modell/Auflösung noch dokumentieren |
| BLD-510B Motorcontroller | 1 | RS485/Modbus, Testbetrieb |
| Motor mit ggf. Getriebe | 1 | Modell, Leistung und Übersetzung ergänzen |
| RS485-Schnittstelle | Offen | Modell und Anschluss ergänzen |
| Inkrementalencoder | 1 | ASIN B08QS2JCF6; A/B, kein Z-Signal laut Anschlussbeschreibung; 600 PPR zu prüfen |
| Logikpegelwandler | 1 | Vorhanden, Typ und Anschluss zu prüfen |

## Mechanik

| Bauteil | Anzahl | Stand |
| --- | ---: | --- |
| Fächer | 8 | Geplante Standardanzahl, später konfigurierbar |
| Türen | 1 oder 2 | Bei zwei Türen nebeneinander; Mechanik und Öffnungen noch auszulegen |
| Rollenketten 08B-1 | 2 | Länge und Befestigung klären |
| Kettenräder | Offen | Ca. 60 Zähne laut bisheriger Planung |
| Achsen | Offen | Ca. 15 mm Durchmesser geplant |
| Lager, Fachaufhängungen, Rahmen und Befestigungen | Offen | Maße und Tragfähigkeit klären |

## Versorgung und Sicherheit

| Bauteil | Anzahl | Stand |
| --- | ---: | --- |
| Netzteile, Leitungen, Sicherungen | Offen | Technische Auslegung und Dimensionierung |
| Referenzsensor | 1 | KY-024 Hall-Modul geplant; alternativ potentialfreier Reedkontakt |
| Referenzmagnet | 1 | Neodym, 10 × 3 mm geplant; Schaltabstand und Befestigung testen |
| Türkontakte | 1 oder 2 | Vorhandene Reedkontakte, je Tür einer; Kontaktfunktion prüfen |
| Unabhängige Abschaltung und Eingriff-/Quetschschutz | Offen | Erforderlich, Auslegung und Prüfung stehen aus |

Vorgesehene GPIO-Belegung siehe [Referenzfahrt](REFERENCE_HOMING.md).

Hersteller, Artikelnummern, Bezugsquellen, Stückpreise und endgültige Mengen werden nach der technischen Festlegung ergänzt.
