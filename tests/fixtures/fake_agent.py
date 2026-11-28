"""TEST DOUBLE for the Unknown Lab coding agent. Not used outside tests.

It plays the role Claude Code plays on the attic-lab Sprite: read TASK.md in the
workspace and write decode.py. Here the decoder is hard-coded so the Lab's
evaluation, human promotion and re-rescue path can be tested offline.
"""
import sys
from pathlib import Path

DECODER = '''import struct, sys
from pathlib import Path
data = Path(sys.argv[1]).read_bytes()
assert data.startswith(b"ATTIC-NOTE\x1a")
length = struct.unpack_from("<I", data, 12)[0]
text = bytes(b ^ 0x5A for b in data[16:16 + length]).decode("utf-8")
Path(sys.argv[2], "decoded.txt").write_text(text, encoding="utf-8")
'''
GARBAGE = '''import sys
from pathlib import Path
Path(sys.argv[2], "decoded.txt").write_text("\x01\x02 zzzq xxkj", encoding="utf-8")
'''

workspace = Path(sys.argv[1])
assert (workspace / "TASK.md").is_file()
(workspace / "decode.py").write_text(GARBAGE if "--bad" in sys.argv else DECODER, encoding="utf-8")
print("fake agent wrote decode.py")
