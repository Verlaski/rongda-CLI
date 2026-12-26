"""Process-local read windows. No credentials, file paths, clients or disk cache."""

import secrets
from collections import OrderedDict
from dataclasses import dataclass, field
from threading import Lock, Timer
from time import monotonic

WINDOW_CHARS = 1_000_000
MAX_WINDOWS = 4
IDLE_SECONDS = 300


@dataclass(frozen=True)
class Binding:
    owner: tuple
    target: tuple
    revision: tuple


@dataclass(frozen=True)
class Window:
    offset: int
    text: str = field(repr=False)
    complete: bool

    def covers(self, offset, limit):
        return offset >= self.offset and (
            self.complete or offset + limit <= self.offset + len(self.text)
        )

    def page(self, offset, limit):
        start = offset - self.offset
        more = not self.complete or start + limit < len(self.text)
        return self.text[start : start + limit], offset + limit if more else None


class ReadCache:
    """LRU with hard binding checks. Network and parsing run outside the lock."""

    def __init__(self):
        self._lock = Lock()
        self._windows = OrderedDict()
        self._timer = None

    def _purge(self):
        now = monotonic()
        while self._windows and next(iter(self._windows.values()))[0] <= now:
            self._windows.popitem(last=False)

    def _schedule(self):
        # One daemon timer, including when a client never makes another request.
        if self._windows and self._timer is None:
            expiry = next(iter(self._windows.values()))[0]
            self._timer = Timer(max(0, expiry - monotonic()), self._expire)
            self._timer.daemon = True
            self._timer.start()

    def _expire(self):
        with self._lock:
            self._timer = None
            self._purge()
            self._schedule()

    def full_text(self, binding):
        """Only match a complete original with identical owner, target and revision."""
        with self._lock:
            self._purge()
            for _, other, window in reversed(self._windows.values()):
                if (
                    window.complete
                    and not window.offset
                    and other.owner == binding.owner
                    and other.target == (*binding.target[:-1], "")
                    and other.revision == binding.revision
                ):
                    return window.text
        return None

    def find(self, binding, read_id, offset, limit):
        with self._lock:
            self._purge()
            if read_id:
                entry = self._windows.get(read_id)
                if not entry or entry[1].owner != binding.owner:
                    raise ValueError("read_id 已失效或登录已变化，请从第一页重新读取")
                if entry[1].target != binding.target:
                    raise ValueError("read_id 与指定文件或读取方式不匹配")
                if entry[1].revision != binding.revision:
                    raise ValueError(
                        "文件或版本已变化，停止续读。请明确读取原历史版本或从第一页重新读取"
                    )
                return read_id, entry[2]

            # Offset-only clients cannot disambiguate concurrent editions.
            match = None
            for key, (_, old, window) in reversed(self._windows.items()):
                if old.target != binding.target:
                    continue
                if old != binding:
                    if offset:
                        raise ValueError(
                            "登录、文件或版本已变化，请携带上一页 read_id 或从第一页重新读取"
                        )
                elif match is None or window.covers(offset, limit):
                    match = key, window
            return match or ("", None)

    def save(self, binding, read_id, window):
        with self._lock:
            self._purge()
            if read_id and read_id not in self._windows:
                raise ValueError("read_id 已失效，请从第一页重新读取")
            key = read_id or secrets.token_urlsafe(18)
            self._windows[key] = (monotonic() + IDLE_SECONDS, binding, window)
            self._windows.move_to_end(key)
            while len(self._windows) > MAX_WINDOWS:
                self._windows.popitem(last=False)
            self._schedule()
            return key


cache = ReadCache()
