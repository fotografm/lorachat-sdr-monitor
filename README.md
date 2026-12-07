# lorachat-sdr-monitor

**Passive monitor for the CardputerZero LoRa chat app, using an RTL-SDR and OpenWebRX+.**

It listens to the channel used by the built-in **"LoRa" app on the M5Stack
CardputerZero** (Cap LoRa-1262, EU_868 settings: 869.525 MHz, 125 kHz, SF12,
sync word 0x34). It shows the chat in a web browser, plots the GPS position
beacons on a map, and writes daily logs and GPX files. It can also show every
other LoRa frame it hears on that channel. It never transmits.

It doesn't need its own radio. It takes a copy of the IQ samples from an
RTL-SDR that OpenWebRX+ is already running, and decodes them itself with
`lorarx`. OpenWebRX+'s own LoRa decoders aren't used and keep working as before.

This is the receive-only companion of
[lorachat](https://github.com/fotografm/lorachat), which has the CardputerZero
GPS app, the Heltec V3 firmware and the two-way `lorachatd` service. The pages,
log files and GPX files use the same formats as `lorachatd`.

> **Disclaimer:** use this repository entirely at your own risk. The author
> cannot be held responsible for any damage or loss, including to your SDR,
> OpenWebRX+ installation or computers. See [Disclaimer](#13-disclaimer).

---

## Contents

1. [How it works](#1-how-it-works)
2. [What you see](#2-what-you-see)
3. [What you need](#3-what-you-need)
4. [Install](#4-install)
5. [Configuration](#5-configuration)
6. [Decoding details](#6-decoding-details)
7. [Data files](#7-data-files)
8. [Load and bandwidth](#8-load-and-bandwidth)
9. [Limitations](#9-limitations)
10. [Troubleshooting](#10-troubleshooting)
11. [Repository layout](#11-repository-layout)
12. [Licence](#12-licence)
13. [Disclaimer](#13-disclaimer)

---

## 1. How it works

```
 OpenWebRX+ host (RTL-SDR, 2 MS/s around 869.5 MHz)
 ┌──────────────────────────────────────────────┐
 │ rtl_connector ──► OpenWebRX+ (unchanged)     │
 │       │ data port (127.0.0.1, read-only)     │
 │       ▼                                      │
 │   iq-push ── complex float32, 16 MB/s ───────┼──► TCP 5127
 └──────────────────────────────────────────────┘        │
                                                         ▼
 Monitor host (Debian 13 machine or container)
 ┌──────────────────────────────────────────────────────────────┐
 │ lorachat-rxd                                                 │
 │   shift 869.525 MHz to 0 Hz, low-pass, decimate to 250 kS/s  │
 │   ──► lorarx (125 kHz, SF7-12, normal + inverted, any sync)  │
 │   ──► classify: M5 chat / other frame / noise                │
 │   ──► log, GPX, web pages :80 landing  :8082 chat  :8081 map │
 └──────────────────────────────────────────────────────────────┘
```

- **iq-push** runs on the OpenWebRX+ host. It finds OpenWebRX+'s running
  `rtl_connector`, reads its local data port and forwards the raw samples to
  one or more monitor hosts.
  - It never touches the control port, so it can't retune the SDR or change
    its gain or profile.
  - Each destination has its own queue. A slow or absent destination only
    loses its own data. It never slows down OpenWebRX+ or the other
    destinations.
- **lorachat-rxd** runs on the monitor host. It accepts the stream (only from
  the IP addresses you allow) and cuts out the 125 kHz channel. One `lorarx`
  process decodes every spreading factor, then lorachat-rxd decides what each
  frame is and serves the web pages.

## 2. What you see

**Landing page** (`http://<monitor>/`): the clock, buttons for Chat and Map,
whether the SDR feed is up, and counters.

**Chat page** (`http://<monitor>:8082/`): read-only, with no message box.

```
sdrmon lorachat  LoRa simple chat, receive only (sdrmon)        [M5 chat only]
── 2026-12-03 ──
#1   09:09:32 <walker> hello from the cardputer
     SNR 6.5 dB  level -31.2 dB  SF12  -0.4 kHz
#2   09:11:40 <walker> !pos 52.52001,13.40502 a34 s9 v4 [map]
     SNR 4.0 dB  level -33.0 dB  SF12  -0.4 kHz
-- 869.525 125k RX only -- SDR feed OK -- M5 2 other 14 CRC bad 3 noise 812 --
 Receive only. M5 chat only: frames in the M5 LoRa app format (sync 0x34, CRC ok).
```

- Replies show the message they answer (`re #1 walker: ...`), as in the M5 app.
- `!pos` messages get a `[map]` link that opens the map at that point.
- The button at the top right switches between:
  - **M5 chat only**: only frames in the M5 LoRa app format.
  - **All frames**: every frame decoded on the channel, shown in grey with
    its size, sync word (with a hint for known ones), coding rate, CRC status,
    the payload as text and hex, SNR, SF and frequency offset.

  The setting is remembered per browser. All frames are logged either way,
  so the button only changes what you see.

```
     09:12:03 ? 4 B  sync 0x12 (Reticulum/MeshCore/private)  CR4/5  CRC ok
     7@..
     37 40 00 00
     SNR -12.0 dB  level -43.1 dB  SF8  -8.5 kHz
```

**Map page** (`http://<monitor>:8081/`): this is the lorachat map.
- Every sender of `!pos` beacons gets a track, with the newest point
  labelled.
- You can pick the day, download the GPX files, use **Fit** to zoom to all
  tracks, and use **Delete track** (with a confirmation box) to remove one
  day's positions and GPX files.
- The map background comes from OpenStreetMap, so the browser needs internet
  access. The positions themselves are stored on the monitor host.

Every page shows the monitor's host name first, in big green, and the page
headings end with it in brackets.

## 3. What you need

- **An RTL-SDR running in OpenWebRX+.**
  - The OpenWebRX+ profile must run at **exactly 2.0 MS/s**, with 869.525 MHz
    inside the band. A centre frequency of 869.500 MHz is a good choice.
  - Some RTL-SDR setups decode badly at 2.048 or 2.4 MS/s, so 2.0 is a
    sensible choice anyway.
  - The SDR must be **on that profile** while you monitor (see
    [Limitations](#9-limitations)).
  - An outdoor 868 MHz antenna helps a lot: an RTL-SDR is a few dB less
    sensitive than the SX1262 in the Cardputer's Cap.
- **A monitor host:** a Debian 13 machine, VM or LXC container with 2 cores
  and 1 GB RAM. It can be the OpenWebRX+ host itself.
- **`lorarx`** from the dxlAPRS toolchain (GPL-2.0-or-later, not included,
  see below).
- **A network between the two** that can carry 16 MB/s (128 Mbit/s) per
  monitor. Gigabit LAN, or a VM and container on the same Proxmox host, is
  fine. Wi-Fi isn't a good idea.

## 4. Install

Download the repository as a tarball onto both hosts, for example:

```
wget https://github.com/fotografm/lorachat-sdr-monitor/archive/refs/heads/main.tar.gz -O lsm.tgz
tar xzf lsm.tgz && cd lorachat-sdr-monitor-main
```

### 4.1 lorarx on the monitor host

> **⚠ Stock lorarx stops decoding SF12 after a few hours.** The lorarx in
> the OpenWebRX+ package `dxlaprs-lora`, and the upstream source of
> 2026-09-25, have a bug: after typically 3-6 hours the SF12 demodulator
> stops for good. The process keeps running and SF7-SF11 keep decoding, so
> nothing looks wrong, but CardputerZero messages and beacons (SF12) are no
> longer received. A restart only helps for a few more hours. **Build the
> patched lorarx below** instead of copying the stock binary.

**Patched lorarx (recommended).** Build it on the monitor host (Debian 13,
`apt install gcc wget patch`). The patch is in this repository,
[`lorarx/lorarx-sf12-stall-fix.patch`](lorarx/lorarx-sf12-stall-fix.patch).
From the repository folder:

```
mkdir lrx && cd lrx
for f in lorarx.c loraprotocols.c loraprotocols.h osi.c osi.h osic.c osic.h \
  udp.c udp.h aprsstr.c aprsstr.h tcp.c tcp.h X2C.h mlib.h; do
  wget -q http://oe5dxl.hamspirit.at:8025/aprs/c/$f; done
patch lorarx.c < ../lorarx/lorarx-sf12-stall-fix.patch
gcc -O3 -w -I. -o lorarx lorarx.c loraprotocols.c osi.c osic.c udp.c aprsstr.c tcp.c -lm
install -m 755 lorarx /usr/local/bin/lorarx
```

The source comes from OE5DXL's server, which has the current lorarx; the
GitHub copy (oe5hpm/dxlAPRS) is older and lacks options this monitor uses
(`-j`, `-K`). The patch is against the source of 2026-09-25: if `patch`
reports a failed hunk, upstream has changed, and the two changes below can be
made by hand.

What the patch changes:

- lorarx keeps the filtered samples in a ring buffer of 8192 samples, filled
  about 2048 at a time, and a demodulator waits until "enough" new samples are
  there. For SF12 (4096-sample chirps) the step after the reverse chirps can
  be larger than about 6144 samples: the fill count then wraps past it and the
  wait never ends. That demodulator slot is dead, and once all its collision
  slots have died, SF12 is deaf.
- **Fix A:** the oversized step comes from one branch (the "best of the 2
  reverse chirps") using the raw FFT bin (0…4096) instead of the wrapped
  offset (±2048): it now uses `freqmod()`, as the rest of the code does.
- **Fix B:** the ring buffer is 32768 samples instead of 8192, so even a large
  step can no longer be skipped over.

Tested by replaying a full-night IQ recording in which the stock lorarx went
deaf on SF12: the patched build decoded the whole night (about 700 SF12
frames) without stalling, and it has run on a live monitor since without a
stall.

**Stock lorarx (not recommended).** The OpenWebRX+ host normally already has
it: the package `dxlaprs-lora` installs `/usr/bin/lorarx` (check with
`which lorarx`). Copying it works, but SF12 will stop after a few hours:

```
scp root@<openwebrx-host>:/usr/bin/lorarx /usr/local/bin/lorarx
chmod 755 /usr/local/bin/lorarx
```

### 4.2 The monitor (on the monitor host, as root)

```
monitor/install-monitor.sh <IP of the OpenWebRX+ host>
```

This installs the Python packages (`python3-aiohttp`, `python3-numpy`,
`python3-scipy`, `python3-serial`) and puts the program in
`/opt/lorachat-sdr-monitor/`. It creates `/etc/default/lorachat-rxd` with the
allowed IP, and enables and starts the `lorachat-rxd` service.

The service listens on :80, :8081, :8082 and TCP 5127 (IQ in). If the host
already uses port 80, change `LORACHAT_LANDING_PORT` (see
[Configuration](#5-configuration)).

### 4.3 iq-push (on the OpenWebRX+ host, as root)

```
iq-push/install-iq-push.sh monitor=<IP of the monitor host>:5127
```

- The `monitor=` part is only a name for the log.
- Give several destinations to feed several monitors (or other programs that
  read the same stream), for example
  `install-iq-push.sh a=203.0.113.20:5127 b=203.0.113.21:5127`.
- The service runs as an unprivileged dynamic user with a CPU limit of 25 %.

Within a few seconds the monitor logs `IQ feed connected from <IP>` and the
chat page divider shows `SDR feed OK`.

### 4.4 Update and remove

To update, download the new tarball and run the same install commands again.
An existing `/etc/default/lorachat-rxd` is kept.

To remove the monitor:

```
systemctl disable --now lorachat-rxd
rm -r /opt/lorachat-sdr-monitor /etc/systemd/system/lorachat-rxd.service /etc/default/lorachat-rxd
```

Data stays in `/var/lib/lorachat`. To remove iq-push:

```
systemctl disable --now iq-push
rm /usr/local/bin/iq-push.py /etc/systemd/system/iq-push.service
```

## 5. Configuration

The monitor's settings are in `/etc/default/lorachat-rxd` (edit with
`nano /etc/default/lorachat-rxd`, then `systemctl restart lorachat-rxd`):

| Variable | Default | Meaning |
|---|---|---|
| `LORACHAT_IQ_ALLOW` | (required) | IP address(es) allowed to send IQ, comma separated |
| `LORACHAT_IQ_PORT` | `5127` | TCP port for the IQ stream |
| `LORACHAT_LORARX` | `lorarx` on the PATH, else `/usr/local/bin/lorarx` | path to lorarx |
| `LORACHAT_DATA` | `/var/lib/lorachat` | logs and GPX files |
| `LORACHAT_LANDING_PORT` | `80` | landing page |
| `LORACHAT_CHAT_PORT` | `8082` | chat page |
| `LORACHAT_MAP_PORT` | `8081` | map page |
| `LORACHAT_HOST` | host name up to the first `-` | name shown on the pages |

iq-push's destinations are the arguments in `ExecStart` of
`/etc/systemd/system/iq-push.service`. Run `install-iq-push.sh` again to
change them.

## 6. Decoding details

- **Front end:**
  - The stream must be 2,000,000 samples/s.
  - 869.525 MHz is shifted to 0 Hz, then a 129-tap low-pass filter (flat to
    about ±75 kHz) is applied.
  - The result is decimated by 8 to 250 kS/s.
  - If 869.525 MHz isn't inside the SDR's band, the stream is refused and the
    pages show the reason.
- **Decoder:** one `lorarx` process with a demodulator for each of SF12…SF7
  and SF12…SF7 with inverted chirps (as LoRaWAN downlinks use). Bandwidth is
  125 kHz, and every sync word is accepted. Low data rate optimisation is
  automatic.
- **Duplicates:** the same payload with the same sync word and CRC state
  within 3 s is only counted once.
- **Classification of each frame:**

| Kind | Rule | Shown |
|---|---|---|
| M5 chat (`rx`) | sync 0x34, CRC ok, and the M5 header (`0x80` + nick length, printable nick) | always |
| other | anything else that is not noise | with **All frames** |
| noise | CRC bad or missing **and** SNR below the demodulation limit of its SF | counted only, never logged |

- **Noise limits:** these come from the SX126x datasheet. Below them, a frame
  without a good CRC is almost always the decoder locking onto noise. Without
  this filter, SF7/8 alone produced about 110,000 junk lines a day.

| SF | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|
| SNR limit (dB) | −7.5 | −10 | −12.5 | −15 | −17.5 | −20 |

- **M5 decoding:**
  - The nick, the reply reference (`0x1D` + 8 hex digits, the FNV-1a hash of
    the message being answered) and the text are decoded exactly as by the
    M5 app and lorachat.
  - `!pos LAT,LON a<alt> s<sats> v<km/h>` messages become map points.
- **Sync word hints** on the page: 0x34 is the M5 app and also public
  LoRaWAN; 0x12 is Reticulum, MeshCore and other private networks; 0x2B is
  Meshtastic. Note that Meshtastic's EU default (869.525 MHz, 250 kHz) uses a
  different bandwidth and is not decoded here.
- **Signal values:**
  - SNR comes from lorarx.
  - "level" is relative to the SDR's full scale (dB, not dBm), because an
    RTL-SDR isn't calibrated.
  - The frequency offset (`afc`) is useful for spotting the SDR's ppm error.

## 7. Data files

The data is in `/var/lib/lorachat/`, in the same layout as lorachat's
`lorachatd`:

- **`log/YYYY-MM-DD.jsonl`:** one JSON object per frame, local date.
  - Every line has `ts`, `date`, `time`, `snr`, `level`, `sf`, `cr`, `sync`,
    `crc` (1 ok, 0 bad, −1 none), `inv` (inverted chirps) and `off_hz`.
  - `kind: "rx"`: an M5 chat message, with `nick`, `text` and `id` (FNV-1a
    of the text, as the M5 app uses for replies). It may also have `reply`
    and `reply_to`, and `pos` (`lat`, `lon`, `alt`, `sats`, `kmh`) for
    position beacons.
  - `kind: "other"`: any other frame, with `len`, `hex` (up to 256 bytes) and
    `text` (printable characters, the rest shown as dots).
- **`gpx/YYYY-MM-DD_<nick>.gpx`:** one GPX track per sender per day. It is
  rewritten whenever a position from that sender arrives.

The chat page loads the last 400 chat messages and the last 400 other frames
from these logs when it opens.

## 8. Load and bandwidth

These figures were measured with OpenWebRX+ 1.2.125, an RTL-SDR at 2.0 MS/s
and a 2-core Debian 13 LXC container:

| What | Load |
|---|---|
| iq-push on the OpenWebRX+ host | about 2 % of one core in total with two destinations |
| Network | 16 MB/s (128 Mbit/s) per destination |
| lorachat-rxd + lorarx on the monitor | about 10 % of one core, about 120 MB RAM |
| Log size | depends on the channel; mostly short "other" frames, a few MB a day |

## 9. Limitations

- **OpenWebRX+ profile changes aren't detected.** iq-push reports the
  connector's start-up tuning. If someone switches OpenWebRX+ to another
  profile later, the connector is retuned through its control port, and the
  monitor keeps decoding a channel that is no longer there. Keep the SDR on
  the 869.5 MHz profile, or restart iq-push after a change.
- **Sensitivity:** an RTL-SDR (8-bit, higher noise figure) hears a little
  less than the SX1262 in the Cap or a Heltec V3. A good outdoor antenna more
  than makes up for it.
- **Frequency error:** LoRa tolerates a few kHz, so an uncalibrated RTL-SDR
  is normally fine. The `off_hz` value shows the error.
- **Collisions:** two frames on top of each other may both be lost. lorarx's
  collision detection helps with a weak frame inside a strong one.
- **Receive only:** to take part in the chat, use the CardputerZero app or a
  Heltec V3 from [lorachat](https://github.com/fotografm/lorachat).

## 10. Troubleshooting

| Symptom | Check |
|---|---|
| Divider says `SDR FEED DOWN` | `journalctl -u iq-push -n 20` on the OpenWebRX+ host: is OpenWebRX+ running (iq-push waits for `rtl_connector`)? Is the destination right? Then `journalctl -u lorachat-rxd -n 20` on the monitor: `refused IQ connection from …` means `LORACHAT_IQ_ALLOW` is wrong. |
| `unexpected sample rate` | The OpenWebRX+ profile isn't 2.0 MS/s. |
| `869.525 MHz is outside the SDR band` | The profile's centre frequency is more than about 900 kHz away. |
| iq-push logs `dropped N MB` for a destination | That monitor or the network is too slow, or the monitor is down. |
| Divider shows `decoder dropped` | The monitor's CPU is too slow for lorarx. |
| No M5 messages, but "other" frames arrive | Nobody is sending, or they are out of range. Try a message or a position beacon from the CardputerZero nearby. |
| Service won't start: `lorarx not found` | See [4.1](#41-lorarx-on-the-monitor-host). |
| SF12 frames (M5 messages, beacons, LoRaWAN downlinks) stop after some hours, SF7-11 still arrive | Stock lorarx bug: install the patched lorarx, see [4.1](#41-lorarx-on-the-monitor-host). |

## 11. Repository layout

```
iq-push/
  iq-push.py              read-only IQ tap for OpenWebRX+, several destinations
  iq-push.service         systemd unit (destinations filled in by the installer)
  install-iq-push.sh      installer for the OpenWebRX+ host
monitor/
  lorachat_rxd.py         the monitor: IQ front end, lorarx, classification, web
  lorachatd.py            from lorachat (unchanged): packet format, log, GPX, map API
  lorachat-rxd.service    systemd unit
  lorachat-rxd.default    template for /etc/default/lorachat-rxd
  install-monitor.sh      installer for the monitor host
  web/
    landing.html          :80
    chat.html             :8082, read-only, M5 chat only / All frames button
    map.html              :8081, from lorachat
    textsize.js           page text size control, from lorachat
lorarx/
  lorarx-sf12-stall-fix.patch   fix for the stock lorarx SF12 stall (GPL-2.0-or-later)
```

## 12. Licence

This project is released under the MIT License, see [LICENSE](LICENSE).

`lorarx` (dxlAPRS, GPL-2.0-or-later) is **not** included. It runs as a
separate program. The patch in `lorarx/` changes lorarx and is therefore
GPL-2.0-or-later as well, not MIT. Details of everything this project builds on are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## 13. Disclaimer

This software and documentation are provided "as is", without warranty of any
kind (see also the MIT License). You use, install and run anything from this
repository entirely at your own risk.

The author cannot be held responsible for any damage or loss caused by using
it, including but not limited to:

- an SDR, OpenWebRX+ installation, computer, VM or container that stops
  working or is damaged;
- lost data, settings, logs or GPX files;
- network load from the 16 MB/s IQ stream;
- breaking local rules about receiving and recording radio traffic. You are
  responsible for using it in a way that is legal where you are.

If you are not sure what a step does, don't run it.
