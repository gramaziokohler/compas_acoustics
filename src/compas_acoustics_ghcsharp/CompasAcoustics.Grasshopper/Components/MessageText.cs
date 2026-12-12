using System.Collections.Generic;
using System.Globalization;
using System.Linq;

namespace CompasAcoustics.Grasshopper
{
    /// <summary>How a line of a strip is drawn: black, or in Grasshopper's warning or error colour.</summary>
    public enum StripTone
    {
        Normal,
        Warning,
        Error,
    }

    /// <summary>The texts of the message strips under the components.</summary>
    public static class MessageText
    {
        public const int Max = 40;

        /// <summary>The strip's text, each line at most <see cref="Max"/> characters, and the full text for the tooltip when it is cut or given.</summary>
        public static (string shown, string? full) Status(string text, string? full = null)
        {
            var lines = text.Split('\n');
            if (lines.All(l => l.Length <= Max))
                return (text, full);
            return (string.Join("\n", lines.Select(l => l.Length <= Max ? l : l.Substring(0, Max - 3) + "...")), full ?? text);
        }

        private static string Count(int n, string noun) => $"{n} {noun}{(n == 1 ? "" : "s")}";

        /// <summary>A simulation whose responses hold: <c>simulated 1 response</c>, <c>simulated 4 responses</c>.</summary>
        public static string Simulated(int responses) => $"simulated {Count(responses, "response")}";

        /// <summary>A sampling rate in kHz: <c>48 kHz</c>, <c>44.1 kHz</c>.</summary>
        public static string Rate(int samplingRate) => string.Format(CultureInfo.InvariantCulture, "{0:0.#} kHz", samplingRate / 1000.0);

        /// <summary>The Acoustic Object's strip: its surface.</summary>
        public static string Object(double area) => string.Format(CultureInfo.InvariantCulture, "Total area: {0:0.#} m²", area);

        /// <summary>
        /// The Scene's strip, a line each: the room's volume, or where it is open (red) when the check says it does not close;
        /// its surface (<paramref name="fallbackArea"/> when the check gives none); its faces, orange when they are too many.
        /// Without a check that says whether the room closes: its volume when known and its surface, as before the check.
        /// </summary>
        public static (string text, StripTone tone)[] SceneLines(SceneCheck? check, double fallbackArea)
        {
            var c = CultureInfo.InvariantCulture;
            var lines = new List<(string, StripTone)>();
            if (check is { IsClosed: false })
                lines.Add((check.HasBoundary ? $"Open: {check.OpenEdges.Count} edges" : "Open: no boundary", StripTone.Error));
            else if (check?.Volume is double v)
                lines.Add((string.Format(c, "Volume: {0:0} m³", v), StripTone.Normal));
            lines.Add((string.Format(c, "Area: {0:0} m²", check?.Area ?? fallbackArea), StripTone.Normal));
            if (check is { IsClosed: not null, FaceCount: int faces })
                lines.Add((string.Format(c, "Faces: {0}", faces), check.TooManyFaces ? StripTone.Warning : StripTone.Normal));
            return lines.ToArray();
        }

        /// <summary>The Scene's tooltip: its strip, then what it holds.</summary>
        public static string SceneTooltip((string text, StripTone tone)[] lines, int objects, int sources, int receivers, int rate) =>
            string.Join("\n", lines.Select(l => l.text)) + $"\n{Count(objects, "object")}, {Count(sources, "source")}, {Count(receivers, "receiver")}, {Rate(rate)}";

        public static string WorkerLine(WorkerState state, double? runningSeconds) => state switch
        {
            WorkerState.NotConfigured => "not configured",
            WorkerState.Starting => "starting",
            WorkerState.Running => $"running {(int)((runningSeconds ?? 0) / 60)} min",
            _ => "stopped",
        };
    }
}
