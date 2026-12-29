"""Probe: python probe.py <device> [address|scan] [baud] [cid2 hex, default 42; 44 = alarm/status]

Prints the raw response frame and the decoded analog values.
'scan' tries addresses 0-15.
"""
import json
import sys

import serial

from pace_protocol import CID2_ANALOG, ProtocolError, build_frame, parse_analog, parse_frame

dev = sys.argv[1]
arg = sys.argv[2] if len(sys.argv) > 2 else "2"
baud = int(sys.argv[3]) if len(sys.argv) > 3 else 9600
cid2 = int(sys.argv[4], 16) if len(sys.argv) > 4 else CID2_ANALOG
addrs = range(16) if arg == "scan" else [int(arg)]

with serial.Serial(dev, baud, timeout=2) as ser:
    for addr in addrs:
        req = build_frame(addr, cid2, f"{addr:02X}")
        ser.reset_input_buffer()
        ser.write(req)
        raw = ser.read_until(b"\r")
        print(f"addr {addr}: tx={req!r}\n  rx={raw!r}")
        if not raw.endswith(b"\r"):
            continue
        try:
            _, rtn, info = parse_frame(raw)
            print(f"  rtn={rtn:02X} info_len={len(info)} info={info.hex()}")
            if rtn == 0 and cid2 == CID2_ANALOG:
                print(json.dumps(parse_analog(info), indent=2))
        except ProtocolError as exc:
            print(f"  parse error: {exc}")
