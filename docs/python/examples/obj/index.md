# A room from OBJ files

This example reads a room and a table from OBJ files instead of building the room from code. Each group in an OBJ
file becomes one acoustic object with its own material, so a room drawn in Rhino keeps its layers. The table stands
free in the room as an obstacle. The example simulates the room with image sources and ray tracing and analyses its
impulse response. You can follow it step by step, or jump to [the whole script](#the-whole-script) and run it right
away.

## Setup

Create a new environment and install COMPAS Acoustics and the COMPAS viewer.
```bash
conda create -n acoustics python=3.12
conda activate acoustics
pip install compas_acoustics compas_viewer
```

Download the two OBJ files of this example, [sample_room.obj](sample_room.obj) and
[sample_table.obj](sample_table.obj), into a new folder. Then create a python file called `obj.py` in the same
folder. Each of the following steps adds a few lines to it.

## Simulate a room from OBJ files

### First step: a source and a receiver

Let's start with an empty scene and place a source and a receiver in it.

```python
import os

import compas_acoustics as ca

scene = ca.Scene(name="Demo Scene", description="This is a demo scene.")

source = ca.Source(x=1.5, y=3.0, z=1.5, name="source_1")
receiver = ca.Receiver(x=2.0, y=2.0, z=1.0, name="receiver_1")

scene.add_source(source)
scene.add_receiver(receiver)
```

### Second step: the materials

Now let's create a material for each kind of surface in the room, and one for the table. Each material lists how much
sound it absorbs and how much it scatters in each octave band.

```python
concrete = ca.AcousticMaterial(
    name="concrete",
    absorption_coefficients=[0.01, 0.01, 0.02, 0.02, 0.02, 0.05, 0.05],
    scattering_coefficients=[0.01, 0.01, 0.03, 0.05, 0.1, 0.1, 0.1],
)
plasterboard = ca.AcousticMaterial(
    name="plasterboard",
    absorption_coefficients=[0.15, 0.1, 0.06, 0.04, 0.04, 0.05, 0.05],
    scattering_coefficients=[0.01, 0.01, 0.03, 0.05, 0.2, 0.1, 0.1],
)
glass = ca.AcousticMaterial(
    name="glass",
    absorption_coefficients=[0.1, 0.07, 0.05, 0.03, 0.02, 0.02, 0.02],
    scattering_coefficients=0.05,
)
plywood = ca.AcousticMaterial(
    name="plywood",
    absorption_coefficients=[0.18, 0.12, 0.1, 0.09, 0.08, 0.07, 0.07],
    scattering_coefficients=[0.05, 0.3, 0.03, 0.5, 0.6, 0.7, 0.7],
)
```

### Third step: the room

The room's OBJ file has one group per kind of surface, the way Rhino exports one group per layer. We read it into
one acoustic object per group, map each group name to a material, and add the room to the scene. The script finds
the OBJ files in its own folder.

```python
folder = os.path.dirname(os.path.abspath(__file__))

room = ca.AcousticObject.from_obj(
    os.path.join(folder, "sample_room.obj"),
    materials={
        "floor": concrete,
        "plasterboard": plasterboard,
        "glass": glass,
        "ceiling": concrete,
    },
    name="sample_room",
)
scene.add_acoustic_objects(room)
```

### Fourth step: the table

The table does not bound the room: it stands free inside it. We read it with a single material and give its group the
obstacle role, so the simulation reflects sound from both sides of its surfaces.

```python
table = ca.AcousticObject.from_obj(os.path.join(folder, "sample_table.obj"), materials=plywood, name="sample_table")
ca.AcousticObject.assign_roles_by_group(table, {"wood": "obstacle"})
scene.add_acoustic_objects(table)
```

### Fifth step: check the scene

Before we go on, let's look at the scene. The COMPAS viewer shows the room, the source in green and the receiver in
red, and it marks any open edge of the room in red. This line only serves this check, so the whole script at the end
leaves it out. Close the viewer to let the script go on.

```python
scene.display_in_viewer()
```

![The room, the table, the source and the receiver in the COMPAS viewer](scene.png)

### Sixth step: simulate and analyse

The scene is ready, so we can simulate it. The `Mono` method returns one room impulse response for each
source-receiver pair. Our scene has a single pair, so the analyser takes its impulse response, prints the room
acoustic parameters as a table and plots the reverberation time.

```python
rirs = scene.simulate(ca.Mono(ray_tracing=True, n_rays=10000, air_absorption=True))

ir = next(iter(rirs.values()))
analyser = ca.Analyser(ir)
analyser.analyse()
analyser.print_table()
analyser.plot("T30")
```

Now we can run the script:
```bash
python obj.py
```

The terminal shows the parameters per octave band. Your numbers can differ a little, because the random numbers of the
rays depend on how many cores your computer has:

```text
                   125     250     500    1000    2000    4000    8000
----------------------------------------------------------------------
EDT               1.86    3.03    3.39    4.11    3.63     2.0    0.93
T20               2.45     3.0    3.72    4.05    3.78    2.17    1.19
T30               2.38    2.96    3.61    4.16    3.82    2.39    1.25
C50              -2.45   -3.53   -1.84    -3.9   -3.27    0.11    3.64
C80                1.0   -2.19   -0.74   -2.56   -1.44    2.09    6.35
D50              36.25   30.71   39.56   28.93    32.0   50.64   69.81
DRR              -8.89   -7.37   -8.83  -10.11   -9.74   -7.07   -4.91
Ts              0.1179   0.192  0.1983  0.2526  0.2106  0.1021  0.0466
STI               0.47    0.39    0.44    0.38    0.41    0.53    0.67
G                26.52   26.99   28.87   30.01   29.63   27.25   25.21
SPL             126.52  126.99  128.87  130.01  129.63  127.25  125.21
LF                 nan     nan     nan     nan     nan     nan     nan
LFC                nan     nan     nan     nan     nan     nan     nan
```

And a window opens with the reverberation time of the room:

![The reverberation time T30 of the room, per octave band](figure_1.png)

## The whole script

Here is the whole script in one piece, ready to copy, paste and run next to the two OBJ files. You can also download
it: [obj.py](obj.py).

```python
--8<-- "docs/python/examples/obj/obj.py"
```

## Conclusion

We've simulated a room drawn in another tool and analysed its acoustics! From here, export your own room from Rhino as
an OBJ file, one layer per material, and map its group names to your materials.
