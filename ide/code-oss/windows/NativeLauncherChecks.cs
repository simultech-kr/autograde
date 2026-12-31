// This executable must run on Windows; a successful cross-compile is not a pass.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;

namespace Autograde.NativeWindows
{
    internal static class NativeLauncherChecks
    {
        private static void Assert(bool value, string message) { if (!value) throw new Exception(message); }
        private static bool Blocked(Action action)
        {
            try { action(); return false; }
            // InvalidDataException is not an IOException. Ownership and reparse
            // guards deliberately throw it when recovery must preserve files.
            catch (InvalidDataException) { return true; }
            catch (IOException) { return true; }
            catch (InvalidOperationException) { return true; }
        }
        private static void CheckBlockedHelper()
        {
            Assert(!Blocked(() => { }), "Successful recovery was reported as blocked.");
            Assert(Blocked(() => { throw new InvalidDataException("synthetic ownership guard"); }), "Ownership rejection escaped the recovery assertion.");
            Assert(Blocked(() => { throw new IOException("synthetic locked file"); }), "I/O rejection escaped the recovery assertion.");
            Assert(Blocked(() => { throw new InvalidOperationException("synthetic live launcher"); }), "Live-launcher rejection escaped the recovery assertion.");
            var unexpected = new ArgumentException("synthetic unexpected failure"); bool propagated = false;
            try { Blocked(() => { throw unexpected; }); }
            catch (ArgumentException error) { propagated = Object.ReferenceEquals(error, unexpected); }
            Assert(propagated, "An unexpected exception was hidden as a successful safety check.");
            Console.WriteLine("PASS: recovery assertion recognizes expected guards and propagates unexpected failures");
        }
        private static void ReplaceOwner(string file, IDictionary<string, object> owner) { File.Delete(file); NativePaths.WriteJson(file, owner); }
        private static void MarkStopped(NativeSessionStore store, string session)
        {
            var owner = NativePaths.ReadJson(Path.Combine(session, ".native-owner.json"));
            owner["launcherPid"] = Int32.MaxValue; owner["launcherStarted"] = "0";
            ReplaceOwner(Path.Combine(session, ".native-owner.json"), owner);
            if (session == store.Current) ReplaceOwner(Path.Combine(store.Sessions, ".current-owner.json"), owner);
        }
        private static void WriteSessionHistory(string session)
        {
            string temporary = Path.Combine(session, "tmp");
            NativePaths.PrivateDirectory(temporary, true);
            var env = NativeToolchain.EnvironmentFor(temporary, Path.Combine(temporary, "no-vswhere.exe"),
                delegate { throw new Exception("Unexpected toolchain lookup."); });
            foreach (string key in new[] { "HISTFILE", "PYTHON_HISTORY", "LESSHISTFILE" }) {
                string file = env[key];
                Assert(Path.GetDirectoryName(file) == temporary && !NativePaths.Exists(file), "Unexpected history path or stale session history.");
                File.WriteAllText(file, "synthetic command");
            }
        }
        private static void CheckRetention(NativeSessionStore store, string exported)
        {
            string session = store.CreateSession(NativeCleanupPolicy.NextStart), id = store.SessionId(session);
            string ownerFile = Path.Combine(session, ".native-owner.json"), anchor = Path.Combine(store.Sessions, ".current-owner.json");
            var owner = NativePaths.ReadJson(ownerFile);
            Assert(Object.Equals(owner["cleanupMode"], NativeCleanupPolicy.NextStart) && Object.Equals(NativePaths.ReadJson(anchor)["cleanupMode"], NativeCleanupPolicy.NextStart), "Explicit next_start mode was not recorded in both ownership proofs.");
            foreach (string name in new[] { "workspace", "materials", "r", "home", "appdata", "localappdata", "tmp", "build" }) {
                string directory = Path.Combine(session, name); NativePaths.PrivateDirectory(directory, true);
                File.WriteAllText(Path.Combine(directory, "fixture.txt"), name == "workspace" || name == "materials" ? "synthetic learner content" : "synthetic credential/cache");
            }
            WriteSessionHistory(session);
            NativePaths.WriteJson(Path.Combine(session, ".autograde-session.json"), new { schema = 1, sessionId = id, cleanupMode = NativeCleanupPolicy.NextStart });
            owner["cleanupMode"] = NativeCleanupPolicy.OnExit; ReplaceOwner(ownerFile, owner);
            Assert(Blocked(() => store.FinishSession(session)) && File.Exists(Path.Combine(session, "workspace", "fixture.txt")), "Exit accepted a policy different from the parent proof.");
            owner["cleanupMode"] = NativeCleanupPolicy.NextStart; ReplaceOwner(ownerFile, owner);
            string pending = Path.Combine(session, ".native-launch-pending.json"); NativePaths.WriteJson(pending, new { schema = 1 });
            Assert(Blocked(() => store.FinishSession(session)) && File.Exists(Path.Combine(session, "r", "fixture.txt")), "Retention ignored unconfirmed process containment.");
            File.Delete(pending);
            string junction = Path.Combine(session, "workspace", "export-junction");
            string command = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), @"System32\cmd.exe");
            using (var link = Process.Start(new ProcessStartInfo(command, "/d /c mklink /J " + NativePaths.Quote(junction) + " " + NativePaths.Quote(store.Exports)) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true })) {
                Assert(link.WaitForExit(10000) && link.ExitCode == 0, "Could not create the next-start NTFS junction fixture.");
            }
            Assert(Blocked(() => store.FinishSession(session)) && File.Exists(Path.Combine(session, "r", "fixture.txt")) && File.ReadAllText(exported) == "synthetic export", "Next-start exit ignored a retained-workspace link or touched exports.");
            Directory.Delete(junction, false);
            string held = Path.Combine(session, "r", "fixture.txt");
            using (var handle = new FileStream(held, FileMode.Open, FileAccess.Read, FileShare.None)) {
                Assert(Blocked(() => store.FinishSession(session)) && File.Exists(ownerFile) && File.Exists(anchor), "Locked credential cleanup lost recovery evidence.");
            }
            store.FinishSession(session);
            Assert(File.Exists(Path.Combine(session, "workspace", "fixture.txt")) && File.Exists(Path.Combine(session, "materials", "fixture.txt")), "Next-start exit removed learner code or materials.");
            foreach (string name in new[] { "r", "home", "appdata", "localappdata", "tmp", "build" }) Assert(!NativePaths.Exists(Path.Combine(session, name)), "Next-start exit retained authentication/runtime/build data.");
            Assert(File.Exists(ownerFile) && File.Exists(anchor) && File.Exists(Path.Combine(session, ".autograde-session.json")), "Next-start exit lost ownership markers.");
            Assert(File.ReadAllText(exported) == "synthetic export", "Next-start exit altered an export.");
            Assert(Blocked(() => store.CreateSession()), "Retained session was reused before recovery.");
            MarkStopped(store, session); store.Recover();
            Assert(!Directory.Exists(session) && !File.Exists(anchor) && File.ReadAllText(exported) == "synthetic export", "New-session recovery did not remove retained contents or changed exports.");
            session = store.CreateSession();
            Assert(store.SessionId(session) != id && !Directory.Exists(Path.Combine(session, "workspace")), "New session retained the previous identity or payload.");
            store.Cleanup(session);
            session = store.CreateSession(NativeCleanupPolicy.OnExit); File.WriteAllText(Path.Combine(session, "answer.c"), "synthetic learner content");
            pending = Path.Combine(session, ".native-launch-pending.json"); NativePaths.WriteJson(pending, new { schema = 1 });
            Assert(Blocked(() => store.FinishSession(session)) && File.Exists(Path.Combine(session, "answer.c")), "On-exit policy bypassed an unconfirmed process-containment marker.");
            File.Delete(pending);
            store.FinishSession(session); Assert(!Directory.Exists(session) && !File.Exists(anchor), "Operator on_exit did not remove the full session.");
            session = store.CreateSession(); owner = NativePaths.ReadJson(Path.Combine(session, ".native-owner.json")); owner.Remove("cleanupMode");
            ReplaceOwner(Path.Combine(session, ".native-owner.json"), owner); ReplaceOwner(anchor, owner);
            store.FinishSession(session); Assert(!Directory.Exists(session), "Legacy missing mode did not preserve full-cleanup behavior.");
            Console.WriteLine("PASS: explicit next-start retention, trusted policy, credential/cache removal, fresh next-session identity, on-exit cleanup and unchanged exports");
        }
        private static string StartIdleSession(NativeSessionStore store)
        {
            string session = store.CreateSession(NativeCleanupPolicy.NextStart);
            foreach (string name in new[] { "workspace", "materials", "r", "home" }) NativePaths.PrivateDirectory(Path.Combine(session, name), true);
            File.WriteAllText(Path.Combine(session, "r", "cache.txt"), "synthetic cache");
            NativePaths.WriteJson(Path.Combine(session, ".autograde-session.json"), new { schema = 1, sessionId = store.SessionId(session), cleanupMode = NativeCleanupPolicy.NextStart });
            return session;
        }
        private static void CheckIdleRetention(NativeSessionStore store, string exported)
        {
            string anchor = Path.Combine(store.Sessions, ".current-owner.json");
            string session = store.CreateSession(NativeCleanupPolicy.NextStart);
            store.FinishSession(session);
            Assert(!Directory.Exists(session) && !File.Exists(anchor), "A launch ending before workspace setup left an empty retained session.");
            session = StartIdleSession(store);
            string owner = Path.Combine(session, ".native-owner.json"), state = Path.Combine(session, ".autograde-session.json");
            string pending = Path.Combine(session, ".native-launch-pending.json");
            NativePaths.WriteJson(pending, new { schema = 1 });
            Assert(Blocked(() => store.FinishSession(session)) && File.Exists(owner) && File.Exists(anchor) && File.Exists(pending),
                "An idle seat bypassed pending process containment.");
            File.Delete(pending);
            store.FinishSession(session);
            Assert(Directory.GetFileSystemEntries(store.Sessions).Length == 0, "An idle session blocked the next seat inspection.");

            foreach (string area in new[] { "workspace", "materials" }) {
                foreach (bool folder in new[] { false, true }) {
                    session = StartIdleSession(store);
                    string payload = Path.Combine(session, area, folder ? "20211001" : "empty.txt");
                    if (folder) NativePaths.PrivateDirectory(payload, true); else File.WriteAllText(payload, "");
                    store.FinishSession(session);
                    Assert(NativePaths.Exists(payload) && File.Exists(owner) && File.Exists(anchor) && File.Exists(state)
                        && Directory.Exists(Path.Combine(session, "workspace")) && Directory.Exists(Path.Combine(session, "materials"))
                        && !Directory.Exists(Path.Combine(session, "r")) && !Directory.Exists(Path.Combine(session, "home")),
                        "A single entry in " + area + " was treated as an idle session or runtime data survived.");
                    MarkStopped(store, session); store.Recover();
                }
            }
            session = StartIdleSession(store);
            string original = File.ReadAllText(state);
            File.WriteAllText(state, "{\"sessionId\":\"other\"}");
            Assert(Blocked(() => store.FinishSession(session)) && File.Exists(state) && File.Exists(owner) && File.Exists(anchor),
                "Inconsistent idle session identity lost recovery evidence.");
            File.WriteAllText(state, original);
            using (var handle = new FileStream(state, FileMode.Open, FileAccess.Read, FileShare.None)) {
                Assert(Blocked(() => store.FinishSession(session)) && File.Exists(owner) && File.Exists(anchor),
                    "A locked session record lost the ownership proofs.");
            }
            store.FinishSession(session);
            Assert(Directory.GetFileSystemEntries(store.Sessions).Length == 0 && File.ReadAllText(exported) == "synthetic export",
                "Retrying an idle exit left a session or changed an export.");
            Console.WriteLine("PASS: next-start clears only idle seats, retains single files or empty student folders and preserves recovery evidence");
        }
        private static void CheckStudentFolderExit(NativeSessionStore store, string exported)
        {
            string session = store.CreateSession(), anchor = Path.Combine(store.Sessions, ".current-owner.json");
            WriteSessionHistory(session);
            Assert(Object.Equals(NativePaths.ReadJson(Path.Combine(session, ".native-owner.json"))["cleanupMode"], NativeCleanupPolicy.OnExit)
                && Object.Equals(NativePaths.ReadJson(anchor)["cleanupMode"], NativeCleanupPolicy.OnExit), "Default on_exit mode was not recorded in both ownership proofs.");
            foreach (string area in new[] { "workspace", "materials" }) {
                string parent = Path.Combine(session, area); NativePaths.PrivateDirectory(parent, true);
                string student = Path.Combine(parent, "20211001"); NativePaths.PrivateDirectory(student, true);
                File.WriteAllText(Path.Combine(student, "fixture.txt"), "synthetic student content");
            }
            NativePaths.WriteJson(Path.Combine(session, ".autograde-auth-used"), new { schema = 1, sessionId = store.SessionId(session), authenticated = true, studentKey = "20211001" });
            store.FinishSession(session);
            Assert(!Directory.Exists(session) && !File.Exists(anchor) && File.ReadAllText(exported) == "synthetic export", "Default exit retained student folders or touched an export.");

            session = store.CreateSession();
            string workspace = Path.Combine(session, "workspace"); NativePaths.PrivateDirectory(workspace, true);
            string studentWork = Path.Combine(workspace, "20211002"); NativePaths.PrivateDirectory(studentWork, true);
            string held = Path.Combine(studentWork, "answer.c"); File.WriteAllText(held, "synthetic locked learner code");
            using (var handle = new FileStream(held, FileMode.Open, FileAccess.Read, FileShare.None)) {
                Assert(Blocked(() => store.FinishSession(session)) && File.Exists(held)
                    && File.Exists(Path.Combine(session, ".native-owner.json")) && File.Exists(anchor), "Failed student-folder cleanup lost recovery evidence.");
            }
            MarkStopped(store, session); store.Recover();
            Assert(!Directory.Exists(session) && !File.Exists(anchor) && File.ReadAllText(exported) == "synthetic export", "Startup did not retry interrupted student cleanup safely.");
            Console.WriteLine("PASS: default exit removes student code/materials/auth, startup retries locked-file cleanup and exports remain unchanged");
        }
        private static void CheckRecovery(NativeSessionStore store, string exported)
        {
            string anchor = Path.Combine(store.Sessions, ".current-owner.json");
            string current = store.CreateSession(), oldId = store.SessionId(current);
            Assert(current == Path.Combine(store.Sessions, "current"), "Working directory is not fixed.");
            Assert(Blocked(() => store.CreateSession()), "A new session reused an uncleared working directory.");
            Assert(Blocked(store.Recover) && Directory.Exists(current), "Recovery deleted a live launcher session.");
            store.Cleanup(current);
            string fresh = store.CreateSession(); Assert(fresh == current && store.SessionId(fresh) != oldId, "Fixed path did not receive a fresh session identity.");
            MarkStopped(store, fresh); File.WriteAllText(Path.Combine(fresh, "stale.c"), "synthetic interrupted session");
            string unresolved = Path.Combine(fresh, ".native-launch-pending.json"); NativePaths.WriteJson(unresolved, new { schema = 1 });
            Assert(Blocked(store.Recover) && File.Exists(anchor), "Unconfirmed process containment did not block recovery.");
            File.Delete(unresolved); // Synthetic fixture never launched a child.
            store.Recover(); Assert(!Directory.Exists(fresh) && !File.Exists(anchor) && File.Exists(exported), "Stale recovery retained a session or removed exports.");

            current = store.CreateSession(); MarkStopped(store, current);
            File.Delete(Path.Combine(current, ".native-owner.json"));
            store.Recover(); Assert(!Directory.Exists(current) && !File.Exists(anchor), "Empty owned directory after final-marker removal could not recover.");
            current = store.CreateSession(); MarkStopped(store, current);
            File.Delete(Path.Combine(current, ".native-owner.json")); Directory.Delete(current);
            store.Recover(); Assert(!File.Exists(anchor), "Parent proof was not recovered after directory removal.");

            current = store.CreateSession(); MarkStopped(store, current);
            string savedOwner = File.ReadAllText(Path.Combine(current, ".native-owner.json"));
            File.Delete(Path.Combine(current, ".native-owner.json")); File.WriteAllText(Path.Combine(current, "unmarked.c"), "keep");
            Assert(Blocked(store.Recover) && File.Exists(Path.Combine(current, "unmarked.c")), "A nonempty directory without its child marker was deleted.");
            File.WriteAllText(Path.Combine(current, ".native-owner.json"), savedOwner); store.Recover();

            NativePaths.PrivateDirectory(store.Current, true); File.WriteAllText(Path.Combine(store.Current, "unknown.c"), "keep");
            Assert(Blocked(store.Recover) && File.Exists(Path.Combine(store.Current, "unknown.c")), "An unowned fixed path was adopted or deleted.");
            File.Delete(Path.Combine(store.Current, "unknown.c")); Directory.Delete(store.Current);

            current = store.CreateSession(); MarkStopped(store, current);
            string original = Path.Combine(store.Base, "moved-owned-directory"); Directory.Move(current, original);
            NativePaths.PrivateDirectory(current, true); File.WriteAllText(Path.Combine(current, "replacement.c"), "keep");
            Assert(Blocked(store.Recover) && File.Exists(Path.Combine(current, "replacement.c")), "A replacement directory with another NTFS identity was deleted.");
            File.Delete(Path.Combine(current, "replacement.c")); Directory.Delete(current); Directory.Move(original, current); store.Recover();

            current = store.CreateSession(); MarkStopped(store, current);
            string junction = Path.Combine(current, "export-junction");
            string command = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), @"System32\cmd.exe");
            using (var link = Process.Start(new ProcessStartInfo(command, "/d /c mklink /J " + NativePaths.Quote(junction) + " " + NativePaths.Quote(store.Exports)) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true })) {
                Assert(link.WaitForExit(10000) && link.ExitCode == 0, "Could not create the synthetic NTFS junction fixture.");
            }
            Assert(Blocked(store.Recover) && File.Exists(exported), "Recovery followed a junction outside the session.");
            Directory.Delete(junction, false); store.Recover();

            string legacyId = Guid.NewGuid().ToString("N").Substring(0, 24), legacy = Path.Combine(store.Sessions, "e-" + legacyId);
            NativePaths.PrivateDirectory(legacy, true);
            NativePaths.WriteJson(Path.Combine(legacy, ".native-owner.json"), new { schema = 1, sid = NativePaths.Sid, sessionId = legacyId, root = legacy, launcherPid = Int32.MaxValue, launcherStarted = "0", jobName = NativeSessionStore.JobName(legacyId) });
            File.WriteAllText(Path.Combine(legacy, "old-format.c"), "synthetic migration");
            store.Recover(); Assert(!Directory.Exists(legacy) && File.Exists(exported), "Legacy session migration failed or removed exports.");
            Console.WriteLine("PASS: fixed path, fresh identity, live-process protection, interrupted cleanup, replacement/junction protection and legacy migration");
        }
        internal static void CheckSessionEnvironment(string temporary)
        {
            string missing = Path.Combine(temporary, "no-vswhere.exe");
            var isolated = NativeToolchain.EnvironmentFor(temporary, missing, delegate { throw new Exception("Unexpected toolchain lookup."); });
            var tools = Path.Combine(temporary, "synthetic-vc");
            var sdk = Path.Combine(temporary, "synthetic-sdk");
            foreach (var file in new[] { Path.Combine(tools, @"bin\Hostx64\x64\cl.exe"),
                Path.Combine(sdk, "Include", "10", @"um\Windows.h"), Path.Combine(sdk, "Lib", "10", @"um\x64\kernel32.lib") }) {
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                File.WriteAllText(file, "");
            }
            string output = "Path=compiler-path\r\nVCToolsInstallDir=" + tools + "\r\nWindowsSdkDir=" + sdk +
                "\r\nWindowsSDKVersion=10\\\r\nInclude=vc=headers\r\nLIB=vc-libs\r\nLIBPATH=vc-metadata\r\nUCRTVersion=10\r\n" +
                "Temp=old\r\nTMP=old\r\nSystemRoot=old\r\nHome=old\r\nUserProfile=old\r\nAppData=old\r\nLOCALAPPDATA=old\r\n" +
                "GitHub_Token=old\r\nGIT_CONFIG_GLOBAL=old\r\nSSH_AUTH_SOCK=old\r\nPythonStartup=old\r\nBASH_ENV=old\r\n" +
                "NODE_OPTIONS=old\r\nAUTOGRADE_SESSION_ID=old\r\nVSCODE_PORTABLE=old\r\nCustom_Key=old\r\n" +
                "HistFile=old\r\nPython_History=old\r\nPYTHONHISTFILE=old\r\nLESSHISTFILE=old";
            var compiled = NativeToolchain.CompilerEnvironment(isolated, output);
            Assert(compiled != null && compiled["PATH"] == "compiler-path" && compiled["INCLUDE"] == "vc=headers"
                && compiled["LIB"] == "vc-libs" && compiled["LIBPATH"] == "vc-metadata" && compiled["UCRTVersion"] == "10",
                "Required MSVC, SDK or runtime settings were dropped.");
            Assert(!compiled.ContainsValue("old") && !isolated.ContainsValue("old") && !isolated.ContainsKey("VCToolsInstallDir"),
                "Toolchain output changed the managed profile or exposed an unapproved variable.");
            foreach (var env in new[] { isolated, compiled }) {
                foreach (var key in new[] { "HISTFILE", "PYTHON_HISTORY", "PYTHONHISTFILE", "LESSHISTFILE" })
                    Assert(env.ContainsKey(key) && Path.GetDirectoryName(env[key]) == temporary, "Tool history escaped the temporary session.");
                Assert(env["TEMP"] == temporary && env["TMP"] == temporary, "Toolchain redirected temporary files.");
            }
            Console.WriteLine("PASS: private shell history and compiler environment selection");
        }
        internal static void CheckToolchainDiscovery(string temporary)
        {
            string locator = Path.Combine(temporary, "vswhere.exe"), install = Path.Combine(temporary, "Visual Studio");
            string location = "", setupOutput = null;
            Func<string, string, IDictionary<string, string>, string> capture = (program, arguments, env) => program == locator ? location : setupOutput;
            Func<Dictionary<string, string>> discover = () => NativeToolchain.EnvironmentFor(temporary, locator, capture);
            var clean = NativeToolchain.EnvironmentFor(temporary, locator, delegate { throw new Exception("Tried to run missing vswhere."); });
            Assert(clean[NativeToolchain.ModeVariable] == "remote" && clean["TEMP"] == temporary && clean["TMP"] == temporary && !clean.ContainsKey("VCToolsInstallDir"), "Missing compiler changed the private remote environment.");
            File.WriteAllText(locator, "");
            Assert(discover()[NativeToolchain.ModeVariable] == "remote", "No matching Visual Studio installation blocked remote practice.");
            location = "invalid&path";
            Assert(Blocked(() => discover()), "Unsafe Visual Studio location was accepted.");
            location = install;
            Assert(discover()[NativeToolchain.ModeVariable] == "remote", "Missing setup script blocked remote practice.");
            string setup = Path.Combine(install, @"VC\Auxiliary\Build\vcvarsall.bat");
            Directory.CreateDirectory(Path.GetDirectoryName(setup));
            File.WriteAllText(setup, "");
            Assert(discover()[NativeToolchain.ModeVariable] == "remote", "Failed setup blocked remote practice.");
            string tools = Path.Combine(temporary, "tools"), sdk = Path.Combine(temporary, "sdk");
            setupOutput = "PATH=fixture-compiler-path\r\nVCToolsInstallDir=" + tools + "\r\nWindowsSdkDir=" + sdk +
                "\r\nWindowsSDKVersion=10\\\r\n" + NativeToolchain.ModeVariable + "=fixture";
            string compiler = Path.Combine(tools, @"bin\Hostx64\x64\cl.exe"), header = Path.Combine(sdk, "Include", "10", @"um\Windows.h"),
                library = Path.Combine(sdk, "Lib", "10", @"um\x64\kernel32.lib");
            foreach (string file in new[] { compiler, header, library }) {
                var partial = discover();
                Assert(partial[NativeToolchain.ModeVariable] == "remote" && partial["PATH"] == clean["PATH"] && !partial.ContainsKey("WindowsSdkDir"), "Partial toolchain changed the base environment.");
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                File.WriteAllText(file, "");
            }
            var complete = discover();
            Assert(complete[NativeToolchain.ModeVariable] == "msvc" && complete["PATH"].StartsWith("fixture-compiler-path", StringComparison.Ordinal)
                && complete["VCToolsInstallDir"] == tools && complete["WindowsSdkDir"] == sdk, "Complete MSVC environment was lost.");
            Console.WriteLine("PASS: absent, incomplete and available local toolchain selection and safe remote environment");
        }
        private static void CheckInstalledCompiler(string temporary, bool required)
        {
            var compilerEnvironment = NativeToolchain.EnvironmentFor(temporary);
            if (compilerEnvironment[NativeToolchain.ModeVariable] == "remote") {
                Assert(!required, "Local C/C++ acceptance requires MSVC x64 and the Windows SDK.");
                Console.WriteLine("SKIP: MSVC C17/C++17 compile and link (no usable local toolchain; remote practice seat)");
                return;
            }
            string compiler = Path.Combine(compilerEnvironment["VCToolsInstallDir"], @"bin\Hostx64\x64\cl.exe");
            using (var compileJob = new NativeJob(@"Local\AutogradeCompilerCheck-" + Guid.NewGuid().ToString("N"))) {
                try {
                    foreach (string language in new[] { "c", "cpp" }) {
                        string source = Path.Combine(temporary, "hello." + language), binary = Path.Combine(temporary, "hello-" + language + ".exe");
                        File.WriteAllText(source, language == "c" ? "#include <windows.h>\nint main(void){return GetCurrentProcessId()==0;}\n" : "#include <optional>\n#include <windows.h>\nint main(){std::optional<int> x=0;return *x+(GetCurrentProcessId()==0);}\n");
                        Assert(compileJob.Run(compiler, new[] { "/nologo", language == "c" ? "/TC" : "/TP", language == "c" ? "/std:c17" : "/std:c++17", "/EHsc", source, "/Fe:" + binary }, temporary, compilerEnvironment) == 0, "MSVC compile failed.");
                        Assert(compileJob.Run(binary, new string[0], temporary, compilerEnvironment) == 0, "Compiled native program failed.");
                    }
                } finally { compileJob.StopAndDrain(); }
            }
            Console.WriteLine("PASS: actual MSVC C17/C++17 compile, Windows SDK linking and native program execution");
        }
        private static void CheckRuntimeStart(NativeSessionStore store, IDictionary<string, string> env, string exported)
        {
            string session = store.CreateSession();
            string pending = Path.Combine(session, ".native-launch-pending.json");
            string broken = Path.Combine(session, "broken-runtime.exe");
            File.WriteAllText(broken, "Not a Windows executable.");
            bool started = false;
            using (var job = new NativeJob(NativeSessionStore.JobName(store.SessionId(session)))) {
                try {
                    NativePaths.WriteJson(pending, new { schema = 1, phase = "previous" });
                    Assert(Blocked(() => job.Run(broken, new string[0], session, env, pending, () => started = true))
                        && !started && Object.Equals(NativePaths.ReadJson(pending)["phase"], "previous"),
                        "Starting a child replaced or cleared a pre-existing containment marker.");
                    File.Delete(pending);
                    System.ComponentModel.Win32Exception cause = null;
                    try { job.Run(broken, new string[0], session, env, pending, () => started = true); }
                    catch (InvalidOperationException failure) {
                        if (failure.Message != "Cannot start the bundled runtime.") throw;
                        cause = failure.InnerException as System.ComponentModel.Win32Exception;
                    }
                    Assert(cause != null && cause.NativeErrorCode != 0 && !started, "Failed CreateProcess lost its Windows error or advertised a running session.");
                    Assert(!NativePaths.Exists(pending), "Failed CreateProcess blocked subsequent session recovery.");
                } finally { job.StopAndDrain(); }
            }
            store.FinishSession(session);
            session = store.CreateSession();
            Assert(!NativePaths.Exists(broken) && File.ReadAllText(exported) == "synthetic export", "Retry retained a failed session or removed exports.");
            using (var job = new NativeJob(NativeSessionStore.JobName(store.SessionId(session)))) {
                try {
                    int result = job.Run(Assembly.GetExecutingAssembly().Location, new[] { "--failed-runtime" }, session, env, pending,
                        () => started = !NativePaths.Exists(pending));
                    Assert(started && result == 23, "The running indication preceded containment or a runtime failure was hidden.");
                } finally { job.StopAndDrain(); }
            }
            store.FinishSession(session);
            Console.WriteLine("PASS: failed CreateProcess preserves Win32 errors, permits retry and retains genuine runtime failures");
        }
        private static int Main(string[] args)
        {
            if (args.Length == 1 && args[0] == "--failed-runtime") return 23;
            if (args.Length == 2 && args[0] == "--grandchild") { File.WriteAllText(args[1] + ".tmp", Process.GetCurrentProcess().Id.ToString()); File.Move(args[1] + ".tmp", args[1]); Thread.Sleep(Timeout.Infinite); return 0; }
            if (args.Length == 2 && args[0] == "--child") { Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location, "--grandchild " + NativePaths.Quote(args[1])) { UseShellExecute = false, CreateNoWindow = true }); Thread.Sleep(Timeout.Infinite); return 0; }
            bool requireMsvc = args.Length == 1 && args[0] == "--require-msvc";
            if (args.Length != 0 && !requireMsvc) return 2;
            string root = Path.Combine(Path.GetTempPath(), "autograde-native-check-" + Guid.NewGuid().ToString("N"));
            try {
                CheckBlockedHelper();
                using (var store = new NativeSessionStore(root)) {
                    string logDirectory = Path.Combine(root, "diagnostics");
                    for (int i = 0; i < 12; i++) {
                        string diagnostic = NativeDiagnosticLog.Write(logDirectory, new NativeStageException("session-recovery", new IOException("synthetic-student-secret")));
                        string text = File.ReadAllText(diagnostic);
                        Assert(!text.Contains("synthetic-student-secret") && !text.Contains(root), "Diagnostic log exposed student data or paths.");
                        Assert(text.Contains("session-recovery") && text.Contains("IOException"), "Diagnostic log lost the failure stage or type.");
                    }
                    Assert(Directory.GetFiles(logDirectory, "launch-*.log").Length == 10, "Diagnostic log retention is not bounded.");
                    Console.WriteLine("PASS: private diagnostic logs, bounded retention and no student data");
                    string exported = Path.Combine(store.Exports, "kept.txt"); File.WriteAllText(exported, "synthetic export");
                    bool blocked = false; try { using (var second = new NativeSessionStore(root)) { } } catch (IOException) { blocked = true; }
                    Assert(blocked, "A second launcher acquired the active lease.");
                    string session = store.CreateSession(); File.WriteAllText(Path.Combine(session, "answer.c"), "synthetic student file");
                    string held = Path.Combine(session, "held.txt"); File.WriteAllText(held, "locked");
                    using (var handle = new FileStream(held, FileMode.Open, FileAccess.Read, FileShare.None)) {
                        blocked = false; try { store.Cleanup(session); } catch (IOException) { blocked = true; }
                        Assert(blocked && File.Exists(Path.Combine(session, ".native-owner.json")) && File.Exists(Path.Combine(store.Sessions, ".current-owner.json")), "Failed cleanup lost its recovery markers.");
                    }
                    store.Cleanup(session); Assert(!Directory.Exists(session) && File.ReadAllText(exported) == "synthetic export", "Cleanup touched export or retained session.");
                    Console.WriteLine("PASS: ACL, exclusive lease, locked-file recovery marker and export preservation");
                    CheckRetention(store, exported);
                    CheckIdleRetention(store, exported);
                    CheckStudentFolderExit(store, exported);
                    CheckRecovery(store, exported);
                    string marker = Path.Combine(root, "grandchild-pid.txt");
                    var env = new Dictionary<string, string>(); foreach (System.Collections.DictionaryEntry pair in Environment.GetEnvironmentVariables()) env[(string)pair.Key] = (string)pair.Value;
                    CheckRuntimeStart(store, env, exported);
                    using (var job = new NativeJob(@"Local\AutogradeNativeCheck-" + Guid.NewGuid().ToString("N"))) {
                        var running = Task.Run(() => job.Run(Assembly.GetExecutingAssembly().Location, new[] { "--child", marker }, root, env));
                        for (int i = 0; !File.Exists(marker) && i < 200; i++) Thread.Sleep(50);
                        Assert(File.Exists(marker), "The supervised grandchild did not start."); int pid = Int32.Parse(File.ReadAllText(marker));
                        job.StopAndDrain(userRequested: true); Assert(running.Wait(10000) && running.Result == 0, "Operator stop did not complete normally.");
                        bool alive = false; try { using (var process = Process.GetProcessById(pid)) alive = !process.HasExited; } catch (ArgumentException) { }
                        Assert(!alive, "A grandchild escaped the Windows job.");
                    }
                    File.Delete(marker); Console.WriteLine("PASS: suspended start, Windows job process-tree termination and drained cleanup");
                    string temporary = Path.Combine(root, "tmp"); NativePaths.PrivateDirectory(temporary, true);
                    CheckSessionEnvironment(temporary);
                    CheckToolchainDiscovery(temporary);
                    CheckInstalledCompiler(temporary, requireMsvc);
                }
                Directory.Delete(root, true); return 0;
            } catch (Exception error) { Console.Error.WriteLine(error); return 1; }
        }
    }
}
