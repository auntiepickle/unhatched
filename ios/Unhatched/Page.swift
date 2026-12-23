import UIKit
import WebKit

/// The Hatch's own page, in one web view that lives as long as the app.
@MainActor
final class Page: NSObject {
    enum Event {
        case heard                  // the Hatch's reports arrive: what the page shows is true
        case lost                   // they have stopped
        case ready                  // the page is loaded, whether or not it hears anything yet
        case failed                 // it could not be loaded, or its web process has died
        case loginRefused
        case openSettings
        case name(String)           // what the Hatch calls itself
        case kept(KeptByPage)       // the page has stored something on this phone
    }

    let webView: SizedWebView
    var onEvent: @MainActor (Event) -> Void = { _ in }

    /// The address of the page that is loaded or loading.
    private(set) var address: HatchAddress?
    private(set) var isHearing = false
    /// Since it was loaded.
    private(set) var hasHeard = false
    /// The Hatch installs new firmware: it will be away for a while, and the page says so better than the app.
    private(set) var isUpdating = false
    private var login: Login?

    override init() {
        let configuration = WKWebViewConfiguration()
        configuration.allowsInlineMediaPlayback = true      // "listen on this phone"
        webView = SizedWebView(frame: .zero, configuration: configuration)
        super.init()

        configuration.userContentController.add(self, name: "unhatched")        // from the page
        configuration.userContentController.add(self, name: "unhatchedApp")     // from the script below
        webView.navigationDelegate = self
        webView.allowsLinkPreview = false
        webView.isOpaque = false
        webView.backgroundColor = .ground
        webView.underPageBackgroundColor = .ground
        webView.scrollView.backgroundColor = .ground
        webView.scrollView.bounces = false
        // The whole window is the page's; it keeps clear of the camera and the bars itself (env(safe-area-inset-*)).
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        // A swipe from the edge closes the open screen, as everywhere on the phone. Not WebKit's own gesture: on the first
        // screen that one would go back to an earlier Hatch, or to an empty page.
        let back = UIScreenEdgePanGestureRecognizer(target: self, action: #selector(swipedBack))
        back.edges = .left
        webView.addGestureRecognizer(back)
        // The page is laid out in fixed sizes; larger text makes all of it larger, and it then picks the layout for a smaller phone
        // (PageScript, "fit"). Not webView.pageZoom: that enlarges the page and leaves it as wide as before, so it no longer fits.
        webView.onNewSize = { [weak self] in self?.followTextSize() }
        NotificationCenter.default.addObserver(self, selector: #selector(followTextSize), name: UIContentSizeCategory.didChangeNotification, object: nil)
        #if DEBUG
        webView.isInspectable = true
        #endif
    }

    func open(_ address: HatchAddress, login: Login?, kept: KeptByPage?) {
        self.address = address
        self.login = login
        isHearing = false
        hasHeard = false
        isUpdating = false
        let scripts = webView.configuration.userContentController
        scripts.removeAllUserScripts()
        scripts.addUserScript(WKUserScript(source: PageScript.source(kept: kept, textScale: textScale), injectionTime: .atDocumentStart, forMainFrameOnly: true))
        webView.load(URLRequest(url: address.url("/"), cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15))
    }

    func close() {
        address = nil
        login = nil
        isHearing = false
        webView.stopLoading()
        webView.loadHTMLString("", baseURL: nil)
    }

    /// Back from the background: has the page heard the Hatch, or is its connection a dead one?
    func wake() {
        webView.evaluateJavaScript("window.unhatchedWake && window.unhatchedWake()", completionHandler: nil)
    }

    @objc private func swipedBack(_ swipe: UIScreenEdgePanGestureRecognizer) {
        guard swipe.state == .ended, swipe.translation(in: webView).x > 60 || swipe.velocity(in: webView).x > 400 else { return }
        webView.evaluateJavaScript("(history.state && history.state.screens || []).length && history.back()", completionHandler: nil)
    }

    /// How much larger the page is than drawn: as the text on this phone, but never so large that the page would have less
    /// room than on the smallest phone it is made for (tests/webui/sizes.mjs), as on a phone held sideways.
    private var textScale: Double {
        let size = webView.bounds.size
        let text = Double(UIFontMetrics(forTextStyle: .body).scaledValue(for: 100)) / 100
        let room: Double = size == .zero ? 1.25 : min(Double(size.width) / 300, Double(size.height) / 331)
        let scale: Double = max(1, min(1.25, min(text, room)))
        return (scale * 100).rounded(.down) / 100
    }

    @objc private func followTextSize() {
        webView.evaluateJavaScript("window.unhatchedTextScale && window.unhatchedTextScale(\(textScale))", completionHandler: nil)
    }

    /// Removes what the page has stored on this phone, for one address or for all.
    static func eraseStorage(of address: HatchAddress? = nil) async {
        let store = WKWebsiteDataStore.default()
        let types = WKWebsiteDataStore.allWebsiteDataTypes()
        guard let address else {
            await store.removeData(ofTypes: types, modifiedSince: .distantPast)
            return
        }
        let records = await store.dataRecords(ofTypes: types).filter { address.host.hasSuffix($0.displayName) }
        await store.removeData(ofTypes: types, for: records)
    }

    private func failed(_ error: Error) {
        let code = (error as NSError).code
        // Cancelled by a newer load, or by this app: a login it does not have, a link that opens in Safari (102).
        guard address != nil, code != NSURLErrorCancelled, code != NSURLErrorUserCancelledAuthentication, code != 102 else { return }
        fail()
    }

    private func fail() {
        address = nil
        isHearing = false
        onEvent(.failed)
    }
}

/// Says when it gets another size: turned, unfolded, or beside another app.
final class SizedWebView: WKWebView {
    var onNewSize: @MainActor () -> Void = {}
    private var size = CGSize.zero

    override func layoutSubviews() {
        super.layoutSubviews()
        guard bounds.size != size else { return }
        size = bounds.size
        onNewSize()
    }
}

extension Page: WKNavigationDelegate {
    /// Only the Hatch's own page opens here; any other link goes to Safari or to the app it belongs to.
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let url = navigationAction.request.url, let address else { return .allow }
        if navigationAction.targetFrame?.isMainFrame == false || url.scheme == "about" { return .allow }
        if navigationAction.targetFrame != nil, address.isHome(of: url) { return .allow }
        _ = await UIApplication.shared.open(url)
        return .cancel
    }

    /// The login from the Keychain, once for each question. WebKit then keeps it until the app is closed and sends it
    /// along by itself, so this is not asked for every tap. A second question means that it is wrong.
    func webView(_ webView: WKWebView, respondTo challenge: URLAuthenticationChallenge) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        guard let address, address.asksForLogin(in: challenge.protectionSpace) else { return (.performDefaultHandling, nil) }
        guard challenge.previousFailureCount == 0, let login else {
            onEvent(.loginRefused)
            return (.cancelAuthenticationChallenge, nil)
        }
        return (.useCredential, URLCredential(user: login.user, password: login.password, persistence: .forSession))
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard address != nil else { return }
        onEvent(.ready)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { failed(error) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { failed(error) }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { fail() }
}

extension Page: WKScriptMessageHandler {
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let address, let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
        if message.name == "unhatched" {
            if type == "app-settings" { onEvent(.openSettings) }
            return
        }
        switch type {
        case "heard":
            isHearing = true
            hasHeard = true
            onEvent(.heard)
        case "lost":
            isHearing = false
            onEvent(.lost)
        case "updating":
            isUpdating = body["now"] as? Bool ?? false
        case "name":
            if let name = body["name"] as? String, !name.isEmpty { onEvent(.name(name)) }
        case "kept":
            if let items = body["items"] as? [String: String] { onEvent(.kept(KeptByPage(origin: address.origin, items: items))) }
        default:
            break
        }
    }
}

extension UIColor {
    /// The page's ground, #16141b, also on the launch screen.
    static let ground = UIColor(named: "Ground") ?? .black
}
