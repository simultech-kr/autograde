export type ShareAction = "poll" | "approve" | "decline" | "offer" | "stop";
export interface ShareSignal {
  share: {share_id: string; status: "requested" | "approved" | "offered" | "answered" | "stopped" | "declined";
    instructor_name: string; course_key: string; expires_at: string; answer?: string} | null;
  ice_servers?: RTCIceServer[];
}
const statuses = new Set(["requested", "approved", "offered", "answered", "stopped", "declined"]);
function record(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === "object" && !Array.isArray(value));
}
export function relayServers(raw: unknown): RTCIceServer[] {
  if (!Array.isArray(raw) || !raw.length || raw.length > 6) throw new Error("교내 TURN 설정을 확인하세요.");
  return raw.map(server => {
    if (!record(server) || !Array.isArray(server.urls) || !server.urls.length || server.urls.length > 8
      || !server.urls.every(url => typeof url === "string" && /^turns?:(?:\[[0-9a-f:]+\]|[a-z0-9.-]+)(?::\d{1,5})?(?:\?transport=(?:tcp|udp))?$/i.test(url))
      || typeof server.username !== "string" || !server.username || typeof server.credential !== "string" || !server.credential) throw new Error("교내 TURN 연결 정보를 확인하세요.");
    return {urls: server.urls as string[], username: server.username, credential: server.credential};
  });
}
export function relayVideoSdp(value: unknown, direction: "sendonly" | "recvonly"): value is string {
  if (typeof value !== "string" || !value || value.length > 65536) return false;
  const lines = value.split(/\r?\n/);
  const media = lines.filter(line => line.startsWith("m="));
  const candidates = lines.filter(line => line.startsWith("a=candidate:"));
  return media.length === 1 && media[0]!.startsWith("m=video ") && lines.includes("a=" + direction)
    && !lines.some(line => ["a=sendrecv", "a=inactive", direction === "sendonly" ? "a=recvonly" : "a=sendonly"].includes(line))
    && candidates.length > 0 && candidates.every(line => / typ relay(?: |$)/.test(line));
}
export function parseShareSignal(raw: unknown): ShareSignal {
  if (!record(raw)) throw new Error("화면 공유 서버 응답을 확인하세요.");
  if (raw.share === null) return {share: null};
  const s = raw.share;
  if (!record(s) || typeof s.share_id !== "string" || !/^[a-zA-Z0-9_-]{1,128}$/.test(s.share_id)
    || typeof s.status !== "string" || !statuses.has(s.status) || typeof s.instructor_name !== "string" || !s.instructor_name.trim()
    || typeof s.course_key !== "string" || !s.course_key || typeof s.expires_at !== "string" || !Number.isFinite(Date.parse(s.expires_at))
    || s.answer != null && !relayVideoSdp(s.answer, "recvonly")) throw new Error("화면 공유 세션을 확인하세요.");
  return {share: {share_id:s.share_id, status:s.status as NonNullable<ShareSignal["share"]>["status"],
    instructor_name:s.instructor_name, course_key:s.course_key, expires_at:s.expires_at,
    ...(s.answer ? {answer: s.answer as string} : {})}, ...(raw.ice_servers ? {ice_servers: relayServers(raw.ice_servers)} : {})};
}
