using System.Drawing;
using Grasshopper.GUI.Canvas;
using Grasshopper.Kernel;

namespace CompasAcoustics.Grasshopper
{
    /// <summary>
    /// The Scene's body: its controls, then its strip on a light panel, a line each, centred as Grasshopper's own: black, a
    /// line where the room is open in a dark error red, a face count that is too high in a dark warning orange.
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
            if (Scene.StripLines.Length == 0)
                return;
            // a light panel of its own, as Grasshopper's message strip: a warning or an error fills the body behind it
            var area = ExtraArea;
            var panel = Rectangle.Round(new RectangleF(area.Left + 3, area.Top + 1, area.Width - 6, area.Height - 4));
            using (var capsule = GH_Capsule.CreateCapsule(panel, GH_Palette.White, 3, 0))
                capsule.Render(g, Selected, Owner.Locked, false);
            using var format = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center, FormatFlags = StringFormatFlags.NoWrap, Trimming = StringTrimming.EllipsisCharacter };
            var top = area.Top + Padding;
            foreach (var (text, tone) in Scene.StripLines)
            {
                using var brush = new SolidBrush(ToneColor(tone));
                g.DrawString(text, GH_FontServer.StandardAdjusted, brush, new RectangleF(area.Left, top, area.Width, LineHeight), format);
                top += LineHeight;
            }
        }

        /// <summary>
        /// A line's colour: black, or a dark shade of Grasshopper's error red or warning orange, readable on the light panel
        /// (the capsule's own error and warning fills are too light for text).
        /// </summary>
        internal static Color ToneColor(StripTone tone) => tone switch
        {
            StripTone.Error => System.Drawing.Color.FromArgb(170, 20, 20),
            StripTone.Warning => System.Drawing.Color.FromArgb(190, 95, 0),
            _ => System.Drawing.Color.Black,
        };
    }
}
