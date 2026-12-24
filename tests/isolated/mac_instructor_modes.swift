// Compile with Preflight.swift, Instructor.swift, Session.swift and the fixture Reviewed.swift.
// The injected probe never launches the teacher service, touches Docker or opens a window.
import Foundation

@main @MainActor
struct MacInstructorModeTests {
    static func waitForChecks(_ model: Instructor) {
        let deadline = Date(timeIntervalSinceNow: 5)
        while model.checking && Date() < deadline {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.02))
        }
        precondition(!model.checking && !model.waiting && !model.running)
    }

    static func main() {
        let home = URL(fileURLWithPath: "/private/tmp").appendingPathComponent(UUID().uuidString)
        let root = home.appendingPathComponent("cache/ide")
        let releaseIDE = DispatchSemaphore(value: 0)
        let releaseBrowser = DispatchSemaphore(value: 0)
        let model = Instructor(home: home, preflight: { path, browser in
            precondition(path == root)
            let gate = browser ? releaseBrowser : releaseIDE
            precondition(gate.wait(timeout: .now() + 5) == .success)
            return [PreflightItem(key: "mac", label: "Mac", ok: browser,
                                  detail: browser ? "browser" : "ide", action: browser ? "" : "switch",
                                  suggestBrowser: !browser)]
        })

        // Change modes before the first result arrives. Never publish the stale IDE failure.
        model.inspect(installRoot: root)
        model.browserMode = true
        releaseIDE.signal()
        releaseBrowser.signal()
        waitForChecks(model)
        precondition(model.browserMode && model.available && model.items.first?.detail == "browser")

        // A passing browser check must not enable IDE submission, even for one render.
        model.browserMode = false
        precondition(!model.available && model.checking && model.items.isEmpty)
        releaseIDE.signal()
        waitForChecks(model)
        precondition(!model.available && model.items.first?.detail == "ide")
        precondition(model.status == "학생 IDE 사용 불가")

        // Freeze the selected mode while validating an explicit start request.
        model.inspect(start: true, installRoot: root)
        model.browserMode = true
        precondition(model.waiting && !model.browserMode)
        releaseIDE.signal()
        waitForChecks(model)
        precondition(!model.available && !FileManager.default.fileExists(atPath: home.path))
        print("PASS · mode changes discard stale results and cannot race a start request")
    }
}
