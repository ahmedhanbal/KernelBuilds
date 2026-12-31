#!/usr/bin/python3
"""Copy droidian-camera and give its lens buttons proper names.

The labels are in a compressed QML file inside the program. The new file is
written into the space of the old one, so nothing else in the program moves.

Usage: camera-names.py SOURCE TARGET
"""
import os
import struct
import sys
import zlib

# Camera numbers of the API 33 vendor. Others keep the name of the app.
NAMES = '["Main","Front","Wide","Macro","Depth"]'
OLD = ('text: " " + settings.cameras[model.cameraId].resolution + "MP"'
       ' + backCamSelect.getSpaces(numDigits) + pos')
NEW = ('text: " " + (' + NAMES + '[model.cameraId] || pos) + "  "'
       ' + settings.cameras[model.cameraId].resolution + "MP"')

# Do not explain the timer after every photo.
BANNER = ("property var hideTimerInfo: 0", "property var hideTimerInfo: 1")


def patch(data):
    start = 0
    while (start := data.find(b"\x78", start + 1)) != -1:
        # rcc stores: length of the rest, unpacked size, zlib stream.
        length, size = struct.unpack(">II", data[start - 8:start])
        if not (100 < length < 1 << 20 and size < 1 << 20):
            continue
        end = start + length - 4
        try:
            text = zlib.decompress(data[start:end]).decode()
        except (zlib.error, UnicodeDecodeError):
            continue
        if len(text.encode()) != size or text.count(OLD) != 1:
            continue
        text = text.replace(OLD, NEW).replace(*BANNER)
        lines = text.split("\n")
        # Comment lines and indentation make room for the longer label.
        text = "\n".join(line.strip() for line in lines
                         if not line.strip().startswith("//"))
        packed = zlib.compress(text.encode(), 9)
        if len(packed) > end - start:
            raise SystemExit("The new file does not fit")
        header = struct.pack(">II", len(packed) + 4, len(text.encode()))
        filler = bytes(end - start - len(packed))
        return data[:start - 8] + header + packed + filler + data[end:]
    raise SystemExit("The lens labels were not found")


with open(sys.argv[1], "rb") as handle:
    result = patch(handle.read())
os.makedirs(os.path.dirname(sys.argv[2]), exist_ok=True)
temporary = sys.argv[2] + ".new"
with open(temporary, "wb") as handle:
    handle.write(result)
os.chmod(temporary, 0o755)
os.replace(temporary, sys.argv[2])
