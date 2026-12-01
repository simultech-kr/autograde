import test from "node:test";
import assert from "node:assert/strict";
import {parseShareSignal, relayServers, relayVideoSdp} from "../screenShare";
import {screenSharePanel} from "../screenSharePanel";

const sdp = "v=0\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\na=sendonly\r\na=candidate:1 1 udp 123 192.168.1.9 5222 typ relay\r\n";
const share = {share_id:"s1",status:"requested",instructor_name:"교수",course_key:"come2201",expires_at:new Date().toISOString()};
test("student offer contains exactly one sendonly relay video and no additional tracks", () => {
  assert.equal(relayVideoSdp(sdp,"sendonly"),true);
  for (const invalid of [sdp+"m=audio 9 x",sdp+"m=application 9 x",sdp.replace("typ relay","typ host"),sdp+"a=candidate:1 1 udp 2 127.0.0.1 2020 typ srflx", sdp.replace("a=sendonly","a=sendrecv"),sdp+"a=recvonly",sdp.split("a=candidate:")[0]]) {
    assert.equal(relayVideoSdp(invalid,"sendonly"),false);
  }
  assert.equal(relayVideoSdp(sdp.replace("sendonly","recvonly"),"recvonly"),true);
});
test("missing, STUN, and malformed TURN configurations fail before offer", () => {
  const good = {urls:["turn:192.168.1.1:3478?transport=udp"],username:"student",credential:"temporary"};
  assert.deepEqual(relayServers([good]),[good]);
  for(const invalid of [null,[],[{...good,urls:[good.urls[0],"stun:host"]}],[{...good,urls:["https://host"]}],[{...good,credential:""}],[{...good,urls:["turn:foo:bar@host"]}]]) assert.throws(()=>relayServers(invalid));
  assert.deepEqual(parseShareSignal({share:null}),{share:null});
  assert.deepEqual(parseShareSignal({share}),{share});
  assert.throws(()=>parseShareSignal({share:{...share,answer:sdp}}));
});
test("preview is local and protects instructor-supplied text; start disabled until a real image decodes", () => {
  const html=screenSharePanel("<img src=x>","course & section","ac9");
  assert.match(html,/&lt;img src=x&gt;/);
  assert.match(html,/default-src 'none'/);
  assert.match(html,/<button id="start" disabled>/);
  assert.match(html,/preview.decode\(\)/);
  assert.doesNotMatch(html,/RTCPeerConnection|getDisplayMedia|getUserMedia|<audio|<video|<iframe/);
});
