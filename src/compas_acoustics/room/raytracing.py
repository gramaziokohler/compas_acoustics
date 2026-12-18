# _pair_responses, the rays of _job, the microphones of _tracer and _traced are adapted from pyroomacoustics
# 0.11.0, Room.compute_rir and Room.ray_tracing (pyroomacoustics/room.py), which carries this notice:
#
# Copyright (C) 2019  Robin Scheibler, Ivan Dokmanic, Sidney Barthe, Cyril Cadoux
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""Monaural responses from image sources alone or with ray tracing, and the rays' energy per direction.

The backend of :class:`~compas_acoustics.simulation_methods.Mono` and of the hybrid methods' reference runs and
directional histograms. With ray tracing, specular reflections up to ``max_order`` come from the image sources and the
rest from pyroomacoustics' stochastic ray tracer, which also carries the scattered energy of every reflection. The
tracer logs a ray's specular arrivals past its ``max_order``-th reflection, so no specular order is in both. A ray
scatters in all bands at once, by the surface's average over them; with ``per_band_scattering`` the rays are traced
once per set of bands in which every surface scatters alike (:func:`_scattering_jobs`).
Responses are on the package scale: spreading ``1 / (4 pi r)``, the direct sound on its geometric sample
(pyroomacoustics spreads as ``1 / r`` and delays by half its fractional-delay kernel).
"""

from __future__ import annotations

import time
import warnings
from contextlib import nullcontext
from dataclasses import dataclass
from dataclasses import replace
from functools import cached_property
from typing import List
from typing import Optional
from typing import Sequence

import numpy as np
import pyroomacoustics as pra
from pyroomacoustics.simulation import compute_ism_rir
from pyroomacoustics.simulation import compute_rt_rir
from pyroomacoustics.utilities import design_highpass_filter_sos
from scipy.signal import sosfiltfilt

from .diffuse import predicted_rt
from .geometry import SYNTHESIS_BANDS
from .geometry import RoomGeometry
from .geometry import pra_state
from .processes import Pool
from .processes import usable_cores
from .search import search_source
from .search import searched_sources
from .search import take_search

__all__ = [
    "MIN_RAYS",
    "MAX_DURATION",
    "DURATION_RT_FACTOR",
    "DirectionalHistogram",
    "RayTracedRun",
    "default_duration",
    "default_rays",
    "directional_histograms",
    "image_source_rirs",
    "ray_traced_run",
]

# Floor on the default ray count (the package's choice)
MIN_RAYS = 20_000
# n / (dt pooled) of hybrid.envelope.histogram_rays on the hybrid's 96-line grid, in 1/s: written out because the grid
# needs spharpy, which Python < 3.11 lacks; a test checks it against the grid
_GRID_RAYS = 271.1566980495139
# A response lasts this many times the longest Eyring RT, within 0.5 s and MAX_DURATION (the three numbers are the
# package's choices). The margin over 1 keeps the T30 evaluation range inside the response where Eyring underestimates
# the decay; a room whose decay outlasts it is caught by the methods' length warnings.
DURATION_RT_FACTOR = 1.5
MAX_DURATION = 12.0
# pyroomacoustics' default histogram bin
_HIST_BIN = 0.004
# The image source searches left after the first are given to processes when they would take longer than this here, in
# seconds (the package's choice: starting the processes takes 2 to 5 s)
_PROCESS_SECONDS = 10.0


def default_rays(volume: float, receiver_radius: float, speed_of_sound: float) -> int:
    """Rays per source by default: those at which a direction's energy over one slot of the hybrid's late envelope has
    a standard deviation of 1 dB, on its 96-line grid (Vorlaender 2020, Sec. 11.3.7, Eq. 11.20;
    :func:`compas_acoustics.hybrid.envelope.histogram_rays`), and at least ``MIN_RAYS``.

    One count for every method, so that a ``Mono`` reference traces what ``Binaural`` and ``Ambisonics`` trace
    themselves; the floor is the package's choice.
    """
    hits = (10.0 / np.log(10.0)) ** 2
    return max(int(np.ceil(hits * volume * _GRID_RAYS / (np.pi * receiver_radius**2 * speed_of_sound))), MIN_RAYS)


def default_duration(geometry: RoomGeometry, air_absorption: bool, air=None, factor: float = DURATION_RT_FACTOR) -> float:
    """How long to simulate this room: ``factor`` times the longest Eyring RT, within 0.5 s and ``MAX_DURATION``.

    Eyring only sizes the buffer, so its diffuse-field check is skipped. A scene that closes no volume gets 10 s,
    pyroomacoustics' default ray time limit.
    Hitting ``MAX_DURATION`` warns: the rays then live for hundreds of reflections, and the cause is usually a
    large surface without low-frequency absorption.
    """
    if not geometry.is_closed:
        return 10.0
    rt = predicted_rt(geometry, air_absorption=air_absorption, air=air, warn=False)
    longest = int(np.argmax(rt))
    if factor * rt[longest] > MAX_DURATION:
        # the 62.5 Hz band holds the 125 Hz coefficients
        band = f"{SYNTHESIS_BANDS[longest]:g} Hz" + (" (the 125 Hz coefficients held)" if longest == 0 else "")
        warnings.warn(
            f"Predicted reverberation time {rt[longest]:.1f} s at {band}: the response is capped at "
            f"{MAX_DURATION:g} s and the ray tracing will take seconds per source. Check the low-frequency absorption of the "
            "large surfaces, or pass duration= to size the response yourself.",
            UserWarning,
            stacklevel=2,
        )
    return float(np.clip(factor * rt[longest], 0.5, MAX_DURATION))


def _on_package_scale(rir, latency: int, n_samples: int) -> np.ndarray:
    rir = np.asarray(rir, dtype=float)[latency:] / (4.0 * np.pi)
    return np.pad(rir, (0, max(0, n_samples - rir.size)))[:n_samples]


def _pair_responses(room) -> List[List[np.ndarray]]:
    """The room's responses ``[mic][source]`` as pyroomacoustics composes them, except that a pair without a visible
    image has no image part (silence, in the room's own call)."""
    if room.simulator_state["ism_needed"] and not room.simulator_state["ism_done"]:
        room.image_source_model()
    if room.simulator_state["rt_needed"] and not room.simulator_state["rt_done"]:
        room.ray_tracing()
    hpf = None
    if pra.constants.get("rir_hpf_enable"):
        hpf = design_highpass_filter_sos(room.fs, pra.constants.get("rir_hpf_fc"), **pra.constants.get("rir_hpf_kwargs"))
    fdl = pra.constants.get("frac_delay_length")
    volume = room.get_volume()
    responses = []
    for m, mic in enumerate(room.mic_array.R.T):
        responses.append([])
        for s, source in enumerate(room.sources):
            parts = []
            visible = np.asarray(room.visibility[s][m, :], dtype=bool) if room.simulator_state["ism_needed"] else None
            if visible is not None and visible.any():
                parts.append(
                    compute_ism_rir(
                        source,
                        mic,
                        room.mic_array.directivity[m],
                        source.directions[m, :, :],
                        visible,
                        fdl,
                        room.c,
                        room.fs,
                        room.octave_bands,
                        min_phase=room.min_phase,
                        air_abs_coeffs=room.air_absorption,
                    )
                )
            if room.simulator_state["rt_needed"]:
                t0 = np.linalg.norm(source.position - mic) / room.c
                parts.append(
                    compute_rt_rir(
                        t0.item(),
                        room.rt_histograms[m][s],
                        room.rt_directional_responses[m],
                        room.rt_args["hist_bin_size"],
                        room.rt_args["hist_bin_size_samples"],
                        volume,
                        fdl,
                        room.c,
                        room.fs,
                        room.octave_bands,
                        air_abs_coeffs=room.air_absorption,
                    )
                )
            if not parts:
                responses[m].append(np.zeros(fdl))
                continue
            if len(parts) == 1:
                rir = parts[0]
            else:
                rir = np.zeros(max(p.shape[0] for p in parts))
                for p in parts:
                    rir[: p.shape[0]] += p
            if hpf is not None:
                rir = np.ascontiguousarray(sosfiltfilt(hpf, rir))
            responses[m].append(rir)
    return responses


def image_source_rirs(geometry: RoomGeometry, sources, mic_positions, fs: int, *, max_order: int, air_absorption: bool = True, air=None) -> List[List[np.ndarray]]:
    """Image-source responses ``[mic][source]`` on the package scale at their natural length; arguments as
    :func:`ray_traced_run`."""
    mic_positions = np.asarray(mic_positions, dtype=float).reshape(3, -1)
    room = geometry.to_pra(fs, max_order, air_absorption=air_absorption, air=air)
    for source in sources:
        room.add_soundsource(source)
    room.add_microphone_array(pra.MicrophoneArray(mic_positions, fs))
    rirs = _pair_responses(room)
    latency = pra.constants.get("frac_delay_length") // 2
    return [[_on_package_scale(rir, latency, len(rir) - latency) for rir in row] for row in rirs]


def ray_traced_run(
    geometry: RoomGeometry,
    sources,
    mic_positions,
    fs: int,
    *,
    max_order: int = 6,
    duration: Optional[float] = None,
    n_rays: Optional[int] = None,
    receiver_radius: float = 0.5,
    energy_threshold: float = 1e-7,
    air_absorption: bool = True,
    seed: Optional[int] = None,
    air=None,
    directions: Optional[Sequence[np.ndarray]] = None,
    trace_duration: Optional[float] = None,
    earlier: Optional[RayTracedRun] = None,
    pool: Optional[Pool] = None,
    per_band_scattering: bool = False,
) -> RayTracedRun:
    """Monaural responses of every source at every microphone from one image source search and one ray trace.

    ``sources`` are ``pra.SoundSource``; ``mic_positions`` is ``(3, M)``. ``max_order`` is the last image source
    order; the rays hold the specular orders after it (module docstring). ``duration`` None: :func:`default_duration`.
    ``n_rays`` None: :func:`default_rays`. ``seed`` None: unseeded. ``air`` sets the speed of sound and
    the air absorption. ``directions``, one ``(n, 3)`` array of unit vectors in room coordinates per microphone, also
    returns the detected rays' energy by the direction nearest their last leg (``histograms``); the responses are
    unchanged.

    ``trace_duration``, where longer than ``duration``, lets the rays run that long, for a later run to take them up:
    ``earlier``, a run that differed in ``duration`` alone, lends its image source search and its rays, of which the
    responses take what arrives within ``duration``. Nothing is searched or traced again, and the run is bit for bit
    the one that does both with the same ``trace_duration``. A ``duration`` past the earlier run's
    ``trace_duration`` raises.

    The rays are traced once for all bands, and scatter in each by the surface's average over the bands, as
    pyroomacoustics' tracer draws one direction for all. With ``per_band_scattering`` every band's rays scatter by its
    own coefficients: they are traced once per set of bands in which every surface scatters alike, so still once where
    no material's scattering varies over the bands and at most seven times.

    The rays run on every core but the ones kept free (:func:`~compas_acoustics.room.processes.usable_cores`), and the
    searches in processes where they would take long here, with the same result (:func:`_searched_and_traced`): those
    of ``pool``, which the runs of one simulation share, or of a pool of this run alone. A seed repeats a run bit for
    bit on the same number of cores; on another number the rays draw other random numbers, as with another seed.
    """
    # from the seed to the last draw of the tail's noise
    with pra_state():
        room, duration, unit = _traced_room(
            geometry, sources, mic_positions, fs, directions, max_order, duration, n_rays, receiver_radius, energy_threshold, air_absorption, seed, air
        )
        n_mics = room.mic_array.M
        # with directions a copy of every microphone sorts the same rays by them
        microphones = [(room.mic_array.R[:, m], None) for m in range(n_mics)] + [(room.mic_array.R[:, m], d) for m, d in enumerate(unit or [])]
        if earlier is not None:
            trace_duration = earlier.trace_duration
            if duration > trace_duration:
                raise ValueError(f"the earlier run's rays ran for {trace_duration:g} s, less than the {duration:g} s asked for")
            take_search(room, searched_sources(earlier.room))
            lines = earlier.lines
        else:
            trace_duration = max(duration, trace_duration or 0.0)
            job = _job(room, geometry, max_order, air_absorption, air, microphones, seed, trace_duration)
            with Pool() if pool is None else nullcontext(pool) as processes:
                lines = _searched_and_traced(room, job, True, processes, per_band_scattering)
        # Cuts what arrives after the response. Rays that ended with it stay as traced: the tail's noise depends on the
        # number of bins.
        n_bins = int(np.ceil(duration / room.rt_args["hist_bin_size"])) if trace_duration > duration else None
        room.rt_directional_responses = [{"response": np.ones(1), "is_impulse_response": False} for _ in range(n_mics)]
        room.rt_histograms = [[[line[:, :n_bins] for line in per_source[m]] for per_source in lines] for m in range(n_mics)]
        room.simulator_state["rt_done"] = True
        rirs = _pair_responses(room)

    latency = pra.constants.get("frac_delay_length") // 2
    n_samples = round(duration * fs)
    return RayTracedRun(
        room=room,
        responses=[[_on_package_scale(rir, latency, n_samples) for rir in row] for row in rirs],
        lines=lines,
        directions=unit,
        duration=duration,
        trace_duration=trace_duration,
        air_absorption=air_absorption,
    )


def _traced_room(geometry, sources, mic_positions, fs, directions, max_order, duration, n_rays, receiver_radius, energy_threshold, air_absorption, seed, air):
    """``(room, duration, unit directions or None)``: the room built for ray tracing with every source and
    microphone and its tracer set, not yet searched or traced; the arguments are those of :func:`ray_traced_run`."""
    if duration is None:
        duration = default_duration(geometry, air_absorption, air=air)
    if duration <= 0.0:
        raise ValueError(f"duration must be positive, got {duration!r}")
    mic_positions = np.asarray(mic_positions, dtype=float).reshape(3, -1)
    unit = None if directions is None else _unit_directions(directions, mic_positions.shape[1])
    options = {
        "receiver_radius": receiver_radius,
        "energy_thres": energy_threshold,
        "time_thres": float(duration),
        "hist_bin_size": _HIST_BIN,
    }
    # The numpy seed only: pyroomacoustics derives the tracer's seed from it. None reseeds both from the OS.
    pra.random.seed(seed)
    room = geometry.to_pra(fs, max_order, ray_tracing=True, air_absorption=air_absorption, air=air)
    for source in sources:
        room.add_soundsource(source)
    room.add_microphone_array(pra.MicrophoneArray(mic_positions, fs))
    room.set_ray_tracing(n_rays=default_rays(room.get_volume(), receiver_radius, room.c) if n_rays is None else n_rays, **options)
    return room, duration, unit


def _room(job: dict):
    settings = job["room"]
    return job["geometry"].to_pra(settings["fs"], settings["max_order"], ray_tracing=True, air_absorption=settings["air_absorption"], air=settings["air"])


def _tracer(job: dict):
    """The engine that traces the rays of ``job`` (:func:`_job`): that of a room of its own, built as the run's, which
    keeps to the image source search.

    It has one microphone per ``(position, directions)`` of the job's ``microphones``, which sorts the rays it detects
    by its ``directions``, or is omnidirectional for None.
    """
    room = _room(job)
    # before the microphones: their histograms take the length set here, else 10 s, and every ray thread has a copy
    room.set_ray_tracing(**job["tracer"])
    room.add_microphone_array(pra.MicrophoneArray(job["mics"], job["room"]["fs"]))
    engine = room.room_engine
    for position, _ in job["microphones"][room.mic_array.M :]:
        engine.add_mic(position)
    # after all of them: the rays run longer, and only a histogram that a later ray hits grows
    if (job["trace_duration"] or 0.0) > job["tracer"]["time_thres"]:
        room.set_ray_tracing(**dict(job["tracer"], time_thres=job["trace_duration"]))
    # A microphone with directions holds a search tree on its own memory and is not safe to copy: all are added before
    # any gets its directions, so no later addition moves one (MSVC grows the list by half).
    for m, (_, directions) in enumerate(job["microphones"]):
        if directions is None:
            engine.microphones[m].make_omnidirectional()
        else:
            engine.microphones[m].set_directions(np.asarray(directions, dtype=np.float32))
    return engine


def _task(job: dict, task: tuple):
    """What a process of a :class:`~compas_acoustics.room.processes.Pool` does for one task of ``job``.

    ``("search", source)``: the image sources of that source, found in a room with it alone
    (:func:`~compas_acoustics.room.search.searched_sources`).
    """
    _, source = task
    room = _room(job)
    room.add_soundsource(pra.SoundSource(job["trace"]["positions"][source]))
    room.add_microphone_array(pra.MicrophoneArray(job["mics"], job["room"]["fs"]))
    room.image_source_model()
    return searched_sources(room)[0]


def _job(room, geometry, max_order, air_absorption, air, microphones, seed, trace_duration=None) -> dict:
    """What it takes to search and trace as ``room`` does, in any process: the room, its microphones and tracer, and
    every source's position, rays (directions and energies, as pyroomacoustics' ``Room.ray_tracing`` casts them) and
    tracer seed, from ``seed`` and the source (from the operating system for None). The rays run for
    ``trace_duration`` where it is longer than the room's own limit."""
    n_rays = room.rt_args["n_rays"]
    rays = []
    for source in room.sources:
        if source.directivity is None:
            rays.append((pra.fibonacci_spherical_sampling(n_rays).T, np.ones((1, 1))))
        else:
            rays.append(source.directivity.sample_rays(n_rays))
    seeds = [int(np.random.SeedSequence(None if seed is None else [seed, s]).generate_state(1, np.uint64)[0]) for s in range(len(room.sources))]
    return {
        "geometry": geometry,
        "room": {"fs": room.fs, "max_order": max_order, "air_absorption": air_absorption, "air": air},
        "mics": room.mic_array.R,
        "tracer": {name: room.rt_args[name] for name in ("n_rays", "receiver_radius", "energy_thres", "time_thres")} | {"hist_bin_size": _HIST_BIN},
        "trace_duration": trace_duration,
        "microphones": microphones,
        "trace": {
            "positions": [np.asarray(source.position, dtype=float) for source in room.sources],
            "rays": rays,
            "seeds": seeds,
            "n_bands": len(room.octave_bands.get_bw()) if room.is_multi_band else 1,
        },
    }


def _traced(engine, trace, source: int) -> List[list]:
    """The histograms ``[microphone][line]`` of every microphone of ``engine`` after the rays of source ``source`` of
    ``trace`` (:func:`_job`), its microphones reset after.

    One call on pyroomacoustics' own threads: each draws from a generator that the seed and its number set, so the
    result depends on their count. Not for several Python threads at once: they would share the seeded generator.
    """
    from pyroomacoustics import libroom

    directions, energies = trace["rays"][source]
    libroom.set_rng_seed(trace["seeds"][source])
    engine.ray_tracing(directions, np.broadcast_to(energies, (len(directions), trace["n_bands"])), trace["positions"][source], usable_cores())
    histograms = [[np.array(h.get_hist(), dtype=float) for h in engine.microphones[m].histograms] for m in range(len(engine.microphones))]
    engine.reset_mics()
    return histograms


def _scattering_jobs(job: dict) -> List[dict]:
    """``job`` (:func:`_job`) once per set of bands in which every surface scatters alike; itself where one set holds
    them all.

    The tracer draws a ray's direction after a wall once for all bands, from the wall's scattering averaged over them.
    In each of these jobs the surfaces scatter in every band as they do in its own, and the rays start with the energy
    of its own bands alone: a ray ends with the last of them, and the histograms, zero in the other bands, add up to
    those of all bands.
    """
    materials, n_bands = job["geometry"].materials, job["trace"]["n_bands"]
    sets = {}
    for band in range(n_bands):
        # the bands above 8 kHz hold its coefficients (RoomGeometry.to_pra)
        held = min(band, len(SYNTHESIS_BANDS) - 1)
        alike = tuple(None if m.scattering is None else float(m.scattering[held]) for m in materials.values())
        sets.setdefault(alike, []).append(band)
    if len(sets) == 1:
        return [job]
    split = []
    for alike, bands in sets.items():
        own = np.isin(np.arange(n_bands), bands)
        flat = {name: m if s is None else replace(m, scattering=np.full(len(SYNTHESIS_BANDS), s)) for (name, m), s in zip(materials.items(), alike)}
        rays = [(directions, energies * own) for directions, energies in job["trace"]["rays"]]
        split.append(dict(job, geometry=replace(job["geometry"], materials=flat), trace=dict(job["trace"], rays=rays)))
    return split


def _added(total: np.ndarray, part: np.ndarray) -> np.ndarray:
    """Two histograms ``(bands, bins)`` added, the shorter one as if it went on with zeros."""
    if total.shape[1] < part.shape[1]:
        total, part = part, total
    total[:, : part.shape[1]] += part
    return total


def _searched_and_traced(room, job: dict, search: bool, pool: Optional[Pool] = None, per_band_scattering: bool = False) -> List[List[list]]:
    """The histograms ``[source][microphone][line]`` of every microphone of ``job`` (:func:`_tracer`): every source's
    rays, traced here in turn (:func:`_traced`), once for all bands or with ``per_band_scattering`` once per set of
    bands that scatter alike (:func:`_scattering_jobs`). With ``search``, which takes a ``pool``, the image sources of
    every source of ``room`` are searched too.

    The first source is searched here: if the others would take more than ``_PROCESS_SECONDS`` here, the processes of
    ``pool`` take them (:mod:`~compas_acoustics.room.processes`), from the last source back, while they are searched
    here, from the second on, until a process has taken the rest. No estimate is involved, the image source search
    having none that holds. Wherever a source is searched, the result is the same, bit for bit; where the processes
    fail or cannot start, it all runs here. A cancelled job starts no trace and no search here.
    """
    from compas_acoustics.worker import jobs

    n_sources = len(room.sources)
    if n_sources == 0:
        return []
    totals = []
    for traced_job in _scattering_jobs(job) if per_band_scattering else [job]:
        # one tracer at a time: each holds every microphone's histograms
        tracer = _tracer(traced_job)
        for s in range(n_sources):
            jobs.check()
            found = _traced(tracer, traced_job["trace"], s)
            if s == len(totals):
                totals.append(found)
            else:
                totals[s] = [[_added(a, b) for a, b in zip(*lines)] for lines in zip(totals[s], found)]
    if not search:
        return totals
    start = time.perf_counter()
    found = {0: search_source(room, 0)}
    seconds = (time.perf_counter() - start) * (n_sources - 1)
    tasks = [("search", s) for s in reversed(range(1, n_sources))]
    results = None
    if seconds > _PROCESS_SECONDS:
        # the rays stay here: a search needs the positions alone
        work = pool.work(dict(job, trace={"positions": job["trace"]["positions"]}), tasks)
        if work is not None:
            for index in reversed(range(len(tasks))):
                if work.claim(index):
                    found[tasks[index][1]] = search_source(room, tasks[index][1])
            results = work.results()
    if results is None:
        for s in range(n_sources):
            if s not in found:
                found[s] = search_source(room, s)
    here = set(found)
    if results is not None:
        for (_, s), result in zip(tasks, results):
            if s not in here:
                found[s] = result
    take_search(room, [found[s] for s in range(n_sources)], searched_here=here)
    return totals


def _unit_directions(directions, n_mics: int) -> List[np.ndarray]:
    if len(directions) != n_mics:
        raise ValueError(f"directions must hold one array per microphone ({n_mics}), got {len(directions)}")
    unit = []
    for d in directions:
        d = np.asarray(d, dtype=float)
        if d.ndim != 2 or d.shape[1] != 3 or d.shape[0] < 1:
            raise ValueError("each microphone's directions must be (n, 3)")
        unit.append(d / np.linalg.norm(d, axis=1, keepdims=True))
    return unit


def _directional_histogram(room, lines: list, directions: np.ndarray, duration: float, air_absorption: bool) -> DirectionalHistogram:
    """One microphone's raw histograms of one source on the package scale, air absorption applied per bin."""
    bin_size = float(room.rt_args["hist_bin_size"])
    n_bins = int(np.ceil(duration / bin_size))
    n_bands = len(room.octave_bands.get_bw())
    distance = (np.arange(n_bins) + 0.5) * bin_size * room.c
    damping = np.exp(-np.asarray(room.air_absorption, dtype=float)[:, np.newaxis] * distance[np.newaxis, :]) if air_absorption else np.ones((n_bands, n_bins))
    # every line's histogram is sized for the default 10 s and doubled only for lines hit later
    width = max(n_bins, *(line.shape[1] for line in lines))
    energy = np.stack([np.pad(line, ((0, 0), (0, width - line.shape[1]))) for line in lines])[:, :, :n_bins]
    return DirectionalHistogram(
        energy=energy * damping / (4.0 * np.pi) ** 2,
        bin_size=bin_size,
        directions=directions,
        bands=np.asarray(room.octave_bands.centers, dtype=float),
    )


@dataclass(frozen=True)
class DirectionalHistogram:
    """The ray-traced energy of one source at one receiver, per direction of arrival, band and time bin.

    ``energy`` is ``(n_directions, n_bands, n_bins)``: the package-scale energy arriving within each bin of
    ``bin_size`` seconds from emission, from the one of ``directions`` (unit vectors in room coordinates) nearest
    its last leg, in each band of ``bands``. Summed over the directions it is the omnidirectional histogram;
    over the bins, the energy the rays log: their specular arrivals past the run's image source order and the
    scattered energy of every reflection.
    """

    energy: np.ndarray
    bin_size: float
    directions: np.ndarray
    bands: np.ndarray


@dataclass(frozen=True)
class RayTracedRun:
    """One image source search and one ray trace of a scene (:func:`ray_traced_run`).

    ``responses[mic][source]`` are on the package scale and last ``duration``; ``room`` is the searched room, built
    for ray tracing, whose image sources the hybrid methods take up. ``lines[source][microphone]`` hold the rays'
    histograms as traced, up to ``trace_duration``, which a run of another length takes up: those of every microphone
    and then, with ``directions``, those of every microphone by direction.
    """

    room: pra.Room
    responses: List[List[np.ndarray]]
    lines: List[List[list]]
    directions: Optional[List[np.ndarray]]
    duration: float
    trace_duration: float
    air_absorption: bool

    @cached_property
    def histograms(self) -> Optional[List[List[DirectionalHistogram]]]:
        """The rays' energy per direction within ``duration``, ``[mic][source]``; None where no directions were asked
        for. Made when first read: a run that only finds the length does without."""
        if self.directions is None:
            return None
        n_mics = self.room.mic_array.M
        return [
            [_directional_histogram(self.room, per_source[n_mics + m], d, self.duration, self.air_absorption) for per_source in self.lines] for m, d in enumerate(self.directions)
        ]


def directional_histograms(
    geometry: RoomGeometry,
    sources,
    mic_positions,
    fs: int,
    directions: Sequence[np.ndarray],
    *,
    max_order: int = 6,
    duration: Optional[float] = None,
    n_rays: Optional[int] = None,
    receiver_radius: float = 0.5,
    energy_threshold: float = 1e-7,
    air_absorption: bool = True,
    seed: Optional[int] = None,
    air=None,
    trace_duration: Optional[float] = None,
    per_band_scattering: bool = False,
) -> List[List[DirectionalHistogram]]:
    """Ray-traced energy per direction of arrival, ``[mic][source]``.

    The detection sphere divided into directivity groups (Lentz et al. 2007, Sec. 2.4; Schroeder 2011, Sec. 5.3.4):
    every detected ray is binned by the direction nearest its last leg. ``directions`` holds one ``(n, 3)`` array of
    unit vectors in room coordinates per microphone; the other arguments and the rays are those of
    :func:`ray_traced_run`, so the bins hold the specular orders after ``max_order``, up to ``duration`` whatever the
    ``trace_duration``. Air absorption is applied per band over each bin's travel distance.
    """
    # from the seed to the last ray
    with pra_state():
        room, duration, unit = _traced_room(
            geometry, sources, mic_positions, fs, directions, max_order, duration, n_rays, receiver_radius, energy_threshold, air_absorption, seed, air
        )
        microphones = [(room.mic_array.R[:, m], d) for m, d in enumerate(unit)]
        job = _job(room, geometry, max_order, air_absorption, air, microphones, seed, trace_duration)
        totals = _searched_and_traced(room, job, False, per_band_scattering=per_band_scattering)
    return [[_directional_histogram(room, per_source[m], d, duration, air_absorption) for per_source in totals] for m, d in enumerate(unit)]
