// Both test peers read credentials and exchange empty markers in this directory.
const fs = require("node:fs");
const path = require("node:path");
const {execFileSync} = require("node:child_process");

function readPrivateFixture(file) {
  const directory = path.dirname(path.resolve(file));
  const folder = fs.lstatSync(directory);
  const info = fs.lstatSync(file);
  if (!folder.isDirectory() || !info.isFile() || info.nlink !== 1 || info.size > 8192) {
    throw new Error("Use the regular fixture file and its private parent directory.");
  }
  if (process.platform === "win32") {
    // POSIX permission bits on Windows do not describe access to the test key.
    const script = `
      $ErrorActionPreference = 'Stop'
      $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
      $allowed = @($sid, 'S-1-5-18', 'S-1-5-32-544')
      $type = [Security.Principal.SecurityIdentifier]
      $file = $env:AUTOGRADE_TEST_FIXTURE_PATH
      foreach ($item in @($file, [IO.Path]::GetDirectoryName($file))) {
        $acl = Get-Acl -LiteralPath $item
        if ($acl.GetOwner($type).Value -notin $allowed -or -not $acl.Access) { exit 1 }
        foreach ($ace in $acl.GetAccessRules($true, $true, $type)) {
          if ($ace.AccessControlType -eq 'Allow' -and $ace.IdentityReference.Value -notin $allowed) { exit 1 }
        }
      }`;
    const powershell = path.join(process.env.SystemRoot, "System32/WindowsPowerShell/v1.0/powershell.exe");
    try {
      execFileSync(powershell, ["-NoProfile", "-NonInteractive", "-Command", script], {
        stdio:"ignore", env:{...process.env, AUTOGRADE_TEST_FIXTURE_PATH:path.resolve(file)}
      });
    } catch {
      throw new Error("The fixture file and parent directory require a private Windows ACL for the test user.");
    }
  } else if ([info,folder].some(stat => stat.uid !== process.getuid() || (stat.mode & 0o077))) {
    throw new Error("Use an owner-only fixture file (0600) and directory (0700).");
  }
  const fixture = JSON.parse(fs.readFileSync(file, "utf8"));
  if (!/^http:\/\/127\.0\.0\.1:[0-9]+\/?$/.test(fixture.base_url) || !/^[\w-]{40,128}$/.test(fixture.fixture_key)
      || !/^synthetic-(macos|windows|wslg|linux)-001$/.test(fixture.client_session_id) || fixture.course_key !== "come3105" || fixture.student_key !== "20260001") {
    throw new Error("Use only the isolated loopback synthetic fixture.");
  }
  return fixture;
}
module.exports = {readPrivateFixture};
