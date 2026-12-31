// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "components"
import "pages"

// The main window: six pages (Downloads, Browser, Library, Subscriptions, Sign-ins, Vaults) over the audio
// player and the run bar.
// Links dropped anywhere on the window are downloaded (or shown in Download options with Smart Mode
// off); closing keeps the app in the tray when that is on, so subscriptions and downloads carry on.
AppWindow {
    id: mainWin

    width: 1100
    height: 720
    minimumWidth: 820
    minimumHeight: 560
    // Starts hidden; app.py shows it after load unless it starts in the tray.
    visible: false
    title: appController.appName

    property int page: 0
    // The expanded audio player takes the page area.
    readonly property bool _nowPlaying: audioBar.expanded && playerController.hasAudio
    property bool _quitting: false
    // The height of the bars under the pages.
    readonly property real _footer: audioBar.height + (runBar.visible ? runBar.height : 0)
    readonly property bool _trayHide: prefsController.closeToTray && appController.trayAvailable

    // The pages, in the navigation pane's order (mainWin.page indexes them).
    readonly property int browserPage: 1
    readonly property int signInsPage: 4
    readonly property int vaultsPage: 5
    readonly property var pages: [
        { "text": "Downloads", "icon": "download" },
        { "text": "Browser", "icon": "globe" },
        { "text": "Library", "icon": "library" },
        { "text": "Subscriptions", "icon": "bell" },
        { "text": "Sign-ins", "icon": "key" },
        { "text": "Vaults", "icon": "shield" }
    ]

    titleActions: [
        AppButton {
            kind: "ghost"
            compact: true
            iconName: "info"
            toolTipText: "About " + appController.appName + " (F1)"
            onClicked: aboutDialog.open()
        }
    ]

    // The Browser's tabs take the title bar beside the navigation pane, which leaves the page their row.
    titleMiddle: TabStrip { id: tabStrip; anchors.fill: parent }
    titleMiddleShown: mainWin.page === mainWin.browserPage && !mainWin._nowPlaying
    titleMiddleX: navPane.width + Theme.spaceSm
    titleMiddleClicked: tabStrip.clickedWidth

    // A web page is drawn over the whole window, so a notice over it gets a window of its own.
    function tell(message) {
        (browser.webShown ? pageToast : toast).show(message)
    }

    // The main window's own keys, which a web page with the keyboard passes on (BrowserController).
    function pressKey(name) {
        if (name.startsWith("page")) mainWin.showPage(Number(name.slice(4)) - 1)
        else if (name === "link") mainWin.focusLink()
        else if (name === "options") mainWin.showOptions()
        else if (name === "preferences") mainWin.openPreferences()
        else if (name === "about") aboutDialog.open()
        else if (name === "pause") mainWin.pauseOrResume()
        else if (name === "quit") mainWin.quitApp()
    }
    // Show a page, also when it is the chosen one with the big player or a panel in its place.
    function showPage(index) {
        audioBar.expanded = false
        if (index === mainWin.browserPage && mainWin.page === index) browser.uncoverPage()
        mainWin.page = index
    }
    // A page opened any other way (a link, a sign-in) shows too.
    onPageChanged: audioBar.expanded = false
    // Sign in to a site for its downloads: in a tab of the Browser, else in another browser's window.
    property int _signInFrom: 0
    function signIn(siteKey) {
        if (browserController.canSignIn()) {
            mainWin._signInFrom = mainWin.page
            browserController.signIn(siteKey)
            mainWin.page = mainWin.browserPage
            return
        }
        mainWin.signInByWindow(siteKey)
    }
    function signInByWindow(siteKey) {
        mainWin.page = mainWin.signInsPage
        if (signInsController.browsers.length > 0) signInsController.openBrowserWindow(siteKey, "")
    }
    function focusLink() {
        mainWin.page = 0
        downloads.focusLink()
    }
    function showOptions() {
        mainWin.page = 0
        downloads.showOptions()
    }
    function pauseOrResume() {
        if (queueController.paused) queueController.resumeAll()
        else queueController.pauseAll()
    }

    // Open Preferences, at a section when one is named.
    readonly property var _preferences: preferences.item  // null until it is built
    readonly property bool _preferencesShown: mainWin._preferences !== null && mainWin._preferences.visible
    function openPreferences(section) {
        preferences.needed = true
        if (section) mainWin._preferences.showSection(section)
        mainWin._preferences.show()
        mainWin._preferences.raise()
        mainWin._preferences.requestActivate()
    }

    // The window opens with the Downloads and Browser pages; the rest is built once it shows.
    property bool buildRest: false
    onFrameSwapped: mainWin.buildRest = true

    // Quit the app (Ctrl+Q, or closing the window without the tray), asking first while downloading.
    function quitApp() {
        if (queueController.runningCount > 0) {
            quitDialog.open()
        } else {
            mainWin._quitting = true
            Qt.quit()
        }
    }

    onClosing: function (close) {
        if (mainWin._quitting) return
        close.accepted = false
        if (mainWin._trayHide) {
            mainWin.hide()
            appController.closedToTray()
        } else {
            mainWin.quitApp()
        }
    }

    Connections {
        target: appController
        function onNotice(message) { if (!mainWin._preferencesShown) mainWin.tell(message) }
        function onClipboardLink(url) { clipboardOffer.offer(url) }
    }
    Connections {
        target: updateController
        function onNotice(message) { if (!mainWin._preferencesShown && !aboutDialog.visible) mainWin.tell(message) }
    }
    // Bring the window up for something that needs an answer, even from the tray.
    function bringUp() {
        if (!mainWin.visible || mainWin.visibility === Window.Minimized)
            mainWin.showNormal()
        mainWin.raise()
        mainWin.requestActivate()
    }

    Connections {
        target: queueController
        // The countdown has to be seen to be cancelled, even with the window in the tray.
        function onWhenDoneCountdown(action) {
            mainWin.bringUp()
            countdown.start(action)
        }
        // Links to a video inside a playlist wait for "this video or the whole playlist?".
        function onPlaylistQuestion(count) {
            mainWin.bringUp()
            playlistQuestion.ask(count)
        }
        // A link's file is there already: open it, or download it again?
        function onRepeatQuestion(count) {
            mainWin.bringUp()
            repeatQuestion.ask(count)
        }
        // Smart Mode is off: links from the extension, the tray, or a second launch open Download options.
        function onOptionsRequested(links, kind) {
            mainWin.bringUp()
            mainWin.page = 0
            downloads.showLinks(links, kind)
        }
    }

    Shortcut { sequence: "Ctrl+,"; onActivated: mainWin.openPreferences() }
    Shortcut { sequence: "F1"; onActivated: aboutDialog.open() }
    Shortcut { sequence: "Ctrl+Q"; onActivated: mainWin.quitApp() }
    Shortcut { sequence: "Ctrl+1"; onActivated: mainWin.showPage(0) }
    Shortcut { sequence: "Ctrl+2"; onActivated: mainWin.showPage(1) }
    Shortcut { sequence: "Ctrl+3"; onActivated: mainWin.showPage(2) }
    Shortcut { sequence: "Ctrl+4"; onActivated: mainWin.showPage(3) }
    Shortcut { sequence: "Ctrl+5"; onActivated: mainWin.showPage(4) }
    Shortcut { sequence: "Ctrl+6"; onActivated: mainWin.showPage(5) }
    Shortcut { sequence: "Ctrl+K"; onActivated: mainWin.focusLink() }
    Shortcut {
        sequence: "Ctrl+L"
        onActivated: {
            if (mainWin.page === mainWin.browserPage) browser.focusAddress()
            else mainWin.focusLink()
        }
    }
    Shortcut { sequence: "Ctrl+Shift+O"; onActivated: mainWin.showOptions() }
    Shortcut { sequence: "Ctrl+Shift+P"; onActivated: mainWin.pauseOrResume() }
    // Ctrl+V outside a text box pastes the link into the link box.
    Shortcut {
        sequences: [StandardKey.Paste]
        enabled: !(mainWin.activeFocusItem instanceof TextInput) && !(mainWin.activeFocusItem instanceof TextEdit)
        onActivated: { mainWin.page = 0; downloads.pasteLink() }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            NavPane {
                id: navPane
                Layout.fillHeight: true
                Layout.preferredWidth: implicitWidth
                current: mainWin.page
                folded: { prefsController.revision; return prefsController.value("sidebar.folded") }
                onFoldRequested: function (fold) { prefsController.saveSettings({"sidebar.folded": fold}) }
                still: browser.webShown
                // Downloads turns its arrow while downloads run, as gfgLock's pages do for their work.
                busyItems: [queueController.busy]
                items: mainWin.pages
                onSelected: function (index) { mainWin.showPage(index) }

                // Smart Mode covers every way a link arrives (the box, the extension, the tray), so it
                // sits with the pages; its bulb lights up golden while it is on.
                NavPaneItem {
                    id: smartButton
                    Layout.fillWidth: true
                    compact: navPane.compact
                    text: "Smart Mode"
                    checked: downloads.smart
                    checkedTint: Theme.warningSoft
                    iconComponent: Component {
                        // As large as the pane's other icons (Fluent glyphs drawn at fluentScale).
                        SmartBulb {
                            lit: downloads.smart
                            warm: smartButton.hovered
                            size: Math.round(Theme.iconLg * Theme.fluentScale)
                        }
                    }
                    description: downloads.smart ? "On: downloads start at once with your defaults"
                                                 : "Off: choose the options for each download"
                    Accessible.checkable: true
                    Accessible.checked: downloads.smart
                    onClicked: prefsController.saveSettings({"downloads.smart_mode": !downloads.smart})
                }
                NavPaneItem {
                    Layout.fillWidth: true
                    compact: navPane.compact
                    text: "Preferences"
                    iconName: "settings"
                    onClicked: mainWin.openPreferences()
                }
            }

            // The page area: a light layer with a rounded top-left corner over the window's Mica, as
            // Windows 11 sets a page apart from its navigation pane.
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true

                Rectangle {
                    width: parent.width + radius
                    height: parent.height + radius
                    radius: Theme.radiusLarge
                    color: Theme.layer
                    border.width: 1
                    border.color: Theme.border
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.topMargin: 1
                    anchors.leftMargin: 1
                    spacing: 0

                    // The expanded audio player takes the page area; the pages keep their state behind it.
                    NowPlaying {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: mainWin._nowPlaying
                        player: audioBar.player
                        title: audioBar.title
                        artist: audioBar.artist
                    }

                    StackLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: !mainWin._nowPlaying
                        currentIndex: mainWin.page

                        DownloadsPage {
                            id: downloads
                            onVaultsRequested: mainWin.page = mainWin.vaultsPage
                            onOpenPreferences: mainWin.openPreferences("Tools")
                            onSignInRequested: function (siteKey) { mainWin.signIn(siteKey) }
                            onOpenBrowser: function (url) {
                                mainWin.page = mainWin.browserPage
                                browserController.openLink(url)
                            }
                            // Both pages show the same link's options: the one asked for them last.
                            onOptionsOpenChanged: if (downloads.optionsOpen) browser.optionsOpen = false
                        }
                        BrowserPage {
                            id: browser
                            window: mainWin
                            covered: quitDialog.visible || aboutDialog.visible || countdown.visible
                                || playlistQuestion.visible || drop.containsDrag
                            onSignInRequested: function (siteKey) { mainWin.signIn(siteKey) }
                            onOpenNetworkSettings: mainWin.openPreferences("Network")
                            onOptionsOpenChanged: if (browser.optionsOpen) downloads.optionsOpen = false
                        }
                        LaterLoader {
                            id: library
                            source: "pages/LibraryPage.qml"
                            allowed: mainWin.buildRest
                            needed: StackLayout.isCurrentItem
                            Connections {
                                target: library.item
                                function onVaultsRequested() { mainWin.page = mainWin.vaultsPage }
                                function onDownloadAgainRequested(url, kind) {
                                    mainWin.page = 0
                                    downloads.downloadAgain(url, kind)
                                }
                                function onAllDownloadAgainRequested(links) {
                                    mainWin.page = 0
                                    // Each link is one file's, so a video opened from a playlist is that video.
                                    for (var kind in links) queueController.addLinks(links[kind].join("\n"), kind, "video")
                                }
                            }
                        }
                        LaterLoader {
                            source: "pages/SubscriptionsPage.qml"
                            allowed: mainWin.buildRest
                            needed: StackLayout.isCurrentItem
                        }
                        LaterLoader {
                            id: signIns
                            source: "pages/SignInsPage.qml"
                            allowed: mainWin.buildRest
                            needed: StackLayout.isCurrentItem
                            Connections {
                                target: signIns.item
                                function onOpenLink(url) { mainWin.page = 0; downloads.openLink(url) }
                                function onSignInRequested(siteKey) { mainWin.signIn(siteKey) }
                            }
                        }
                        LaterLoader {
                            source: "pages/VaultsPage.qml"
                            allowed: mainWin.buildRest
                            needed: StackLayout.isCurrentItem
                        }
                    }

                    RunBar {
                        id: runBar
                        Layout.fillWidth: true
                        visible: mainWin.page === 0 && !mainWin._nowPlaying
                        updates: updateController
                    }
                }
            }
        }

        AudioBar {
            id: audioBar
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
        }

    }

    // Links (from a browser's address bar or a page) and .txt link lists dropped on the window.
    DropArea {
        id: drop
        anchors.fill: parent
        keys: ["text/uri-list", "text/plain"]
        onDropped: function (event) {
            var text = ""
            if (event.hasUrls) {
                for (var i = 0; i < event.urls.length; ++i) {
                    var url = event.urls[i].toString()
                    if (url.startsWith("file:") && url.toLowerCase().endsWith(".txt")) text += appController.readTextFile(url) + "\n"
                    else if (url.startsWith("http")) text += url + "\n"
                }
            }
            if (text.trim().length === 0 && event.hasText) text = event.text
            if (text.trim().length > 0) {
                mainWin.page = 0
                downloads.addDropped(text.trim())
                event.acceptProposedAction()
            }
        }
        Rectangle {
            anchors.fill: parent
            anchors.margins: Theme.spaceSm
            radius: Theme.radiusLarge
            color: Theme.dropFill
            border.width: 2
            border.color: Theme.accent
            opacity: drop.containsDrag ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }

            Text {
                textFormat: Text.PlainText
                anchors.centerIn: parent
                text: "Drop to download"
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontSubtitle
                font.weight: Font.DemiBold
                color: Theme.accent
            }
        }
    }

    Toast {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: mainWin._footer + Theme.spaceLg
    }

    FloatingWindow {
        id: pageNotice
        anchorWindow: mainWin
        width: pageToast.implicitWidth + 4
        height: pageToast.implicitHeight + 4
        visible: pageToast.visible && browser.webShown && mainWin.visible && mainWin.visibility !== Window.Minimized
        function place() {
            pageNotice.placeAt(toast.parent, (toast.parent.width - pageNotice.width) / 2,
                               toast.parent.height - toast.anchors.bottomMargin - pageNotice.height)
        }
        onVisibleChanged: if (visible) pageNotice.place()
        onWidthChanged: pageNotice.place()
        Toast {
            id: pageToast
            anchors.fill: parent
            anchors.margins: 2
        }
    }
    // Tooltips and the copied-link offer, too, are drawn in windows of their own while a web page shows.
    Binding {
        target: Theme
        property: "overWebPage"
        value: browser.webShown
    }
    Connections {
        target: browserController
        function onKeyPressed(name) { mainWin.pressKey(name) }
        // The site's tab has closed: back to where Sign in was clicked.
        function onSignInRefused(siteKey) { mainWin.signInByWindow(siteKey) }
        function onSignInFinished() { if (mainWin.page === mainWin.browserPage) mainWin.page = mainWin._signInFrom }
    }

    // Desktop notifications (a download finished, new uploads), shown even while the window is in
    // the tray. A click brings the window forward; Show in folder shows the saved file.
    NotificationCard {
        id: desktopNotice
        anchorWindow: mainWin
        timeoutMs: 20000
        clickable: true
        hideWhenAppActive: true
        onClicked: notifier.showWindow()
        onPrimaryClicked: notifier.showFile()
    }
    Connections {
        target: notifier
        function onPosted(heading, message, hasFile) {
            desktopNotice.show(heading, message, hasFile ? "Show in folder" : "", "")
        }
    }

    // Before a vault's auto-lock: a card with one more period and Lock now, unless gfgLock's window shows its own.
    NotificationCard {
        id: vaultNotice
        property string vaultId: ""
        iconName: "shield"
        anchorWindow: mainWin
        onPrimaryClicked: vaultController.extend(vaultNotice.vaultId)
        onSecondaryClicked: vaultController.lockNow(vaultNotice.vaultId)
    }
    Connections {
        target: vaultController
        function onLockWarning(vaultId, name, seconds, extendText) {
            vaultNotice.vaultId = vaultId
            var when = seconds >= 90 ? Math.round(seconds / 60) + " minutes" : "a minute"
            vaultNotice.show(name + " locks in " + when, "It hasn't been used for a while.", extendText, "Lock now")
        }
        function onChanged() {
            if (vaultNotice.showing && !vaultController.vaults.some(v => v.vaultId === vaultNotice.vaultId && v.open))
                vaultNotice.dismiss()
        }
    }

    // A copied link the app can download (Preferences: Offer copied links).
    Popup {
        id: clipboardOffer
        property string url: ""
        function offer(url) {
            clipboardOffer.url = url
            clipboardOffer.open()
            offerTimer.restart()
            offerText.Accessible.announce("Download the copied link?")
        }
        focus: true
        PageLayer { popup: clipboardOffer }
        x: (mainWin.width - width) / 2
        y: mainWin.height - mainWin._footer - height - Theme.spaceXl * 3
        width: Math.min(mainWin.width - 2 * Theme.spaceXl, 560)
        padding: Theme.spaceMd
        closePolicy: Popup.CloseOnEscape
        background: Rectangle { radius: Theme.radiusLarge; color: Theme.surface; border.width: 1; border.color: Theme.borderStrong }
        Timer { id: offerTimer; interval: 12000; onTriggered: clipboardOffer.close() }
        contentItem: RowLayout {
            spacing: Theme.spaceSm
            Icon { name: "link"; size: Theme.iconLg; color: Theme.accent }
            Text {
                id: offerText
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: "Download the copied link?\n" + clipboardOffer.url
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.text
                elide: Text.ElideMiddle
                maximumLineCount: 2
            }
            AppButton {
                kind: "primary"
                text: "Download"
                iconName: "download"
                onClicked: {
                    clipboardOffer.close()
                    mainWin.page = 0
                    queueController.receiveLinks(clipboardOffer.url, prefsController.value("downloads.kind"))
                }
            }
            AppButton {
                kind: "ghost"
                compact: true
                iconName: "close"
                toolTipText: "Not this one"
                onClicked: clipboardOffer.close()
            }
        }
    }

    // The queue finished with an action chosen: a minute to change one's mind.
    AppDialog {
        id: countdown
        property string action: "nothing"
        property int left: 60
        function start(action) {
            countdown.action = action
            countdown.left = 60
            countdown.standardButton(Dialog.Cancel).text = action === "quit" ? "Don't quit" : "Keep the PC on"
            countdown.open()
            countdownTimer.start()
        }
        title: "Downloads finished"
        standardButtons: Dialog.Cancel
        defaultButton: Dialog.Cancel
        width: 420
        onRejected: { countdownTimer.stop(); queueController.cancelWhenDone() }
        Timer {
            id: countdownTimer
            interval: 1000
            repeat: true
            onTriggered: {
                countdown.left -= 1
                if (countdown.left <= 0) {
                    countdownTimer.stop()
                    countdown.close()
                    queueController.performWhenDone()
                }
            }
        }
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: ({"quit": "The app quits", "sleep": "The PC goes to sleep", "hibernate": "The PC hibernates",
                    "shutdown": "The PC shuts down"})[countdown.action] + " in " + countdown.left
                + (countdown.left === 1 ? " second." : " seconds.")
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }

    PlaylistQuestion {
        id: playlistQuestion
    }
    RepeatQuestion {
        id: repeatQuestion
    }

    AppDialog {
        id: quitDialog
        title: "Quit while downloading?"
        standardButtons: Dialog.Yes | Dialog.Cancel
        defaultButton: Dialog.Cancel
        width: 420
        onAccepted: { mainWin._quitting = true; Qt.quit() }
        Component.onCompleted: {
            quitDialog.standardButton(Dialog.Yes).text = "Quit"
            quitDialog.standardButton(Dialog.Cancel).text = "Keep downloading"
        }
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Downloads continue the next time the app opens."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }

    AppDialog {
        id: aboutDialog
        title: "About " + appController.appName
        width: Math.min(480, mainWin.width - 48)
        // A short window scrolls the dialog's text instead of cutting it off; the scroll bar sits in
        // the dialog's right margin.
        height: Math.min(implicitHeight, (parent ? parent.height : mainWin.height) - 2 * Theme.spaceSm)
        standardButtons: Dialog.Close
        defaultButton: Dialog.Close

        Flickable {
            id: aboutScroll
            anchors.fill: parent
            anchors.rightMargin: -Theme.scrollLane
            implicitHeight: aboutColumn.implicitHeight
            contentHeight: aboutColumn.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}

            FocusScroll { flickable: aboutScroll }

            ColumnLayout {
                id: aboutColumn
                width: aboutScroll.width - Theme.scrollLane
                spacing: Theme.spaceMd

                RowLayout {
                    spacing: Theme.spaceLg
                    Image {
                        source: "../assets/icons/Square44x44Logo.targetsize-48.png"
                        Layout.preferredWidth: 48
                        Layout.preferredHeight: 48
                        fillMode: Image.PreserveAspectFit
                        Accessible.ignored: true
                    }
                    ColumnLayout {
                        spacing: 2
                        Text {
                            textFormat: Text.PlainText
                            text: appController.appName + " " + appController.appVersion
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSubtitle
                            font.weight: Font.DemiBold
                            color: Theme.text
                        }
                        Text {
                            textFormat: Text.PlainText
                            text: "By " + appController.appAuthor
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                        }
                    }
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: appController.appDescription + "."
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                    wrapMode: Text.WordWrap
                }
                // Every shortcut, in a two-column table: keys, then what they do.
                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Theme.spaceLg
                    rowSpacing: 2
                    Accessible.role: Accessible.Table
                    Accessible.name: "Keyboard shortcuts"

                    Repeater {
                        // [text, kind]: a key, what it does, or a heading across both columns.
                        model: [
                            ["Ctrl+V", "key"], ["Paste a link", "action"],
                            ["Ctrl+K", "key"], ["Search box", "action"],
                            ["Ctrl+Enter", "key"], ["Download, in Download options", "action"],
                            ["Ctrl+Shift+O", "key"], ["Download options", "action"],
                            ["Ctrl+Shift+P", "key"], ["Pause or resume all", "action"],
                            ["Ctrl+1 to Ctrl+6", "key"], ["Pages", "action"],
                            ["Ctrl+L", "key"], ["Address bar, in Browser", "action"],
                            ["Alt+Home", "key"], ["Home, in Browser", "action"],
                            ["Ctrl+H", "key"], ["History, in Browser", "action"],
                            ["Ctrl+,", "key"], ["Preferences", "action"],
                            ["Ctrl+Q", "key"], ["Quit", "action"],
                            ["F1", "key"], ["About", "action"],
                            ["In a list", "heading"],
                            ["Space", "key"], ["Pause, resume, or play", "action"],
                            ["Ctrl+Space, Ctrl+A", "key"], ["Select one, select all", "action"],
                            ["Right, Left", "key"], ["Open or close a playlist", "action"],
                            ["Delete", "key"], ["Remove", "action"],
                            ["Shift+F10 or Menu", "key"], ["More actions", "action"]
                        ]
                        delegate: Text {
                            required property var modelData
                            textFormat: Text.PlainText
                            Layout.columnSpan: modelData[1] === "heading" ? 2 : 1
                            Layout.topMargin: modelData[1] === "heading" ? Theme.spaceXs : 0
                            Layout.fillWidth: modelData[1] === "action"
                            text: modelData[0]
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            font.weight: modelData[1] === "action" ? Font.Normal : Font.DemiBold
                            color: modelData[1] === "action" ? Theme.textMuted : Theme.text
                            wrapMode: Text.WordWrap
                        }
                    }
                }
                RowLayout {
                    spacing: Theme.spaceSm
                    AppButton {
                        text: "Check for updates"
                        iconName: "sync"
                        enabled: updateController.status !== "checking" && updateController.status !== "downloading"
                        onClicked: updateController.checkNow()
                    }
                    AppButton {
                        kind: "ghost"
                        text: "Download page"
                        iconName: "openExternal"
                        onClicked: updateController.openDownloadPage()
                    }
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: Theme.spaceXs
                    AppButton {
                        kind: "ghost"
                        compact: true
                        text: "Privacy policy"
                        iconName: "openExternal"
                        onClicked: Qt.openUrlExternally(appController.privacyUrl)
                    }
                    AppButton {
                        kind: "ghost"
                        compact: true
                        text: "Licences"
                        iconName: "openExternal"
                        onClicked: Qt.openUrlExternally(appController.licensesUrl)
                    }
                    AppButton {
                        kind: "ghost"
                        compact: true
                        text: "Report a problem"
                        iconName: "openExternal"
                        onClicked: Qt.openUrlExternally(appController.issuesUrl)
                    }
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    visible: text !== ""
                    text: updateController.message
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: updateController.status === "error" ? Theme.danger : Theme.textMuted
                    wrapMode: Text.WordWrap
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }
        }
    }

    LaterLoader {
        id: preferences
        source: "PreferencesWindow.qml"
        allowed: mainWin.buildRest
        onLoaded: mainWin._preferences.transientParent = mainWin
    }

    PlayerWindow {
        id: videoPlayer
        transientParent: null  // a window of its own: it can sit on another screen or stay on top
    }

    PhotoViewerWindow {
        id: photoViewer
        transientParent: null  // a window of its own, as the video player is
    }
}
