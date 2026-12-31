// Consent and relayed video acceptance for a packaged Electron workbench.
// Windows, WSLg and native Linux require an extracted candidate, its bundled Node and --as-built.
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
import {randomBytes} from 'node:crypto';
import {execFileSync, spawn} from 'node:child_process';
import {setTimeout as delay} from 'node:timers/promises';
import {policySources} from '../../ide/code-oss/extension-install-policy.mjs';
import fixtureHelpers from './check-screen-share-fixture.cjs';

const root = fileURLToPath(new URL('../../', import.meta.url));
const opts = {};
for (let i=2; i<process.argv.length; i++) {
  const flag = process.argv[i];
  if (flag === '--as-built' || flag === '--sync-viewer') { opts[flag] = true; continue; }
  if (!['--package','--fixture-info','--source','--playwright'].includes(flag) || !process.argv[i+1]) throw new Error('Expected --package PACKAGE --fixture-info LOCAL_JSON [--as-built] [--sync-viewer] [--source CODE_OSS] [--playwright MODULE]');
  opts[flag] = path.resolve(process.argv[++i]);
}
const mac = process.platform === 'darwin', windows = process.platform === 'win32';
if (!opts['--package'] || !opts['--fixture-info']) throw new Error('Supply --package and --fixture-info.');
if (!mac && !opts['--as-built']) throw new Error('Windows, WSLg and native Linux acceptance requires --as-built.');
const source = opts['--source'] || path.join(root,'.cache/code-oss-node26-validation');
const pin = JSON.parse(fs.readFileSync(path.join(root,'ide/code-oss/upstream.json')));
const fixture = fixtureHelpers.readPrivateFixture(opts['--fixture-info']);
const wsl = process.platform === 'linux' && /microsoft/i.test(os.release());
const clientPlatform = mac ? 'macos' : windows ? 'windows' : wsl ? 'wslg' : 'linux';
if (fixture.client_session_id !== 'synthetic-'+clientPlatform+'-001') {
  throw new Error('Start the fixture with --client-platform '+clientPlatform+' for this host.');
}
const barrier = step => opts['--fixture-info'] + '.' + step;
const markers = [];
function mark(step) {
  fs.writeFileSync(barrier(step),'',{flag:'wx',mode:0o600});
  markers.push(barrier(step));
}
if (opts['--sync-viewer'] && ['student-previewed','viewer-before-approval','viewer-ready','student-edited','viewer-seen'].some(step => fs.existsSync(barrier(step)))) throw new Error('Use a fresh fixture file and barrier names.');
// Windows files inherit the private ACL checked above. POSIX mkdtemp is 0700.
const tmp = fs.mkdtempSync(path.join(windows ? path.dirname(opts['--fixture-info']) : mac ? '/private/tmp' : os.tmpdir(),'ag-screen-'));
const require = createRequire(import.meta.url);
let proc, browser;
function stopWorkbench() {
  if (!proc?.pid || proc.exitCode !== null || proc.signalCode !== null) return;
  if (windows) {
    const taskkill = path.join(process.env.SystemRoot,'System32/taskkill.exe');
    try { execFileSync(taskkill,['/pid',String(proc.pid),'/t','/f'],{stdio:'ignore'}); }
    catch (error) { if (error.status !== 128) throw error; }
  } else {
    try { process.kill(-proc.pid,'SIGKILL'); } catch (error) { if (error.code !== 'ESRCH') throw error; }
  }
}
function cleanup() {
  stopWorkbench();
  for (const marker of markers) fs.rmSync(marker,{force:true});
  fs.rmSync(tmp,{recursive:true,force:true,maxRetries:10,retryDelay:200});
}
function interrupt() {
  try { cleanup(); } finally { process.exit(130); }
}
process.once('SIGINT',interrupt);
process.once('SIGTERM',interrupt);
try {
  const candidate = opts['--package'];
  let app, manifest, launch, launchEnv, launchArgs = [];
  const workspace=path.join(tmp,'synthetic'), runtime=path.join(tmp,'r');
  const sessionId=randomBytes(12).toString('hex');
  const layout={root:tmp,id:sessionId,sessionId,workspace,workspaceRoot:workspace,runtime,materials:path.join(tmp,'materials'),policy:'standard',lifetime:'shared'};
  if (mac) {
    if (fs.statSync(candidate).isDirectory()) {
      execFileSync('cp',['-cR',candidate,path.join(tmp,'Autograde IDE.app')]);
    } else {
      execFileSync('ditto',['-x','-k',candidate,tmp]);
    }
    const resources = path.join(tmp,'Autograde IDE.app/Contents/Resources');
    manifest = JSON.parse(fs.readFileSync(path.join(resources,'autograde/bundle.json')));
    app = path.join(resources,manifest.editorRoot);
    launch = path.join(resources,manifest.executable);
    const launcher = await import(pathToFileURL(path.join(resources, 'autograde/mac-launcher.mjs')));
    fs.mkdirSync(path.join(tmp,'tmp'), {mode:0o700});
    launchEnv = launcher.macLaunchSpec(launcher.loadMacBundle(resources),layout).options.env;
  } else {
    const packagedModule = name => import(pathToFileURL(path.join(candidate,'autograde',name)).href);
    let bundle, spec, sourceApp;
    if (windows) {
      const launcher = await packagedModule('windows-native-bootstrap.mjs');
      bundle = launcher.loadWindowsPackage(candidate);
      spec = launcher.windowsLaunchSpec(bundle,layout);
      sourceApp = bundle.editor;
    } else if (wsl) {
      const launcher = await packagedModule('wsl-launcher.mjs');
      bundle = launcher.loadWslBundle(candidate);
      launcher.assertLinuxStorage(tmp);
      const environment = launcher.inspectWslEnvironment(), sandbox = launcher.checkWslSandbox(bundle);
      spec = launcher.wslLaunchSpec(bundle,layout,environment,sandbox);
      if (spec.options.env.AUTOGRADE_WSLG !== '1') throw new Error('Rebuild the WSLg package with the screen-sharing launcher.');
      sourceApp = bundle.source;
    } else if (process.platform === 'linux') {
      const launcher = await packagedModule('linux-launcher.mjs');
      bundle = launcher.loadLinuxBundle(candidate);
      launcher.assertNativeLinuxStorage(tmp);
      const environment = launcher.inspectLinuxEnvironment();
      const sandbox = launcher.checkLinuxSandbox(bundle);
      launcher.preflightLinux(bundle, {environment, sandbox});
      spec = launcher.linuxLaunchSpec(bundle, layout, environment, sandbox);
      if (spec.options.env.AUTOGRADE_LINUX_DESKTOP !== environment.gui) throw new Error('Rebuild the Linux desktop package with the screen-sharing launcher.');
      sourceApp = bundle.source;
    } else {
      throw new Error('Use macOS, Windows x64, WSL2 with WSLg, or native Linux desktop.');
    }
    manifest = bundle.manifest;
    launch = spec.executable;
    launchEnv = spec.options.env;
    launchArgs = spec.args.filter(arg => arg.startsWith('--ozone-platform=') || arg.startsWith('--disable-extension='));
    for (const name of ['home','tmp','config','cache','data','state','materials','appdata','localappdata']) {
      fs.mkdirSync(path.join(tmp,name),{mode:0o700});
    }
    // Use the installed Electron (including its Linux sandbox) and a writable copy of its editor.
    app = path.join(tmp,'app');
    fs.cpSync(sourceApp,app,{recursive:true,verbatimSymlinks:true,mode:fs.constants.COPYFILE_FICLONE});
  }
  if (manifest.version !== pin.tag || manifest.upstreamCommit && manifest.upstreamCommit !== pin.commit) {
    throw new Error('Package differs from the pinned editor version.');
  }
  const shipped = path.join(app,'extensions/autograde');
  if (opts['--as-built']) {
    const sender = path.join(app,'out/vs/workbench/api/browser/autogradeWindowSender.js');
    if (!fs.existsSync(sender) || !fs.existsSync(path.join(shipped,'out/screenShareView.js'))) {
      throw new Error('The provided package does not contain the built screen-sharing runtime.');
    }
  } else {
    const ts = require(path.join(root,'extensions/vscode/node_modules/typescript'));
    const files = policySources(file => execFileSync('git',['-C',source,'show',pin.commit+':'+file],{encoding:'utf8',maxBuffer:12*1024*1024}));
    for (const [file, content] of files) {
      const dest = path.join(app,file.replace(/^src\//,'out/').replace(/\.ts$/,'.js'));
      const js = ts.transpileModule(content,{fileName:file, reportDiagnostics:true,compilerOptions:{
        target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022,experimentalDecorators:true,useDefineForClassFields:false}});
      if (js.diagnostics?.some(d => d.category === ts.DiagnosticCategory.Error)) throw new Error('Overlay compilation failed.');
      fs.mkdirSync(path.dirname(dest),{recursive:true}); fs.writeFileSync(dest,js.outputText);
    }
    for (const name of ['screenShare','screenSharePanel','screenShareView']) fs.copyFileSync(path.join(root,'extensions/vscode/out',name+'.js'),path.join(shipped,'out',name+'.js'));
  }
  const credentialFile = path.join(tmp,'fixture.json');
  fs.writeFileSync(credentialFile,JSON.stringify(fixture),{mode:0o600});
  fs.writeFileSync(path.join(shipped,'out/synthetic-activation.js'),`
    const vscode=require("vscode"), fs=require("node:fs");
    const {ScreenShareView,isScreenShareSupported}=require("./screenShareView.js"),{parseShareSignal}=require("./screenShare.js");
    exports.activate=async context=>{
      const fixture=JSON.parse(fs.readFileSync(process.env.AUTOGRADE_SYNTHETIC_SCREEN_FIXTURE));
      const scope={clientSessionId:fixture.client_session_id,baseUrl:fixture.base_url,generation:1,assignmentId:"synthetic"};
      const student={async screenShareSignal(ctx,action,id,sdp){
        const r=await fetch(fixture.base_url+"/v1/classroom/screen-share",{method:"POST",redirect:"error",headers:{"Content-Type":"application/json","X-Autograde-Fixture-Key":fixture.fixture_key},body:JSON.stringify({client_session_id:ctx.clientSessionId,action,share_id:id,sdp})});
        if(!r.ok)throw new Error("Fixture HTTP "+r.status);
        const result=parseShareSignal(await r.json());
        fs.appendFileSync(process.env.AUTOGRADE_SYNTHETIC_SIGNAL_LOG,JSON.stringify({at:Date.now(),action,status:result.share?.status,answer:Boolean(result.share?.answer)})+"\\n",{mode:0o600});
        return result;
      }};
      const supported=typeof isScreenShareSupported==="function" ? await isScreenShareSupported(context)
        : process.platform==="darwin" && !vscode.env.remoteName && ["Autograde IDE","Autograde IDE Dev"].includes(vscode.env.appName);
      if (!supported) throw new Error("Packaged extension does not support sharing on this host.");
      const view=new ScreenShareView(student,()=>scope,supported);
      view.setPolicy?.(scope, "enabled");
      context.subscriptions.push(view,vscode.commands.registerCommand("autograde.stopScreenShare",()=>view.stop()));
    };`);
  const ext = JSON.parse(fs.readFileSync(path.join(shipped,'package.json')));
  ext.main='./out/synthetic-activation.js'; ext.activationEvents=['*'];
  fs.writeFileSync(path.join(shipped,'package.json'),JSON.stringify(ext));
  const profile=path.join(runtime,'user-data'), extensions=path.join(runtime,'extensions');
  fs.mkdirSync(path.join(profile,'User'),{recursive:true}); fs.mkdirSync(workspace); fs.mkdirSync(extensions);
  const code = path.join(workspace,'practice.py');
  fs.writeFileSync(code,'# SYNTHETIC PRACTICE A\nprint("before")\n'.repeat(20));
  fs.writeFileSync(path.join(profile,'User/settings.json'),JSON.stringify({'security.workspace.trust.enabled':false,'workbench.startupEditor':'none','window.restoreWindows':'none','window.dialogStyle':'custom','telemetry.telemetryLevel':'off','workbench.colorTheme':'Default Dark Modern','editor.accessibilitySupport':'off'}));
  proc=spawn(launch,[app,...launchArgs,'--user-data-dir',profile,'--extensions-dir',extensions,'--shared-data-dir',path.join(tmp,'shared-data'),'--remote-debugging-port=0','--remote-debugging-address=127.0.0.1','--new-window','--disable-updates','--disable-crash-reporter',workspace,code],{
    cwd:app,detached:!windows,env:{...launchEnv,AUTOGRADE_SYNTHETIC_SCREEN_FIXTURE:credentialFile,AUTOGRADE_SYNTHETIC_SIGNAL_LOG:path.join(tmp,"events.jsonl")},stdio:['ignore','ignore','pipe']});
  let startupError='';
  proc.on('error',error=>{startupError=error.message;});
  proc.stderr.on('data',b=>{startupError=(startupError+b.toString()).slice(-1200);});
  const portFile=path.join(profile,'DevToolsActivePort');
  for(let i=0;i<150 && !fs.existsSync(portFile);i++){if(proc.exitCode!==null || !proc.pid) throw new Error('Test window exited: '+startupError);await delay(200);}
  const port=Number(fs.readFileSync(portFile,'utf8').split('\n')[0]);
  const playwright=require(opts['--playwright'] || path.join(app,'node_modules/playwright-core'));
  browser=await playwright.chromium.connectOverCDP('http://127.0.0.1:'+port);
  let page;
  for(let i=0;i<150 && !page;i++){
    page=browser.contexts().flatMap(ctx=>ctx.pages()).find(p=>/workbench(?:-dev)?\.html(?:[?#]|$)/.test(p.url()));
    if(!page)await delay(200);
  }
  if(!page)throw new Error('Real IDE workbench did not open: '+browser.contexts().flatMap(ctx=>ctx.pages()).map(p=>new URL(p.url()).pathname.split('/').at(-1)).join(', '));
  await page.locator('.monaco-workbench').waitFor({state:'visible',timeout:50000});
  await page.evaluate(() => {
    const Native = globalThis.RTCPeerConnection;
    const peers = [];
    globalThis.syntheticSenderPeers = peers;
    globalThis.RTCPeerConnection = class extends Native { constructor(...args) { super(...args); peers.push(this); } };
  });
  const stats = () => page.evaluate(async () => {
    const pc = globalThis.syntheticSenderPeers.at(-1);
    if (!pc) return {peer:false};
    const items=[...(await pc.getStats()).values()], outgoing=items.find(x=>x.type==="outbound-rtp" && x.kind==="video");
    return {peer:true,state:pc.connectionState,ice:pc.iceConnectionState, remote:pc.remoteDescription?.type,
      sent:outgoing?.framesEncoded??0, bytes:outgoing?.bytesSent??0};
  });
  async function awaitViewer(step, seconds=40) {
    const deadline=Date.now()+seconds*1000;
    let nextReport=0;
    while (!fs.existsSync(barrier(step))) {
      if (Date.now()>=nextReport) {
        const last=fs.existsSync(path.join(tmp,'events.jsonl'))?fs.readFileSync(path.join(tmp,'events.jsonl'),'utf8').trim().split('\n').at(-1):null;
        console.log('Student relay diagnostics', await stats(),last);
        nextReport=Date.now()+5000;
      }
      if (Date.now()>deadline) throw new Error('Timed out waiting for '+step);
      await delay(100);
    }
  }
  const host = mac ? 'macOS' : windows ? 'Windows x64' : wsl ? 'WSLg' : 'Linux desktop';
  console.log(host+' synthetic IDE ready; waiting for the instructor request');
  await page.getByRole('button',{name:'이 창 미리보기',exact:true}).click({timeout:600000});
  let start;
  for(let i=0;i<200 && !start;i++){
    for(const frame of page.frames()){
      const loc=frame.getByRole('button',{name:'이 교수자에게 공유 시작'});
      if(await loc.count() && await loc.isEnabled()){start=loc;break;}
    }
    if(!start)await delay(100);
  }
  if(!start)throw new Error('Private IDE frame preview failed.');
  if (opts['--sync-viewer']) {
    mark('student-previewed');
    await awaitViewer('viewer-before-approval',7);
  }
  await start.click();
  const stop=page.locator('.statusbar-item').filter({hasText:'화면 공유 중지'}).first();
  await stop.waitFor({state:'visible',timeout:20000});
  console.log('Preview confirmed; student approved, editor visible');
  if (opts['--sync-viewer']) await awaitViewer('viewer-ready'); else await delay(6000);
  const editor=page.locator('.monaco-editor:visible .view-lines').first();
  await editor.click();
  await page.keyboard.press(mac ? 'Meta+a' : 'Control+a');
  await page.keyboard.insertText('# SYNTHETIC FRAME B\n'+('print("Changed during window sharing")\n').repeat(42));
  await page.keyboard.press(mac ? 'Meta+s' : 'Control+s');
  // Wait for the actual editor model to persist so the remote receiver can correlate frames.
  if (!fs.readFileSync(code,'utf8').includes('SYNTHETIC FRAME B')) {
    await delay(1000);
    if (!fs.readFileSync(code,'utf8').includes('SYNTHETIC FRAME B')) throw new Error('Editor change not saved.');
  }
  console.log('Synthetic exercise was edited while the preview was closed');
  if (opts['--sync-viewer']) {
    mark('student-edited');
    await awaitViewer('viewer-seen');
  } else { await delay(10000); }
  await stop.click();
  await stop.waitFor({state:'hidden',timeout:5000});
  const signalLog=path.join(tmp,'events.jsonl');
  for(let i=0; i<60 && !(fs.existsSync(signalLog) && fs.readFileSync(signalLog,'utf8').includes('"action":"stop"'));i++)await delay(100);
  if (!fs.existsSync(signalLog) || !fs.readFileSync(signalLog,'utf8').includes('"action":"stop"')) throw new Error('Student stop did not receive a server acknowledgment.');
  console.log(JSON.stringify({asBuilt:Boolean(opts['--as-built']),host,extensionVersion:manifest.extensionVersion,...(mac?{macWorkbench:true}:{}),preview:true,editedWhileSharing:true,studentStopped:true}));
} finally {
  try { if(browser)await browser.close().catch(()=>{}); }
  finally {
    cleanup();
    process.removeListener('SIGINT',interrupt);
    process.removeListener('SIGTERM',interrupt);
  }
}
