#!/bin/sh
# Bring the dorm Wi-Fi back when it has lost IPv4 and nothing else will.
#
# The fault, traced 2026-09-27 after three outages in one afternoon (13:09,
# 16:02, 16:35): Venus sits on a 5 GHz access point, its background scan tries
# a 6 GHz one where 802.1X fails at once, it falls back, the first
# re-authentication times out, and the rejoin comes back **without a DHCPv4
# lease**. The router advertisements still hand out IPv6 addresses, so with
# `ipv4.may-fail yes` NetworkManager called the connection healthy and never
# asked again: no IPv4, no default route, no tailnet, no Kai from a phone - for
# 23 minutes the first time, until someone ran `nmcli con up` by hand.
#
# Two settings on the connection fix the cause (see docs/network.md, *The
# Wi-Fi loses its lease*):
#
#     802-11-wireless.band a     5 GHz only - no more doomed roams to 6 GHz
#     ipv4.may-fail no           a rejoin without IPv4 is a failed connection,
#                                which NetworkManager retries by itself
#
# This is the backstop for the case those miss. It asks one question - is
# there an IPv4 default route on the Wi-Fi? - and, after two misses in a row
# (so a normal roam, which heals in seconds, is left alone), reactivates the
# connection: exactly what fixed it by hand, each time.
#
# A user unit, not a system one: `nmcli` may control the network as this user
# (polkit `network-control` and `settings.modify.system` are `yes`), so nothing
# here needs root and the script can run from the checkout.
#
#     install -D -m 755 deploy/kai-wifi-watchdog.sh ~/.local/bin/kai-wifi-watchdog.sh
#     cp deploy/kai-wifi-watchdog.{service,timer} ~/.config/systemd/user/
#     systemctl --user daemon-reload
#     systemctl --user enable --now kai-wifi-watchdog.timer
#
# Exits 0 on every path, like kai-ollama-watchdog.sh: a timer that fails every
# minute while the dorm network is genuinely down is an alarm nobody can act
# on. When it acts, it says so through `logger -t kai-wifi-watchdog`.

set -u

CONNECTION="${KAI_WIFI_CONNECTION:-RESNET-PROTECTED}"
DEVICE="${KAI_WIFI_DEVICE:-wlp90s0}"
STATE="${KAI_WIFI_STATE:-${XDG_RUNTIME_DIR:-/tmp}/kai-wifi-watchdog}"
MISSES_BEFORE_ACTING=2
COOLDOWN_S=300   # a reconnect takes ~10 s; give NetworkManager room to finish
NOW="${KAI_WIFI_NOW:-$(date +%s)}"

mkdir -p "$STATE"

say() { logger -t kai-wifi-watchdog "$*"; }

# Healthy: an IPv4 default route on the Wi-Fi. Reset the count and go.
if [ -n "$(ip -4 route show default dev "$DEVICE" 2>/dev/null)" ]; then
    rm -f "$STATE/misses"
    exit 0
fi

# Mid-activation is NetworkManager's own retry at work; do not trample it.
# `nmcli -t` prints e.g. "GENERAL.STATE:70 (connecting (getting IP configuration))".
code=$(nmcli -t -f GENERAL.STATE device show "$DEVICE" 2>/dev/null \
    | sed -n 's/^GENERAL.STATE:\([0-9]*\).*/\1/p')
if [ -n "$code" ] && [ "$code" -ge 40 ] && [ "$code" -lt 100 ]; then
    exit 0
fi

misses=$(cat "$STATE/misses" 2>/dev/null || echo 0)
misses=$((misses + 1))
echo "$misses" > "$STATE/misses"
[ "$misses" -lt "$MISSES_BEFORE_ACTING" ] && exit 0

last=$(cat "$STATE/acted" 2>/dev/null || echo 0)
if [ $((NOW - last)) -lt "$COOLDOWN_S" ]; then
    exit 0
fi

echo "$NOW" > "$STATE/acted"
rm -f "$STATE/misses"
say "no IPv4 default route on $DEVICE for $misses checks (device state ${code:-unknown}); reactivating $CONNECTION"
if nmcli connection up "$CONNECTION" >/dev/null 2>&1; then
    say "reactivated $CONNECTION"
else
    say "could not reactivate $CONNECTION; will try again after ${COOLDOWN_S}s"
fi
exit 0
