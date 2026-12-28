import os
import time
from contextlib import contextmanager
from pathlib import Path

LOCK_PATH = Path(__file__).resolve().parent / "data" / "keiba_duckdb.lock"

def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False

def _try_cleanup_stale_lock(stale_sec: int = 300) -> None:
    if not LOCK_PATH.exists():
        return
    try:
        age = time.time() - LOCK_PATH.stat().st_mtime
        content = LOCK_PATH.read_text(encoding="utf-8", errors="ignore").strip()
        pid = int(content.split(",")[0]) if content else -1
        # PID が既に終了している、または stale_sec 以上古いロックは削除
        if not _is_pid_alive(pid) or age > stale_sec:
            LOCK_PATH.unlink(missing_ok=True)
    except Exception:
        pass

@contextmanager
def duckdb_lock(owner: str = "job", timeout_sec: int = 120, poll_sec: float = 1.0, stale_sec: int = 300):
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()
    fd = None
    while True:
        try:
            fd = os.open(str(LOCK_PATH), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()},{owner},{int(time.time())}".encode("utf-8"))
            os.close(fd)
            fd = None
            break
        except FileExistsError:
            _try_cleanup_stale_lock(stale_sec=stale_sec)
            if time.time() - start >= timeout_sec:
                raise TimeoutError(f"DuckDB lock timeout ({timeout_sec}s): owner={owner}")
            time.sleep(poll_sec)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
        try:
            if LOCK_PATH.exists():
                content = LOCK_PATH.read_text(encoding="utf-8", errors="ignore").strip()
                if content.startswith(f"{os.getpid()},"):
                    LOCK_PATH.unlink(missing_ok=True)
        except Exception:
            pass
