#!/usr/bin/env python3
"""lorachat-rxd - passive monitor for the CardputerZero "LoRa" chat app, fed by an SDR.

An OpenWebRX+ host runs iq-push, a read-only tap on its RTL-SDR IQ stream, which
connects to TCP 5127 here and sends one JSON line {"rate": ..., "center": ...}
followed by complex float32 IQ at 2 MS/s. We shift 869.525 MHz to 0 Hz, low-pass
and decimate to 250 kS/s and feed lorarx (dxlAPRS, OE5DXL), which decodes LoRa
125 kHz at SF7..12, normal and inverted chirps, any sync word, with or without a
good CRC.

Frames in the M5 LoRa app format (sync 0x34, CRC ok, nick header) are shown as chat
messages, with "!pos" positions going to the map and daily GPX files. Every other
frame is logged as kind "other", so the chat page can show what else is on the
channel (button: M5 chat only / All frames). Frames without a good CRC whose SNR is
below the demodulation limit of their SF are noise: only counted, never logged.

Re-uses lorachatd.py (from the lorachat project, next to this file) for the packet
format, the log, GPX files, the map API and the map page. Nothing is ever transmitted.

Copyright (c) 2026 fotografm. MIT License, see LICENSE.
"""

import asyncio
import base64
import collections
import json
import logging
import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time

import numpy as np
from scipy.signal import firwin, oaconvolve
from aiohttp import web

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lorachatd as lc  # noqa: E402

LISTEN = ("0.0.0.0", int(os.environ.get("LORACHAT_IQ_PORT", "5127")))
# IP address(es) allowed to send IQ (the OpenWebRX+ host running iq-push), comma separated
ALLOW = {a.strip() for a in os.environ.get("LORACHAT_IQ_ALLOW", "").split(",") if a.strip()}
LORARX = os.environ.get("LORACHAT_LORARX") or shutil.which("lorarx") or "/usr/local/bin/lorarx"
FREQ = 869_525_000
IN_RATE = 2_000_000
DECIM = 8
OUT_RATE = IN_RATE // DECIM          # 250 kS/s for one 125 kHz channel
BLOCK = 1 << 18                      # complex input samples per DSP block (~131 ms)
TAPS = firwin(129, 100e3, fs=IN_RATE).astype(np.float32)  # pass +-75 kHz, stop before +-125 kHz
READ_TIMEOUT = 60                    # s of silence = sender gone (no FIN after a hard stop)
SFS = [12, 11, 10, 9, 8, 7, -12, -11, -10, -9, -8, -7]     # negative = inverted chirps
DEDUP_S = 3.0
M5_SYNC = 0x34
# Demodulation limit per SF (SX126x datasheet). A frame without a good CRC below this
# SNR is almost always lorarx locking onto noise: counted as "noise", not logged.
SNR_FLOOR = {5: -2.5, 6: -5.0, 7: -7.5, 8: -10.0, 9: -12.5, 10: -15.0, 11: -17.5, 12: -20.0}

log = logging.getLogger("lorachat-rxd")


# ------------------------------------------------------------------ IQ front end + lorarx


class Decoder:
    """The lorarx process: bounded queue + writer thread, drops its own blocks if slow."""

    def __init__(self, on_json):
        self.q = queue.Queue(32)
        self.dropped = 0
        self.on_json = on_json
        self.args = [LORARX, "-i", "/dev/stdin", "-f", "f32", "-r", str(OUT_RATE), "-o", "0",
                     "-b", "7", "-M", "%.6f" % (FREQ / 1e6), "-j", "/dev/stdout", "-K"]
        for sf in SFS:
            self.args += ["-s", str(sf)]
        self.start()

    def start(self):
        self.proc = subprocess.Popen(self.args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, bufsize=0)
        threading.Thread(target=self._writer, args=(self.proc,), daemon=True).start()
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()

    def feed(self, b):
        try:
            self.q.put_nowait(b)
        except queue.Full:
            self.dropped += 1

    def _writer(self, proc):
        try:
            while proc.poll() is None:
                proc.stdin.write(self.q.get())
        except (BrokenPipeError, OSError):
            pass

    def _reader(self, proc):
        for line in proc.stdout:
            line = line.strip()
            if not line.startswith(b"{"):
                continue
            try:
                self.on_json(json.loads(line))
            except ValueError:
                continue
        log.warning("lorarx exited rc=%s, restarting", proc.wait())
        time.sleep(2)
        self.start()


class Front:
    """Accepts the IQ stream, shifts FREQ to 0 Hz, filters, decimates, feeds the decoder."""

    def __init__(self, decoder):
        self.dec = decoder
        self.connected = False
        self.meta = None
        self.blocks = 0
        self.last_rx = None
        self.error = None

    def serve(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(LISTEN)
        srv.listen(1)
        log.info("IQ listener on %s:%d (allowed: %s)", LISTEN[0], LISTEN[1], ", ".join(sorted(ALLOW)))
        while True:
            c, addr = srv.accept()
            if addr[0] not in ALLOW:
                log.warning("refused IQ connection from %s", addr[0])
                c.close()
                continue
            log.info("IQ feed connected from %s", addr[0])
            c.settimeout(READ_TIMEOUT)
            try:
                self._stream(c)
            except (OSError, ValueError) as e:
                self.error = str(e)
                log.warning("IQ feed: %s", e)
            finally:
                c.close()
                self.connected = False
                log.warning("IQ feed disconnected")

    def _stream(self, c):
        f = c.makefile("rb", buffering=1 << 20)
        self.meta = json.loads(f.readline())
        if self.meta.get("rate") != IN_RATE:
            raise ValueError("unexpected sample rate %s" % self.meta)
        shift = FREQ - self.meta["center"]
        if abs(shift) > IN_RATE / 2 - 100e3:
            raise ValueError("869.525 MHz is outside the SDR band %s" % self.meta)
        self.connected, self.error = True, None
        period = IN_RATE // np.gcd(int(abs(shift)) or IN_RATE, IN_RATE)
        lo = np.exp(-2j * np.pi * shift * np.arange(period) / IN_RATE).astype(np.complex64)
        n = 0
        tail = np.zeros(len(TAPS) - 1, np.complex64)
        phase = 0
        nbytes = BLOCK * 8
        while True:
            raw = f.read(nbytes)
            if len(raw) < nbytes:
                raise OSError("stream ended")
            x = np.frombuffer(raw, np.complex64)
            if not np.isfinite(x).all() or np.abs(x).max() > 100:
                raise ValueError("IQ stream misaligned or corrupt - resyncing")
            x = x * lo[(n + np.arange(BLOCK)) % period]
            n = (n + BLOCK) % period
            xx = np.concatenate((tail, x))
            tail = xx[-(len(TAPS) - 1):]
            y = oaconvolve(xx, TAPS, mode="valid")
            out = y[phase::DECIM]
            phase = (phase - len(y)) % DECIM
            self.dec.feed(out.astype(np.complex64).tobytes())
            self.blocks += 1
            self.last_rx = time.time()


# ------------------------------------------------------------------ the service


def printable(b: bytes) -> str:
    return "".join(chr(c) if 0x20 <= c <= 0x7E else "." for c in b)


class RxService(lc.Service):
    def __init__(self):
        super().__init__()
        self.state = {"rxonly": True, "freq": "869.525", "bw": 125, "feed": False, "feed_err": None,
                      "m5": 0, "other": 0, "crc_bad": 0, "noise": 0, "frames": 0, "dropped": 0,
                      "last_snr": None, "last_level": None, "started": time.time()}
        self.recent = collections.OrderedDict()
        self.front = None

    # called from the lorarx reader thread
    def on_json(self, d):
        self.loop.call_soon_threadsafe(self.handle, d)

    def handle(self, d):
        try:
            payload = base64.b64decode(d.get("payload", ""))
        except ValueError:
            payload = b""
        now = time.time()
        key = (payload, d.get("net"), d.get("crc"))
        last = self.recent.get(key)
        if last and now - last < DEDUP_S:
            return
        self.recent[key] = now
        while len(self.recent) > 500:
            self.recent.popitem(last=False)

        st = self.state
        st["frames"] += 1
        snr, level = d.get("snr"), d.get("level")
        if d.get("crc") != 1:
            floor = SNR_FLOOR.get(abs(d.get("sf") or 0), 0.0)
            if not isinstance(snr, (int, float)) or snr < floor:
                st["noise"] += 1
                return
        st["last_snr"], st["last_level"] = snr, level
        base = {"ts": round(now, 1), "date": lc.today(), "time": time.strftime("%H:%M:%S", time.localtime(now)),
                "snr": snr, "level": level, "sf": d.get("sf"), "cr": d.get("cr"),
                "sync": d.get("net"), "crc": d.get("crc"), "inv": bool(d.get("invers")),
                "off_hz": round(d["afc"]) if isinstance(d.get("afc"), (int, float)) else None}
        if d.get("crc") != 1:
            st["crc_bad"] += 1
        nick, body, reply = lc.decode(payload)
        if d.get("crc") == 1 and d.get("net") == M5_SYNC and nick is not None:
            ev = dict(base, kind="rx", nick=nick, text=lc.clean(body), id="%08X" % lc.fnv1a(body))
            if reply:
                ev["reply"] = reply
                if reply in self.ids:
                    ev["reply_to"] = {"nick": self.ids[reply][0], "text": self.ids[reply][1]}
            pos = lc.parse_pos(ev["text"])
            if pos:
                ev["pos"] = pos
            st["m5"] += 1
        else:
            ev = dict(base, kind="other", len=len(payload), hex=payload[:256].hex(),
                      text=printable(payload[:256]))
            st["other"] += 1
        self.record(ev)

    async def watch_feed(self):
        seen = None
        while True:
            f = self.front
            feed = bool(f and f.connected and f.last_rx and time.time() - f.last_rx < 5)
            err = f.error if f else None
            dropped = self.front.dec.dropped if f else 0
            now = (feed, err, dropped, self.state["noise"])
            if now != seen:
                seen = now
                self.state.update(feed=feed, feed_err=err, dropped=dropped)
                self.broadcast({"type": "state", "state": self.state})
            await asyncio.sleep(5)

    async def chat_ws(self, request):
        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(request)
        self.clients.add(ws)
        history = []
        if request.query.get("history") != "0":
            evs = lc.recent_events(4000)
            m5 = [e for e in evs if e.get("kind") != "other"][-lc.HISTORY:]
            other = [e for e in evs if e.get("kind") == "other"][-lc.HISTORY:]
            history = sorted(m5 + other, key=lambda e: e.get("ts", 0))
        await ws.send_str(json.dumps({"type": "hello", "host": lc.HOST, "state": self.state,
                                      "history": history}, ensure_ascii=False))
        async for _ in ws:                     # receive only: anything sent is ignored
            pass
        self.clients.discard(ws)
        return ws


async def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not ALLOW:
        raise SystemExit("LORACHAT_IQ_ALLOW is not set (IP of the OpenWebRX+ host), see /etc/default/lorachat-rxd")
    if not os.access(LORARX, os.X_OK):
        raise SystemExit("lorarx not found (%s), see README" % LORARX)
    svc = RxService()
    svc.loop = asyncio.get_running_loop()
    svc.front = Front(Decoder(svc.on_json))
    threading.Thread(target=svc.front.serve, daemon=True).start()

    landing = web.Application()
    landing.router.add_get("/", lc.page("landing.html"))
    landing.router.add_get("/textsize.js", lc.textsize)

    chat = web.Application()
    chat.router.add_get("/", lc.page("chat.html"))
    chat.router.add_get("/ws", svc.chat_ws)
    chat.router.add_get("/textsize.js", lc.textsize)

    mapapp = web.Application()
    mapapp.router.add_get("/", lc.page("map.html"))
    mapapp.router.add_get("/api/days", svc.api_days)
    mapapp.router.add_get("/api/positions", svc.api_positions)
    mapapp.router.add_get("/gpx/{name}", svc.gpx_file)
    mapapp.router.add_post("/api/delete_track", svc.api_delete_track)
    mapapp.router.add_get("/textsize.js", lc.textsize)

    for app, port in ((landing, lc.LANDING_PORT), (chat, lc.CHAT_PORT), (mapapp, lc.MAP_PORT)):
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", port).start()
        log.info("listening on :%d", port)

    await svc.watch_feed()


if __name__ == "__main__":
    asyncio.run(main())
