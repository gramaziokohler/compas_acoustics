# Installation

## Install in Python

`compas_acoustics` needs Python 3.11 or newer. This version, 0.2.2.1, is not on PyPI: build its wheel from this
repository and install it into a Python 3.12 environment with the dependencies of the lock file
`worker-lock.txt`, each at its pinned version and hash, the environment the Grasshopper worker runs in too. The
lock file installs on Windows x64 and macOS 14 or newer on Apple silicon, and on Linux x86-64; its PyTorch has no wheel
for Intel Macs, macOS before 14 or Windows on ARM, and its embreex none for Linux on ARM.

### Build

With Python 3.12, [uv](https://docs.astral.sh/uv/) and the .NET SDK, from the repository's root:

```bash
pip install -e ".[dev]"
invoke yakerize
```

It writes the wheel `dist/compas_acoustics-0.2.2.1-py3-none-any.whl` and the Yak package of the Grasshopper plugin,
`dist/yak_package/compas_acoustics-0.2.2.1-rh8_0-any.yak`, which carries the wheel and the lock file.

### Install

```bash
uv venv --python 3.12.10
uv pip install --require-hashes -r worker-lock.txt
uv pip install --no-deps dist/compas_acoustics-0.2.2.1-py3-none-any.whl
```

`uv venv` creates `.venv` in the current folder, which the two installs use; activate it to run Python in it.

## Install in Grasshopper

The Grasshopper components are a compiled plugin for Rhino 8 on Windows x64 and macOS 14 or newer on Apple silicon.

### Install

1. Build the Yak package as in [Build](#build) and drag `dist/yak_package/compas_acoustics-0.2.2.1-rh8_0-any.yak`
   onto Rhino's window to install it. Restart Rhino.
2. Once you are back in Rhino, start Grasshopper and look for the **COMPAS Acoustics** tab.
3. Place the **Worker** component from the Util panel in the canvas.
4. Press **Install** and wait until the component says *running*. To see the installation progress, plug the `log` output to a panel component.

Install creates the worker in `~/.compas_acoustics/worker` from the packages of the lock file, each at its pinned
version and hash, and the `compas_acoustics` wheel of the plugin's version. Both ship in the plugin's Yak package;
nothing of `compas_acoustics` comes from PyPI.

The first installation downloads the worker's packages so it takes a few minutes. Rhino stays responsive, and no restart is needed afterwards.

_If it says that Rhino's Python is not set up, run once the `ScriptEditor` command in Rhino and then press **Install** again._

When a worker is installed already, Install asks before it replaces it. During an installation, every Worker component
shows the same state, log and error, and Install and Restart are dimmed. No component can start a worker: one that
needs a new worker says that the worker is being installed. Recompute it when the Worker component says *running*.

### If an installation fails

* If it fails before the old worker is stopped, for example because the computer is offline, the installed worker
  stays.
* If it fails after that, no worker is recorded: press **Install** again.

The Worker component shows the error in red, or as a warning while a worker is running, until a worker starts. Its
`log` output shows what the installation has done.

### The worker

The worker starts with the first component that needs it (a few seconds; half a minute the first time) and stops
with Rhino.

The **Worker** component (Util panel) shows the worker's state, and its **Restart** stops the worker and starts it
again. Its **Open log** and every component's right-click menu (*Open worker log*) open the worker's log. See [Troubleshooting](troubleshooting.md) when the worker does not start. How the worker works, and
how to run it from another Python, is in the developer guide's [The Grasshopper worker](developer_guide/worker.md).

### Update

Build and install the new Yak package as above and restart Rhino, then press **Install** on the Worker component: it
replaces the worker with the plugin's new version.

### Uninstall

1. Uninstall `compas_acoustics` in Rhino's Package Manager and close Rhino.
2. Delete `~/.compas_acoustics/`, which holds the worker.

## Developer

To modify COMPAS Acoustics, install it from this repository with the "dev" requirements, `pip install -e ".[dev]"`,
as in [Build](#build). The developer guide's [Documentation](developer_guide/docs.md) describes how to build the
documentation.
