import SwiftUI
import AppKit
import UniformTypeIdentifiers

@MainActor
final class Instructor: ObservableObject {
    @Published var course = Course.signal
    // Both paths grade inside the local classroom. Only the IDE path prepares a student seat.
    @Published private var browserSelected = false
    var browserMode: Bool {
        get { browserSelected }
        set {
            guard newValue != browserSelected, !waiting && !running else { return }
            browserSelected = newValue
            // Never reuse an IDE check for a browser class or vice versa. An in-flight
            // check will inspect the latest selection when it finishes.
            if !items.isEmpty {
                items = []
                if !checking { inspect(installRoot: inspectedRoot) }
            }
        }
    }
    var totalPhases: Int { browserMode ? 4 : 5 }
    @Published private(set) var items = [PreflightItem]()
    @Published private(set) var checking = false
    @Published private(set) var running = false
    @Published private(set) var ending = false
    @Published private(set) var stage = ""
    @Published private(set) var feedback = ""
    @Published private(set) var warning = ""
    @Published private(set) var waiting = false
    @Published private(set) var phase = 0
    @Published private(set) var portal: URL?
    // Never turn on persistence based on the presence of an older library.
    @Published var libraryEnabled = false
    @Published private(set) var hasLibraryFile = false
    @Published private(set) var libraryCount: Int?
    @Published private(set) var libraryIssue = ""
    private let libraryFile: URL
    private var inspectedRoot = Materials.installRoot
    private let preflight: (URL, Bool) -> [PreflightItem]
    var assets = Materials(resources: Bundle.main.resourceURL!)
    private var task: ClassProcess?
    var afterTermination: ((Bool) -> Void)?

    init(home: URL = FileManager.default.homeDirectoryForCurrentUser,
         preflight: @escaping (URL, Bool) -> [PreflightItem] = Preflight.check(installRoot:browser:)) {
        self.preflight = preflight
        libraryFile = home.appendingPathComponent("Library/Application Support/info.cbchoi.autograde.class/Assignments.aglibrary")
        refreshLibraryFile()
    }

    func refreshLibraryFile() {
        guard !running && !waiting else { return }
        // The bridge validates the private archive. The window needs no access to its contents.
        let file = try? FileManager.default.attributesOfItem(atPath: libraryFile.path)
        hasLibraryFile = file?[.type] as? FileAttributeType == .typeRegular &&
            libraryFile.resolvingSymlinksInPath().path == libraryFile.standardizedFileURL.path
    }

    func revealLibrary() {
        guard !running && !waiting else { return }
        refreshLibraryFile()
        if hasLibraryFile { NSWorkspace.shared.activateFileViewerSelecting([libraryFile]) }
    }

    var required: [PreflightItem] { items.filter { !$0.ok && $0.key != "chrome" } }
    var available: Bool { !items.isEmpty && required.isEmpty && !checking && !running }
    var status: String {
        if waiting { return "수업 시작 전 확인 중" }
        if checking { return "수업 환경 확인 중" }
        if ending { return "수업 종료 중" }
        if running { return portal == nil ? "수업 준비 중" : "수업 진행 중" }
        if required.count == 1 && required.first?.suggestBrowser == true { return "학생 IDE 사용 불가" }
        if !available { return "연습만 가능" }
        return "수업 준비 완료"
    }

    func inspect(start: Bool = false, installRoot: URL = Materials.installRoot) {
        guard !checking && !running else { return }
        inspectedRoot = installRoot
        let browser = browserMode
        let probe = preflight
        refreshLibraryFile()
        waiting = start
        checking = true
        feedback = ""
        warning = ""
        DispatchQueue.global(qos: .userInitiated).async {
            let checks = probe(installRoot, browser)
            DispatchQueue.main.async {
                self.checking = false
                self.waiting = false
                guard browser == self.browserMode else {
                    self.inspect(installRoot: installRoot)
                    return
                }
                self.items = checks
                if start && self.available { self.begin() }
            }
        }
    }

    private func begin() {
        guard available else { return }
        running = true
        ending = false
        waiting = false
        phase = 0
        libraryCount = nil
        libraryIssue = ""
        stage = "수업 파일을 확인합니다."
        let worker = ClassProcess(onMessage: { [weak self] in self?.receive($0) },
                                  onExit: { [weak self] in self?.exited($0) })
        task = worker
        do { try worker.start(course, assets: assets, library: libraryEnabled, browser: browserMode) }
        catch { warning = Self.remedy("package"); exited(false) }
    }

    func receive(_ item: SessionMessage) {
        switch item.event {
        case "class": phase = 1; stage = "교수자 자료를 검증합니다."
        case "install": phase = 2; stage = "처음 한 번만 학생 IDE를 설치합니다. 몇 분 정도 걸릴 수 있습니다."
        case "signature": phase = 2; stage = "설치한 IDE가 시연 버전과 일치하는지 확인합니다."
        case "prepare": phase = totalPhases - 2; stage = "이 수업에서만 쓸 Python 환경과 채점기를 준비합니다."
        case "grading": phase = totalPhases - 1; stage = "모의 학생 답안을 채점하고 성적표와 제출물을 대조합니다."
        case "library":
            guard libraryEnabled, let count = item.count, count >= 0 else { return }
            libraryCount = count
            libraryIssue = ""
        case "libraryProblem":
            if libraryIssue.isEmpty {
                libraryIssue = "내 과제를 보관하지 못했습니다. 저장 공간과 쓰기 권한을 확인하고 다시 저장하세요."
            }
        case "libraryBlocked":
            ending = false
            libraryIssue = "과제를 보관하지 못해 종료를 보류했습니다. 교수자 화면에서 등록 자료를 먼저 내려받고, 저장 공간과 권한을 확인한 뒤 수업 종료를 다시 누르세요."
            afterTermination?(false)
        case "ready":
            guard !ending else { return }
            guard let url = item.portal else { warning = Self.remedy("runtime", browser: browserMode); requestEnd(); return }
            phase = totalPhases
            portal = url
            openPortal()
        case "seatOpen":
            ending = false
            warning = "학생 IDE가 열려 있습니다. 학생 작업을 저장하고 ‘공용 실습 종료’를 마친 후 다시 종료하세요."
            afterTermination?(false)
        case "failure": warning = Self.remedy(item.kind, browser: browserMode)
        case "closing", "finished": ending = true; portal = nil
        default: break
        }
    }

    private func exited(_ ok: Bool) {
        task = nil
        running = false
        ending = false
        portal = nil
        stage = ""
        feedback = ""
        refreshLibraryFile()
        if ok {
            feedback = "임시 수업을 정리했습니다. 다운로드한 자료와 클립보드는 직접 정리하세요."
        } else if warning.isEmpty {
            warning = Self.remedy("runtime", browser: browserMode)
        }
        libraryIssue = ""
        libraryCount = nil
        afterTermination?(ok)
    }

    static func remedy(_ kind: String?, browser: Bool = false) -> String {
        switch kind {
        case "cache": return "설치 폴더의 소유자와 쓰기 권한을 확인하세요. 다른 Mac 계정의 폴더는 사용할 수 없습니다."
        case "library": return "보관 파일을 열 수 없습니다. 파일을 지우지 말고 접근 권한을 확인하세요. ‘내 과제 이어 쓰기’를 끄면 임시 수업을 시작할 수 있습니다."
        case "busy": return "이 계정에 이미 수업이 열려 있습니다. 기존 수업을 종료한 뒤 다시 시작하세요."
        case "ide": return "기존 IDE를 검증하지 못해 그대로 두었습니다. 담당자에게 해당 설치본의 확인을 요청하세요."
        case "package": return "앱 구성 파일이 없거나 변경됐습니다. 배포 담당자가 제공한 원본 ZIP을 새 폴더에 풀어 주세요."
        case "python": return "Apple Silicon용 Python 3.12 설치 후 다시 점검하세요."
        case "prepare", "image", "timeout":
            return "채점 준비에 실패했습니다. Docker Desktop과 이미지 저장소, 여유 공간을 확인한 후 다시 점검하세요."
        case "seatCleanup", "finish":
            if browser { return "임시 수업 정리를 확인할 수 없습니다. 수업 탭을 닫고 담당자에게 시연 폴더 확인을 요청하세요." }
            return "종료 후 정리를 확인할 수 없습니다. 좌석을 넘기지 말고 학생 IDE와 시연 폴더의 상태를 확인하세요."
        default:
            if browser { return "시연이 중단됐습니다. 수업 탭을 닫고 수업 환경을 다시 점검하세요." }
            return "시연이 예기치 않게 중단됐습니다. 학생 IDE가 종료됐는지 확인하고 환경을 다시 점검하세요."
        }
    }

    func confirmEnd() -> Bool {
        let alert = NSAlert()
        alert.messageText = portal == nil ? "수업 준비를 중단할까요?" : "임시 수업을 종료할까요?"
        if portal == nil {
            alert.informativeText = "진행 중인 단계가 끝나면 임시 수업 폴더를 정리합니다."
                + (browserMode ? "" : " 이미 설치한 학생 IDE는 유지됩니다.")
        } else {
            let message = libraryEnabled
                ? "교수자 화면에서 편집 중인 과제를 먼저 저장하세요. 저장한 내 과제와 정답은 이 Mac에 남습니다."
                : "이번 수업에서 만든 과제는 삭제됩니다. 필요한 과제는 교수자 화면에서 먼저 저장한 뒤 등록 자료를 내려받으세요."
            alert.informativeText = message + "\n학생 제출물과 성적은 삭제됩니다. 필요한 자료를 내려받고 브라우저 탭을 닫으세요."
        }
        alert.addButton(withTitle: "돌아가기")
        alert.addButton(withTitle: portal == nil ? "준비 중단" : "수업 종료").hasDestructiveAction = true
        return alert.runModal() == .alertSecondButtonReturn
    }

    func requestEnd() {
        guard running && !ending else { return }
        ending = true
        if warning.hasPrefix("학생 IDE") { warning = "" }
        task?.end()
    }

    func openPortal() {
        guard let url = portal, running && !ending else { return }
        if !NSWorkspace.shared.open(url) { warning = "기본 브라우저가 열리지 않았습니다. 브라우저를 확인하고 ‘교수자 화면 열기’를 다시 누르세요." }
    }

    enum Page { case guide, practice, catalog }

    func openOffline(_ choice: Page) {
        do {
            let page: URL
            switch choice {
            case .guide: page = try assets.verified("START.html")
            case .practice: page = try assets.practice(course)
            case .catalog: page = try assets.catalog()
            }
            let workspace = NSWorkspace.shared
            if let chrome = Preflight.chromeApplication {
                workspace.open([page], withApplicationAt: chrome, configuration: .init()) { _, error in
                    if error != nil {
                        DispatchQueue.main.async { self.warning = "Chrome에서 열 수 없습니다. 브라우저 설치 상태를 확인하세요." }
                    }
                }
            } else if !workspace.open(page) {
                warning = "HTML 파일을 열 기본 브라우저를 설정하세요."
            }
        } catch { warning = Self.remedy("package") }
    }

    func saveStudent() {
        let selection = course
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.zip]
        panel.nameFieldStringValue = selection.filename
        panel.title = "학생용 연습 파일 저장"
        panel.message = "\(selection.title) 과제 한 개의 시작 코드와 공개 예제를 담습니다. 새로운 이름으로 저장하세요."
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            let bytes = try assets.student(selection)
            try bytes.write(to: url, options: .withoutOverwriting)
            feedback = "\(selection.topic) 실습의 학생용 ZIP을 저장했습니다."
            NSWorkspace.shared.activateFileViewerSelecting([url])
        } catch is AssetError { warning = Self.remedy("package") }
        catch { warning = "파일을 저장할 수 없습니다. 기존 파일을 덮어쓰지 않도록 다른 이름이나 폴더를 선택하세요." }
    }
}
