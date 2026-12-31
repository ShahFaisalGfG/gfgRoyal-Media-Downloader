// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQml.Models

import "../components"
import "../components/ListMenu.js" as ListMenu
import "../components/MediaKind.js" as MediaKind

// Paste link downloads the copied link, or the search box takes a link or words to search, saved as
// "Save as" says (Auto picks from each link). With Smart Mode on it downloads at once with the defaults
// from Preferences; off, Download options open first.
// Below, the queue: every download with its progress, its buttons, and a menu of everything else; a
// playlist lists its videos under it, each with how it is doing.
Item {
    id: page

    signal openPreferences()
    signal vaultsRequested()
    signal signInRequested(string siteKey)
    signal openBrowser(string url)

    property bool optionsOpen: false
    // Download options show (or the link is being read).
    readonly property bool optionsShown: page.optionsOpen && !analyzeController.inBrowser && (analyzeController.busy || analyzeController.hasResult)
    // The tallest the options and a search's results grow: most of the page when it is short, or with
    // nothing in the list below.
    readonly property real panelHeight: Math.max(240, queueView.count > 0 && page.height >= 600 ? page.height * 0.62
        : page.height - 2 * Theme.spaceXl - Theme.controlHeight - Theme.spaceLg)
    // The Video | Audio switch, and Smart Mode (Download downloads at once with the defaults).
    // "Save as": auto (picked from each link), video, audio, or photo (a post's pictures).
    // Download again starts from its file's own type, which leaves the switch's own choice as it was.
    property string onceKind: ""
    readonly property bool again: page.optionsShown && page.onceKind.length > 0
    readonly property string kind: {
        prefsController.revision
        var chosen = page.again ? page.onceKind : prefsController.value("downloads.kind")
        return ["auto", "video", "audio", "photo"].indexOf(chosen) >= 0 ? chosen : "auto"
    }
    readonly property bool smart: { prefsController.revision; return prefsController.value("downloads.smart_mode") !== false }

    // Downloads that saved nothing and are finished (cancelled, failed, already downloaded) go at
    // once, with their unfinished parts; any in progress or with saved files asks first.
    function removeJobs(jobIds, name) {
        var removal = queueController.removal(jobIds)
        if (removal.inProgress === 0 && removal.savedFiles === 0) {
            queueController.applyToJobs("remove", jobIds)
            selection.clear()
        } else {
            removeDialog.show(jobIds, name, removal)
        }
    }
    function removeJob(jobId, title) {
        page.removeJobs([jobId], title)
    }

    // ── A vault's downloads ──────────────────────────────────────────────

    // Its password shows them; without gfgLock, the Vaults tab says what to do.
    function openVault(vaultId, name) {
        if (vaultController.state === "checking") return
        var vault = vaultController.vaults.find(known => known.vaultId === vaultId)
        if (vaultController.state !== "ready" || !vault) page.vaultsRequested()
        else if (vault.problem) appController.notice(vault.problem)
        else {
            passwordDialog.ask(vault, "unlock")
            vaultController.refresh()  // it may have been unlocked in gfgLock since
        }
    }
    function toggleVault(row) {
        queueController.applyToVault(row.canPause ? "pause" : row.canResume ? "resume" : "retry", row.vaultId)
    }
    function removeVault(row) {
        page.removeJobs(queueController.vaultJobs(row.vaultId), row.title)
    }

    // ── Picking several downloads ────────────────────────────────────────

    // Downloads are picked, not the videos listed under a playlist. The list changes four times a
    // second while downloading, so the selection is checked only when rows leave it.
    function jobIds(from, to) {
        var ids = []
        var first = from === undefined ? 0 : from
        var last = to === undefined ? queueController.model.count - 1 : to
        for (var i = first; i <= last; ++i) {
            var row = queueController.model.get(i)
            if (row.rowType === "job") ids.push(row.jobId)
        }
        return ids
    }
    function selectRange(index) {
        var from = Math.min(selection.anchor < 0 ? index : selection.anchor, index)
        var to = Math.max(selection.anchor < 0 ? index : selection.anchor, index)
        selection.addRange(page.jobIds(from, to))
    }
    function toggleRow(index) {
        var row = queueController.model.get(index)
        if (row.rowType === "job") selection.toggle(row.jobId, index)
    }
    // What the picked downloads allow, asked again as the queue changes.
    readonly property var picked: {
        queueController.runningCount  // re-read on every change of the queue
        return selection.count > 0 ? queueController.pickedFlags(selection.ids) : ({})
    }
    // A picked download's menu is for all that are picked.
    function openJobMenu(jobId, at) {
        if (selection.count > 1 && selection.contains(jobId)) pickedMenu.openAt(at)
        else jobMenu.openFor(jobId, at)
    }
    readonly property string _pickedText: selection.count === 1 ? "1 download" : selection.count + " downloads"
    function removePicked() {
        page.removeJobs(selection.ids, page._pickedText)
    }
    function applyToPicked(action) {
        queueController.applyToJobs(action, selection.ids)
    }

    ListSelection { id: selection; model: queueController.model }

    Connections {
        target: queueController.model
        function onRowsRemoved() { if (selection.count > 0) selection.keep(page.jobIds()) }
        function onModelReset() { if (selection.count > 0) selection.keep(page.jobIds()) }
    }
    // A vault locked: what still names one of its downloads closes with it.
    Connections {
        target: queueController
        function onVaultsHidden() {
            if (jobMenu.row.inVault === true) { jobMenu.close(); jobMenu.row = ({}) }
            if (entryMenu.row.inVault === true) { entryMenu.close(); entryMenu.row = ({}) }
            if (removeDialog.inVault) removeDialog.close()
        }
    }

    function focusLink() {
        linkField.selectInput()
    }

    // Play one saved video of a playlist, with the playlist's other saved videos for Previous and Next.
    function playFrom(jobId, path) {
        playerController.playFrom(path, queueController.savedFiles(jobId))
    }

    function pasteLink() {
        linkField.pasteClipboard()
    }

    // Paste link: download the copied link (or open its options without Smart Mode). The clipboard's
    // words are never searched from here: without a link it only says so.
    function pasteAndDownload() {
        var text = appController.clipboardText()
        if (!linkField.hasLink(text)) {
            appController.notice("The clipboard has no link.")
            return
        }
        linkField.setLinks(text)
        page.download()
    }

    function setKind(kind) {
        if (page.again) page.onceKind = kind
        else prefsController.saveSettings({"downloads.kind": kind})
    }

    // Every link in the box (a paste of several keeps them all); an empty box takes the clipboard's.
    // Smart Mode downloads at once; without it, Download options open first.
    function download() {
        if (linkField.links.length === 0) page.pasteLink()
        if (linkField.links.length === 0 || linkField.searching) return
        searchController.close()
        if (!page.smart) {
            page.showOptions()
            return
        }
        if (queueController.addLinks(linkField.links.join("\n"), page.kind) > 0)
            linkField.clear()
    }

    // Download options for the links in the box: one link's details, or one set of choices for several.
    function showOptions(onceKind) {
        page.onceKind = onceKind || ""
        if (linkField.text.length === 0) page.pasteLink()
        if (linkField.links.length === 0 || linkField.searching) {
            appController.notice("Paste a link first.")
            return
        }
        searchController.close()
        page.optionsOpen = true
        if (linkField.links.length > 1) analyzeController.showLinks(linkField.links)
        else analyzeController.analyze(linkField.links[0])
    }

    // Search for the words in the link box: videos with Video chosen, songs on YouTube Music with Audio.
    function search() {
        if (!toolsController.ready || !linkField.searching) return
        page.optionsOpen = false
        searchController.search(linkField.text, page.kind === "audio")
    }

    // Download what a search found, as Download does for the link box: at once with Smart Mode, else
    // in Download options (one result's details, or one set of choices for several); the results stay.
    function downloadFound(links) {
        if (links.length === 0) return
        if (page.smart) {
            if (queueController.addLinks(links.join("\n"), page.kind) > 0) {
                searchController.checkAll(false)
                appController.notice(links.length === 1 ? "Added to Downloads." : links.length + " added to Downloads.")
            }
            return
        }
        page.optionsOpen = true
        if (links.length > 1) analyzeController.showLinks(links)
        else analyzeController.analyze(links[0])
    }

    // Switching between Video and Audio searches the same words where that kind is found.
    onKindChanged: if (searchController.shown) searchController.search(searchController.query, page.kind === "audio")

    // Put a link in the link box and open its download options (the Sign-ins page's library shortcuts).
    function openLink(url) {
        linkField.setLinks(url)
        page.showOptions()
    }

    // Download again: the link's options with its file's type picked, to keep or to change.
    function downloadAgain(url, kind) {
        linkField.setLinks(url)
        page.showOptions(kind === "audio" || kind === "photo" ? kind : "video")
    }

    // Links from outside the box with Smart Mode off (the extension, the tray, a second launch, a drop).
    function showLinks(links, kind) {
        if (kind !== page.kind) page.setKind(kind)
        linkField.setLinks(links.join(" "))
        page.showOptions()
    }

    function addDropped(text) {
        if (queueController.receiveLinks(text, page.kind) === 0)
            linkField.setLinks(text)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.spaceXl
        spacing: Theme.spaceLg

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            AppButton {
                kind: "primary"
                text: page.width < 760 ? "" : "Paste link"
                iconName: "paste"
                enabled: toolsController.ready
                toolTipText: toolsController.ready ? "Download the copied link"
                                                   : "Get the download tools first"
                Accessible.name: "Paste link"
                onClicked: page.pasteAndDownload()
            }
            LinkField {
                id: linkField
                Layout.fillWidth: true
                placeholderText: page.kind === "audio" ? "Search YouTube Music, or type a link" : "Search YouTube, or type a link"
                downloadEnabled: toolsController.ready
                downloadNote: "Get the download tools first"
                onAccepted: linkField.searching ? page.search() : page.download()
                onDownloadRequested: page.download()
                onSearchRequested: page.search()
                // Reading starts as soon as a link is pasted, so Download options open quickly.
                onLinkReady: function (url) { if (toolsController.ready) analyzeController.prefetch(url) }
                input.Keys.onEscapePressed: linkField.clear()
            }
            SegmentedChoice {
                accessibleName: "Save as"
                value: page.kind
                options: [
                    {"label": "Auto", "code": "auto", "icon": "auto"},
                    {"label": "Video", "code": "video", "icon": "video"},
                    {"label": "Audio", "code": "audio", "icon": "audio"},
                    {"label": "Pictures", "code": "photo", "icon": "photo"}
                ]
                onActivated: function (code) { page.setKind(code) }
            }
        }

        ToolsCard {
            Layout.fillWidth: true
            visible: !toolsController.ready || toolsController.gettingExtras
            onChooseLocations: page.openPreferences()
        }

        LinkNotice {
            Layout.fillWidth: true
            onSignInRequested: function (siteKey) { page.signInRequested(siteKey) }
            onBrowserRequested: function (url) { page.openBrowser(url) }
        }

        SearchResults {
            Layout.fillWidth: true
            visible: searchController.shown && !page.optionsShown
            maxHeight: page.panelHeight
            onDownloadRequested: function (links) { page.downloadFound(links) }
        }

        OptionsPanel {
            Layout.fillWidth: true
            visible: page.optionsShown
            maxHeight: page.panelHeight
            kind: page.kind
            again: page.again
            onClosed: page.optionsOpen = false
            onQueued: linkField.clear()
            onBrowserRequested: function (url) { page.openBrowser(url) }
        }

        SelectionBar {
            Layout.fillWidth: true
            visible: selection.count > 0
            count: selection.count
            total: queueController.jobCount
            onSelectAllRequested: selection.setAll(page.jobIds())
            onClearRequested: selection.clear()

            AppButton {
                kind: "ghost"
                compact: true
                text: "Pause"
                iconName: "pause"
                enabled: page.picked.canPause === true
                onClicked: page.applyToPicked("pause")
            }
            AppButton {
                kind: "ghost"
                compact: true
                text: "Resume"
                iconName: "play"
                enabled: page.picked.canResume === true
                onClicked: page.applyToPicked("resume")
            }
            AppButton {
                kind: "ghost"
                compact: true
                text: "Try again"
                iconName: "refresh"
                enabled: page.picked.canRetry === true
                onClicked: page.applyToPicked("retry")
            }
            AppButton {
                kind: "danger"
                compact: true
                text: "Remove"
                iconName: "delete"
                onClicked: page.removePicked()
            }
        }

        ListView {
            id: queueView
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: queueController.model
            spacing: Theme.spaceXs
            reuseItems: true
            cacheBuffer: 600
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationEnabled: true
            activeFocusOnTab: true
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: "Downloads"
            // What downloads shows first (see queue_rows.JOB_GROUPS), so rows change places as downloads
            // and their videos start and end; they glide there (at once while motion is off).
            move: Transition {
                NumberAnimation { property: "y"; duration: Theme.motionMedium; easing.type: Theme.easeOut }
            }
            moveDisplaced: Transition {
                NumberAnimation { property: "y"; duration: Theme.motionMedium; easing.type: Theme.easeOut }
            }

            // Ctrl+A picks every download, Ctrl+Space the current one, and Esc lets go of them. On a
            // playlist, Right shows its videos and Left hides them (from one of them, too).
            Keys.onPressed: function (event) {
                var current = queueController.model.get(queueView.currentIndex)
                if (event.matches(StandardKey.SelectAll)) {
                    selection.setAll(page.jobIds())
                    event.accepted = true
                } else if (event.key === Qt.Key_Space && (event.modifiers & Qt.ControlModifier)) {
                    page.toggleRow(queueView.currentIndex)
                    event.accepted = true
                } else if (event.key === Qt.Key_Escape && selection.count > 0) {
                    selection.clear()
                    event.accepted = true
                } else if (event.key === Qt.Key_Right && current.rowType === "job" && current.entryCount > 0) {
                    queueController.setExpanded(current.jobId, true)
                    event.accepted = true
                } else if (event.key === Qt.Key_Left && current.jobId !== undefined
                           && (current.rowType === "entry" || current.expanded)) {
                    var jobId = current.jobId
                    queueController.setExpanded(jobId, false)
                    queueView.currentIndex = queueController.model.rowOf("j" + jobId)
                    event.accepted = true
                }
            }
            Keys.onSpacePressed: {
                var row = queueController.model.get(queueView.currentIndex)
                if (row.rowType === "vault") page.toggleVault(row)
                else if (row.rowType === "entry") {
                    if (row.lastFile) page.playFrom(row.jobId, row.lastFile)
                } else if (row.canPause) queueController.pause(row.jobId)
                else if (row.canRetry) queueController.retry(row.jobId)
                else if (row.canResume) queueController.resume(row.jobId)
            }
            Keys.onDeletePressed: {
                if (selection.count > 0) {
                    page.removePicked()
                    return
                }
                var row = queueController.model.get(queueView.currentIndex)
                if (row.rowType === "job") page.removeJob(row.jobId, row.title)
                else if (row.rowType === "vault") page.removeVault(row)
            }
            function openCurrentVault() {
                var row = queueController.model.get(queueView.currentIndex)
                if (row.rowType === "vault" && !row.expanded) page.openVault(row.vaultId, row.title)
            }
            Keys.onReturnPressed: queueView.openCurrentVault()
            Keys.onEnterPressed: queueView.openCurrentVault()
            // The Menu key and Shift+F10 (a context-menu request on Windows) open the current row's menu.
            ContextMenu.onRequested: function (position) {
                var index = ListMenu.rowFor(queueView, position)
                if (index < 0) return
                queueView.currentIndex = index
                queueView.openMenu()
            }
            // The current row's menu, opened at the row.
            function openMenu() {
                var row = queueController.model.get(queueView.currentIndex)
                if (row.rowType === "job") page.openJobMenu(row.jobId, queueView.currentItem)
                else if (row.rowType === "entry") entryMenu.openFor(row, queueView.currentItem)
                else if (row.rowType === "vault") vaultRowMenu.openFor(row, queueView.currentItem)
            }

            delegate: DelegateChooser {
                role: "rowType"

                DelegateChoice {
                    roleValue: "vault"

                    VaultDownloadsItem {
                        id: vaultRow
                        width: queueView.width - Theme.scrollLane
                        current: ListView.isCurrentItem
                        onOpenRequested: function (vaultId, name) { page.openVault(vaultId, name) }
                        onMenuRequested: vaultRowMenu.openFor(queueController.model.get(vaultRow.index), null)
                    }
                }

                DelegateChoice {
                    roleValue: "job"

                    JobItem {
                        id: jobRow
                        width: queueView.width - Theme.scrollLane
                        current: ListView.isCurrentItem
                        selected: selection.contains(jobRow.jobId)
                        selecting: selection.count > 0
                        onSelectToggled: function (jobId, index) { selection.toggle(jobId, index) }
                        onRowClicked: function (index, modifiers) { selection.click(index, modifiers, page.toggleRow, page.selectRange) }
                        onMenuRequested: function (jobId) { page.openJobMenu(jobId, null) }
                        onExpandToggled: function (jobId, expanded) { queueController.setExpanded(jobId, expanded) }
                        onPlayAllRequested: function (jobId) {
                            var files = queueController.savedFiles(jobId)
                            if (files.length > 0) playerController.playFrom(files[0], files)
                        }
                        onFixRequested: function (jobId, action) {
                            if (action === "signin") page.signInRequested(queueController.siteOf(jobId))
                            else if (action === "open_browser")
                                page.openBrowser(queueController.model.get(jobRow.index).url)
                            else if (action === "choose_folder") {
                                folderDialog.jobId = jobId
                                folderDialog.kind = jobRow.kind
                                folderDialog.currentFolder = appController.pickerFolder(
                                    jobRow.kind === "audio" ? prefsController.audioFolder
                                    : jobRow.kind === "photo" ? prefsController.photoFolder : prefsController.downloadFolder)
                                folderDialog.open()
                            }
                            else {
                                toolsController.updateAll()
                                appController.notice("Updating the download tools...")
                            }
                        }
                    }
                }
                DelegateChoice {
                    roleValue: "entry"

                    EntryItem {
                        id: entryRow
                        width: queueView.width - Theme.scrollLane
                        current: ListView.isCurrentItem
                        onMenuRequested: function (jobId, itemId) {
                            entryMenu.openFor(queueController.model.get(entryRow.index))
                        }
                        onPlayRequested: function (jobId, path) { page.playFrom(jobId, path) }
                        onDownloadAgainRequested: function (url, kind) { page.downloadAgain(url, kind) }
                    }
                }
            }

            EmptyState {
                anchors.centerIn: parent
                visible: queueView.count === 0 && !page.optionsShown && !searchController.shown
                iconName: "download"
                title: "No downloads yet"
                text: "Paste a link, search above, or drop a link here."
            }
        }
    }

    AppMenu {
        id: jobMenu
        property int jobId: -1
        property var row: ({})
        readonly property bool hasLink: (jobMenu.row.url || "").length > 0

        function openFor(jobId, at) {
            jobMenu.jobId = jobId
            jobMenu.row = queueController.model.get(queueController.model.rowOf("j" + jobId))
            // Videos at once is a list's own: its row shows only for a list still to finish.
            for (var i = 0; i < jobMenu.count; ++i) {
                var entry = jobMenu.itemAt(i) as MenuItem
                if (entry && entry.subMenu === atOnceMenu) entry.visible = jobMenu.row.canVideosAtOnce === true
            }
            jobMenu.openAt(at || null)
        }

        AppMenuItem { text: "Open folder"; onTriggered: appController.openPath(jobMenu.row.folder) }
        AppMenuItem { text: "Copy link"; enabled: jobMenu.hasLink; onTriggered: appController.copyText(jobMenu.row.url) }
        AppMenuItem {
            text: "Open link in browser"
            enabled: jobMenu.hasLink
            onTriggered: appController.openUrl(jobMenu.row.url)
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: "Download first"
            visible: jobMenu.row.canFirst === true
            onTriggered: queueController.downloadFirst(jobMenu.jobId)
        }
        // Within the download's group: downloading, needing attention, waiting, or ended.
        AppMenuItem {
            text: "Move up"
            enabled: jobMenu.row.canMoveUp === true
            onTriggered: queueController.move(jobMenu.jobId, -1)
        }
        AppMenuItem {
            text: "Move down"
            enabled: jobMenu.row.canMoveDown === true
            onTriggered: queueController.move(jobMenu.jobId, 1)
        }
        // How many of this list's videos download side by side; it goes with the download when removed.
        AppMenu {
            id: atOnceMenu
            title: (jobMenu.row.kind === "audio" ? "Songs at once: " : "Videos at once: ") + (jobMenu.row.videosAtOnce || 1)
            Repeater {
                model: queueController.videosAtOnceChoices
                delegate: AppMenuItem {
                    required property var modelData
                    text: modelData.label + (modelData.code === (jobMenu.row.videosAtOnce || 1) ? "  ✓" : "")
                    onTriggered: queueController.setVideosAtOnce(jobMenu.jobId, modelData.code)
                }
            }
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Pause"; enabled: jobMenu.row.canPause === true; onTriggered: queueController.pause(jobMenu.jobId) }
        AppMenuItem { text: "Resume"; enabled: jobMenu.row.canResume === true; onTriggered: queueController.resume(jobMenu.jobId) }
        AppMenuItem {
            // On a finished download it fetches only what was skipped (a private video, one that kept failing).
            text: jobMenu.row.jobState === "done"
                ? "Try the skipped " + MediaKind.noun(jobMenu.row.kind, 2) + " again" : "Try again"
            enabled: jobMenu.row.canRetry === true
            onTriggered: queueController.retry(jobMenu.jobId)
        }
        AppMenuItem {
            text: "Download again"
            enabled: jobMenu.row.canRedownload === true
            onTriggered: page.downloadAgain(jobMenu.row.url, jobMenu.row.kind)
        }
        AppMenuItem {
            text: "Cancel and delete unfinished files"
            danger: true
            enabled: jobMenu.row.canPause === true || jobMenu.row.jobState === "paused"
            // Remove without the question: the download leaves the list, its saved files stay.
            onTriggered: queueController.remove(jobMenu.jobId, false)
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: "Extract audio"
            visible: jobMenu.row.kind !== "audio" && jobMenu.row.kind !== "photo"
            enabled: jobMenu.row.jobState === "done" && (jobMenu.row.lastFile || "").length > 0
            onTriggered: extractDialog.forJob(jobMenu.jobId, jobMenu.row.title)
        }
        VaultMenu {
            enabled: jobMenu.row.inVault !== true && jobMenu.row.jobState === "done" && (jobMenu.row.lastFile || "").length > 0
            onChosen: function (vaultId, name) { queueController.moveJobsToVault([jobMenu.jobId], vaultId, name) }
            onSetUpRequested: page.vaultsRequested()
        }
        AppMenuItem { text: "Remove"; onTriggered: page.removeJob(jobMenu.jobId, jobMenu.row.title) }
    }

    // A vault's downloads together: none of it tells what they are.
    AppMenu {
        id: vaultRowMenu
        property var row: ({})
        function openFor(row, at) {
            vaultRowMenu.row = row
            vaultRowMenu.openAt(at)
        }
        AppMenuItem {
            text: vaultRowMenu.row.expanded ? "Lock" : "Unlock..."
            onTriggered: vaultRowMenu.row.expanded ? vaultController.lock(vaultRowMenu.row.vaultId)
                                                  : page.openVault(vaultRowMenu.row.vaultId, vaultRowMenu.row.title)
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: "Pause all"
            enabled: vaultRowMenu.row.canPause === true
            onTriggered: queueController.applyToVault("pause", vaultRowMenu.row.vaultId)
        }
        AppMenuItem {
            text: "Resume all"
            enabled: vaultRowMenu.row.canResume === true
            onTriggered: queueController.applyToVault("resume", vaultRowMenu.row.vaultId)
        }
        AppMenuItem {
            text: "Try again"
            enabled: vaultRowMenu.row.canRetry === true
            onTriggered: queueController.applyToVault("retry", vaultRowMenu.row.vaultId)
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Remove all..."; danger: true; onTriggered: page.removeVault(vaultRowMenu.row) }
    }

    VaultPasswordDialog {
        id: passwordDialog
        maxWidth: page.width - 2 * Theme.spaceXl
        onRecoverRequested: page.vaultsRequested()
    }
    Connections {
        target: vaultController
        enabled: passwordDialog.opened
        function onChanged() {
            var vault = vaultController.vaults.find(known => known.vaultId === passwordDialog.vault.vaultId)
            if (vault && !vault.needsPassword) passwordDialog.close()
        }
    }

    // Several downloads picked: what applies to any of them.
    AppMenu {
        id: pickedMenu
        AppMenuItem { text: "Pause"; visible: page.picked.canPause === true; onTriggered: page.applyToPicked("pause") }
        AppMenuItem { text: "Resume"; visible: page.picked.canResume === true; onTriggered: page.applyToPicked("resume") }
        AppMenuItem { text: "Try again"; visible: page.picked.canRetry === true; onTriggered: page.applyToPicked("retry") }
        AppMenuItem {
            text: "Extract audio"
            enabled: page.picked.hasVideos === true
            onTriggered: extractDialog.forVideos(queueController.savedIds(selection.ids), page._pickedText)
        }
        VaultMenu {
            enabled: page.picked.hasFiles === true
            onChosen: function (vaultId, name) { queueController.moveJobsToVault(selection.ids, vaultId, name) }
            onSetUpRequested: page.vaultsRequested()
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Remove " + page._pickedText; danger: true; onTriggered: page.removePicked() }
    }

    ExtractAudioDialog { id: extractDialog }

    // Asks only when removing loses something: downloads in progress, or files they saved.
    AppDialog {
        id: removeDialog
        property var jobIds: []
        property int count: 0
        property int inProgress: 0
        property int savedFiles: 0
        readonly property bool many: removeDialog.count > 1
        property bool inVault: false
        function show(jobIds, name, removal) {
            removeDialog.jobIds = jobIds
            removeDialog.count = removal.count
            removeDialog.inProgress = removal.inProgress
            removeDialog.savedFiles = removal.savedFiles
            removeDialog.inVault = queueController.model.get(queueController.model.rowOf("j" + jobIds[0])).inVault === true
            removeName.text = name
            deleteFiles.checked = false
            removeDialog.open()
        }
        title: removeDialog.many ? "Remove " + removeDialog.count + " downloads?"
            : removeDialog.inProgress > 0 ? "Remove this unfinished download?" : "Remove this download?"
        standardButtons: Dialog.Ok | Dialog.Cancel
        defaultButton: Dialog.Ok
        width: Math.min(page.width - 2 * Theme.spaceXl, 460)
        Component.onCompleted: removeDialog.standardButton(Dialog.Ok).text = "Remove"
        onAccepted: {
            queueController.applyToJobs(removeDialog.savedFiles > 0 && deleteFiles.checked ? "remove_saved" : "remove",
                                        removeDialog.jobIds)
            selection.clear()
        }

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceSm

            Text {
                id: removeName
                textFormat: Text.PlainText
                Layout.fillWidth: true
                visible: !removeDialog.many  // the title already counts them
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
                wrapMode: Text.WordWrap
                maximumLineCount: 3
                elide: Text.ElideRight
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: {
                    var unfinished = !removeDialog.many
                        ? (removeDialog.inProgress > 0 ? "It leaves the list unfinished, and what it downloaded so far is deleted."
                                                       : "It leaves the list.")
                        : removeDialog.inProgress === 0 ? "They leave the list."
                        : (removeDialog.inProgress === removeDialog.count ? "They leave the list unfinished"
                           : removeDialog.inProgress + " of them leave the list unfinished")
                          + ", and what they downloaded so far is deleted."
                    var saved = removeDialog.savedFiles === 0 ? ""
                        : removeDialog.savedFiles === 1 ? " The file " + (removeDialog.many ? "they" : "it") + " saved stays in the folder and the Library."
                        : " The " + removeDialog.savedFiles + " files " + (removeDialog.many ? "they" : "it")
                          + " saved stay in the folder and the Library."
                    return unfinished + saved
                }
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.text
                wrapMode: Text.WordWrap
            }
            AppCheckBox {
                id: deleteFiles
                visible: removeDialog.savedFiles > 0
                text: removeDialog.savedFiles === 1 ? "Also move the saved file to the " + appController.trashName
                                                    : "Also move the saved files to the " + appController.trashName
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                visible: deleteFiles.visible
                text: removeDialog.savedFiles === 1 ? "You can restore it from the " + appController.trashName + "; its captions and lyrics go with it."
                                                    : "You can restore them from the " + appController.trashName + "; their captions and lyrics go with them."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }
        }
    }

    // A playlist video's menu: play it, find it, or open its page.
    AppMenu {
        id: entryMenu
        property var row: ({})
        readonly property string file: entryMenu.row.lastFile || ""
        readonly property string link: entryMenu.row.url || ""

        function openFor(row, at) {
            entryMenu.row = row
            entryMenu.openAt(at || null)
        }

        AppMenuItem {
            text: "Play"
            enabled: entryMenu.file.length > 0
            onTriggered: page.playFrom(entryMenu.row.jobId, entryMenu.file)
        }
        // The row's own button's actions, for the keyboard (Menu key or Shift+F10).
        AppMenuItem {
            text: "Download first"
            visible: entryMenu.row.canFirstItem === true
            onTriggered: queueController.firstEntry(entryMenu.row.jobId, entryMenu.row.itemId)
        }
        AppMenuItem {
            text: "Pause"
            visible: entryMenu.row.canPauseItem === true
            onTriggered: queueController.pauseEntry(entryMenu.row.jobId, entryMenu.row.itemId)
        }
        AppMenuItem {
            text: "Resume"
            visible: entryMenu.row.canResumeItem === true
            onTriggered: queueController.resumeEntry(entryMenu.row.jobId, entryMenu.row.itemId)
        }
        AppMenuItem {
            text: "Try again"
            visible: entryMenu.row.canRetryItem === true
            onTriggered: queueController.retryEntry(entryMenu.row.jobId, entryMenu.row.itemId)
        }
        AppMenuItem {
            text: "Show in folder"
            enabled: entryMenu.file.length > 0
            onTriggered: appController.revealFile(entryMenu.file)
        }
        AppMenuItem {
            text: "Download again"
            enabled: entryMenu.row.canRedownload === true
            onTriggered: page.downloadAgain(entryMenu.link, entryMenu.row.kind)
        }
        VaultMenu {
            enabled: entryMenu.file.length > 0
            onChosen: function (vaultId, name) { queueController.moveFileToVault(entryMenu.file, vaultId, name) }
            onSetUpRequested: page.vaultsRequested()
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Copy link"; enabled: entryMenu.link.length > 0; onTriggered: appController.copyText(entryMenu.link) }
        AppMenuItem {
            text: "Open link in browser"
            enabled: entryMenu.link.length > 0
            onTriggered: appController.openUrl(entryMenu.link)
        }
    }

    // A download that couldn't save picks another folder: it becomes the folder for its type (as in
    // Preferences), and the download goes on there.
    FolderDialog {
        id: folderDialog
        property int jobId: -1
        // The download's kind: its folder preference is the video, audio, or pictures folder.
        property string kind: "video"
        readonly property string key: folderDialog.kind === "audio" ? "downloads.audio_folder"
                                    : folderDialog.kind === "photo" ? "downloads.photo_folder" : "downloads.folder"
        title: folderDialog.kind === "audio" ? "Choose the audio folder"
             : folderDialog.kind === "photo" ? "Choose the pictures folder" : "Choose the video folder"
        onAccepted: {
            var path = appController.localPath(selectedFolder.toString())
            if (path.length > 0) {
                var change = {}
                change[folderDialog.key] = path
                prefsController.saveSettings(change)
                if (folderDialog.jobId >= 0) queueController.moveToFolder(folderDialog.jobId, path)
                var noun = MediaKind.noun(folderDialog.kind, 2)
                appController.notice(noun.charAt(0).toUpperCase() + noun.slice(1) + " now save in " + path + ".")
            }
        }
    }
}
