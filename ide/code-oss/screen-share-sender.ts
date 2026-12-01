// Installed only in the pinned Autograde Code-OSS renderer. The extension supplies
// short-lived signaling, never a display ID, microphone or a recording destination.
import { encodeBase64, VSBuffer } from '../../../base/common/buffer.js';
import { mainWindow } from '../../../base/browser/window.js';

interface Session {
  key: string;
  pc: RTCPeerConnection;
  track: MediaStreamTrack;
  canvas: HTMLCanvasElement;
  closed: boolean;
  painting: boolean;
  deadline: number;
  timer?: number;
}
export class AutogradeWindowSender {
  private session?: Session;
  private preview?: {key: string; ready: boolean};
  private readonly capture: () => Promise<VSBuffer | undefined>;
  constructor(capture: () => Promise<VSBuffer | undefined>) { this.capture = capture; }

  private async frame(s: Session): Promise<void> {
    if (s !== this.session || s.closed || s.painting) { return; }
    if (performance.now() >= s.deadline) { this.dispose(); return; }
    s.painting = true;
    let image: ImageBitmap | undefined;
    try {
      const value = await this.capture();
      if (!value || value.byteLength > 8 * 1024 * 1024) { throw new Error('IDE window unavailable'); }
      image = await createImageBitmap(new Blob([new Uint8Array(value.buffer)], {type:'image/jpeg'}));
      if (s !== this.session || s.closed || performance.now() >= s.deadline) { return; }
      const width = Math.min(1280, image.width);
      const height = Math.max(1, Math.round(width * image.height / image.width));
      if (s.canvas.width !== width || s.canvas.height !== height) { s.canvas.width = width; s.canvas.height = height; }
      const ctx = s.canvas.getContext('2d', {alpha:false});
      if (!ctx) { throw new Error('IDE canvas unavailable'); }
      ctx.drawImage(image, 0, 0, width, height);
    } catch { if (this.session === s) { this.dispose(); } }
    finally { image?.close(); s.painting = false; }
  }
  async handle(operation: string, key: string, payload: string): Promise<string | undefined> {
    if (!/^[a-f0-9]{32}$/.test(key)) { throw new Error('Invalid sharing session'); }
    if (operation === 'stop' && key === this.preview?.key) { this.preview = undefined; }
    if (operation === 'preview') {
      if (this.session) { throw new Error('Sharing already active'); }
      const preview = this.preview = {key, ready:false};
      const frame = await this.capture();
      if (this.preview !== preview || !frame || !frame.byteLength || frame.byteLength > 8 * 1024 * 1024) { return undefined; }
      this.preview.ready = true;
      return encodeBase64(frame);
    }
    if (operation === 'start') {
      if (this.session || !this.preview?.ready || this.preview.key !== key) { throw new Error('Confirm a new window preview first'); }
      this.preview = undefined;
      const {servers,lease} = JSON.parse(payload) as {servers:RTCIceServer[];lease:number};
      if (!Number.isFinite(lease) || lease <= 0 || !Array.isArray(servers) || !servers.length || servers.length > 6
        || servers.some(server => !Array.isArray(server.urls) || !server.urls.length || server.urls.some(url => !/^turns?:/i.test(url)))) {
        throw new Error('Invalid relay configuration');
      }
      const canvas = mainWindow.document.createElement('canvas');
      canvas.width = 640; canvas.height = 360;
      const stream = canvas.captureStream(2);
      const track = stream.getVideoTracks()[0];
      if (!track) { throw new Error('Video unavailable'); }
      let pc: RTCPeerConnection;
      try { pc = new RTCPeerConnection({iceServers:servers, iceTransportPolicy:'relay', bundlePolicy:'max-bundle'}); }
      catch (error) { track.stop(); throw error; }
      const s: Session = this.session = {key,pc,track,canvas,closed:false,painting:false,deadline:performance.now()+Math.min(8500,lease)};
      try {
        pc.addTransceiver(track, {direction:'sendonly',streams:[stream]});
        pc.onconnectionstatechange = () => {
          if (this.session === s && ['failed','disconnected','closed'].includes(pc.connectionState)) { this.dispose(); }
        };
        s.timer = mainWindow.setInterval(() => {
          if (performance.now() >= s.deadline) { this.dispose(); } else { void this.frame(s); }
        }, 500);
        await this.frame(s);
        if (s.closed || performance.now() >= s.deadline) { throw new Error('Capture unavailable'); }
        await pc.setLocalDescription(await pc.createOffer());
        if (pc.iceGatheringState !== 'complete') {
          await new Promise<void>((resolve, reject) => {
            const timer = mainWindow.setTimeout(() => reject(new Error('TURN timeout')), 7000);
            pc.onicegatheringstatechange = () => {
              if (pc.iceGatheringState === 'complete') { mainWindow.clearTimeout(timer); resolve(); }
            };
          });
        }
        if (s.closed || performance.now() >= s.deadline) { throw new Error('Sharing expired'); }
        return pc.localDescription?.sdp;
      } catch (error) { if (this.session === s) { this.dispose(); } throw error; }
    }
    const s = this.session;
    if (!s || s.key !== key) { return undefined; }
    if (operation === 'stop' || performance.now() >= s.deadline) { this.dispose(); return undefined; }
    if (operation === 'renew') {
      const lease = Number(payload);
      if (!Number.isFinite(lease) || lease <= 0) { this.dispose(); return undefined; }
      s.deadline = performance.now() + Math.min(8500, lease);
      return 'active';
    }
    if (operation === 'answer' && !s.pc.remoteDescription) {
      await s.pc.setRemoteDescription({type:'answer', sdp:payload});
      return 'active';
    }
    return undefined;
  }
  dispose(): void {
    const s = this.session;
    this.session = undefined;
    this.preview = undefined;
    if (!s) { return; }
    s.closed = true;
    if (s.timer !== undefined) { mainWindow.clearInterval(s.timer); }
    s.track.stop();
    s.pc.close();
    s.canvas.width = s.canvas.height = 1;
  }
}
