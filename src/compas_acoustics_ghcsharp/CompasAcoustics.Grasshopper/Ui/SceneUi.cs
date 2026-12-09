using System.Drawing;
using Grasshopper.GUI.Canvas;
using Grasshopper.Kernel;

namespace CompasAcoustics.Grasshopper
{
    /// <summary>
    /// The Scene's body: its controls, then its strip, a line each, centred as Grasshopper's own: black, a line where the
    /// room is open in Grasshopper's error colour, a face count that is too high in its warning colour.
    /// </summary>
    public sealed class SceneUi : ComponentUi
    {
        /// <summary>The height of a line of the strip, and the room above and below it.</summary>
        internal const float LineHeight = 12, Padding = 3;

        public SceneUi(RoomSceneComponent owner) : base(owner) { }

        private RoomSceneComponent Scene => (RoomSceneComponent)Owner;

        /// <summary>The strip's height for <paramref name="lines"/> lines; none without lines.</summary>
        internal static float Height(int lines) => lines == 0 ? 0 : lines * LineHeight + 2 * Padding;

        protected override float ExtraHeight => Height(Scene.StripLines.Length);

        protected override void RenderExtra(GH_Canvas canvas, Graphics g)
        {
            var area = ExtraArea;
            using var format = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center, FormatFlags = StringFormatFlags.NoWrap, Trimming = StringTrimming.EllipsisCharacter };
            var top = area.Top + Padding;
            foreach (var (text, tone) in Scene.StripLines)
            {
                using var brush = new SolidBrush(Color(tone));
                g.DrawString(text, GH_FontServer.StandardAdjusted, brush, new RectangleF(area.Left, top, area.Width, LineHeight), format);
                top += LineHeight;
            }
        }

        private static Color Color(StripTone tone) => tone switch
        {
            StripTone.Error => GH_Skin.palette_error_standard.Fill,
            StripTone.Warning => GH_Skin.palette_warning_standard.Fill,
            _ => System.Drawing.Color.Black,
        };
    }
}
