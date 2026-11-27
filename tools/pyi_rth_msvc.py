"""Replace the stale MSVC C++ runtime inside a one-file build.

PyInstaller collects the ``msvcp140.dll`` that ships with the interpreter
(14.26 on a current install) and unpacks it next to the application in the
``_MEIxxxx`` directory, which comes first in the DLL search order.  torch's
``c10.dll`` is built against a newer runtime, so ``import torch`` dies with
``WinError 1114`` ("DLL initialization routine failed") although the same
environment works from source - the shadowed file is the whole difference.

A one-file build has no directory to patch after the build, so the runtime is
replaced at start-up, before any application module imports torch.  In a
directory (``--onedir``) build the same fix is done by
``refresh_msvc_runtime()`` at build time and this hook does nothing.

.. codeauthor:: Automag contributors
"""

import os
import shutil
import sys

#: DLLs of the MSVC 2015-2022 C++ runtime PyInstaller may have collected.
RUNTIME_DLLS = ("msvcp140.dll", "MSVCP140_ATOMIC_WAIT.dll")


def _onefile_extraction_dir():
    """The temporary directory of a one-file build, or ``None``."""
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return None
    if os.path.normcase(os.path.abspath(base)) == os.path.normcase(
            os.path.abspath(os.path.dirname(sys.executable))):
        # A directory build: _MEIPASS is the bundle itself, patched at build
        # time - never touch the shipped files at run time.
        return None
    return base


def _replace(builtin, system32):
    """Put the newer system runtime in place of the bundled copy."""
    try:
        if os.path.getsize(system32) == os.path.getsize(builtin):
            return False
    except OSError:
        return False
    try:
        shutil.copy2(system32, builtin)
        return True
    except OSError:
        # Locked (already loaded) or read-only: hide it instead, the loader
        # then falls back to the system copy.
        try:
            os.remove(builtin)
            return True
        except OSError:
            return False


def _fix():
    base = _onefile_extraction_dir()
    if base is None or os.name != "nt":
        return
    system32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                            "System32")
    replaced = []
    for name in RUNTIME_DLLS:
        builtin = os.path.join(base, name)
        source = os.path.join(system32, name)
        if os.path.isfile(builtin) and os.path.isfile(source):
            if _replace(builtin, source):
                replaced.append(name)
    if replaced and os.environ.get("AUTOMAG_VERBOSE"):
        print(f"MSVC runtime refreshed from {system32}: {', '.join(replaced)}")


_fix()
