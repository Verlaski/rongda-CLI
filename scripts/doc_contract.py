"""Dependency-free command choices for CLI discovery."""

TYPES = {"word": [0], "excel": [2], "ppt": [9], "pdf": [1], "txt": [3], "image": [4, 5]}
ACTIONS = (
    "mkdir",
    "mkdirs",
    "rename",
    "copy",
    "move",
    "trash",
    "restore",
    "upload",
    "revert",
    "favorite",
    "unfavorite",
    "watch",
    "unwatch",
    "note",
    "remove-note",
)


def scope_matches(row, org_id):
    """Project-scoped responses omit orgId in listings and return null on detail."""
    actual = row.get("orgId")
    return actual is None or str(actual) == str(org_id)
