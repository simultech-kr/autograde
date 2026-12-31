  // This lookup never identifies a school or a user. Each value represents one
  // standard or Google distribution, not the machine on which it was installed.
  const release = @RELEASE@;
  const fingerprint = $("fingerprint");
  function matchInstallation() {
    const active = mode === "upgrade";
    $("identify").hidden = !active;
    if (!active) return true;
    const value = fingerprint.value.trim().toLowerCase();
    const message = $("matched");
    let match = null;
    let problem = "";
    if (fingerprint.value) {
      if (!/^[0-9a-f]{16}$/.test(value)) {
        problem = "설치본 지문 16자리를 확인하세요. ZIP 파일 지문은 여기에 사용하지 않습니다.";
      } else if (!Object.hasOwn(release.installed, value)) {
        problem = "이 갱신 도구에서 확인할 수 없는 버전입니다. 설치 당시의 원본과 안내서를 확인하세요.";
      } else {
        match = release.installed[value];
        const edition = selected("edition");
        if (edition && edition !== match.edition) {
          problem = "선택한 판과 다릅니다. " + editions[match.edition] + " 선택 여부와 지문을 다시 확인하세요.";
        } else {
          if (!edition) document.querySelector('input[value="' + match.edition + '"]').checked = true;
          if (match.version === release.to) problem = "이미 이 버전입니다. 갱신할 필요가 없습니다.";
        }
      }
    }
    const installed = match ? editions[match.edition] + " · " + match.version + "\n" : "";
    message.textContent = installed + (problem || (match ? "갱신 대상과 일치합니다." : ""));
    const current = !!match && match.version === release.to && selected("edition") === match.edition;
    message.dataset.state = current ? "current" : problem ? "mismatch" : "matched";
    fingerprint.setAttribute("aria-invalid", String(!!problem && !current));
    $("openCurrent").hidden = !current;
    $("clearFingerprint").hidden = !fingerprint.value;
    return !problem;
  }
  fingerprint.addEventListener("input", configure);
  $("clearFingerprint").onclick = () => {
    fingerprint.value = "";
    configure();
    fingerprint.focus();
  };
  $("openCurrent").onclick = () => {
    choose("site");
    buttons.find(tab => tab.dataset.mode === "site").focus();
  };
