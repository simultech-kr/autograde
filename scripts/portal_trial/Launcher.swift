import AppKit
import CryptoKit
import Darwin
import Security

// The portable installer keeps the offline notice page beside the app.
// Only a digest sealed in this bundle can authorize opening that fixed file.
private enum TrialNotices {
    private static func read(_ file: URL, limit: Int) -> Data? {
        guard file.isFileURL, (file.host ?? "").isEmpty, !file.pathComponents.contains("..")
        else { return nil }
        let fd = open(file.path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW_ANY | O_NONBLOCK)
        guard fd >= 0 else { return nil }
        defer { close(fd) }
        var info = stat()
        guard fstat(fd, &info) == 0, info.st_mode & S_IFMT == S_IFREG, info.st_nlink == 1,
              info.st_size > 0, info.st_size <= limit else { return nil }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
        guard let bytes = try? handle.read(upToCount: Int(info.st_size) + 1),
              bytes.count == info.st_size else { return nil }
        return bytes
    }

    static func portable(_ app: URL) -> Bool {
        guard let data = read(app.appendingPathComponent("Contents/Resources/settings.json"), limit: 4096),
              let settings = try? JSONDecoder().decode([String: String].self, from: data)
        else { return false }
        return settings["layout"] == "portable-v1"
    }

    static func verifiedPage(_ app: URL) -> URL? {
        let page = app.deletingLastPathComponent().appendingPathComponent("notices/START.html")
        let pin = app.appendingPathComponent("Contents/Resources/Notices.sha256")
        var signature: SecStaticCode?
        guard portable(app),
              SecStaticCodeCreateWithPath(app as CFURL, [], &signature) == errSecSuccess,
              let signature,
              SecStaticCodeCheckValidity(signature, SecCSFlags(rawValue: kSecCSStrictValidate), nil) == errSecSuccess,
              let expected = read(pin, limit: 64), expected.count == 64,
              let data = read(page, limit: 64 << 20) else { return nil }
        let actual = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        return Data(actual.utf8) == expected ? page : nil
    }
}

// Finder owns a single, disposable classroom. The guide and all credentials
// belong to the Python child. No session state or portal URLs pass through AppKit.
@MainActor
private final class Launcher: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private enum Stage { case preparing, ready, paused, resumeRequested, reopening, stopping, failed, practiced }
    private var stage = Stage.preparing
    private var child: Process?
    private var receivedStartup = false
    private var practice = false
    private var requestedExit = false
    private var reviewRequest: UUID?
    private var exitAlert: NSAlert?
    private var pauseDeadline: TimeInterval?
    private var countdown: Timer?
    private var issue = ""
    private var input: FileHandle?
    private let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 536, height: 228),
        styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    private let title = NSTextField(labelWithString: "Python 수업 준비 중")
    private let detail = NSTextField(wrappingLabelWithString: "Chrome에서 교수자와 모의 학생을 준비합니다.")
    private let progress = NSProgressIndicator()
    private let guide = NSButton(title: "안내 창 보기", target: nil, action: nil)
    private let resume = NSButton(title: "같은 수업 다시 열기", target: nil, action: nil)
    private let retry = NSButton(title: "다시 시도", target: nil, action: nil)
    private let docker = NSButton(title: "Docker 열기", target: nil, action: nil)
    private let offline = NSButton(title: "오프라인 실습", target: nil, action: nil)
    private let hint = NSTextField(wrappingLabelWithString: "")
    private let quit = NSButton(title: "시연 종료", target: nil, action: nil)
    private let appTitle = "Autograde 수업 시연"

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSWindow.allowsAutomaticWindowTabbing = false
        let bar = NSMenu()
        let appMenu = NSMenu(title: appTitle)
        bar.addItem(withTitle: appTitle, action: nil, keyEquivalent: "").submenu = appMenu
        appMenu.addItem(withTitle: "안내 창 보기", action: #selector(showGuide), keyEquivalent: "g").target = self
        if TrialNotices.portable(Bundle.main.bundleURL) {
            appMenu.addItem(withTitle: "오픈소스 고지 보기…", action: #selector(showNotices), keyEquivalent: "").target = self
        }
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "시연 종료", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        NSApp.mainMenu = bar

        window.title = appTitle
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        window.delegate = self
        title.font = .systemFont(ofSize: 21, weight: .semibold)
        detail.font = .systemFont(ofSize: 14)
        detail.textColor = .secondaryLabelColor
        detail.isSelectable = true
        progress.style = .bar
        progress.isIndeterminate = true
        progress.startAnimation(nil)
        guide.target = self
        guide.action = #selector(showGuide)
        guide.isHidden = true
        quit.target = self
        quit.action = #selector(confirmExit)
        for (button, handler) in [(retry, #selector(retryClass)), (docker, #selector(openDocker)),
                                  (offline, #selector(openPractice)), (resume, #selector(reopenClass))] {
            button.target = self
            button.action = handler
            button.isHidden = true
        }
        hint.font = .systemFont(ofSize: 13)
        hint.textColor = .secondaryLabelColor
        let actions = NSStackView(views: [guide, quit, offline, docker, retry, resume])
        actions.spacing = 12
        guard let content = window.contentView else { NSApp.terminate(nil); return }
        for v in [title, detail, hint, progress, actions] as [NSView] {
            v.translatesAutoresizingMaskIntoConstraints = false
            content.addSubview(v)
        }
        NSLayoutConstraint.activate([
            title.topAnchor.constraint(equalTo: content.topAnchor, constant: 24),
            title.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 26),
            title.trailingAnchor.constraint(lessThanOrEqualTo: content.trailingAnchor, constant: -24),
            detail.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            detail.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -26),
            detail.topAnchor.constraint(equalTo: title.bottomAnchor, constant: 12),
            progress.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            progress.trailingAnchor.constraint(equalTo: detail.trailingAnchor),
            hint.leadingAnchor.constraint(equalTo: detail.leadingAnchor),
            hint.trailingAnchor.constraint(equalTo: detail.trailingAnchor),
            hint.topAnchor.constraint(equalTo: detail.bottomAnchor, constant: 12),
            progress.topAnchor.constraint(greaterThanOrEqualTo: hint.bottomAnchor, constant: 10),
            progress.bottomAnchor.constraint(equalTo: actions.topAnchor, constant: -24),
            actions.trailingAnchor.constraint(equalTo: detail.trailingAnchor),
            actions.leadingAnchor.constraint(greaterThanOrEqualTo: detail.leadingAnchor),
            actions.bottomAnchor.constraint(equalTo: content.bottomAnchor, constant: -20)
        ])
        window.center()
        reveal()
        launch()
    }

    @objc private func retryClass() {
        guard child == nil, stage == .failed || stage == .practiced else { return }
        launch()
    }

    @objc private func openPractice() {
        guard child == nil, stage == .failed || stage == .practiced else { return }
        launch(practiceOnly: true)
    }

    @objc private func openDocker() {
        guard stage == .failed && issue == "docker_engine" else { return }
        guard let application = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.docker.docker") else {
            detail.stringValue = "Docker Desktop을 찾을 수 없습니다. 응용 프로그램 폴더에서 직접 연 뒤 다시 시도하세요."
            return
        }
        NSWorkspace.shared.openApplication(at: application, configuration: .init()) { [weak self] _, error in
            guard error != nil else { return }
            DispatchQueue.main.async {
                guard let self, self.stage == .failed && self.issue == "docker_engine" else { return }
                self.detail.stringValue = "Docker Desktop을 응용 프로그램 폴더에서 직접 연 뒤 다시 시도하세요."
            }
        }
    }

    private static func runtime(_ settings: [String: String], root: URL) -> (String, String)? {
        guard let layout = settings["layout"] else {
            // Older, locally built installations stored absolute tool paths.
            guard let python = settings["python"], python.hasPrefix("/"),
                  let path = settings["path"], !path.isEmpty,
                  path.components(separatedBy: ":").allSatisfy({ $0.hasPrefix("/") }) else { return nil }
            return (python, path)
        }
        guard layout == "portable-v1", settings.count == 2, let web = settings["web"],
              web.utf8.count == 64, web.allSatisfy({ "0123456789abcdef".contains($0) }),
              !root.path.contains(":"), root.path.rangeOfCharacter(from: .whitespacesAndNewlines) == nil
        else { return nil }
        // realpath preserves /private, unlike Foundation's symlink resolver.
        // Only the venv aliases may be links, and only to this install's interpreter.
        let local = root.appendingPathComponent(".local")
        let venv = local.appendingPathComponent("venv/bin").path
        let nginx = local.appendingPathComponent("nginx/commands").path
        let node = local.appendingPathComponent("bin").path
        for directory in [venv, nginx, node] {
            guard let resolved = realpath(directory, nil) else { return nil }
            defer { free(resolved) }
            guard String(cString: resolved) == directory else { return nil }
        }
        let python = venv + "/python"
        guard let resolved = realpath(python, nil) else { return nil }
        defer { free(resolved) }
        guard String(cString: resolved) == local.appendingPathComponent("python/bin/python3.12").path
            else { return nil }
        let path = [nginx, node, "/usr/local/bin", "/Applications/Docker.app/Contents/Resources/bin",
                    "/usr/bin", "/bin", "/usr/sbin", "/sbin"].joined(separator: ":")
        return (python, path)
    }

    private func launch(practiceOnly: Bool = false) {
        guard child == nil else { return }
        practice = practiceOnly
        stage = .preparing
        receivedStartup = false
        requestedExit = false
        issue = ""
        retry.isHidden = true
        docker.isHidden = true
        offline.isHidden = true
        guide.isHidden = true
        quit.title = "시연 종료"
        quit.isEnabled = true
        detail.textColor = .secondaryLabelColor
        hint.stringValue = ""
        title.stringValue = practice ? "오프라인 실습 준비 중" : "Python 수업 준비 중"
        detail.stringValue = practice ? "성적 기록 없이 연습 문제를 엽니다." : "이 Mac의 실행 환경을 확인합니다."
        window.setContentSize(NSSize(width: 536, height: 228))
        progress.isHidden = false
        progress.startAnimation(nil)
        issue = "python"
        guard let resources = Bundle.main.resourceURL,
              let data = try? Data(contentsOf: resources.appendingPathComponent("settings.json")),
              let settings = try? JSONDecoder().decode([String: String].self, from: data),
              let (python, path) = Self.runtime(settings, root: Bundle.main.bundleURL.deletingLastPathComponent()),
              FileManager.default.isExecutableFile(atPath: python)
        else {
            fail("시연 앱의 전용 Python 경로를 확인하지 못했습니다. 설치 폴더를 옮겼다면 원래 위치로 돌려놓고 다시 열어 주세요.")
            return
        }
        let process = Process()
        let commands = Pipe(), events = Pipe()
        process.currentDirectoryURL = resources
        process.executableURL = URL(fileURLWithPath: python)
        #if FACULTY_LIVE
        let program = practice ? "trial.py" : "live_entry.py"
        #else
        let program = "trial.py"
        #endif
        process.arguments = ["-IB", resources.appendingPathComponent(program).path] + (practice ? ["--offline"] : [])
        let allowed = ["HOME", "USER", "TMPDIR", "LOGNAME", "LANG", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"]
        var env = ProcessInfo.processInfo.environment.filter { allowed.contains($0.key) }
        env["PATH"] = path
        process.environment = env
        process.standardInput = commands
        process.standardOutput = events
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            fail("시연 준비를 시작할 수 없습니다. 앱의 설치 위치와 Python 실행 권한을 확인해 주세요.")
            return
        }
        child = process
        issue = ""
        // A Python installation in a protected or unavailable directory can
        // stall before executing even the first line of trial.py. Only stop
        // our process before its first event. Never time out a grading run.
        #if TRIAL_UI_TEST
        let timeout: TimeInterval = 3
        #else
        let timeout: TimeInterval = 25
        #endif
        DispatchQueue.main.asyncAfter(deadline: .now() + timeout) { [weak self, weak process] in
            guard let self, let pending = self.child, pending === process,
                  !self.receivedStartup, pending.isRunning else { return }
            if self.stage != .stopping {
                self.fail("Python 시작 응답이 없습니다. 응용 프로그램 폴더에 시연 앱과 전용 가상환경을 준비하고 다시 실행해 주세요.")
            }
            pending.terminate()
        }
        input = commands.fileHandleForWriting
        let output = events.fileHandleForReading
        // Serialize line delivery before exit handling, including errors from a
        // child that exits before the main run loop has processed its output.
        DispatchQueue.global(qos: .userInitiated).async {
            var pending = Data()
            while true {
                let bytes = output.availableData
                if bytes.isEmpty { break }
                for byte in bytes {
                    if byte == 10 {
                        if pending.count <= 4096, let line = String(data: pending, encoding: .utf8) {
                            DispatchQueue.main.async { self.receive(line) }
                        }
                        pending.removeAll(keepingCapacity: true)
                    } else if pending.count <= 4096 {
                        pending.append(byte)
                    }
                }
            }
            process.waitUntilExit()
            let ok = process.terminationReason == .exit && process.terminationStatus == 0
            DispatchQueue.main.async { self.ended(ok) }
        }
    }

    private func receive(_ line: String) {
        if line.hasPrefix("PROGRESS ") || line == "READY" || line == "PRACTICE" { receivedStartup = true }
        if !practice && (line.hasPrefix("PAUSED ") || line.hasPrefix("RESUME_FAILED ")) {
            let failed = line.hasPrefix("RESUME_FAILED ")
            let value = line.dropFirst(failed ? "RESUME_FAILED ".count : "PAUSED ".count)
            guard let seconds = Int(value), (1...300).contains(seconds), String(seconds) == value else { return }
            pause(seconds: seconds, failed: failed)
        } else if line == "REOPENING", stage == .resumeRequested {
            stage = .reopening
            title.stringValue = "같은 수업을 Chrome에서 다시 여는 중입니다"
            updateCountdown()
        } else if line == "EXIT_REVIEW", stage == .ready, reviewRequest != nil {
            reviewRequest = nil
            window.orderOut(nil)
        } else if line.hasPrefix("ISSUE ") {
            issue = String(line.dropFirst(6))
        } else if line == (practice ? "PRACTICE" : "READY"), stage == .preparing || stage == .reopening {
            clearPause()
            stage = .ready
            title.stringValue = practice ? "오프라인 실습 중" : "Python 수업 진행 중"
            detail.stringValue = practice ? "공식 제출과 성적 기록은 꺼져 있습니다. 연습 창을 닫으면 포털을 다시 시작할 수 있습니다." :
                "안내 창에서 교수자 화면과 모의 학생 화면을 열 수 있습니다."
            guide.title = practice ? "실습 창 보기" : "안내 창 보기"
            progress.stopAnimation(nil)
            progress.isHidden = true
            guide.isHidden = false
            if exitAlert == nil { window.orderOut(nil) }
        } else if line == "STOPPED", stage != .failed {
            stopping()
        } else if line.hasPrefix("ERROR ") {
            fail(String(line.dropFirst(6)))
        } else if line.hasPrefix("PROGRESS "), stage == .preparing {
            detail.stringValue = String(line.dropFirst(9).prefix(90))
        }
    }

    private func pause(seconds: Int, failed: Bool) {
        guard stage == .ready || stage == .paused || stage == .reopening else { return }
        let first = stage == .ready
        guard !failed || stage == .reopening || stage == .paused else { return }
        let until = ProcessInfo.processInfo.systemUptime + TimeInterval(seconds)
        pauseDeadline = min(pauseDeadline ?? until, until)
        if first {
            reviewRequest = nil
            title.stringValue = "수업 창과 연결이 끊겼습니다"
            detail.stringValue = "과제와 제출 기록은 이 Mac에 남아 있습니다. Chrome에서 저장하지 않은 수정 내용은 사라졌을 수 있습니다."
            guide.isHidden = true
            resume.isHidden = false
            quit.title = "시연 종료…"
            window.setContentSize(NSSize(width: 536, height: 222))
            countdown = Timer.scheduledTimer(timeInterval: 1, target: self,
                                            selector: #selector(updateCountdown), userInfo: nil, repeats: true)
            stage = .paused
        } else if failed {
            stage = .paused
            title.stringValue = "수업 창을 다시 열지 못했습니다"
            detail.stringValue = "Chrome을 실행할 수 있는지 확인한 뒤 다시 시도하세요. 브라우저에서 저장하지 않은 수정 내용은 사라졌을 수 있습니다."
            progress.stopAnimation(nil)
            progress.isHidden = true
        }
        // A heartbeat only shortens the remaining time. It must not steal
        // focus, undo an in-flight click or clear a failed attempt.
        updateCountdown()
        if first { reveal() }
    }

    @objc private func updateCountdown(_ timer: Timer? = nil) {
        guard let deadline = pauseDeadline else { return }
        if stage == .reopening {
            hint.stringValue = "수업 창이 열릴 때까지 잠시 기다려 주세요."
            return
        }
        let seconds = max(0, Int(ceil(deadline - ProcessInfo.processInfo.systemUptime)))
        resume.isEnabled = stage == .paused && seconds > 0
        let time = String(format: "%d분 %02d초", seconds / 60, seconds % 60)
        hint.stringValue = seconds > 0
            ? "남은 시간 \(time)  ·  시간이 지나면 임시 수업과 제출 기록이 삭제됩니다."
            : "보관 시간이 끝났습니다. 임시 수업과 제출 기록이 삭제됩니다."
    }

    private func clearPause() {
        guard pauseDeadline != nil else { return }
        countdown?.invalidate()
        countdown = nil
        pauseDeadline = nil
        resume.isHidden = true
        hint.stringValue = ""
        quit.title = "시연 종료"
    }

    // Dock and menu actions may reveal the prompt, but only this button
    // explicitly requests another browser for the same temporary class.
    @objc private func reopenClass() {
        guard stage == .paused, exitAlert == nil, let deadline = pauseDeadline,
              deadline > ProcessInfo.processInfo.systemUptime else { return }
        stage = .resumeRequested
        resume.isEnabled = false
        title.stringValue = "수업 창을 다시 열도록 요청했습니다"
        progress.isHidden = false
        progress.startAnimation(nil)
        send("show")
    }

    private func ended(_ ok: Bool) {
        cancelExitReview()
        clearPause()
        try? input?.close()
        input = nil
        child = nil
        if stage == .failed {
            enableRecovery()
        } else if ok && practice && !requestedExit {
            stage = .practiced
            issue = ""
            title.stringValue = "오프라인 실습을 마쳤습니다"
            detail.stringValue = "연습 코드는 성적에 반영되지 않았습니다. 저장한 파일은 다운로드 폴더에 남습니다."
            recoveryPanel()
        } else if ok {
            #if !TRIAL_UI_TEST
            NSApp.terminate(nil)
            #endif
        } else {
            fail("시연이 예기치 않게 중단되었습니다. Docker 실행 상태를 확인한 뒤 앱을 다시 열어 주세요.")
        }
    }

    private func fail(_ message: String) {
        guard stage != .failed else { return }
        let needsFinish = stage != .stopping && child != nil
        stage = .failed
        cancelExitReview()
        clearPause()
        let titles = ["docker_engine": "Docker 엔진에 연결할 수 없습니다", "docker_image": "채점 이미지를 확인해 주세요",
                      "grading_files": "Python 예제 채점을 확인해 주세요",
                      "docker_context": "로컬 Docker 환경을 확인해 주세요", "docker_arch": "채점 이미지 형식이 맞지 않습니다",
                      "chrome": "Google Chrome을 찾지 못했습니다", "nginx": "Nginx 실행을 확인해 주세요",
                      "node": "Node.js 실행을 확인해 주세요"]
        title.stringValue = titles[issue] ?? (practice ? "오프라인 실습을 열지 못했습니다" : "수업 시연을 시작하지 못했습니다")
        detail.stringValue = String(message.prefix(200))
        detail.textColor = .labelColor
        recoveryPanel()
        if needsFinish { send("finish") }
    }

    private func enableRecovery() {
        for button in [quit, offline, retry] { button.isEnabled = child == nil }
    }

    private func recoveryPanel() {
        progress.stopAnimation(nil)
        progress.isHidden = true
        guide.isHidden = true
        docker.isHidden = issue != "docker_engine"
        retry.isHidden = false
        retry.title = practice ? "포털 시작" : "다시 시도"
        offline.isHidden = ["browser_tools", "chrome", "python", "practice_files"].contains(issue)
        hint.stringValue = stage == .practiced
            ? "Docker Desktop이 준비되었으면 ‘포털 시작’을 누르세요. 다른 문제를 연습하려면 ‘오프라인 실습’을 선택하세요."
            : (offline.isHidden ? "" : "오프라인 실습에서는 Python 문제 4개를 바로 풀 수 있습니다. 공식 제출과 성적 기록은 꺼져 있습니다.")
        quit.title = "닫기"
        enableRecovery()
        window.setContentSize(NSSize(width: 536, height: 266))
        reveal()
    }

    private func reveal() {
        #if !TRIAL_UI_TEST
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        #endif
    }

    private func send(_ command: String) {
        do {
            try input?.write(contentsOf: Data((command + "\n").utf8))
        } catch {
            // EOF also asks the child to clean up, including after a broken pipe.
            try? input?.close()
            input = nil
        }
    }

    @objc private func showGuide() {
        if stage == .ready && exitAlert == nil { send("show-guide") }
        else { reveal() }
    }

    @objc private func showNotices() {
        guard stage != .stopping, window.attachedSheet == nil else { return }
        guard let page = TrialNotices.verifiedPage(Bundle.main.bundleURL), NSWorkspace.shared.open(page) else {
            let alert = NSAlert()
            alert.messageText = "오픈소스 고지 문서를 열 수 없습니다."
            alert.informativeText = "실습은 계속할 수 있습니다. 앱과 notices 폴더가 같은 설치 폴더에 있는지 확인하세요. 계속되면 설치 담당자에게 원본 파일 확인을 요청하세요."
            reveal()
            alert.beginSheetModal(for: window)
            return
        }
    }

    private func stopping() {
        stage = .stopping
        cancelExitReview()
        clearPause()
        title.stringValue = "시연 종료 중"
        detail.stringValue = practice ? "실습 창과 임시 파일을 정리합니다." : "모의 수업을 닫고 임시 데이터를 정리합니다."
        guide.isHidden = true
        quit.isEnabled = false
        progress.isHidden = false
        progress.startAnimation(nil)
    }

    @objc private func confirmExit() {
        guard child != nil else { NSApp.terminate(nil); return }
        guard exitAlert == nil, reviewRequest == nil, stage != .stopping && stage != .failed else { return }
        if stage == .ready && !practice {
            // Only the live guide can identify unexported edits. If Chrome
            // cannot display it, never infer permission to delete the class.
            let request = UUID()
            reviewRequest = request
            send("review-exit")
            DispatchQueue.main.asyncAfter(deadline: .now() + 6) { [weak self] in
                guard let self, self.reviewRequest == request, self.stage == .ready else { return }
                self.reviewRequest = nil
                self.warnBeforeExit()
            }
        } else {
            warnBeforeExit()
        }
    }

    private func cancelExitReview() {
        reviewRequest = nil
        exitAlert = nil
        if let sheet = window.attachedSheet { window.endSheet(sheet, returnCode: .cancel) }
    }

    private func warnBeforeExit() {
        reveal()
        let alert = NSAlert()
        alert.messageText = "수업 시연을 종료할까요?"
        #if FACULTY_LIVE
        alert.informativeText = practice ? "연습 코드가 삭제됩니다. 따로 저장한 파일은 남습니다." :
            "임시 수업, 답안, 성적과 받은 파일을 삭제합니다. 보관할 자료가 있으면 취소한 뒤 수업 전환 창에서 ‘Finder에서 자료 열기’를 누르세요. 필요한 파일을 임시 폴더 밖으로 복사하세요."
        #else
        alert.informativeText = practice ? "실습 창의 코드가 삭제됩니다. 필요한 코드는 실습 창에서 먼저 파일로 저장하세요. 내려받은 파일은 남습니다." :
            "종료하면 초안, 과제, 학생 답안과 성적이 삭제됩니다. 보관하려면 취소하고 수업을 다시 여세요.\n\n‘학기 수업 보관’으로 과제와 채점 자료를 받으세요. 학생 답안과 성적은 ‘성적표·답안 정산 열기’에서 따로 받으세요.\n\n내려받은 파일과 별도로 저장한 암호화 복구본은 남습니다."
        #endif
        alert.addButton(withTitle: "취소")
        alert.addButton(withTitle: "종료하고 삭제")
        alert.buttons.last?.hasDestructiveAction = true
        exitAlert = alert
        #if !TRIAL_UI_TEST
        alert.beginSheetModal(for: window) { [weak self, weak alert] result in
            guard let self, let alert, self.exitAlert === alert else { return }
            self.answerExit(result)
        }
        #endif
    }

    private func answerExit(_ result: NSApplication.ModalResponse) {
        guard child != nil, exitAlert != nil else { return }
        exitAlert = nil
        if result == .alertSecondButtonReturn {
            requestedExit = true
            stopping()
            send("finish")
        } else if stage == .ready {
            showGuide()
        }
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard child != nil else { return .terminateNow }
        confirmExit()
        return .terminateCancel
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        confirmExit()
        return false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showGuide()
        return false
    }
}

signal(SIGPIPE, SIG_IGN)
let app = NSApplication.shared
private let launcher = MainActor.assumeIsolated { Launcher() }
app.setActivationPolicy(.regular)
app.delegate = launcher
app.run()
