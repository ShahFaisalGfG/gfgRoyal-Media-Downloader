// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../components"

// Browser: open a video's page, watch it, and download what it plays. Normal keeps its sign-ins and
// history; Incognito keeps nothing. Download takes the video that plays, or lists the page's videos to
// choose from when none does; the page's other videos carry a small Download button of their own.
// The page is a window of its own, drawn over everything here, so the options open beside it (or in its
// place in a narrow window), and `covered` hides it while a dialog is open.
Item {
    id: page

    property var window: null
    // Something of the app's has to show where the page is.
    property bool covered: false
    property bool optionsOpen: false
    property string kind: "video"
    readonly property bool optionsShown: page.optionsOpen && (analyzeController.busy || analyzeController.hasResult)
    readonly property bool choosing: browserController.videos.count > 0
    readonly property bool _panelShown: page.optionsShown || page.choosing
    readonly property bool _beside: page.width >= 800
    // The page itself can be seen, so whatever the app draws there is hidden behind it.
    readonly property bool webShown: page.visible && browserController.opened && !page.covered && (page._beside || !page._panelShown)
    readonly property bool _inUse: page.visible && page.window !== null && page.window.visible

    signal signInRequested(string siteKey)
    signal openNetworkSettings()

    function focusAddress() {
        browserController.takeKeyboard()
        address.selectInput()
    }

    on_InUseChanged: if (page._inUse) browserController.wake()

    Connections {
        target: browserController
        function onOptionsRequested() {
            page.kind = prefsController.value("downloads.kind") === "audio" ? "audio" : "video"
            page.optionsOpen = true
        }
        function onAddressRequested() { page.focusAddress() }
    }
    Binding {
        target: browserController
        property: "pageBackdrop"
        value: Theme.background
    }
    Binding {
        target: browserController
        property: "darkPages"
        value: Theme.dark
    }

    Shortcut { sequence: "F6"; enabled: page.visible; onActivated: browserController.focusPage() }
    Shortcut { sequences: ["F5", "Ctrl+R"]; enabled: page.visible; onActivated: browserController.reload() }
    Shortcut { sequence: "Alt+Left"; enabled: page.visible; onActivated: browserController.back() }
    Shortcut { sequence: "Alt+Right"; enabled: page.visible; onActivated: browserController.forward() }
    Shortcut { sequence: "Ctrl+T"; enabled: page.visible; onActivated: browserController.press("newTab") }
    Shortcut { sequence: "Ctrl+Shift+T"; enabled: page.visible; onActivated: browserController.press("reopenTab") }
    Shortcut { sequences: ["Ctrl+W", "Ctrl+F4"]; enabled: page.visible; onActivated: browserController.press("closeTab") }
    Shortcut { sequence: "Ctrl+Tab"; enabled: page.visible; onActivated: browserController.press("nextTab") }
    Shortcut { sequences: ["Ctrl+Shift+Tab", "Ctrl+Shift+Backtab"]; enabled: page.visible; onActivated: browserController.press("previousTab") }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        TabStrip {
            Layout.fillWidth: true
            Layout.margins: Theme.spaceMd
            Layout.bottomMargin: 0
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: Theme.spaceMd
            Layout.topMargin: Theme.spaceSm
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
                    popupType: Theme.overWebPage ? Popup.Window : Popup.Item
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
                kind: "ghost"
                iconName: "pin"
                toolTipText: "Add to speed dial"
                enabled: !browserController.blank && !browserController.private
                onClicked: speedDialController.addPage(browserController.address, browserController.title)
            }
            SegmentedChoice {
                Layout.leftMargin: Theme.spaceXs
                accessibleName: "Browsing mode"
                value: browserController.private ? "private" : "normal"
                options: [
                    {"label": "Normal", "code": "normal", "icon": "globe"},
                    {"label": "Incognito", "code": "private", "icon": "hide"}
                ]
                onActivated: function (code) { browserController.setPrivate(code === "private") }
            }
            AppButton {
                Layout.leftMargin: Theme.spaceXs
                kind: "primary"
                iconName: "download"
                text: browserController.finding ? "Looking..." : "Download"
                toolTipText: toolsController.ready ? "Download the playing video" : "Get the download tools first"
                enabled: browserController.opened && !browserController.finding && toolsController.ready
                onClicked: browserController.findVideos()
            }
        }

        ProgressBar {
            Layout.fillWidth: true
            Layout.preferredHeight: 2
            opacity: browserController.loading ? 1 : 0
            indeterminate: browserController.loading
            Accessible.name: "Loading the page"
            Accessible.ignored: !browserController.loading
        }

        WarningNotice {
            Layout.fillWidth: true
            Layout.margins: Theme.spaceSm
            visible: browserController.message.length > 0
            text: browserController.message
            AppButton {
                readonly property string _label: ({"reload": "Reload", "open": "Open",
                    "use_sign_in": "Use", "signed_in": "Done"})[browserController.messageAction] || ""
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
            offerBrowser: false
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

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: page._beside || !page._panelShown

                WindowContainer {
                    anchors.fill: parent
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

            ColumnLayout {
                Layout.fillWidth: !page._beside
                Layout.fillHeight: true
                Layout.preferredWidth: Math.min(430, page.width * 0.46)
                Layout.margins: Theme.spaceMd
                visible: page._panelShown
                spacing: Theme.spaceSm

                PageVideos {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: page.choosing
                    onChosen: function (place) { browserController.choose(place) }
                    onLinkRequested: browserController.readLink()
                    onClosed: browserController.closeChoices()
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
                Item { Layout.fillHeight: true; visible: !page.choosing }
            }
        }
    }
}
