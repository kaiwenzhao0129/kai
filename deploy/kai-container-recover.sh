#!/bin/sh
# Put back containers that started before the Tailscale address existed.
#
# Caddy publishes :443 on the tailnet address (TS_BIND). At the dorm the Wi-Fi
# takes ~4 minutes to associate; when dockerd starts containers first, Caddy
# comes up `Up` with NO network attached - every kaiwenlab.com host refuses,
# and ACME renewal fails silently until the certificates expire
# (docs/network.md, *Caddy boots before the tailnet*). `tailscale-online`
# waits 300 s for the address and then lets Docker go anyway, so an outage
# costs Caddy rather than every container. This is the other half, the step
# that doc's item 3 says should be executed rather than described: once the
# address exists, recreate what landed without it.
#
# Two cases, and only once tailscale0 holds an IPv4 address - recreating
# before that would land it broken again:
#
#   running, zero networks, not host/none      `docker compose up -d
#                                               --force-recreate <service>`,
#                                               the fix that worked by hand
#   exited, restart policy, "cannot assign     `docker start` - Docker never
#   requested address"                          retries a failed *start*
#
# A container stopped on purpose matches neither and is left alone.
#
# A user unit, like kai-wifi-watchdog: this user is in the `docker` group, so
# nothing here needs root.
#
#     install -D -m 755 deploy/kai-container-recover.sh ~/.local/bin/kai-container-recover.sh
#     cp deploy/kai-container-recover.{service,timer} ~/.config/systemd/user/
#     systemctl --user daemon-reload
#     systemctl --user enable --now kai-container-recover.timer
#
# Exits 0 on every path. When it acts it says so through
# `logger -t kai-container-recover`. Decisions are pinned in
# tests/test_container_recover.py.

set -u

DEVICE="${KAI_TAILNET_DEVICE:-tailscale0}"

say() { logger -t kai-container-recover "$*"; }

if [ -z "$(ip -4 -o addr show dev "$DEVICE" 2>/dev/null)" ]; then
    exit 0   # no address yet: the next run (two minutes) looks again
fi

label() { docker inspect -f "{{index .Config.Labels \"$2\"}}" "$1" 2>/dev/null; }

recreate() {
    id=$1
    name=$2
    project=$(label "$id" com.docker.compose.project)
    dir=$(label "$id" com.docker.compose.project.working_dir)
    service=$(label "$id" com.docker.compose.service)
    files=$(label "$id" com.docker.compose.project.config_files)
    if [ -n "$project" ] && [ -n "$service" ] && [ -d "$dir" ]; then
        set --
        for f in $(echo "$files" | tr ',' ' '); do set -- "$@" -f "$f"; done
        docker compose -p "$project" --project-directory "$dir" "$@" \
            up -d --force-recreate "$service" >/dev/null 2>&1
    else
        docker restart "$id" >/dev/null 2>&1
    fi
}

for id in $(docker ps -q 2>/dev/null); do
    mode=$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$id" 2>/dev/null)
    case "$mode" in host | none | container:*) continue ;; esac
    [ "$(docker inspect -f '{{len .NetworkSettings.Networks}}' "$id" 2>/dev/null)" = "0" ] || continue
    name=$(docker inspect -f '{{.Name}}' "$id" 2>/dev/null | sed 's#^/##')
    if recreate "$id" "$name"; then
        say "recreated $name: it was up with no network (started before $DEVICE had an address)"
    else
        say "$name is up with no network and could not be recreated; will retry"
    fi
done

for id in $(docker ps -aq --filter status=created --filter status=exited 2>/dev/null); do
    policy=$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$id" 2>/dev/null)
    case "$policy" in unless-stopped | always) ;; *) continue ;; esac
    error=$(docker inspect -f '{{.State.Error}}' "$id" 2>/dev/null)
    case "$error" in *"assign requested address"*) ;; *) continue ;; esac
    name=$(docker inspect -f '{{.Name}}' "$id" 2>/dev/null | sed 's#^/##')
    if docker start "$id" >/dev/null 2>&1; then
        say "started $name, which had failed to bind: $error"
    else
        say "$name still cannot bind; will retry"
    fi
done

exit 0
