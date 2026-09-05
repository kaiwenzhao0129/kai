#!/usr/bin/env bash
# Back up Kai's runtime data to the 1.8 TB disk at /srv/ai.
#
# ~/kai/data holds SQLite databases that the running backend keeps open in WAL
# mode -- roughly ten file descriptors on memory.db at any moment. Copying those
# files with cp or rsync while the service is writing yields a torn database
# that restores as corrupt, so every .db goes through SQLite's own backup API,
# which is designed to run against a live writer.
#
# GitHub is the source of truth for code. This is the source of truth for
# everything git deliberately does not carry: runtime state, databases, secrets.
set -euo pipefail

SRC=${KAI_BACKUP_SRC:-$HOME/kai/data}
DEST=${KAI_BACKUP_DEST:-/srv/ai/backups}
KEEP=${KAI_BACKUP_KEEP:-14}

[ -d "$SRC" ] || { echo "no such data directory: $SRC" >&2; exit 1; }

# Refuse to write the backup onto the same filesystem as the data it protects.
#
# This is the whole point of the check. /srv/ai is an ordinary directory on the
# root NVMe whenever the 1.8 TB disk is not mounted, so without this the backup
# would run, report success, and file the copy on the very disk it exists to
# survive the loss of. That mount was silently absent for six days in Aug-Sep
# 2026 and nothing noticed. Compare devices rather than checking one hardcoded
# mountpoint, so the guard still holds if DEST is ever pointed somewhere else.
#
# Checked against the nearest existing ancestor, before mkdir, so a missing
# mount does not get papered over by creating the directory we are testing for.
probe=$DEST
while [ ! -e "$probe" ]; do probe=$(dirname "$probe"); done
if [ "$(stat -c %d "$probe")" = "$(stat -c %d "$SRC")" ]; then
    echo "refusing to back up: $DEST is on the same filesystem as $SRC" >&2
    echo "  the 1.8 TB disk is probably not mounted" >&2
    echo "  fix: sudo systemctl start srv-ai.mount" >&2
    exit 1
fi

mkdir -p "$DEST"

stamp=$(date +%Y%m%d-%H%M%S)
work=$(mktemp -d "${DEST}/.tmp-${stamp}.XXXXXX")
trap 'rm -rf "$work"' EXIT

shopt -s nullglob

# Databases: snapshot through the backup API, then verify the copy rather than
# trusting that it worked.
for db in "$SRC"/*.db; do
    python3 - "$db" "$work/$(basename "$db")" <<'PY'
import sqlite3, sys

src, dst = sys.argv[1], sys.argv[2]
source = sqlite3.connect(src, timeout=30)
target = sqlite3.connect(dst)
with target:
    source.backup(target)
verdict = target.execute("PRAGMA integrity_check").fetchone()[0]
source.close()
target.close()
if verdict != "ok":
    sys.exit(f"integrity check failed for {src}: {verdict}")
PY
    echo "  snapshot $(basename "$db")"
done

# Anything else in the data directory. The -wal and -shm sidecars are skipped on
# purpose: they are folded into the snapshot above, and copying them alongside a
# consistent .db would only invite a restore that replays a mismatched log.
for f in "$SRC"/*; do
    case "$f" in
        *.db|*.db-wal|*.db-shm) continue ;;
    esac
    [ -e "$f" ] && cp -a "$f" "$work/"
done

archive="${DEST}/kai-data-${stamp}.tar.gz"
tar -czf "$archive" -C "$work" .
tar -tzf "$archive" >/dev/null   # a backup that cannot be listed is not a backup

echo "wrote $archive ($(du -h "$archive" | cut -f1))"

# Retention. Keep the newest KEEP archives; the disk is 1.8 TB and these are
# measured in megabytes, so this bounds clutter rather than disk usage.
mapfile -t stale < <(ls -1t "${DEST}"/kai-data-*.tar.gz 2>/dev/null | tail -n +$((KEEP + 1)))
for old in "${stale[@]}"; do
    rm -f "$old"
    echo "  pruned $(basename "$old")"
done
