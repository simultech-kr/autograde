// Appended to the private Launcher class only in a disposable test executable.
// No screen recording or access to other windows. The launcher never orders front.
#if TRIAL_UI_TEST
private extension Launcher {
    func waitFor(_ message: String, timeout: TimeInterval = 6, until condition: () -> Bool) {
        let deadline = ProcessInfo.processInfo.systemUptime + timeout
        while !condition(), ProcessInfo.processInfo.systemUptime < deadline {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.015))
        }
        precondition(condition(), message)
    }

    func capture(_ folder: URL, panel: String) throws {
        guard let view = window.contentView else { preconditionFailure("Missing test content") }
        for (appearance, label) in [(NSAppearance.Name.aqua, "light"), (.darkAqua, "dark")] {
            window.appearance = NSAppearance(named: appearance)
            view.layoutSubtreeIfNeeded()
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.08))
            precondition(!window.isVisible, "This test must stay offscreen")
            var frames: [NSRect] = []
            for button in [retry, docker, offline, quit, resume, guide] where !button.isHiddenOrHasHiddenAncestor {
                let rect = button.convert(button.bounds, to: view)
                precondition(view.bounds.contains(rect) && !rect.isEmpty, "Button outside panel")
                precondition(!frames.contains { $0.intersects(rect) }, "Overlapping actions")
                frames.append(rect)
            }
            precondition(stage == .paused ? frames.count == 2 : frames.count >= 3, "Missing actions")
            for label in [title, detail, hint] where !label.stringValue.isEmpty {
                let rect = label.convert(label.bounds, to: view)
                precondition(view.bounds.contains(rect) && !rect.isEmpty, "Label outside panel")
                precondition(!frames.contains { $0.intersects(rect) }, "Overlapping labels")
                frames.append(rect)
            }
            guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { exit(4) }
            view.cacheDisplay(in: view.bounds, to: bitmap)
            // AppKit's root content view is transparent on an offscreen window.
            // Include its actual system background without sampling the screen.
            guard let context = NSGraphicsContext(bitmapImageRep: bitmap) else { exit(4) }
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = context
            view.effectiveAppearance.performAsCurrentDrawingAppearance {
                NSColor.windowBackgroundColor.setFill()
                context.cgContext.setBlendMode(.destinationOver)
                context.cgContext.fill(CGRect(x: 0, y: 0, width: bitmap.pixelsWide,
                                              height: bitmap.pixelsHigh))
            }
            NSGraphicsContext.restoreGraphicsState()
            guard let data = bitmap.representation(using: .png, properties: [:]) else { exit(4) }
            try data.write(to: folder.appendingPathComponent(panel + "-" + label + ".png"),
                           options: .withoutOverwriting)
        }
    }

    func checkRetry(_ folder: URL) throws {
        let resources = Bundle.main.resourceURL!
        applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
        let first = ProcessInfo.processInfo.systemUptime
        let original = child
        waitFor("No synthetic engine failure") { stage == .failed }
        precondition(original != nil && child === original && original?.isRunning == true)
        precondition(receivedStartup && !retry.isEnabled && !docker.isHidden && !window.isVisible)
        precondition(detail.stringValue.contains("Docker") && !title.stringValue.isEmpty)
        waitFor("Retry should unlock only after child exit") { child == nil && retry.isEnabled }
        precondition(input == nil && !retry.isHidden && !docker.isHidden && quit.isEnabled)
        try capture(folder, panel: "retry")
        // Keep attempt 2 silent until the old startup timer has already fired.
        precondition(ProcessInfo.processInfo.systemUptime < first + 3, "Missed overlap window")
        retry.performClick(nil)
        guard let current = child, current !== original else { preconditionFailure("Retry did not launch") }
        precondition(stage == .preparing && !receivedStartup)
        waitFor("First timeout did not elapse") { ProcessInfo.processInfo.systemUptime >= first + 3.45 }
        precondition(current.isRunning && child === current && stage == .preparing && !receivedStartup)
        precondition(FileManager.default.fileExists(atPath: resources.appendingPathComponent("second.started").path))
        try Data().write(to: resources.appendingPathComponent("release.ready"), options: .withoutOverwriting)
        waitFor("Retry did not reach READY") { stage == .ready }
        precondition(receivedStartup && !guide.isHidden && guide.isEnabled && !window.isVisible)
        guide.performClick(nil)
        waitFor("Guide command not delivered") {
            FileManager.default.fileExists(atPath: resources.appendingPathComponent("show-guide.received").path)
        }
        stopping()
        send("finish")
        waitFor("Child was not reaped") { child == nil }
        precondition(stage == .stopping && input == nil && current.terminationStatus == 0)
    }

    static func switchToPortable() throws {
        let root = Bundle.main.bundleURL.deletingLastPathComponent()
        let portable = ["layout": "portable-v1", "web": String(repeating: "a", count: 64)]
        precondition(runtime(portable, root: root) != nil)
        let interpreter = root.appendingPathComponent(".local/venv/bin/python")
        let saved = root.appendingPathComponent(".local/venv/bin/saved")
        try FileManager.default.moveItem(at: interpreter, to: saved)
        precondition(runtime(portable, root: root) == nil)
        try FileManager.default.createSymbolicLink(atPath: interpreter.path, withDestinationPath: "/usr/bin/true")
        precondition(runtime(portable, root: root) == nil)
        try FileManager.default.removeItem(at: interpreter)
        try FileManager.default.moveItem(at: saved, to: interpreter)
        for bad in [["layout": "unknown"], ["web": "bad"], ["python": "/usr/bin/python3"],
                    ["path": "/usr/bin"]] {
            let mixed = portable.merging(bad) { _, value in value }
            precondition(runtime(mixed, root: root) == nil)
        }
        let alias = root.appendingPathComponent("alias")
        try FileManager.default.createSymbolicLink(at: alias, withDestinationURL: root)
        precondition(runtime(portable, root: alias) == nil)
        for name in ["bad path", "bad:path", "bad\npath"] {
            let unsafe = root.appendingPathComponent(name)
            for directory in [".local/venv/bin", ".local/nginx/commands", ".local/bin"] {
                try FileManager.default.createDirectory(at: unsafe.appendingPathComponent(directory),
                                                        withIntermediateDirectories: true)
            }
            precondition(runtime(portable, root: unsafe) == nil)
        }
        let settings = Bundle.main.resourceURL!.appendingPathComponent("settings.json")
        try JSONEncoder().encode(portable).write(to: settings, options: .atomic)
    }

    func checkOffline(_ folder: URL) throws {
        applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
        waitFor("Could not start fallback") { stage == .failed && child == nil && offline.isEnabled }
        precondition(!offline.isHidden && !window.isVisible)
        offline.performClick(nil)
        waitFor("Offline button did not open practice") { stage == .ready && practice }
        precondition(title.stringValue.contains("오프라인") && !guide.isHidden && guide.isEnabled)
        guard let offlineChild = child else { preconditionFailure("Missing practice process") }
        receive("PAUSED 300")
        precondition(stage == .ready && resume.isHidden)
        confirmExit()
        precondition(exitAlert?.buttons.last?.hasDestructiveAction == true && reviewRequest == nil)
        precondition(exitAlert?.informativeText.contains("실습 창의 코드") == true)
        precondition(exitAlert?.informativeText.contains("학기 수업 보관") == false)
        answerExit(.alertFirstButtonReturn)
        waitFor("Closing practice did not offer return") { stage == .practiced && child == nil }
        precondition(offlineChild.terminationStatus == 0 && input == nil && docker.isHidden)
        precondition(!retry.isHidden && retry.isEnabled && guide.isHidden && !window.isVisible)
        try capture(folder, panel: "practiced")
        retry.performClick(nil)
        waitFor("Retry did not switch back to live mode") { stage == .ready && !practice }
        guard let restarted = child else { preconditionFailure("No live portal process") }
        precondition(!title.stringValue.contains("오프라인") && !guide.isHidden && guide.isEnabled)
        stopping()
        send("finish")
        waitFor("Retried process was not reaped") { child == nil }
        precondition(stage == .stopping && input == nil && restarted.terminationStatus == 0)
    }

    func checkClassRecovery(_ folder: URL) throws {
        let resources = Bundle.main.resourceURL!
        applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
        waitFor("Missing live class") { stage == .ready }
        guard let live = child else { preconditionFailure("No live process") }
        for event in ["PAUSED 0", "PAUSED 301", "PAUSED +1", "PAUSED token", "RESUME_FAILED 300"] {
            receive(event)
            precondition(stage == .ready && countdown == nil)
        }
        precondition(applicationShouldTerminate(NSApp) == .terminateCancel)
        let pending = reviewRequest
        confirmExit()
        precondition(pending != nil && reviewRequest == pending)
        waitFor("No web review acknowledgement") { reviewRequest == nil }
        precondition(stage == .ready && exitAlert == nil)

        precondition(!windowShouldClose(window))
        precondition(reviewRequest != nil && exitAlert == nil)
        waitFor("Missing native fallback", timeout: 8) { exitAlert != nil }
        precondition(!requestedExit && stage == .ready && exitAlert?.buttons.last?.hasDestructiveAction == true)
        precondition(exitAlert?.buttons.first?.title == "취소")
        for message in ["학기 수업 보관", "성적표·답안 정산 열기", "따로 받으세요", "삭제됩니다"] {
            precondition(exitAlert?.informativeText.contains(message) == true)
        }
        answerExit(.alertFirstButtonReturn)
        waitFor("Chrome disconnect lost") { stage == .paused }
        precondition(child === live && resume.isEnabled && !resume.isHidden && guide.isHidden)
        precondition(hint.stringValue.contains("삭제") && detail.stringValue.contains("저장하지 않은"))
        try capture(folder, panel: "paused")
        let initial = hint.stringValue
        waitFor("Missing countdown") { hint.stringValue != initial }
        receive("PAUSED 210")
        let shortened = pauseDeadline
        receive("PAUSED 300")
        receive("READY")
        precondition(!applicationShouldHandleReopen(NSApp, hasVisibleWindows: false))
        precondition(shortened == pauseDeadline && stage == .paused && !requestedExit)
        precondition(!FileManager.default.fileExists(atPath: resources.appendingPathComponent("resume.first").path))
        resume.performClick(nil)
        waitFor("Missing browser reopening acknowledgement") { title.stringValue.contains("Chrome에서") }
        precondition(stage == .reopening && !resume.isEnabled && !progress.isHidden)
        reopenClass()
        try Data().write(to: resources.appendingPathComponent("fail.reopening"), options: .withoutOverwriting)
        waitFor("Failed reopening must offer retry") { stage == .paused && resume.isEnabled }
        precondition(title.stringValue.contains("열지 못") && progress.isHidden && guide.isHidden)
        try capture(folder, panel: "resume-failed")
        resume.performClick(nil)
        waitFor("Did not reconnect") { stage == .ready }
        precondition(child === live && resume.isHidden && !guide.isHidden && countdown == nil && pauseDeadline == nil)
        confirmExit()
        waitFor("Disconnect did not cancel web review") { stage == .paused && reviewRequest == nil }
        confirmExit()
        precondition(exitAlert?.buttons.last?.hasDestructiveAction == true)
        answerExit(.alertFirstButtonReturn)
        precondition(stage == .paused && !requestedExit && exitAlert == nil)
        confirmExit()
        answerExit(.alertSecondButtonReturn)
        waitFor("Explicitly closed class not reaped") { child == nil }
        precondition(requestedExit && stage == .stopping && live.terminationStatus == 0 && countdown == nil)
    }

    func checkExpiry() throws {
        applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
        waitFor("Missing short pause") { stage == .paused }
        waitFor("Resume remained enabled after expiry") { !resume.isEnabled }
        reopenClass()
        precondition(stage == .paused && !requestedExit)
        confirmExit()
        precondition(exitAlert != nil)
        try Data().write(to: Bundle.main.resourceURL!.appendingPathComponent("expired"), options: .withoutOverwriting)
        waitFor("Timed out class not reaped") { child == nil }
        precondition(stage == .stopping && countdown == nil && exitAlert == nil)
    }
}

signal(SIGPIPE, SIG_IGN)
try MainActor.assumeIsolated {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)
    let folder = URL(fileURLWithPath: CommandLine.arguments[1])
    try Launcher().checkRetry(folder)
    try Launcher.switchToPortable()
    try Launcher().checkOffline(folder)
    try Launcher().checkClassRecovery(folder)
    try Launcher().checkExpiry()
    print("TRIAL_RETRY_OK")
}
#else
#error("Compile this harness only as a TRIAL_UI_TEST")
#endif
