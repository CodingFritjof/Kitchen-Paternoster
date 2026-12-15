# Console und Hardware-Simulation

Vom Repository-Wurzelverzeichnis in zwei Terminals:
```sh
python3 Paternoster.Console/simulator.py
```
```sh
cd Paternoster.UI
dotnet run
```
Die UI muss aus dem Projektverzeichnis gestartet werden, damit ihre relativen JSON-Pfade auf tmp/Console und tmp/Ui zeigen. Nur den Testbench verwenden: Home, Manual und Status sind noch Platzhalter (#3). Simulator und realen Kern niemals gleichzeitig auf denselben Pfaden betreiben.

Tests: cd Paternoster.Console && python3 -m unittest -v

Keine GPIO-, Modbus- oder sonstigen Python-Pakete erforderlich. Der Simulator verwendet alle 21 gemessenen Low-range-Punkte vom 11.03.2026 (out_rpm_sw), simuliert Rampen, Richtung, signed Encoder-RPM, 2400 Counts/Umdrehung (Annahme), Stop und Bremsen. Kein Z-Kanal. High-range-Messung 24800–32992 zeigt ein Plateau um 21 RPM; der ungemessene Zwischenbereich wird nicht interpoliert. Raw >20 und RPM >21.04 werden abgelehnt. Rampendynamik ist modelliert, nicht gemessen. Fault-Werte der CSV sind nicht als Normalzustand übernommen; optionaler JSON-Befehl simulate_fault. Kein physikalisches Lastmodell.

## Import des realen Kerns
Die sieben Originaldateien aus Console.zip gehören in dieses Verzeichnis; Messdaten unter data/. Der zuletzt bearbeitete Backend-Einstieg ist paternoster_testbench_backend.py. Noch offene Befunde: gpio_claim_input statt gpio_claim_alert, Z standardmäßig aktiviert, Port-Erkennung beim Import, absolute Pi-Pfade, alte Befehlsdatei kann beim Start ausgeführt werden, Status nach Shutdown nicht eindeutig offline. Hardwareänderungen separat testen (#1, #2, #3).
