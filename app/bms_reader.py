import logging

import serial

from pace_protocol import (CID2_ALARM, CID2_ANALOG, ProtocolError, build_frame, parse_alarm,
                          parse_analog, parse_frame)

log = logging.getLogger(__name__)


class BmsReader:
    def __init__(self, name: str, device: str, baud: int = 9600, address: int = 1, timeout: float = 2.0):
        self.name = name
        self.device = device
        self.baud = baud
        self.address = address
        self.timeout = timeout
        self._ser = None

    def _open(self):
        if self._ser is None or not self._ser.is_open:
            self._ser = serial.Serial(self.device, self.baud, timeout=self.timeout)

    def close(self):
        if self._ser is not None:
            try:
                self._ser.close()
            finally:
                self._ser = None

    def _query(self, cid2: int) -> bytes:
        self._ser.reset_input_buffer()
        self._ser.write(build_frame(self.address, cid2, f"{self.address:02X}"))
        raw = self._ser.read_until(b"\r")
        if not raw.endswith(b"\r"):
            raise ProtocolError("timeout waiting for response")
        _, rtn, info = parse_frame(raw)
        if rtn != 0:
            raise ProtocolError(f"BMS returned error code {rtn:02X}")
        return info

    def read(self) -> dict:
        try:
            self._open()
            data = parse_analog(self._query(CID2_ANALOG))
            try:
                data.update(parse_alarm(self._query(CID2_ALARM)))
            except (ProtocolError, IndexError, ValueError) as exc:
                log.debug("%s: alarm read failed: %s", self.name, exc)
            return data
        except (serial.SerialException, OSError, ProtocolError, ValueError):
            self.close()
            raise
