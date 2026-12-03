#!/usr/bin/python3
"""iq-push: copy OpenWebRX+'s live SDR IQ stream to one or more monitor hosts.

Usage:  iq-push.py [NAME=]HOST:PORT [[NAME=]HOST:PORT ...]
        e.g. iq-push.py monitor=203.0.113.20:5127

Read-only tap on OpenWebRX+'s rtl_connector DATA port (127.0.0.1, port chosen by
OpenWebRX+ at every connector start, so it is looked up each time). The CONTROL port
is never touched - nothing here can retune, change gain or switch profiles.

The connector is served at full speed no matter what the destinations do: a reader
thread drains it, and every destination has its own bounded queue and sender thread.
A slow or absent destination only drops its own chunks (counted) - never
back-pressure onto the connector, which also feeds OpenWebRX+ itself, and never a
stall for the other destinations.

Stream: complex float32 interleaved, as the connector sends it (16 MB/s at 2 MS/s).
Each connection starts with one JSON line: {"rate": ..., "center": ...} from the
connector's command line (its start-up tuning; a later profile switch retunes via
the control port and is NOT seen here).

Copyright (c) 2026 fotografm. MIT License, see LICENSE.
"""

import json
import logging
import queue
import re
import socket
import subprocess
import sys
import threading
import time

DESTS = []                         # filled from the command line: [(name, (host, port))]
CHUNK = 1 << 16
QUEUE_CHUNKS = 256                 # ~1 s at 16 MB/s, per destination

log = logging.getLogger("iq-push")


def connector():
    """(data_port, samplerate, frequency) of the running rtl_connector, or None."""
    out = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if line.startswith("rtl_connector") or "/rtl_connector " in line:
            a = line.split()
            opt = {a[i]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith("-")}
            try:
                return int(opt["-p"]), int(opt.get("-s", 0)), int(opt.get("-f", 0))
            except (KeyError, ValueError):
                return None
    return None


class Dest:
    """One destination: bounded queue + sender thread, drops only its own chunks."""

    def __init__(self, name, addr, pump):
        self.name, self.addr, self.pump = name, addr, pump
        self.q = queue.Queue(QUEUE_CHUNKS)
        self.dropped = 0
        self.sent = 0
        self.last = 0

    def offer(self, d):
        try:
            self.q.put_nowait(d)
        except queue.Full:
            self.dropped += len(d)

    def sender(self):
        while True:
            try:
                s = socket.create_connection(self.addr, timeout=10)
                s.settimeout(10)
            except OSError:
                self._drain()
                time.sleep(5)
                continue
            log.info("%s: connected to %s:%d", self.name, *self.addr)
            sent_meta = None
            try:
                while True:
                    d = self.q.get()
                    meta = self.pump.meta
                    if meta != sent_meta:               # new connector session
                        if not meta:
                            continue
                        s.sendall((json.dumps(meta) + "\n").encode())
                        sent_meta = meta
                    s.sendall(d)
                    self.sent += len(d)
            except OSError as e:
                log.warning("%s link: %s", self.name, e)
            finally:
                s.close()
            time.sleep(2)

    def _drain(self):
        # destination away: keep the queue empty so stale data is not sent later
        try:
            while True:
                self.dropped += len(self.q.get_nowait())
        except queue.Empty:
            pass


class Pump:
    def __init__(self):
        self.meta = None
        self.dests = [Dest(n, a, self) for n, a in DESTS]

    def reader(self):
        while True:
            c = connector()
            if not c:
                time.sleep(5)
                continue
            port, rate, freq = c
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=10)
            except OSError as e:
                log.warning("connector port %d: %s", port, e)
                time.sleep(5)
                continue
            self.meta = {"rate": rate, "center": freq}
            log.info("reading connector port %d (%d S/s at %d Hz)", port, rate, freq)
            try:
                # recv() returns any length; only whole 8-byte complex samples are queued
                # or dropped, or everything after a drop would be misaligned garbage
                carry = b""
                while True:
                    d = s.recv(CHUNK)
                    if not d:
                        break
                    d = carry + d
                    cut = len(d) - len(d) % 8
                    d, carry = d[:cut], d[cut:]
                    for dst in self.dests:
                        dst.offer(d)
            except OSError as e:
                log.warning("connector read: %s", e)
            finally:
                s.close()
            self.meta = None
            time.sleep(2)


def parse_dest(arg):
    name, _, hp = arg.rpartition("=")
    host, _, port = hp.rpartition(":")
    if not host or not port.isdigit():
        raise SystemExit("bad destination %r, expected [NAME=]HOST:PORT" % arg)
    return name or host, (host, int(port))


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    DESTS.extend(parse_dest(a) for a in sys.argv[1:])
    p = Pump()
    threading.Thread(target=p.reader, daemon=True).start()
    for dst in p.dests:
        threading.Thread(target=dst.sender, daemon=True).start()
    while True:
        time.sleep(60)
        if not p.meta:
            continue
        parts = []
        for dst in p.dests:
            parts.append("%s %.1f MB/s, dropped %d MB" % (dst.name, (dst.sent - dst.last) / 60 / 1e6,
                                                         dst.dropped // 1000000))
            dst.last = dst.sent
        log.info("pushing: %s", "; ".join(parts))


if __name__ == "__main__":
    main()
