import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import vm from 'node:vm';

const code = stripTypeScriptTypes(readFileSync(new URL('./screen-share-sender.ts',import.meta.url),'utf8')
  .replace(/^import .*;$/gm,'').replace('export class AutogradeWindowSender','class AutogradeWindowSender'));
function fixture(capture = () => ({byteLength:4,buffer:new Uint8Array(4)})) {
  let now=0, timer, stopped=0, closed=0, captures=0, config, transceiver;
  const key='f'.repeat(32);
  const track={stop(){stopped++;}};
  const canvas={captureStream:()=>({getVideoTracks:()=>[track]}),getContext:()=>({drawImage(){}})};
  class Peer {
    iceGatheringState='complete'; localDescription={sdp:'SDP'}; connectionState='new';
    constructor(options){config=options;}
    addTransceiver(_track, options){assert.equal(_track,track);transceiver=options;}
    async createOffer(){return this.localDescription;}
    async setLocalDescription(){}
    close(){closed++;}
  }
  const ctx=vm.createContext({performance:{now:()=>now},Blob,Uint8Array,RTCPeerConnection:Peer,encodeBase64:()=>'/9j/',
    createImageBitmap:async()=>({width:900,height:800,close(){}}),mainWindow:{
      document:{createElement(tag){assert.equal(tag,'canvas');return canvas;}},
      setInterval(callback){timer=callback;return 1;},clearInterval(){timer=undefined;}}});
  const Sender=vm.runInContext(code+'\nAutogradeWindowSender',ctx);
  const sender=new Sender(async()=>{captures++;return capture();});
  const start=()=>sender.handle('start',key,JSON.stringify({servers:[{urls:['turns:192.168.0.2:5349']}],lease:5000}));
  return {key,sender,start,get:()=>({captures,stopped,closed,config,transceiver}),
    time(ms){now=ms;timer?.();}};
}
test('renderer captures only through its bound IDE window, with a sendonly video and a TURN-only connection',async()=>{
  const f=fixture();
  assert.equal(f.get().captures,0);
  await f.sender.handle('preview',f.key,'');
  assert.equal(f.get().captures,1);assert.equal(f.get().config,undefined);
  assert.equal(await f.start(),'SDP');assert.equal(f.get().config.iceTransportPolicy,'relay');
  assert.equal(f.get().transceiver.direction,'sendonly');
  assert.equal(await f.sender.handle('renew','0'.repeat(32),'8500'),undefined);
  f.time(6000);assert.equal(f.get().stopped,1);assert.equal(f.get().closed,1);
});
test('explicit stop and extension-host disposal remove the track and close the peer idempotently',async()=>{
  const f=fixture(); await assert.rejects(f.start(),/preview/);
  await f.sender.handle('preview',f.key,''); await f.start();
  await f.sender.handle('stop',f.key,'');f.sender.dispose();
  assert.equal(f.get().stopped,1);assert.equal(f.get().closed,1);
  assert.equal(await f.sender.handle('renew',f.key,'5000'),undefined);
});

test('stop invalidates even a preview whose delayed start has not yet arrived',async()=>{
  const f=fixture();await f.sender.handle('preview',f.key,'');
  await f.sender.handle('stop',f.key,'');
  await assert.rejects(f.start(),/preview/);
  assert.equal(f.get().config,undefined);
});

test('a pending or empty local capture cannot authorize starting a video stream', async () => {
  let finishCapture;
  const f = fixture(() => new Promise(resolve => { finishCapture = resolve; }));
  const preview = f.sender.handle('preview', f.key, '');
  await assert.rejects(f.start(), /preview/);
  finishCapture(undefined);
  assert.equal(await preview, undefined);
  await assert.rejects(f.start(), /preview/);
  assert.equal(f.get().config, undefined);
});
