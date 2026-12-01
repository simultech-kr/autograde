// With a synthetic packaged IDE sender, a production Next build, and the local
// serve_screen_share_fixture.py bridge. Never run this against student data.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const {randomBytes} = require("node:crypto");
const {once} = require("node:events");
const {setTimeout:delay} = require("node:timers/promises");
const {readPrivateFixture} = require("./ide/check-screen-share-fixture.cjs");

function loopback(value) {
  const url = new URL(value);
  assert(url.hostname === "127.0.0.1" && url.protocol === "http:" && url.port && url.href === url.origin + "/");
  return url;
}
async function main() {
  const args = process.argv.slice(2);
  const syncViewer = args.at(-1) === "--sync-viewer";
  if (syncViewer) args.pop();
  const [file, nextArg, moduleName = "playwright", executablePath] = args;
  const markers = [];
  function mark(suffix) {
    if (!syncViewer) return;
    const marker = file + suffix;
    fs.writeFileSync(marker, "", {flag:"wx", mode:0o600});
    markers.push(marker);
  }
  async function waitForMarker(suffix) {
    const deadline = Date.now() + 45000;
    while (!fs.existsSync(file + suffix)) {
      assert(Date.now() < deadline, "Timed out waiting for " + suffix);
      await delay(100);
    }
  }
  const info = readPrivateFixture(file);
  const next = loopback(nextArg), fixture = loopback(info.base_url);
  const gate = randomBytes(24).toString("hex");
  const proxy = http.createServer((req, res) => {
    if (req.headers.cookie !== "viewer_fixture=" + gate) { res.writeHead(403).end(); return; }
    const api = req.url.startsWith("/instructor/api/v1/");
    if (!api && !req.url.startsWith("/app")) { res.writeHead(404).end(); return; }
    const headers = {...req.headers}; delete headers.cookie; delete headers.authorization;
    headers.host = (api ? fixture : next).host;
    if (api) headers["x-autograde-fixture-key"] = info.fixture_key;
    const upstream = http.request({hostname:"127.0.0.1", port:(api ? fixture : next).port, path:req.url, method:req.method, headers}, reply => {
      res.writeHead(reply.statusCode, reply.headers); reply.pipe(res);
    });
    upstream.on("error", () => {if (!res.headersSent) res.writeHead(502); res.end();});
    res.on("close", () => upstream.destroy()); req.pipe(upstream);
  });
  proxy.listen(0, "127.0.0.1"); await once(proxy, "listening");
  const origin = "http://127.0.0.1:" + proxy.address().port;
  let browser;
  try {
    const {chromium} = require(moduleName.startsWith(".") ? path.resolve(moduleName) : moduleName);
    browser = await chromium.launch({executablePath, headless:true});
    const context = await browser.newContext({locale:"ko-KR", serviceWorkers:"block"});
    await context.addCookies([{name:"viewer_fixture", value:gate, url:origin, httpOnly:true, sameSite:"Strict"}]);
    await context.addInitScript(() => {
      const Native = RTCPeerConnection;
      window.rtcTestPeers = [];
      window.RTCPeerConnection = class extends Native {
        constructor(config) {super(config); window.rtcTestPeers.push(this);}
      };
    });
    const page = await context.newPage();
    page.setDefaultTimeout(30000);
    await page.goto(origin + "/app/classroom?course_key=" + info.course_key);
    await page.locator('[data-student="' + info.student_key + '"]').click();
    await page.getByRole("button", {name:"IDE 요청", exact:true}).click();
    const requested = page.waitForResponse(r => r.request().method() === "POST" &&
      r.url().endsWith("/screen-share") && r.request().postDataJSON()?.action === "request");
    await page.getByRole("button", {name:"IDE 창 공유 요청"}).click();
    assert.equal((await requested).status(), 200, "The instructor's share request must be accepted");
    console.log("Teacher request sent; waiting for the synthetic IDE approval");
    if (syncViewer) await waitForMarker(".student-previewed");
    assert(await page.locator("video").evaluate(v => v.hidden && !v.srcObject && !v.videoWidth
      && window.rtcTestPeers.length === 0), "The instructor must have no peer or video before student approval");
    mark(".viewer-before-approval");
    await page.waitForFunction(() => {
      const video = document.querySelector("video"); return video?.videoWidth > 0 && video.readyState >= 2;
    }, null, {timeout:55000}).catch(async error => {
      const state = await page.getByRole("region", {name:"실습 화면"}).getByRole("status").textContent();
      const peers = await page.evaluate(async () => Promise.all(window.rtcTestPeers.map(async peer => {
        const stats = [...(await peer.getStats()).values()];
        const video = stats.find(s => s.type === "inbound-rtp" && s.kind === "video");
        return {state:peer.connectionState, ice:peer.iceConnectionState, packets:video?.packetsReceived || 0, frames:video?.framesDecoded || 0};
      })));
      throw new Error(error.message + " · CMS: " + state + " · RTC " + JSON.stringify(peers));
    });
    await page.evaluate(() => {
      const canvas = document.createElement("canvas"); canvas.width = 64; canvas.height = 40;
      const ctx = canvas.getContext("2d", {willReadFrequently:true});
      window.sampleVideoFixture = () => {
        const video = document.querySelector("video");
        ctx.drawImage(video,0,0,64,40);
        return ctx.getImageData(0,0,64,40).data;
      };
      window.firstVideoFixture = window.sampleVideoFixture();
    });
    mark(".viewer-ready");
    if (syncViewer) {
      await waitForMarker(".student-edited");
    } else {
      await new Promise(resolve => setTimeout(resolve,6500));
    }
    const result = await page.evaluate(async () => {
      const video = document.querySelector("video"), peer = window.rtcTestPeers.at(-1);
      let changed = 0;
      const end = Date.now() + 9000;
      while (Date.now() < end && video.srcObject) {
        await new Promise(resolve => setTimeout(resolve,300));
        if (!video.srcObject) break;
        const pixels = window.sampleVideoFixture(), initial = window.firstVideoFixture;
        let count = 0;
        for (let i=0;i<pixels.length;i+=4) {
          if (Math.abs(pixels[i]-initial[i])+Math.abs(pixels[i+1]-initial[i+1])+Math.abs(pixels[i+2]-initial[i+2]) > 60) count++;
        }
        changed = Math.max(changed,count);
        if (changed >= 30 && video.getVideoPlaybackQuality().totalVideoFrames >= 3) break;
      }
      delete window.sampleVideoFixture;
      delete window.firstVideoFixture;
      const stats = await peer.getStats();
      const inbound = [...stats.values()].find(s => s.type === "inbound-rtp" && s.kind === "video");
      const tracks = peer.getReceivers().map(r => r.track.kind);
      const pair = [...stats.values()].find(s=>s.type==="candidate-pair" && s.state==="succeeded" && s.nominated);
      return {decoded:inbound?.framesDecoded ?? 0, changed, tracks,
        local:stats.get(pair?.localCandidateId)?.candidateType, remote:stats.get(pair?.remoteCandidateId)?.candidateType};
    });
    assert(result.decoded >= 3 && result.changed >= 30, "At least three decoded frames and a change of the synthetic IDE content are required");
    assert.deepEqual(result.tracks,["video"],"Only the student IDE video track may reach the instructor");
    assert.deepEqual([result.local,result.remote],["relay","relay"]);
    mark(".viewer-seen");
    await page.waitForFunction(() => {
      const v = document.querySelector("video"); return v && v.srcObject === null && v.hidden;
    }, null, {timeout:35000});
    console.log(JSON.stringify({empty_before_approval:true, approved_video:true, ...result, student_stop_cleared_viewer:true}));
  } finally {
    for (const marker of markers) fs.rmSync(marker, {force:true});
    await browser?.close(); proxy.closeAllConnections(); proxy.close();
  }
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
