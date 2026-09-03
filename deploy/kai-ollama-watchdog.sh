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
SEEN=/run/kai-ollama-watchdog.cpu-since
COOLDOWN=900

# How long the CPU condition must persist before it is believed.
#
# Because a model *load* looks exactly like the fault. Changing num_ctx forces
# a reload, and while that runs `ollama ps` reports the model at 100% CPU with
# nothing yet on the GPU - which is character for character the restart
# condition below. On 2026-09-03 this script did precisely that: it ticked
# mid-load, restarted the container, and killed an in-flight request that had
# been running for 72 seconds.
#
# Two minutes clears any plausible load (7-25 s measured on this host) while
# still fixing a real fallback inside three minutes. Nothing is urgent here:
# the speed check needs two ticks to notice a fallback at all, so a watchdog
# that waits two minutes costs nothing anybody can perceive.
#
# It is the same reasoning as CONSECUTIVE_BELOW_FLOOR in the speed check, for
# the same reason: one observation of a system in motion is not a fault.
CONFIRM=120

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
if ! echo "$loaded" | grep -q "100% CPU"; then
    rm -f "$SEEN"
    exit 0
fi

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
    rm -f "$SEEN"
    exit 0
fi

# Both conditions hold. Believe them only once they have held for a while: see
# CONFIRM. The marker is cleared above the moment either condition lifts, so a
# load that finishes normally leaves nothing behind to accumulate.
now=$(date +%s)
if [ ! -f "$SEEN" ]; then
    echo "$now" > "$SEEN" 2>/dev/null || true
    exit 0
fi
since=$(cat "$SEEN" 2>/dev/null || echo "$now")
if [ $((now - since)) -lt "$CONFIRM" ]; then
    exit 0
fi

# A restart that did not help must not become a restart loop. If the next check
# a minute later still sees the CPU, something else is wrong and hammering the
# container will not find it.
if [ -f "$STAMP" ]; then
    last=$(cat "$STAMP" 2>/dev/null || echo 0)
    if [ $((now - last)) -lt "$COOLDOWN" ]; then
        exit 0
    fi
fi
echo "$now" > "$STAMP" 2>/dev/null || true

logger -t kai-ollama-watchdog "ollama is on the CPU with an idle GPU; restarting"
docker restart ollama >/dev/null 2>&1 || true
