"""Reading a shell command before it runs: the hard floor, read-only commands and
"Always" grants scoped to a kind of command.

Ported from the reference harness of "Harness Engineering: Anatomy, Architecture,
and Evolution of Coding Agents" (recommendations 9 and 11):

- :func:`floor_violation`: a short list of catastrophic commands refused in every
  permission mode, whatever a person allowed before. It is a seatbelt against
  accidents, not a sandbox: a determined adversary can get past regular expressions,
  which is why non-admin commands also run in a container.
- :func:`reads_only`: a command made only of known read-only commands touching only
  relative paths, with nothing the shell computes (``$(…)``, backticks, eval) and no
  output redirected to a file.
- :func:`grant_keys` / :func:`covered`: "Always in this chat" for a shell tool allows
  the kind of command that was approved (``git commit`` allows ``git commit -m x`` but
  not ``git push``), and only the exact text for interpreters, sudo, rm and the like.

Every tool that runs a command line is listed in :data:`COMMAND_LINES` (Wara' reads
the same table for the packages a command would install).
"""

from __future__ import annotations

import codecs
import os
import re
import shlex
from collections.abc import Callable, Iterable, Mapping
from typing import Any

# The command line each tool runs, from its parameters ("" when it runs none).
COMMAND_LINES: dict[str, Callable[[dict], str]] = {
    "bash": lambda p: str(p.get("command") or ""),
    # A program in another language is not a command line.
    "workspace_run": lambda p: (
        str(p.get("command") or "") if str(p.get("language") or "shell") == "shell" else ""
    ),
    "workspace_sandbox": lambda p: (
        str(p.get("command") or "") if p.get("action") == "serve" else ""
    ),
    "run_tests": lambda p: f"cd {p.get('path') or ''} && {p.get('framework') or 'pytest'}",
    "lint_code": lambda p: f"pylint {p.get('path') or ''}",
    "git_operation": lambda p: (
        f"cd {p.get('repo_path') or '.'} && git {p.get('operation') or ''} {p.get('args') or ''}"
    ),
}
# Tools whose whole input is a free command line (the others compose one from fields).
FREE_COMMAND_TOOLS = frozenset({"bash", "workspace_run", "workspace_sandbox"})


def command_line(tool_name: str, params: Any) -> str:
    """The command line a tool call would run, or "" when it runs none."""
    compose = COMMAND_LINES.get(tool_name)
    if compose is None or not isinstance(params, dict):
        return ""
    command = compose(params)
    return command if isinstance(command, str) else ""


def _ansi_c(match: re.Match[str]) -> str:
    """The text of a ``$'…'`` word, its escapes decoded (``$'\\x72m'`` is ``rm``)."""
    try:
        return codecs.decode(match[1], "unicode_escape")
    except UnicodeDecodeError:
        return match[1]


def normalize(command: str) -> str:
    """Undo cheap obfuscation before any pattern is applied: ``$IFS`` (and the empty
    positional parameters written after it), ``$'…'`` quoting, a bare brace list
    (``{rm,-rf,/}``), letters escaped with a backslash, empty quotes inside a word,
    line breaks."""
    command = command.replace("\n", " ; ")
    command = re.sub(r"\$'((?:[^'\\]|\\.)*)'", _ansi_c, command)
    command = re.sub(r"\$\{IFS[^}]*\}|\$IFS", " ", command)
    command = re.sub(r"\$\{\d+\}|\$\d", "", command)
    command = re.sub(
        r"(?<![\w$])\{([^{}\s]+(?:,[^{}\s]*)+)\}", lambda m: " ".join(m[1].split(",")), command
    )
    command = re.sub(r"\\(\w)", r"\1", command)
    command = re.sub(r"(?<=\w)(?:''|\"\")(?=\w)", "", command)
    return " ".join(command.split())


_PUNCT = set("();<>|&")


def segments(command: str) -> list[tuple[list[str], bool]] | None:
    """The simple commands of a command line, split at ``; & | && || ( )``, each with
    whether it redirects output to a real file; None when it cannot be tokenized."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return None
    found: list[tuple[list[str], bool]] = []
    words: list[str] = []
    writes = False
    for index, token in enumerate(tokens):
        if set(token) <= _PUNCT:
            if ">" in token or "<" in token:  # a redirection belongs to its simple command
                following = tokens[index + 1] if index + 1 < len(tokens) else ""
                duplicate = token.endswith("&") and (following.isdigit() or following == "-")
                if ">" in token and not duplicate and following != "/dev/null":
                    writes = True
                words.append(token)
            else:  # a control operator ends the simple command
                if words:
                    found.append((words, writes))
                words, writes = [], False
        else:
            words.append(token)
    if words:
        found.append((words, writes))
    return found


# Text the shell computes or expands before running it (``$(…)``, backticks, process
# substitution, ``$VAR``, eval, source): no allowlist, grant or rule can vouch for it.
DYNAMIC = re.compile(r"\$\S|`|<\(|>\(|(?:^|[;&|(]\s*)(?:eval|exec|source|\.)\s")
# Programs that run another program given in their arguments, with the flags that take
# a value and how many positional words come before that program.
WRAPPERS: dict[str, tuple[frozenset[str], int]] = {
    "sudo": (frozenset({"-u", "-g", "-h", "-p", "-C", "-U", "-r", "-t", "-D"}), 0),
    "doas": (frozenset({"-u", "-C"}), 0),
    "env": (frozenset({"-u", "-C", "-S"}), 0),
    "nohup": (frozenset(), 0),
    "time": (frozenset({"-f", "-o"}), 0),
    "timeout": (frozenset({"-s", "-k", "--signal", "--kill-after"}), 1),
    "nice": (frozenset({"-n"}), 0),
    "ionice": (frozenset({"-c", "-n", "-p"}), 0),
    "setsid": (frozenset(), 0),
    "command": (frozenset(), 0),
    "builtin": (frozenset(), 0),
    "exec": (frozenset({"-a"}), 0),
    "stdbuf": (frozenset({"-i", "-o", "-e"}), 0),
    "chrt": (frozenset(), 1),
    "taskset": (frozenset(), 1),
    "xargs": (frozenset({"-I", "-n", "-P", "-d", "-E", "-L", "-s", "-a"}), 0),
    "watch": (frozenset({"-n", "-d"}), 0),
    "strace": (frozenset({"-o", "-e", "-p"}), 0),
}
# Programs that run the script given after ``-c`` (or, for eval, their arguments).
SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "ash", "fish", "busybox", "su", "runuser"})
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_SUBSTITUTION = re.compile(r"`([^`]*)`|\$\(([^()]*)\)")


def program(words: list[str]) -> list[str]:
    """The words of the program a simple command actually runs: past ``VAR=value``
    assignments and wrappers such as ``sudo -n``, ``env FOO=1``, ``timeout 5``."""
    index = 0
    for _ in range(len(words) + 1):
        if index >= len(words):
            break
        word = words[index]
        if _ASSIGNMENT.match(word):
            index += 1
            continue
        wrapper = WRAPPERS.get(os.path.basename(word))
        if wrapper is None:
            break
        takes_value, positionals = wrapper
        index += 1
        while index < len(words) and (
            words[index].startswith("-") or _ASSIGNMENT.match(words[index])
        ):
            flag = words[index]
            index += 1
            if flag in takes_value and index < len(words):
                index += 1
        index += min(positionals, len(words) - index)
    return words[index:]


def _inner_scripts(run: list[str]) -> list[str]:
    """What a program given as a script runs: ``sh -c '…'``'s script, eval's words."""
    if not run:
        return []
    name = os.path.basename(run[0])
    if name in SHELLS and "-c" in run[1:]:
        at = run.index("-c", 1)
        return [run[at + 1]] if at + 1 < len(run) else []
    if name == "eval":
        return [" ".join(run[1:])]
    return []


def simple_commands(command: str, _depth: int = 0) -> list[list[str]]:
    """Every simple command a command line runs, also the ones inside it: the script
    of ``sh -c``, eval's words, ``$(…)`` and backticks."""
    normal = normalize(command)
    found = segments(normal) or []
    commands: list[list[str]] = []
    for words, _ in found:
        commands.append(words)
        if _depth < 3:
            for script in _inner_scripts(program(words)):
                commands.extend(simple_commands(script, _depth + 1))
    if _depth < 3:
        for backtick, dollar in _SUBSTITUTION.findall(normal):
            commands.extend(simple_commands(backtick or dollar, _depth + 1))
    return commands


SAFE_COMMANDS = frozenset(
    {
        "ls", "cat", "head", "tail", "wc", "pwd", "echo", "grep", "which", "stat", "du", "df",
        "whoami", "uname", "tree", "diff", "cut", "true", "basename", "dirname", "realpath",
    }
)  # fmt: skip
GIT_READS = frozenset(
    {"status", "diff", "log", "show", "rev-parse", "ls-files", "blame", "describe"}
)


def read_only_command(words: list[str]) -> bool:
    """A deliberately short allowlist; everything else may change something. An
    argument outside the project (``/abs``, ``~``, ``..``) or one the shell expands
    (``$``) takes the command off the list."""
    if not words:
        return False
    if any(
        (word.startswith(("/", "~")) and word != "/dev/null") or ".." in word or "$" in word
        for word in words[1:]
    ):
        return False
    if words[0] == "git":
        return (
            len(words) > 1
            and words[1] in GIT_READS
            and not any(word.startswith(("--output", "-o")) for word in words)
        )
    if words[0] == "tree" and any(word.startswith(("-o", "--output")) for word in words):
        return False  # tree -o writes its listing to a file
    return words[0] in SAFE_COMMANDS


def opaque(command: str) -> bool:
    """The shell computes part of this command, redirects output to a file, or it
    cannot be read at all: a grant or an allow rule cannot vouch for it."""
    found = segments(normalize(command))
    return found is None or bool(DYNAMIC.search(command)) or any(w for _, w in found)


def reads_only(command: str) -> bool:
    """Every simple command only reads, inside the project, with nothing computed."""
    if not command.strip() or opaque(command):
        return False
    found = segments(normalize(command)) or []
    return bool(found) and all(read_only_command(words) for words, _ in found)


# ── The hard floor ─────────────────────────────────────────────────────────

_AT_COMMAND = r"(?:^|[;&|(]\s*|\b(?:sudo|doas|exec|nohup|time|env)\s+)(?:\S*/)?"
_DISK = r"/dev/(?:sd|hd|nvme|vd|xvd|mmcblk|disk)"
_SHELL_AT = r"(?:\S*/)?(?:sudo\s+(?:-\S+\s+)*)?(?:\S*/)?(?:ba|z|da|k)?sh\b"
FLOOR: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern), why)
    for pattern, why in [
        (
            r"\brm\s+-\w*[rR]\w*\s+(?:-\w+\s+)*(?:/|~|\$HOME|\$\{HOME\})(?:/?\*?)(?:\s|$)",
            "recursive delete of / or the home directory",
        ),
        (r"--no-preserve-root", "rm --no-preserve-root"),
        (r":\s*\(\s*\)\s*\{.*:\s*\|\s*:.*\}", "fork bomb"),
        (_AT_COMMAND + r"mkfs\S*", "formatting a filesystem"),
        (r"\bdd\b[^;&|]*\bof=" + _DISK, "raw write to a disk"),
        (r">\s*" + _DISK, "raw write to a disk"),
        (r"\b(?:curl|wget)\b[^;&]*\|\s*" + _SHELL_AT, "piping a download into a shell"),
        (_AT_COMMAND + r"(?:shutdown|reboot|halt|poweroff)\b", "changing the machine's power state"),
        (
            _AT_COMMAND + r"ch(?:mod|own)\s[^;&|]*-\w*R[^;&|]*\s/\*?(?:\s|$)",
            "recursive chmod or chown of /",
        ),
        (r">\s*/etc/(?:passwd|shadow|sudoers|group)\b", "overwriting system account files"),
    ]
]  # fmt: skip
SYSTEM_DIRS = frozenset(
    {"/etc", "/usr", "/var", "/bin", "/sbin", "/lib", "/boot", "/home", "/root", "/opt", "/sys",
     "/proc", "/dev"}
)  # fmt: skip


def _rootish(argument: str) -> bool:
    core = argument.rstrip("*").rstrip("/")
    return (
        argument.startswith(("/", "~", "$"))
        and core
        in {
            "",
            "~",
            "$HOME",
            "${HOME}",
        }
        | SYSTEM_DIRS
    )


ACCOUNT_FILES = frozenset({"/etc/passwd", "/etc/shadow", "/etc/sudoers", "/etc/group"})
_POWER = frozenset({"shutdown", "reboot", "halt", "poweroff"})
# Programs that write to the file named in their arguments.
_WRITERS = frozenset({"tee", "cp", "mv", "install", "ln", "truncate", "dd", "chmod", "chown"})


def _recursive(flags: list[str]) -> bool:
    return any(
        flag == "--recursive"
        or (flag.startswith("-") and not flag.startswith("--") and ("r" in flag or "R" in flag))
        for flag in flags
    )


def _program_floor(run: list[str]) -> str | None:
    """The floor read on the words of the program a simple command runs, whatever
    path it is called by (``/sbin/reboot``) or wrapper it is run through."""
    if not run:
        return None
    name = os.path.basename(run[0])
    arguments = [word for word in run[1:] if not word.startswith("-")]
    if name == "rm" and _recursive(run[1:]) and any(_rootish(word) for word in arguments):
        return "recursive delete of a system or home directory"
    if name in _POWER or (
        name in {"systemctl", "loginctl"} and {"reboot", "poweroff", "halt", "kexec"} & set(run)
    ):
        return "changing the machine's power state"
    if name in {"init", "telinit"} and {"0", "6"} & set(arguments):
        return "changing the machine's power state"
    if name.startswith("mkfs") or (
        name in {"wipefs", "shred"} and any(re.match(_DISK, word) for word in arguments)
    ):
        return "formatting or wiping a disk"
    if name == "dd" and any(re.match("of=" + _DISK, word) for word in run[1:]):
        return "raw write to a disk"
    if name in {"chmod", "chown"} and _recursive(run[1:]) and any(_rootish(w) for w in arguments):
        return "recursive chmod or chown of a system directory"
    targets = {word.removeprefix("of=") for word in run[1:]}
    writes = name in _WRITERS or (name == "sed" and any(w.startswith("-i") for w in run[1:]))
    if writes and targets & ACCOUNT_FILES:
        return "overwriting system account files"
    return None


def floor_violation(command: str, _depth: int = 0) -> str | None:
    """Why this command is refused in every mode, or None. The scripts it runs
    (``sh -c '…'``, eval, ``$(…)``, backticks) are read the same way."""
    if not isinstance(command, str) or not command.strip():
        return None
    normal = normalize(command)
    for pattern, reason in FLOOR:
        if pattern.search(normal):
            return reason
    nested: list[str] = []
    for words, _ in segments(normal) or []:
        run = program(words)
        found = _program_floor(run)
        if found:
            return found
        nested.extend(_inner_scripts(run))
    nested.extend(backtick or dollar for backtick, dollar in _SUBSTITUTION.findall(normal))
    if _depth < 3:
        for script in nested:
            found = floor_violation(script, _depth + 1)
            if found:
                return found
    return None


# ── "Always in this chat", scoped to a kind of command ──────────────────────

# How many leading words name "the same kind of command" (default 1).
ARITY = {
    "git": 2, "npm": 2, "pnpm": 2, "yarn": 2, "pip": 2, "pip3": 2, "cargo": 2, "go": 2,
    "docker": 2, "kubectl": 2, "uv": 2, "make": 2, "npx": 2, "systemctl": 2, "apt": 2,
    "apt-get": 2, "brew": 2, "gh": 3,
}  # fmt: skip
# Commands granted only as the exact text approved, never as a prefix: shells and
# interpreters (their arguments are programs), wrappers (they run another command),
# and commands that delete, move, fetch or send.
EXACT_ONLY = (
    frozenset(
        {
            "python", "python3", "node", "perl", "ruby", "php", "deno", "bun", "lua", "luajit",
            "tclsh", "Rscript", "pwsh", "powershell", "osascript", "awk", "gawk", "mawk",
            "nawk", "sed", "expect", "eval", "source", "ssh", "scp", "sftp", "rsync", "rm",
            "mv", "cp", "chmod", "chown", "curl", "wget", "dd", "find", "tee", "nc", "ncat",
            "netcat", "socat", "telnet", "ftp", "chroot", "nsenter", "unshare", "script",
            "parallel", "at", "crontab", "kill", "pkill", "killall",
        }
    )
    | SHELLS
    | frozenset(WRAPPERS)
)  # fmt: skip
EXACT = "="  # a key that grants exactly this text
PREFIX = "^"  # a key that grants this command and any arguments after it


def _grant_key(words: list[str]) -> str:
    first = words[0]
    kind = words[: ARITY.get(first, 1)]
    if (
        os.path.basename(first) in EXACT_ONLY
        or "/" in first
        or _ASSIGNMENT.match(first)
        or len(kind) < ARITY.get(first, 1)
        # git -c …, make -C dir: an option among the words that name the kind
        or any(word.startswith("-") or "=" in word for word in kind[1:])
    ):
        return EXACT + " ".join(words)
    return PREFIX + " ".join(kind)


def grant_keys(command: str) -> list[str]:
    """What approving this command "always" allows: one key per simple command.
    None of a command the shell computes or redirects (it is granted nothing)."""
    if opaque(command):
        return []
    return [_grant_key(words) for words, _ in segments(normalize(command)) or []]


def _matches(words: list[str], key: str) -> bool:
    text = " ".join(words)
    if key.startswith(EXACT):
        return text == key[len(EXACT) :]
    if key.startswith(PREFIX):
        prefix = key[len(PREFIX) :]
        return bool(prefix) and (text == prefix or text.startswith(prefix + " "))
    return False


def covered(command: str, keys: Iterable[str]) -> bool:
    """Every simple command of this one is allowed by an earlier grant, and nothing
    in it is computed or redirected."""
    granted = [key for key in keys if key.startswith((EXACT, PREFIX))]
    if not granted or opaque(command):
        return False
    found = segments(normalize(command)) or []
    return bool(found) and all(any(_matches(words, key) for key in granted) for words, _ in found)


# ── Running a command on the host (the admin's shell) ──────────────────────

# Environment names a command run for the model never sees.
SECRET_ENV = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|COOKIE", re.I)


def child_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The host's environment without anything named like a credential."""
    source = os.environ if environ is None else environ
    env = {name: value for name, value in source.items() if not SECRET_ENV.search(name)}
    env.setdefault("PATH", "/usr/bin:/bin")
    return env


def clip(text: str, limit: int) -> str:
    """Keep the start and the end of a long output (an error is usually at the end)."""
    if len(text) <= limit:
        return text
    head = limit * 7 // 10
    tail = limit - head
    return f"{text[:head]}\n[… {len(text) - head - tail} characters omitted …]\n{text[-tail:]}"
