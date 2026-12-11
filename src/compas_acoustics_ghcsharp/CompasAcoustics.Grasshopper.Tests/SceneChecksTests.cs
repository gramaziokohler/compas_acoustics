using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using CompasAcoustics.Pb;
using Grasshopper.Kernel;
using Rhino.Geometry;
using Xunit;

namespace CompasAcoustics.Grasshopper.Tests
{
    /// <summary>The worker's check_scene, asked once per scene and shared; the Scene component's strip, warnings and open edges from it.</summary>
    [Collection("worker override")]
    public class SceneChecksTests : IDisposable
    {
        private readonly string _home = Directory.CreateTempSubdirectory("compas_acoustics_home_").FullName;
        private readonly string _python;
        private readonly List<string> _calls = new();

        public SceneChecksTests()
        {
            _python = Path.Combine(_home, "python");
            File.WriteAllText(_python, "");
            SceneChecks.Clear();
        }

        public void Dispose()
        {
            Worker.Override = null;
            SceneChecks.Clear();
            Directory.Delete(_home, true);
        }

        private Worker Answering(Func<string, HttpResponseMessage> answer) =>
            new(new FakeStarter(), (uri, token) => new WorkerClient(uri, token, new FakeHandler((request, body) =>
            {
                var path = request.RequestUri!.AbsolutePath;
                if (path == "/ping")
                    return FakeHandler.Pong();
                if (path == "/api/info")
                    return FakeHandler.Result(new Dictionary<string, object?> { ["compas_acoustics"] = Versions.Library, ["schema"] = Schema.Hash, ["hybrid"] = true });
                _calls.Add(path);
                return answer(path);
            })), name => name == Worker.PythonVariable ? _python : null, _home, TimeSpan.Zero);

        private static List<object?> Edge(double x0, double y0, double z0, double x1, double y1, double z1) => new() { x0, y0, z0, x1, y1, z1 };

        private static HttpResponseMessage Check(double? volume = 105.0, double? area = 142.0, bool closed = true, bool boundary = true,
            List<object?>? edges = null, long faces = 6, long drawn = 6, bool many = false) =>
            FakeHandler.Result(new Dictionary<string, object?>
            {
                ["volume"] = volume, ["area"] = area, ["is_closed"] = closed, ["has_boundary"] = boundary,
                ["open_edges"] = edges ?? new List<object?>(), ["face_count"] = faces, ["drawn_face_count"] = drawn, ["too_many_faces"] = many,
            });

        private static List<object?> FourEdges() => new()
        {
            Edge(0, 0, 3, 5, 0, 3), Edge(5, 0, 3, 5, 4, 3), Edge(5, 4, 3, 0, 4, 3), Edge(0, 4, 3, 0, 0, 3),
        };

        [Fact]
        public void Of_AsksCheckSceneOncePerScene()
        {
            var worker = Answering(_ => Check());
            Assert.Equal(105.0, SceneChecks.Of(worker, new SceneData { Name = "room" })!.Volume);
            Assert.Equal(105.0, SceneChecks.Of(worker, new SceneData { Name = "room" })!.Volume);
            Assert.Equal(new[] { "/api/check_scene" }, _calls);
            Assert.NotNull(SceneChecks.Cached(new SceneData { Name = "room" }));
            Assert.Null(SceneChecks.Cached(new SceneData { Name = "another room" }));
            SceneChecks.Of(worker, new SceneData { Name = "another room" });
            Assert.Equal(2, _calls.Count);
        }

        [Fact]
        public void Of_ReadsEdgesAsLines()
        {
            var check = SceneChecks.Of(Answering(_ => Check(null, null, closed: false, edges: new List<object?> { Edge(0, 0, 0, 0, 5, 0) })), new SceneData())!;
            Assert.False(check.IsClosed);
            Assert.Equal(new[] { new Line(new Point3d(0, 0, 0), new Point3d(0, 5, 0)) }, check.OpenEdges);
            Assert.Null(check.Volume);
            Assert.Equal(6, check.FaceCount);
        }

        [Fact]
        public void Of_FallsBackToRoomMeasures_WhenTheWorkerLacksCheckScene()
        {
            var worker = Answering(path => path == "/api/check_scene"
                ? FakeHandler.Answer(HttpStatusCode.NotFound, new Dictionary<string, object?> { ["error"] = "check_scene is not part of the compas_acoustics worker API." })
                : FakeHandler.Result(new Dictionary<string, object?> { ["volume"] = 105.0, ["area"] = 142.0 }));
            var check = SceneChecks.Of(worker, new SceneData())!;
            Assert.Equal(new[] { "/api/check_scene", "/api/room_measures" }, _calls);
            Assert.Null(check.IsClosed);
            Assert.Equal(105.0, check.Volume);
            Assert.Equal(142.0, check.Area);
            Assert.Empty(check.OpenEdges);
            Assert.Null(check.FaceCount);
            Assert.False(check.TooManyFaces);
        }

        [Fact]
        public void Of_DoesNotKeepAFallback_SoAnUpgradedWorkerIsAskedAgain()
        {
            var upgraded = false;
            var worker = Answering(path => path == "/api/check_scene" && !upgraded
                ? FakeHandler.Answer(HttpStatusCode.NotFound, new Dictionary<string, object?> { ["error"] = "check_scene is not part of the compas_acoustics worker API." })
                : path == "/api/room_measures"
                    ? FakeHandler.Result(new Dictionary<string, object?> { ["volume"] = null, ["area"] = 98.0 })
                    : Check(null, null, closed: false, edges: FourEdges()));
            Assert.Null(SceneChecks.Of(worker, new SceneData { Name = "room" })!.IsClosed);
            Assert.Null(SceneChecks.Cached(new SceneData { Name = "room" }));
            upgraded = true;
            Assert.False(SceneChecks.Of(worker, new SceneData { Name = "room" })!.IsClosed);
            Assert.Equal(new[] { "/api/check_scene", "/api/room_measures", "/api/check_scene" }, _calls);
            Assert.NotNull(SceneChecks.Cached(new SceneData { Name = "room" }));
        }

        [Fact]
        public void TheStripsTones_AreReadableOnTheStrip_AndApart()
        {
            foreach (var tone in new[] { StripTone.Normal, StripTone.Warning, StripTone.Error })
                Assert.True(Contrast(SceneUi.ToneColor(tone), SceneUi.StripFill) >= 4.5, $"{tone} is too faint on the strip");
            Assert.Equal(System.Drawing.Color.White.ToArgb(), SceneUi.ToneColor(StripTone.Normal).ToArgb());
            Assert.NotEqual(SceneUi.ToneColor(StripTone.Warning).ToArgb(), SceneUi.ToneColor(StripTone.Error).ToArgb());
        }

        [Fact]
        public void TheStrip_HangsUnderTheBody_InsetAsGrasshoppers_ALineEach()
        {
            var body = new System.Drawing.RectangleF(100, 200, 150, 120);
            var strip = SceneUi.Strip(body, 3);
            Assert.Equal(body.Bottom, strip.Top);
            Assert.Equal(body.Left + SceneUi.Inset, strip.Left);
            Assert.Equal(body.Right - SceneUi.Inset, strip.Right);
            Assert.Equal(3 * SceneUi.LineHeight + 2 * SceneUi.Padding, strip.Height);
            Assert.Equal(0, SceneUi.Strip(body, 0).Height);
        }

        [Fact]
        public void AStripLine_SplitsAtItsColon_IntoLabelAndValue()
        {
            Assert.Equal(("Volume", (string?)"105 m\u00b3"), SceneUi.Split("Volume: 105 m\u00b3"));
            Assert.Equal(("Open", (string?)"4 edges"), SceneUi.Split("Open: 4 edges"));
            Assert.Equal(("no colon here", (string?)null), SceneUi.Split("no colon here"));
        }

        [Fact]
        public void TheColons_LineUpAfterTheWidestLabel()
        {
            Assert.Equal(10 + 42, SceneUi.ColonX(10, new[] { 30f, 42f, 25f }));
            Assert.Equal(10, SceneUi.ColonX(10, Array.Empty<float>()));
        }

        /// <summary>The WCAG contrast ratio of two colours.</summary>
        private static double Contrast(System.Drawing.Color a, System.Drawing.Color b)
        {
            static double Channel(int c) => c / 255.0 <= 0.03928 ? c / 255.0 / 12.92 : Math.Pow((c / 255.0 + 0.055) / 1.055, 2.4);
            static double Luminance(System.Drawing.Color c) => 0.2126 * Channel(c.R) + 0.7152 * Channel(c.G) + 0.0722 * Channel(c.B);
            var (high, low) = (Math.Max(Luminance(a), Luminance(b)), Math.Min(Luminance(a), Luminance(b)));
            return (high + 0.05) / (low + 0.05);
        }

        [Fact]
        public void Of_IsNull_WithNoWorker()
        {
            var worker = new Worker(new FakeStarter(), (uri, token) => new WorkerClient(uri, token), name => null, _home, TimeSpan.Zero);
            Assert.Null(SceneChecks.Of(worker, new SceneData()));
            Assert.Null(SceneChecks.Cached(new SceneData()));
        }

        private static SceneCheck Closed(int faces = 6, bool many = false) =>
            new(105.0, 142.0, true, true, Array.Empty<Line>(), faces, faces, many);

        [Fact]
        public void SceneLines_Closed() =>
            Assert.Equal(new[] { ("Volume: 105 m³", StripTone.Normal), ("Area: 142 m²", StripTone.Normal), ("Faces: 6", StripTone.Normal) },
                MessageText.SceneLines(Closed(), 0));

        [Fact]
        public void SceneLines_Open()
        {
            var edges = Enumerable.Range(0, 4).Select(i => new Line(new Point3d(i, 0, 0), new Point3d(i, 1, 0))).ToArray();
            var lines = MessageText.SceneLines(new SceneCheck(null, null, false, true, edges, 6, 6, false), 98);
            Assert.Equal(new[] { ("Open: 4 edges", StripTone.Error), ("Area: 98 m²", StripTone.Normal), ("Faces: 6", StripTone.Normal) }, lines);
            Assert.DoesNotContain(lines, l => l.text.StartsWith("Volume"));
        }

        [Fact]
        public void SceneLines_NoBoundary() =>
            Assert.Equal(("Open: no boundary", StripTone.Error),
                MessageText.SceneLines(new SceneCheck(null, null, false, false, Array.Empty<Line>(), 2, 2, false), 10)[0]);

        [Fact]
        public void SceneLines_ManyFaces() =>
            Assert.Contains(("Faces: 2431", StripTone.Warning), MessageText.SceneLines(Closed(2431, many: true), 0));

        [Fact]
        public void SceneLines_UnknownCheck()
        {
            Assert.Equal(new[] { ("Area: 98 m²", StripTone.Normal) }, MessageText.SceneLines(null, 98));
            Assert.Equal(new[] { ("Volume: 105 m³", StripTone.Normal), ("Area: 142 m²", StripTone.Normal) },
                MessageText.SceneLines(new SceneCheck(105.0, 142.0, null, true, Array.Empty<Line>(), null, null, false), 98));
        }

        [Fact]
        public void RoomScene_StartsWithItsPreviewOn() => Assert.False(new RoomSceneComponent().PreviewOffByDefault);

        [Fact]
        public void RoomScene_PreviewsNoOutput()
        {
            var scene = new RoomSceneComponent();
            Assert.Equal(new[] { "scene", "open_edges" }, scene.Params.Output.Select(p => p.Name));
            Assert.All(scene.Params.Output, p => Assert.False(scene.PreviewsOutput(p)));
        }

        private void Override(Func<HttpResponseMessage> check) =>
            Worker.Override = Answering(path => path == "/api/make_scene"
                ? FakeHandler.Result(new SceneData
                {
                    Name = "room", SamplingRate = 48000,
                    AcousticObjects = { new AcousticObjectData { Guid = "o0" } }, Sources = { new SourceData { Guid = "s0" } }, Receivers = { new ReceiverData { Guid = "r0" } },
                })
                : check());

        private static FakeAccess Inputs()
        {
            var access = new FakeAccess();
            access.Lists["objects"] = new List<AcousticObjectGoo> { new(new AcousticObjectData { Guid = "o0" }) };
            access.Lists["sources"] = new List<SourceGoo> { new(new SourceData { Guid = "s0" }) };
            access.Lists["receivers"] = new List<ReceiverGoo> { new(new ReceiverData { Guid = "r0" }) };
            return access;
        }

        private static void Solve(ComponentBase component, IGH_DataAccess access) =>
            typeof(GH_Component).GetMethod("SolveInstance", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.Invoke(component, new object?[] { access });

        [Fact]
        public void RoomScene_Open_WarnsAndStillOutputsTheScene()
        {
            Override(() => Check(null, null, closed: false, edges: FourEdges()));
            var scene = new RoomSceneComponent();
            var access = Inputs();
            Solve(scene, access);
            Assert.Equal(new[] { "The room is open at 4 edges (red in the viewport). Simulations won't run until it closes." },
                scene.RuntimeMessages(GH_RuntimeMessageLevel.Warning));
            Assert.Empty(scene.RuntimeMessages(GH_RuntimeMessageLevel.Error));
            Assert.IsType<SceneGoo>(access.OutputItems[0]);
            Assert.Equal(4, access.OutputLists["open_edges"].Count);
            Assert.Equal(new Line(new Point3d(0, 0, 3), new Point3d(5, 0, 3)), access.OutputLists["open_edges"][0]);
            Assert.Equal(("Open: 4 edges", StripTone.Error), scene.StripLines[0]);
            // the component draws its strip itself; the tooltip keeps the whole text
            Assert.Null(scene.Message);
            Assert.Contains("1 object, 1 source, 1 receiver, 48 kHz", scene.FullMessage);
            Assert.Contains("Open: 4 edges", scene.FullMessage);
        }

        [Fact]
        public void RoomScene_NoBoundary_Warns()
        {
            Override(() => Check(null, null, closed: false, boundary: false, faces: 2, drawn: 2));
            var scene = new RoomSceneComponent();
            Solve(scene, Inputs());
            Assert.Equal(new[] { "The room has no boundary surfaces (role='boundary'). Simulations won't run until it closes." },
                scene.RuntimeMessages(GH_RuntimeMessageLevel.Warning));
        }

        [Fact]
        public void RoomScene_ManyFaces_Warns()
        {
            Override(() => Check(faces: 2431, drawn: 2600, many: true));
            var scene = new RoomSceneComponent();
            var access = Inputs();
            Solve(scene, access);
            Assert.Equal(new[] { "2431 faces (from 2600 drawn): simulations will be slow. Simplify the model." },
                scene.RuntimeMessages(GH_RuntimeMessageLevel.Warning));
            Assert.Empty(access.OutputLists["open_edges"]);
        }

        [Fact]
        public void RoomScene_Closed_DoesNotWarn()
        {
            Override(() => Check());
            var scene = new RoomSceneComponent();
            Solve(scene, Inputs());
            Assert.Empty(scene.RuntimeMessages(GH_RuntimeMessageLevel.Warning));
            Assert.Equal(new[] { ("Volume: 105 m³", StripTone.Normal), ("Area: 142 m²", StripTone.Normal), ("Faces: 6", StripTone.Normal) }, scene.StripLines);
        }
    }
}
