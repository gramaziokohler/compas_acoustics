using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net.Http;
using CompasAcoustics.Pb;
using Grasshopper.Kernel;
using Xunit;

namespace CompasAcoustics.Grasshopper.Tests
{
    /// <summary>Simulate Mono runs on Run, as Simulate Binaural and Simulate Ambisonics do, and keeps its responses for the same scene.</summary>
    [Collection("worker override")]
    public class MonoRunTests : IDisposable
    {
        private readonly List<string> _calls = new();
        // what /api/check_scene answers; null answers like the other paths, without is_closed (an unknown check)
        private Func<HttpResponseMessage>? _check;
        // when set, /api/simulate answers only once it is set
        private System.Threading.ManualResetEventSlim? _gate;
        private readonly string _home = Directory.CreateTempSubdirectory("compas_acoustics_home_").FullName;

        public MonoRunTests()
        {
            var python = Path.Combine(_home, "python");
            File.WriteAllText(python, "");
            SceneChecks.Clear();
            Worker.Override = new Worker(new FakeStarter(), (uri, token) => new WorkerClient(uri, token, new FakeHandler(Answer)),
                name => name == Worker.PythonVariable ? python : null, _home, TimeSpan.Zero);
        }

        public void Dispose()
        {
            Worker.Override = null;
            SceneChecks.Clear();
            Directory.Delete(_home, true);
        }

        private HttpResponseMessage Answer(HttpRequestMessage request, byte[] body)
        {
            var path = request.RequestUri!.AbsolutePath;
            if (path == "/ping")
                return FakeHandler.Pong();
            if (path == "/api/info")
                return FakeHandler.Result(new Dictionary<string, object?> { ["compas_acoustics"] = Versions.Library, ["schema"] = Schema.Hash, ["hybrid"] = true });
            _calls.Add(path);
            if (path == "/api/check_scene" && _check != null)
                return _check();
            if (path == "/api/simulate")
                _gate?.Wait(TimeSpan.FromSeconds(5));
            var response = new ImpulseResponseData
            {
                Source = new SourceData { Guid = "a-s0", Name = "s0" }, Receiver = new ReceiverData { Guid = "r0", Name = "r0" },
                Shape = { 4 }, SamplingRate = 48000, Samples = { 1.0, 0.5, 0.25, 0.0 },
            };
            return FakeHandler.Result(new Dictionary<string, object?>
            {
                ["responses"] = new Dictionary<string, object?> { ["mono"] = new Dictionary<string, object?> { ["r0_a-s0"] = response } },
            });
        }

        private static FakeAccess Access(string guid = "a", bool run = false, int? ismOrder = null, string? sound = null)
        {
            var source = new SourceData { Guid = $"{guid}-s0", Name = "s0" };
            if (sound != null)
                source.SoundFile = sound;
            var access = new FakeAccess();
            access.Items["scene"] = new SceneGoo(new SceneData
            {
                Guid = guid, SamplingRate = 48000, Sources = { source }, Receivers = { new ReceiverData { Guid = "r0", Name = "r0" } },
            });
            if (ismOrder != null)
                access.Items["ism_order"] = ismOrder.Value;
            if (run)
                access.Items["run"] = true;
            return access;
        }

        private static void Solve(ComponentBase component, IGH_DataAccess access) =>
            typeof(GH_Component).GetMethod("SolveInstance", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.Invoke(component, new object?[] { access });

        private static void WaitForTheRun(ComponentBase component)
        {
            var deadline = DateTime.UtcNow.AddSeconds(5);
            while (component.Runs.AnyRunning && DateTime.UtcNow < deadline)
                System.Threading.Thread.Sleep(10);
            Assert.False(component.Runs.AnyRunning);
        }

        private SimulateMonoComponent Ran()
        {
            var mono = new SimulateMonoComponent();
            Solve(mono, Access(run: true));
            WaitForTheRun(mono);
            var access = Access();
            Solve(mono, access);
            Assert.Equal("simulated 1 response", (mono.FullMessage ?? mono.Message));
            Assert.Single(access.OutputLists["irs"]);
            return mono;
        }

        [Fact]
        public void BeforeRun_CallsNoWorker_AndAsksForRun()
        {
            var mono = new SimulateMonoComponent();
            var access = Access();
            Solve(mono, access);
            Solve(mono, Access(ismOrder: 2));
            Assert.False(mono.Runs.AnyRunning);
            Assert.DoesNotContain("/api/simulate", _calls);
            Assert.Equal("press Run", (mono.FullMessage ?? mono.Message));
            Assert.Empty(access.OutputLists["irs"]);
        }

        private static HttpResponseMessage Check(bool closed, bool boundary = true, int edges = 0) =>
            FakeHandler.Result(new Dictionary<string, object?>
            {
                ["volume"] = closed ? 105.0 : null, ["area"] = closed ? 142.0 : null, ["is_closed"] = closed, ["has_boundary"] = boundary,
                ["open_edges"] = Enumerable.Range(0, edges).Select(i => (object?)new List<object?> { (double)i, 0.0, 0.0, i + 1.0, 0.0, 0.0 }).ToList(),
                ["face_count"] = 6L, ["drawn_face_count"] = 6L, ["too_many_faces"] = false,
            });

        [Fact]
        public void AnOpenScene_ShowsTheErrorBeforeRun_AndRefusesRun()
        {
            _check = () => Check(false, edges: 4);
            var mono = new SimulateMonoComponent();
            Solve(mono, Access());
            Assert.Equal("scene is open at 4 edges: close it to run", Assert.Single(mono.RuntimeMessages(GH_RuntimeMessageLevel.Error)));
            Assert.Equal("scene is open at 4 edges\nclose it to run", mono.Message);
            Solve(mono, Access(run: true));
            Assert.Equal("scene is open at 4 edges: close it to run", Assert.Single(mono.RuntimeMessages(GH_RuntimeMessageLevel.Error)));
            Assert.False(mono.Runs.AnyRunning);
            Assert.DoesNotContain("/api/simulate", _calls);
        }

        [Fact]
        public void ARunInProgress_IsCancelledWhenTheSceneOpens_AndRunsAgainOnceItCloses()
        {
            _gate = new System.Threading.ManualResetEventSlim(false);
            try
            {
                var mono = new SimulateMonoComponent();
                Solve(mono, Access(run: true));
                Assert.True(mono.Runs.AnyRunning);
                _check = () => Check(false, edges: 4);
                SceneChecks.Clear();
                Solve(mono, Access("b"));
                Assert.False(mono.Runs.AnyRunning);
                Assert.Equal("scene is open at 4 edges: close it to run", Assert.Single(mono.RuntimeMessages(GH_RuntimeMessageLevel.Error)));
                _check = () => Check(true);
                SceneChecks.Clear();
                Solve(mono, Access("c", run: true));
                Assert.True(mono.Runs.AnyRunning);
                _gate.Set();
                WaitForTheRun(mono);
            }
            finally
            {
                _gate.Set();
            }
        }

        [Fact]
        public void ASceneWithoutBoundary_SaysSo()
        {
            _check = () => Check(false, boundary: false);
            var mono = new SimulateMonoComponent();
            Solve(mono, Access(run: true));
            Assert.Equal("scene has no boundary surfaces: close it to run", Assert.Single(mono.RuntimeMessages(GH_RuntimeMessageLevel.Error)));
            Assert.Equal("scene has no boundary surfaces\nclose it to run", mono.Message);
            Assert.DoesNotContain("/api/simulate", _calls);
        }

        [Fact]
        public void AnUnknownCheck_DoesNotBlock()
        {
            _check = () => FakeHandler.Answer(System.Net.HttpStatusCode.NotFound, new Dictionary<string, object?> { ["error"] = "check_scene is not part of the compas_acoustics worker API." });
            var mono = new SimulateMonoComponent();
            Solve(mono, Access(run: true));
            WaitForTheRun(mono);
            Assert.Empty(mono.RuntimeMessages(GH_RuntimeMessageLevel.Error));
            Assert.Contains("/api/simulate", _calls);
        }

        [Fact]
        public void ASceneCheckedByTheSceneComponent_IsNotAskedAgain()
        {
            _check = () => Check(true);
            var access = Access();
            SceneChecks.Of(Worker.Instance, ((SceneGoo)access.Items["scene"]!).Value);
            Assert.Single(_calls);
            Solve(new SimulateMonoComponent(), access);
            Assert.Equal(new[] { "/api/check_scene" }, _calls);
        }

        [Fact]
        public void Run_RunsOnce()
        {
            Ran();
            Assert.Equal(new[] { "/api/simulate" }, _calls.Where(c => c != "/api/check_scene"));
        }

        [Fact]
        public void TheSameSceneAfterARun_KeepsTheResponses_WithoutAWorkerCall()
        {
            var mono = Ran();
            var access = Access("b");
            Solve(mono, access);
            Assert.False(mono.Runs.AnyRunning);
            Assert.Single(_calls, c => c != "/api/check_scene");
            Assert.Equal("simulated 1 response", (mono.FullMessage ?? mono.Message));
            Assert.Equal("b-s0", ((ImpulseResponseGoo)Assert.Single(access.OutputLists["irs"])!).SourceGuid);
        }

        [Fact]
        public void AChangedSetting_SaysTheResponsesAreStale_AndAsksForRun()
        {
            var mono = Ran();
            var access = Access(ismOrder: 5);
            Solve(mono, access);
            Assert.False(mono.Runs.AnyRunning);
            Assert.Single(_calls, c => c != "/api/check_scene");
            Assert.Equal("settings changed,\nrerun the simulation", (mono.FullMessage ?? mono.Message));
            Assert.Single(mono.RuntimeMessages(GH_RuntimeMessageLevel.Warning));
            Assert.Single(access.OutputLists["irs"]);
        }

        [Fact]
        public void ASoundOnlyChange_KeepsTheResponses_WithTheNewSound()
        {
            var mono = Ran();
            var access = Access("c", sound: "speech");
            Solve(mono, access);
            Assert.Single(_calls, c => c != "/api/check_scene");
            Assert.Equal("simulated 1 response", (mono.FullMessage ?? mono.Message));
            var ir = (ImpulseResponseGoo)Assert.Single(access.OutputLists["irs"])!;
            Assert.Equal("speech", ir.Value.Source.SoundFile);
            Assert.Equal("c-s0", ir.SourceGuid);
        }

        [Fact]
        public void AnotherScene_KeepsTheResponses_AndSaysTheModelChanged()
        {
            var mono = Ran();
            var access = Access();
            var scene = (SceneGoo)access.Items["scene"];
            scene.Value.Receivers[0].Name = "moved";
            Solve(mono, access);
            Assert.Single(_calls, c => c != "/api/check_scene");
            Assert.Equal("model changed,\nrerun the simulation", (mono.FullMessage ?? mono.Message));
            Assert.Single(mono.RuntimeMessages(GH_RuntimeMessageLevel.Warning));
            var ir = (ImpulseResponseGoo)Assert.Single(access.OutputLists["irs"])!;
            Assert.False(SimulatedScene.Same(ir.SimulatedFor!, scene));
        }

        [Fact]
        public void TheResponsesOfARun_CarryTheSceneTheyWereSimulatedFor()
        {
            var mono = Ran();
            var access = Access("b");
            Solve(mono, access);
            var ir = (ImpulseResponseGoo)Assert.Single(access.OutputLists["irs"])!;
            Assert.True(SimulatedScene.Same(ir.SimulatedFor!, (SceneGoo)access.Items["scene"]));
        }
    }
}
