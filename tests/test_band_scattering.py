"""One trace for all bands, which scatter by their average, or with ``per_band_scattering`` every band by its own."""

import warnings

import numpy as np
import pytest

from compas_acoustics import AcousticMaterial
from compas_acoustics import AcousticObjectsLibrary
from compas_acoustics import Analyser
from compas_acoustics import EnergyMap
from compas_acoustics import Receiver
from compas_acoustics import Scene
from compas_acoustics import Source
from compas_acoustics.room import raytracing
from compas_acoustics.room.geometry import RoomGeometry
from compas_acoustics.room.pra import source_to_pra
from compas_acoustics.room.raytracing import directional_histograms
from compas_acoustics.room.raytracing import ray_traced_run
from compas_acoustics.simulation_methods import Mono
from compas_acoustics.worker import jobs

FS = 48000
# 125 Hz to 8 kHz, five different values
RISING = [0.03, 0.03, 0.1, 0.3, 0.6, 0.79, 0.79]
MICS = np.array([[14.0, 9.0, 1.2], [6.0, 11.0, 1.2]]).T
DIRECTIONS = [np.array([[1.0, 0, 0], [-1.0, 0, 0], [0, 0, 1.0]]), np.array([[0, 1.0, 0], [0, -1.0, 0]])]


def scene(scattering, ceiling_scattering="the same", directivity="omnidirectional", sources=2):
    """A flat room whose ceiling alone absorbs, alike in every band: its decay is as long as little is scattered."""
    ceiling = scattering if ceiling_scattering == "the same" else ceiling_scattering
    walls = AcousticMaterial("wall", 0.05, scattering)
    names = ("back_wall", "front_wall", "right_wall", "left_wall", "floor")
    materials = {**{name: walls for name in names}, "ceiling": AcousticMaterial("ceiling", 0.6, ceiling)}
    s = Scene("flat")
    s.add_acoustic_objects(AcousticObjectsLibrary.shoebox_room(20, 15, 3, materials=materials))
    s.add_source(Source("a", 4.0, 5.0, 1.5, directivity=directivity, direction=[1, 0.4, 0]))
    if sources == 2:
        s.add_source(Source("b", 16.0, 4.0, 1.5))
    s.add_receiver(Receiver("r", 14.0, 9.0, 1.2))
    return s


def histograms(s, per_band_scattering=True, **kwargs):
    """``[mic][source]``: the rays' energy, (directions, bands, bins)."""
    found = directional_histograms(
        RoomGeometry.from_scene(s),
        [source_to_pra(x) for x in s.sources],
        MICS,
        FS,
        DIRECTIONS,
        max_order=1,
        duration=0.4,
        n_rays=2000,
        seed=3,
        air_absorption=False,
        per_band_scattering=per_band_scattering,
        **kwargs,
    )
    return [[h.energy for h in row] for row in found]


@pytest.fixture
def traces(monkeypatch):
    """The ``(source, start energies)`` of every ray trace."""
    made, real = [], raytracing._traced

    def traced(engine, trace, source):
        made.append((source, np.asarray(trace["rays"][source][1])))
        return real(engine, trace, source)

    monkeypatch.setattr(raytracing, "_traced", traced)
    return made


@pytest.mark.parametrize("directivity", ["omnidirectional", "cardioid"])
def test_each_band_is_traced_as_in_a_room_that_scatters_alike_in_every_band(directivity):
    found = histograms(scene(RISING, directivity=directivity))
    # row 0 is 62.5 Hz, which takes the 125 Hz coefficients, and the last 16 kHz, which takes the 8 kHz ones
    for row, value in enumerate([RISING[0], *RISING, RISING[-1]]):
        flat = histograms(scene(value, directivity=directivity))
        for m in range(2):
            for s in range(2):
                assert np.array_equal(found[m][s][:, row], flat[m][s][:, row])
    assert not np.array_equal(found[0][0][:, 1], found[0][0][:, 6])


def test_the_responses_and_the_histograms_of_one_run_hold_the_same_rays():
    s = scene(RISING)
    run = ray_traced_run(
        RoomGeometry.from_scene(s),
        [source_to_pra(x) for x in s.sources],
        MICS,
        FS,
        max_order=1,
        duration=0.4,
        n_rays=2000,
        seed=3,
        air_absorption=False,
        directions=DIRECTIONS,
        per_band_scattering=True,
    )
    for m, row in enumerate(histograms(s)):
        for k, alone in enumerate(row):
            assert np.array_equal(run.histograms[m][k].energy, alone)
            (omni,) = run.room.rt_histograms[m][k]
            bins = alone.shape[2]
            assert omni[:, :bins] / (4 * np.pi) ** 2 == pytest.approx(alone.sum(axis=0), rel=1e-5)


def test_a_run_takes_up_the_rays_of_every_set_of_an_earlier_one(traces):
    """The sets' histograms differ in length, each as long as its own rays lived."""
    s = scene(RISING)

    def run(duration, **kwargs):
        return ray_traced_run(
            RoomGeometry.from_scene(s),
            [source_to_pra(x) for x in s.sources],
            MICS,
            FS,
            max_order=1,
            duration=duration,
            n_rays=2000,
            seed=3,
            directions=DIRECTIONS,
            per_band_scattering=True,
            **kwargs,
        )

    alone, shorter = run(0.6, trace_duration=1.0), run(0.3, trace_duration=1.0)
    traces.clear()
    taken = run(0.6, earlier=shorter)
    assert not traces
    for m in range(2):
        for k in range(2):
            assert np.array_equal(taken.responses[m][k], alone.responses[m][k])
            assert np.array_equal(taken.histograms[m][k].energy, alone.histograms[m][k].energy)


@pytest.mark.parametrize(
    "scattering, ceiling, sets",
    [
        (0.3, "the same", 1),
        (None, "the same", 1),
        (0.3, 0.1, 1),
        (RISING, "the same", 5),
        (RISING, None, 5),
        # the walls change at 1 kHz and the ceiling at 4 kHz
        ([0.1] * 3 + [0.4] * 4, [0.2] * 5 + [0.5] * 2, 3),
    ],
)
def test_the_rays_are_traced_once_per_set_of_bands_that_scatter_alike(traces, scattering, ceiling, sets):
    histograms(scene(scattering, ceiling))
    assert sorted(source for source, _ in traces) == [0] * sets + [1] * sets


def test_a_trace_starts_with_the_energy_of_its_own_bands_alone(traces):
    """A ray lives until its loudest band has died: other bands would keep it going for nothing."""
    histograms(scene(RISING))
    started = [np.broadcast_to(energies, (2000, 9)) for source, energies in traces if source == 0]
    assert [list(np.flatnonzero(e.any(axis=0))) for e in started] == [[0, 1, 2], [3], [4], [5], [6, 7, 8]]
    assert np.array_equal(sum(started), np.ones((2000, 9)))


def test_a_cancelled_run_traces_no_further_set(monkeypatch):
    traced, real = [], raytracing._traced

    def cancelling(engine, trace, source):
        traced.append(source)
        jobs.cancel("cancelled")
        return real(engine, trace, source)

    monkeypatch.setattr(raytracing, "_traced", cancelling)
    jobs.start("cancelled")
    try:
        with pytest.raises(jobs.Cancelled):
            histograms(scene(RISING, sources=1))
    finally:
        jobs.finish("cancelled")
    assert traced == [0]


def test_a_low_band_that_scatters_little_decays_longer_than_a_high_one_that_scatters_much():
    """Against an energy-conserving ray tracer of shoeboxes that scatters every band by its own coefficient (200000
    rays, two seeds): a T20 of 4.8, 1.2 and 0.6 s. With the coefficients' average every band reads about 1 s."""
    (ir,) = scene(RISING, sources=1).simulate(Mono(n_rays=200_000, duration=4.0, air_absorption=False, seed=1, per_band_scattering=True)).values()
    t20 = np.asarray(Analyser(ir).reverberation_times()["T20"], dtype=float)
    assert t20[[0, 3, 5]] == pytest.approx([4.83, 1.21, 0.61], rel=0.3)


def average_warnings(run):
    """``run()``'s result and its warnings of the averaged scattering."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = run()
    return result, [str(w.message) for w in caught if "per_band_scattering" in str(w.message)]


def mapped(s, **kwargs):
    return EnergyMap.from_scene(s, MICS.T, duration=0.4, **kwargs)


MONO = dict(image_source_order=1, n_rays=2000, duration=0.4)


def test_by_default_the_rays_are_traced_once_whatever_the_scattering(traces):
    s = scene(RISING, sources=1)
    histograms(s, per_band_scattering=False)
    ray_traced_run(RoomGeometry.from_scene(s), [source_to_pra(x) for x in s.sources], MICS, FS, max_order=1, duration=0.4, n_rays=2000, seed=3)
    s.simulate(Mono(**MONO))
    mapped(s)
    assert [source for source, _ in traces] == [0] * 4


def test_mono_and_the_energy_map_trace_per_set_of_bands_on_request(traces):
    s = scene(RISING, sources=1)
    (averaged,), (own,) = (s.simulate(Mono(**MONO, per_band_scattering=on)).values() for on in (False, True))
    assert len(traces) == 1 + 5
    assert (averaged.generation["per_band_scattering"], own.generation["per_band_scattering"]) == (False, True)
    assert not np.array_equal(averaged.ir, own.ir)
    traces.clear()
    averaged, own = (mapped(s, per_band_scattering=on) for on in (False, True))
    assert len(traces) == 1 + 5
    assert averaged.n_rays == own.n_rays and not np.array_equal(averaged.energy, own.energy)


@pytest.mark.parametrize("run", [lambda s, **k: s.simulate(Mono(**MONO, **k)), mapped], ids=["mono", "energy map"])
def test_averaged_scattering_warns_and_names_the_materials(run):
    _, (message,) = average_warnings(lambda: run(scene(RISING, 0.3, sources=1)))
    assert message == (
        "'wall' scatters differently in each frequency band, but this simulation uses its average for all of them. Reverberation times can be "
        "wrong, especially in rooms with uneven absorption. For accurate results, set per_band_scattering=True (up to 7 times slower)."
    )
    _, (message,) = average_warnings(lambda: run(scene(RISING, RISING[::-1], sources=1)))
    assert message.startswith("'wall' and 'ceiling' scatter differently in each frequency band, but this simulation uses their average for all of them.")
    for s, settings in ((scene(0.3, 0.1, sources=1), {}), (scene(None, sources=1), {}), (scene(RISING, sources=1), {"per_band_scattering": True})):
        assert average_warnings(lambda: run(s, **settings))[1] == []


def test_responses_made_longer_warn_once_of_the_averaged_scattering(traces):
    """The rays are traced once for both lengths."""
    run = average_warnings(lambda: scene(RISING, sources=1).simulate(Mono(n_rays=20_000)))
    assert len(traces) == 1 and len(run[1]) == 1


def test_image_sources_alone_neither_warn_nor_take_the_option():
    assert average_warnings(lambda: scene(RISING, sources=1).simulate(Mono(1, ray_tracing=False)))[1] == []
    with pytest.raises(ValueError, match="per_band_scattering"):
        Mono(ray_tracing=False, per_band_scattering=True)


def test_a_survey_traces_once_without_a_warning_and_refuses_the_option(traces):
    s = scene(RISING, sources=1)
    assert average_warnings(lambda: mapped(s, survey=True))[1] == []
    assert len(traces) == 1
    with pytest.raises(ValueError, match="survey"):
        mapped(s, survey=True, per_band_scattering=True)
