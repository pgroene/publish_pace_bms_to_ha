"""PACE BMS RS232 protocol v25 frame building and parsing."""
import struct

SOI = "~"
EOI = "\r"
VER = 0x25
CID1 = 0x46
CID2_ANALOG = 0x42
CID2_ALARM = 0x44


class ProtocolError(Exception):
    pass


def _lchksum(length: int) -> int:
    s = (length & 0xF) + ((length >> 4) & 0xF) + ((length >> 8) & 0xF)
    return ((~(s % 16)) + 1) & 0xF


def _chksum(body: str) -> int:
    return ((~(sum(body.encode("ascii")) % 65536)) + 1) & 0xFFFF


def build_frame(adr: int, cid2: int, info: str = "") -> bytes:
    length = len(info)
    lenid = (_lchksum(length) << 12) | length
    body = f"{VER:02X}{adr:02X}{CID1:02X}{cid2:02X}{lenid:04X}{info}"
    return f"{SOI}{body}{_chksum(body):04X}{EOI}".encode("ascii")


def parse_frame(raw: bytes) -> tuple[int, int, bytes]:
    """Return (adr, rtn, info_bytes) for a response frame."""
    text = raw.decode("ascii", errors="strict").strip()
    if not text.startswith(SOI) or len(text) < 18:
        raise ProtocolError(f"bad frame: {raw!r}")
    body, chk = text[1:-4], text[-4:]
    if int(chk, 16) != _chksum(body):
        raise ProtocolError("frame checksum mismatch")
    adr = int(body[2:4], 16)
    rtn = int(body[6:8], 16)
    lenid = int(body[8:12], 16)
    length = lenid & 0xFFF
    if (lenid >> 12) != _lchksum(length):
        raise ProtocolError("length checksum mismatch")
    info = body[12:]
    if len(info) != length:
        raise ProtocolError("length mismatch")
    return adr, rtn, bytes.fromhex(info)


def parse_analog(info: bytes) -> dict:
    """Decode the analog-values (CID2 0x42) INFO payload."""
    try:
        pos = 2  # data flag + command group
        n_cells = info[pos]
        pos += 1
        cells = [v / 1000 for v in struct.unpack_from(f">{n_cells}H", info, pos)]
        pos += 2 * n_cells
        n_temps = info[pos]
        pos += 1
        temps = [(t - 2731) / 10 for t in struct.unpack_from(f">{n_temps}H", info, pos)]
        pos += 2 * n_temps
        current, voltage, remain = struct.unpack_from(">hHH", info, pos)
        pos += 6
        pos += 1  # user-defined field count
        total, cycles = struct.unpack_from(">HH", info, pos)
        pos += 4
        extra = info[pos:].hex()
    except (IndexError, struct.error) as exc:
        raise ProtocolError(f"short analog payload: {exc}") from exc

    total_ah = total / 100
    remain_ah = remain / 100
    return {
        "voltage": voltage / 1000,
        "current": current / 100,
        "power": round(voltage / 1000 * current / 100, 1),
        "soc": round(remain_ah / total_ah * 100, 1) if total_ah else None,
        "remaining_capacity": remain_ah,
        "total_capacity": total_ah,
        "cycles": cycles,
        "cell_voltages": cells,
        "cell_min": min(cells) if cells else None,
        "cell_max": max(cells) if cells else None,
        "cell_delta": round(max(cells) - min(cells), 3) if cells else None,
        "temperatures": temps,
        "analog_extra": extra,
    }


def parse_alarm(info: bytes) -> dict:
    """Alarm frame: flag, group, ncells, cell alarms, ntemps, temp alarms,
    3 current/voltage alarms, then status bytes (meaning is firmware specific)."""
    ncells = info[2]
    ntemps = info[3 + ncells]
    alarm_end = 4 + ncells + ntemps + 3
    alarms = info[3:3 + ncells] + info[4 + ncells:4 + ncells + ntemps] + info[alarm_end - 3:alarm_end]
    return {
        "alarm_count": sum(1 for b in alarms if b),
        "cell_alarm_flags": [bool(b) for b in info[3:3 + ncells]],
        "status_flags": info[alarm_end:].hex(),
    }
