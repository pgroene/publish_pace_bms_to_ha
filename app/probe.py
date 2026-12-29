"""Quick check: python probe.py /dev/ttyUSB0 [address] - prints decoded analog values."""
import json
import sys

from bms_reader import BmsReader

dev = sys.argv[1]
addr = int(sys.argv[2]) if len(sys.argv) > 2 else 2
print(json.dumps(BmsReader("probe", dev, address=addr).read(), indent=2))
