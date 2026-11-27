"""
automag.common.paths
====================

Central place for resolving the two paths the pipeline needs:

* the **code root** - the directory of the ``automag`` repository, where
  ``common/``, ``geometries/`` and the stage folders live;
* the **data root** - the directory of a concrete project, where ``CalcFold/``,
  ``geometries/`` and all stage outputs are written.

Historically both roles were played by the ``AUTOMAG_PATH`` environment
variable.  This is what prevented running a pipeline from an arbitrary
directory.  The functions below keep ``AUTOMAG_PATH`` working as a fallback
for the data root, so the old per-stage ``input.py`` workflow is unchanged,
while the new unified pipeline sets

* ``AUTOMAG_PATH``     -> code root
* ``AUTOMAG_WORKDIR``  -> data root

.. codeauthor:: Automag contributors
"""

import os
import shlex
import shutil
import sys
from pathlib import Path


_WSL_STUB_MARKERS = ("\\windows\\system32\\", "\\windows\\sysnative\\",
                     "\\windowsapps\\")


def _is_wsl_stub(path: str) -> bool:
    """True for the WSL entry points (``System32\\bash.exe``, Store stub).

    ``bash.exe`` in ``C:\\Windows\\System32`` and the one in the Microsoft Store
    package (``...\\WindowsApps\\bash.exe``) do not run a shell in the current
    filesystem: they start WSL, where ``D:\\data`` is ``/mnt/d/data`` and a job
    script's ``cd 'D:\\...'`` fails with "No such file or directory".  They must
    never be used as automag's shell.
    """
    lowered = str(path).lower().replace("/", "\\")
    return any(marker in lowered for marker in _WSL_STUB_MARKERS)


def posix_shell() -> str | None:
    """Executable of a POSIX shell able to run automag's command lines.

    Every command automag builds is a POSIX shell line (``cd ... && export
    ...``) and every job script starts with ``#!/bin/bash``, so neither runs
    under ``cmd.exe``: ``export`` is unknown there and the step dies with a
    bare exit code 1.  On Windows the shell is therefore looked up explicitly -
    Git for Windows ships ``bash.exe`` - and ``AUTOMAG_SHELL`` overrides the
    search.  WSL's ``bash.exe`` is skipped: it sees another filesystem, so job
    scripts written for the current drive cannot run in it.

    Returns ``None`` when nothing was found and the caller has to fall back to
    the system shell.
    """
    override = os.environ.get("AUTOMAG_SHELL")
    if override:
        candidate = shutil.which(override) or override
        if not os.path.isfile(candidate):
            raise RuntimeError(
                f"AUTOMAG_SHELL points at {override}, which is not an executable.")
        if _is_wsl_stub(candidate):
            raise RuntimeError(
                f"AUTOMAG_SHELL points at the WSL launcher {candidate}: it cannot "
                "run automag's job scripts, which live on the Windows drives. "
                "Point it at Git for Windows (…\\Git\\bin\\bash.exe) instead.")
        return candidate
    if os.name != "nt":
        return "/bin/bash" if os.path.exists("/bin/bash") else None
    bundled = code_root() / "external" / "shell" / "usr" / "bin" / "bash.exe"
    if bundled.is_file():
        # A Windows bundle ships its own MSYS bash: the same shell everywhere,
        # no Git for Windows needed on the target machine and no chance of
        # picking up the WSL launcher from System32.
        return str(bundled)
    candidates = []
    for name in ("bash", "sh"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    roots = (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"),
             os.environ.get("ProgramFiles(x86)"))
    for root in roots:
        if not root:
            continue
        for parts in (("Git", "bin", "bash.exe"),
                      ("Git", "usr", "bin", "bash.exe")):
            candidates.append(os.path.join(root, *parts))
    wsl_only = None
    for candidate in candidates:
        if not os.path.isfile(candidate):
            continue
        if _is_wsl_stub(candidate):
            wsl_only = wsl_only or candidate
            continue
        return candidate
    if wsl_only:
        raise RuntimeError(
            "only the WSL launcher "
            f"({wsl_only}) was found, and it cannot run automag's job scripts "
            "(WSL sees the Windows drives as /mnt/<drive>).  Install Git for "
            "Windows (https://git-scm.com) or set AUTOMAG_SHELL to a "
            "bash.exe such as C:\\Program Files\\Git\\bin\\bash.exe.")
    return None


def shell_argv(command):
    """Argument list running one shell line, or ``None`` for the system shell."""
    shell = posix_shell()
    if shell:
        return [shell, "-c", command]
    return None


def script_launcher() -> str:
    """Command word that runs a shell script: ``sh``, or bash on Windows.

    Quoted, so that it can be embedded in a shell line whose executable path
    contains spaces (``C:\\Program Files\\Git\\bin\\bash.exe``).
    """
    shell = posix_shell()
    if shell and os.name == "nt":
        return shlex.quote(shell)
    return "sh"


def script_argv(script):
    """Argument list that runs one shell script without a wrapping shell."""
    shell = posix_shell()
    if shell and os.name == "nt":
        return [shell, str(script)]
    return ["sh", str(script)]


def frozen() -> bool:
    """True when running from the single-file (PyInstaller) build."""
    return bool(getattr(sys, "frozen", False))


def code_root() -> Path:
    """Return the directory that contains the ``automag`` sources.

    In a frozen build the sources are unpacked to ``sys._MEIPASS``.
    """
    bundle = getattr(sys, "_MEIPASS", None)
    if frozen() and bundle:
        return Path(bundle).resolve()
    for variable in ("AUTOMAG_CODE_PATH", "AUTOMAG_PATH"):
        value = os.environ.get(variable)
        if value:
            path = Path(value).expanduser()
            if path.is_dir():
                return path.resolve()
    return Path(__file__).resolve().parents[1]


def helper_command(relative_path, args="") -> str:
    """Return the shell command that runs one of automag's helper scripts.

    In a source checkout the script is executed with the current ``python``.
    In a frozen build the helpers live inside the executable, so the
    executable itself is asked to run the script (``--run-helper``).

    ``AUTOMAG_HELPER_PYTHON`` overrides both: an external interpreter is used
    with ``PYTHONPATH`` pointing at the bundle.  This is how a small build
    (without torch) can still evaluate prophet_spin - the machine's own Python
    and torch do the work while the pipeline itself stays frozen.
    """
    relative_path = str(relative_path).replace(os.sep, "/")
    external = os.environ.get("AUTOMAG_HELPER_PYTHON")
    if external:
        command = (f'PYTHONPATH={code_root()}:$PYTHONPATH '
                   f'"{external}" "{code_root() / relative_path}"')
    elif frozen():
        command = f'"{sys.executable}" --run-helper {relative_path}'
    else:
        # The interpreter running automag, not whatever ``python`` PATH happens
        # to yield: the job script runs in a fresh shell where a bare ``python``
        # may be a different environment without torch/pymatgen (this is exactly
        # what happened in the Windows bundle's source checkout).
        command = f'"{sys.executable}" "{code_root() / relative_path}"'
    if args:
        command = f"{command} {args}"
    return command


PROPHET_MODEL_NAME = "prophet-v1-mag.pt"
PROPHET_HEAD_NAME = "prophet-v1-mag-head.pt"


def models_dir() -> Path:
    """Directory holding the checkpoints bundled with automag.

    In a frozen build PyInstaller copies ``--add-data models:models`` next to
    the sources (``sys._MEIPASS/models``), so the same relative path works for
    a source checkout and for ``dist/run_automag``.
    """
    return code_root() / "models"


def model_file(name: str) -> Path:
    """Absolute path of one of the Prophet model files.

    Resolution order:

    1. the environment (``PROPHET_MODEL`` for the energy model,
       ``PROPHET_HEAD`` for the moment head) - this is what a build made with
       ``--no-models`` relies on;
    2. the copy bundled with automag (``models/`` in a checkout,
       ``<bundle>/_internal/models`` in the frozen build).
    """
    variable = {"prophet-v1-mag.pt": "PROPHET_MODEL",
                "prophet-v1-mag-head.pt": "PROPHET_HEAD"}.get(name)
    if variable:
        value = os.environ.get(variable)
        if value:
            path = Path(value).expanduser()
            if path.is_file():
                return path.resolve()
            raise FileNotFoundError(
                f"{variable} points at {path}, which does not exist.")
    path = models_dir() / name
    if not path.is_file():
        hint = f"set {variable}" if variable else "pass an explicit 'model_path'"
        raise FileNotFoundError(
            f"Model file '{name}' is missing from {models_dir()} - {hint}, or "
            "put the checkpoints of https://huggingface.co/kairosmaterials "
            "into that directory."
        )
    return path


def data_root() -> Path:
    """Return the directory where calculation results are stored.

    ``AUTOMAG_WORKDIR`` takes precedence.  If it is not set, fall back to
    ``AUTOMAG_PATH`` (the historical behaviour) and finally to the code root.
    """
    for variable in ("AUTOMAG_WORKDIR", "AUTOMAG_PATH"):
        value = os.environ.get(variable)
        if value:
            return Path(value).expanduser().resolve()
    return code_root()


def calcfold() -> Path:
    """Directory holding raw calculation inputs/outputs."""
    return data_root() / "CalcFold"


def geometries_dir() -> Path:
    """Directory holding the POSCAR files of the current project."""
    return data_root() / "geometries"
