// Runs only with the explicit live-check option. No windows or desktop events.
import Combine

MainActor.assumeIsolated {
    let workbook = CommandLine.arguments.last == "workbook"
    let lesson = Lesson()
    var stages = [String]()
    var completed = 0
    let observer = lesson.$stage.sink { stages.append($0) }
    lesson.finished = { completed += 1 }
    let deadline = Date(timeIntervalSinceNow: 540)
    lesson.start(workbook ? "--workbook-check" : "--sections-check")
    precondition(lesson.busy && !lesson.interactive && lesson.heading == (workbook ? "묶음 점검 중" : "분반 점검 중"))
    lesson.start("--check")
    precondition(workbook ? lesson.checkingWorkbook : lesson.checkingSections)
    while lesson.busy && Date() < deadline {
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.1))
    }
    observer.cancel()
    print("Lesson.start", stages.joined(separator: " "))
    // The pipe delivers PASSED first. ended() then publishes the terminal
    // state after checking the exit code and fires the completion once.
    let steps = workbook ? ["PREVIEW", "CHECKDRAFT", "CHECKGRADE"]
                         : ["CHECKCOPY", "CHECKPUBLISH", "CHECKRESTORE", "CHECKRETRY"]
    let expected = ["IDLE", "VERIFY", "ENGINE", "FILES", "PORTAL", "BROWSER"] + steps
                 + ["CHECKRESULTS", "CLEAN", "PASSED"]
    guard stages == expected || stages == expected + ["PASSED"] else {
        print("Unexpected classroom check sequence")
        exit(1)
    }
    precondition(completed == 1 && !lesson.busy && lesson.issue == nil)
    precondition(lesson.heading == (workbook ? "묶음 점검 통과" : "분반 점검 통과") && lesson.description.contains("100점"))
    precondition(lesson.description.contains(workbook ? "기본 세 문제에서 첫 제출 60점" : "복원"))
    if workbook {
        precondition(lesson.description.contains("직접 만든 과제는 초안에서 검증"))
    }
    precondition(lesson.description.contains("이전 최고점 60점"))
}
