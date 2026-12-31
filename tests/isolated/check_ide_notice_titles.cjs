// Feed a real synthetic catalog to the compiled extension. Stub just the desktop UI.
const assert = require("node:assert/strict");
const loader = require("node:module");
const path = require("node:path");
const { response, title, previous, current } = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const compiled = process.argv[2];
const { parseAcceptedAssignments } = require(path.join(compiled, "acceptedAssignmentCatalog"));
const entries = parseAcceptedAssignments(response);
assert.equal(entries.length, 2);
const events = [];
let selection, confirm = false;
const window = {
  async showQuickPick(items) {
    assert.equal(items.find(it => it.entry.assignmentId === previous).label, "과제 01 · " + title);
    assert.equal(items.find(it => it.entry.assignmentId === current).label, "과제 02 · " + title);
    return items.find(it => it.entry.assignmentId === selection);
  },
  async showInformationMessage(text, options, action) {
    assert.ok(text.includes("과제 01 · " + title));
    assert.equal(options.modal, true);
    assert.equal(action, "새 수령 코드 입력");
    return confirm ? action : undefined;
  }
};
const original = loader._load;
loader._load = function (name, ...args) {
  return name === "vscode" ? { window } : original.call(this, name, ...args);
};
const { showAcceptedAssignments } = require(path.join(compiled, "acceptedAssignments"));
loader._load = original;
const client = { getBaseUrl: () => "https://portal.example.invalid", tokens: { getSessionGeneration: () => 1 },
  getAcceptedAssignmentCatalog: async () => entries };
async function select(id) {
  selection = id;
  await showAcceptedAssignments(client, async value => events.push(["open", value]), async () => events.push(["claim"]));
}
(async () => {
  await select(current);
  assert.deepEqual(events, [["open", current]]);
  await select(previous);
  assert.deepEqual(events, [["open", current]]);
  confirm = true;
  await select(previous);
  assert.deepEqual(events, [["open", current], ["claim"]]);
})().catch(error => { console.error(error); process.exitCode = 1; });
