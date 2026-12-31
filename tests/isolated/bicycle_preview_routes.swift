// Only used by check_bicycle_launch.py. No page is sent to the desktop.
@MainActor
enum RecordingDesktop {
    static var paths = [String]()
    static var chromePresent = true
    static var reject = false
    static func open(_ url: URL) -> Bool {
        precondition(url.isFileURL && FileManager.default.isReadableFile(atPath: url.path))
        paths.append(url.path)
        precondition(url.fragment == nil)
        return !reject
    }
    static func open(_ urls: [URL], withApplicationAt browser: URL,
                     configuration: NSWorkspace.OpenConfiguration,
                     completionHandler: (NSRunningApplication?, Error?) -> Void) {
        precondition(browser.path == "/Applications/Google Chrome.app" && urls.count == 1)
        precondition(!configuration.addsToRecentItems)
        completionHandler(open(urls[0]) ? .current : nil, nil)
    }
}

MainActor.assumeIsolated {
    let lesson = Lesson()
    for mode in ["--sections", "--sections-check", "--workbook", "--workbook-check"] {
        let child = runner(mode)
        precondition(child.arguments == ["-IBS", resources.appendingPathComponent("entry.py").path, mode])
        precondition(child.executableURL == resources.appendingPathComponent("Engine/Python/bin/python3"))
    }
    lesson.start("--sections-desk-check") // Private control channel, never a launcher action.
    lesson.start("--workbook-desk-check")
    precondition(!lesson.busy && lesson.action.isEmpty)
    @MainActor func waitForOpen() {
        let deadline = Date(timeIntervalSinceNow: 15)
        while lesson.opening && Date() < deadline {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.01))
        }
        precondition(!lesson.busy && !lesson.opening)
    }
    lesson.busy = true
    lesson.start("--sections-check")
    lesson.show(.faculty)
    lesson.start("--sections")
    lesson.start("--workbook-check")
    lesson.show(.workbook)
    precondition(lesson.action.isEmpty)
    precondition(!lesson.opening && RecordingDesktop.paths.isEmpty)
    lesson.busy = false
    lesson.show(.faculty)
    precondition(lesson.opening)
    lesson.show(.student)
    lesson.start("--check")
    lesson.start("--sections")
    lesson.start("--workbook")
    lesson.select(.bicycle)
    precondition(lesson.track == .workbook)
    precondition(!lesson.busy)
    waitForOpen()
    if app.lastPathComponent == "missing.app" {
        precondition(lesson.stage == "FAIL-VERIFY" && RecordingDesktop.paths.isEmpty)
        print("Missing bundle refused before browser dispatch")
    } else {
        precondition(lesson.stage == "IDLE")
        lesson.show(.guide)
        waitForOpen()
        lesson.show(.student)
        waitForOpen()
        lesson.show(.classroom)
        waitForOpen()
        let expected = ["Faculty/START.html", "Guide.html", "Practice.html", "Python-Class.html"]
            .map { resources.appendingPathComponent($0).path }
        precondition(lesson.stage == "IDLE" && RecordingDesktop.paths == expected)
        RecordingDesktop.chromePresent = false
        lesson.show(.classroom)
        waitForOpen()
        precondition(lesson.issue == "CHROME" && RecordingDesktop.paths == expected)
        RecordingDesktop.chromePresent = true
        RecordingDesktop.reject = true
        lesson.show(.faculty)
        waitForOpen()
        precondition(lesson.issue == "BROWSER" && RecordingDesktop.paths == expected + [expected[0]])
        if FileManager.default.fileExists(atPath: resources.appendingPathComponent("Faculty/workshop.html").path) {
            RecordingDesktop.reject = false
            lesson.stage = "IDLE"
            lesson.show(.workbook)
            waitForOpen()
            precondition(lesson.stage == "IDLE")
            let shortcut = resources.appendingPathComponent("Open-workbook.html")
            precondition(RecordingDesktop.paths.last == shortcut.path)
            let html = try! String(contentsOf: shortcut, encoding: .utf8)
            precondition(html.contains("content=\"0; url=Faculty/workshop.html#class-example\""))
            precondition(html.contains("href=\"Faculty/workshop.html#class-example\""))
            precondition(html.contains("default-src 'none'") && !html.contains("<script"))
            print("Workbook URL and #class-example verified")
        }
        print("Faculty, guide, student and classroom routes verified. Busy, double click, missing Chrome and open failure handled")
    }
}
