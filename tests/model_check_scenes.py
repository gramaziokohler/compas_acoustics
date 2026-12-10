"""Scenes for the model check tests: a closed room, rooms missing a wall, and a scene of obstacles only.

``*_with_pair`` adds a source named ``"src"`` and a receiver named ``"rcv"`` inside the room.
"""

import numpy as np
from compas.datastructures import Mesh

from compas_acoustics import AcousticMaterial
from compas_acoustics import AcousticObject
from compas_acoustics import AcousticObjectsLibrary
from compas_acoustics import Receiver
from compas_acoustics import Scene
from compas_acoustics import Source

WALL = AcousticMaterial("wall", 0.2, 0.1)


def _with_pair(scene, source=(2.0, 2.0, 1.5), receiver=(5.0, 3.0, 1.5)):
    scene.add_source(Source("src", *source))
    scene.add_receiver(Receiver("rcv", *receiver))
    return scene


def closed_scene():
    """A 7 x 5 x 3 m shoebox, 105 m3, six faces."""
    scene = Scene("closed")
    scene.add_acoustic_objects(AcousticObjectsLibrary.shoebox_room(7, 5, 3, materials=WALL))
    return scene


def closed_scene_with_pair():
    return _with_pair(closed_scene())


def scene_missing_one_wall():
    """The shoebox without its last leaf: four open edges."""
    scene = Scene("open")
    scene.add_acoustic_objects(AcousticObjectsLibrary.shoebox_room(7, 5, 3, materials=WALL)[:-1])
    return scene


def scene_missing_one_wall_with_pair():
    return _with_pair(scene_missing_one_wall())


def _grid_wall(origin, u, v, grid, rng, name):
    """One wall as ``grid x grid`` squares cut into triangles; interior vertices move 5 mm off the plane."""
    origin, u, v = (np.asarray(x, dtype=float) for x in (origin, u, v))
    normal = np.cross(u, v)
    normal /= np.linalg.norm(normal)
    vertices = []
    for i in range(grid + 1):
        for j in range(grid + 1):
            point = origin + u * i / grid + v * j / grid
            if 0 < i < grid and 0 < j < grid:
                point = point + normal * rng.uniform(-0.005, 0.005)
            vertices.append(point.tolist())
    faces = []
    for i in range(grid):
        for j in range(grid):
            a = i * (grid + 1) + j
            b = a + 1
            c = a + grid + 2
            d = a + grid + 1
            faces += [[a, b, c], [a, c, d]]
    return AcousticObject(Mesh.from_vertices_and_faces(vertices, faces), WALL, name=name)


def triangulated_scene_missing_one_wall(grid, size=(10.0, 8.0, 4.0), seed=0, closed=False):
    """A box of jittered triangulated walls (``2 * grid ** 2`` faces each, the coplanar join cannot merge them), one
    wall left out unless ``closed``."""
    rng = np.random.default_rng(seed)
    x, y, z = size
    walls = [
        ("floor", (0, 0, 0), (x, 0, 0), (0, y, 0)),
        ("ceiling", (0, 0, z), (x, 0, 0), (0, y, 0)),
        ("front", (0, 0, 0), (x, 0, 0), (0, 0, z)),
        ("back", (0, y, 0), (x, 0, 0), (0, 0, z)),
        ("left", (0, 0, 0), (0, y, 0), (0, 0, z)),
        ("right", (x, 0, 0), (0, y, 0), (0, 0, z)),
    ]
    scene = Scene("triangulated")
    for name, origin, u, v in walls if closed else walls[:-1]:
        scene.add_acoustic_object(_grid_wall(origin, u, v, grid, rng, name))
    return scene


def triangulated_scene_missing_one_wall_with_pair(grid):
    return _with_pair(triangulated_scene_missing_one_wall(grid), (2.0, 2.0, 1.5), (7.0, 5.0, 1.5))


def obstacles_only_scene():
    """Two free-standing panels and no boundary."""
    scene = Scene("field")
    for name, corners in (
        ("a", [[0, 0, 0], [4, 0, 0], [4, 0, 3], [0, 0, 3]]),
        ("b", [[0, 0, 0], [0, 4, 0], [0, 4, 3], [0, 0, 3]]),
    ):
        scene.add_acoustic_object(AcousticObject(Mesh.from_vertices_and_faces(corners, [[0, 1, 2, 3]]), WALL, name=name, role="obstacle"))
    return scene


def obstacles_only_scene_with_pair():
    return _with_pair(obstacles_only_scene(), (1.0, 1.0, 1.5), (3.0, 2.0, 1.5))
