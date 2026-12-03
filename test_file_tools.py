"""The file tools, checked on their own.

The checks work in a temporary folder, so they never touch the project's agent_workspace.

Run:  python test_file_tools.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

import file_tools
import tools

# Point the tools at a scratch workspace: the checks write here instead of in the project folder.
ROOT = Path(tempfile.mkdtemp(prefix="workspace_check_"))
file_tools.ROOT = ROOT


def check(condition, what):
    print(("ok   " if condition else "FAIL ") + what)
    if not condition:
        raise SystemExit(1)


# Write, then read it back, then see it in the listing.
CONTENTS = "first line\nsecond line\n"
created = file_tools.write_file("notes.txt", CONTENTS)
check("Created" in created and "notes.txt" in created, f"write_file: {created}")
check((ROOT / "notes.txt").read_text() == CONTENTS, "the file on disk is what the tool wrote")
check(file_tools.read_file("notes.txt") == CONTENTS, "read_file returns the contents")
listing = file_tools.list_files()
# (The file is 25 bytes on disk, not 23: text mode writes CRLF on Windows, which is why the size is
# read from the file rather than from the string.)
check(f"notes.txt  {(ROOT / 'notes.txt').stat().st_size} bytes" in listing, f"list_files: {listing!r}")

# Subfolders stay inside the workspace.
nested = file_tools.write_file("notes/plan.md", "step one")
check("Created" in nested and "notes/plan.md" in nested.replace("\\", "/"), f"write_file in a subfolder: {nested}")
check("notes/" in file_tools.list_files(), "list_files shows the folder it created")

# Paths that leave the workspace are refused before anything is opened.
escape = file_tools.read_file("../outside_the_workspace.txt")
check(escape.startswith("Error:") and "workspace" in escape, f"a name that walks out is refused: {escape}")
absolute = file_tools.write_file("/etc/passwd", "nope")
check(absolute.startswith("Error:") and "absolute" in absolute, f"an absolute path is refused: {absolute}")
empty_name = file_tools.read_file("")
check(empty_name.startswith("Error:"), f"an empty name is refused: {empty_name}")

check(file_tools.read_file("missing.txt").startswith("Error:"), "a missing file comes back as an error, not a crash")
check(file_tools.read_file("notes").startswith("Error:") and "folder" in file_tools.read_file("notes"),
      "a folder is not read as a file")

# Not everything in a workspace is text.
(ROOT / "blob.bin").write_bytes(bytes([0, 255, 140, 7]))
binary = file_tools.read_file("blob.bin")
check(binary.startswith("Error:") and "not text" in binary, f"a binary file is refused: {binary}")

long_write = file_tools.write_file("big.txt", "x" * (file_tools.MAX_WRITE_CHARS + 1))
check(long_write.startswith("Error:") and str(file_tools.MAX_WRITE_CHARS) in long_write,
      f"a write longer than the cap is refused: {long_write}")

# A file bigger than the read cap comes back cut, and says so.
(ROOT / "long.txt").write_text("y" * (file_tools.MAX_READ_CHARS + 50), encoding="utf-8")
truncated = file_tools.read_file("long.txt")
check(truncated.endswith("]") and "truncated" in truncated,
      f"a long file is cut and says how much: {truncated[-40:]!r}")

# The dispatcher: the model names the tool, so the executor runs the right one.
check("first line" in tools.execute("read_file", json.dumps({"name": "notes.txt"})),
      "execute runs the tool the model named")
unknown = tools.execute("search_files", "{}")
check(unknown.startswith("Error:") and "no tool named" in unknown, f"an unknown tool is refused: {unknown}")
bad_args = tools.execute("write_file", json.dumps({"name": "notes.txt"}))
check(bad_args.startswith("Error:") and "contents" in bad_args, f"missing arguments come back as an error: {bad_args}")

# A symlink inside the workspace still cannot point outside it.
try:
    os.symlink(str(ROOT.parent / "outside_target.txt"), str(ROOT / "link.txt"))
except OSError as exc:
    print(f"skip symlink check (could not create one here: {exc})")
else:
    link = file_tools.read_file("link.txt")
    check(link.startswith("Error:") and "workspace" in link, f"a symlink out of the workspace is refused: {link}")

# The cap the model is told is the cap the code enforces. These two numbers live in one place.
check(str(file_tools.MAX_READ_CHARS) in tools.READ_FILE_DESCRIPTION,
      f"the read description states the same cap as the code: {file_tools.MAX_READ_CHARS}")
check(str(file_tools.MAX_WRITE_CHARS) in tools.WRITE_FILE_DESCRIPTION,
      f"the write description states the same cap as the code: {file_tools.MAX_WRITE_CHARS}")

print("\nall checks passed")
