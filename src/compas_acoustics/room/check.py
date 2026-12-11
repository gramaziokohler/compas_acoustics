"""What a scene's geometry looks like before a simulation: whether the room closes, where not, and how many faces
it has."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from typing import Tuple

from compas.geometry import Line

from .geometry import RoomGeometry

#: Faces after welding and merging above which a simulation is slow (measured: a closed room of 300 triangulated
#: faces simulates with ``Mono()`` in about 20 s, 428 faces in about 73 s).
FACE_COUNT_LIMIT = 300

_LISTED_EDGES = 10


@dataclass(frozen=True)
class ModelCheck:
    """The state of a scene's room geometry, as :meth:`Scene.check <compas_acoustics.Scene.check>` reports it.

    Attributes
    ----------
    is_closed : bool
        Whether the boundary surfaces close a volume.
    open_edges : tuple of :class:`compas.geometry.Line`
        Every edge that prevents the boundary from closing (open or shared by more than two faces).
    face_count : int
        The faces of the room after welding and merging coplanar neighbours.
    drawn_face_count : int
        The polygons the scene supplied.
    has_boundary : bool
        Whether any surface has ``role='boundary'``.
    volume : float, optional
        The air volume in m³; ``None`` unless the room is closed.
    area : float, optional
        The surface area exposed to the air in m², open room or not; ``None`` for a scene without surfaces.
    """

    is_closed: bool
    open_edges: Tuple[Line, ...]
    face_count: int
    drawn_face_count: int
    has_boundary: bool
    volume: Optional[float] = None
    area: Optional[float] = None

    @property
    def too_many_faces(self) -> bool:
        """Whether the room has more faces than :data:`FACE_COUNT_LIMIT`, so simulations will be slow."""
        return self.face_count > FACE_COUNT_LIMIT

    @classmethod
    def of(cls, scene) -> ModelCheck:
        """Check a scene's geometry.

        Parameters
        ----------
        scene : :class:`~compas_acoustics.Scene`

        Returns
        -------
        :class:`ModelCheck`
            A scene without acoustic objects checks as open, with no faces.

        Raises
        ------
        ValueError
            If the scene's geometry is invalid (an object without a material, two different materials with one
            name, a face of zero area), as :meth:`RoomGeometry.from_scene` raises it.
        """
        if not scene.acoustic_objects:
            return cls(is_closed=False, open_edges=(), face_count=0, drawn_face_count=0, has_boundary=False)
        # the check reports an open room itself; other warnings (units, collapsed faces) still reach the user.
        # No warnings.catch_warnings here: it swaps process-wide state, and the worker checks scenes on one thread
        # while a simulation records its warnings on another
        geometry = RoomGeometry.from_scene(scene, _warn_open=False)
        return cls(
            is_closed=geometry.is_closed,
            open_edges=tuple(Line(list(a), list(b)) for a, b in geometry.open_edges),
            face_count=geometry.face_count,
            drawn_face_count=geometry.drawn_face_count,
            has_boundary="boundary" in geometry.face_roles,
            volume=geometry.volume if geometry.is_closed else None,
            area=geometry.surface_area,
        )

    def __str__(self) -> str:
        if self.is_closed:
            lines = [f"Closed: {self.volume:g} m³"]
        elif self.open_edges:
            lines = [f"Open: {len(self.open_edges)} open or non-manifold edges"]
        elif self.face_count == 0:
            lines = ["Open: the scene has no acoustic surfaces"]
        elif not self.has_boundary:
            lines = ["Open: no boundary surfaces (role='boundary')"]
        else:
            lines = ["Open: the boundary surfaces do not close a volume"]
        faces = f"Faces: {self.face_count}"
        if self.drawn_face_count != self.face_count:
            faces += f" (from {self.drawn_face_count} drawn)"
        if self.too_many_faces:
            faces = f"Faces: {self.face_count} (from {self.drawn_face_count} drawn): simulations will be slow"
        lines.append(faces)
        for line in self.open_edges[:_LISTED_EDGES]:
            lines.append(f"  {_point(line.start)} -> {_point(line.end)}")
        if len(self.open_edges) > _LISTED_EDGES:
            lines.append(f"  ... and {len(self.open_edges) - _LISTED_EDGES} more")
        return "\n".join(lines)


def _point(point) -> str:
    return "({:.3f}, {:.3f}, {:.3f})".format(*point)
