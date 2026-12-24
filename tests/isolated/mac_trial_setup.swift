// Compiled together with Setup.swift in the temporary check process only.
// Views are never ordered on screen. No other app or screen is captured.
#if SETUP_UI_TEST
private extension SetupWindow {
    func capture(_ directory: URL, _ name: String) throws {
        let view = window.contentView!
        for (appearance, suffix) in [(NSAppearance.Name.aqua, "light"), (.darkAqua, "dark")] {
            window.appearance = NSAppearance(named: appearance)
            view.layoutSubtreeIfNeeded()
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.06))
            precondition(!window.isVisible)
            var occupied: [NSRect] = []
            for item in view.subviews where !item.isHidden && !(item is NSBox) {
                let rect = item.frame
                precondition(view.bounds.contains(rect) && !rect.isEmpty)
                precondition(!occupied.contains { $0.intersects(rect) }, "Overlapping views in \(name)")
                occupied.append(rect)
                if let label = item as? NSTextField, let cell = label.cell {
                    let need = cell.cellSize(forBounds: NSRect(x: 0, y: 0, width: rect.width, height: 300))
                    precondition(need.height <= rect.height + 1, "Clipped label in \(name)")
                }
            }
            guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { exit(42) }
            view.cacheDisplay(in: view.bounds, to: bitmap)
            guard let context = NSGraphicsContext(bitmapImageRep: bitmap) else { exit(43) }
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = context
            view.effectiveAppearance.performAsCurrentDrawingAppearance {
                NSColor.windowBackgroundColor.setFill()
                context.cgContext.setBlendMode(.destinationOver)
                context.cgContext.fill(CGRect(x: 0, y: 0, width: bitmap.pixelsWide, height: bitmap.pixelsHigh))
            }
            NSGraphicsContext.restoreGraphicsState()
            let file = directory.appendingPathComponent(name + "-" + suffix + ".png")
            try bitmap.representation(using: .png, properties: [:])!.write(to: file, options: .withoutOverwriting)
        }
    }

    func exercise(_ folder: URL, live: Bool) throws {
        build()
        render(.missing)
        precondition(!consent.isHidden && !primary.isEnabled)
        next()
        precondition(stage == .missing)
        consent.performClick(nil)
        precondition(primary.isEnabled)
        render(.missing)
        precondition(consent.state == .off && !primary.isEnabled)
        try capture(folder, "registration")
        render(.failed(.engine))
        precondition(!other.isHidden && other.title == "Docker 열기")
        try capture(folder, "docker")
        render(.failed(.grading))
        precondition(other.isHidden && detail.stringValue.contains("임시 폴더"))
        try capture(folder, "grading")
        render(.installing(.scoring))
        precondition(!windowShouldClose(window) && !close.isEnabled && primary.isHidden)
        precondition(applicationShouldTerminate(NSApp) == .terminateCancel)
        try capture(folder, "scoring")
        render(.existing)
        precondition(primary.title == "설치 폴더 보기")
        try capture(folder, "exists")
        if live {
            inspect()
            waitForFinish()
            precondition(stage == .ready)
        } else { render(.ready) }
        precondition(primary.isEnabled && consent.isHidden)
        try capture(folder, "ready")
        if live {
            primary.performClick(nil)
            precondition(busy && primary.isHidden)
            next()
            waitForFinish()
            precondition(stage == .done && windowShouldClose(window))
        } else { render(.done) }
        precondition(primary.title == "수업 시작" && other.title == "설치 폴더 보기")
        try capture(folder, "done")
    }

    func waitForFinish() {
        let until = ProcessInfo.processInfo.systemUptime + 600
        while (busy || stage == .inspecting) && ProcessInfo.processInfo.systemUptime < until {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.02))
        }
        if case let .failed(issue) = stage { print(issue); exit(45) }
    }
}

@main
struct SetupUI {
    @MainActor static func main() throws {
        let args = CommandLine.arguments
        let resources = URL(fileURLWithPath: args[1])
        let home = URL(fileURLWithPath: args[2])
        let folder = URL(fileURLWithPath: args[3])
        let live = args[4] == "live"
        if live {
            guard home.path.hasPrefix("/private/tmp/"), home.lastPathComponent == "ClickHome",
                  home != FileManager.default.homeDirectoryForCurrentUser else { exit(46) }
        }
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        app.applicationIconImage = NSImage(contentsOf: resources.appendingPathComponent("Class.icns"))
        let window = SetupWindow(engine: SetupEngine(resources: resources, home: home,
                                                      temporaryDirectory: home.deletingLastPathComponent()))
        try window.exercise(folder, live: live)
        print("UI_OK")
    }
}
#endif
