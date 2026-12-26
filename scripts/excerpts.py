"""Literal search in the same character stream used by paged reads."""

import re
from collections import deque

RADIUS = 90


def validate(keyword, offset, limit):
    if not keyword.strip() or len(keyword) > 256:
        raise ValueError("检索词须为 1 至 256 个字符且不能全为空白")
    if offset < 0 or limit < len(keyword):
        raise ValueError("offset 从 0 开始，limit 至少与检索词等长")


def find(blocks, keyword, offset, limit):
    """Scan once, even for hits spanning blocks. Keep only bounded context."""
    validate(keyword, offset, limit)
    pattern = re.compile(re.escape(keyword), re.IGNORECASE)
    parts, offsets = [], []
    pending = deque()
    buffer, base, cursor = "", 0, 0
    following, matches, remaining = None, 0, limit

    # Exclusive end of the last excerpt in the original character stream.
    # The start of the rolling buffer can change between two hits.
    right = None
    width = len(keyword)

    def collect(final):
        nonlocal remaining, following, right
        available = base + len(buffer)
        while pending and (final or pending[0] + width + RADIUS <= available):
            pos = pending.popleft()
            hit_end = pos + width
            merged = right is not None and pos - RADIUS <= right
            separator = "" if merged or right is None else "\n"
            budget = remaining - len(separator)
            # A hit already inside the preceding context still counts, even
            # when no space remains. Never charge twice for the shared text.
            required = max(0, hit_end - right) if merged else width
            if len(offsets) >= 50 or required > budget:
                following = pos
                pending.clear()
                return
            if merged:
                start = right
                end = min(available, hit_end + RADIUS, right + budget)
            else:
                radius = min(RADIUS, (budget - width) // 2)
                start = max(0, pos - radius)
                end = min(available, hit_end + radius)
            if end > start:
                parts.append(separator + buffer[start - base : end - base])
            remaining = budget - (end - start)
            right = end
            offsets.append(pos)

    for block in blocks:
        buffer += block
        for hit in pattern.finditer(buffer, cursor - base):
            matches += 1
            pos = base + hit.start()
            cursor = base + hit.end()
            if pos >= offset and following is None:
                pending.append(pos)
                collect(False)
        if following is None:
            collect(False)
        cursor = max(cursor, base + len(buffer) - width + 1)
        start = max(base, (pending[0] if pending else cursor) - RADIUS)
        buffer, base = buffer[start - base :], start
    if following is None:
        collect(True)
    return dict(
        text="".join(parts),
        keyword=keyword,
        matches=matches,
        hit_offsets=offsets,
        next_offset=following,
    )
