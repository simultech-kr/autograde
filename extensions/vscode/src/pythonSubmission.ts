import type { SubmissionBundle } from "./bundle";

/** Numbered browser downloads at the assignment root, never a nested helper or main2.py. */
export function isPythonDownloadCopy(relativePath: string): boolean {
  return /^main(?: ?\([0-9]+\)|[ -][0-9]+)\.py$/i.test(relativePath);
}

/** Only the explicit second action allows the normal ownership confirmation to follow. */
export async function reviewPythonDownloads(
  bundle: Pick<SubmissionBundle, "excludedPythonDownloads" | "filePaths">,
  choose: (message: string, detail: string, review: string, proceed: string) => PromiseLike<string | undefined>,
  openMain: () => Promise<void>,
  isCurrent: () => boolean,
): Promise<boolean> {
  if (!isCurrent()) return false;
  const count = bundle.excludedPythonDownloads;
  if (!count) return true;
  if (!bundle.filePaths?.includes("main.py")) {
    throw new Error("과제 폴더에 번호가 붙은 사본만 있고 최상위 main.py가 없어 제출을 중단했습니다. 제출할 코드를 main.py로 저장한 뒤 다시 제출하세요.");
  }
  const review = "main.py 열고 확인";
  const proceed = "사본 제외하고 계속";
  const choice = await choose(
    `main.py의 다운로드 사본이 ${count}개 있습니다.`,
    [
      "웹에서 만든 Python 표준 입출력 과제는 과제 폴더 최상위의 main.py만 채점합니다.",
      "main (1).py처럼 번호가 붙은 사본은 제출하지 않습니다. 다른 제출 대상 파일은 함께 보냅니다.",
      "수정한 코드가 사본에 있다면 제출을 멈추고 학습 홈의 ‘연습한 .py 가져오기’에서 비교하세요. main.py에 적용하고 저장한 뒤 다시 제출하세요.",
    ].join("\n\n"),
    review, proceed,
  );
  if (!isCurrent()) return false;
  if (choice === review) await openMain();
  return choice === proceed;
}
