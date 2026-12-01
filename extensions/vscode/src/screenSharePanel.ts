function previewControls(): void {
  const host = (window as unknown as {acquireVsCodeApi(): {postMessage(value: unknown): void}}).acquireVsCodeApi();
  const preview = document.getElementById("preview") as HTMLImageElement;
  const start = document.getElementById("start") as HTMLButtonElement;
  start.onclick = () => { start.disabled = true; host.postMessage({action:"approve"}); };
  document.getElementById("stop")!.onclick = () => host.postMessage({action:"stop"});
  window.addEventListener("message", async ({data}) => {
    if (data.type !== "frame") return;
    preview.src = "data:image/jpeg;base64," + data.frame;
    try { await preview.decode(); start.disabled = false; } catch { host.postMessage({action:"stop"}); }
  });
  host.postMessage({action:"ready"});
}
export function screenSharePanel(recipient: string, course: string, nonce: string): string {
  const safe = (s: string) => s.replace(/[&<>"']/g,c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]!));
  return `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; img-src data:"><style nonce="${nonce}">body{font:var(--vscode-font-size)/1.5 var(--vscode-font-family);color:var(--vscode-foreground);padding:12px}img{max-width:100%;max-height:45vh}button{padding:8px;margin:4px;background:var(--vscode-button-background);color:var(--vscode-button-foreground);border:1px solid var(--vscode-contrastBorder,transparent)}button:disabled{opacity:.55}</style></head><body><h2>IDE 창 공유</h2><p>${safe(course)} · ${safe(recipient)} 교수자</p><p>이 창에 보이는 코드, 파일명, 터미널 출력이 공유됩니다. 소리와 다른 앱은 포함되지 않습니다. 시작하면 편집기로 돌아갑니다. 상태 표시줄의 공유 중지를 눌러 언제든 종료하세요.</p><p id="status" role="status">나에게만 보이는 미리보기</p><img id="preview" alt="공유할 IDE 창 미리보기"><div><button id="start" disabled>이 교수자에게 공유 시작</button><button id="stop">취소 · 즉시 중지</button></div><script nonce="${nonce}">(${previewControls.toString()})();</script></body></html>`;
}
