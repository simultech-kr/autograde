import AppKit

// The wizard owns one serial operation. Closing the window may not strand
// an installation between unpacking and the real grader check.
@MainActor
final class SetupWindow: NSObject, NSApplicationDelegate, NSWindowDelegate {
    enum Stage: Equatable {
        case inspecting, ready, missing, installing(SetupStep), done, existing, failed(SetupIssue), opening
    }

    private let engine: SetupEngine
    private let work = DispatchQueue(label: "kr.simultech.autograde.trial.setup", qos: .userInitiated)
    private(set) var stage = Stage.inspecting
    private let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 552, height: 420),
                                  styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    private let heading = NSTextField(labelWithString: "")
    private let detail = NSTextField(wrappingLabelWithString: "")
    private let note = NSTextField(wrappingLabelWithString: "")
    private let meter = NSProgressIndicator()
    private let consent = NSButton(checkboxWithTitle: "동봉된 채점 이미지를 이 Mac의 Docker에 등록합니다.", target: nil, action: nil)
    private let primary = NSButton(title: "", target: nil, action: nil)
    private let other = NSButton(title: "", target: nil, action: nil)
    private let close = NSButton(title: "닫기", target: nil, action: nil)
    private let cards = (0..<3).map { _ in
        (NSImageView(), NSTextField(labelWithString: ""), NSTextField(labelWithString: ""))
    }
    private var busy: Bool {
        switch stage { case .inspecting, .installing, .opening: return true; default: return false }
    }

    init(engine: SetupEngine) {
        self.engine = engine
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSWindow.allowsAutomaticWindowTabbing = false
        let bar = NSMenu()
        let menu = NSMenu(title: "Autograde 설치")
        bar.addItem(withTitle: menu.title, action: nil, keyEquivalent: "").submenu = menu
        menu.addItem(withTitle: "설치 앱 종료", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        NSApp.mainMenu = bar
        build()
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        inspect()
    }

    private func build() {
        window.title = "Autograde Python 설치"
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        guard let content = window.contentView else { return }
        func place(_ view: NSView, _ x: CGFloat, _ top: CGFloat, _ width: CGFloat, _ height: CGFloat) {
            view.frame = NSRect(x: x, y: content.bounds.height - top - height, width: width, height: height)
            content.addSubview(view)
        }
        let icon = NSImageView(image: NSApp.applicationIconImage)
        icon.imageScaling = .scaleProportionallyUpOrDown
        place(icon, 21, 20, 58, 58)
        let product = NSTextField(labelWithString: "AUTOGRADE   /   PYTHON     " + SetupEngine.version)
        product.font = .systemFont(ofSize: 11, weight: .semibold)
        product.textColor = .secondaryLabelColor
        place(product, 90, 26, 432, 16)
        heading.font = .systemFont(ofSize: 22, weight: .semibold)
        place(heading, 89, 45, 437, 30)
        detail.font = .systemFont(ofSize: 14)
        detail.isSelectable = true
        place(detail, 28, 91, 496, 44)
        for (i, row) in cards.enumerated() {
            let y = CGFloat(i * 42) + 135
            let line = NSBox()
            line.boxType = .separator
            place(line, 30, y, 492, 1)
            row.0.imageScaling = .scaleProportionallyUpOrDown
            place(row.0, 31, y + 11, 20, 20)
            row.1.font = .systemFont(ofSize: 14, weight: .medium)
            row.2.font = .systemFont(ofSize: 13)
            row.2.textColor = .secondaryLabelColor
            row.2.alignment = .right
            place(row.1, 59, y + 12, 158, 23)
            place(row.2, 219, y + 12, 303, 23)
        }
        let line = NSBox()
        line.boxType = .separator
        place(line, 30, 261, 492, 1)
        consent.target = self
        consent.action = #selector(toggle)
        place(consent, 28, 274, 494, 24)
        meter.isIndeterminate = true
        place(meter, 30, 281, 492, 12)
        note.font = .systemFont(ofSize: 13)
        note.textColor = .secondaryLabelColor
        note.isSelectable = true
        place(note, 28, 306, 496, 44)
        for (control, action) in [(close, #selector(quit)), (primary, #selector(next)), (other, #selector(alternate))] {
            control.target = self
            control.action = action
            control.bezelStyle = .rounded
            control.controlSize = .large
            content.addSubview(control)
        }
        close.keyEquivalent = "\u{1b}"
        primary.bezelColor = .controlAccentColor
        primary.keyEquivalent = "\r"
    }

    private enum Mark { case idle, current, checked, blocked }
    private func row(_ index: Int, _ state: Mark, _ name: String, _ status: String) {
        let (image, title, value) = cards[index]
        let mark: (String, String, NSColor)
        switch state {
        case .idle: mark = ("circle", "대기", .tertiaryLabelColor)
        case .current: mark = ("circle.dotted", "진행 중", .controlAccentColor)
        case .checked: mark = ("checkmark.circle.fill", "확인 완료", .systemGreen)
        case .blocked: mark = ("exclamationmark.triangle.fill", "확인 필요", .systemOrange)
        }
        image.image = NSImage(systemSymbolName: mark.0, accessibilityDescription: mark.1)
        image.contentTintColor = mark.2
        title.stringValue = name
        value.stringValue = status
    }

    private func render(_ value: Stage) {
        stage = value
        close.isEnabled = !busy
        window.standardWindowButton(.closeButton)?.isEnabled = !busy
        consent.state = .off
        consent.isHidden = value != .missing
        primary.isEnabled = value != .missing
        other.isEnabled = true
        primary.title = ""
        other.title = ""
        var progress = false
        let folder = "~/" + SetupEngine.installDirectory
        let reminder = "모의 수업 전용입니다. 실제 학생 정보는 입력하지 마세요."
        row(0, .idle, "설치 파일", "검사 대기")
        row(1, .idle, "수업 도구", "내장 Python 3.12 · Chrome")
        row(2, .idle, "Python 채점", "로컬 Docker 필요")
        note.stringValue = "설치 위치  " + folder + "\n" + reminder
        switch value {
        case .inspecting:
            heading.stringValue = "이 Mac을 확인하고 있습니다"
            detail.stringValue = "설치 파일에 포함된 Python으로 수업 도구를 확인합니다.\n점검이 끝나면 설치 여부를 선택하세요."
            row(0, .current, "설치 파일", "무결성 · 내장 Python 확인 중")
            progress = true
        case .ready, .missing:
            heading.stringValue = "Python 수업 시연 준비"
            detail.stringValue = "이 Mac에 교수자와 모의 학생용 포털을 설치합니다.\n앱 전용 Python을 사용해 기존 Python 설정을 유지합니다."
            row(0, .checked, "설치 파일", "무결성 확인 완료")
            row(1, .checked, "수업 도구", "내장 Python 3.12 · Chrome")
            row(2, value == .ready ? .checked : .blocked, "Python 채점",
                value == .ready ? "기존 채점 이미지 사용" : "채점 이미지 등록 필요")
            primary.title = value == .ready ? "설치 시작" : "등록하고 설치"
        case let .installing(step):
            heading.stringValue = "수업을 준비하고 있습니다"
            detail.stringValue = "설치가 끝날 때까지 Docker와 이 창을 열어 두세요. 마지막 단계에서 정답과 오답을 각각 5개 항목으로 채점합니다."
            row(0, step == .files ? .current : .checked, "설치 파일", step == .files ? "재확인 및 복사 중" : "복사 완료")
            if step != .files {
                row(1, step == .tools ? .current : .checked, "수업 도구", step == .tools ? "전용 Python과 포털 설치 중" : "설치 완료")
            }
            let grading = step == .grader || step == .scoring
            row(2, grading ? .current : .idle, "Python 채점", grading ? (step == .scoring ? "정답과 오답 채점 중" : "격리 실행 확인 중") : "채점 대기")
            progress = true
        case .done, .opening:
            heading.stringValue = "수업 시연 준비 완료"
            detail.stringValue = "수업을 시작하면 Chrome에 시연 안내가 열립니다.\n다음부터는 설치 폴더에서 Autograde Python 앱을 여세요."
            row(0, .checked, "설치 파일", "앱 무결성 확인 완료")
            row(1, .checked, "수업 도구", "교수자 · 학생 포털 설치 완료")
            row(2, .checked, "Python 채점", "정답 100점 · 오답 0점  /  각 5개 항목")
            note.stringValue = "수업을 종료하면 임시 분반과 답안이 삭제됩니다.\n" + reminder
            if value == .done { primary.title = "수업 시작"; other.title = "설치 폴더 보기" }
            else { progress = true }
        case .existing:
            heading.stringValue = "설치 폴더가 이미 있습니다"
            detail.stringValue = SetupIssue.existing.advice
            row(0, .checked, "설치 파일", "무결성 확인 완료")
            row(1, .blocked, "설치 위치", "기존 폴더 유지")
            row(2, .idle, "Python 채점", "실행하지 않음")
            primary.title = "설치 폴더 보기"
            other.title = "다시 확인"
        case let .failed(reason):
            heading.stringValue = reason == .launch ? "앱 실행을 확인해 주세요" : "설치를 계속할 수 없습니다"
            detail.stringValue = reason.advice
            switch reason {
            case .damaged, .location, .capacity, .existing:
                row(0, .blocked, "설치 파일", "파일과 설치 위치 확인 필요")
            case .python:
                row(0, .checked, "설치 파일", "무결성 확인 완료")
                row(1, .blocked, "수업 도구", "내장 Python 실행 확인 필요")
            case .docker, .engine, .context, .image, .store, .grading, .consent:
                row(0, .checked, "설치 파일", "무결성 확인 완료")
                row(1, .idle, "수업 도구", "다시 확인 필요")
                row(2, .blocked, "Python 채점", reason == .engine ? "Docker 연결 필요" : "채점 환경 확인 필요")
            default:
                row(1, .blocked, "수업 도구", "실행 환경 확인 필요")
            }
            primary.title = "다시 확인"
            if reason == .engine { other.title = "Docker 열기" }
            if reason == .launch { other.title = "설치 폴더 보기" }
        }
        meter.isHidden = !progress
        if progress { meter.startAnimation(nil) } else { meter.stopAnimation(nil) }
        var right: CGFloat = 528
        for button in [primary, other, close] {
            button.isHidden = button.title.isEmpty
            if button.isHidden { continue }
            let width = max(button.fittingSize.width + 12, 86)
            button.frame = NSRect(x: button === close ? 24 : right - width, y: 19, width: width, height: 38)
            right -= width + 10
        }
        window.defaultButtonCell = primary.isHidden ? nil : primary.cell as? NSButtonCell
        NSAccessibility.post(element: heading, notification: .valueChanged)
    }

    private func inspect() {
        render(.inspecting)
        work.async { [engine] in
            do {
                let result = try engine.inspect()
                DispatchQueue.main.async {
                    switch result {
                    case .ready: self.render(.ready)
                    case .missingImage: self.render(.missing)
                    case .existing: self.render(.existing)
                    }
                }
            } catch { self.report(error) }
        }
    }

    nonisolated private func report(_ error: Error) {
        let issue = (error as? SetupIssue) ?? .provisioning
        DispatchQueue.main.async { self.render(issue == .existing ? .existing : .failed(issue)) }
    }

    @objc private func toggle() {
        guard stage == .missing else { return }
        primary.isEnabled = consent.state == .on
    }

    @objc private func next() {
        switch stage {
        case .ready, .missing:
            let register = stage == .missing
            guard !register || consent.state == .on else { return }
            render(.installing(.files))
            work.async { [engine] in
                do {
                    _ = try engine.install(register: register) { step in
                        DispatchQueue.main.async { self.render(.installing(step)) }
                    }
                    DispatchQueue.main.async { self.render(.done) }
                } catch { self.report(error) }
            }
        case .existing: showFolder()
        case .failed: inspect()
        case .done:
            render(.opening)
            work.async { [engine] in
                do {
                    try engine.verifyInstalledApp()
                    DispatchQueue.main.async { self.open(engine.app, classroom: true) }
                } catch { self.report(error) }
            }
        default: return
        }
    }

    private func showFolder() {
        NSWorkspace.shared.activateFileViewerSelecting([engine.root])
    }

    @objc private func alternate() {
        switch stage {
        case .existing: inspect()
        case .done, .failed(.launch): showFolder()
        case .failed(.engine):
            other.isEnabled = false
            open(URL(fileURLWithPath: "/Applications/Docker.app"), classroom: false)
        default: break
        }
    }

    private func open(_ url: URL, classroom: Bool) {
        let config = NSWorkspace.OpenConfiguration()
        config.allowsRunningApplicationSubstitution = false
        NSWorkspace.shared.openApplication(at: url, configuration: config) { app, error in
            let success = error == nil && app != nil && (!classroom || app?.bundleURL?.path == url.path)
            DispatchQueue.main.async {
                if classroom {
                    if success { NSApp.terminate(nil) } else { self.render(.failed(.launch)) }
                } else if self.stage == .failed(.engine) {
                    self.other.isEnabled = true
                    if !success { self.detail.stringValue = "응용 프로그램 폴더에서 Docker Desktop을 연 뒤 다시 확인하세요." }
                }
            }
        }
    }

    @objc private func quit() { if !busy { NSApp.terminate(nil) } }
    func windowShouldClose(_ sender: NSWindow) -> Bool { !busy }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if stage == .inspecting { return .terminateCancel }
        if case .installing = stage { return .terminateCancel }
        return .terminateNow
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return true
    }
}

#if !SETUP_UI_TEST
@main
private struct SetupMain {
    @MainActor static func main() {
        let app = NSApplication.shared
        guard let resources = Bundle.main.resourceURL else { return }
        let delegate = SetupWindow(engine: SetupEngine(resources: resources, home: FileManager.default.homeDirectoryForCurrentUser))
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }
}
#endif
