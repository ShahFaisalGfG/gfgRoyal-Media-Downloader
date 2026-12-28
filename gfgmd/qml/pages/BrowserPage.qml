// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../components"

// Browser: open a video's page, watch it, and download what it plays. Normal keeps its sign-ins and
// history; Incognito keeps nothing. The page's videos carry their own Download button, the one playing under it;
// a page with several, such as a playlist, has one in the address bar.
// On Windows the page is a window of its own, drawn over everything here, so the options have their part cut out of
// it: they lie over the page, which keeps its size (a narrow window shows them in its place). `covered` hides it
// while a dialog is open. On Linux it is an item in the WindowContainer, which has no window then.
Item {
    id: page

    property var window: null
    // Something of the app's has to show where the page is.
    property bool covered: false
    property bool optionsOpen: false
    property bool historyOpen: false
    property string kind: "video"
    readonly property bool historyShown: page.historyOpen && !browserController.private
    readonly property bool optionsShown: !page.historyShown && page.optionsOpen && browserController.optionsHere && analyzeController.inBrowser
        && (analyzeController.busy || analyzeController.hasResult)
    readonly property bool choosing: !page.historyShown && browserController.videos.count > 0
    readonly property bool _panelShown: page.optionsShown || page.choosing || page.historyShown
    readonly property bool _over: page.width >= 800
    // The page itself can be seen, so whatever the app draws there is hidden behind it.
    readonly property bool webShown: page.visible && browserController.opened && !browserController.preparing && !page.covered && (page._over || !page._panelShown)
    readonly property bool _inUse: page.visible && page.window !== null && page.window.visible

    signal signInRequested(string siteKey)
    signal openNetworkSettings()

    function focusAddress() {
        browserController.takeKeyboard()
        address.selectInput()
    }

    function showHistory(shown) {
        page.historyOpen = shown
        if (shown) browserController.takeKeyboard()
        else browserController.focusPage()
    }

    // Browser clicked while it is already chosen: in a narrow window, a panel there gives the page its place back.
    function uncoverPage() {
        if (page._over || !page._panelShown) return
        page.historyOpen = false
        page.optionsOpen = false
        if (page.choosing) browserController.closeChoices()
    }

    on_InUseChanged: if (page._inUse) browserController.wake()

    Connections {
        target: browserController
        function onOptionsRequested() {
            page.kind = prefsController.value("downloads.kind") === "audio" ? "audio" : "video"
            page.historyOpen = false
            page.optionsOpen = true
        }
        function onHistoryRequested() { page.showHistory(!page.historyShown && !browserController.private) }
        function onAddressRequested() { page.focusAddress() }
    }
    Connections {
        target: browserController.videos
        function onCountChanged() { if (browserController.videos.count > 0) page.historyOpen = false }
    }
    Binding {
        target: browserController
        property: "pageBackdrop"
        value: Theme.background
    }
    Binding {
        target: browserController
        property: "pageCover"
        value: page._over && page._panelShown ? panel.width : 0
    }
    Binding {
        target: browserController
        property: "darkPages"
        value: Theme.dark
    }

    Shortcut { sequence: "F6"; enabled: page.visible; onActivated: browserController.focusPage() }
    Shortcut { sequences: ["F5", "Ctrl+R"]; enabled: page.visible; onActivated: browserController.reload() }
    Shortcut { sequence: "Ctrl+H"; enabled: page.visible; onActivated: browserController.press("history") }
    Shortcut { sequence: "Alt+Left"; enabled: page.visible; onActivated: browserController.back() }
    Shortcut { sequence: "Alt+Right"; enabled: page.visible; onActivated: browserController.forward() }
    Shortcut { sequence: "Alt+Home"; enabled: page.visible; onActivated: browserController.press("home") }
    Shortcut { sequence: "Ctrl+T"; enabled: page.visible; onActivated: browserController.press("newTab") }
    Shortcut { sequence: "Ctrl+Shift+T"; enabled: page.visible; onActivated: browserController.press("reopenTab") }
    Shortcut { sequences: ["Ctrl+W", "Ctrl+F4"]; enabled: page.visible; onActivated: browserController.press("closeTab") }
    Shortcut { sequence: "Ctrl+Tab"; enabled: page.visible; onActivated: browserController.press("nextTab") }
    Shortcut { sequences: ["Ctrl+Shift+Tab", "Ctrl+Shift+Backtab"]; enabled: page.visible; onActivated: browserController.press("previousTab") }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: Theme.spaceSm
            Layout.leftMargin: Theme.spaceMd
            Layout.rightMargin: Theme.spaceMd
            spacing: Theme.spaceXs

            AppButton {
                kind: "ghost"
                iconName: "back"
                toolTipText: "Back (Alt+Left)"
                enabled: browserController.canGoBack
                onClicked: browserController.back()
            }
            AppButton {
                kind: "ghost"
                iconName: "onward"
                toolTipText: "Forward (Alt+Right)"
                enabled: browserController.canGoForward
                onClicked: browserController.forward()
            }
            AppButton {
                kind: "ghost"
                iconName: browserController.loading ? "close" : "refresh"
                toolTipText: browserController.loading ? "Stop" : "Reload (F5)"
                enabled: !browserController.blank
                onClicked: browserController.reload()
            }
            AppButton {
                kind: "ghost"
                iconName: "home"
                toolTipText: "Home (Alt+Home)"
                enabled: !browserController.blank
                onClicked: browserController.home()
            }
            AddressBar {
                id: address
                Layout.fillWidth: true
                anchorWindow: page.window
                onOpened: function (text) { browserController.open(text) }
                onFinished: browserController.focusPage()
            }
            AppButton {
                id: shield
                readonly property string _state: browserController.blocking
                kind: "ghost"
                tells: true
                leftPadding: (width - Theme.iconMd) / 2
                // Filled while it blocks, red when it can't.
                iconComponent: Icon {
                    name: "shield"
                    size: Theme.iconMd
                    selectable: true
                    selected: shield._state === "on"
                    color: selected ? Theme.accent : shield._state === "failed" ? Theme.danger : Theme.textMuted
                }
                toolTipText: ({"on": "Ads and trackers are blocked", "allowed": "Ads are allowed on this site",
                    "off": "Blocking is off", "waiting": "Blocking isn't ready yet", "failed": "Blocking isn't working",
                    "later": "Blocking starts with the next Incognito"})[shield._state] || ""
                onClicked: shieldMenu.popup(shield, 0, shield.height + 4)

                AppMenu {
                    id: shieldMenu
                    PageLayer { popup: shieldMenu }
                    AppMenuItem {
                        readonly property bool _allowed: shield._state === "allowed"
                        visible: browserController.site.length > 0 && (_allowed || shield._state === "on")
                        text: (_allowed ? "Block ads on " : "Allow ads on ") + browserController.site
                        onTriggered: browserController.allowSite(!_allowed)
                    }
                    AppMenuItem {
                        visible: shield._state === "off"
                        text: "Turn on blocking"
                        onTriggered: prefsController.saveSettings({"browser.block_ads": true})
                    }
                    AppMenuItem {
                        visible: shield._state === "failed"
                        text: "Try again"
                        onTriggered: browserController.tryBlocking()
                    }
                    AppMenuItem { text: "Blocking settings"; onTriggered: page.openNetworkSettings() }
                }
            }
            AppButton {
                visible: !browserController.private
                kind: "ghost"
                iconName: "history"
                toolTipText: "History (Ctrl+H)"
                checked: page.historyShown
                onClicked: page.showHistory(!page.historyShown)
            }
            AppButton {
                id: incognito
                readonly property bool _open: browserController.private
                kind: "ghost"
                round: true
                checked: incognito._open
                iconComponent: IncognitoIcon { color: incognito._open || incognito.hovered ? Theme.accent : Theme.text }
                toolTipText: incognito._open ? "Back to Normal" : "Incognito"
                Accessible.name: "Incognito"
                Accessible.checkable: true
                onClicked: browserController.setPrivate(!incognito._open)
            }
        }

        ProgressBar {
            Layout.fillWidth: true
            Layout.preferredHeight: 2
            readonly property bool _working: browserController.loading || browserController.finding
            opacity: _working ? 1 : 0
            indeterminate: _working
            Accessible.name: browserController.loading ? "Loading the page" : "Looking for the video"
            Accessible.ignored: !_working
        }

        WarningNotice {
            Layout.fillWidth: true
            Layout.margins: Theme.spaceSm
            visible: browserController.message.length > 0
            text: browserController.message
            AppButton {
                readonly property string _label: ({"reload": "Reload", "open": "Open",
                    "signed_in": "Done"})[browserController.messageAction] || ""
                visible: _label.length > 0
                compact: true
                text: _label
                onClicked: browserController.act()
            }
            AppButton {
                kind: "ghost"
                compact: true
                iconName: "close"
                toolTipText: "Dismiss"
                onClicked: browserController.dismiss()
            }
        }
        LinkNotice {
            Layout.fillWidth: true
            Layout.margins: Theme.spaceSm
            inBrowser: true
            onSignInRequested: function (siteKey) { page.signInRequested(siteKey) }
        }

        // A server of the user's own is typed in Preferences.
        ChoiceMenu {
            id: dnsMenu
            readonly property string _used: { prefsController.revision; return prefsController.value("network.dns") }
            readonly property var _servers: prefsController.options.dns.filter(option => option.code !== "custom" && option.code !== dnsMenu._used)
            parent: page
            choices: dnsMenu._servers.map(option => option.label)
            onChosen: function (index) { prefsController.saveSettings({"network.dns": dnsMenu._servers[index].code}) }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Item {
                anchors.fill: parent
                visible: page._over || !page._panelShown

                WindowContainer {
                    id: pages
                    anchors.fill: parent
                    Component.onCompleted: browserController.useArea(pages)
                    visible: page.webShown
                    window: browserController.pageWindow
                }
                SpeedDial {
                    anchors.fill: parent
                    visible: browserController.blank
                    onOpened: function (address) { browserController.open(address) }
                }

                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 2 * Theme.spaceXl, 460)
                    visible: browserController.preparing
                    spacing: Theme.spaceMd

                    EmptyState {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.fillWidth: true
                        iconName: "shield"
                        title: "Getting the ad blockers ready"
                        text: "Only the first time. It can take up to a minute."
                    }
                    AppButton {
                        Layout.alignment: Qt.AlignHCenter
                        kind: "ghost"
                        text: "Open without them"
                        onClicked: browserController.openUnblocked()
                    }
                }
                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 2 * Theme.spaceXl, 460)
                    visible: browserController.problem.length > 0
                    spacing: Theme.spaceMd

                    EmptyState {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.fillWidth: true
                        iconName: "warning"
                        title: "The page can't open"
                        text: browserController.problem
                    }
                    RowLayout {
                        Layout.alignment: Qt.AlignHCenter
                        spacing: Theme.spaceSm
                        AppButton {
                            visible: browserController.needsRuntime
                            kind: "primary"
                            text: "Get WebView2"
                            iconName: "openExternal"
                            onClicked: appController.openUrl(browserController.runtimePage)
                        }
                        AppButton {
                            id: switchDns
                            visible: browserController.dnsFailed
                            kind: "primary"
                            text: "Switch DNS"
                            iconName: "globe"
                            onClicked: dnsMenu.openBelow(switchDns)
                        }
                        AppButton {
                            visible: browserController.dnsFailed
                            text: "DNS settings"
                            iconName: "settings"
                            onClicked: page.openNetworkSettings()
                        }
                        AppButton {
                            kind: browserController.dnsFailed ? "ghost" : "secondary"
                            text: "Try again"
                            iconName: "refresh"
                            onClicked: browserController.tryAgain()
                        }
                    }
                }
            }

            Rectangle {
                id: panel
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.right: parent.right
                width: page._over ? Math.min(430, page.width * 0.46) + 2 * Theme.spaceMd : parent.width
                visible: page._panelShown
                color: Theme.background

                Rectangle {
                    width: 1
                    height: parent.height
                    visible: page._over
                    color: Theme.border
                }
                // A press beside the controls isn't one on what lies under the panel.
                MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; hoverEnabled: true; onWheel: wheel => wheel.accepted = true }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: Theme.spaceMd
                    spacing: Theme.spaceSm

                    PageVideos {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: page.choosing
                        onChosen: function (place) { browserController.choose(place) }
                        onLinkRequested: browserController.readLink()
                        onClosed: browserController.closeChoices()
                    }
                    HistoryPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: page.historyShown
                        onChosen: function (address) { page.historyOpen = false; browserController.open(address) }
                        onSeveralChosen: function (pages, together) {
                            page.historyOpen = false
                            browserController.openPages(pages, together)
                        }
                        onClosed: page.showHistory(false)
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: options.wanted
                        spacing: Theme.spaceSm
                        SegmentedChoice {
                            visible: !analyzeController.photos && !analyzeController.songsOnly
                            accessibleName: "Save as"
                            value: page.kind
                            options: [
                                {"label": "Video", "code": "video", "icon": "video"},
                                {"label": "Audio", "code": "audio", "icon": "audio"}
                            ]
                            onActivated: function (code) { page.kind = code }
                        }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            visible: browserController.hasOthers
                            kind: "ghost"
                            text: "Other videos"
                            iconName: "list"
                            onClicked: browserController.listVideos()
                        }
                    }
                    // Made when first needed: it is as large as the rest of the page. In a short window it
                    // scrolls inside the height that is left.
                    Loader {
                        id: options
                        readonly property bool wanted: page.optionsShown && !page.choosing
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.maximumHeight: implicitHeight
                        active: false
                        visible: options.wanted
                        onWantedChanged: if (options.wanted) options.active = true
                        sourceComponent: OptionsPanel {
                            maxHeight: page.height
                            kind: page.kind
                            offerBrowser: false
                            Component.onCompleted: reset()
                            onClosed: page.optionsOpen = false
                            onQueued: appController.notice("Added to Downloads.")
                        }
                    }
                    Item { Layout.fillHeight: true; visible: options.wanted }
                }
            }
        }
    }
}
