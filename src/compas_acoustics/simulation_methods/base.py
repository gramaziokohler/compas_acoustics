"""The contract of the simulation methods.

Every method takes a :class:`SimulationContext` and returns one :class:`~compas_acoustics.ir.ImpulseResponse`
per source-receiver pair, keyed ``'<receiver guid>_<source guid>'``, so that responses can be compared, mixed,
analysed and auralised alike:

1. the **package scale**: free-field direct sound ``1 / (4 pi r)`` on its geometric sample,
   ``generation['scale'] == 'package'``;
2. the context's sample rate;
3. ``generation['method'] == method.name``, the settings and ``generation['scene']``, the name of the scene simulated;
4. a stated channel convention: mono, ambisonic (``ambisonic_order``, ``normalization``, ``channel_order``) or
   binaural (ears left then right, no ``ambisonic_order``);
5. peak-normalized views by default, the raw level through ``denormalized()``.
"""

from __future__ import annotations

import numbers
import warnings
from abc import ABC
from abc import abstractmethod
from dataclasses import dataclass
from dataclasses import field
from typing import ClassVar

import numpy as np

from compas_acoustics.room.geometry import RoomGeometry

__all__ = ["SimulationContext", "SimulationMethod", "image_source_search_seconds"]

#: The warning of a room with many faces; the worker drops it from a run's warnings, as the Scene component shows it.
SLOW_FACE_COUNT = "The room has {} faces (from {} drawn): simulations will be slow. Simplify the model."


def _seed(seed):
    """A method's ``seed`` as the int to seed with: True is 42, False or None no seed."""
    if seed is None or isinstance(seed, (bool, np.bool_)):
        return 42 if seed else None
    if isinstance(seed, numbers.Integral):
        return int(seed)
    raise ValueError(f"seed must be True, False or an int, not {seed!r}")


def image_source_search_seconds(n_faces: int, order: int, n_receivers: int = 1) -> float:
    """The package's order-of-magnitude estimate of the image source search time of one source in seconds, for
    warnings.

    The search visits every image, about ``n_faces / 1.9`` times as many per order, and tests each against every
    receiver, which takes about a quarter of the time an image takes itself. The constants are fitted to searches timed
    with pyroomacoustics 0.11 in rooms of 21 to 798 faces, which from order 2 on took between 0.3 and 2.3 times the
    estimate; the times depend on the machine.
    """
    return (8e-8 + 2e-8 * n_receivers) * (n_faces / 1.9) ** order


def _warn_if_the_search_is_slow(geometry, order: int, n_receivers: int) -> None:
    seconds = image_source_search_seconds(len(geometry.faces), order, n_receivers)
    if seconds > 30.0:
        when = "hours" if seconds > 3600.0 else "minutes" if seconds > 120.0 else "tens of seconds"
        warnings.warn(
            f"The image source search over {len(geometry.faces)} faces up to order {order} may take {when} or more per source "
            f"(it grows about {len(geometry.faces) / 1.9:.0f}x per order, and with the number of receivers, here {n_receivers}). "
            "Lower image_source_order (ray tracing supplies the later reflections), or simplify the geometry (coplanar faces "
            "are merged already; curved surfaces need fewer faces).",
            UserWarning,
            stacklevel=3,
        )


def _warn_if_scattering_is_averaged(geometry) -> None:
    """Warn where a trace without ``per_band_scattering`` scatters a band by other than its own coefficients."""
    varying = [f"'{name}'" for name, m in geometry.materials.items() if m.scattering is not None and np.ptp(m.scattering) > 0.0]
    if varying:
        named = varying[:3] + [f"{len(varying) - 3} more"] if len(varying) > 3 else varying
        names = named[0] if len(named) == 1 else ", ".join(named[:-1]) + " and " + named[-1]
        scatter, their = ("scatters", "its") if len(varying) == 1 else ("scatter", "their")
        warnings.warn(
            f"{names} {scatter} differently in each frequency band, but this simulation uses {their} average for all of them. Reverberation times "
            "can be wrong, especially in rooms with uneven absorption. For accurate results, set per_band_scattering=True (up to 7 times slower).",
            UserWarning,
            stacklevel=3,
        )


@dataclass
class SimulationContext:
    """What every method sees, built once per :meth:`Scene.simulate`."""

    scene: object
    geometry: object  # RoomGeometry
    sources: list  # inside the room
    receivers: list  # inside the room
    sampling_rate: int
    outside: list = field(default_factory=list)  # names of sources and receivers outside the room

    @classmethod
    def from_scene(cls, scene) -> "SimulationContext":
        """The scene's room at its sampling rate, and the sources and receivers inside it (the others warn)."""
        geometry = RoomGeometry.from_scene(scene)
        if not geometry.is_closed:
            if "boundary" not in geometry.face_roles:
                raise ValueError("The scene has no boundary surfaces (role='boundary'): close the room to simulate.")
            n = len(geometry.open_edges)
            raise ValueError(f"The room is open at {n} edges: close it to simulate. scene.check() lists them.")
        from compas_acoustics.room import check

        if geometry.face_count > check.FACE_COUNT_LIMIT:
            warnings.warn(
                SLOW_FACE_COUNT.format(geometry.face_count, geometry.drawn_face_count),
                UserWarning,
                stacklevel=3,
            )
        sources, receivers, outside = [], [], []
        for kind, items, inside in (("Source", scene.sources, sources), ("Receiver", scene.receivers, receivers)):
            for item in items:
                if geometry.is_inside(item.position):
                    inside.append(item)
                else:
                    outside.append(item.name)
                    warnings.warn(f"{kind} '{item.name}' is outside the room and will not be simulated.", UserWarning, stacklevel=3)
        for source in sources:
            for receiver in receivers:
                # the free-field spreading 1 / (4 pi r) is undefined there
                if np.linalg.norm(np.subtract(source.position, receiver.position)) < 1e-3:
                    raise ValueError(f"Source '{source.name}' and receiver '{receiver.name}' are at the same position; move one of them.")
        return cls(scene=scene, geometry=geometry, sources=sources, receivers=receivers, sampling_rate=scene.sampling_rate, outside=outside)

    @staticmethod
    def key(source, receiver) -> str:
        return f"{receiver.guid}_{source.guid}"


class SimulationMethod(ABC):
    """A way to compute impulse responses. See the module docstring for the output contract."""

    #: ``generation['method']``, and the IR graph attribute the results are stored under
    name: ClassVar[str] = ""
    #: The format of the responses: ``'mono'``, ``'ambisonic'`` or ``'binaural'``
    output = "mono"

    @abstractmethod
    def compute(self, context: SimulationContext) -> dict:
        """One response per source-receiver pair, keyed ``'<receiver guid>_<source guid>'``."""
