"""Stage a portable MSYS shell tree for the frozen Windows build.

The pipeline runs POSIX shell scripts (job scripts, ``run_all_*.sh``,
``submit_pending_*.sh``), so a Windows bundle needs a real ``bash``.  Relying on
the machine's Git for Windows works, but then the "single file" is not
self-contained - and ``bash.exe`` from ``C:\\Windows\\System32`` is WSL, which
sees ``D:\\data`` as ``/mnt/d/data`` and cannot run these scripts at all.

This module copies the smallest useful MSYS tree out of an existing Git for
Windows (or MSYS2) installation into a staging directory::

    <stage>/usr/bin/bash.exe + sh, touch, rm, cp, mv, mkdir, chmod, ln, ...
    <stage>/usr/bin/msys-2.0.dll + the other msys-*.dll they need
    <stage>/etc/.keep, <stage>/tmp/.keep

MSYS derives its installation root from the position of ``msys-2.0.dll``
(``<root>/usr/bin/msys-2.0.dll`` -> root ``<root>``), so the tree has to keep
that layout once it is unpacked at ``<bundle>/external/shell``.

The MSYS runtime, bash and the core utilities are GPL/GPLv2 programs: whoever
redistributes a bundle built this way has to ship their sources (or a written
offer).  ``--source`` selects the installation to copy from; the version is
printed so it can be recorded next to the bundle.

Usage::

    python tools/bundle_shell.py --stage build/shell              # auto-detect
    python tools/bundle_shell.py --stage build/shell --source C:/msys64
    python tools/bundle_shell.py --list                          # just report

.. codeauthor:: Automag contributors
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

#: Programs copied into ``usr/bin``.  Everything else the job scripts use is a
#: bash builtin (cd, export, source, [, printf, echo, test); cp/mv/rm/mkdir/
#: chmod are still written into job scripts of the DFT stages.
PROGRAMS = (
    "bash", "sh", "touch", "rm", "cp", "mv", "mkdir", "chmod", "ln", "cat",
    "env", "sed", "grep", "sleep", "date", "tee", "sort", "head", "tail",
    "wc", "tr", "cut", "dirname", "basename", "uname", "true", "false",
)


def find_source(explicit: str | None = None) -> Path:
    """Return the installation root that holds ``usr/bin/bash.exe``."""
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    for variable in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        root = os.environ.get(variable)
        if root:
            candidates.append(Path(root) / "Git")
    candidates += [Path("C:/msys64"), Path("C:/msys2"), Path("C:/cygwin64")]
    for candidate in candidates:
        if (candidate / "usr" / "bin" / "bash.exe").is_file():
            return candidate
    raise SystemExit(
        "No MSYS installation found.  Pass --source <Git-for-Windows or MSYS2 "
        "root>; the directory must contain usr/bin/bash.exe.")


def _dll_imports(binary: Path, objdump: str) -> list[str]:
    """DLL names imported by a PE file (empty when objdump is unavailable)."""
    try:
        output = subprocess.run([objdump, "-p", str(binary)],
                                capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return []
    names = []
    for line in output.stdout.splitlines():
        if "DLL Name:" in line:
            names.append(line.split("DLL Name:", 1)[1].strip())
    return names


def _objdump() -> str | None:
    for name in ("objdump", "x86_64-w64-mingw32-objdump", "llvm-objdump"):
        found = shutil.which(name)
        if found:
            return found
    for candidate in ("C:/Strawberry/c/bin/objdump.exe",):
        if Path(candidate).is_file():
            return candidate
    return None


def stage(source: Path, destination: Path, verbose: bool = True) -> Path:
    """Copy the shell tree into ``destination`` and return its root."""
    bin_source = source / "usr" / "bin"
    bin_target = destination / "usr" / "bin"
    if bin_target.exists():
        shutil.rmtree(bin_target)
    bin_target.mkdir(parents=True, exist_ok=True)
    for name in ("etc", "tmp"):
        (destination / name).mkdir(parents=True, exist_ok=True)
        (destination / name / ".keep").write_text("", encoding="utf-8")

    copied, missing, total = [], [], 0
    for program in PROGRAMS:
        path = bin_source / f"{program}.exe"
        if not path.is_file():
            missing.append(program)
            continue
        shutil.copy2(path, bin_target / path.name)
        copied.append(path.name)
        total += path.stat().st_size

    # Dependency closure over the msys-*.dll files (the runtime itself may pull
    # in intl/iconv/gcc_s), iterated until nothing new appears.
    objdump = _objdump()
    dlls = {}
    pending = [bin_target / name for name in copied]
    seen = set()
    while pending:
        binary = pending.pop()
        if binary in seen:
            continue
        seen.add(binary)
        for dll in _dll_imports(binary, objdump) if objdump else []:
            lowered = dll.lower()
            if not lowered.startswith("msys-"):
                continue  # system DLLs come with Windows
            source_path = bin_source / dll
            if dll in dlls or not source_path.is_file():
                continue
            shutil.copy2(source_path, bin_target / dll)
            dlls[dll] = source_path.stat().st_size
            total += source_path.stat().st_size
            pending.append(source_path)

    if verbose:
        print(f"shell source: {source}")
        version = source / "cmd" / "git.exe"
        if not version.is_file():
            version = bin_source / "bash.exe"
        print(f"copied {len(copied)} program(s), {len(dlls)} msys DLL(s), "
              f"{total / 1024 / 1024:.1f} MiB")
        if missing:
            print(f"not present in this installation: {', '.join(missing)}")
        print(f"staged into {destination}")
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", default="build/shell",
                        help="destination directory (default build/shell)")
    parser.add_argument("--source", default=None,
                        help="Git for Windows / MSYS2 root (default: auto)")
    parser.add_argument("--list", action="store_true",
                        help="report the detected installation and exit")
    args = parser.parse_args(argv)
    source = find_source(args.source)
    if args.list:
        print(f"found {source}")
        return 0
    stage(source, Path(args.stage).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
