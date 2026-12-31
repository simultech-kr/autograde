"""Embed the reviewed R2 field check under site/ with the edition set by the desk."""
from base64 import b64encode
from hashlib import sha256


# docs/testing/assets/grade181/media.sha256, standalone R2 START.html.
PIN = "bb35ba3b1d5bb585fa228e7f07972c8903aa415bd8ff56baf4f15542719c17ab"
ERROR = "현장 점검 도구 2판의 원본과 지문을 확인하세요."

_RETURN = """<div class="wrap screen">
<a id="deskBack" href="../START.html">← 설치판 선택으로 돌아가기</a>
<div id="chooseSite" class="panel" role="status"><h1>설치판을 먼저 선택하세요</h1>
<p>시작 화면에서 설치한 판을 선택한 뒤 현장 점검을 여세요. Google 기능을 꺼 둔 경우에도 처음 설치한 판을 선택하세요.</p></div>
</div>"""
_STYLE = """
#deskBack{display:inline-flex;align-items:center;min-height:46px;font-weight:650;color:var(--primary);text-underline-offset:3px}
#chooseSite{margin-top:1rem}
.choices label:has(input[name=edition]){cursor:default}
"""

# Keep the hash reserved for the edition. Navigating between sections must
# neither clear the current review nor open the page for the wrong edition.
_NAV = """
  for (const link of links) {
    const section = document.querySelector(link.hash);
    link.dataset.section = section.id;
    section.tabIndex = -1;
    link.addEventListener("click", event => {
      event.preventDefault();
      section.focus({preventScroll:true});
      section.scrollIntoView();
    });
  }
"""
_ROUTE = """
  function route() {
    const key = location.hash.slice(1);
    edition = Object.hasOwn(names, key) ? key : null;
    const dialog = $("confirm");
    dialog.onclose = null;
    if (dialog.open) dialog.close();
    const platform = new URLSearchParams(location.search).get("platform");
    const suffix = platform === "mac" || platform === "ubuntu" ? "-" + platform : "";
    $("deskBack").setAttribute("href", edition ? "../START.html#site-" + edition + suffix : "../START.html");
    $("deskBack").onclick = (event) => {
      event.preventDefault();
      ask(() => location.assign($("deskBack").href), () => {});
    };
    $("chooseSite").hidden = !!edition;
    document.querySelector("nav").hidden = !edition;
    document.querySelector("main").hidden = !edition;
    $("select").disabled = !edition;
    if (!edition) {
      forgetReference();
      invalidate(false);
      resetInput();
      set("command", "");
      set("copied", "");
      set("selected", "");
      $("tasks").replaceChildren();
      boxes = [];
      for (const radio of document.querySelectorAll("input[name=edition]")) radio.checked = false;
      return;
    }
    for (const link of links) link.setAttribute("href", "#" + edition);
    clear();
    current();
  }
  window.addEventListener("pageshow", route);
  window.addEventListener("hashchange", route);
  route();"""


def _once(body, before, after):
    if body.count(before) != 1:
        raise ValueError(ERROR)
    return body.replace(before, after)


def _hash(html, tag):
    content = html.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
    return "sha256-" + b64encode(sha256(content.encode()).digest()).decode()


def adapt(page: bytes) -> bytes:
    """Return the offline desk variant without changing the supplied kit or its CLI."""
    if not isinstance(page, bytes) or sha256(page).hexdigest() != PIN:
        raise ValueError(ERROR)
    original = page.decode()
    text = _once(original, "</style>", _STYLE + "</style>")
    text = _once(text, '<nav aria-label="점검 순서">', _RETURN + '\n<nav aria-label="점검 순서" hidden>')
    text = _once(text, '<main class="wrap">', '<main class="wrap" hidden>')
    text = _once(text, "<p>설치한 판을 선택하세요.", "<p>시작 화면에서 선택한 판입니다. 다른 판은 시작 화면에서 선택하세요.")
    text = _once(text, 'value="standard" checked>', 'value="standard" disabled autocomplete="off">')
    text = _once(text, 'value="google">', 'value="google" disabled autocomplete="off">')
    text = _once(text, "도구 폴더에서 설치 계정으로 Bash를 엽니다.",
                 "설치 계정으로 <b>site 폴더</b>에서 Bash를 열고 아래 명령을 실행하세요.")
    text = _once(text, 'let edition = "standard",', 'let edition = null,')
    text = _once(text, '    edition = "standard"; scope = "local";', '    scope = "local";')
    text = _once(text, 'document.querySelectorAll(\'input[type="radio"]\')',
                 'document.querySelectorAll(\'input[name="scope"]\')')
    text = _once(text, '''      if (radio.name === "edition") {
        ask(() => {edition = field("edition"); configure();}, () => select("edition",edition));
      } else {''', '      if (edition) {')
    text = _once(text, "  function progress() {", "  function progress() {\n    if (!edition) return;")
    text = _once(text, "  function current() {", _NAV + "  function current() {\n    if (!edition) return;")
    text = _once(text, "document.querySelector(x.hash)", "$(x.dataset.section)")
    text = _once(text, '''  window.addEventListener("pageshow",() => {clear(); current();});
  clear();
  current();''', _ROUTE)
    for tag in ("style", "script"):
        text = _once(text, _hash(original, tag), _hash(text, tag))
    return text.encode()
