# A simple simulation in a shoebox room

This example builds a shoebox room from scratch in Python, gives each of its surfaces its own material, simulates the
room's impulse response with image sources and ray tracing, and analyses it. You can follow it step by step, or jump
to [the whole script](#the-whole-script) and run it right away.

A similar simulation in Grasshopper: [A simple simulation in a shoebox room](../../../grasshopper/examples/simple_simulation_shoebox/index.md).

## Setup

Create a new environment and install COMPAS Acoustics and the COMPAS viewer.
```bash
conda create -n acoustics python=3.12
conda activate acoustics
pip install compas_acoustics compas_viewer
```

Create a python file called `simple_simulation_shoebox.py`. Each of the following steps adds a few lines to it.

## Simulate a shoebox room

A simulation needs three things: a scene that holds the room, the sources and the receivers; materials that tell the
simulation how each surface absorbs and scatters sound; and a method that computes the sound's travel from each source
to each receiver.

### First step: a source and a receiver

Let's start with an empty scene and place a source and a receiver in it. Their directions make them face each other.

```python
from compas.geometry import Vector

import compas_acoustics as ca

scene = ca.Scene(name="Demo Scene", description="This is a demo scene.")

source = ca.Source(x=4.0, y=3.0, z=1.5, name="source", direction=Vector(-3, -2, 0))
receiver = ca.Receiver(x=1.0, y=1.0, z=1.1, name="receiver", direction=Vector(3, 2, 0))

scene.add_source(source)
scene.add_receiver(receiver)
```

### Second step: the materials

Now let's create the materials for the room's surfaces. Each material lists how much sound it absorbs and how much
it scatters in each octave band. A single number applies the same coefficient to every band.

```python
concrete = ca.AcousticMaterial(
    name="concrete",
    absorption_coefficients=[0.01, 0.01, 0.02, 0.02, 0.02, 0.05, 0.05],
    scattering_coefficients=[0.01, 0.01, 0.03, 0.05, 0.1, 0.1, 0.1],
)
brickwall = ca.AcousticMaterial(
    name="brickwall",
    absorption_coefficients=[0.01, 0.02, 0.02, 0.03, 0.03, 0.04, 0.04],
    scattering_coefficients=[0.01, 0.01, 0.03, 0.05, 0.2, 0.25, 0.3],
)
carpet = ca.AcousticMaterial(
    name="carpet",
    absorption_coefficients=[0.07, 0.31, 0.49, 0.81, 0.66, 0.54, 0.48],
    scattering_coefficients=0.2,
)
acoustic_plaster = ca.AcousticMaterial(
    name="acoustic_plaster",
    absorption_coefficients=[0.17, 0.36, 0.66, 0.65, 0.62, 0.68, 0.80],
    scattering_coefficients=0.2,
)
```

### Third step: the room

The library of acoustic objects builds a shoebox room from its dimensions. We pass it one material per surface and
add the room to the scene.

```python
room = ca.AcousticObjectsLibrary.shoebox_room(
    length=5,
    width=4,
    height=3,
    materials={
        "floor": carpet,
        "left_wall": brickwall,
        "front_wall": acoustic_plaster,
        "right_wall": acoustic_plaster,
        "back_wall": brickwall,
        "ceiling": concrete,
    },
)
scene.add_acoustic_objects(room)
```

### Fourth step: check the scene

Before we go on, let's look at the scene. The COMPAS viewer shows the room, the source in green and the receiver in
red, and it marks any open edge of the room in red. This line only serves this check, so the whole script at the end
leaves it out. Close the viewer to let the script go on.

```python
scene.display_in_viewer()
```

![The room, the source and the receiver in the COMPAS viewer](scene.png)

### Fifth step: simulate

The scene is ready, so we can simulate it. The `Mono` method finds the early reflections with image sources and the
late ones with ray tracing. It returns one room impulse response for each source-receiver pair.

```python
rirs = scene.simulate(ca.Mono(ray_tracing=True, n_rays=10000, air_absorption=True))
```

### Sixth step: analyse

Our scene has a single source and a single receiver, so it has a single impulse response. The analyser computes the
room acoustic parameters from it, prints them as a table and plots the reverberation time.

```python
ir = next(iter(rirs.values()))
analyser = ca.Analyser(ir)
analyser.analyse()
analyser.print_table()
analyser.plot("T30")
```

Now we can run the script:
```bash
python simple_simulation_shoebox.py
```

The terminal shows the parameters per octave band. Your numbers can differ a little, because the random numbers of the
rays depend on how many cores your computer has:

```text
                   125     250     500    1000    2000    4000    8000
----------------------------------------------------------------------
EDT               1.39     0.6     0.3    0.08    0.23    0.21    0.15
T20               1.45    0.79    0.36    0.24    0.22    0.21    0.17
T30               1.35    0.93    0.32     0.2    0.21     0.2    0.17
C50              -1.57    2.28   10.21   17.75   13.56    15.2   17.54
C80               0.79    7.75    13.8   25.44   22.29   23.84   28.78
D50              41.07   62.81    91.3   98.35   95.78   97.07   98.27
DRR             -15.08   -8.18   -2.59   -5.55   -7.42   -5.01   -5.58
Ts              0.1079  0.0449   0.019  0.0103  0.0158  0.0144  0.0119
STI               0.54    0.65    0.83    0.95    0.87    0.89    0.92
G                27.68    22.6   16.96   21.18   19.17   19.06   18.22
SPL             127.68   122.6  116.96  121.18  119.17  119.06  118.22
LF                 nan     nan     nan     nan     nan     nan     nan
LFC                nan     nan     nan     nan     nan     nan     nan
```

And a window opens with the reverberation time of the room:

![The reverberation time T30 of the room, per octave band](figure_1.png)

## The whole script

Here is the whole script in one piece, ready to copy, paste and run. You can also download it:
[simple_simulation_shoebox.py](simple_simulation_shoebox.py).

```python
--8<-- "docs/python/examples/simple_simulation_shoebox/simple_simulation_shoebox.py"
```

## Conclusion

We've simulated a shoebox room and analysed its acoustics with a few lines of Python! From here, try other materials
on the surfaces and see how the reverberation time changes, or swap the shoebox for your own room with
[A room from OBJ files](../obj/index.md).
