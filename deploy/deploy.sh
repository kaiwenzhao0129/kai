#!/usr/bin/env bash
# Pull the tested version from GitHub and reinstall it.
#
# Code is edited in ~/kai/repos/kai and pushed to GitHub; this host only ever
# runs what has been pushed. Do not edit files under ~/kai/app directly - the
# next deploy will overwrite them.
set -euo pipefail

APP=~/kai/app
cd "$APP"

if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "refusing to deploy: ~/kai/app has local modifications" >&2
    git status --short >&2
    exit 1
fi

echo "==> pulling"
git pull --ff-only

echo "==> installing"
.venv/bin/python -m pip install -q -e ".[dev]"

echo "==> tests"
case "${KAI_TEST_SCOPE:-full}" in
    full)
        .venv/bin/python -m pytest -q
        ;;
    phase13-16)
        # Explicit rollout gate for the accumulated local Phase 13–16 work.
        # The default above remains the complete repository suite.
        .venv/bin/python -m pytest -q \
            tests/test_backend_avatar.py tests/test_backend_console.py \
            tests/test_backend_home.py tests/test_backend_login.py \
            tests/test_backend_memory.py tests/test_backend_voice.py \
            tests/test_camera_validator.py tests/test_config.py \
            tests/test_console_health_states.py tests/test_console_noticed.py \
            tests/test_context.py tests/test_gesture_poses.py \
            tests/test_grounding.py tests/test_hand_gestures.py \
            tests/test_health_knows_the_checks.py tests/test_home_health.py \
            tests/test_home_history.py tests/test_home_splitter.py \
            tests/test_home_voice_queue.py tests/test_memory.py \
            tests/test_memory_continuity.py tests/test_mood_voice.py \
            tests/test_observability.py tests/test_phase16.py \
            tests/test_router.py tests/test_tasks.py tests/test_voice.py
        ;;
    phase18)
        # Focused Linux gate for the console, scoped reasoning, and preserved
        # camera/vision/auth behavior before the running backend is restarted.
        .venv/bin/python -m pytest -q \
            tests/test_phase18.py tests/test_phase17.py \
            tests/test_backend_console.py tests/test_console_noticed.py \
            tests/test_backend_login.py tests/test_backend_vision.py \
            tests/test_camera_validator.py tests/test_config.py \
            tests/test_router.py tests/test_auth.py tests/test_home_history.py
        ;;
    *)
        echo "unknown KAI_TEST_SCOPE: ${KAI_TEST_SCOPE}" >&2
        exit 2
        ;;
esac

# Restart the running backend so a code change actually takes effect. Without
# this, `pip install -e` updates the files on disk but the long-running process
# keeps the old modules in memory, and "deployed" prints for code that is not
# live - which is exactly how a node-present fix looked deployed on 2026-09-24
# while the backend still ran the old check. Editable-install alone is not a
# deploy for anything the backend has already imported.
#
# Only restart if it is actually running: a deploy should not start a service
# that was deliberately stopped. The wait is because the unit cannot bind until
# tailscale0 has an address, so a slow-Wi-Fi boot shows as a few retries.
echo "==> restarting kai-backend"
if systemctl --user is-active --quiet kai-backend.service; then
    systemctl --user restart kai-backend.service
    for _ in $(seq 1 30); do
        systemctl --user is-active --quiet kai-backend.service && break
        sleep 1
    done
    state=$(systemctl --user is-active kai-backend.service || true)
    echo "    kai-backend: ${state}"
    if [ "${state}" != "active" ]; then
        echo "    WARNING: backend did not come back active - check" \
             "'journalctl --user -u kai-backend'" >&2
    fi

    # Warm the model so the first real message is not a cold reload. A restart
    # drops qwen3:14b from the 3080, and reloading it costs ~10s on the request
    # path - which lands on whoever sends the first message, i.e. exactly the
    # person testing the deploy, who then reports "still laggy". One throwaway
    # turn loads the chat model at the backend's own context size and warms the
    # recall embedder up front. Best effort: a warm-up that fails or times out
    # must never fail the deploy, and it records nothing (no conversation_id).
    if [ "${state}" = "active" ] && [ "${KAI_SKIP_WARMUP:-0}" != "1" ]; then
        echo "==> warming the model"
        base="http://100.68.170.10:8765"
        # systemd says "active" the moment the process starts; the port opens a
        # second or two later. Poll quietly (-s without -S): a refused
        # connection here is the expected answer, not an error, and printing it
        # made every deploy look like the warm-up had failed (2026-09-28).
        healthy=""
        for _ in $(seq 1 60); do
            code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "${base}/health" || true)
            if [ "${code}" = "200" ]; then healthy=1; break; fi
            sleep 1
        done
        token=$(grep -E '^KAI_AUTH_TOKEN=' .env | cut -d= -f2- || true)
        if [ -z "${healthy}" ]; then
            echo "    backend not answering /health after 60s; skipping warm-up" >&2
        elif [ -n "${token}" ]; then
            if curl -sS --max-time 90 -o /dev/null \
                -H "Authorization: Bearer ${token}" \
                -H "Content-Type: application/json" \
                -d '{"prompt":"warm up","history":[],"use_tools":false,"recall":true}' \
                "${base}/chat"; then
                echo "    model warm"
            else
                echo "    warm-up skipped (non-fatal)"
            fi
            # And her voice: loading Piper costs ~0.9 s on the first sentence,
            # which otherwise lands as a pause before the first thing she says.
            # GPT-SoVITS pays ~12 s on its first sentence, hence the minute.
            # A host with no voice answers 501, which is fine and says so.
            code=$(curl -sS --max-time 60 -o /dev/null -w '%{http_code}' \
                -H "Authorization: Bearer ${token}" \
                -H "Content-Type: application/json" \
                -d '{"text":"Ready."}' \
                "${base}/speech/say" || true)
            case "${code}" in
                200) echo "    voice warm" ;;
                501) echo "    no voice on this host" ;;
                *) echo "    voice warm-up skipped (non-fatal, ${code})" ;;
            esac
        else
            echo "    no token in .env; skipping warm-up"
        fi
    elif [ "${KAI_SKIP_WARMUP:-0}" = "1" ]; then
        echo "    model and voice warm-up skipped by KAI_SKIP_WARMUP"
    fi
else
    echo "    kai-backend is not running; left as-is (start it yourself if intended)"
fi

# Keep a gzip sibling next to each avatar model so the backend can serve it
# pre-compressed (a VRM is mostly zero-ish morph deltas and gzips ~4x; see
# _AvatarStaticFiles). Idempotent: only (re)compress when the .gz is missing or
# older than its .vrm. Models live outside the repo, under KAI_AVATAR_DIR.
avatar_dir=$(grep -E '^KAI_AVATAR_DIR=' .env 2>/dev/null | cut -d= -f2- || true)
avatar_dir=${avatar_dir:-$HOME/kai/avatar}
avatar_dir=${avatar_dir/#\~/$HOME}
if [ -d "${avatar_dir}/avatars" ]; then
    echo "==> compressing avatar models"
    find "${avatar_dir}/avatars" -type f -name '*.vrm' | while read -r vrm; do
        if [ ! -f "${vrm}.gz" ] || [ "${vrm}" -nt "${vrm}.gz" ]; then
            gzip -9 -k -f "${vrm}" && echo "    gz: $(basename "${vrm}")"
        fi
    done
fi

echo "==> deployed $(git log --oneline -1)"
