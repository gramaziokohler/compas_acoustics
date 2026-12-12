"""Create the worker's environment: a uv-managed CPython 3.12.10 with compas_acoustics, recorded in CONFIG.

For Python scripts; in Grasshopper the Worker component's Install does this. Run with a Python that has
compas_acoustics, with the wheel to install and the lock file of its dependencies (``worker-lock.txt``),
nothing from PyPI but what the lock pins and hashes::

    python -m compas_acoustics.worker.install --wheel compas_acoustics-<version>-py3-none-any.whl --lock <lock>
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from compas_acoustics.worker import CONFIG
from compas_acoustics.worker import stop_running_workers

__all__ = ["WORKER_HOME", "install_worker"]

WORKER_HOME = Path.home() / ".compas_acoustics" / "worker"


def _uv():
    target = Path(tempfile.mkdtemp(prefix="compas_acoustics_uv_"))
    subprocess.run([sys.executable, "-I", "-m", "pip", "--isolated", "install", "--disable-pip-version-check", "--target", str(target), "uv==0.7.5"], check=True)
    for candidate in ("bin/uv", "bin/uv.exe", "Scripts/uv.exe"):
        if (target / candidate).exists():
            return str(target / candidate)
    raise RuntimeError(f"uv was installed into {target}, but its executable was not found there.")


def install_worker(wheel, lock, home=WORKER_HOME, config=CONFIG, python_version="3.12.10"):
    """Create the worker environment in ``home`` and record its interpreter in ``config``; returns the interpreter."""
    # checked before anything is stopped or deleted, so that a wrong path leaves the installed worker as it is
    for path in (wheel, lock):
        if not Path(path).is_file():
            raise FileNotFoundError(f"{path} is not a file; the worker is left as it is.")
    uv = _uv()
    home, config = Path(home), Path(config)
    # Run from Rhino, PYTHONPATH is on its 3.9 packages; the worker's 3.12 must not load them
    env = {name: value for name, value in os.environ.items() if name not in ("PYTHONHOME", "PYTHONPATH")}
    # A running worker holds the files of the environment open, which Windows does not let go of
    stop_running_workers()
    shutil.rmtree(home, ignore_errors=True)
    subprocess.run([uv, "venv", "--python", python_version, str(home)], check=True, env=env)
    python = home / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    # The lock pins and hashes every dependency; a hashed requirements file puts uv in hash-checking mode for every
    # requirement, so the wheel goes in on its own
    subprocess.run([uv, "pip", "install", "--python", str(python), "--require-hashes", "-r", str(Path(lock).resolve())], check=True, env=env)
    subprocess.run([uv, "pip", "install", "--python", str(python), "--no-deps", "compas_acoustics @ {}".format(Path(wheel).resolve().as_uri())], check=True, env=env)
    # The first import of the scientific stack is slow; do it here, not on the first Grasshopper call
    subprocess.run([str(python), "-c", "import compas_acoustics.simulation_methods as m; m.Binaural"], check=True, env=env)
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"python": str(python)}))
    return python


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wheel", required=True)
    parser.add_argument("--lock", required=True, help="the lock file of the worker's dependencies, worker-lock.txt")
    parser.add_argument("--home", default=str(WORKER_HOME))
    parser.add_argument("--config", default=str(CONFIG))
    args = parser.parse_args()
    print("Worker Python:", install_worker(args.wheel, args.lock, args.home, args.config))
