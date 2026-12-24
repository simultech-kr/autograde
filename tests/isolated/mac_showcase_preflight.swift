// swiftc -swift-version 5 -target arm64-apple-macosx13.0 ide/instructor-mac/Preflight.swift \
//   tests/isolated/mac_showcase_preflight.swift -o /path/to/check
// Run without arguments for local fixtures, or with --live to inspect the teacher's Mac.
import Foundation

@main
struct MacShowcasePreflightTests {
    static let root = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Caches/autograde-preflight-\(UUID().uuidString)/new")
    static let host = "unix:///var/run/docker.sock"
    static let engine = #"linux|Docker Desktop|[["driver-type","io.containerd.snapshotter.v1"]]"#
    static let secret = "DO-NOT-DISPLAY"
    static let gib: Int64 = 1 << 30

    static func expect(_ condition: @autoclosure () -> Bool, _ label: String) {
        if !condition() {
            print("FAIL · " + label)
            exit(1)
        }
    }

    static func fixture() -> Preflight.Probes {
        Preflight.Probes(nativeMac: true, chrome: true, command: { command, args in
            switch command {
            case "python3.12":
                expect(args.first == "-ISB", "isolated Python check")
                return "3.12|arm64"
            case "git":
                expect(args == ["--version"], "Git is read-only")
                return "git version 2.49.0"
            case "xcode-select": return "/Developer"
            case "docker":
                if args.first == "context" {
                    expect(args.prefix(2) == ["context", "inspect"], "only context metadata")
                    return host
                }
                expect(Array(args.prefix(3)) == ["--host", host, "info"], "socket pinned for Docker info")
                return engine
            default:
                expect(false, "unexpected command")
                return nil
            }
        }, socket: { $0 == host }, space: { _ in .available(bytes: 3 * gib, installed: false) },
        system: OperatingSystemVersion(majorVersion: 13, minorVersion: 5, patchVersion: 0), scratchBytes: { gib })
    }

    static func check(_ probes: Preflight.Probes, browser: Bool = false, failures: [String] = []) {
        let items = Preflight.check(installRoot: root, browser: browser, using: probes)
        expect(items.map(\.key) == ["mac", "python", "git", "chrome", "docker", "storage"], "stable checklist")
        expect(items.filter { !$0.ok }.map(\.key) == failures, "expected failure categories")
        for item in items {
            expect(!item.label.isEmpty && !item.detail.isEmpty && item.ok == item.action.isEmpty, "usable guidance")
            let message = item.label + item.detail + item.action
            expect(!message.contains(secret) && !message.contains(host) && !message.contains(root.path),
                   "diagnostic output must remain private")
            if item.key == "chrome" && !item.ok {
                expect(item.action.contains("기본 브라우저"), "optional Chrome fallback")
            }
        }
    }

    static func modes() {
        var probes = fixture()
        for minor in 0..<5 {
            probes.system.minorVersion = minor
            probes.system.patchVersion = 9
            check(probes, failures: ["mac"])
            check(probes, browser: true)
            let mac = Preflight.check(installRoot: root, using: probes)[0]
            expect(mac.suggestBrowser && mac.action.contains("13.5") && mac.action.contains("브라우저"),
                   "older Ventura can switch to browser")
        }
        probes.system = OperatingSystemVersion(majorVersion: 14, minorVersion: 0, patchVersion: 0)
        check(probes)
        probes.system.majorVersion = 12
        for browser in [false, true] {
            check(probes, browser: browser, failures: ["mac"])
            expect(!Preflight.check(installRoot: root, browser: browser, using: probes)[0].suggestBrowser,
                   "unsupported host is not offered a browser class")
        }
        probes = fixture()
        probes.nativeMac = false
        check(probes, browser: true, failures: ["mac"])
        probes = fixture()
        probes.space = { path in
            expect(path.path == root.deletingLastPathComponent().path, "browser never probes the IDE directory")
            return .available(bytes: gib, installed: false)
        }
        check(probes, browser: true)
        probes.space = { _ in .inaccessible }
        check(probes, browser: true, failures: ["storage"])
        probes = fixture()
        for bytes: Int64? in [nil, gib - 1] {
            probes.scratchBytes = { bytes }
            check(probes, failures: ["storage"])
            check(probes, browser: true, failures: ["storage"])
        }
        probes = fixture()
        probes.command = { _, _ in nil }
        check(probes, browser: true, failures: ["python", "git", "docker"])
    }

    static func simulated() {
        check(fixture())
        var probes = fixture()
        probes.nativeMac = false
        probes.chrome = false
        probes.space = { _ in .inaccessible }
        probes.command = { command, _ in
            expect(command != "git", "missing developer tools must not invoke the Git installer")
            return nil
        }
        check(probes, failures: ["mac", "python", "git", "chrome", "docker", "storage"])
        let run = fixture().command
        for python in ["3.11|arm64", "3.12|x86_64", secret] {
            probes = fixture()
            probes.command = { name, args in name == "python3.12" ? python : run(name, args) }
            check(probes, failures: ["python"])
        }
        probes = fixture()
        probes.command = { name, args in name == "git" ? secret : run(name, args) }
        check(probes, failures: ["git"])
        for endpoint in ["tcp://\(secret)", "ssh://\(secret)", "unix:///tmp/\(secret)", host + "?token=" + secret] {
            probes = fixture()
            probes.command = { name, args in
                if name != "docker" { return run(name, args) }
                expect(args.first == "context", "unverified endpoint must not receive an engine request")
                return endpoint
            }
            probes.socket = { _ in expect(false, "arbitrary paths must never be probed"); return false }
            check(probes, failures: ["docker"])
        }
        probes = fixture()
        probes.socket = { _ in false }
        probes.command = { name, args in
            expect(args.first != "--host", "missing socket blocks info")
            return run(name, args)
        }
        check(probes, failures: ["docker"])
        for report in ["windows|Docker Desktop|[]", "linux|Other|[]", "linux|Docker Desktop|[]",
                       "linux|Docker Desktop|" + secret, "io.containerd.snapshotter.v1"] {
            probes = fixture()
            probes.command = { name, args in args.first == "--host" ? report : run(name, args) }
            check(probes, failures: ["docker"])
        }
        probes = fixture()
        probes.space = { _ in .available(bytes: 3 * gib - 1, installed: false) }
        check(probes, failures: ["storage"])
        probes.space = { _ in .available(bytes: gib, installed: true) }
        check(probes)
        probes.space = { _ in .available(bytes: gib - 1, installed: true) }
        check(probes, failures: ["storage"])
    }

    static func cacheParents() throws {
        let files = FileManager.default
        let sandbox = URL(fileURLWithPath: "/private/tmp").appendingPathComponent(UUID().uuidString)
        let home = sandbox.appendingPathComponent("home")
        let library = home.appendingPathComponent("Library")
        let cache = library.appendingPathComponent("Caches")
        let outside = sandbox.appendingPathComponent("unrelated")
        try files.createDirectory(at: sandbox, withIntermediateDirectories: false,
                                  attributes: [.posixPermissions: 0o700])
        defer { try? files.removeItem(at: sandbox) }
        expect(!ClassCache.accessible(home: home, create: true), "never create a home")
        for dir in [home, outside] {
            try files.createDirectory(at: dir, withIntermediateDirectories: false,
                                      attributes: [.posixPermissions: 0o700])
        }
        expect(ClassCache.accessible(home: home), "new home can prepare a cache")
        expect(!files.fileExists(atPath: library.path), "inspection stays read-only")
        try files.createSymbolicLink(at: library, withDestinationURL: outside)
        expect(!ClassCache.accessible(home: home, create: true), "reject a redirected Library")
        expect(!files.fileExists(atPath: outside.appendingPathComponent("Caches").path), "no external writes")
        try files.removeItem(at: library)
        expect(ClassCache.accessible(home: home, create: true), "prepare cache on start")
        expect(ClassCache.accessible(home: home, create: true), "reuse cache on later starts")
        let attrs = try files.attributesOfItem(atPath: cache.path)
        expect((attrs[.posixPermissions] as? NSNumber)?.intValue == 0o700, "private new cache")
        try files.setAttributes([.posixPermissions: 0o777], ofItemAtPath: cache.path)
        expect(!ClassCache.accessible(home: home), "reject a writable shared cache")
        try files.removeItem(at: cache)
        expect(ClassCache.accessible(home: home), "missing Caches is recoverable")
        expect(!files.fileExists(atPath: cache.path), "inspection never creates Caches")
        expect(ClassCache.accessible(home: home, create: true), "restore missing Caches")
        try files.removeItem(at: cache)
        try files.createSymbolicLink(at: cache, withDestinationURL: outside)
        expect(!ClassCache.accessible(home: home, create: true), "reject a redirected cache")
        print("PASS · missing cache parents, read-only inspection, reuse and link rejection")
    }

    static func main() throws {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        expect(Preflight.launchPath == "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin:" +
               "/Library/Frameworks/Python.framework/Versions/3.12/bin:\(home)/.docker/bin", "launcher PATH")
        simulated()
        modes()
        try cacheParents()
        expect(!FileManager.default.fileExists(atPath: root.deletingLastPathComponent().path), "new cache path")
        guard case .available(_, false) = Preflight.storage(root) else { expect(false, "missing install directory"); return }
        guard case .inaccessible = Preflight.storage(URL(fileURLWithPath: "/usr/bin/git")) else {
            expect(false, "file cannot serve as a directory"); return
        }
        let start = ProcessInfo.processInfo.systemUptime
        expect(Preflight.run("sleep", ["4"], timeout: 0.1) == nil, "probe timeout")
        expect(ProcessInfo.processInfo.systemUptime - start < 2, "bounded timeout")
        expect(Preflight.run("echo", [String(repeating: "a", count: 4500)]) == nil, "bounded output")
        expect(Preflight.run("false", []) == nil, "nonzero status")
        expect(Preflight.run("missing-preflight-tool", []) == nil, "missing executable")
        print("PASS · IDE and browser requirements, simulated failures, privacy, storage and timeouts")
        if CommandLine.arguments.contains("--live") {
            var failures = [String]()
            for browser in [false, true] {
                let mode = browser ? "브라우저" : "IDE"
                let items = Preflight.check(installRoot: root, browser: browser)
                for item in items {
                    print((item.ok ? "OK" : "CHECK") + " · " + mode + " · " + item.key + " · " + item.detail)
                }
                if items.contains(where: { !$0.ok && $0.key != "chrome" }) {
                    failures.append(mode)
                }
            }
            expect(failures.isEmpty, "live required checks · " + failures.joined(separator: ", "))
        }
        expect(!FileManager.default.fileExists(atPath: root.deletingLastPathComponent().path), "no cache created")
    }
}
