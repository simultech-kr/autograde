import Foundation
import CryptoKit
import Darwin

enum SetupReadiness: Equatable { case existing, ready, missingImage }
enum SetupStep: Int { case files, tools, grader, scoring }

enum SetupIssue: Error {
    case damaged, python, chrome, docker, engine, context, platform, image, store
    case location, capacity, existing, consent, grading, provisioning, launch

    var advice: String {
        switch self {
        case .damaged: return "설치 파일을 확인하지 못했습니다. 담당자에게 원본 ZIP을 다시 받아 압축을 풀어 주세요."
        case .python: return "설치 파일에 포함된 Python을 시작하지 못했습니다. 새로 압축을 풀고 다시 시도하세요. 계속되면 담당자에게 앱 실행 권한을 문의하세요."
        case .chrome: return "응용 프로그램 폴더에 Google Chrome을 설치한 뒤 다시 확인하세요."
        case .docker: return "이 Mac에 Docker Desktop과 Docker 명령을 설치한 뒤 다시 확인하세요."
        case .engine: return "Docker Desktop을 열고 엔진이 실행 중으로 바뀌면 다시 확인하세요."
        case .context: return "이 Mac의 로컬 Docker 연결을 선택하세요. 원격 연결이나 별도 연결 설정을 사용 중이면 담당자에게 문의하세요."
        case .platform: return "Apple Silicon, macOS 15 이상, Linux ARM64용 로컬 Docker가 필요합니다. 일반 사용자로 실행하세요."
        case .image: return "기존 채점 이미지가 이 버전과 맞지 않습니다. 이미지를 변경하지 말고 설치 담당자에게 문의하세요."
        case .store: return "이미지를 등록하려면 Docker의 containerd 이미지 저장소가 필요합니다. 담당자에게 문의하세요."
        case .location: return "사용자 응용 프로그램 폴더에 설치할 수 없습니다. 경로의 공백, 심볼릭 링크와 쓰기 권한을 확인하세요."
        case .capacity: return "설치할 디스크에 2 GiB 이상의 여유 공간을 확보한 뒤 다시 확인하세요."
        case .existing: return "같은 이름의 폴더가 있습니다. 기존 파일은 유지됩니다. 폴더를 열어 앱과 설치 상태를 확인하세요."
        case .consent: return "채점 이미지가 필요합니다. 다시 확인한 뒤 등록 여부를 선택하세요."
        case .grading: return "Docker가 임시 폴더를 읽을 수 있는지, 컨테이너 실행 권한과 디스크 여유가 있는지 확인하세요."
        case .provisioning: return "수업 도구를 준비하지 못했습니다. 앱 실행 권한과 여유 공간을 확인한 뒤 다시 시도하세요."
        case .launch: return "앱을 열 수 없습니다. 설치 폴더에서 앱을 확인하세요. macOS가 실행을 제한하면 담당자에게 문의하세요."
        }
    }
}

// The installer is a separate, signed bundle. The UI never passes a file,
// executable, tag or arbitrary argument selected by the user.
struct SetupEngine {
    static let version = "10.49.2"
    static let build = "1049.2"
    static let installDirectory = "Applications/AutogradeTrial-" + build.replacingOccurrences(of: ".", with: "-")

    let resources: URL
    let home: URL
    var temporaryDirectory = FileManager.default.temporaryDirectory
    var root: URL { home.appendingPathComponent(Self.installDirectory) }
    var app: URL { root.appendingPathComponent("Autograde Python.app") }
    private var payload: URL { resources.appendingPathComponent("Trial.pyz") }

    private func environment() throws -> [String: String] {
        let current = ProcessInfo.processInfo.environment
        guard ["DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"].allSatisfy({ (current[$0] ?? "").isEmpty })
            else { throw SetupIssue.context }
        var env = current.filter { ["HOME", "USER", "LOGNAME", "TMPDIR", "__CF_USER_TEXT_ENCODING"].contains($0.key) }
        env["PATH"] = "/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        env["LANG"] = "en_US.UTF-8"
        return env
    }

    // Only fixed messages cross into AppKit. Merge and continuously drain
    // both streams, including during long Docker operations.
    private func run(_ executable: String, _ arguments: [String], timeout: Double,
                     line: (String) -> Void = { _ in }) throws -> Bool {
        let process = Process()
        let pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: executable)
        process.currentDirectoryURL = URL(fileURLWithPath: "/")
        process.arguments = arguments
        process.environment = try environment()
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = pipe
        process.standardError = pipe
        do { try process.run() } catch { return false }
        // The underlying installer has individual deadlines and rolls back
        // on KeyboardInterrupt. Allow it time to finish before hard termination.
        let watchdog = DispatchWorkItem {
            if process.isRunning {
                process.interrupt()
                DispatchQueue.global().asyncAfter(deadline: .now() + 30) {
                    if process.isRunning { process.terminate() }
                }
            }
        }
        DispatchQueue.global().asyncAfter(deadline: .now() + timeout, execute: watchdog)
        defer { watchdog.cancel() }
        var pending = Data()
        while true {
            let data = pipe.fileHandleForReading.availableData
            if data.isEmpty { break }
            for byte in data {
                if byte == 10 {
                    if pending.count <= 4096, let value = String(data: pending, encoding: .utf8) { line(value) }
                    pending.removeAll(keepingCapacity: true)
                } else if pending.count <= 4096 { pending.append(byte) }
            }
        }
        process.waitUntilExit()
        return process.terminationReason == .exit && process.terminationStatus == 0
    }

    private func verifyPayload(copy: URL) throws {
        let bundle = resources.deletingLastPathComponent().deletingLastPathComponent()
        guard bundle.pathExtension == "app", try run("/usr/bin/codesign", ["--verify", "--strict", bundle.path], timeout: 45)
            else { throw SetupIssue.damaged }
        do {
            let digest = resources.appendingPathComponent("Trial.sha256")
            for path in [digest, payload] {
                let attrs = try path.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
                guard attrs.isRegularFile == true, attrs.isSymbolicLink == false, let size = attrs.fileSize,
                      path == digest ? size == 64 : (1...1073741824).contains(size) else { throw SetupIssue.damaged }
            }
            let expected = try String(contentsOf: digest, encoding: .ascii)
            // Inspect and install from the very same private snapshot, even if
            // the original Finder bundle is moved or replaced during setup.
            try FileManager.default.copyItem(at: payload, to: copy)
            var info = stat()
            guard lstat(copy.path, &info) == 0, info.st_mode & S_IFMT == S_IFREG,
                  info.st_nlink == 1 else { throw SetupIssue.damaged }
            let handle = try FileHandle(forReadingFrom: copy)
            defer { try? handle.close() }
            var hash = SHA256()
            while let data = try handle.read(upToCount: 1 << 20), !data.isEmpty { hash.update(data: data) }
            guard hash.finalize().map({ String(format: "%02x", $0) }).joined() == expected else { throw SetupIssue.damaged }
        } catch { throw SetupIssue.damaged }
    }

    private func interpreter(in scratch: URL, archive: URL) throws -> String {
        // The builder writes only regular files with mode 0600. Reject links,
        // paths outside the bootstrap subtree and aliases before extracting.
        let prefix = ".local/python/"
        let pattern = prefix + "*"
        let tool = "/usr/bin/unzip"
        var names = Set<String>()
        var total = 0
        var valid = true
        let listed = try run(tool, ["-Z", "-l", archive.path, pattern], timeout: 30) { line in
            let fields = line.split(separator: " ", maxSplits: 9)
            guard fields.count == 10, fields[0] == "?rw-------" || fields[0] == "-rw-------",
                  fields[2] == "unx", let size = Int(fields[3]), (0...192 << 20).contains(size),
                  fields[9].hasPrefix(prefix) else { valid = false; return }
            let name = String(fields[9])
            total += size
            guard total <= 256 << 20, names.count < 20000,
                  !name.contains("\\"), !name.contains(":"),
                  !name.split(separator: "/", omittingEmptySubsequences: false).contains(where: {
                      $0.isEmpty || $0 == "." || $0 == ".."
                  }), names.insert(name.lowercased()).inserted else { valid = false; return }
        }
        guard listed && valid, names.contains(prefix + "bin/python3.12") else { throw SetupIssue.damaged }
        guard try run(tool, ["-qq", "-n", archive.path, pattern, "-d", scratch.path], timeout: 90)
            else { throw SetupIssue.python }
        let base = scratch.appendingPathComponent(".local/python")
        let executable = base.appendingPathComponent("bin/python3.12")
        var info = stat()
        guard lstat(executable.path, &info) == 0, info.st_mode & S_IFMT == S_IFREG,
              info.st_nlink == 1, chmod(executable.path, 0o700) == 0,
              try run(executable.path, ["-IBS", "-c", """
              import os, sys, venv, ensurepip
              base = sys.argv[1]
              valid = (sys.version_info[:3] == (3, 12, 16) and sys.implementation.name == 'cpython'
                       and os.uname().machine == 'arm64' and sys.base_prefix == base
                       and os.path.realpath(sys.executable) == base + '/bin/python3.12')
              sys.exit(0 if valid else 1)
              """, base.path], timeout: 15)
        else { throw SetupIssue.python }
        return executable.path
    }

    // Query only a local context. Registration and all container execution
    // stay in the verified installer and require a separate user action.
    private static let preflight = #"""
    import os, pathlib, shutil, subprocess, sys
    def finish(code):
        print('SETUP '+code)
        sys.exit(0)
    base = pathlib.Path(sys.argv[1])
    if (base.resolve() != base or any(c.isspace() or ord(c)<32 or c==':' for c in str(base)) or
        not base.is_dir() or not os.access(base, os.W_OK | os.X_OK)):
        finish('location')
    if shutil.disk_usage(base).free < 2<<30: finish('capacity')
    if not os.access('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', os.X_OK): finish('chrome')
    def read(*command):
        try:
            return subprocess.check_output(command, timeout=12, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True).strip()
        except (OSError, subprocess.SubprocessError, UnicodeError): return None
    docker = shutil.which('docker')
    if not docker: finish('docker')
    endpoint = read(docker,'context','inspect','--format','{{.Endpoints.docker.Host}}')
    if not endpoint or not endpoint.startswith('unix:///'): finish('context')
    def local(*args): return read(docker,'--host',endpoint,*args)
    engine=local('info','--format','{{.OSType}}/{{.Architecture}} {{json .DriverStatus}}')
    if not engine: finish('engine')
    if not engine.startswith(('linux/arm64 ','linux/aarch64 ')): finish('platform')
    tag='autograde-kit-python-312-457e0286fc132c45:offline'
    digest='sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6'
    refs=local('image','inspect',tag,'--format','{{json .RepoDigests}}')
    if refs is None:
        if local('image','ls','--format','{{.ID}}',tag) != '': finish('engine')
        finish('missing' if 'io.containerd.snapshotter.v1' in engine else 'store')
    finish('ready' if digest in refs else 'image')
    """#

    private func withSetup<T>(_ operation: (SetupReadiness, String, URL) throws -> T) throws -> T {
        guard geteuid() != 0, ProcessInfo.processInfo.operatingSystemVersion.majorVersion >= 15
            else { throw SetupIssue.platform }
        let files = FileManager.default
        guard let resolved = realpath(temporaryDirectory.path, nil) else { throw SetupIssue.location }
        defer { free(resolved) }
        let scratch = URL(fileURLWithPath: String(cString: resolved))
            .appendingPathComponent("ag-setup-python-" + UUID().uuidString)
        guard mkdir(scratch.path, 0o700) == 0 else { throw SetupIssue.location }
        defer { try? files.removeItem(at: scratch) }
        let archive = scratch.appendingPathComponent("Trial.pyz")
        try verifyPayload(copy: archive)
        let parent = root.deletingLastPathComponent()
        var info = stat()
        let parentExists = lstat(parent.path, &info) == 0
        if parentExists && (info.st_mode & S_IFMT) != S_IFDIR { throw SetupIssue.location }
        if lstat(root.path, &info) == 0 {
            guard (info.st_mode & S_IFMT) == S_IFDIR else { throw SetupIssue.location }
            return try operation(.existing, "", archive)
        }
        guard errno == ENOENT else { throw SetupIssue.location }
        let python = try interpreter(in: scratch, archive: archive)
        var answer = ""
        guard try run(python, ["-IB", "-c", Self.preflight, (parentExists ? parent : home).path], timeout: 100,
                      line: { if $0.hasPrefix("SETUP ") { answer = String($0.dropFirst(6)) } })
            else { throw SetupIssue.provisioning }
        switch answer {
        case "ready": return try operation(.ready, python, archive)
        case "missing": return try operation(.missingImage, python, archive)
        case "engine": throw SetupIssue.engine
        case "chrome": throw SetupIssue.chrome
        case "docker": throw SetupIssue.docker
        case "context": throw SetupIssue.context
        case "platform": throw SetupIssue.platform
        case "image": throw SetupIssue.image
        case "store": throw SetupIssue.store
        case "location": throw SetupIssue.location
        case "capacity": throw SetupIssue.capacity
        default: throw SetupIssue.provisioning
        }
    }

    func inspect() throws -> SetupReadiness { try withSetup { status, _, _ in status } }

    func install(register: Bool, progress: (SetupStep) -> Void) throws -> URL {
        try withSetup { status, python, archive in
            try provision(status: status, python: python, archive: archive, register: register, progress: progress)
        }
    }

    private func provision(status: SetupReadiness, python: String, archive: URL,
                           register: Bool, progress: (SetupStep) -> Void) throws -> URL {
        guard status != .existing else { throw SetupIssue.existing }
        guard status != .missingImage || register else { throw SetupIssue.consent }
        let parent = root.deletingLastPathComponent()
        if !FileManager.default.fileExists(atPath: parent.path) {
            do { try FileManager.default.createDirectory(at: parent, withIntermediateDirectories: false,
                                                       attributes: [.posixPermissions: 0o700]) }
            catch { throw SetupIssue.location }
        }
        var args = ["-IB", archive.path, "--install", "--output", root.path]
        if register && status == .missingImage { args.append("--install-grader") }
        var score = false, complete = false
        var issue: SetupIssue = .provisioning
        let ok = try run(python, args, timeout: 1500) { value in
            if value.hasPrefix("1/3  ") { progress(.files) }
            if value.hasPrefix("2/3  ") { progress(.tools) }
            if value.hasPrefix("3/3  ") { progress(.grader); issue = .grading }
            if value.hasPrefix("정답과 오답을 각각 5개") { progress(.scoring) }
            if value == "실제 채점 확인 완료 · 정답 100점 · 오답 0점" { score = true }
            if value == "준비 완료 · Finder에서 다음 앱을 여세요." { complete = true }
            if value.hasPrefix("준비 중단 · ") {
                if value.contains("로컬에 등록") { issue = .consent }
                else if value.contains("이미 사용 중") { issue = .existing }
                else if value.contains("2 GiB") { issue = .capacity }
                else if value.contains("Docker Desktop이 실행") { issue = .engine }
                else if value.contains("저장소") { issue = .store }
                else if value.contains("원격 Docker") { issue = .context }
                else if value.contains("기존 이미지") { issue = .image }
                else if value.contains("손상") || value.contains("무결성") { issue = .damaged }
            }
        }
        guard ok, score, complete else { throw issue }
        try verifyInstalledApp()
        return app
    }

    func verifyInstalledApp() throws {
        guard let resolved = realpath(app.path, nil) else { throw SetupIssue.launch }
        defer { free(resolved) }
        guard String(cString: resolved) == app.path,
              let info = NSDictionary(contentsOf: app.appendingPathComponent("Contents/Info.plist")),
              info["CFBundleIdentifier"] as? String == "kr.simultech.autograde.python.trial",
              info["CFBundleExecutable"] as? String == "AutogradeTrial",
              info["CFBundleShortVersionString"] as? String == Self.version,
              info["CFBundleVersion"] as? String == Self.build,
              try run("/usr/bin/codesign", ["--verify", "--strict", app.path], timeout: 45)
            else { throw SetupIssue.launch }
    }
}
