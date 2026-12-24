// Run the same Swift process driver against a signed, unpacked trial bundle inside a fresh home.
import Foundation

@main
struct CancelInspection {
    static func main() throws {
        signal(SIGPIPE, SIG_IGN)
        // Use a fresh private test directory with no symlink components. On
        // macOS, Foundation rewrites /private/tmp to /tmp, a symlink rejected
        // by the real launcher's no-follow check.
        guard CommandLine.arguments.count == 2, let home = ProcessInfo.processInfo.environment["HOME"],
              URL(fileURLWithPath:home).lastPathComponent.hasPrefix("ag-stub-"),
              ProcessInfo.processInfo.environment["CFFIXED_USER_HOME"] == home,
              FileManager.default.homeDirectoryForCurrentUser.path == home,
              try FileManager.default.contentsOfDirectory(atPath:home).isEmpty,
              ClassCache.accessible(home: URL(fileURLWithPath:home)) else { exit(2) }
        let cache = URL(fileURLWithPath:home).appendingPathComponent("Library/Caches")
        guard !FileManager.default.fileExists(atPath:cache.path) else { exit(2) }
        let assets = Materials(resources:URL(fileURLWithPath:CommandLine.arguments[1]))
        var states: [String] = []
        var child: ClassProcess!
        child = ClassProcess(onMessage: { item in
            states.append(item.event)
            if item.event == "class" { child.end() }
        }, onExit: { ok in
            guard ok, states == ["class", "finished"],
                  FileManager.default.fileExists(atPath:cache.path) else { exit(1) }
            print("Swift host · confirmed cancellation during preparation, no IDE installation or course data")
            exit(0)
        })
        try child.start(.signal,assets:assets)
        DispatchQueue.main.asyncAfter(deadline:.now()+25) { child.end(); exit(3) }
        dispatchMain()
    }
}
