[![Made with COMPAS](https://compas.dev/badge.svg)](https://compas.dev)

# compas_acoustics

compas_acoustics simulates, analyses and auralises the acoustics of rooms modelled with COMPAS or in Rhino and Grasshopper. It computes impulse responses with the image source method and ray tracing (Mono), and with a hybrid engine of image sources, edge diffraction and a directional feedback delay network (Binaural, Ambisonics); it derives room acoustic parameters (ISO 3382) from them and convolves them with anechoic recordings to listen to a design.

## Features

- **Simulation methods**: `Mono` (image sources and ray tracing, with pyroomacoustics), `Binaural` and `Ambisonics` (a hybrid of image sources, edge diffraction and a directional feedback delay network), all through `scene.simulate`.
- **Analysis**: reverberation times, clarity and definition, direct-to-reverberant ratio, lateral fraction, stage support, strength and STI from an impulse response (`Analyser`).
- **Auralisation**: convolve mono, binaural or ambisonic responses with anechoic recordings (`Auraliser`), and play them (`AudioPlayer`).
- **Materials library**: 89 absorbing and scattering materials in categories, searchable from Python and Grasshopper.
- **Grasshopper plugin**: components for Rhino 8 on Windows x64 and macOS 14 or newer on Apple silicon that run every computation in a Python worker.

## Installation

This version, 0.2.2.1, is not on PyPI or the Yak server: build it from this repository and install what the build
makes. `docs/installation.md` has the details. It runs on Windows x64 and macOS 14 or newer on Apple silicon, and on Linux x86-64 in Python: the lock file
pins a PyTorch with no wheel for Intel Macs, macOS before 14 or Windows on ARM, and an embreex with none for Linux on ARM.

**Build** (Python 3.12, [uv](https://docs.astral.sh/uv/) and the .NET SDK):

```bash
pip install -e ".[dev]"
invoke yakerize
```

It writes the wheel `dist/compas_acoustics-0.2.2.1-py3-none-any.whl` and the Yak package
`dist/yak_package/compas_acoustics-0.2.2.1-rh8_0-any.yak`, which carries the wheel and the lock file
`worker-lock.txt` of the worker's dependencies.

**Python** (3.12): the dependencies at the versions and hashes of the lock file, then the wheel:

```bash
uv venv --python 3.12.10
uv pip install --require-hashes -r worker-lock.txt
uv pip install --no-deps dist/compas_acoustics-0.2.2.1-py3-none-any.whl
```

**Rhino 8 / Grasshopper** (Windows x64 and macOS 14 or newer on Apple silicon): drag the `.yak` onto Rhino's window to install it, and restart Rhino.
Then place the **Worker** component (Util panel) in Grasshopper and press **Install**: it creates the worker,
the Python 3.12 environment the components compute in, from the wheel and the lock file in the Yak package.

For development:

```bash
git clone https://github.com/gramaziokohler/compas_acoustics.git
cd compas_acoustics
pip install -e ".[dev]"
```

## Getting started

Every simulation method runs through `scene.simulate`:

```python
import compas_acoustics as ca

scene = ca.Scene("room")
scene.add_acoustic_objects(ca.AcousticObjectsLibrary.shoebox_room(8, 6, 3, materials=ca.AcousticMaterial("wall", 0.2, 0.1)))
scene.add_source(ca.Source("talker", 2, 2, 1.6))
scene.add_receiver(ca.Receiver("listener", 6, 4, 1.2, direction=[-1, -0.5, 0]))

mono = scene.simulate(ca.Mono(ray_tracing=True))  # pyroomacoustics: image sources + ray tracing
binaural = scene.simulate(ca.Binaural())
ambisonics = scene.simulate(ca.Ambisonics(sh_order=1))  # ACN/SN3D, for a decoder elsewhere

speech = ca.Defaults().ANECHOIC_SOUNDFILES_LIBRARY_PATH + "/female_speech.wav"
signal = ca.Auraliser(list(binaural.values()), anechoic_sounds=[speech]).convolve()  # (samples, 2)
```

`Auraliser` convolves and keeps the format of its responses: mono, binaural, or ambisonic ACN/SN3D (AmbiX) to save as a
multichannel file for an ambisonic decoder elsewhere. There is no ambisonic-to-binaural or stereo decoder: for headphones,
simulate with `Binaural`.

## Grasshopper plugin development

The plugin is `src/compas_acoustics_ghcsharp/CompasAcoustics.sln`: build it with `invoke build-gha` (or `dotnet build`).
Each component takes its names, descriptions, ports and icon from `src/compas_acoustics_ghcsharp/CompasAcoustics.Grasshopper/Components/Specs/<CA_name>/`.
After a change to `src/compas_acoustics/pb/protobuf_defs/.../acoustics.proto`, run `invoke generate` (Python and C# bindings).

## Materials library

Materials are grouped in categories (`MaterialCategory`). To update the materials that come from pyroomacoustics, run:

```bash
python tools/import_backend_materials.py
```

## Documentation

For further "getting started" instructions, a tutorial, examples, and an API reference,
please check out the online documentation here: [compas_acoustics docs](https://gramaziokohler.github.io/compas_acoustics):
concepts, installation, a Python and a Grasshopper track with examples, a reference of every Grasshopper component, and
the API reference.

## License

The code is released under the [MIT license](https://github.com/gramaziokohler/compas_acoustics/blob/main/LICENSE). The package also ships data under its own licences, some
stricter than MIT: the HRTF set of `Binaural` is CC BY-SA 3.0 (share-alike), and the two speech recordings are
CC BY-NC 4.0 (no commercial use). The [License and credits](https://gramaziokohler.github.io/compas_acoustics/latest/license.html)
page lists every source and its licence.

## Issue Tracker

If you find a bug or if you have a problem with running the code, please file an issue on the [Issue Tracker](https://github.com/gramaziokohler/compas_acoustics/issues).
