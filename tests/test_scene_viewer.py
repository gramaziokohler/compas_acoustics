import pytest
from compas.colors import Color

try:
    import compas_viewer  # noqa: F401
except ImportError as error:  # not installed, or its Qt does not load (a Linux runner has no libEGL)
    pytest.skip("compas_viewer does not load: {}".format(error), allow_module_level=True)

from model_check_scenes import closed_scene_with_pair  # noqa: E402
from model_check_scenes import scene_missing_one_wall_with_pair  # noqa: E402


def test_a_closed_scene_shows_its_objects_sources_and_receivers_only():
    viewer = closed_scene_with_pair().display_in_viewer(show=False)
    names = [o.name for o in viewer.scene.root.children]
    assert not any(n.startswith("open_edge") for n in names) and "src" in names and "rcv" in names


def test_an_open_scene_adds_its_open_edges_in_red():
    viewer = scene_missing_one_wall_with_pair().display_in_viewer(show=False)
    edges = [o for o in viewer.scene.root.children if o.name.startswith("open_edge")]
    assert len(edges) == 4 and all(o.linecolor == Color.red() for o in edges)
