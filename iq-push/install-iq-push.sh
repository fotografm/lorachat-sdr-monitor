#!/bin/bash
# install-iq-push.sh - install iq-push on the OpenWebRX+ host (the machine with the RTL-SDR).
#   Usage (as root, from the repository):  iq-push/install-iq-push.sh [NAME=]HOST:PORT [...]
#   e.g.  iq-push/install-iq-push.sh monitor=203.0.113.20:5127
# Read-only: it never touches OpenWebRX+'s settings, tuning or gain. Run again to change
# the destinations.
set -eu
cd "$(dirname "$0")"
if [ "$(id -u)" != 0 ]; then echo "Run as root"; exit 1; fi
[ $# -ge 1 ] || { echo "Usage: $0 [NAME=]HOST:PORT [...]"; exit 1; }
for d in "$@"; do
    [[ "$d" =~ ^([A-Za-z0-9_.-]+=)?[A-Za-z0-9_.-]+:[0-9]+$ ]] || { echo "bad destination: $d"; exit 1; }
done
install -m 755 iq-push.py /usr/local/bin/iq-push.py
sed "s|@DESTS@|$*|" iq-push.service > /etc/systemd/system/iq-push.service
systemctl daemon-reload
systemctl enable iq-push
systemctl restart iq-push
sleep 3
systemctl --no-pager --lines=6 status iq-push || true
