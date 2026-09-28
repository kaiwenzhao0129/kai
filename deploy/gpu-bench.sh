#!/usr/bin/env bash
# What the 3080 is doing for Kai, measured: the chat model's speed and
# placement, VRAM, and the voice's realtime factor. Run it before and after
# anything that touches the card - an Ollama setting, a context size, another
# GPU tenant - and compare.
#
#     ./deploy/gpu-bench.sh             # safe: measures the running state
#     ./deploy/gpu-bench.sh --reload    # also unloads and reloads the chat model
#
# The default run changes nothing. It generates against the chat model at the
# context it is *already loaded with* (read from /api/ps), so it cannot trigger
# a reload. `--reload` is the test that matters before adding a GPU tenant: it
# reproduces a reboot, where the chat model loads *after* whatever else is on
# the card. On 2026-09-28 that is the case that failed - qwen3:14b fitted beside
# GPT-SoVITS while already resident (74.5 tok/s) and, reloaded, split onto the
# CPU at 26.7 tok/s with nothing erroring. It costs ~7 s of chat while it runs.
set -euo pipefail

OLLAMA="${OLLAMA:-http://127.0.0.1:11434}"
SOVITS="${SOVITS:-http://127.0.0.1:9880}"
MODEL="${MODEL:-qwen3:14b}"
RELOAD=0
[ "${1:-}" = "--reload" ] && RELOAD=1

echo "==> Ollama settings (flash attention + q8_0 KV are what make 16k context fast)"
docker inspect ollama --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null \
    | grep -E '^OLLAMA_(FLASH_ATTENTION|KV_CACHE_TYPE|KEEP_ALIVE)=' | sed 's/^/    /' \
    || echo "    (cannot inspect the ollama container)"

echo "==> VRAM"
nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader | sed 's/^/    used, total: /'
nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader | sed 's/^/    process /'

python3 - "$OLLAMA" "$SOVITS" "$MODEL" "$RELOAD" <<'PY'
import io, json, sys, time, urllib.request, wave

ollama, sovits, model, reload = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"


def call(url, body=None, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def placement():
    for m in json.loads(call(f"{ollama}/api/ps"))["models"]:
        if m["name"] == model:
            return m
    return None


def report(label):
    m = placement()
    if m is None:
        print(f"==> {label}: {model} is not loaded")
        return None
    share = m["size_vram"] / m["size"]
    flag = "" if share >= 0.999 else "   <-- NOT fully on the GPU: expect a fraction of the speed"
    print(f"==> {label}: {model} ctx {m.get('context_length')}, "
          f"{m['size_vram'] / 2**30:.2f} of {m['size'] / 2**30:.2f} GiB on the GPU ({share:.0%}){flag}")
    return m


def speed(ctx):
    rates = []
    for _ in range(3):
        r = json.loads(call(f"{ollama}/api/generate", {
            "model": model, "prompt": "Write three sentences about tea. /no_think",
            "stream": False, "think": False,
            "options": {"num_ctx": ctx, "num_predict": 120, "temperature": 0},
        }))
        rates.append(r["eval_count"] / (r["eval_duration"] / 1e9))
    print(f"    chat: {', '.join(f'{x:.1f}' for x in rates)} tok/s")


m = report("chat model")
if m is None:
    sys.exit(1)
ctx = m.get("context_length") or 16384
speed(ctx)

if reload:
    print("==> reloading the chat model, as a reboot would")
    call(f"{ollama}/api/generate", {"model": model, "keep_alive": 0})
    time.sleep(3)
    t = time.monotonic()
    call(f"{ollama}/api/generate", {"model": model, "prompt": "hi /no_think", "stream": False,
                                   "think": False, "keep_alive": -1,
                                   "options": {"num_ctx": ctx, "num_predict": 1}})
    print(f"    reloaded in {time.monotonic() - t:.1f}s")
    report("after reload")
    speed(ctx)

print("==> voice (GPT-SoVITS)")
try:
    call(f"{sovits}/", {"text": "Warm up.", "text_language": "en"})
    total_audio = total_time = 0.0
    for line in ("Hello again! I hope your day is going well.",
                 "Morning. Coffee first, then we can talk about that deadline."):
        t = time.monotonic()
        audio = call(f"{sovits}/", {"text": line, "text_language": "en"})
        took = time.monotonic() - t
        with wave.open(io.BytesIO(audio)) as w:
            seconds = w.getnframes() / w.getframerate()
        total_audio += seconds
        total_time += took
        print(f"    {took:.2f}s for {seconds:.2f}s of audio")
    print(f"    voice: {total_audio / total_time:.1f}x realtime")
except Exception as exc:  # noqa: BLE001
    print(f"    not measured: {exc}")
PY
