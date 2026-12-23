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
