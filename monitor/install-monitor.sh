#!/bin/bash
# install-monitor.sh - install lorachat-rxd, the passive monitor, on a Debian 13
# machine or container.
#   Usage (as root, from the repository):  monitor/install-monitor.sh <IP of the OpenWebRX+ host>
#   Needs lorarx on the PATH or in /usr/local/bin (see README, "lorarx").
#   Pages: :80 landing, :8081 map, :8082 chat. IQ in: TCP 5127. Data: /var/lib/lorachat.
# Safe to run again for an update: an existing /etc/default/lorachat-rxd is kept.
set -eu
cd "$(dirname "$0")"
if [ "$(id -u)" != 0 ]; then echo "Run as root"; exit 1; fi
ALLOW=${1:-}
if [ ! -f /etc/default/lorachat-rxd ] && [ -z "$ALLOW" ]; then
    echo "Usage: $0 <IP of the OpenWebRX+ host running iq-push>"; exit 1
fi
if ! command -v lorarx >/dev/null && [ ! -x /usr/local/bin/lorarx ]; then
    echo "lorarx not found: copy /usr/bin/lorarx from the OpenWebRX+ host to /usr/local/bin/ (see README)"; exit 1
fi
apt-get update -q
apt-get install -y -q python3-aiohttp python3-numpy python3-scipy python3-serial
mkdir -p /opt/lorachat-sdr-monitor/web
install -m 755 lorachat_rxd.py /opt/lorachat-sdr-monitor/lorachat_rxd.py
install -m 644 lorachatd.py /opt/lorachat-sdr-monitor/lorachatd.py
install -m 644 web/*.html web/*.js /opt/lorachat-sdr-monitor/web/
if [ ! -f /etc/default/lorachat-rxd ]; then
    sed "s/@ALLOW@/$ALLOW/" lorachat-rxd.default > /etc/default/lorachat-rxd
    echo "Created /etc/default/lorachat-rxd (IQ allowed from $ALLOW)"
elif [ -n "$ALLOW" ]; then
    sed -i "s/^LORACHAT_IQ_ALLOW=.*/LORACHAT_IQ_ALLOW=$ALLOW/" /etc/default/lorachat-rxd
    echo "Updated LORACHAT_IQ_ALLOW=$ALLOW in /etc/default/lorachat-rxd"
fi
install -m 644 lorachat-rxd.service /etc/systemd/system/lorachat-rxd.service
systemctl daemon-reload
systemctl enable lorachat-rxd
systemctl restart lorachat-rxd
sleep 2
systemctl --no-pager --lines=6 status lorachat-rxd || true
echo "Pages: http://<this host>/ (landing), :8081 (map), :8082 (chat)"
