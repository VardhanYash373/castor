import os
import time
import logging
import threading

from src import config, db

log = logging.getLogger("castor.cleanup")

MISSING_GRACE = 60

_started = False
_lock = threading.Lock()


def _remove(path):
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        log.warning("could not remove %s", path)
        return False


def _sweep(folder, cutoff, keep):
    removed = 0
    try:
        entries = list(os.scandir(folder))
    except FileNotFoundError:
        return 0
    for entry in entries:
        if not entry.is_file(follow_symlinks=False) or entry.name in keep:
            continue
        try:
            if entry.stat().st_mtime < cutoff and _remove(entry.path):
                removed += 1
        except FileNotFoundError:
            continue
    return removed


def purge(now=None):
    now = time.time() if now is None else now
    stats = {
        "expired": 0,
        "missing": 0,
        "orphans": 0,
        "uploads": 0,
        "rate_windows": 0,
        "records": 0,
    }

    for row in db.expired_files(now):
        _remove(os.path.join(config.SIGNED_FOLDER, row["filename"]))
        db.delete_file(row["id"])
        stats["expired"] += 1

    known = set()
    for row in db.all_files():
        path = os.path.join(config.SIGNED_FOLDER, row["filename"])
        if os.path.exists(path) or now - row["created_at"] <= MISSING_GRACE:
            known.add(row["filename"])
        else:
            db.delete_file(row["id"])
            stats["missing"] += 1

    stats["orphans"] = _sweep(config.SIGNED_FOLDER, now - config.ORPHAN_GRACE, known)
    stats["uploads"] = _sweep(config.UPLOAD_FOLDER, now - config.UPLOAD_MAX_AGE, set())
    stats["rate_windows"] = db.purge_rate_limits(int(now) - 3600)

    if config.RECORD_DAYS > 0:
        stats["records"] = db.purge_records(now - config.RECORD_DAYS * 86400)

    if any(stats.values()):
        log.info("cleanup: %s", stats)
    return stats


def start_background(interval=None):
    global _started
    with _lock:
        if _started:
            return False
        _started = True

    wait = config.CLEANUP_INTERVAL if interval is None else interval

    def loop():
        while True:
            try:
                purge()
            except Exception:
                log.exception("cleanup failed")
            time.sleep(wait)

    threading.Thread(target=loop, daemon=True, name="castor-cleanup").start()
    return True


if __name__ == "__main__":
    db.init_db()
    print(purge())
