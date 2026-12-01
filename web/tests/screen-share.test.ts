import test from "node:test";
import assert from "node:assert/strict";
import {relayConfig, requireRelayVideo} from "../src/features/classroom/screenShare.ts";

test("viewer can connect only through the institution relay with issued credentials", () => {
  const server = {urls:["turn:192.168.1.20:3478?transport=udp"],username:"fixture",credential:"test"};
  assert.equal(relayConfig([server]).iceTransportPolicy, "relay");
  for (const url of ["stun:192.168.1.20:3478","turn:8.8.8.8:3478","turn:172.40.0.1:3478","turn:192.168.1.999:3478"]) {
    assert.throws(() => relayConfig([{...server,urls:[url]}]));
  }
  assert.throws(() => relayConfig([server,server]));
  assert.throws(() => relayConfig([{...server,credential:""}]));
});
test("the classroom viewer accepts only one directional video stream with relay candidates", () => {
  const offer = "m=video 9 UDP/TLS/RTP/SAVPF 96\r\na=sendonly\r\na=candidate:1 1 udp 1 192.168.1.20 42000 typ relay\r\n";
  requireRelayVideo(offer,"sendonly");
  assert.throws(() => requireRelayVideo(offer,"recvonly"));
  assert.throws(() => requireRelayVideo(offer + "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\n","sendonly"));
  assert.throws(() => requireRelayVideo(offer.replace("typ relay","typ host"),"sendonly"));
});
