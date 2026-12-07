# Third-party notices

## lorarx (dxlAPRS) - not included

The LoRa demodulation is done by `lorarx` from the dxlAPRS toolchain by
Christian Rabler (OE5DXL), <https://github.com/oe5hpm/dxlAPRS>, licensed
GPL-2.0-or-later. It is **not included** in this repository. lorachat-rxd only
starts it as a separate program and talks to it through pipes (IQ samples in,
JSON lines out). Install it yourself as described in the README: the
OpenWebRX+ package `dxlaprs-lora` ships it as `/usr/bin/lorarx`, or build it
from the dxlAPRS sources.

## lorachat (same author)

`monitor/lorachatd.py`, `monitor/web/map.html` and `monitor/web/textsize.js`
are copies from the author's lorachat project,
<https://github.com/fotografm/lorachat> (MIT, same author). `lorachatd.py` is
kept unchanged so it can be updated by copying; lorachat-rxd imports its packet
decoder, log, GPX and map functions.

## Packet format: CardputerZero Cap-LoRa-1262

The on-air chat format (nickname marker byte, optional reply reference with a
32-bit FNV-1a hash, text limits) and the radio settings come from
<https://github.com/CardputerZero/Cap-LoRa-1262> (version 1.0.4, MIT License,
Copyright (c) 2026 M5Stack CardputerZero Community), by way of lorachat. No
source file from that project is included.

## OpenWebRX+

iq-push reads the IQ stream of OpenWebRX+'s `rtl_connector` (owrx_connector,
GPL-3.0) over its local TCP data port. Nothing from OpenWebRX+ or
owrx_connector is included or modified.

## Not included, installed separately

The monitor uses these packages from the distribution (not included): aiohttp
(Apache-2.0), NumPy (BSD-3-Clause), SciPy (BSD-3-Clause), pyserial
(BSD-3-Clause, only because lorachatd.py imports it).

The map page loads Leaflet 1.9.4 (BSD-2-Clause) from cdnjs in the browser and
shows map tiles from OpenStreetMap (data (c) OpenStreetMap contributors, ODbL;
attribution shown on the map). Neither is included.

### lorarx/lorarx-sf12-stall-fix.patch

A patch to `lorarx.c` (source of 2026-09-25 from
<http://oe5dxl.hamspirit.at:8025/aprs/c/>) that fixes SF12 decoding stopping
after a few hours. As a modification of lorarx it is licensed
**GPL-2.0-or-later**, like lorarx itself, not under this project's MIT
License. It contains only the changed lines; lorarx itself is still not
included.

