import json
import os
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
PROTECTED_DIRS = {ROOT / name for name in (".git", ".codex", ".claude")}
PATCH_PATH = re.compile(r"^\*\*\* (?:Add File|Delete File|Update File|Move to): (.+)$")
SHELL_OPERATORS = re.compile(r"[\r\n;&|<>`$\\*?\[\]{}~()!]")

SHELL_COMMANDS = {
    ("cat",): set(),
    ("ls",): {"-a", "-l", "-la"},
    ("rg",): {"-e", "-g", "-i", "-l", "-n", "-F", "--files", "--hidden"},
    ("git", "status"): {"--short", "--branch", "--porcelain", "-s", "-sb"},
    ("git", "diff"): {
        "--cached",
        "--staged",
        "--name-only",
        "--name-status",
        "--no-index",
        "--stat",
    },
    ("git", "log"): {"--oneline", "--stat", "-n"},
    ("uv", "run", "pytest"): {
        "-k",
        "-m",
        "-q",
        "-s",
        "-v",
        "-vv",
        "-x",
        "--collect-only",
    },
    ("uv", "run", "ruff", "check"): {"--statistics", "--show-files"},
}


def deny(reason):
    print(reason, file=sys.stderr)
    return 2


def bash_allowed(command):
    if SHELL_OPERATORS.search(command):
        return False
    args = shlex.split(command)
    if args == ["uv", "sync"]:
        return True
    for prefix, flags in SHELL_COMMANDS.items():
        if tuple(args[: len(prefix)]) != prefix:
            continue
        flags_done = False
        for arg in args[len(prefix) :]:
            if arg == "--":
                flags_done = True
            elif not flags_done and arg.startswith("-") and arg not in flags:
                return False
        return True
    return False


def patch_allowed(command, cwd, role):
    lines = command.strip().split("\n")
    if not lines or lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
        return False

    paths = []
    for line in lines[1:-1]:
        line = line.strip()
        if not line.startswith("*** ") or line == "*** End of File":
            continue
        match = PATCH_PATH.fullmatch(line)
        if match is None or match[1] != match[1].strip() or "://" in match[1]:
            return False
        target = cwd / match[1]
        paths.extend((Path(os.path.abspath(target)), target.resolve()))

    for path in paths:
        if not path.is_relative_to(ROOT) or path == ROOT or path == TESTS:
            return False
        if any(path.is_relative_to(directory) for directory in PROTECTED_DIRS):
            return False
        if path.is_relative_to(TESTS) != (role == "test-writer"):
            return False
    return bool(paths)


def main():
    try:
        event = json.load(sys.stdin)
        role = event.get("agent_type")
        if role not in ("test-writer", "implementer"):
            return 0

        cwd = Path(event["cwd"]).resolve()
        if not cwd.is_relative_to(ROOT):
            return deny(f"{role} must use tools within this repository.")
        command = event["tool_input"]["command"]
        if event["tool_name"] == "Bash" and bash_allowed(command):
            return 0
        if event["tool_name"] == "apply_patch" and patch_allowed(command, cwd, role):
            return 0
    except KeyError, OSError, RuntimeError, TypeError, ValueError:
        return deny("Cannot validate this tool call.")

    return deny(f"{role} may only edit its assigned files and run approved commands.")


if __name__ == "__main__":
    sys.exit(main())
