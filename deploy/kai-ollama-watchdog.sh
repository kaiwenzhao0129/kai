#!/bin/sh
# Keep Ollama both running and actually on the GPU.
#
# The original watchdog tested liveness: GPU present, `docker start ollama`.
# That covers a container which never started, and is blind to the failure that
# has now cost the most. On 2026-09-03 this script's predecessor ran every
# sixty seconds for three days beside a container that was up, healthy by every
# measure it took, and serving every request from the CPU at a fortieth of the
# speed. `docker start` on a running container is a no-op, so it did nothing,
# correctly, 4320 times.
#
# So there are two faults, and they need different questions:
#
#     is it running?      -> docker start   (the eGPU-absent-at-boot case)
#     is it on the GPU?   -> docker restart (the cgroup-invalidation case)
#
# The second is the nvidia-container-toolkit losing a container's device cgroup
# while the host driver stays healthy: the device nodes remain visible inside
# the container and access is denied, so `nvidia-smi` there reports
# "Failed to initialize NVML: Unknown Error" while the host is fine. Ollama
# then quietly loads on the CPU. Restarting the container re-runs the prestart
# hook and re-injects the devices.
#
# Install (system units, because Docker is a system service). The script goes
# to /usr/local/bin rather than being run from the checkout: this runs as root,
# and root must not execute a file that a non-root user can edit.
#
#     sudo install -m 755 deploy/kai-ollama-watchdog.sh /usr/local/bin/
#     sudo cp deploy/kai-ollama-watchdog.{service,timer} /etc/systemd/system/
#     sudo systemctl daemon-reload
#     sudo systemctl enable --now kai-ollama-watchdog.timer

set -u

STAMP=/run/kai-ollama-watchdog.last-restart
COOLDOWN=900

# No GPU on the bus. Nothing here can fix that - it is a hardware or
# Thunderbolt question - and a restart would only churn a container that is
# correctly refusing to start. Silent, because a timer that logs an alarm every
# minute about something nobody can action is how real alarms stop being read.
nvidia-smi -L >/dev/null 2>&1 || exit 0

# Fault one: it is not running. Idempotent - a no-op exiting 0 when it is.
docker start ollama >/dev/null 2>&1 || true

# Fault two: it is running on the CPU. `ollama ps` is the only thing that tells
# the truth here; the server's own log claims CUDA even while serving from the
# CPU, which is what made this invisible for three days.
loaded=$(docker exec ollama ollama ps 2>/dev/null) || exit 0
echo "$loaded" | grep -q "100% CPU" || exit 0

# ...but only when the GPU is idle. A model that genuinely does not fit falls
# back to the CPU for a reason no restart will change, and restarting it every
# minute for ever is worse than the fallback. An idle card underneath a CPU
# fallback means the fallback is spurious.
#
# This also has to leave a *partial* spill alone. With qwen3:14b at a 16384
# context taking 10 GB of 12, embeddinggemma lands at "91%/9% CPU/GPU" - which
# does not match "100% CPU", and the card is busy, so both tests say no. That
# is a capacity problem for a human to decide about, not a fault to restart.
if [ "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | wc -l)" -ne 0 ]
then
    exit 0
fi

# A restart that did not help must not become a restart loop. If the next check
# a minute later still sees the CPU, something else is wrong and hammering the
# container will not find it.
now=$(date +%s)
if [ -f "$STAMP" ]; then
    last=$(cat "$STAMP" 2>/dev/null || echo 0)
    if [ $((now - last)) -lt "$COOLDOWN" ]; then
        exit 0
    fi
fi
echo "$now" > "$STAMP" 2>/dev/null || true

logger -t kai-ollama-watchdog "ollama is on the CPU with an idle GPU; restarting"
docker restart ollama >/dev/null 2>&1 || true
