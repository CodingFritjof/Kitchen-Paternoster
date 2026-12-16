# Referenzfahrt – Vorbereitung und erster Test

[Projektübersicht](../README.md) · [Startanleitung](../Paternoster.Console/README.md)

Ziel: einen eindeutigen Nullpunkt am Fachumlauf finden und die Encoder-Counts
relativ zu dieser Marke anzeigen. Die reale automatische Fachwahl und
Türfreigabe bleiben bis zur mechanischen Kalibrierung gesperrt.

## Anschlüsse beim Pi 3 B+

Vorschlag für die noch freien BCM-GPIOs (vor Anschluss mit dem tatsächlichen
Aufbau abgleichen):

| Signal | BCM | Physischer Pin |
| --- | ---: | ---: |
| Encoder A (vorhanden, Pegelwandler) | 17 | 11 |
| Encoder B (vorhanden, Pegelwandler) | 27 | 13 |
| Referenzsensor, KY-024 DO oder Reedkontakt | 23 | 16 |
| Tür 1, Reedkontakt | 24 | 18 |
| Tür 2, optionaler Reedkontakt | 25 | 22 |
| 3,3 V | – | 1 |
| Masse | – | 6 |

- Einen Magneten am bewegten Fachumlauf, genau eine Marke pro vollständigem
  Umlauf. Den Sensor fest am Rahmen montieren. Die Marke muss auch während
  des Nachlaufs erfasst bleiben. Nicht am schnell drehenden Motor als
  Ersatz für die absolute Fachreferenz anbringen.
- KY-024 **mit 3,3 V versorgen**, gemeinsame Masse, DO (nicht AO) verwenden.
  Vor Anschluss prüfen, dass DO sicher im 0–3,3-V-Bereich bleibt, und
  Schaltschwelle am Modul einstellen. Standard: Magnet = LOW; bei umgekehrter
  Logik `--reference-active-high` verwenden. Bei abweichendem Modul geeignete
  Pegelanpassung vorsehen. Raspberry-Pi-GPIO ist nicht 5-V-tolerant.
- Für einen **potentialfreien** Reedkontakt: zwischen GPIO und GND. Die Software
  aktiviert den Pull-up. Ein Türkontakt muss bei physisch geschlossener Tür
  elektrisch geschlossen (LOW) sein; offene Tür/unterbrochene Leitung ergibt HIGH.
  Keine Spannung aus einer Garagensteuerung einspeisen. Je Tür ein Kontakt.
- Encoder Z ist standardmäßig deaktiviert. A/B-Polarität und Counts zunächst
  prüfen; 600 PPR × 4 ist derzeit lediglich die Annahme für die RPM-Anzeige.
- Magnete gegen Ablösen sichern und kleine Neodym-Magnete von Kindern fernhalten.

## 1. Ohne Motor die Sensoren prüfen

Pi mit vorhandener Python-venv, Motorantrieb unabhängig abgeschaltet lassen:

```bash
cd ~/paternoster
source .venv/bin/activate
python3 Paternoster.Console/reference_inputs.py
```

Der Test meldet nur Zustandsänderungen. Magnet vor den Sensor halten, entfernen,
Türkontakte einzeln betätigen. Bei zwei Türen `--door-gpios 24 25` ergänzen.
Der Sensor muss mit Magnet True und ohne Magnet False anzeigen. Jede Tür muss
einzeln beim Öffnen auf False wechseln, auch beim Abziehen ihrer Leitung.
Ctrl+C beendet das Skript; es importiert keinen Motortreiber.

## 2. Ohne Pi die Referenzfahrt ausprobieren

```bash
python3 Paternoster.Console/simulator.py --unreferenced
# zweites Terminal:
PATERNOSTER_MODE=simulation dotnet run --project Paternoster.UI
```

Unter **Status** auf **Referenzfahrt starten** drücken. Die Anzeige zeigt Suche,
Magnet, Türen, Stillstand, Nullpunkt und relativen Encoderwert. Danach ist die
simulierte Fachwahl wieder möglich. Globaler STOP bricht die Suche ab.
`--missing-reference` simuliert stattdessen einen fehlenden Magneten und führt
zur Zeit-/Weggrenze. Ohne diese Optionen startet der Simulator weiterhin im
bekannten Demo-Zustand mit Fach 1.

## 3. Hardware-Backend vorbereiten

Ohne Freigabe startet das Hardware-Backend mit STOP und aktiver Diagnostik,
aber ohne Fahrmöglichkeit. Für einen **entkoppelten, beaufsichtigten Motorprüfstand**
(kein eingebauter Schrank, keine Referenzfahrt) gibt es ausdrücklich `--bench`.
Nicht gleichzeitig zwei Backends oder andere Motor-/GPIO-Testskripte ausführen.

```bash
python3 Paternoster.Console/paternoster_testbench_backend.py
```

Die UI zeigt unter Status live Referenzsensor und Türkontakte. Vor einem
Fahrversuch müssen Encoderbewegung, Vorzeichen, antriebsseitige
Übertragung, realer Fahrweg und Stoppverhalten unabhängig vermessen sein.
Die Suchstrecke (maximale Encoder-Counts über einen vollständigen Umlauf
plus begründete Reserve, innerhalb der mechanisch zulässigen Grenze)
lässt sich **nicht** aus den acht Fächern oder dem derzeitigen Demo-Modell ableiten.

Erst nach diesen Prüfungen sowie unabhängig wirksamer Abschaltung,
Quetschschutz und beaufsichtigter Inbetriebnahme den Referenzmodus explizit
freigeben. `MAX_COUNTS` muss zuvor auf den gemessenen zulässigen Wert gesetzt sein:

```bash
python3 Paternoster.Console/paternoster_testbench_backend.py \
    --enable-homing --home-max-counts "$MAX_COUNTS" --home-timeout 120
```

Optionen: `--home-direction forward|reverse`, `--encoder-sign 1|-1`,
`--reference-gpio 23`, `--reference-active-high`,
`--door-gpios 24 25` (bei zwei Türen). Türanzahl muss mit **Status →
Einstellungen** übereinstimmen. Änderungen der Türanzahl erfordern einen
Backend-Neustart mit passenden GPIOs. Die Software-Suchgrenzen gelten nicht
als sicherheitsgerichtete Weg-/Zeitbegrenzung.

## Ablauf

1. Nur bei geschlossen gemeldeten Türen, stabilen Eingängen, gesundem Treiber
   und gemessenem Stillstand starten.
2. Ist der Magnet bereits erkannt, ihn zunächst verlassen. In derselben
   Richtung weitersuchen (ein vollständiger Umlauf kann erforderlich sein).
3. Langsam suchen (Hardware: Raw 1 aus bisherigem Messbereich, Sollwert
   nicht als garantierte reale Geschwindigkeit verstehen).
4. Bei stabil erkannter Marke den Encoderwert erfassen und STOP auslösen.
   Stillstand und weiter erkannte Marke prüfen; dann den erfassten Wert
   als Ursprung verwenden. Relative Counts können wegen Nachlauf von null
   abweichen. Wiederholgenauigkeit später an realer Mechanik messen.
5. Abbruch bei Türöffnung, falscher Encoder-Richtung, fehlender Bewegung,
   Treiber-/Lesefehler, Zeit-/Fahrweggrenze, zu hoher gemeldeter Drehzahl,
   nicht bestätigtem Stillstand oder Überschreiten der Marke. STOP löscht
   eine laufende Referenzfahrt. Neustart verwirft den Hardware-Nullpunkt.

**Grenze des Prototyps:** GPIO, Encoder, BLD-510B, Magnetbreite und
Bremsweg sind noch nicht am echten Aufbau validiert. Abtastung und
Modbus-Kommunikation sind nicht echtzeit- oder sicherheitsgerichtet:
Schaltflanken können verpasst werden, die Erfassungszone der Marke muss hinreichend
breit sein, und ein Kommunikationsfehler kann die Software-Abschaltung
verhindern. Reedkontakte und Software-STOP sind kein Not-Aus, kein
garantierter Quetschschutz und keine Türverriegelung. Kein Betrieb mit
Personen im Gefahrenbereich.

Weitere technische Informationen:
[Raspberry Pi GPIO](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html),
[lgpio](https://github.com/joan2937/lg).
