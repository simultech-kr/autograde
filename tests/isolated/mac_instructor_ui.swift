// Offscreen render of the native instructor window. No access to personal windows or desktop pixels.
import AppKit
import SwiftUI

@main @MainActor
struct ShowcaseInspection {
    static func main() throws {
        let options = Array(CommandLine.arguments.dropFirst(3))
        guard CommandLine.arguments.count >= 3,
              [[], ["--library"], ["--browser"], ["--library","--browser"]].contains(options)
        else { exit(2) }
        let previewLibrary = options.contains("--library")
        let resources = URL(fileURLWithPath: CommandLine.arguments[1])
        let out = URL(fileURLWithPath: CommandLine.arguments[2])
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        guard let icon = NSImage(contentsOf: resources.appendingPathComponent("Class.icns")) else { exit(2) }
        app.applicationIconImage = icon
        let home = URL(fileURLWithPath:"/private/tmp").appendingPathComponent("ag-ui-" + UUID().uuidString)
        let folder = home.appendingPathComponent("Library/Application Support/info.cbchoi.autograde.class")
        let saved = folder.appendingPathComponent("Assignments.aglibrary")
        try FileManager.default.createDirectory(at:home,withIntermediateDirectories:false,
                                                attributes:[.posixPermissions:0o700])
        defer { try? FileManager.default.removeItem(at:home) }
        let model = Instructor(home:home)
        precondition(!model.browserMode && !model.libraryEnabled && !model.hasLibraryFile)
        try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)
        try Data("synthetic".utf8).write(to:saved)
        model.refreshLibraryFile()
        precondition(model.hasLibraryFile && !model.libraryEnabled)
        let bridge = resources.appendingPathComponent("Classroom.py")
        let expectedArgs = ["python3.12", "-IBS", bridge.path, "signal"]
        precondition(ClassProcess.arguments(.signal, bridge:bridge, library:false) == expectedArgs)
        precondition(ClassProcess.arguments(.signal, bridge:bridge, library:true) == expectedArgs + ["--library"])
        precondition(ClassProcess.arguments(.signal, bridge:bridge, library:false, browser:true)
                     == expectedArgs + ["--browser"])
        precondition(ClassProcess.arguments(.signal, bridge:bridge, library:true, browser:true)
                     == expectedArgs + ["--library","--browser"])
        model.browserMode = true
        precondition(!model.libraryEnabled && model.totalPhases == 4)
        for (i, event) in ["class", "prepare", "grading"].enumerated() {
            model.receive(SessionMessage(event:event))
            precondition(model.phase == i + 1 && !model.stage.contains("IDE"))
        }
        precondition(!Instructor.remedy("runtime",browser:true).contains("IDE"))
        model.browserMode = false
        precondition(model.totalPhases == 5)
        try FileManager.default.removeItem(at:saved)
        try FileManager.default.createSymbolicLink(at:saved, withDestinationURL:bridge)
        model.refreshLibraryFile()
        precondition(!model.hasLibraryFile)
        try FileManager.default.removeItem(at:saved)
        model.refreshLibraryFile()
        precondition(!model.hasLibraryFile)
        model.libraryEnabled = true
        let notice = try JSONDecoder().decode(SessionMessage.self,from:Data(#"{"event":"library","count":3}"#.utf8))
        model.receive(notice)
        precondition(model.libraryCount == 3)
        model.receive(SessionMessage(event:"library",count:-1))
        precondition(model.libraryCount == 3)
        var quitReply: Bool?
        model.afterTermination = { quitReply = $0 }
        model.receive(SessionMessage(event:"libraryProblem"))
        precondition(!model.libraryIssue.isEmpty && quitReply == nil)
        model.receive(SessionMessage(event:"libraryBlocked"))
        precondition(!model.ending && quitReply == false && model.libraryIssue.contains("종료"))
        model.receive(SessionMessage(event:"library",count:0))
        precondition(model.libraryCount == 0 && model.libraryIssue.isEmpty)
        precondition(Instructor.remedy("library").contains("보관"))
        model.libraryEnabled = previewLibrary
        model.browserMode = options.contains("--browser")
        precondition(model.libraryEnabled == previewLibrary)
        if previewLibrary { try Data("synthetic".utf8).write(to:saved) }
        model.assets = Materials(resources: resources)
        let expected = Set(Course.allCases.map(\.filename))
        let catalog = try model.assets.catalog()
        precondition(catalog.path.hasSuffix("/Semester/instructor/START.html"))
        let students = resources.appendingPathComponent("Semester/student")
        let files = try FileManager.default.contentsOfDirectory(atPath: students.path)
        precondition(files.count == 10 && expected.isSubset(of: Set(files)))
        precondition(files.allSatisfy { $0.hasPrefix("Autograde-Python-") && $0.hasSuffix(".zip") })
        for course in Course.allCases {
            let sample = try model.assets.student(course)
            precondition(sample.count < 8 << 20 && sample.starts(with: [80,75,3,4]))
            let practice = try model.assets.practice(course)
            precondition(practice.lastPathComponent == course.slug + ".html")
        }
        for other in ["Teacher.zip", "IDE.zip", "../Teacher.zip", "Class.icns"] {
            precondition((try? model.assets.verified(other)) == nil)
        }
        _ = try ClassProcess.verifiedBridge(model.assets, library:false)
        if Reviewed.hashes["Library.py"] != nil {
            _ = try ClassProcess.verifiedBridge(model.assets, library:true)
            let broken = Materials(resources:home)
            try FileManager.default.copyItem(at:bridge,to:home.appendingPathComponent("Classroom.py"))
            try Data("tampered".utf8).write(to:home.appendingPathComponent("Library.py"))
            for enabled in [true,false] {
                precondition((try? ClassProcess.verifiedBridge(broken, library:enabled)) == nil)
            }
        } else {
            precondition((try? ClassProcess.verifiedBridge(model.assets, library:true)) == nil)
        }
        _ = try model.assets.verified("START.html")
        let fragment = String(repeating:"a", count:43)
        for value in ["https://school.invalid/#", "http://127.0.0.1:80/#", "http://127.0.0.1:70000/#",
                      "http://127.0.0.1:1234@school.invalid/#", "http://127.0.0.1:1234/#x"] {
            precondition(SessionMessage(event:"ready",url:value + fragment).portal == nil)
        }
        precondition(SessionMessage(event:"ready",url:"http://127.0.0.1:1234/#" + fragment).portal != nil)
        precondition(SessionMessage(event:"failure",url:"http://127.0.0.1:1234/#" + fragment).portal == nil)
        model.inspect(installRoot:home.appendingPathComponent("Library/Caches"))
        let deadline = Date(timeIntervalSinceNow:50)
        while model.checking && Date() < deadline {
            RunLoop.current.run(until:Date(timeIntervalSinceNow:0.1))
        }
        guard model.available else { print("Failed checks",model.required.map(\.key)); exit(3) }
        precondition(model.hasLibraryFile == previewLibrary)
        try FileManager.default.createDirectory(at: out, withIntermediateDirectories:false)
        for (appearance, name) in [(NSAppearance.Name.aqua,"light"),(.darkAqua,"dark")] {
            let window = NSWindow(contentRect: NSRect(x:0,y:0,width:890,height:665),
                                  styleMask: .borderless,backing:.buffered,defer:false)
            let view = NSHostingView(rootView: ClassView(model:model))
            window.appearance = NSAppearance(named:appearance)
            window.contentView = view
            window.setContentSize(NSSize(width:890,height:665))
            RunLoop.current.run(until:Date(timeIntervalSinceNow:0.4))
            view.layoutSubtreeIfNeeded()
            guard let rep = view.bitmapImageRepForCachingDisplay(in:view.bounds) else { exit(4) }
            view.cacheDisplay(in:view.bounds,to:rep)
            guard let data = rep.representation(using:.png, properties:[:]) else { exit(4) }
            try data.write(to:out.appendingPathComponent(name+".png"), options:.withoutOverwriting)
            print(name,rep.pixelsWide,rep.pixelsHigh)
        }
    }
}
