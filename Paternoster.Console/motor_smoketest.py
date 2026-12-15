#!/usr/bin/env python3

import time
from pathlib import Path
from pymodbus.client import ModbusSerialClient

PORT = "/dev/serial/by-id/usb-1a86_USB_Single_Serial_5A9A009229-if00"
BAUDRATE = 9600
DEVICE_ID = 1

REG_CONTROL = 0x8000
REG_START_PARAMS = 0x8002
REG_RAMP = 0x8003
REG_MODE_RAW = 0x8004
REG_SPEED_SET = 0x8005
REG_ACTUAL_SPEED = 0x8018
REG_FAULT = 0x801B

BIT_EN = 0x01
BIT_FR = 0x02
BIT_BK = 0x04
BIT_NW = 0x08

KNOWN_GOOD_8002 = 0x1804
KNOWN_GOOD_8004 = 0xAA0F
POLE_PAIRS = 4


def swap_u16(value: int) -> int:
    return ((value & 0xFF) << 8) | ((value >> 8) & 0xFF)


class Driver:
    def __init__(self) -> None:
        self.enabled = False
        self.forward = True
        self.brake = False
        self.communication_mode = True

        self.client = ModbusSerialClient(
            port=PORT,
            baudrate=BAUDRATE,
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=1,
        )

    def connect(self) -> None:
        print(f"Connecting to {PORT} ...")
        if not self.client.connect():
            raise RuntimeError("Verbindung fehlgeschlagen.")
        print("Connection OK")

    def close(self) -> None:
        self.client.close()

    def write_u16(self, address: int, value: int) -> None:
        try:
            result = self.client.write_register(
                address=address,
                value=value,
                device_id=DEVICE_ID,
            )
        except TypeError:
            result = self.client.write_register(
                address=address,
                value=value,
                slave=DEVICE_ID,
            )

        if result.isError():
            raise RuntimeError(f"Write error @0x{address:04X}: {result}")

    def read_u16(self, address: int) -> int:
        try:
            result = self.client.read_holding_registers(
                address=address,
                count=1,
                device_id=DEVICE_ID,
            )
        except TypeError:
            result = self.client.read_holding_registers(
                address=address,
                count=1,
                slave=DEVICE_ID,
            )

        if result.isError():
            raise RuntimeError(f"Read error @0x{address:04X}: {result}")

        return result.registers[0]

    @staticmethod
    def _bytes_to_u16(hi: int, lo: int) -> int:
        return ((hi & 0xFF) << 8) | (lo & 0xFF)

    def build_control(self) -> int:
        flags = 0
        if self.enabled:
            flags |= BIT_EN
        if self.forward:
            flags |= BIT_FR
        if self.brake:
            flags |= BIT_BK
        if self.communication_mode:
            flags |= BIT_NW
        return self._bytes_to_u16(flags, POLE_PAIRS)

    def write_control(self) -> int:
        value = self.build_control()
        self.write_u16(REG_CONTROL, value)
        return value

    def restore_defaults(self) -> None:
        self.write_u16(REG_START_PARAMS, KNOWN_GOOD_8002)
        self.write_u16(REG_MODE_RAW, KNOWN_GOOD_8004)
        print(f"0x8002 = 0x{KNOWN_GOOD_8002:04X}")
        print(f"0x8004 = 0x{KNOWN_GOOD_8004:04X}")

    def set_ramp(self, sec: float = 1.0) -> None:
        tenth = max(1, min(255, int(round(sec * 10))))
        value = self._bytes_to_u16(tenth, tenth)
        self.write_u16(REG_RAMP, value)
        print(f"Ramp = {sec:.1f}s (0x{value:04X})")

    def set_speed_raw(self, raw_value: int) -> None:
        raw_value = max(0, min(65535, int(raw_value)))
        self.write_u16(REG_SPEED_SET, raw_value)
        print(f"wr_8005 = {raw_value}")

    def set_speed_small(self, value: int) -> None:
        # Praktischer kleiner Bereich aus deinen Tests
        self.set_speed_raw(max(0, min(20, int(value))))

    def start(self) -> None:
        self.enabled = True
        self.brake = False
        value = self.write_control()
        time.sleep(0.05)
        self.write_control()
        print(f"START sent, CTRL=0x{value:04X}")

    def stop(self) -> None:
        self.enabled = False
        self.brake = False
        value = self.write_control()
        print(f"STOP sent, CTRL=0x{value:04X}")

    def status(self) -> None:
        ctrl = self.read_u16(REG_CONTROL)
        wr_8005 = self.read_u16(REG_SPEED_SET)
        raw_8018 = self.read_u16(REG_ACTUAL_SPEED)
        raw_8018_sw = swap_u16(raw_8018)
        fault = self.read_u16(REG_FAULT)
        reg8002 = self.read_u16(REG_START_PARAMS)
        reg8004 = self.read_u16(REG_MODE_RAW)

        motor_poles = max(1, (ctrl & 0xFF) * 2)
        motor_rpm_sw = raw_8018_sw * 20.0 / motor_poles
        out_rpm_sw = motor_rpm_sw / 200.0

        print("\n--- STATUS ---")
        print(f"CTRL      : 0x{ctrl:04X}")
        print(f"0x8002    : 0x{reg8002:04X}")
        print(f"0x8004    : 0x{reg8004:04X}")
        print(f"wr_8005   : {wr_8005}")
        print(f"0x8018 raw: {raw_8018}")
        print(f"0x8018 sw : {raw_8018_sw}")
        print(f"out rpm sw: {out_rpm_sw:.3f}")
        print(f"fault     : 0x{fault:04X}")
        print("--------------\n")


def main() -> None:
    if not Path(PORT).exists():
        raise RuntimeError(f"Port nicht gefunden: {PORT}")

    d = Driver()
    d.connect()

    try:
        d.restore_defaults()
        d.set_ramp(1.0)
        d.stop()
        d.status()

        print("Befehle:")
        print("  start")
        print("  stop")
        print("  s <0..20>        kleiner sinnvoller Bereich")
        print("  raw <0..65535>   direkt nach 0x8005")
        print("  p                status")
        print("  q                quit")

        while True:
            cmd = input("> ").strip()
            if not cmd:
                continue

            parts = cmd.split()
            op = parts[0].lower()

            if op == "start":
                d.start()
            elif op == "stop":
                d.stop()
            elif op == "s" and len(parts) == 2:
                d.set_speed_small(int(parts[1]))
            elif op == "raw" and len(parts) == 2:
                d.set_speed_raw(int(parts[1]))
            elif op == "p":
                d.status()
            elif op == "q":
                d.stop()
                break
            else:
                print("Unbekannter Befehl")

    finally:
        d.close()


if __name__ == "__main__":
    main()