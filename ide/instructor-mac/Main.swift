import AppKit
import SwiftUI

@main
@MainActor
final class ClassApp: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var window: NSWindow!
    private let model = Instructor()
    private var quitting = false

    static func main() {
        signal(SIGPIPE, SIG_IGN)
        let app = NSApplication.shared
        let delegate = ClassApp()
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        let product = NSMenu()
        let action = menu.addItem(withTitle:"Autograde Class", action:nil, keyEquivalent:"")
        action.submenu = product
        product.addItem(withTitle:"Autograde Class 정보", action:#selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent:"")
        product.addItem(.separator())
        product.addItem(withTitle:"가리기", action:#selector(NSApplication.hide(_:)), keyEquivalent:"h")
        product.addItem(withTitle:"Autograde Class 종료", action:#selector(NSApplication.terminate(_:)), keyEquivalent:"q")
        NSApp.mainMenu = menu
        window = NSWindow(contentRect: NSRect(x:0,y:0,width:890,height:665),
                          styleMask:[.titled,.closable,.resizable,.miniaturizable],
                          backing:.buffered,defer:false)
        window.title = "Autograde Class"
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        window.delegate = self
        window.contentView = NSHostingView(rootView:ClassView(model:model))
        window.contentMinSize = NSSize(width:780,height:530)
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        model.afterTermination = { [weak self] ok in
            guard let self, self.quitting else { return }
            self.quitting = false
            NSApp.reply(toApplicationShouldTerminate:ok)
        }
        model.inspect()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
    }

    func applicationDidBecomeActive(_ notification: Notification) {
        model.refreshLibraryFile()
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard model.running else { return .terminateNow }
        if quitting { return .terminateLater }
        if !model.ending && !model.confirmEnd() { return .terminateCancel }
        guard model.running else { return .terminateNow }
        quitting = true
        model.requestEnd()
        return .terminateLater
    }
}
