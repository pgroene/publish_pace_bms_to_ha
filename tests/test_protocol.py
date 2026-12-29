import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from pace_protocol import ProtocolError, build_frame, parse_analog, parse_frame  # noqa: E402


def make_response(adr, info: bytes) -> bytes:
    from pace_protocol import _chksum, _lchksum
    h = info.hex().upper()
    lenid = (_lchksum(len(h)) << 12) | len(h)
    body = f"25{adr:02X}4600{lenid:04X}{h}"
    return f"~{body}{_chksum(body):04X}\r".encode()


def analog_info():
    cells = [3300, 3301, 3302, 3299]
    temps = [2981, 2991]
    b = bytes([0, 2, len(cells)]) + struct.pack(">4H", *cells)
    b += bytes([len(temps)]) + struct.pack(">2H", *temps)
    b += struct.pack(">hHH", -250, 13204, 5000) + bytes([3]) + struct.pack(">HH", 10000, 42)
    return b


def test_known_request_frame():
    # Checksum verified by hand: ASCII sum 0x2D2 -> two's complement 0xFD2E
    assert build_frame(2, 0x42, "02") == b"~25024642E00202FD2E\r"


def test_roundtrip_and_analog_decode():
    adr, rtn, info = parse_frame(make_response(2, analog_info()))
    assert (adr, rtn) == (2, 0)
    d = parse_analog(info)
    assert d["voltage"] == 13.204
    assert d["current"] == -2.5
    assert d["soc"] == 50.0
    assert d["cycles"] == 42
    assert d["temperatures"] == [25.0, 26.0]
    assert d["cell_delta"] == 0.003


def test_bad_checksum_rejected():
    raw = bytearray(make_response(2, analog_info()))
    raw[-3] = ord("0") if raw[-3] != ord("0") else ord("1")
    with pytest.raises(ProtocolError):
        parse_frame(bytes(raw))
