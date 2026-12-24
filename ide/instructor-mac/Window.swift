import SwiftUI

private struct ClassButton: ButtonStyle {
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .padding(.horizontal,14).padding(.vertical,9)
            .foregroundStyle(enabled ? Color.white : Color.secondary)
            .background(RoundedRectangle(cornerRadius:9).fill(enabled
                ? Color(red:0.025,green:0.38,blue:0.35) : Color.secondary.opacity(0.13)))
            .opacity(configuration.isPressed ? 0.78 : 1)
    }
}

struct ClassView: View {
    @ObservedObject var model: Instructor
    @Environment(\.colorScheme) var scheme
    private static let release: String = {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        return "R" + (version ?? "10.18").split(separator: ".").prefix(2).joined(separator: ".")
    }()
    var teal: Color { scheme == .dark ? Color(red:0.38,green:0.87,blue:0.77) : Color(red:0.02,green:0.39,blue:0.36) }
    var amber: Color { scheme == .dark ? .yellow : Color(red:0.61,green:0.32,blue:0.02) }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 11) {
                Image(nsImage: NSApplication.shared.applicationIconImage).resizable().frame(width: 43, height: 43)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Autograde Class").font(.system(size: 19, weight:.bold))
                    Text("Python 입문  ·  교수자 시연").foregroundStyle(.secondary).font(.system(size: 12))
                }
                Spacer()
                Button(action: { model.openOffline(.catalog) }) {
                    Label("학기 실습 10개", systemImage: "books.vertical").padding(.vertical, 3)
                }.controlSize(.large).help("문제와 채점 기준을 살펴보고 학생용 연습 ZIP을 받습니다.")
                Button(action: { model.openOffline(.guide) }) {
                    Label("시연 안내", systemImage: "book").padding(.vertical, 3)
                }.controlSize(.large)
            }.padding(.horizontal, 25).padding(.vertical, 14)
            Divider()
            ScrollView {
                HStack(alignment: .top, spacing: 26) {
                    VStack(alignment: .leading, spacing: 24) {
                        selection
                        Divider()
                        lesson
                    }.frame(minWidth: 360, maxWidth:.infinity, alignment:.leading)
                    VStack(alignment:.leading, spacing:13) {
                        readiness
                        library
                        if !model.feedback.isEmpty {
                            Label(model.feedback, systemImage:"checkmark.circle.fill").foregroundStyle(teal)
                                .fixedSize(horizontal:false,vertical:true)
                        }
                    }.frame(width: 300, alignment:.leading)
                }.padding(28)
            }
            Divider()
            HStack(spacing:12) {
                Image(systemName: "lock.fill").foregroundStyle(.secondary)
                Text("교수자 앱에는 정답이 포함됩니다. 학생에게는 실습별 ZIP만 전달하세요.")
                    .foregroundStyle(.secondary).font(.system(size:12))
                Spacer()
                Text("\(Self.release)  ·  시험판").foregroundStyle(.secondary).font(.system(size:12))
            }.padding(.horizontal, 28).padding(.vertical, 13)
        }.frame(minWidth: 780, minHeight: 530)
            .background(Color(nsColor: .windowBackgroundColor))
    }

    var selection: some View {
        VStack(alignment: .leading, spacing: 13) {
            Text("실습 선택").font(.system(size:15,weight:.semibold))
            Picker("실습 선택", selection: $model.course) {
                ForEach(Course.allCases) { item in Text(item.topic).tag(item) }
            }.labelsHidden().pickerStyle(.segmented).controlSize(.large).disabled(model.running || model.waiting)
            Text(model.course.title).font(.system(size:26, weight:.bold)).padding(.top,5)
            Text(model.course.goal).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
            HStack(spacing: 10) {
                example("연습 예제", "2 / 3 통과")
                Image(systemName:"arrow.right").foregroundStyle(.secondary)
                example("첫 제출 예시", "\(model.course.firstScore)점")
                Image(systemName:"arrow.right").foregroundStyle(.secondary)
                example("수정 후 예시", "100점")
            }.padding(.horizontal,12).padding(.vertical,13)
                .background(RoundedRectangle(cornerRadius:9).fill(teal.opacity(0.075)))
                .accessibilityElement(children:.combine)
            HStack(spacing: 9) {
                Button { model.openOffline(.practice) } label: { Label("연습 화면 열기", systemImage:"safari") }
                Button { model.saveStudent() } label: { Label("학생용 ZIP 저장", systemImage:"square.and.arrow.down") }
            }.controlSize(.large)
            Text("연습 화면에서 예제의 오류를 찾아보세요. 학생용 ZIP에는 위 실습의 시작 코드와 공개 예제만 담깁니다.")
                .foregroundStyle(.secondary).font(.system(size:12)).lineSpacing(3)
                .fixedSize(horizontal:false,vertical:true)
        }
    }

    private func example(_ label: String, _ value: String) -> some View {
        VStack(alignment:.leading, spacing:4) {
            Text(label).font(.system(size:12)).foregroundStyle(.secondary)
            Text(value).font(.system(size:17,weight:.bold)).foregroundStyle(teal)
        }.frame(maxWidth:.infinity,alignment:.leading)
    }

    var lesson: some View {
        VStack(alignment:.leading, spacing:12) {
            HStack(spacing: 10) {
                Label("제출과 자동채점", systemImage: model.browserMode ? "safari" : "desktopcomputer")
                    .font(.system(size:17,weight:.bold))
                Spacer()
                if model.running || model.waiting {
                    Text(model.browserMode ? "브라우저" : "학생 IDE")
                        .foregroundStyle(teal).fontWeight(.semibold)
                } else {
                    Picker("학생 제출 방식", selection: $model.browserMode) {
                        Text("학생 IDE").tag(false)
                        Text("브라우저").tag(true)
                    }.labelsHidden().pickerStyle(.segmented).controlSize(.large)
                        .accessibilityIdentifier("student-submission-mode")
                        .accessibilityHint("브라우저를 선택하면 학생 IDE를 설치하지 않고 제출과 채점을 시연합니다.")
                }
            }
            if !model.warning.isEmpty {
                Label(model.warning, systemImage:"exclamationmark.triangle.fill")
                    .foregroundStyle(amber).fixedSize(horizontal:false,vertical:true)
            }
            if !model.libraryIssue.isEmpty {
                Label(model.libraryIssue, systemImage:"exclamationmark.triangle.fill")
                    .foregroundStyle(amber).fixedSize(horizontal:false,vertical:true)
            }
            if model.ending {
                ProgressView().controlSize(.small)
                Text("현재 단계를 마치고 임시 수업을 정리하고 있습니다.").foregroundStyle(.secondary)
            } else if model.running && model.portal == nil {
                ProgressView(value: Double(model.phase), total: Double(model.totalPhases)).tint(teal)
                Text(model.stage).lineSpacing(3).fixedSize(horizontal:false,vertical:true)
                Button("준비 중단") { if model.confirmEnd() { model.requestEnd() } }
            } else if model.running {
                Text(model.browserMode
                     ? "교수자 화면에서 학생 실습 → 브라우저에서 수령하기를 선택하세요. 코드를 작성해 제출하고 점수와 힌트를 확인하세요."
                     : "교수자 화면에서 학생 실습을 선택하세요. 학생 IDE를 열고 화면 공유를 멈춘 뒤 수령 코드를 발급합니다.")
                    .lineSpacing(3).fixedSize(horizontal:false,vertical:true)
                HStack(spacing: 10) {
                    Button("교수자 화면 열기") { model.openPortal() }.buttonStyle(ClassButton())
                    Button("수업 종료") { if model.confirmEnd() { model.requestEnd() } }
                }.controlSize(.large)
                Text(model.browserMode
                     ? "종료 전 성적표와 코드를 내려받고 수업 탭을 닫으세요."
                     : "종료 전 성적표와 코드를 내려받고 학생 IDE에서 공용 실습을 종료하세요.")
                    .font(.system(size:12)).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
            } else {
                Text(model.browserMode
                     ? "IDE 설치 없이 브라우저에서 답안을 제출합니다. 이 Mac의 격리 채점기로 점수와 힌트를 확인합니다."
                     : "학생 IDE에서 과제를 수령하고 답안을 제출합니다. macOS 13.5 이상이 필요하며 첫 설치에 몇 분이 걸릴 수 있습니다.")
                    .foregroundStyle(.secondary).lineSpacing(3).fixedSize(horizontal:false,vertical:true)
                Text("모의 학생 3명 · 수업 종료 시 학생 제출물과 성적은 삭제됩니다.")
                    .font(.system(size:12)).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                Button { model.inspect(start: true) } label: {
                    Label("수업 시작", systemImage:"play.fill").font(.system(size:15,weight:.semibold))
                        .frame(maxWidth:.infinity).padding(.vertical,6)
                }.buttonStyle(ClassButton()).controlSize(.large).disabled(!model.available)
                if !model.checking && !model.available {
                    Text(model.required.first?.suggestBrowser == true
                         ? "위에서 브라우저를 선택하면 IDE 설치 없이 제출과 채점에 필요한 환경을 점검합니다."
                         : "필수 항목을 확인한 뒤 다시 점검하세요. 브라우저 연습과 ZIP 저장은 바로 사용할 수 있습니다.")
                        .foregroundStyle(amber).fixedSize(horizontal:false,vertical:true)
                }
            }
        }
    }

    var library: some View {
        VStack(alignment:.leading, spacing:8) {
            HStack {
                Text("내 과제 이어 쓰기").font(.system(size:15,weight:.semibold))
                Spacer()
                if model.running || model.waiting {
                    if model.libraryEnabled {
                        Text(!model.libraryIssue.isEmpty ? "저장 확인 필요" :
                            model.libraryCount.map { "보관함 \($0)개" } ?? "사용 중")
                            .foregroundStyle(model.libraryIssue.isEmpty ? teal : amber).fontWeight(.medium)
                    } else {
                        Text("꺼짐").foregroundStyle(.secondary)
                    }
                } else {
                    Text(model.libraryEnabled ? "켜짐" : "꺼짐")
                        .font(.system(size:12,weight:.medium)).foregroundStyle(model.libraryEnabled ? teal : .secondary)
                        .accessibilityHidden(true)
                    Toggle("내 과제 이어 쓰기", isOn:$model.libraryEnabled)
                        .labelsHidden().toggleStyle(.switch).tint(teal)
                }
            }
            Text(model.libraryEnabled
                 ? "교수자 화면에서 먼저 저장하세요. 과제와 정답을 이 Mac에 보관하고 다음 수업에서 초안으로 엽니다."
                 : "끄면 이번 수업의 과제는 종료 시 삭제됩니다. 켜면 정답도 남으므로 개인 Mac에서만 켜세요.")
                .font(.system(size:12)).foregroundStyle(.secondary).lineSpacing(2)
                .fixedSize(horizontal:false, vertical:true)
            if model.hasLibraryFile && !model.running && !model.waiting {
                HStack(spacing:9) {
                    Button("보관 파일 보기") { model.revealLibrary() }
                        .help("Finder에서 이전 과제 보관 파일을 표시합니다.")
                    Text("삭제하려면 앱 종료 후 휴지통으로 옮기세요.")
                        .font(.system(size:11)).foregroundStyle(.secondary)
                        .fixedSize(horizontal:false,vertical:true)
                }
            }
        }.padding(.horizontal,19).padding(.vertical,14)
            .background(RoundedRectangle(cornerRadius:14).fill(teal.opacity(0.065)))
    }

    var readiness: some View {
        VStack(alignment:.leading, spacing:12) {
            HStack {
                Text("수업 환경").font(.system(size:15,weight:.semibold))
                Spacer()
                Button("다시 점검") { model.inspect() }.disabled(model.running || model.checking)
            }
            HStack(spacing:8) {
                if model.checking { ProgressView().controlSize(.small) }
                else { Image(systemName: !model.running && !model.available ? "exclamationmark.circle" : "checkmark.circle.fill") }
                Text(model.status).font(.system(size:17,weight:.bold))
            }.foregroundStyle(model.checking || model.available || model.running ? teal : amber)
            if model.items.isEmpty {
                Text(model.browserMode ? "브라우저 수업에 필요한 도구와 임시 공간을 확인합니다."
                                       : "이 Mac의 도구와 IDE 설치 공간을 확인합니다.").foregroundStyle(.secondary)
            }
            ForEach(model.items, id:\.key) { item in
                Divider()
                VStack(alignment:.leading, spacing:6) {
                    HStack(spacing:8) {
                        Image(systemName: item.ok ? "checkmark.circle" : "exclamationmark.circle.fill")
                            .foregroundStyle(item.ok ? teal : amber)
                        Text(item.label).fontWeight(.medium)
                        Spacer()
                        Text(item.ok ? "준비됨" : item.key == "chrome" ? "선택" : "확인 필요")
                            .font(.system(size:12,weight:.medium)).foregroundStyle(item.ok ? teal : amber)
                    }.help(item.detail)
                    if !item.ok {
                        Text(item.detail + " " + item.action).font(.system(size:12)).lineSpacing(3)
                            .foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                        if item.suggestBrowser && !model.browserMode && !model.running && !model.waiting {
                            Button("브라우저로 전환") { model.browserMode = true }
                                .accessibilityHint("학생 IDE를 설치하지 않고 브라우저 수업 환경을 다시 점검합니다.")
                        }
                    }
                }.accessibilityElement(children:.combine)
            }
        }.padding(19).background(RoundedRectangle(cornerRadius:14).fill(Color(nsColor:.controlBackgroundColor)))
            .overlay(RoundedRectangle(cornerRadius:14).stroke(Color.primary.opacity(0.08)))
    }
}
