using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using Grasshopper.GUI.Canvas;
using Grasshopper.Kernel;

namespace CompasAcoustics.Grasshopper
{
    /// <summary>
    /// The Scene's attributes: its body, then its message strip under it, where Grasshopper draws its own and in its grey, a
    /// line each, a table of label, colon and value: white, a line where the room is open in a light red, a face count that is
    /// too high in a light orange.
    /// Grasshopper's strip takes one colour of text and the component's warning or error tint, which would hide them.
    /// </summary>
    public sealed class SceneUi : ComponentUi
    {
        /// <summary>The height of a line of the strip, the room above and below its lines, and its inset from the body's sides.</summary>
        internal const float LineHeight = 11, Padding = 2, Inset = 6;

        /// <summary>Grasshopper's message strip grey.</summary>
        internal static readonly Color StripFill = Color.FromArgb(65, 65, 65);

        public SceneUi(RoomSceneComponent owner) : base(owner) { }

        private RoomSceneComponent Scene => (RoomSceneComponent)Owner;

        /// <summary>The strip's height for <paramref name="lines"/> lines; none without lines.</summary>
        internal static float Height(int lines) => lines == 0 ? 0 : lines * LineHeight + 2 * Padding;

        /// <summary>The strip under the body <paramref name="body"/>, as Grasshopper places its own.</summary>
        internal static RectangleF Strip(RectangleF body, int lines) => new(body.X + Inset, body.Bottom, body.Width - 2 * Inset, Height(lines));

        protected override void Render(GH_Canvas canvas, Graphics graphics, GH_CanvasChannel channel)
        {
            base.Render(canvas, graphics, channel);
            var lines = Scene.StripLines;
            if (channel != GH_CanvasChannel.Objects || lines.Length == 0)
                return;
            var strip = Strip(Bounds, lines.Length);
            using (var path = BottomRounded(strip, 3))
            using (var fill = new SolidBrush(StripFill))
                graphics.FillPath(fill, path);
            // a table: the labels from the left, their colons in a column after the longest, the values after them
            var font = GH_FontServer.StandardAdjusted;
            using var format = new StringFormat(StringFormat.GenericTypographic) { LineAlignment = StringAlignment.Center, FormatFlags = StringFormatFlags.NoWrap, Trimming = StringTrimming.EllipsisCharacter };
            var cells = lines.Select(l => (cell: Split(l.text), l.tone)).ToArray();
            var colon = ColonX(strip.Left + TextInset, cells.Select(c => graphics.MeasureString(c.cell.label, font, PointF.Empty, format).Width));
            var value = colon + graphics.MeasureString(": ", font, PointF.Empty, format).Width;
            var top = strip.Top + Padding;
            foreach (var ((label, text), tone) in cells)
            {
                using var brush = new SolidBrush(ToneColor(tone));
                if (text == null)
                    graphics.DrawString(label, font, brush, new RectangleF(strip.Left + TextInset, top, strip.Width - 2 * TextInset, LineHeight), format);
                else
                {
                    graphics.DrawString(label, font, brush, new RectangleF(strip.Left + TextInset, top, colon - strip.Left - TextInset, LineHeight), format);
                    graphics.DrawString(":", font, brush, new RectangleF(colon, top, value - colon, LineHeight), format);
                    graphics.DrawString(text, font, brush, new RectangleF(value, top, Math.Max(strip.Right - TextInset - value, 0), LineHeight), format);
                }
                top += LineHeight;
            }
        }

        /// <summary>The room left of the strip's text.</summary>
        internal const float TextInset = 4;

        /// <summary>A line's label and value, either side of its first ": "; the whole line and no value without one.</summary>
        internal static (string label, string? value) Split(string line)
        {
            var at = line.IndexOf(": ", StringComparison.Ordinal);
            return at < 0 ? (line, null) : (line.Substring(0, at), line.Substring(at + 2));
        }

        /// <summary>Where the colons go: after the widest of the labels <paramref name="widths"/>, from <paramref name="left"/>.</summary>
        internal static float ColonX(float left, IEnumerable<float> widths) => left + widths.DefaultIfEmpty(0).Max();

        /// <summary>A rectangle with its bottom corners rounded by <paramref name="radius"/>, as the strip hangs from the body.</summary>
        private static GraphicsPath BottomRounded(RectangleF r, float radius)
        {
            var d = 2 * radius;
            var path = new GraphicsPath();
            path.AddLine(r.Left, r.Top, r.Right, r.Top);
            path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            path.AddArc(r.Left, r.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }

        /// <summary>A line's colour on the strip's grey: white, or a light shade of Grasshopper's error red or warning orange.</summary>
        internal static Color ToneColor(StripTone tone) => tone switch
        {
            StripTone.Error => Color.FromArgb(255, 140, 130),
            StripTone.Warning => Color.FromArgb(255, 170, 50),
            _ => Color.White,
        };
    }
}
