#!/usr/bin/env bash
set -euo pipefail

PROFILE_FILE="${KAI_KIOSK_ENV:-$HOME/kai/kiosk.env}"
if [[ -f "$PROFILE_FILE" ]]; then
  # This file is a user-owned machine profile, not an untrusted input source.
  set -a
  # shellcheck disable=SC1090
  source "$PROFILE_FILE"
  set +a
fi

URL="${KAI_KIOSK_URL:-https://kaiwen-venus-series.tail046a98.ts.net:8443/}"
BROWSER="${KAI_KIOSK_BROWSER:-firefox}"
OUTPUT="${KAI_DISPLAY_OUTPUT:-}"
MODE="${KAI_DISPLAY_MODE:-}"
ROTATION="${KAI_DISPLAY_ROTATION:-normal}"
QUANTUM="${KAI_PIPEWIRE_QUANTUM:-256}"

if [[ ! "$QUANTUM" =~ ^[0-9]+$ ]] || (( QUANTUM < 64 || QUANTUM > 2048 )); then
  echo "KAI_PIPEWIRE_QUANTUM must be between 64 and 2048" >&2
  exit 2
fi
export PIPEWIRE_LATENCY="${QUANTUM}/48000"
export PULSE_LATENCY_MSEC="${PULSE_LATENCY_MSEC:-30}"

if [[ -n "${WAYLAND_DISPLAY:-}" ]] && command -v wlr-randr >/dev/null 2>&1; then
  if [[ -z "$OUTPUT" ]]; then
    OUTPUT="$(wlr-randr | awk 'NF && $1 !~ /^Modes:/ && $1 !~ /^\(/ {print $1; exit}')"
  fi
  if [[ -n "$OUTPUT" ]]; then
    args=(--output "$OUTPUT")
    [[ -z "$MODE" ]] || args+=(--mode "$MODE")
    [[ "$ROTATION" == normal ]] || args+=(--transform "$ROTATION")
    wlr-randr "${args[@]}" || echo "could not configure Wayland output $OUTPUT" >&2
  fi
elif command -v xrandr >/dev/null 2>&1; then
  if [[ -z "$OUTPUT" ]]; then
    OUTPUT="$(xrandr --query | awk '/ connected primary/{print $1; found=1; exit} / connected/{fallback=$1} END{if (!found && fallback) print fallback}')"
  fi
  if [[ -n "$OUTPUT" ]]; then
    args=(--output "$OUTPUT")
    [[ -z "$MODE" ]] || args+=(--mode "$MODE")
    [[ "$ROTATION" == normal ]] || args+=(--rotate "$ROTATION")
    xrandr "${args[@]}" || echo "could not configure X11 output $OUTPUT" >&2
  fi
fi

if [[ -n "${KAI_AUDIO_SOURCE_MATCH:-}" || -n "${KAI_AUDIO_SINK_MATCH:-}" ]]; then
  "$(dirname "$0")/kai-audio-route.py" || echo "audio route selection failed; keeping current defaults" >&2
fi

case "$BROWSER" in
  firefox)
    command -v firefox >/dev/null
    # Firefox on Venus is installed as a Snap. Snap confinement allows the
    # browser to write its own profile under ~/snap/firefox/common, but not
    # arbitrary hidden directories such as ~/.local/share/kai. Keep an
    # override for non-Snap installs and custom deployments.
    if [[ -n "${KAI_FIREFOX_PROFILE:-}" ]]; then
      profile="$KAI_FIREFOX_PROFILE"
    elif [[ -d "$HOME/snap/firefox/common/.mozilla/firefox" ]]; then
      profile="$HOME/snap/firefox/common/.mozilla/firefox/kai-kiosk-profile"
    else
      profile="$HOME/.local/share/kai/firefox-kiosk-profile"
    fi
    mkdir -p "$profile"
    cat > "$profile/user.js" <<'PREFS'
user_pref("layers.acceleration.force-enabled", true);
user_pref("gfx.webrender.all", true);
user_pref("webgl.force-enabled", true);
user_pref("media.ffmpeg.vaapi.enabled", true);
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("browser.fullscreen.autohide", true);
user_pref("toolkit.cosmeticAnimations.enabled", false);
PREFS
    if [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
      export MOZ_ENABLE_WAYLAND="${MOZ_ENABLE_WAYLAND:-1}"
    else
      export MOZ_ENABLE_WAYLAND="${MOZ_ENABLE_WAYLAND:-0}"
    fi
    export DRI_PRIME="${DRI_PRIME:-0}"
    export MOZ_WEBRENDER="${MOZ_WEBRENDER:-1}"
    exec firefox --kiosk --new-instance --profile "$profile" "$URL"
    ;;
  chromium|chromium-browser|google-chrome)
    browser_bin="$(command -v "$BROWSER")"
    exec "$browser_bin" --kiosk --ozone-platform-hint=auto --use-gl=egl \
      --enable-gpu-rasterization --enable-zero-copy --enable-webgl "$URL"
    ;;
  *)
    echo "Unsupported KAI_KIOSK_BROWSER: $BROWSER (use firefox or chromium)" >&2
    exit 2
    ;;
esac
