"use client";

import {useEffect, useRef, useState} from "react";
import {gatherRelay, relayConfig, requireRelayVideo, shareSignal, type Share} from "./screenShare.ts";
import styles from "./classroom.module.css";

type Scope = {course: string; student: string; csrf: string};
type Viewer = {id?: string; peer?: RTCPeerConnection; timer?: ReturnType<typeof setTimeout>};

export function ClassroomScreenShare(scope: Scope) {
  const active = useRef<Viewer | null>(null), video = useRef<HTMLVideoElement>(null);
  const [message, setMessage] = useState("승인한 학생의 Autograde IDE 창을 실시간으로 봅니다.");
  const [busy, setBusy] = useState(false);
  const [hasVideo, setHasVideo] = useState(false);

  function release(item: Viewer) {
    clearTimeout(item.timer);
    if (item.peer) {
      item.peer.ontrack = null;
      item.peer.onconnectionstatechange = null;
      item.peer.close();
    }
    const stream = video.current?.srcObject;
    if (stream && stream instanceof MediaStream) {
      for (const track of stream.getTracks()) {
        track.onended = null;
        track.stop();
      }
    }
    if (video.current) video.current.srcObject = null;
    if (item.id) void shareSignal(scope, "stop", item.id).catch(() => {});
  }
  function end(item: Viewer, text: string) {
    if (active.current !== item) return;
    active.current = null;
    release(item); setBusy(false); setHasVideo(false); setMessage(text);
  }
  useEffect(() => {
    function leave() {
      if (active.current) end(active.current, "화면 공유를 종료했습니다.");
    }
    function hidden() { if (document.hidden) leave(); }
    window.addEventListener("pagehide", leave);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      window.removeEventListener("pagehide", leave);
      document.removeEventListener("visibilitychange", hidden);
      const previous = active.current; active.current = null;
      if (previous) release(previous);
    };
  }, [scope.course, scope.student, scope.csrf]);

  async function answer(item: Viewer, offer: string, ice: unknown) {
    requireRelayVideo(offer, "sendonly");
    const peer = new RTCPeerConnection(relayConfig(ice)); item.peer = peer;
    peer.onconnectionstatechange = () => {
      if (["failed", "disconnected"].includes(peer.connectionState)) end(item, "학생 IDE와의 연결이 끊어졌습니다.");
    };
    peer.ontrack = event => {
      if (active.current !== item || event.track.kind !== "video" || !video.current) return;
      event.track.onended = () => end(item, "학생이 화면 공유를 종료했습니다.");
      video.current.srcObject = new MediaStream([event.track]);
      setHasVideo(true);
      void video.current.play().catch(() => end(item, "브라우저에서 공유 영상을 재생할 수 없습니다."));
    };
    const current = () => active.current === item;
    await peer.setRemoteDescription({type:"offer", sdp:offer});
    if (!current()) return;
    const transceiver = peer.getTransceivers()[0];
    transceiver.direction = "recvonly";
    const description = await peer.createAnswer();
    if (!current()) return;
    await peer.setLocalDescription(description);
    await gatherRelay(peer);
    if (!current()) return;
    const sdp = peer.localDescription?.sdp || "";
    requireRelayVideo(sdp, "recvonly");
    await shareSignal(scope, "answer", item.id, sdp);
  }

  function observe(item: Viewer, share: Share | null, ice: unknown) {
    if (active.current !== item) return;
    if (!share || share.status === "stopped" || share.status === "declined") {
      end(item, share?.status === "declined" ? "학생이 공유를 거절했습니다." : "공유가 종료되었습니다.");
      return;
    }
    if (share.status === "requested") setMessage("학생이 공유 요청을 확인하고 있습니다.");
    else if (!item.peer) setMessage("학생이 승인했습니다. 교내 영상 연결을 준비하고 있습니다.");
    if (share.offer && !item.peer) {
      void answer(item, share.offer, ice).catch(e => end(item, e instanceof Error ? e.message : "영상 연결에 실패했습니다."));
    }
    item.timer = setTimeout(async () => {
      try {
        const next = await shareSignal(scope, "poll", item.id);
        observe(item, next.share, next.ice);
      } catch { end(item, "교실망 연결 또는 공유 권한을 확인할 수 없어 보기를 종료했습니다."); }
    }, 2000);
  }
  async function start() {
    if (active.current) return;
    if (!window.isSecureContext || typeof RTCPeerConnection === "undefined") {
      setMessage("화면 공유를 지원하는 브라우저에서 기관 HTTPS 주소로 접속하세요."); return;
    }
    const item: Viewer = {}; active.current = item; setBusy(true); setMessage("학생에게 요청을 보내고 있습니다.");
    try {
      const result = await shareSignal(scope, "request");
      if (!result.share) throw new Error("화면 공유 요청을 시작할 수 없습니다.");
      item.id = result.share.share_id;
      if (active.current !== item) { void shareSignal(scope, "stop", item.id).catch(() => {}); return; }
      observe(item, result.share, result.ice);
    } catch (error) { end(item, error instanceof Error ? error.message : "요청을 보내지 못했습니다."); }
  }
  return <section aria-label="실습 화면" className={styles.screenShare}>
    <h3>실습 화면</h3>
    <p role="status">{message}</p>
    <video ref={video} hidden={!hasVideo} muted autoPlay playsInline disablePictureInPicture aria-label="학생이 공유한 IDE 창"
      onPlaying={() => { if (active.current?.peer && video.current?.videoWidth) setMessage("학생 IDE 화면 공유 중"); }} />
    {busy ? <button type="button" onClick={() => active.current && end(active.current, "화면 공유를 종료했습니다.")}>요청·보기 종료</button>
      : <button type="button" onClick={start}>IDE 창 공유 요청</button>}
  </section>;
}
