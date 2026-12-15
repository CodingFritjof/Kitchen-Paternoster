#!/usr/bin/env python3
import time
import RPi.GPIO as GPIO

PIN_A = 17
PIN_B = 27
PIN_Z = 22

GPIO.setwarnings(False)
GPIO.setmode(GPIO.BCM)

GPIO.setup(PIN_A, GPIO.IN, pull_up_down=GPIO.PUD_UP)
GPIO.setup(PIN_B, GPIO.IN, pull_up_down=GPIO.PUD_UP)
GPIO.setup(PIN_Z, GPIO.IN, pull_up_down=GPIO.PUD_UP)

print("Polling A/B/Z mit internen Pull-Ups. Ctrl+C zum Beenden.")
last = None

try:
    while True:
        a = GPIO.input(PIN_A)
        b = GPIO.input(PIN_B)
        z = GPIO.input(PIN_Z)
        cur = (a, b, z)
        if cur != last:
            print(f"A={a} B={b} Z={z}")
            last = cur
        time.sleep(0.002)
finally:
    GPIO.cleanup()