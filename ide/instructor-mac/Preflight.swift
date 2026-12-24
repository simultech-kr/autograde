import Foundation
#if canImport(AppKit)
import AppKit
#endif

struct PreflightItem {
    let key: String
    let label: String
    let ok: Bool
    let detail: String
    let action: String
    var suggestBrowser = false
}

/// Classroom.py creates its private child, but expects the standard cache path
/// to exist. Only the explicit start command may create missing parents.
enum ClassCache {
    static func accessible(home: URL, create: Bool = false) -> Bool {
        guard home.isFileURL, (home.host ?? "").isEmpty, home.path != "/" else { return false }
        let flags = O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC
        // Foundation canonicalizes /private/tmp to /tmp on some systems. Verify
        // each component in the kernel without traversing symlinks instead.
        var fd = open(home.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW_ANY | O_CLOEXEC)
        guard fd >= 0 else { return false }
        defer { close(fd) }
        func owned(_ descriptor: Int32) -> Bool {
            var info = stat()
            return fstat(descriptor, &info) == 0 && info.st_uid == getuid() && info.st_mode & 0o022 == 0
        }
        guard owned(fd) else { return false }
        for name in ["Library", "Caches"] {
            var child = openat(fd, name, flags)
            if child < 0 && errno == ENOENT {
                if !create { return faccessat(fd, ".", W_OK | X_OK, 0) == 0 }
                guard mkdirat(fd, name, 0o700) == 0 || errno == EEXIST else { return false }
                child = openat(fd, name, flags)
            }
            guard child >= 0 else { return false }
            close(fd)
            fd = child
            guard owned(fd) else { return false }
        }
        return faccessat(fd, ".", W_OK | X_OK, 0) == 0
    }
}

/// Read-only checks for the bundled class. Run on a background queue.
struct Preflight {
    private static let home = FileManager.default.homeDirectoryForCurrentUser.path
    static let launchPath = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin:" +
        "/Library/Frameworks/Python.framework/Versions/3.12/bin:\(home)/.docker/bin"
    private static let gibibyte: Int64 = 1 << 30
    private static let sockets = [
        "unix://\(home)/.docker/run/docker.sock", "unix:///var/run/docker.sock",
        "unix:///private/var/run/docker.sock"
    ]

    enum Space {
        case inaccessible
        case available(bytes: Int64, installed: Bool)
    }

    // Separate evaluation from the local probes so failures can be exercised without
    // changing the teacher's computer, Docker settings or installed applications.
    struct Probes {
        var nativeMac: Bool
        var chrome: Bool
        var command: (String, [String]) -> String?
        var socket: (String) -> Bool
        var space: (URL) -> Space
        var system = ProcessInfo.processInfo.operatingSystemVersion
        var scratchBytes: () -> Int64? = Preflight.temporarySpace
    }

    static var chromeApplication: URL? {
        #if canImport(AppKit)
        return NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.google.Chrome")
        #else
        return nil
        #endif
    }

    static func check(installRoot: URL, browser: Bool = false) -> [PreflightItem] {
        #if os(macOS) && arch(arm64)
        let native = true
        #else
        let native = false
        #endif
        return check(installRoot: installRoot, browser: browser, using: Probes(
            nativeMac: native, chrome: chromeApplication != nil, command: { run($0, $1) },
            socket: { endpoint in
                let path = String(endpoint.dropFirst("unix://".count))
                let actual = URL(fileURLWithPath: path).resolvingSymlinksInPath().path
                let attributes = try? FileManager.default.attributesOfItem(atPath: actual)
                return attributes?[.type] as? FileAttributeType == .typeSocket
            }, space: { storage($0, inspectIDE: !browser) }))
    }

    static func check(installRoot: URL, browser: Bool = false, using probes: Probes) -> [PreflightItem] {
        let python = probes.command("python3.12", ["-ISB", "-c",
            "import os,sys; print(f'{sys.version_info.major}.{sys.version_info.minor}|{os.uname().machine}')"])
        // On an unconfigured Mac invoking the Git shim directly can prompt an installation.
        let developerTools = probes.command("xcode-select", ["-p"])?.hasPrefix("/") == true
        let git = developerTools && probes.command("git", ["--version"])?.hasPrefix("git version ") == true
        // Both modes lock the shared cache. Only the IDE uses its digest-specific subdirectory.
        let root = browser ? installRoot.deletingLastPathComponent() : installRoot
        return [
            mac(probes, browser: browser),
            item("python", "Python 3.12", python == "3.12|arm64", "Apple Silicon용 Python 3.12가 준비됐습니다.",
                 "Python 3.12의 버전 또는 실행 환경을 확인할 수 없습니다.", "Mac용 Python 3.12를 설치하고 arm64로 실행되는지 확인하세요."),
            item("git", "Git", git, "수업 파일의 버전을 기록할 수 있습니다.",
                 "Git을 실행할 수 없습니다.", "Mac의 명령줄 개발 도구와 Git 설치 상태를 확인하세요."),
            item("chrome", "학생 실습 브라우저", probes.chrome, "Google Chrome으로 연습 파일을 엽니다.",
                 "Google Chrome을 찾지 못했습니다.", "학생 실습 파일은 기본 브라우저로 엽니다. 수업을 시작할 수 있습니다."),
            docker(probes), storageItem(probes.space(root), scratch: probes.scratchBytes(), browser: browser)
        ]
    }

    private static func mac(_ probes: Probes, browser: Bool) -> PreflightItem {
        let version = probes.system
        let supported = probes.nativeMac && version.majorVersion >= 13
        // The teacher runs on 13.0. Both the IDE launcher and its bundled Node require 13.5.
        if supported && !browser && version.majorVersion == 13 && version.minorVersion < 5 {
            return PreflightItem(key: "mac", label: "Mac 환경", ok: false,
                detail: "현재 macOS 13.\(version.minorVersion)에서는 학생 IDE를 실행할 수 없습니다.",
                action: "브라우저로 전환하거나 macOS를 13.5 이상으로 업데이트하세요.", suggestBrowser: true)
        }
        let minimum = browser ? "13.0" : "13.5"
        return item("mac", "Mac 환경", supported, "Apple Silicon · macOS \(minimum) 이상",
                    "이 Mac에서 수업을 시작할 수 없습니다.",
                    "macOS \(minimum) 이상의 Apple Silicon Mac에서 Rosetta 없이 실행하세요.")
    }

    private static func item(_ key: String, _ label: String, _ ok: Bool, _ success: String,
                             _ failure: String, _ remedy: String) -> PreflightItem {
        PreflightItem(key: key, label: label, ok: ok, detail: ok ? success : failure, action: ok ? "" : remedy)
    }

    private static func docker(_ probes: Probes) -> PreflightItem {
        let unavailable = "Docker Desktop을 실행하고 이 Mac의 Linux 엔진이 준비되면 다시 점검하세요."
        func result(_ ok: Bool, _ detail: String, _ action: String = "") -> PreflightItem {
            PreflightItem(key: "docker", label: "Docker Desktop", ok: ok, detail: detail, action: action)
        }
        // Inspect local context metadata only. Pin --host for the one engine request,
        // regardless of later changes to the selected context. No pull, login or start.
        guard let host = probes.command("docker", ["context", "inspect", "--format", "{{.Endpoints.docker.Host}}"]) else {
            return result(false, "Docker 실행 도구 또는 연결 설정을 확인할 수 없습니다.", unavailable)
        }
        guard sockets.contains(host) else {
            return result(false, "로컬 Docker Desktop 소켓이 선택되지 않았습니다.",
                          "Docker에서 이 Mac의 desktop-linux 환경을 선택하세요. 원격 엔진에는 접속하지 않습니다.")
        }
        guard probes.socket(host),
              let info = probes.command("docker", ["--host", host, "info", "--format",
                  "{{.OSType}}|{{.OperatingSystem}}|{{json .DriverStatus}}"]) else {
            return result(false, "로컬 채점 엔진이 응답하지 않습니다.", unavailable)
        }
        let values = info.split(separator: "|", maxSplits: 2)
        guard values.count == 3, values[0] == "linux", values[1] == "Docker Desktop" else {
            return result(false, "Docker Desktop의 Linux 엔진을 확인할 수 없습니다.", unavailable)
        }
        guard let rows = try? JSONDecoder().decode([[String]].self, from: Data(values[2].utf8)),
              rows.contains(["driver-type", "io.containerd.snapshotter.v1"]) else {
            return result(false, "오프라인 채점 이미지용 저장소를 확인할 수 없습니다.",
                          "Docker Desktop에서 containerd 이미지 저장소 사용 여부를 확인하세요.")
        }
        return result(true, "로컬 Linux 엔진과 containerd 저장소가 준비됐습니다.")
    }

    private static func temporarySpace() -> Int64? {
        let path = "/private/tmp"
        let files = FileManager.default
        guard files.isWritableFile(atPath: path), files.isExecutableFile(atPath: path),
              let free = try? files.attributesOfFileSystem(forPath: path)[.systemFreeSize] as? NSNumber
        else { return nil }
        return free.int64Value
    }

    private static func storageItem(_ space: Space, scratch: Int64?, browser: Bool) -> PreflightItem {
        let label = browser ? "수업 공간" : "설치 공간"
        guard case let .available(bytes, installed) = space else {
            return PreflightItem(key: "storage", label: label, ok: false,
                detail: "수업 캐시의 쓰기 권한 또는 남은 공간을 확인할 수 없습니다.",
                action: "사용자 캐시 폴더의 접근 권한과 저장 장치 상태를 확인하세요.")
        }
        guard let scratch, scratch >= gibibyte else {
            return PreflightItem(key: "storage", label: label, ok: false,
                detail: "임시 수업 공간을 확보할 수 없습니다.",
                action: "시스템 임시 폴더의 쓰기 권한과 1 GiB 이상의 여유 공간을 확인하세요.")
        }
        // A first install holds both the compressed IDE and its unpacked copy.
        let required: Int64 = browser || installed ? 1 : 3
        return item("storage", label, bytes >= required * gibibyte,
                    "사용자 캐시에 쓸 수 있고 \(required) GiB 이상 남아 있습니다.",
                    "수업에 필요한 공간이 부족합니다.", "\(required) GiB 이상 확보한 뒤 다시 점검하세요.")
    }

    static func storage(_ root: URL, inspectIDE: Bool = true) -> Space {
        guard root.isFileURL, (root.host ?? "").isEmpty else { return .inaccessible }
        let files = FileManager.default
        var directory = root.standardizedFileURL
        // Classroom.py owns cache/<IDE digest>. The enclosing Library/Caches is shared
        // by the user's other applications and need not be a private directory.
        let cachePrefix = home + "/Library/Caches/"
        if directory.path.hasPrefix(cachePrefix),
           !ClassCache.accessible(home: files.homeDirectoryForCurrentUser) { return .inaccessible }
        let folders = inspectIDE ? [directory.deletingLastPathComponent(), directory] : [directory]
        for folder in folders where folder.path.hasPrefix(cachePrefix) {
            guard let attrs = try? files.attributesOfItem(atPath: folder.path) else { continue }
            guard attrs[.type] as? FileAttributeType == .typeDirectory,
                  (attrs[.ownerAccountID] as? NSNumber)?.uint32Value == getuid(),
                  let mode = attrs[.posixPermissions] as? NSNumber, mode.intValue & 0o077 == 0
            else { return .inaccessible }
        }
        while true {
            do {
                let attrs = try files.attributesOfItem(atPath: directory.path)
                guard attrs[.type] as? FileAttributeType == .typeDirectory,
                      files.isWritableFile(atPath: directory.path), files.isExecutableFile(atPath: directory.path),
                      let free = try files.attributesOfFileSystem(forPath: directory.path)[.systemFreeSize] as? NSNumber
                else { return .inaccessible }
                if !inspectIDE { return .available(bytes: free.int64Value, installed: false) }
                let app = root.appendingPathComponent("Autograde IDE.app")
                let existing = try? files.attributesOfItem(atPath: app.path)
                return .available(bytes: free.int64Value, installed: existing?[.type] as? FileAttributeType == .typeDirectory)
            } catch CocoaError.fileReadNoSuchFile {
                let parent = directory.deletingLastPathComponent()
                guard parent.path != directory.path else { return .inaccessible }
                directory = parent
            } catch {
                return .inaccessible
            }
        }
    }

    /// Do not inherit shell setup, credentials, Docker host/context overrides or proxy settings.
    /// Capture only a small response on success. Never include process output in UI strings.
    static func run(_ command: String, _ arguments: [String], timeout: TimeInterval = 4) -> String? {
        let files = FileManager.default
        guard !command.contains("/"),
              let executable = launchPath.split(separator: ":").map({ String($0) + "/" + command })
                .first(where: { files.isExecutableFile(atPath: $0) }) else { return nil }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executable)
        process.currentDirectoryURL = URL(fileURLWithPath: "/", isDirectory: true)
        process.arguments = arguments
        process.environment = ["HOME": home, "PATH": launchPath, "LC_ALL": "C",
                               "DOCKER_CLI_HINTS": "false", "GIT_OPTIONAL_LOCKS": "0"]
        process.standardInput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        let output = Pipe(), done = DispatchSemaphore(value: 0)
        process.standardOutput = output
        process.terminationHandler = { _ in done.signal() }
        do { try process.run() } catch { return nil }
        try? output.fileHandleForWriting.close()
        defer { try? output.fileHandleForReading.close() }
        if done.wait(timeout: .now() + timeout) == .timedOut {
            if process.isRunning { process.terminate() }
            if done.wait(timeout: .now() + 0.25) == .timedOut, process.isRunning {
                _ = kill(process.processIdentifier, SIGKILL)
                _ = done.wait(timeout: .now() + 0.25)
            }
            return nil
        }
        guard process.terminationStatus == 0 else { return nil }
        // A descendant retaining stdout must not hold the background check open.
        let fd = output.fileHandleForReading.fileDescriptor
        guard fcntl(fd, F_SETFL, O_NONBLOCK) == 0 else { return nil }
        var bytes = [UInt8](repeating: 0, count: 4097)
        let count = read(fd, &bytes, bytes.count)
        guard count > 0, count <= 4096 else { return nil }
        return String(bytes: bytes.prefix(count), encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines)
    }
}
