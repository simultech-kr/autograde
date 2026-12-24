import Foundation
import CryptoKit

enum Course: String, CaseIterable, Identifiable {
    case signal, studio, route, votes
    var id: String { rawValue }
    var topic: String {
        switch self {
        case .signal: return "반복문"
        case .studio: return "조건문"
        case .route: return "리스트"
        case .votes: return "딕셔너리"
        }
    }
    var slug: String {
        switch self {
        case .signal: return "02-signal"
        case .studio: return "01-studio"
        case .route: return "03-route"
        case .votes: return "04-votes"
        }
    }
    var title: String {
        switch self {
        case .signal: return "가장 긴 연속 수신 기록"
        case .studio: return "녹음실 예약 판정"
        case .route: return "셔틀 정류장 기록 정리"
        case .votes: return "사진전 관객 투표 집계"
        }
    }
    var goal: String {
        switch self {
        case .signal: return "신호가 끊어지는 순간 현재 길이와 최고 기록을 구분합니다."
        case .studio: return "예약이 가능한 최소 시간과 인원 조건을 판정합니다."
        case .route: return "연달아 기록된 같은 정류장만 한 번으로 셉니다."
        case .votes: return "작품별 점수를 더하고 동점일 때 당선작을 결정합니다."
        }
    }
    var firstScore: Int {
        switch self {
        case .studio: return 80
        case .signal, .route: return 60
        case .votes: return 40
        }
    }
    var filename: String { "Autograde-Python-" + slug + ".zip" }
}

enum AssetError: Error { case damaged }

struct Materials {
    let resources: URL
    static var installRoot: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Caches/info.cbchoi.autograde.class")
            .appendingPathComponent(Reviewed.code)
    }

    // Export from an allowlisted course to a new file. Never copy the server or teacher archive.
    func student(_ course: Course) throws -> Data {
        let name = "Semester/student/" + course.filename
        let file = try verified(name)
        let data = try Data(contentsOf: file)
        guard digest(data) == Reviewed.hashes[name] else { throw AssetError.damaged }
        return data
    }

    func catalog() throws -> URL {
        let entries = Reviewed.hashes.keys.filter { $0.hasPrefix("Semester/") }
        guard entries.count == 21 else { throw AssetError.damaged }
        for item in entries where item.hasSuffix(".zip") { _ = try verified(item) }
        return try verified("Semester/instructor/START.html")
    }

    func verified(_ name: String) throws -> URL {
        guard let expected = Reviewed.hashes[name] else { throw AssetError.damaged }
        let url = resources.appendingPathComponent(name)
        guard url.resolvingSymlinksInPath().path == resources.resolvingSymlinksInPath()
            .appendingPathComponent(name).path else { throw AssetError.damaged }
        let attrs = try url.resourceValues(forKeys: [.isSymbolicLinkKey, .isRegularFileKey, .fileSizeKey])
        guard attrs.isSymbolicLink != true, attrs.isRegularFile == true, let size = attrs.fileSize,
              size > 0, size < 24 << 20,
              digest(try Data(contentsOf: url)) == expected else { throw AssetError.damaged }
        return url
    }

    func practice(_ course: Course) throws -> URL {
        _ = try verified("Lab.html")
        return try verified(course.slug + ".html")
    }

    private func digest(_ bytes: Data) -> String {
        SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
    }
}

struct SessionMessage: Codable {
    let event: String
    var url: String?
    var kind: String?
    var count: Int?

    var portal: URL? {
        guard event == "ready", let value = url,
              value.range(of: #"\Ahttp://127\.0\.0\.1:[1-9][0-9]{3,4}/#[A-Za-z0-9_-]{43}\z"#,
                          options: .regularExpression) != nil,
              let result = URL(string: value), let port = result.port, (1024...65535).contains(port) else { return nil }
        return result
    }
}

// Only a task created here can send progress or receive a stop request. Losing the
// parent closes stdin, so the classroom shuts itself down and releases the seat.
final class ClassProcess {
    let process = Process()
    private let commands = Pipe()
    private let events = Pipe()
    private let queue = DispatchQueue(label: "info.cbchoi.autograde.class.pipe")
    private let onMessage: (SessionMessage) -> Void
    private let onExit: (Bool) -> Void

    init(onMessage: @escaping (SessionMessage) -> Void, onExit: @escaping (Bool) -> Void) {
        self.onMessage = onMessage
        self.onExit = onExit
    }

    static func arguments(_ course: Course, bridge: URL, library: Bool, browser: Bool = false) -> [String] {
        var args = ["python3.12", "-IBS", bridge.path, course.rawValue]
        if library { args.append("--library") }
        if browser { args.append("--browser") }
        return args
    }

    static func verifiedBridge(_ assets: Materials, library: Bool) throws -> URL {
        let bridge = try assets.verified("Classroom.py")
        if library || Reviewed.hashes["Library.py"] != nil { _ = try assets.verified("Library.py") }
        return bridge
    }

    func start(_ course: Course, assets: Materials, library: Bool = false, browser: Bool = false) throws {
        let bridge = try Self.verifiedBridge(assets, library: library)
        let home = FileManager.default.homeDirectoryForCurrentUser
        guard ClassCache.accessible(home: home, create: true) else {
            onMessage(SessionMessage(event: "failure", kind: "cache"))
            onExit(false)
            return
        }
        var env: [String: String] = [:]
        env["HOME"] = home.path
        for key in ["USER", "LOGNAME", "LANG"] { env[key] = ProcessInfo.processInfo.environment[key] }
        env["PATH"] = Preflight.launchPath
        env["TMPDIR"] = "/private/tmp"
        env["LC_ALL"] = "en_US.UTF-8"
        process.environment = env
        process.currentDirectoryURL = assets.resources
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = Self.arguments(course, bridge: bridge, library: library, browser: browser)
        process.standardInput = commands
        process.standardOutput = events
        process.standardError = FileHandle.nullDevice
        try process.run()
        queue.async { [self] in
            let input = events.fileHandleForReading
            var pending = Data()
            var complete = false
            read: while true {
                let bytes = input.availableData
                if bytes.isEmpty { break }
                pending.append(bytes)
                while let newline = pending.firstIndex(of: 10) {
                    let part = pending[..<newline]
                    if part.count > 8192 { try? commands.fileHandleForWriting.close(); break read }
                    if let item = try? JSONDecoder().decode(SessionMessage.self, from: part) {
                        if item.event == "finished" { complete = true }
                        DispatchQueue.main.async { [self] in onMessage(item) }
                    }
                    pending.removeSubrange(...newline)
                }
                if pending.count > 8192 { try? commands.fileHandleForWriting.close(); break }
            }
            process.waitUntilExit()
            let ok = complete && process.terminationStatus == 0
            DispatchQueue.main.async { [self] in onExit(ok) }
        }
    }

    func end() {
        guard process.isRunning else { return }
        do { try commands.fileHandleForWriting.write(contentsOf: Data("finish\n".utf8)) }
        catch { try? commands.fileHandleForWriting.close() }
    }
}
