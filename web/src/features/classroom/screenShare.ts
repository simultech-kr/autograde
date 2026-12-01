import {classroomURL} from "../../lib/api/classroom.ts";

const states = ["requested", "approved", "offered", "answered", "declined", "stopped"] as const;
export type ShareState = typeof states[number];
export type Share = {share_id: string; status: ShareState; offer?: string};
type Action = "request" | "poll" | "answer" | "stop";

export async function shareSignal(scope: {course: string; student: string; csrf: string}, action: Action, id?: string, sdp?: string) {
  const url = classroomURL(scope.course, "", "/students/" + encodeURIComponent(scope.student) + "/screen-share");
  const response = await fetch(url, {
    method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error",
    keepalive: action === "stop", signal: AbortSignal.timeout(6000),
    headers: {"Content-Type": "application/json", Accept: "application/json"},
    body: JSON.stringify({csrf: scope.csrf, action, share_id: id, sdp}),
  });
  if (!response.ok) {
    if (response.status === 403 || response.status === 404) throw new Error("담당 교수자 계정과 교실망 연결을 확인하세요.");
    if (response.status === 409) throw new Error("사용 중인 공유 요청 또는 학생 IDE 연결을 확인하세요.");
    throw new Error("화면 공유 서버에 연결하지 못했습니다.");
  }
  const body = await response.json();
  if (!body || typeof body !== "object" || !("share" in body)) throw new Error("공유 상태를 확인할 수 없습니다.");
  const share = body.share;
  if (share !== null && (!share || typeof share.share_id !== "string" || !share.share_id ||
    share.course_key !== scope.course || (id && id !== share.share_id) || !states.includes(share.status) ||
    (share.offer !== undefined && typeof share.offer !== "string"))) throw new Error("공유 요청의 수업 또는 상태가 변경되었습니다.");
  return {share: share as Share | null, ice: body.ice_servers as unknown};
}

/** The institution policy emits one literal LAN relay. Never use browser defaults or an external ICE service. */
export function relayConfig(value: unknown): RTCConfiguration {
  if (!Array.isArray(value) || value.length !== 1) throw new Error("교내 TURN 릴레이 설정이 필요합니다.");
  const entry = value[0];
  if (!entry || !Array.isArray(entry.urls) || entry.urls.length !== 1 || typeof entry.urls[0] !== "string" ||
      typeof entry.username !== "string" || !entry.username || typeof entry.credential !== "string" || !entry.credential) throw new Error("교내 릴레이 자격을 확인할 수 없습니다.");
  const uri = /^turns?:(\d+\.\d+\.\d+\.\d+|\[f[cd][0-9a-f:]+\])(?::([0-9]+))?(?:\?transport=(?:tcp|udp))?$/i.exec(entry.urls[0]);
  const octets = uri?.[1].split(".").map(Number);
  const privateV4 = octets?.length === 4 && octets.every(n => Number.isInteger(n) && n >= 0 && n <= 255)
    && (octets[0] === 10 || octets[0] === 172 && octets[1] >= 16 && octets[1] <= 31 || octets[0] === 192 && octets[1] === 168);
  if (!uri || (!privateV4 && !uri[1].startsWith("[")) || uri[2] && (+uri[2] < 1 || +uri[2] > 65535)) throw new Error("교내 릴레이 주소가 올바르지 않습니다.");
  return {iceTransportPolicy: "relay", iceServers: [{urls: entry.urls[0], username: entry.username, credential: entry.credential}]};
}

export function requireRelayVideo(sdp: string, direction: "recvonly" | "sendonly") {
  const lines = sdp.split(/\r?\n/);
  const media = lines.filter(line => line.startsWith("m="));
  const candidates = lines.filter(line => line.startsWith("a=candidate:"));
  if (media.length !== 1 || !media[0].startsWith("m=video ") ||
      !lines.includes("a=" + direction) || !candidates.length || candidates.some(line => !/ typ relay(?: |$)/.test(line))) {
    throw new Error("교내 영상 릴레이 경로를 확인하지 못했습니다.");
  }
}

export function gatherRelay(peer: RTCPeerConnection): Promise<void> {
  return new Promise((resolve, reject) => {
    function finish(error?: Error) {
      clearTimeout(timer);
      peer.removeEventListener("icegatheringstatechange", check);
      peer.removeEventListener("signalingstatechange", check);
      if (error) reject(error); else resolve();
    }
    function check() {
      if (peer.signalingState === "closed") finish(new Error("화면 공유가 종료되었습니다."));
      else if (peer.iceGatheringState === "complete") finish();
    }
    const timer = setTimeout(() => finish(new Error("교내 릴레이 연결 시간이 초과되었습니다.")), 8000);
    peer.addEventListener("icegatheringstatechange", check);
    peer.addEventListener("signalingstatechange", check);
    check();
  });
}
