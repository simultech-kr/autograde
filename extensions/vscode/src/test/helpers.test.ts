import assert from "node:assert/strict";
import * as path from "node:path";
import test from "node:test";

import { shouldDiscardTokensAfterRefreshError } from "../authPolicy";
import { comparePracticeOutput } from "../practiceExamples";
import {
  isAssignmentDownloadable,
  isBundleAssignment,
  isInsecureHttpPilotUrl,
  isRfc1918Ipv4Host,
  isSupportedWorkspacePlatform,
  normalizeAssignments,
  normalizeGradeResult,
  normalizeClaimCode,
  normalizeRepositoryLocator,
  normalizeServiceAddressInput,
  normalizeServiceBaseUrl,
  normalizeTargetRef,
  repositoryMatches,
  resolveAssignmentDiagnosticPath,
  resolveRepositoryRelativePath,
  safeResultPath,
  safeRepositoryDirectoryName,
  safeAssignmentDirectoryName,
  selectRepositoryCloneUrl,
  targetRefMatches,
} from "../helpers";

test("only complete and bounded public Python examples are accepted, without altering whitespace", () => {
  const sample = {title:"🦊".repeat(200), input:"\n" + "가".repeat(1365), output:"A".repeat(4095) + "\n"};
  const empty = {title:"",input:"",output:""};
  const cases = [sample, empty, empty, empty, empty];
  const assignment = (practice_examples:unknown, environment_package:unknown = "python-3.12") =>
    normalizeAssignments([{id:"one", environment_package, practice_examples}])[0]!;
  assert.deepEqual(assignment(cases).practiceExamples, cases);
  assert.deepEqual(assignment([empty]).practiceExamples, [empty]);
  for (const invalid of [undefined, null, {}, 123, [], [...cases,empty], Array(1), [null], [false], [[]],
    [empty, {input:"",output:""}], [empty, {...empty, hidden:true}], [sample, {...empty, title:"A".repeat(201)}],
    [sample, {...empty, input:sample.input + "!"}], [sample, {...empty, output:sample.output + "!"}],
    ...["title","input","output"].flatMap(key => [null, 0, false, {}, "\0", "\r\n", "\ud800"].map(value =>
      [sample,{...empty,[key]:value}]))]) {
    const row = assignment(invalid);
    assert.equal(row.id,"one");
    assert.equal(Object.hasOwn(row,"practiceExamples"),false);
  }
  for (const env of [null, "", "python-3.11", "python-3.12 ", "clang"]) {
    assert.equal(assignment(cases,env).practiceExamples,undefined);
  }
});

test("local comparisons normalize CRLF only, including empty output, final line feeds and Unicode locations", () => {
  assert.ok(comparePracticeOutput("","").match);
  assert.ok(comparePracticeOutput("가\r\n\r\n","가\n\n").match);
  for (const [actual,expected,reason] of [
    ["1\n","1",/마지막 줄바꿈.*예상 0회, 실제 1회/], ["1","1\n\n",/마지막 줄바꿈.*예상 2회, 실제 0회/],
    ["1 \n","1\n",/공백/], ["1\t2","1 2",/탭/], ["\n\n","",/마지막 줄바꿈/],
    ["","Hi",/출력이 없습니다/], ["Hi","",/출력이 없어야/], ["a\nb","a",/2번째 줄부터 불필요/],
    ["a","a\nb",/2번째 줄부터 출력이 부족/], ["a\n🦊🐿","a\n🦊🐕",/2번째 줄 2번째 문자/],
    ["아","아",/1번째 문자/], ["x\r","x\n",/2번째 문자/],
  ] as const) {
    const result = comparePracticeOutput(actual, expected);
    assert.equal(result.match, false);
    assert.match(result.feedback, reason);
  }
});

test("credentials are discarded only after definitive refresh rejection", () => {
  assert.equal(shouldDiscardTokensAfterRefreshError(401, "invalid_grant"), true);
  assert.equal(shouldDiscardTokensAfterRefreshError(400, "invalid_token"), true);
  assert.equal(shouldDiscardTokensAfterRefreshError(401, "reauthentication_required"), true);
  assert.equal(shouldDiscardTokensAfterRefreshError(0, undefined), false);
  assert.equal(shouldDiscardTokensAfterRefreshError(503, "temporarily_unavailable"), false);
  assert.equal(shouldDiscardTokensAfterRefreshError(401, undefined), false);
});

test("service URL keeps external HTTP off unless the private-LAN pilot is explicit", () => {
  assert.equal(normalizeServiceBaseUrl("https://grade.example.edu/"), "https://grade.example.edu");
  assert.equal(normalizeServiceBaseUrl("http://127.0.0.1:18080/"), "http://127.0.0.1:18080");
  assert.throws(() => normalizeServiceBaseUrl("http://192.168.50.34:18081"), /기본적으로 차단/);
  assert.equal(
    normalizeServiceBaseUrl("http://192.168.50.34:18081/", true),
    "http://192.168.50.34:18081",
  );
  assert.equal(normalizeServiceBaseUrl("http://10.20.30.40", true), "http://10.20.30.40");
  assert.equal(normalizeServiceBaseUrl("http://172.31.255.254", true), "http://172.31.255.254");
  assert.throws(() => normalizeServiceBaseUrl("http://grade.example.edu", true), /RFC1918/);
  assert.throws(() => normalizeServiceBaseUrl("http://0.0.0.0:18080", true), /사용할 수 없습니다/);
  assert.throws(() => normalizeServiceBaseUrl("http://8.8.8.8", true), /RFC1918/);
  assert.throws(() => normalizeServiceBaseUrl("http://169.254.1.1", true), /RFC1918/);
  assert.throws(() => normalizeServiceBaseUrl("http://0xc0a83222", true), /표준 점 표기/);
  assert.throws(() => normalizeServiceBaseUrl("http://192.168.050.034", true), /표준 점 표기/);
  assert.throws(() => normalizeServiceBaseUrl("https://grade.example.edu/api"), /path/);
  assert.throws(() => normalizeServiceBaseUrl("http://192.168.50.34/api", true), /path/);
  assert.throws(() => normalizeServiceBaseUrl("https://user:pass@grade.example.edu"), /인증 정보/);
});

test("service address input normalizes IPv4, hostname and IPv6 shorthand safely", () => {
  assert.equal(
    normalizeServiceAddressInput("203.0.113.10:20000"),
    "https://203.0.113.10:20000",
  );
  assert.equal(
    normalizeServiceAddressInput("grade.example.edu:20000"),
    "https://grade.example.edu:20000",
  );
  assert.equal(
    normalizeServiceAddressInput("[2001:db8::10]:20000"),
    "https://[2001:db8::10]:20000",
  );
  assert.equal(
    normalizeServiceAddressInput("2001:db8::10"),
    "https://[2001:db8::10]",
  );
  assert.equal(
    normalizeServiceAddressInput("127.0.0.1:18080"),
    "http://127.0.0.1:18080",
  );
  assert.equal(
    normalizeServiceAddressInput("[::1]:18080"),
    "http://[::1]:18080",
  );
});

test("service address input rejects ambiguous and non-destination literals", () => {
  assert.throws(() => normalizeServiceAddressInput("http://203.0.113.10:20000"), /기본적으로 차단/);
  assert.throws(
    () => normalizeServiceAddressInput("http://203.0.113.10:20000", true),
    /RFC1918/,
  );
  assert.throws(() => normalizeServiceAddressInput("203.000.113.10:20000"), /표준 점 표기/);
  assert.throws(() => normalizeServiceAddressInput("2001:db8::gg:20000"), /IPv6 주소에 port/);
  assert.throws(() => normalizeServiceAddressInput("[2001:db8::10]:0"), /1부터 65535/);
  assert.throws(() => normalizeServiceAddressInput("https://203.0.113.10:0"), /1부터 65535/);
  assert.throws(() => normalizeServiceAddressInput("https://0xc0000201:20000"), /표준 점 표기/);
  assert.throws(() => normalizeServiceAddressInput("https://0.1.2.3:20000"), /사용할 수 없습니다/);
  assert.throws(() => normalizeServiceAddressInput("https://255.255.255.255:20000"), /사용할 수 없습니다/);
  assert.throws(() => normalizeServiceAddressInput("https://224.0.0.1:20000"), /사용할 수 없습니다/);
  assert.throws(() => normalizeServiceAddressInput("https://[::]:20000"), /사용할 수 없습니다/);
  assert.throws(() => normalizeServiceAddressInput("https://[fe80::1]:20000"), /사용할 수 없습니다/);
  assert.throws(() => normalizeServiceAddressInput("https://[ff02::1]:20000"), /사용할 수 없습니다/);
  assert.throws(() => normalizeServiceAddressInput("https://user:pass@203.0.113.10"), /인증 정보/);
});

test("insecure pilot URL recognition is limited to canonical RFC1918 IPv4", () => {
  assert.equal(isInsecureHttpPilotUrl("http://192.168.1.20:18080/activate?code=ABC"), true);
  assert.equal(isInsecureHttpPilotUrl("https://192.168.1.20:18080"), false);
  assert.equal(isInsecureHttpPilotUrl("http://192.168.1.20.example"), false);
  assert.equal(isRfc1918Ipv4Host("172.16.0.1"), true);
  assert.equal(isRfc1918Ipv4Host("172.32.0.1"), false);
  assert.equal(isRfc1918Ipv4Host("192.168.999.1"), false);
});

test("claim codes canonicalize case, hyphens and ASCII whitespace only", () => {
  assert.equal(normalizeClaimCode(" ak1 2345-6789-abcd "), "AK1-2345-6789-ABCD");
  assert.equal(normalizeClaimCode("AK1--2345\t6789\nABCD"), "AK1-2345-6789-ABCD");
  assert.equal(normalizeClaimCode("AK1-2345-6789-ABCI"), undefined);
  assert.equal(normalizeClaimCode("AK1-2345-6789-ABC0"), undefined);
  assert.equal(normalizeClaimCode("AK1-2345-6789-ABC\u00a0D"), undefined);
  assert.equal(normalizeClaimCode("AK1-2345-6789-ABC\u017f"), undefined);
});

test("workspace platform policy allows native Windows and optional WSL2 alongside macOS and Linux", () => {
  assert.equal(isSupportedWorkspacePlatform("linux", undefined), true);
  assert.equal(isSupportedWorkspacePlatform("darwin", undefined), true);
  assert.equal(isSupportedWorkspacePlatform("linux", "wsl"), true);
  assert.equal(isSupportedWorkspacePlatform("win32", "wsl"), true);
  assert.equal(isSupportedWorkspacePlatform("win32", undefined), true);
  assert.equal(isSupportedWorkspacePlatform("win32", "ssh-remote"), true);
  assert.equal(isSupportedWorkspacePlatform("freebsd", undefined), false);
});

test("clone directory names are single safe path components", () => {
  assert.equal(safeRepositoryDirectoryName("lab03-student.git"), "lab03-student");
  assert.equal(safeRepositoryDirectoryName("../student"), undefined);
  assert.equal(safeRepositoryDirectoryName("nested/student"), undefined);
  assert.equal(safeRepositoryDirectoryName(".."), undefined);
});

test("repository locator handles SSH and HTTPS without exposing credentials", () => {
  assert.equal(
    normalizeRepositoryLocator("git@github.com:School-CSE101/Lab03-Student.git"),
    "github.com/school-cse101/lab03-student",
  );
  assert.equal(
    normalizeRepositoryLocator("https://token@github.com/School-CSE101/Lab03-Student.git"),
    "github.com/school-cse101/lab03-student",
  );
  assert.equal(normalizeRepositoryLocator("/tmp/local-repo"), undefined);
});

test("repository matching requires an assigned canonical URL", () => {
  assert.equal(repositoryMatches("git@github.com:org/student.git", {
    githubRepositoryId: 42,
    cloneUrl: "https://github.com/org/student.git",
  }), true);
  assert.equal(repositoryMatches("git@github.example.edu:org/student.git", {
    githubRepositoryId: 42,
    fullName: "org/student",
  }), false);
  assert.equal(repositoryMatches("git@github.com:org/other.git", {
    githubRepositoryId: 42,
    fullName: "org/student",
  }), false);
});

test("target refs normalize branch names and reject non-branch refs", () => {
  assert.equal(normalizeTargetRef("main"), "refs/heads/main");
  assert.equal(normalizeTargetRef("submission/lab01"), "refs/heads/submission/lab01");
  assert.equal(normalizeTargetRef("refs/heads/main"), "refs/heads/main");
  assert.equal(normalizeTargetRef("refs/tags/v1"), undefined);
  assert.equal(normalizeTargetRef("bad..branch"), undefined);
  assert.equal(targetRefMatches("refs/heads/submission/lab01", "submission/lab01"), true);
  assert.equal(targetRefMatches("refs/heads/main", "submission/lab01"), false);
});

test("clone URL falls back to SSH when HTTPS clone URL is absent or invalid", () => {
  assert.equal(selectRepositoryCloneUrl({
    githubRepositoryId: 42,
    sshUrl: "git@github.com:org/student.git",
  }), "git@github.com:org/student.git");
  assert.equal(selectRepositoryCloneUrl({
    githubRepositoryId: 42,
    cloneUrl: "/invalid/local/path",
    sshUrl: "git@github.com:org/student.git",
  }), "git@github.com:org/student.git");
  assert.equal(selectRepositoryCloneUrl({
    githubRepositoryId: 42,
    cloneUrl: "https://access-token@github.com/org/student.git",
    sshUrl: "git@github.com:org/student.git",
  }), "git@github.com:org/student.git");
  assert.equal(selectRepositoryCloneUrl({
    githubRepositoryId: 42,
    cloneUrl: "https://github.com/org/student.git?token=secret",
  }), undefined);
  assert.equal(selectRepositoryCloneUrl({
    githubRepositoryId: 42,
    sshUrl: "ssh://git@github.com/org/student.git",
  }), "ssh://git@github.com/org/student.git");
});

test("diagnostic paths cannot escape the repository", () => {
  const root = path.resolve("work/repo");
  assert.equal(resolveRepositoryRelativePath(root, "src/main.py"), path.join(root, "src", "main.py"));
  assert.equal(resolveRepositoryRelativePath(root, "../secret"), undefined);
  assert.equal(resolveRepositoryRelativePath(root, "/etc/passwd"), undefined);
});

test("diagnostic paths are resolved below an assignment subpath", () => {
  const root = path.resolve("work/repo");
  assert.equal(
    resolveAssignmentDiagnosticPath(root, "assignments/lab01", "src/main.py"),
    path.join(root, "assignments", "lab01", "src", "main.py"),
  );
  assert.equal(
    resolveAssignmentDiagnosticPath(root, "../outside", "answer.txt"),
    undefined,
  );
});

test("assignment envelope is normalized with numeric repository identity", () => {
  const assignments = normalizeAssignments({
    assignments: [{
      assignment_id: "asn_1",
      assignment_key: "lab03",
      title: "Lab 03",
      assignment_path: "assignments/lab03",
      course: { course_key: "cse101-2026f" },
      repository: {
        github_repository_id: 123,
        full_name: "school/lab03-student",
        clone_url: "https://github.com/school/lab03-student.git",
        target_ref: "submission/lab03",
        state: "ready",
      },
      latest_submission: {
        submission_id: "sub_1",
        state: "published",
        score: 8.5,
        max_score: 10,
      },
    }],
  });
  assert.equal(assignments.length, 1);
  assert.equal(assignments[0]?.id, "asn_1");
  assert.equal(assignments[0]?.courseLabel, "cse101-2026f");
  assert.equal(assignments[0]?.assignmentPath, "assignments/lab03");
  assert.equal(assignments[0]?.repository?.githubRepositoryId, 123);
  assert.equal(assignments[0]?.repository?.targetRef, "refs/heads/submission/lab03");
  assert.equal(assignments[0]?.latestSubmission?.score, 8.5);
});

test("bundle assignment projection is normalized without a repository", () => {
  const assignments = normalizeAssignments({
    assignments: [{
      assignment_id: "lab01-v2",
      assignment_key: "lab01",
      title: "Lab 01",
      delivery_mode: "bundle",
      starter: {
        url: "/v1/assignments/lab01-v2/starter",
        sha256: `sha256:${"c".repeat(64)}`,
        size_bytes: 1234,
      },
      status: "open",
      ready: true,
      latest_submission: {
        submission_id: "sub_2",
        state: "queued",
        source_sha256: `sha256:${"a".repeat(64)}`,
      },
    }],
  });
  const assignment = assignments[0];
  assert.ok(assignment);
  assert.equal(isBundleAssignment(assignment), true);
  assert.equal(isAssignmentDownloadable(assignment), true);
  assert.equal(assignment.starterUrl, "/v1/assignments/lab01-v2/starter");
  assert.equal(assignment.starterSha256, "c".repeat(64));
  assert.equal(assignment.starterSizeBytes, 1234);
  assert.equal(assignment.repository, undefined);
  assert.equal(assignment.latestSubmission?.sourceDigest, `sha256:${"a".repeat(64)}`);
  assert.equal(safeAssignmentDirectoryName(assignment), "lab01");
});

test("web assignment folders use portable display titles, independent from the release id", () => {
  const folder = (title: string) => safeAssignmentDirectoryName({title, id: "basn_1", key: "draft_DL11EekLsQHdhOFXRvRAOCJw"});
  assert.equal(folder("캠퍼스 자전거 대여료 계산하기"), "캠퍼스-자전거-대여료-계산하기");
  assert.equal(folder("../../..\\연습 / 1: 조건문 🚲"), "연습-1-조건문");
  assert.equal(folder("ＣＯＮ"), "lab-CON");
  assert.equal(folder("com1"), "lab-com1");
  assert.equal(folder(".."), "lab");
  assert.equal(folder("가".repeat(70)), "가".repeat(32));
  assert.equal(folder("한글".normalize("NFD")), "한글");
  assert.equal(safeAssignmentDirectoryName({id: "a", key: "lab01", title: "새 제목"}), "lab01");
});

test("draft bundle assignments are not downloadable until ready", () => {
  const assignment = {
    id: "asn_1",
    title: "Lab",
    deliveryMode: "bundle",
    status: "draft",
  };
  assert.equal(isAssignmentDownloadable(assignment), false);
  assert.equal(isAssignmentDownloadable({ ...assignment, ready: true }), true);
  assert.equal(isAssignmentDownloadable({ ...assignment, status: "open", ready: false }), false);
  assert.equal(isAssignmentDownloadable({ ...assignment, status: "unavailable" }), false);
});

test("result rubric accepts server-side mapping projections", () => {
  const result = normalizeGradeResult({
    result: {
      commit_sha: "a".repeat(40),
      source_digest: "b".repeat(64),
      score: 8,
      max_score: 10,
      rubric: {
        correctness: { score: 6, max_score: 8, feedback: "경계 조건을 확인하세요." },
        style: 2,
      },
      diagnostics: [],
    },
  });
  assert.equal(result?.rubric.length, 2);
  assert.equal(result?.sourceDigest, "b".repeat(64));
  assert.equal(result?.rubric[0]?.name, "correctness");
  assert.equal(result?.rubric[1]?.score, 2);
});

test("array and mapping rubrics retain only public correction fields and valid locations", () => {
  const criterion = { title: "출력 확인", score: 1, max_score: 2, status: "partial",
    feedback: "첫 줄\n둘째 줄", hint: "마지막 줄바꿈을 확인하세요.", path: "src/main.cpp", line: 8, column: 3,
    expected: "private expected", actual: "private actual", stdout: "private stdout" };
  for (const rubric of [[criterion], { output: criterion }]) {
    const item = normalizeGradeResult({ state: "published", rubric })!.rubric[0]!;
    assert.deepEqual(item, { name: "출력 확인", score: 1, maxScore: 2, status: "partial",
      feedback: "첫 줄\n둘째 줄", hint: "마지막 줄바꿈을 확인하세요.", path: "src/main.cpp", line: 8, column: 3 });
    assert.equal("expected" in item, false);
    assert.equal("actual" in item, false);
    assert.equal("stdout" in item, false);
  }
});

test("general diagnostics survive without a path and unsafe locations are omitted", () => {
  const unsafe = ["../main.cpp", "/tmp/private.cpp", "src/../../main.cpp", "C:/private.cpp", "src\\main.cpp",
    "https://example.test/file", "src//main.cpp", "./main.cpp", "src/./main.cpp", "main.cpp\nsecret",
    "src/\u202emain.cpp", "src/\ue000main.cpp", "src/\ud800main.cpp", "x".repeat(513)];
  const result = normalizeGradeResult({ diagnostics: [
    { message: "메모리 제한 초과\n반복문을 확인하세요." },
    ...unsafe.map(path => ({ path, line: 3, column: 2, message: "보존할 일반 피드백" })),
    { path: "src/main.cpp", line: 4, column: 2, end_line: 5, end_column: 3, message: "위치 있는 피드백" },
    { path: "src/main.cpp", message: "" }, null,
  ] })!;
  assert.equal(result.diagnostics.length, unsafe.length + 2);
  assert.equal(result.diagnostics[0]?.message, "메모리 제한 초과\n반복문을 확인하세요.");
  for (const item of result.diagnostics.slice(0, -1)) {
    assert.equal(item.path, undefined); assert.equal(item.line, undefined); assert.equal(item.column, undefined);
  }
  assert.equal(result.diagnostics.at(-1)?.path, "src/main.cpp");
  for (const value of unsafe) assert.equal(resolveAssignmentDiagnosticPath("/workspace/repo", "lab01", value), undefined);
});

test("malformed status and positions never become rubric verdicts or source coordinates", () => {
  for (const status of ["pass", "PASSED", "<script>", true, {}, 1, null]) {
    const result = normalizeGradeResult({ rubric: [{ title: "test", status }] })!;
    assert.equal(result.rubric[0]?.status, undefined);
  }
  for (const position of [0, -1, 1.5, 10_000_001, Infinity, NaN, Number.MAX_SAFE_INTEGER + 1, "2", null]) {
    const fields = { path: "main.cpp", line: position, column: 2, end_line: position, end_column: position };
    const result = normalizeGradeResult({ rubric: [{ ...fields, title: "test" }], diagnostics: [{ ...fields, message: "test" }] })!;
    for (const item of [...result.rubric, ...result.diagnostics]) {
      assert.equal(item.line, undefined); assert.equal(item.column, undefined);
    }
    assert.equal(result.diagnostics[0]?.endLine, undefined);
    const validLine = normalizeGradeResult({ rubric: [{ path: "main.cpp", line: 3, column: position }] })!.rubric[0]!;
    assert.equal(validLine.line, 3); assert.equal(validLine.column, undefined);
  }
});

test("result paths count Unicode characters and accept position bounds shared with the server", () => {
  for (const path of ["x".repeat(512), "😀".repeat(512)]) {
    assert.equal(safeResultPath(path), path);
    const item = normalizeGradeResult({ rubric: [{ path, line: 10_000_000, column: 10_000_000 }] })!.rubric[0]!;
    assert.equal(item.path, path); assert.equal(item.line, 10_000_000); assert.equal(item.column, 10_000_000);
  }
  assert.equal(safeResultPath("😀".repeat(513)), undefined);
});
