// Native macOS WebKit geometry check on a fixed, synthetic R10.49.58 tour.
// Compile and run from the repository root. No app windows, accounts or remote requests.
import AppKit
import CryptoKit
import WebKit

let pages = ["START.html", "operations.html", "portal-accounts.html", "first-class-58.html"]
let pins = [
    "START.html": "fca8c07d6872bcbd2e07b4c4370d21578e41ca104d1a721b1d30051f9aad4f81",
    "operations.html": "3eae11a3579df2f955794adcb7d287bc330d22e22f74b512c88111b4a27e9ab5",
    "portal-accounts.html": "08a396f7f6c98e31dd1aa84baf81ede520cef7bdac4523557968b597ec457b74",
    "first-class-58.html": "6066dcd0d5cbedb9018134292703d04620e39ff5f2ece311bd41fdffd572250d",
]
// Every viewport also follows the first item back to the starting page.
let tourPath = pages + [pages[0]]
let widths = [320, 375, 768, 1366]
let themes = ["light", "dark"]
let files = FileManager.default
let workspace = files.temporaryDirectory.appendingPathComponent("ag-webkit-" + UUID().uuidString)
let tour = workspace.appendingPathComponent("operations58/tour")

@MainActor func stop(_ reason: String) -> Never {
    FileHandle.standardError.write(Data((reason + "\n").utf8))
    try? files.removeItem(at: workspace)
    exit(1)
}

@MainActor func stage() throws {
    let source = URL(fileURLWithPath: files.currentDirectoryPath).appendingPathComponent("docs/testing/assets")
    let images = try NSRegularExpression(pattern: #"(?:src|href)="\.\./\.\./([a-z0-9-]+/[a-z0-9-]+\.png)""#)
    try files.createDirectory(at: tour, withIntermediateDirectories: true)
    for page in pages {
        let data = try Data(contentsOf: source.appendingPathComponent("operations58/tour/" + page))
        let digest = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        guard digest == pins[page], let html = String(data: data, encoding: .utf8) else { stop("Unreviewed " + page) }
        try data.write(to: tour.appendingPathComponent(page), options: .withoutOverwriting)
        for match in images.matches(in: html, range: NSRange(html.startIndex..., in: html)) {
            let name = (html as NSString).substring(with: match.range(at: 1))
            let input = source.appendingPathComponent(name)
            let copy = workspace.appendingPathComponent(name)
            if files.fileExists(atPath: copy.path) { continue }
            guard input.resolvingSymlinksInPath().path == input.path else { stop("Linked image") }
            let bytes = try Data(contentsOf: input)
            guard bytes.starts(with: [137,80,78,71,13,10,26,10]) else { stop("Image type") }
            try files.createDirectory(at: copy.deletingLastPathComponent(), withIntermediateDirectories: true)
            try bytes.write(to: copy, options: .withoutOverwriting)
        }
    }
}

let measure = #"""
await document.fonts.ready;
const eq = (a,b,msg) => { if (JSON.stringify(a)!==JSON.stringify(b)) throw Error(msg+': '+JSON.stringify(a)); };
const links = [...document.querySelectorAll('body>.reviewer-bar>a')];
eq([...document.images].filter(i=>i.loading!=='lazy'&&(!i.complete||!i.naturalWidth)).length,0,'unloaded images');
eq(links.map(a=>a.textContent),['수업 화면','메뉴·운영','로그인·권한','안내문 만들기'],'top order');
eq(links.filter(a=>a.getAttribute('aria-current')==='page').map(a=>a.getAttribute('href')),[file],'current');
eq([innerWidth,innerHeight], [width,940], 'viewport');
eq(matchMedia('(prefers-color-scheme: dark)').matches,dark,'theme');
let overflow=0, minimum=Infinity, delta=0, roles=0;
const boxes = list => list.map(el=>{
    const {x,y,width:w,height:h}=el.getBoundingClientRect();
    minimum=Math.min(minimum,h);
    overflow=Math.max(overflow, document.documentElement.scrollWidth-innerWidth,-x,x+w-innerWidth,el.scrollWidth-el.clientWidth);
    if (w<44 || h<44 || !el.getClientRects().length) throw Error('short link '+el.textContent+' '+w+' '+h);
    return [x,y,w,h];
});
const diff=(a,b)=>a.flat().forEach((value,i)=>{delta=Math.max(delta,Math.abs(value-b.flat()[i]));});
const top=boxes(links);
let role=[];
if(file==='first-class-58.html') {
    const tabs=[...document.querySelectorAll('nav[aria-label="역할별 안내"] a')];
    eq(tabs.map(a=>a.textContent),['교수자','학생','전산 담당자'],'role order');
    role=boxes(tabs);
    for (const variant of ['portal','google']) {
        const selection=document.querySelector('#method');
        selection.value=variant;
        selection.dispatchEvent(new Event('change',{bubbles:true}));
        eq([...document.querySelectorAll('.method-name')].map(el=>el.textContent),
           Array(3).fill(selection.selectedOptions[0].textContent),'guide variant');
        for (const i of [0,1,2,0]) {
            const expected=['teacher','student','operator'][i];
            tabs[i].click();
            eq(location.hash,'#'+expected,'fragment');
            eq(tabs.filter(a=>a.getAttribute('aria-current')==='page').map(a=>a.hash),['#'+expected],'role');
            eq([...document.querySelectorAll('article:not([hidden])')].map(a=>a.id),[expected],'panel');
            diff(top,boxes(links));
            diff(role,boxes(tabs));
            roles++;
        }
    }
}
return {top,role,overflow,minimum,delta,roles};
"""#

@MainActor
final class Trial: NSObject, WKNavigationDelegate {
    var step = 0, navigations = 0
    var frame: WKWebView!
    var index: Int { step % tourPath.count }
    var page: Int { index % pages.count }
    var width: Int { widths[(step / tourPath.count) % widths.count] }
    var theme: String { themes[step / tourPath.count / widths.count] }
    var positions = [Int: [Double]]()
    var tabs = [Int: [Double]]()
    var move = 0.0, overflow = 0.0, minimum = Double.infinity, roles = 0

    func start() {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        frame = WKWebView(frame: NSRect(x: 0, y: 0, width: width, height: 940), configuration: config)
        frame.appearance = NSAppearance(named: theme == "dark" ? .darkAqua : .aqua)
        frame.navigationDelegate = self
        frame.loadFileURL(tour.appendingPathComponent(pages[0]), allowingReadAccessTo: workspace)
    }

    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url, url.isFileURL, pages.contains(url.lastPathComponent),
              url.deletingLastPathComponent().standardizedFileURL.path == tour.standardizedFileURL.path
        else { decisionHandler(.cancel); stop("Unexpected navigation") }
        navigations += 1
        decisionHandler(.allow)
    }

    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        stop("WebKit load error: " + error.localizedDescription)
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        guard frame === view, view.url?.lastPathComponent == pages[page] else { stop("Wrong page") }
        let args: [String: Any] = ["file": pages[page], "width": width, "dark": theme == "dark"]
        view.callAsyncJavaScript(measure, arguments: args, in: nil, in: .page) { outcome in
            switch outcome {
            case .failure(let error):
                stop("Step \(self.step) " + String(describing: (error as NSError).userInfo))
            case .success(let value):
                guard let data = value as? [String: Any] else { stop("No dimensions") }
                self.check(data)
            }
        }
    }

    func check(_ data: [String: Any]) {
        guard let rects = data["top"] as? [[Double]], rects.count == 4,
              let area = data["role"] as? [[Double]], area.count == (page == 3 ? 3 : 0),
              let delta = data["delta"] as? Double, let excess = data["overflow"] as? Double,
              let height = data["minimum"] as? Double, let clicks = data["roles"] as? Int
        else { stop("Invalid measurement") }
        let top = rects.flatMap { $0 }
        let role = area.flatMap { $0 }
        if positions[width] == nil { positions[width] = top }
        if page == 3 && tabs[width] == nil { tabs[width] = role }
        for (a, b) in zip(top + role, positions[width]! + (tabs[width] ?? [])) {
            move = max(move, abs(a - b))
        }
        move = max(move, delta)
        overflow = max(overflow, excess)
        minimum = min(minimum, height)
        roles += clicks
        guard move == 0 && overflow == 0 && minimum >= 44 else {
            stop("Step \(step) \(width) \(theme) delta=\(move) overflow=\(overflow) height=\(minimum) top=\(top)")
        }
        step += 1
        if step == widths.count * themes.count * tourPath.count { finish() }
        if index == 0 {
            frame.navigationDelegate = nil
            start()
        } else {
            frame.evaluateJavaScript("document.querySelectorAll('.reviewer-bar>a')[\(page)].click()")
        }
    }

    func finish() -> Never {
        let bundle = Bundle(for: WKWebView.self)
        guard navigations == step, roles == widths.count * themes.count * 8, let build = bundle.object(forInfoDictionaryKey: "CFBundleVersion") as? String else { stop("Incomplete run, allowed \(navigations) at step \(step) with \(roles) role checks") }
        let summary: [String: Any] = [
            "ok": true, "release": "R10.49.58", "engine": "macOS WKWebView", "webkit_build": build,
            "synthetic": true, "file_only": true, "external_network_tested": false, "live_portal": false,
            "safari_app_tested": false, "mobile_device_tested": false, "production_approved": false,
            "html_sha256": pins, "widths": widths, "height": 940, "themes": themes,
            "page_layouts": widths.count * themes.count * pages.count,
            "return_to_start_checks": widths.count * themes.count,
            "top_link_transitions": step - widths.count * themes.count, "role_clicks": roles,
            "allowed_local_navigations": navigations, "guide_variants": ["portal", "google"],
            "max_geometry_change_px": move, "max_horizontal_overflow_px": overflow, "min_link_height_px": minimum,
        ]
        do {
            let output = try JSONSerialization.data(withJSONObject: summary, options: [.prettyPrinted, .sortedKeys])
            try files.removeItem(at: workspace)
            FileHandle.standardOutput.write(output + Data([10]))
            exit(0)
        } catch { stop("Output failure") }
    }
}

do { try stage() } catch { stop("Cannot stage the offline tour, \(error)") }
let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
app.finishLaunching()
let test = Trial()
DispatchQueue.main.asyncAfter(deadline: .now() + 70) { stop("Timed out at step \(test.step)") }
test.start()
RunLoop.main.run()
