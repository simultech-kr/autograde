import AppKit
import SwiftUI

let app = Bundle.main.bundleURL
let resources = app.appendingPathComponent("Contents/Resources")
let messages = [
    "VERIFY": "앱에 들어 있는 실행 파일과 실습 자료를 확인하고 있습니다.",
    "ENGINE": "이 Mac의 Docker에서 Python 채점기를 확인하고 있습니다.",
    "FILES": "채점기가 답안 파일을 읽을 수 있는지 정답과 오답을 각각 5개 항목으로 채점하고 있습니다.",
    "PORTAL": "이 Mac에 모의 분반과 임시 HTTPS 포털을 만들고 있습니다.",
    "BROWSER": "Chrome에서 교수자와 학생 두 명의 화면을 열고 있습니다.",
    "AUTHOR": "교수자 화면에서 예제 과제와 채점 기준을 검증하고 있습니다.",
    "SAVE": "학생 A의 코드를 저장하고 다시 로그인해 불러오고 있습니다.",
    "FIRST": "첫 제출을 채점하고 학생에게 보이는 힌트를 확인하고 있습니다.",
    "PREVIEW": "교수자용 ZIP에서 실습 세 문제의 내용과 배점 합계 300점을 확인하고 있습니다.",
    "CHECKDRAFT": "선택한 세 문제를 비공개 초안으로 저장하고 학생에게 보이지 않는지 확인합니다.",
    "CHECKGRADE": "모의 분반에서 과제를 검증한 뒤 학생의 제출을 위해 공개합니다.",
    "CHECKCOPY": "이전 과제를 새 분반의 비공개 초안으로 복사하고 있습니다.",
    "CHECKPUBLISH": "연습 문제를 검증하고 02분반에 공개하고 있습니다.",
    "CHECKRESTORE": "학생의 코드를 자동 저장하고 새로고침 후 복원합니다. 제출 횟수도 확인하고 있습니다.",
    "CHECKRETRY": "첫 제출과 재제출을 채점하고 이전 최고점과 비교하고 있습니다.",
    "CHECKRESULTS": "교수자 화면에서 바뀐 코드 한 줄과 점수 변화를 확인하고 있습니다.",
    "RETRY": "수정한 코드를 재제출하고 두 학생의 결과를 대조하고 있습니다.",
    "READY": "Chrome에서 교수자와 학생 두 명의 창을 오갈 수 있습니다.",
    "CLEAN": "임시 포털과 실습 파일을 정리하고 있습니다.",
    "QUIT": "Chrome 수업 창을 닫고 있습니다. 정리가 끝날 때까지 기다려 주세요.",
    "PASSED": "복원한 코드로 60점, 수정 후 100점, 이전 최고 60점을 확인했습니다. 학생 B는 미제출 상태입니다.",
    "CLOSED": "임시 수업과 기록을 정리했습니다. 다시 시작하면 새 수업이 열립니다.",
    "INSTALLED": "정답 100점과 오답 0점을 확인했습니다. 수업 점검에서 과제 공개와 학생 제출도 확인해 보세요."
]
let sectionMessages = [
    "PASSED": "자동 저장한 코드를 복원했습니다. 첫 제출 60점, 재제출 100점, 이전 최고점 60점과 코드 비교를 확인했습니다.",
    "PORTAL": "이 Mac에 01분반과 02분반을 만들고 있습니다.",
    "BROWSER": "Chrome에서 수업 진행 창을 열고 있습니다.",
    "READY": "수업 진행 창에서 01분반 과제를 02분반으로 가져오세요. 학생이 제출하면 최근 점수와 이전 최고점을 확인할 수 있습니다.",
    "CLOSED": "두 분반의 임시 수업과 제출 기록을 정리했습니다. 복사한 코드는 클립보드에 남을 수 있습니다."
]
let workbookMessages = [
    "IDLE": "교수자 화면에서 문제를 고르거나 ZIP을 가져오세요. 공개 후 학생으로 전환해 제출할 수 있습니다.",
    "BROWSER": "Chrome에서 임시 수업 창을 열고 있습니다.",
    "READY": "교수자 화면에서 비공개 초안을 검증하고 ‘브라우저 + IDE’로 공개하세요. 수업 전환 창에서 과제를 고르고 학생 A·B로 제출하거나 학기 정산을 열 수 있습니다.",
    "CHECKRESULTS": "기본 세 문제의 첫 제출과 재제출을 채점하고 이전 최고점과 비교합니다.",
    "PASSED": "기본 세 문제에서 첫 제출 60점, 재제출 100점, 이전 최고점 60점을 확인했습니다. 직접 만든 과제는 초안에서 검증하세요.",
    "CLOSED": "임시 분반과 초안, 제출 기록을 정리했습니다. 직접 저장한 파일과 클립보드는 따로 정리하세요."
]
let remedies = [
    "PREVIEW": "수업 묶음을 읽지 못했습니다. 원본 앱에서 묶음 점검을 다시 실행하세요.",
    "CHECKDRAFT": "초안 저장과 공개 범위를 확인하지 못했습니다. 남은 저장 공간을 확인하고 묶음 점검을 다시 실행하세요.",
    "CHECKGRADE": "모의 과제 검증이나 공개가 중단됐습니다. Docker Desktop을 확인한 후 묶음 점검을 다시 실행하세요.",
    "CHECKCOPY": "이전 분반의 과제를 가져오지 못했습니다. 분반 수업을 다시 점검하세요.",
    "CHECKPUBLISH": "과제를 검증하거나 공개하지 못했습니다. Docker 실행 상태를 확인한 뒤 다시 점검하세요.",
    "CHECKRESTORE": "자동 저장한 풀이의 복원을 확인하지 못했습니다. 저장 공간을 확인한 뒤 분반 수업을 다시 점검하세요.",
    "CHECKRETRY": "두 번의 제출과 채점 결과를 대조하지 못했습니다. Docker 실행 상태를 확인한 뒤 다시 점검하세요.",
    "CHECKRESULTS": "교수자 화면에서 코드와 점수 비교를 확인하지 못했습니다. 분반 수업을 다시 점검하세요.",
    "CANCEL": "작업을 중단했습니다. 등록된 채점기는 유지됩니다. 수업 점검을 다시 실행하세요.",
    "BUSY": "같은 앱에서 다른 점검이나 수업이 열려 있습니다. 기존 창을 확인한 뒤 다시 시도하세요.",
    "WORKSPACE": "Docker에서 임시 답안 폴더를 읽지 못했습니다. 파일 공유 설정을 전산 담당자와 확인한 뒤 다시 점검하세요. 아래 코드 연습은 바로 사용할 수 있습니다.",
    "VERIFY": "파일이 바뀌었거나 일부가 빠졌습니다. 원본 ZIP을 새 폴더에 다시 풀어 주세요.",
    "RUNTIME": "내장 실행 파일을 열 수 없습니다. Apple Silicon과 macOS 15 이상인지 확인하세요.",
    "LOCATION": "앱을 경로에 콜론이 없는 폴더로 옮기세요.",
    "MISSING": "이 Mac에 수업용 Python 채점기가 없습니다. 아래에서 한 번만 준비하세요.",
    "DOCKER": "Docker Desktop을 응용 프로그램에 설치하고 실행한 뒤 다시 시도하세요.",
    "ENGINE": "Docker Desktop의 실행 상태와 이 Mac의 로컬 연결을 확인하세요.",
    "PLATFORM": "Apple Silicon Mac의 Linux ARM64 Docker 엔진을 선택하세요.",
    "REMOTE": "원격 Docker 연결이 선택되어 있습니다. 이 Mac에서 실행 중인 Docker Desktop을 선택하세요.",
    "SPACE": "임시 폴더에 쓸 수 있는지와 디스크 여유 공간을 확인하세요.",
    "CONFLICT": "같은 이름의 채점 이미지가 다릅니다. 기존 이미지를 보존하고 담당자에게 문의하세요.",
    "PROBE": "채점기 실행 시험에 실패했습니다. Docker의 CPU와 메모리 설정을 확인하세요.",
    "STORE": "오프라인 준비에는 containerd 이미지 저장소가 필요합니다. 전산 담당자에게 문의하세요.",
    "LOAD": "채점기를 가져오지 못했습니다. 여유 공간을 확인한 뒤 수업 점검을 다시 실행하세요.",
    "GRADER": "기준 답안의 채점 결과나 채점기 파일을 확인하지 못했습니다. Docker를 확인하고 원본 ZIP에서 다시 점검하세요.",
    "CHROME": "응용 프로그램 폴더에 Google Chrome을 설치한 뒤 다시 시도하세요.",
    "PORTAL": "임시 포털이 열리지 않았습니다. 날짜와 시간, 남은 디스크 공간을 확인하세요.",
    "BROWSER": "Chrome에서 수업 창이 열리지 않았습니다. Chrome을 업데이트한 뒤 다시 점검하세요.",
    "AUTHOR": "과제 검증이나 공개가 중단됐습니다. Docker 실행 상태를 확인하고 다시 점검하세요.",
    "SAVE": "코드 저장이나 복원을 확인하지 못했습니다. 새 수업에서 점검을 다시 실행하세요.",
    "FIRST": "첫 채점 확인이 중단됐습니다. Docker Desktop이 계속 실행 중인지 확인하세요.",
    "RETRY": "재제출 결과를 확인하지 못했습니다. Docker 사용량을 확인하고 다시 점검하세요.",
    "CLEAN": "임시 수업 정리를 확인하지 못했습니다. 담당자에게 문의하세요.",
    "CLEANUP": "임시 수업 파일이 남았습니다. 담당자에게 문의하세요.",
    "READY": "수업 창의 연결이 끊겼습니다. 새 수업을 열기 전에 점검을 실행하세요."
]

func verified() -> Bool {
    let check = Process()
    check.executableURL = URL(fileURLWithPath: "/usr/bin/codesign")
    check.arguments = ["--verify", "--strict", app.path]
    check.standardOutput = FileHandle.nullDevice
    check.standardError = FileHandle.nullDevice
    do { try check.run(); check.waitUntilExit(); return check.terminationStatus == 0 }
    catch { return false }
}

func runner(_ mode: String) -> Process {
    let p = Process()
    p.executableURL = resources.appendingPathComponent("Engine/Python/bin/python3")
    p.currentDirectoryURL = resources
    p.arguments = ["-IBS", resources.appendingPathComponent("entry.py").path, mode]
    p.environment = [
        "HOME": NSHomeDirectory(), "TMPDIR": NSTemporaryDirectory(),
        "LANG": "en_US.UTF-8", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"
    ]
    p.standardError = FileHandle.nullDevice
    return p
}

// QA uses the same signed bundle and interpreter as the window. No arbitrary commands.
let cli = Array(CommandLine.arguments.dropFirst())
if cli.count == 1 && ["--verify", "--check", "--desk-check", "--sections-check", "--workbook-check"].contains(cli[0]) {
    guard verified() else { print("FAIL-VERIFY"); exit(1) }
    if cli[0] == "--verify" { print("VERIFIED"); exit(0) }
    let process = runner(cli[0])
    do { try process.run(); process.waitUntilExit(); exit(process.terminationStatus) }
    catch { print("FAIL-RUNTIME"); exit(1) }
}

enum PreviewPage: String {
    case classroom = "Python-Class.html"
    case faculty = "Faculty/START.html"
    // Launch Services drops fragments from local file URLs. Let Chrome
    // resolve the example fragment after opening the signed local shortcut.
    case workbook = "Open-workbook.html"
    case guide = "Guide.html"
    case student = "Practice.html"
    case brief = "QuizBrief.html"
    case notices = "Notices.html"

    var reference: Bool { self == .brief || self == .notices }
}

// These two files were added together in the compact 1.13 distribution.
// Presence controls visibility only. Opening still requires signature verification.
func hasReferencePages(in directory: URL) -> Bool {
    [PreviewPage.brief, .notices].allSatisfy { page in
        let url = directory.appendingPathComponent(page.rawValue)
        guard let metadata = try? url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]) else { return false }
        return metadata.isRegularFile == true && metadata.isSymbolicLink == false
    }
}

enum LessonTrack { case workbook, bicycle }

@MainActor
final class Lesson: ObservableObject {
    @Published var stage = "IDLE"
    @Published var action = ""
    @Published var busy = false
    @Published var opening = false
    @Published var referenceError: String?
    @Published var finish = false
    @Published var install = false
    @Published private var selection = LessonTrack.workbook
    private var pipe: Pipe?
    var finished: (() -> Void)?
    let hasReferences = hasReferencePages(in: resources)
    var releaseName: String {
        let version = Bundle(url: app)?.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        return version?.split(separator: ".").prefix(2).joined(separator: ".") ?? (hasReferences ? "1.13" : "1.12")
    }
    var canRead: Bool {
        hasReferences && !opening && issue != "VERIFY" && (!busy || (interactive && ready))
    }

    var issue: String? { stage.hasPrefix("FAIL-") ? String(stage.dropFirst(5)) : nil }
    var ready: Bool { stage == "READY" }
    var sections: Bool { action == "--sections" }
    var checkingSections: Bool { action == "--sections-check" }
    var workbook: Bool { action == "--workbook" }
    var checkingWorkbook: Bool { action == "--workbook-check" }
    var track: LessonTrack {
        if workbook || checkingWorkbook { return .workbook }
        if sections || checkingSections || action == "--live" || action == "--check" { return .bicycle }
        return selection
    }
    func select(_ next: LessonTrack) {
        guard !busy, !opening, track != next else { return }
        selection = next
        action = ""
        if issue != "VERIFY" { stage = "IDLE" }
    }
    var retryMode: String {
        if track == .workbook { return "--workbook-check" }
        return (sections || checkingSections) ? "--sections-check" : "--check"
    }
    var interactive: Bool { action == "--live" || sections || workbook }
    var guideTitle: String {
        sections ? "수업 진행 창 보기" : "수업 전환 창 보기"
    }
    var exitNotice: String {
        if track == .workbook {
            return "수업 창을 닫고 임시 분반의 초안과 학생 코드, 점수를 삭제합니다. 직접 저장한 파일과 오프라인 시연 탭은 따로 정리하세요."
        }
        return sections
            ? "두 분반의 창을 닫고 임시 코드와 점수를 삭제합니다. 복사한 코드는 클립보드에 남을 수 있습니다."
            : "수업 창을 닫고 임시 코드와 점수, 받은 파일을 삭제합니다. 필요한 파일은 다른 곳에 보관하세요."
    }
    var description: String {
        if track == .workbook {
            if workbook && stage == "PREVIEW" { return "수업 전환 창에서 교수자와 학생 역할을 선택할 수 있습니다." }
            if workbook && issue == "PREVIEW" { return "수업 전환 창을 준비하지 못했습니다. Chrome을 확인하고 묶음 점검 후 다시 시작하세요." }
            if let detail = workbookMessages[stage] { return detail }
            if issue == "CHECKRESULTS" { return "점수 변화를 확인하지 못했습니다. Docker Desktop을 확인하고 묶음 점검을 다시 실행하세요." }
            if issue == "WORKSPACE" { return "Docker에서 임시 답안 폴더를 읽지 못했습니다. 파일 공유 설정을 확인하세요. 아래의 수업 묶음 만들기는 계속 사용할 수 있습니다." }
        }
        if let code = issue { return remedies[code] ?? "점검을 다시 실행하세요. 반복되면 담당자에게 문의하세요." }
        if sections || checkingSections, let detail = sectionMessages[stage] { return detail }
        return messages[stage] ?? "Chrome과 Docker Desktop을 준비하세요. 점검하면 모의 학생이 자동으로 실습을 진행합니다."
    }
    var heading: String {
        if issue != nil { return issue == "MISSING" ? "채점기 준비 필요" : "확인이 필요합니다" }
        if track == .workbook {
            switch stage {
            case "IDLE": return "모의 분반에서 수업하기"
            case "READY": return "퀴즈 실습 진행 중"
            case "PASSED": return "묶음 점검 통과"
            case "CLEAN", "QUIT": return "임시 수업 정리 중"
            default:
                if checkingWorkbook { return "묶음 점검 중" }
                if workbook && stage != "CLOSED" { return "퀴즈 실습 준비 중" }
            }
        }
        switch stage {
        case "READY": return sections ? "02분반 수업 진행 중" : "수업 진행 중"
        case "PASSED": return checkingSections ? "분반 점검 통과" : "수업 점검 통과"
        case "CLOSED": return "수업 종료"
        case "INSTALLED": return "채점기 준비 완료"
        case "IDLE": return "이 Mac에서 모의 수업 열기"
        default:
            if checkingSections { return "분반 점검 중" }
            if sections { return stage == "CLEAN" || stage == "QUIT" ? "분반 수업 종료 중" : "분반 수업 준비 중" }
            return action == "--check" ? "수업 점검 중" : "잠시만 기다려 주세요"
        }
    }
    func send(_ event: String) {
        try? pipe?.fileHandleForWriting.write(contentsOf: Data((event + "\n").utf8))
    }
    func stop() { stage = "QUIT"; send("finish") }
    func start(_ mode: String) {
        guard !busy, !opening, ["--live", "--sections", "--check", "--sections-check",
                                "--workbook", "--workbook-check", "--install"].contains(mode) else { return }
        selection = track
        busy = true
        action = mode
        stage = "VERIFY"
        let input = Pipe()
        pipe = input
        DispatchQueue.global(qos: .userInitiated).async {
            guard verified() else {
                DispatchQueue.main.async { self.ended("FAIL-VERIFY") }
                return
            }
            let p = runner(mode)
            let output = Pipe()
            p.standardInput = input
            p.standardOutput = output
            do { try p.run() }
            catch { DispatchQueue.main.async { self.ended("FAIL-RUNTIME") }; return }
            var buffer = Data()
            var last = "FAIL-RUNTIME"
            while true {
                let part = output.fileHandleForReading.availableData
                if part.isEmpty { break }
                buffer.append(part)
                while let i = buffer.firstIndex(of: 10) {
                    let word = String(decoding: buffer[..<i], as: UTF8.self)
                    buffer.removeSubrange(...i)
                    if messages[word] != nil {
                        last = word
                        DispatchQueue.main.async { if self.stage != "QUIT" { self.stage = word } }
                    } else if word.hasPrefix("FAIL-") && remedies[String(word.dropFirst(5))] != nil {
                        last = word
                    }
                }
                if buffer.count > 1024 { buffer.removeAll() }
            }
            p.waitUntilExit()
            let ok = p.terminationStatus == 0 && ["PASSED","CLOSED","INSTALLED"].contains(last)
            let result = ok || last.hasPrefix("FAIL-") ? last : "FAIL-" + last
            DispatchQueue.main.async { self.ended(result) }
        }
    }
    private func ended(_ result: String) {
        pipe = nil
        stage = result
        busy = false
        finished?()
    }
    private func previewFinished(_ page: PreviewPage, failure: String? = nil) {
        opening = false
        guard let code = failure else { return }
        if page.reference {
            // A separate offline tab must never replace the live session state
            // or deprive the presenter of the finish and cleanup controls.
            referenceError = page == .notices && code == "BROWSER"
                ? "기본 브라우저에서 구성품 고지를 열 수 없습니다. HTML 파일의 기본 앱을 확인하세요."
                : remedies[code]
        } else {
            stage = "FAIL-" + code
        }
    }
    func show(_ page: PreviewPage) {
        guard page.reference ? canRead : (!opening && !busy) else { return }
        opening = true
        referenceError = nil
        DispatchQueue.global(qos: .userInitiated).async {
            let valid = verified()
            DispatchQueue.main.async {
                guard valid, !page.reference || hasReferencePages(in: resources) else {
                    self.previewFinished(page, failure: "VERIFY")
                    return
                }
                let url = resources.appendingPathComponent(page.rawValue)
                if page == .guide || page == .notices {
                    self.previewFinished(page, failure: NSWorkspace.shared.open(url) ? nil : "BROWSER")
                    return
                }
                let chrome = URL(fileURLWithPath: "/Applications/Google Chrome.app")
                guard FileManager.default.fileExists(atPath: chrome.path) else {
                    self.previewFinished(page, failure: "CHROME")
                    return
                }
                let configuration = NSWorkspace.OpenConfiguration()
                configuration.addsToRecentItems = false
                NSWorkspace.shared.open([url], withApplicationAt: chrome,
                                        configuration: configuration) { application, error in
                    let failed = error != nil || application == nil
                    DispatchQueue.main.async {
                        self.previewFinished(page, failure: failed ? "BROWSER" : nil)
                    }
                }
            }
        }
    }
}

struct PrimaryAction: ButtonStyle {
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(size: 14, weight: .semibold))
            .foregroundStyle(.white).padding(.horizontal, 18).frame(height: 37)
            .background(Color(red: 0.07, green: 0.32, blue: 0.69),
                        in: RoundedRectangle(cornerRadius: 9))
            .opacity(enabled ? (configuration.isPressed ? 0.7 : 1) : 0.5)
            .contentShape(Rectangle())
    }
}

struct LessonAction: ButtonStyle {
    @Environment(\.isEnabled) private var enabled
    var start = false
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.system(size: 14, weight: .semibold))
            .foregroundStyle(start ? Color.white : Color.primary)
            .frame(width: start ? 122 : 88, height: 35)
            .background(start ? Color(red: 0.07, green: 0.32, blue: 0.69) : Color.primary.opacity(0.075),
                        in: RoundedRectangle(cornerRadius: 9))
            .opacity(enabled ? (configuration.isPressed ? 0.7 : 1) : 0.5)
            .contentShape(Rectangle())
    }
}

struct Welcome: View {
    @ObservedObject var lesson: Lesson
    @Environment(\.colorScheme) private var theme
    var blue: Color {theme == .light ? Color(red: 0.07, green: 0.32, blue: 0.69) : Color(red: 0.51, green: 0.76, blue: 1)}
    var badge: Color { lesson.issue != nil ? .orange : (lesson.stage == "PASSED" || lesson.ready ? .green : blue) }
    var canStart: Bool { !lesson.busy && lesson.issue == nil }
    var pack: Bool { lesson.track == .workbook }

    @ViewBuilder var offline: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack {
                Text(pack ? "오프라인 연습 자료 만들기" : "인터넷 없이 시연하기").font(.system(size: 16, weight: .semibold))
                Spacer()
                Text("Chrome만 사용").foregroundStyle(blue).fontWeight(.medium)
            }
            Text(pack ? "학생 화면에서 미리 풀어 보고 연습장과 교수자용 ZIP을 따로 받으세요." :
                    "수업 흐름은 여섯 장면으로 살펴보고, 빠른 시연에서는 코드를 직접 고칠 수 있습니다.")
            HStack(spacing: 12) {
                if pack {
                    Button { lesson.show(.workbook) } label: {
                        Label("수업 묶음 만들기", systemImage: "square.stack.3d.up")
                    }.controlSize(.large)
                    .accessibilityHint("점수 조건을 고르고 학생용 연습장과 교수자용 등록 자료를 만듭니다.")
                    Text("정답이 포함된 교수자용 ZIP은 공유하지 마세요.").foregroundStyle(.secondary)
                } else {
                    Button { lesson.show(.classroom) } label: {
                        Label("수업 흐름 보기", systemImage: "rectangle.stack")
                    }.buttonStyle(PrimaryAction())
                    .accessibilityHint("수강 확인부터 자동 저장과 코드 비교까지 기록한 여섯 장면을 Chrome에서 엽니다.")
                    Button { lesson.show(.faculty) } label: {
                        Label("빠른 시연 열기", systemImage: "play.fill")
                    }.controlSize(.large)
                    Text("교수자 전용 · 정답 포함").foregroundStyle(.secondary)
                }
                if lesson.opening { ProgressView().controlSize(.small) }
            }
            .disabled(lesson.opening || lesson.issue == "VERIFY")
        }
        .padding(17).background(blue.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
    }

    @ViewBuilder var startChoices: some View {
        if pack {
            HStack {
                Label("교수자 · 학생 A · 학생 B", systemImage: "person.2")
                Spacer()
                Button("묶음 점검") { lesson.start("--workbook-check") }
                    .buttonStyle(LessonAction())
                    .help("별도 시험 분반에서 기본 세 문제의 비공개 저장, 검증, 공개와 제출·재제출을 자동 점검합니다.")
                Button("묶음 등록 시작") { lesson.start("--workbook") }
                    .buttonStyle(LessonAction(start: true))
                    .accessibilityHint("수업 전환 창을 엽니다. 교수자로 실습을 출제하고 학생 두 명의 제출 결과를 확인합니다. 최대 30분입니다.")
            }
        } else {
            HStack {
                Label("새 과제 출제 · 두 학생의 결과 확인", systemImage: "person.2")
                Spacer()
                Button("수업 점검") { lesson.start("--check") }
                    .buttonStyle(LessonAction())
                    .help("과제 공개와 두 학생의 제출 상태를 자동으로 점검합니다.")
                Button("수업 시작") { lesson.start("--live") }
                    .buttonStyle(LessonAction(start: true))
                    .accessibilityHint("학생 두 명과 새 과제를 준비하는 수업을 시작합니다. 최대 45분입니다.")
            }.controlSize(.large)
            Divider()
            HStack {
                Label("과제 복사 · 자동 저장 · 코드 비교", systemImage: "square.on.square")
                Spacer()
                Button("분반 점검") { lesson.start("--sections-check") }
                    .buttonStyle(LessonAction())
                    .help("분반 간 과제 복사와 자동 저장, 복원, 두 번의 제출과 점수 비교를 자동으로 점검합니다.")
                Button("분반 수업 시작") { lesson.start("--sections") }
                    .buttonStyle(LessonAction(start: true))
                    .accessibilityHint("과제를 다른 분반으로 복사하고 학생 한 명의 재제출 결과를 비교합니다. 최대 30분입니다.")
            }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 13) {
            HStack {
                Label("Autograde", systemImage: "chevron.left.forwardslash.chevron.right")
                    .font(.system(size: 19, weight: .bold)).foregroundStyle(blue)
                Spacer()
                if lesson.hasReferences {
                    Text("Python 입문 수업  ·  \(lesson.releaseName)").foregroundStyle(.secondary)
                    Spacer()
                    HStack(spacing: 10) {
                        Button { lesson.show(.brief) } label: {
                            Label("5분 시연 안내", systemImage: "book")
                        }
                        .help("교수자용 퀴즈 풀이 예시가 포함됩니다. 학생과 화면을 공유하기 전에 닫아 주세요.")
                        Button("구성품 고지") { lesson.show(.notices) }
                            .help("이 앱에 사용한 소프트웨어의 고지문을 기본 브라우저에서 엽니다.")
                    }
                    .disabled(!lesson.canRead)
                } else {
                    Text("Python 입문 수업    /    교수자 시연    ·    \(lesson.releaseName)").foregroundStyle(.secondary)
                }
            }
            Picker("실습 선택", selection: Binding(get: { lesson.track }, set: { lesson.select($0) })) {
                Text("수업 묶음").tag(LessonTrack.workbook)
                Text("기본·분반 수업").tag(LessonTrack.bicycle)
            }
            .labelsHidden().pickerStyle(.segmented).controlSize(.large)
            .disabled(lesson.busy || lesson.opening)
            VStack(alignment: .leading, spacing: 8) {
                Text(pack ? "퀴즈 점수 분석 실습" : "자전거 대여료 계산 실습").font(.system(size: 29, weight: .bold))
                Text(pack ? "통과 횟수, 최장 연속 통과, 상위 점수 평균 중 실습할 문제와 조건을 정해 보세요." :
                        "학생이 채점 힌트를 읽고 한 줄을 고쳐 60점에서 100점으로 개선하는 과정을 살펴보세요.")
                    .foregroundStyle(.primary.opacity(0.78)).font(.system(size: 14))
            }
            if !pack && !lesson.busy {
                offline
            }
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 9) {
                    if lesson.busy && !lesson.ready { ProgressView().controlSize(.small) }
                    else {
                        Image(systemName: lesson.issue != nil ? "exclamationmark.circle.fill" :
                               (lesson.stage == "PASSED" ? "checkmark.circle.fill" : "desktopcomputer"))
                            .foregroundStyle(badge)
                    }
                    Text(lesson.heading).font(.system(size: 16, weight: .semibold))
                    Spacer()
                    if canStart { Text("Docker Desktop 필요").foregroundStyle(.secondary) }
                }
                if canStart {
                    Text(lesson.description)
                        .foregroundStyle(.primary.opacity(0.78)).lineSpacing(2).fixedSize(horizontal: false, vertical: true)
                    startChoices
                } else {
                    Text(lesson.description).lineSpacing(3)
                        .frame(maxWidth: .infinity, minHeight: 40, alignment: .topLeading)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityLabel(lesson.heading + ". " + lesson.description)
                    HStack(spacing: 12) {
                        if lesson.ready {
                            Button(lesson.guideTitle) { lesson.send("show-guide") }.buttonStyle(PrimaryAction())
                            Button("수업 종료") { lesson.finish = true }
                        } else if lesson.issue == "MISSING" && !lesson.busy {
                            Button("채점기 준비") { lesson.install = true }.buttonStyle(PrimaryAction())
                            Button("다시 확인") { lesson.start(lesson.retryMode) }
                        } else if lesson.issue == "DOCKER" && FileManager.default.fileExists(atPath: "/Applications/Docker.app") {
                            Button("Docker 열기") { NSWorkspace.shared.open(URL(fileURLWithPath: "/Applications/Docker.app")) }
                                .buttonStyle(PrimaryAction())
                            Button("다시 점검") { lesson.start(lesson.retryMode) }
                        } else if lesson.issue != nil {
                            Button("다시 점검") { lesson.start(lesson.retryMode) }.buttonStyle(PrimaryAction()).disabled(lesson.busy)
                        }
                        Spacer()
                        if let issue = lesson.issue { Text(issue).font(.caption.monospaced()).foregroundStyle(.secondary) }
                    }.controlSize(.large)
                }
            }
            .padding(17).background(Color.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 12))
            .disabled(lesson.opening && !lesson.ready)
            if pack && !lesson.busy {
                offline
            }
            if !pack {
                HStack(spacing: 14) {
                    Button { lesson.show(.guide) } label: { Label("수업 화면 10단계", systemImage: "rectangle.on.rectangle") }
                    Button { lesson.show(.student) } label: { Label("학생용 코드 연습", systemImage: "play.fill") }
                }.controlSize(.large).disabled(lesson.busy || lesson.opening || lesson.issue == "VERIFY")
            }
            Divider()
            Text(pack ? "실제 학생 정보를 입력하지 마세요. 수업 전환 창을 닫거나 30분이 지나면 초안과 점수가 삭제됩니다.\n직접 저장한 파일과 오프라인 시연 탭은 따로 정리하세요." :
                    "실제 학생 정보를 입력하지 마세요. 기본 수업은 45분, 분반 수업은 30분 후 종료됩니다.\n종료 시 임시 기록을 삭제합니다. 빠른 시연 탭과 직접 저장한 파일은 따로 정리하세요.")
                .foregroundStyle(.primary.opacity(0.76)).lineSpacing(3).fixedSize(horizontal: false, vertical: true)
        }
        .padding(24).frame(width: 620, alignment: .leading)
        .background(Color(nsColor: .windowBackgroundColor))
        .alert("안내 자료를 열지 못했습니다", isPresented: Binding(
            get: { lesson.referenceError != nil },
            set: { if !$0 { lesson.referenceError = nil } }
        )) {
            Button("닫기", role: .cancel) {}
        } message: { Text(lesson.referenceError ?? "") }
        .alert("이 Mac에 수업용 채점기를 추가할까요?", isPresented: $lesson.install) {
            Button("취소", role: .cancel) {}
            Button("채점기 추가") { lesson.start("--install") }
        } message: {Text("앱에 포함된 Linux ARM64 이미지를 로컬 Docker에 등록합니다. 수업이 끝나도 남으며 다음 수업에서 다시 사용합니다. 기존 이미지가 다르면 중단합니다.")}
        .alert("임시 수업을 종료할까요?", isPresented: $lesson.finish) {
            Button("계속 수업하기", role: .cancel) {}
            Button("종료 및 정리", role: .destructive) { lesson.stop() }
        } message: {Text(lesson.exitNotice)}
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    let lesson = Lesson()
    var window: NSWindow!
    var waitingToQuit = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        let content = NSHostingController(rootView: Welcome(lesson: lesson))
        window = NSWindow(contentViewController: content)
        window.title = "Autograde Python"
        window.styleMask = [.titled,.closable,.miniaturizable]
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        lesson.finished = { [weak self] in
            if self?.waitingToQuit == true { NSApp.reply(toApplicationShouldTerminate: true) }
        }
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window?.makeKeyAndOrderFront(nil)
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard lesson.busy else { return .terminateNow }
        if waitingToQuit { return .terminateLater }
        if lesson.interactive {
            let alert = NSAlert()
            alert.messageText = "수업을 끝내고 앱을 종료할까요?"
            alert.informativeText = lesson.exitNotice
            alert.addButton(withTitle: "취소")
            alert.addButton(withTitle: "종료 및 정리")
            guard alert.runModal() == .alertSecondButtonReturn else { return .terminateCancel }
            if !lesson.busy { return .terminateNow }
            lesson.stop()
        } else {
            let alert = NSAlert()
            alert.messageText = "점검과 정리가 끝나면 앱을 종료할까요?"
            alert.informativeText = "작업을 안전하게 마친 뒤 자동으로 닫을 수 있습니다."
            alert.addButton(withTitle: "계속 사용")
            alert.addButton(withTitle: "완료 후 종료")
            guard alert.runModal() == .alertSecondButtonReturn else { return .terminateCancel }
            if !lesson.busy { return .terminateNow }
        }
        waitingToQuit = true
        return .terminateLater
    }
}

signal(SIGPIPE, SIG_IGN)
MainActor.assumeIsolated {
    let shared = NSApplication.shared
    let delegate = AppDelegate()
    shared.delegate = delegate
    shared.setActivationPolicy(.regular)
    let main = NSMenu()
    let menu = main.addItem(withTitle: "Autograde Python", action: nil, keyEquivalent: "")
    let actions = NSMenu(title: "Autograde Python")
    actions.addItem(withTitle: "Autograde Python 종료", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
    menu.submenu = actions
    shared.mainMenu = main
    withExtendedLifetime(delegate) { shared.run() }
}
