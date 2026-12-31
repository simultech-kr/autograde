// Offscreen, test-only harness appended in place of the app's main loop by
// check_bicycle_launch.py. Does not request accessibility or capture a display.
#if REFERENCE_HANDOFF
MainActor.assumeIsolated {
    let lesson = Lesson()
    let expected = ProcessInfo.processInfo.environment["EXPECTED"]!
    let urls = [PreviewPage.brief, .notices].map { resources.appendingPathComponent($0.rawValue).path }
    @MainActor func finishRequest() {
        let deadline = Date(timeIntervalSinceNow: 15)
        while lesson.opening && Date() < deadline {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.01))
        }
        precondition(!lesson.opening)
        precondition(lesson.stage == "READY" && lesson.ready && lesson.workbook && lesson.busy)
    }
    if expected == "legacy" {
        precondition(!lesson.hasReferences && !lesson.canRead)
        lesson.show(.brief)
        lesson.show(.notices)
        precondition(!lesson.opening && RecordingDesktop.paths.isEmpty)
        print("Legacy app hides both new reference pages")
        return
    }
    precondition(lesson.hasReferences && lesson.canRead && lesson.releaseName == "1.13")
    lesson.action = "--workbook"
    lesson.busy = true
    lesson.stage = "READY"
    lesson.show(.brief)
    precondition(lesson.opening && !lesson.canRead)
    lesson.show(.notices)
    finishRequest()
    if expected == "changed" {
        precondition(lesson.referenceError == remedies["VERIFY"] && RecordingDesktop.paths.isEmpty)
        print("Changed notice blocks reference dispatch without losing active session controls")
        return
    }
    precondition(lesson.referenceError == nil && RecordingDesktop.paths == [urls[0]])
    RecordingDesktop.chromePresent = false
    lesson.show(.notices)
    finishRequest()
    precondition(lesson.referenceError == nil && RecordingDesktop.paths == urls)
    lesson.show(.brief)
    finishRequest()
    precondition(lesson.referenceError == remedies["CHROME"] && RecordingDesktop.paths == urls)
    RecordingDesktop.reject = true
    lesson.show(.notices)
    finishRequest()
    precondition(lesson.referenceError?.contains("기본 브라우저") == true)
    precondition(RecordingDesktop.paths == urls + [urls[1]])
    print("Signed presenter guide and notices work during class. Double clicks and browser failures handled")
}
#else
MainActor.assumeIsolated {
    let shared = NSApplication.shared
    shared.setActivationPolicy(.prohibited)
    let destination = URL(fileURLWithPath: ProcessInfo.processInfo.environment["RESULTS"]!, isDirectory: true)
    var images = 0
    var tallest: CGFloat = 0
    let initial = Lesson()
    precondition(initial.hasReferences && initial.releaseName == "1.13" && initial.canRead)
    let probe = destination.appendingPathComponent("probes")
    try! FileManager.default.createDirectory(at: probe, withIntermediateDirectories: true)
    let brief = probe.appendingPathComponent("QuizBrief.html")
    let notices = probe.appendingPathComponent("Notices.html")
    try! Data().write(to: brief)
    precondition(!hasReferencePages(in: probe))
    try! FileManager.default.createSymbolicLink(at: notices, withDestinationURL: brief)
    precondition(!hasReferencePages(in: probe))
    try! FileManager.default.removeItem(at: probe)
    precondition(initial.track == .workbook && initial.heading == "모의 분반에서 수업하기")
    initial.select(.bicycle)
    precondition(initial.track == .bicycle && initial.heading == "이 Mac에서 모의 수업 열기")
    initial.busy = true
    initial.select(.workbook)
    precondition(initial.track == .bicycle)
    initial.busy = false
    initial.stage = "FAIL-VERIFY"
    initial.select(.workbook)
    precondition(initial.issue == "VERIFY" && initial.track == .workbook)
    // The real window has no resizable style. Switching from the smaller
    // workbook panel must leave the bottom bicycle controls reachable.
    let live = Lesson()
    let host = NSHostingController(rootView: Welcome(lesson: live))
    let window = NSWindow(contentViewController: host)
    window.styleMask = [.titled,.closable,.miniaturizable]
    window.isReleasedWhenClosed = false
    for task in ["workbook", "bicycle", "workbook", "ready", "failure", "bicycle"] {
        switch task {
        case "ready":
            live.action = "--workbook"
            live.busy = true
            live.stage = "READY"
            live.select(.bicycle)
            precondition(live.track == .workbook && live.interactive)
        case "failure":
            live.stage = "FAIL-MISSING"
            live.busy = false
            precondition(live.retryMode == "--workbook-check")
        default:
            live.select(task == "workbook" ? .workbook : .bicycle)
            precondition(live.stage == "IDLE" && live.action.isEmpty)
        }
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.14))
        host.view.layoutSubtreeIfNeeded()
        precondition(!window.isVisible && host.view.fittingSize == window.contentLayoutRect.size)
    }
    window.close()
    let regular = [("IDLE",false), ("VERIFY",true), ("AUTHOR",true), ("READY",true),
                   ("PASSED",false), ("CLOSED",false), ("INSTALLED",false), ("QUIT",true)] +
                  remedies.keys.sorted().map { ("FAIL-" + $0, false) }
    let sections = ["VERIFY", "ENGINE", "FILES", "PORTAL", "BROWSER", "READY", "QUIT", "CLEAN",
                    "CLOSED", "FAIL-DOCKER", "FAIL-MISSING"]
    let checking = ["CHECKCOPY", "CHECKPUBLISH", "CHECKRESTORE", "CHECKRETRY", "CHECKRESULTS", "PASSED", "FAIL-CHECKRESTORE"]
    let pack = ["IDLE", "VERIFY", "ENGINE", "FILES", "PORTAL", "BROWSER", "PREVIEW", "READY",
                "QUIT", "CLEAN", "CLOSED", "FAIL-DOCKER", "FAIL-MISSING", "FAIL-PREVIEW"]
    let packCheck = ["PREVIEW", "CHECKDRAFT", "CHECKGRADE", "CHECKRESULTS", "CLEAN", "PASSED",
                     "FAIL-CHECKDRAFT", "FAIL-CHECKGRADE", "FAIL-CHECKRESULTS"]
    let states = regular.map { ($0.0, $0.1, "--live") } +
                 sections.map { ($0, $0 != "CLOSED" && !$0.hasPrefix("FAIL-"), "--sections") } +
                 checking.map { ($0, $0.hasPrefix("CHECK"), "--sections-check") } +
                 pack.map { ($0, !["IDLE", "CLOSED"].contains($0) && !$0.hasPrefix("FAIL-"), "--workbook") } +
                 packCheck.map { ($0, $0 != "PASSED" && !$0.hasPrefix("FAIL-"), "--workbook-check") }
    for (stage, busy, mode) in states {
        for (name, appearance) in [("light",NSAppearance.Name.aqua), ("dark", .darkAqua)] {
            let lesson = Lesson()
            lesson.action = mode
            lesson.stage = stage
            lesson.busy = busy
            precondition(lesson.canRead == (stage != "FAIL-VERIFY" && (!busy || stage == "READY")))
            precondition(lesson.interactive == !mode.hasSuffix("-check") && lesson.sections == (mode == "--sections"))
            let expectedRetry = mode.hasPrefix("--workbook") ? "--workbook-check" : mode == "--live" ? "--check" : "--sections-check"
            precondition(lesson.retryMode == expectedRetry)
            if mode.hasPrefix("--workbook") {
                precondition(lesson.track == .workbook && !lesson.description.contains("02분반"))
                precondition(lesson.exitNotice.contains("초안"))
                if lesson.ready {
                    precondition(lesson.guideTitle == "수업 전환 창 보기" && lesson.description.contains("비공개 초안"))
                }
                if stage == "PREVIEW" || stage.hasPrefix("CHECK") {
                    precondition(messages[stage] != nil && remedies[stage] != nil)
                }
                if stage == "PASSED" {
                    precondition(lesson.heading == "묶음 점검 통과" && lesson.description.contains("이전 최고점 60점"))
                }
            }
            if lesson.checkingSections {
                precondition(lesson.heading != "잠시만 기다려 주세요")
                if stage == "PASSED" { precondition(lesson.description.contains("자동 저장")) }
                if stage.hasPrefix("CHECK") { precondition(messages[stage] != nil && remedies[stage] != nil) }
            }
            if lesson.sections {
                precondition(!lesson.description.contains("학생 두 명"))
                if lesson.ready {
                    precondition(lesson.guideTitle == "수업 진행 창 보기" && lesson.heading.contains("02분반"))
                    precondition(lesson.exitNotice.contains("클립보드"))
                }
            } else if lesson.ready && !lesson.workbook {
                precondition(lesson.guideTitle == "수업 전환 창 보기")
            }
            let host = NSHostingController(rootView: Welcome(lesson: lesson))
            let window = NSWindow(contentViewController: host)
            window.isReleasedWhenClosed = false
            window.appearance = NSAppearance(named: appearance)
            let view = host.view
            let size = view.fittingSize
            window.setContentSize(size)
            view.layoutSubtreeIfNeeded()
            precondition(!window.isVisible)
            precondition(size.width == 620 && size.height < 650, "Unexpected layout \(stage) \(size)")
            tallest = max(size.height, tallest)
            if ["IDLE","FAIL-DOCKER","FAIL-MISSING","PASSED","READY","CHECKRESTORE","FAIL-CHECKRESTORE",
                "CHECKDRAFT","CHECKGRADE","FAIL-PREVIEW","FAIL-CHECKRESULTS"].contains(stage) {
                RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.06))
                view.layoutSubtreeIfNeeded()
                let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
                view.cacheDisplay(in: view.bounds, to: bitmap)
                let prefix = lesson.track == .workbook ? "workbook-" :
                    lesson.sections ? "sections-" : (lesson.checkingSections ? "check-" : "")
                let file = prefix + stage.lowercased() + "-" + name + ".png"
                try! bitmap.representation(using:.png,properties:[:])!.write(to:destination.appendingPathComponent(file))
                images += 1
            }
            window.close()
        }
    }
    print("States \(states.count * 2), images \(images), max height \(tallest)")
}
#endif
