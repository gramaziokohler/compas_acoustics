using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using CompasAcoustics.Pb;
using Google.Protobuf;
using Rhino.Geometry;

namespace CompasAcoustics.Grasshopper
{
    /// <summary>
    /// What the worker's check_scene says of a scene's room: its volume and area (null unless it closes), whether it closes
    /// (null when the worker is too old to say), the edges where it is open, and its face counts. The worker decides all of it.
    /// </summary>
    public sealed record SceneCheck(double? Volume, double? Area, bool? IsClosed, bool HasBoundary,
        IReadOnlyList<Line> OpenEdges, int? FaceCount, int? DrawnFaceCount, bool TooManyFaces);

    /// <summary>
    /// The checks of the scenes, by a hash of their bytes: the Scene component and the Simulate components ask the worker once
    /// per scene. Only a check that says whether the room closes is kept.
    /// </summary>
    internal static class SceneChecks
    {
        // a few scenes at most are in play at once; the cache starts over past this many
        private const int Kept = 64;
        private static readonly ConcurrentDictionary<string, SceneCheck> Checks = new();

        private static string Hash(SceneData scene) => Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(scene.ToByteArray()));

        /// <summary>The check of <paramref name="scene"/>, asked of the worker unless known; null when the worker can't be asked.</summary>
        public static SceneCheck? Of(Worker worker, SceneData scene)
        {
            var hash = Hash(scene);
            if (Checks.TryGetValue(hash, out var known))
                return known;
            var check = Ask(worker, scene);
            // a fallback from a worker older than check_scene is not kept: once the worker is upgraded, it is asked again
            if (check is not { IsClosed: not null })
                return check;
            if (Checks.Count >= Kept)
                Checks.Clear();
            Checks[hash] = check;
            return check;
        }

        /// <summary>The check of <paramref name="scene"/> if it was asked already; null otherwise.</summary>
        public static SceneCheck? Cached(SceneData scene) => Checks.TryGetValue(Hash(scene), out var check) ? check : null;

        /// <summary>Forget every check (tests).</summary>
        internal static void Clear() => Checks.Clear();

        private static SceneCheck? Ask(Worker worker, SceneData scene)
        {
            IDictionary<string, object?>? answer;
            try
            {
                answer = worker.Call("check_scene", scene) as IDictionary<string, object?>;
            }
            catch (WorkerException e) when (e.Status == 404)
            {
                // a worker older than check_scene: its room measures, closedness unknown
                return RoomMeasures(worker, scene) is { } measures
                    ? new SceneCheck(measures.volume, measures.area, null, true, Array.Empty<Line>(), null, null, false)
                    : null;
            }
            catch (Exception e) when (e is WorkerException || WorkerClient.IsGone(e))
            {
                return null;
            }
            if (answer == null)
                return null;
            return new SceneCheck(Number(answer, "volume"), Number(answer, "area"), Flag(answer, "is_closed"), Flag(answer, "has_boundary") ?? true,
                Edges(answer), Count(answer, "face_count"), Count(answer, "drawn_face_count"), Flag(answer, "too_many_faces") ?? false);
        }

        /// <summary>
        /// The volume and surface of the scene's room as the simulations take it, from the worker's room_measures; each null
        /// where the worker gives none (an open room has no volume); null when the call fails.
        /// </summary>
        internal static (double? volume, double? area)? RoomMeasures(Worker worker, SceneData scene)
        {
            IDictionary<string, object?>? answer;
            try
            {
                answer = worker.Call("room_measures", scene) as IDictionary<string, object?>;
            }
            catch (Exception e) when (e is WorkerException || WorkerClient.IsGone(e))
            {
                return null;
            }
            return answer == null ? (null, null) : (Number(answer, "volume"), Number(answer, "area"));
        }

        private static double? Number(IDictionary<string, object?> answer, string key) =>
            answer.TryGetValue(key, out var v) && v != null ? Convert.ToDouble(v, CultureInfo.InvariantCulture) : null;

        private static int? Count(IDictionary<string, object?> answer, string key) =>
            answer.TryGetValue(key, out var v) && v != null ? Convert.ToInt32(v, CultureInfo.InvariantCulture) : null;

        private static bool? Flag(IDictionary<string, object?> answer, string key) =>
            answer.TryGetValue(key, out var v) && v is bool b ? b : null;

        /// <summary>The open edges, one <c>[x0, y0, z0, x1, y1, z1]</c> each, as lines.</summary>
        private static IReadOnlyList<Line> Edges(IDictionary<string, object?> answer)
        {
            if (!answer.TryGetValue("open_edges", out var edges) || edges is not IEnumerable<object?> list)
                return Array.Empty<Line>();
            return list.OfType<IEnumerable<object?>>()
                .Select(e => e.Select(c => Convert.ToDouble(c, CultureInfo.InvariantCulture)).ToArray())
                .Where(c => c.Length == 6)
                .Select(c => new Line(c[0], c[1], c[2], c[3], c[4], c[5]))
                .ToArray();
        }
    }
}
