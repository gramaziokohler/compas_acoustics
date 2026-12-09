import warnings

from compas.geometry import Line

from compas_acoustics import Scene
from model_check_scenes import closed_scene
from model_check_scenes import obstacles_only_scene
from model_check_scenes import scene_missing_one_wall
from model_check_scenes import triangulated_scene_missing_one_wall


def test_a_closed_room_checks_clean():
    check = closed_scene().check()
    assert check.is_closed and check.open_edges == () and check.face_count == 6 and not check.too_many_faces
    assert str(check).startswith("Closed")


def test_a_closed_room_reports_its_volume():
    check = closed_scene().check()
    assert check.volume == 105.0 or abs(check.volume - 105.0) < 1e-9
    assert str(check).splitlines()[0] == "Closed: 105 m3"


def test_an_open_room_lists_its_edges_as_lines_without_warning_about_it():
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # the check reports; it does not warn that the room is open
        check = scene_missing_one_wall().check()
    assert not check.is_closed and len(check.open_edges) == 4
    assert all(isinstance(line, Line) for line in check.open_edges)
    assert str(check).startswith("Open: 4 open or non-manifold edges")


def test_a_long_list_of_edges_is_cut_in_the_report():
    check = triangulated_scene_missing_one_wall(grid=8).check()  # > 10 open edges
    report = str(check)
    assert report.count(" -> ") == 10 and f"... and {len(check.open_edges) - 10} more" in report


def test_obstacles_only_has_no_boundary():
    check = obstacles_only_scene().check()
    assert not check.is_closed and not check.has_boundary and check.open_edges == ()
    assert "no boundary surfaces (role='boundary')" in str(check)


def test_many_faces_are_flagged(monkeypatch):
    monkeypatch.setattr("compas_acoustics.room.check.FACE_COUNT_LIMIT", 5)
    check = closed_scene().check()
    assert check.too_many_faces and "Faces: 6 (from 6 drawn): simulations will be slow" in str(check)


def test_an_empty_scene_checks_as_open_without_surfaces():
    check = Scene("empty").check()
    assert not check.is_closed and check.face_count == 0 and check.volume is None
    assert "the scene has no acoustic surfaces" in str(check)
