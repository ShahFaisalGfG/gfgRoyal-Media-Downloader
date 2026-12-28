import QtQuick
import QtWebEngine

import "../components"

// One web page of the Browser on Linux. services/webengine.py makes it, gives it its place, and listens to it.
WebEngineView {
    id: view

    signal said(string text)
    signal answered(int id, string text)
    signal navigating(string address, bool whole)
    signal loaded(int status, string address, int code)
    signal windowAsked(string address, bool clicked, bool behind)
    signal filled(bool on)
    signal stopped()

    settings.playbackRequiresUserGesture: false
    settings.fullScreenSupportEnabled: true
    settings.webRTCPublicInterfacesOnly: true
    // Links that open other programs aren't followed.
    settings.unknownUrlSchemePolicy: WebEngineSettings.DisallowUnknownUrlSchemes

    function turnDark(dark) { view.settings.forceDarkMode = dark }

    // Runs in the page, without an answer; runInFrames in the app's own world beside the page's.
    function run(script) { view.runJavaScript(script, WebEngineScript.MainWorld) }
    function _frames(found, frame) {
        found.push(frame)
        for (const inner of frame.children) view._frames(found, inner)
        return found
    }
    function runInFrames(script) {
        // Without a callback, Qt takes no notice of the world and runs it in the page's.
        for (const frame of view._frames([], view.mainFrame)) frame.runJavaScript(script, WebEngineScript.ApplicationWorld, () => {})
    }
    // answered(id, ...) for each frame; returns how many there are.
    function askFrames(id, script) {
        const frames = view._frames([], view.mainFrame)
        for (const frame of frames)
            frame.runJavaScript(script, WebEngineScript.MainWorld, result => view.answered(id, JSON.stringify(result ?? null)))
        return frames.length
    }

    onJavaScriptConsoleMessage: (level, message, line, source) => view.said(message)
    onNavigationRequested: request => view.navigating(String(request.url), request.isMainFrame)
    onLoadingChanged: load => view.loaded(load.status, String(load.url), load.errorCode)
    onNewWindowRequested: request => view.windowAsked(String(request.requestedUrl), request.userInitiated,
                                                      request.destination === WebEngineNewWindowRequest.InNewBackgroundTab)
    onFullScreenRequested: request => { request.accept(); view.filled(request.toggleOn) }
    onRenderProcessTerminated: view.stopped()
    // Pages get no camera, microphone, location, or notifications.
    onPermissionRequested: permission => permission.deny()
    onRegisterProtocolHandlerRequested: request => request.reject()
    onContextMenuRequested: request => {
        request.accepted = true
        menu.link = String(request.linkUrl)
        menu.picture = request.mediaType === ContextMenuRequest.MediaTypeImage ? String(request.mediaUrl) : ""
        menu.chosen = request.selectedText.length > 0
        menu.typing = request.isContentEditable
        menu.popup(view, request.position.x, request.position.y)
    }

    AppMenu {
        id: menu
        property string link: ""
        property string picture: ""
        property bool chosen: false
        property bool typing: false

        AppMenuItem { text: "Open link in new tab"; visible: menu.link.startsWith("http"); onTriggered: view.windowAsked(menu.link, true, true) }
        AppMenuItem { text: "Copy link"; visible: menu.link.length > 0; onTriggered: view.triggerWebAction(WebEngineView.CopyLinkToClipboard) }
        AppMenuItem { text: "Copy picture"; visible: menu.picture.length > 0; onTriggered: view.triggerWebAction(WebEngineView.CopyImageToClipboard) }
        AppMenuItem { text: "Cut"; visible: menu.typing && menu.chosen; onTriggered: view.triggerWebAction(WebEngineView.Cut) }
        AppMenuItem { text: "Copy"; visible: menu.chosen; onTriggered: view.triggerWebAction(WebEngineView.Copy) }
        AppMenuItem { text: "Paste"; visible: menu.typing; onTriggered: view.triggerWebAction(WebEngineView.Paste) }
        AppMenuItem { text: "Select all"; visible: menu.typing; onTriggered: view.triggerWebAction(WebEngineView.SelectAll) }
        AppMenuItem { text: "Back"; visible: !menu.typing && view.canGoBack; onTriggered: view.goBack() }
        AppMenuItem { text: "Forward"; visible: !menu.typing && view.canGoForward; onTriggered: view.goForward() }
        AppMenuItem { text: "Reload"; visible: !menu.typing; onTriggered: view.reload() }
    }
}
