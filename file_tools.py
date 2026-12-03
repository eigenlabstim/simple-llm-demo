"""The file tools, and the one folder they are allowed to touch.

Every name the model gives is resolved against the agent workspace and refused if it lands outside
it, so listing, reading and writing stay inside `agent_workspace`. Absolute paths and names that walk
out of it with `..` are refused before anything is opened.

Like the calculator, these return an `Error: ...` string instead of raising. The caller is an agent
loop: a tool that reports its failure in the transcript is more useful to the model, and more
interesting to watch, than one that stops the loop.

Run:  python test_file_tools.py
"""

from pathlib import Path

import settings

# Resolved once, so a symlink inside the workspace cannot point somewhere outside it.
ROOT = Path(settings.AGENT_WORKSPACE).resolve()

# A tool result the model cannot read in one go stops being a teaching point, so both ends are capped.
MAX_READ_CHARS = 10000
MAX_WRITE_CHARS = 30000


class WorkspaceError(Exception):
    """Anything the workspace refuses: a name outside it, or a name with nothing in it."""


def resolve_name(name: str) -> Path:
    """Put a name the model wrote inside the workspace, or refuse it."""
    text = str(name or "").strip()
    if not text:
        raise WorkspaceError("a file name is required")

    given = Path(text)
    # `is_absolute()` is not enough on Windows: `/etc/passwd` has no drive there, so it counts as
    # relative until it is resolved. Checking the leading separator keeps the refusal explicit.
    if given.is_absolute() or given.drive or text.startswith(("/", "\\")):
        raise WorkspaceError(f"{name!r} is an absolute path; give the name relative to the workspace")

    candidate = (ROOT / given).resolve()
    if not candidate.is_relative_to(ROOT):
        raise WorkspaceError(f"{name!r} leaves the agent workspace; only files inside it can be used")
    return candidate


def display(path: Path) -> str:
    """How a path is written in a tool result: the workspace folder, then the name inside it."""
    if path == ROOT:
        return ROOT.name
    return f"{ROOT.name}/{path.relative_to(ROOT)}"


def list_files(subdirectory: str = "") -> str:
    try:
        base = resolve_name(subdirectory or ".")
    except WorkspaceError as exc:
        return f"Error: {exc}"
    if not base.is_dir():
        return f"Error: {subdirectory!r} is not a folder in the workspace."

    entries = sorted((e for e in base.iterdir() if not e.name.startswith(".")),
                     key=lambda e: (e.is_file(), str(e.name).lower()))
    if not entries:
        return f"{display(base)} is empty."

    folders = [e for e in entries if e.is_dir()]
    files = [e for e in entries if e.is_file()]
    lines = [f"{display(base)} - {len(files)} file(s), {len(folders)} folder(s)"]
    for entry in entries:
        if entry.is_dir():
            lines.append(f"  {entry.name}/")
        else:
            lines.append(f"  {entry.name}  {entry.stat().st_size} bytes")
    return "\n".join(lines)


def read_file(name: str) -> str:
    try:
        path = resolve_name(name)
    except WorkspaceError as exc:
        return f"Error: {exc}"
    if not path.exists():
        return f"Error: {display(path)} does not exist. Call list_files to see what is there."
    if path.is_dir():
        return f"Error: {display(path)} is a folder, not a file."

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return f"Error: {display(path)} is not text, so it cannot be read as a string."
    except OSError as exc:
        return f"Error: could not read {display(path)} ({exc})."

    if not text:
        return f"{display(path)} is empty."
    if len(text) > MAX_READ_CHARS:
        return (text[:MAX_READ_CHARS] +
                f"\n[truncated: {len(text)} characters in the file, showing the first {MAX_READ_CHARS}]")
    return text


def write_file(name: str, contents: str) -> str:
    try:
        path = resolve_name(name)
    except WorkspaceError as exc:
        return f"Error: {exc}"
    if path.is_dir():
        return f"Error: {display(path)} is a folder, so it cannot be written as a file."

    text = str(contents or "")
    if len(text) > MAX_WRITE_CHARS:
        return f"Error: contents are longer than {MAX_WRITE_CHARS} characters."

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        existed = path.exists()
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        return f"Error: could not write {display(path)} ({exc})."

    action = "Replaced" if existed else "Created"
    return f"{action} {display(path)} ({len(text)} characters)."
