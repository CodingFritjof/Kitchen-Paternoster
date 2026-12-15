import tkinter as tk
from tkinter import ttk
import threading
import time

from motor_console import MotorDriver

driver = MotorDriver()
driver.connect()
driver.mode_comm()

root = tk.Tk()
root.title("Paternoster Motor Control")

speed_var = tk.DoubleVar(value=1.0)
ramp_var = tk.DoubleVar(value=1.0)
status_var = tk.StringVar()


def start():
    driver.start()


def stop():
    driver.stop()


def forward():
    driver.forward()


def reverse():
    driver.reverse()


def set_speed():
    driver.set_speed(speed_var.get())


def set_ramp():
    driver.set_ramp(ramp_var.get())


def update_status():

    while True:
        s = driver.status()
        txt = f"RPM: {s['rpm']:.2f}   Fault: {hex(s['fault'])}"
        status_var.set(txt)
        time.sleep(0.5)


frame = ttk.Frame(root, padding=20)
frame.grid()

ttk.Button(frame, text="Start", command=start).grid(row=0, column=0)
ttk.Button(frame, text="Stop", command=stop).grid(row=0, column=1)

ttk.Button(frame, text="Forward", command=forward).grid(row=1, column=0)
ttk.Button(frame, text="Reverse", command=reverse).grid(row=1, column=1)

ttk.Label(frame, text="Speed RPM").grid(row=2, column=0)
ttk.Entry(frame, textvariable=speed_var).grid(row=2, column=1)
ttk.Button(frame, text="Set Speed", command=set_speed).grid(row=2, column=2)

ttk.Label(frame, text="Ramp sec").grid(row=3, column=0)
ttk.Entry(frame, textvariable=ramp_var).grid(row=3, column=1)
ttk.Button(frame, text="Set Ramp", command=set_ramp).grid(row=3, column=2)

ttk.Label(frame, textvariable=status_var).grid(row=4, column=0, columnspan=3)

threading.Thread(target=update_status, daemon=True).start()

root.mainloop()