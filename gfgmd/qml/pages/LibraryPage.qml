// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQml.Models

import "../components"
import "../components/ListMenu.js" as ListMenu

// Everything downloaded, newest first, as a list or a grid of cards: search, filter by type and site, play or view, show in folder,
// download again, or move files to the Recycle Bin. A playlist's or channel's files make one group
// row that opens into them, in the playlist's order. Its Vaults choice goes to the Vaults tab, and its Trash
// lists the files that were deleted or moved away, to download again or forget.
Item {
    id: page

    property string kindFilter: ""
    property string siteFilter: ""

    readonly property bool inTrash: page.kindFilter === "trash"

    signal downloadAgainRequested(string url, string kind)
    signal allDownloadAgainRequested(var links)
    signal vaultsRequested()

    function applyFilters() {
        selection.clear()  // picked rows the new filters hide would be acted on unseen
        libraryController.setFilters(search.text, page.kindFilter, page.siteFilter)
    }
    // Play in the built-in players; the list as filtered gives them Previous and Next, or, for a file
    // inside a playlist group, the rest of that playlist in order.
    function play(path, groupKey) {
        playerController.playFrom(path, groupKey ? libraryController.groupPaths(groupKey) : libraryController.playlist())
    }
    function playGroup(groupKey) {
        var list = libraryController.groupPaths(groupKey)
        if (list.length > 0) playerController.playFrom(list[0], list)
    }
    // Songs first (the audio bar plays them in a row), unless the list shows only videos.
    function playAll() {
        page.playList(libraryController.playlist())
    }
    function playList(list) {
        var wantAudio = page.kindFilter !== "video"
        var first = list.find(path => playerController.isAudio(path) === wantAudio) || list[0]
        if (first) playerController.playFrom(first, list)
    }

    // One file's download options open, with its kind picked; several download with the choices in Preferences.
    function downloadAgain(ids) {
        var links = libraryController.linksOf(ids)
        var kinds = Object.keys(links)
        if (kinds.length === 1 && links[kinds[0]].length === 1) page.downloadAgainRequested(links[kinds[0]][0], kinds[0])
        else if (kinds.length > 0) page.allDownloadAgainRequested(links)
        selection.clear()
    }

    // ── Picking several files ────────────────────────────────────────────

    function selectRange(index) {
        var from = Math.min(selection.anchor < 0 ? index : selection.anchor, index)
        var to = Math.max(selection.anchor < 0 ? index : selection.anchor, index)
        var ids = []
        for (var i = from; i <= to; ++i) {
            var row = libraryController.model.get(i)
            if (row.rowType === "group") ids = ids.concat(libraryController.groupIds(row.groupKey))
            else ids.push(row.historyId)
        }
        selection.addRange(ids)
    }
    // A group is picked when all its files are; its mark picks or lets go of them together.
    function groupPicked(groupKey) {
        var ids = libraryController.groupIds(groupKey)
        return ids.length > 0 && ids.every(id => selection.contains(id))
    }
    function toggleGroup(groupKey, index) {
        var ids = libraryController.groupIds(groupKey)
        if (page.groupPicked(groupKey)) selection.drop(ids)
        else selection.addRange(ids)
        selection.anchor = index
    }
    function selectAll() {
        selection.setAll(libraryController.allIds())
    }
    // Take files off the library (they stay on disk), asking first when it is more than one.
    function removeFiles(ids) {
        if (page.inTrash) {
            libraryController.removeFromTrash(ids)
            selection.clear()
            return
        }
        if (ids.length > 1) {
            removeDialog.ask(ids)
            return
        }
        libraryController.remove(ids)
        selection.clear()
    }
    function removePicked() {
        page.removeFiles(selection.ids)
    }
    readonly property string _pickedText: selection.count === 1 ? "1 file" : selection.count + " files"
    // A picked row's menu is for all that are picked.
    function openFileMenu(historyId, url, kind, title, at) {
        var several = selection.count > 1 && selection.contains(historyId)
        if (page.inTrash) trashMenu.openFor(several ? selection.ids : [historyId], several ? "" : url, at)
        else if (several) pickedMenu.openAt(at)
        else menu.openFor(historyId, url, kind, title, at)
    }
    function openGroupMenu(groupKey, title, kind, folder, at) {
        var several = page.groupPicked(groupKey) && selection.count > libraryController.groupIds(groupKey).length
        if (page.inTrash) trashMenu.openFor(several ? selection.ids : libraryController.groupIds(groupKey), "", at)
        else if (several) pickedMenu.openAt(at)
        else groupMenu.openFor(groupKey, title, kind, folder, at)
    }

    // ── The list and the grid ────────────────────────────────────────────

    function openRowMenu(index, at) {
        var row = libraryController.model.get(index)
        if (row.rowType === "group") page.openGroupMenu(row.groupKey, row.title, row.kind, row.path, at)
        else if (row.historyId !== undefined) page.openFileMenu(row.historyId, row.url, row.kind, row.title, at)
    }
    // The Menu key and Shift+F10 (a context-menu request on Windows) open the current row's menu, at the row.
    function handleMenuKey(view, position) {
        var index = ListMenu.rowFor(view, position)
        if (index < 0) return
        view.currentIndex = index
        page.openRowMenu(index, view.currentItem)
    }
    // Every file a row stands for: its own, or its group's.
    function idsOf(row) {
        return row.rowType === "group" ? libraryController.groupIds(row.groupKey)
             : row.historyId !== undefined ? [row.historyId] : []
    }
    // Enter plays: a file, or all of a group. In the Trash it downloads them again.
    function playRow(index) {
        var row = libraryController.model.get(index)
        if (page.inTrash) page.downloadAgain(page.idsOf(row))
        else if (row.rowType === "group") page.playGroup(row.groupKey)
        else if (row.path) page.play(row.path, row.groupKey)
    }
    // A double-click plays a file, and shows or hides a group's.
    function activateRow(index) {
        var row = libraryController.model.get(index)
        if (row.rowType === "group") libraryController.setExpanded(row.groupKey, !row.expanded)
        else page.playRow(index)
    }
    function toggleRow(index) {
        var row = libraryController.model.get(index)
        if (row.rowType === "group") page.toggleGroup(row.groupKey, index)
        else if (row.historyId !== undefined) selection.toggle(row.historyId, index)
    }
    function removeRow(index) {
        if (selection.count > 0) {
            page.removePicked()
            return
        }
        var ids = page.idsOf(libraryController.model.get(index))
        if (ids.length > 0) page.removeFiles(ids)
    }
    // Ctrl+A picks every file the filters show, Ctrl+Space the current one, and Esc lets go. Space plays
    // and pauses the song in the audio bar, as in music players. In the list, Right opens a group and
    // Left closes it (from a file in it, too); in the grid they move between cards, and + and - do that.
    function handleKey(view, event) {
        var row = libraryController.model.get(view.currentIndex)
        var opens = event.key === Qt.Key_Plus || (view.isGrid !== true && event.key === Qt.Key_Right)
        var closes = event.key === Qt.Key_Minus || (view.isGrid !== true && event.key === Qt.Key_Left)
        if (event.matches(StandardKey.SelectAll)) page.selectAll()
        else if (event.key === Qt.Key_Space && event.modifiers === Qt.NoModifier && playerController.hasAudio)
            playerController.togglePlayRequested()
        else if (event.key === Qt.Key_Space && (event.modifiers & Qt.ControlModifier)) page.toggleRow(view.currentIndex)
        else if (event.key === Qt.Key_Escape && selection.count > 0) selection.clear()
        else if (opens && row.rowType === "group" && !row.expanded) libraryController.setExpanded(row.groupKey, true)
        else if (closes && row.groupKey && (row.rowType === "file" || row.expanded)) {
            libraryController.setExpanded(row.groupKey, false)
            view.currentIndex = libraryController.model.rowOf("g:" + row.groupKey)
        } else return
        event.accepted = true
    }

    ListSelection { id: selection; model: libraryController.model }

    // A picked file that leaves the library another way (its own menu, a new download replacing
    // its record) leaves the selection too, so the count stays true.
    Connections {
        target: libraryController
        function onChanged() {
            if (selection.count > 0) selection.keep(libraryController.allIds())
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.spaceXl
        spacing: Theme.spaceLg

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm

            StyledTextField {
                id: search
                Layout.fillWidth: true
                placeholderText: "Search the library"
                accessibleName: "Search the library"
                onTextChanged: filterTimer.restart()
            }
            StyledComboBox {
                Layout.preferredWidth: 170
                model: libraryController.siteOptions
                value: page.siteFilter
                accessibleName: "Site"
                onActivated: { page.siteFilter = currentValue; page.applyFilters() }
            }
            AppButton {
                text: page.inTrash ? "Empty trash" : "Play all"
                iconName: page.inTrash ? "delete" : "play"
                enabled: libraryController.total > 0
                onClicked: {
                    if (page.inTrash) emptyDialog.open()
                    else page.playAll()
                }
            }
            AppButton {
                kind: "ghost"
                iconName: "refresh"
                toolTipText: "Refresh"
                onClicked: libraryController.reload()
            }
        }

        Timer { id: filterTimer; interval: 250; onTriggered: page.applyFilters() }

        // The categories (All, Videos, Audio, Pictures, each with its count), or, while files are
        // picked, what to do with them; one strip of steady height, so the list doesn't jump.
        Item {
            Layout.fillWidth: true
            implicitHeight: Math.max(categories.implicitHeight, selectionBar.implicitHeight, views.implicitHeight)

            SegmentedChoice {
                id: categories
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                visible: selection.count === 0
                compact: true
                accessibleName: "Show"
                options: libraryController.categories
                value: page.kindFilter
                onActivated: function (code) {
                    if (code === "vaults") {
                        page.vaultsRequested()
                        return
                    }
                    page.kindFilter = code
                    page.applyFilters()
                }
            }

            SegmentedChoice {
                id: views
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                compact: true
                accessibleName: "View"
                options: [{ label: "", code: "list", icon: "list", name: "List" }, { label: "", code: "grid", icon: "grid", name: "Grid" }]
                value: libraryController.asGrid ? "grid" : "list"
                onActivated: function (code) { libraryController.setAsGrid(code === "grid") }
            }

            SelectionBar {
                id: selectionBar
                anchors.left: parent.left
                anchors.right: views.left
                anchors.rightMargin: Theme.spaceSm
                anchors.verticalCenter: parent.verticalCenter
                visible: selection.count > 0
                count: selection.count
                total: libraryController.total
                onSelectAllRequested: page.selectAll()
                onClearRequested: selection.clear()

                AppButton {
                    visible: page.inTrash
                    kind: "ghost"
                    compact: true
                    text: "Download again"
                    iconName: "download"
                    onClicked: page.downloadAgain(selection.ids)
                }
                AppButton {
                    visible: !page.inTrash
                    kind: "ghost"
                    compact: true
                    text: "Play"
                    iconName: "play"
                    onClicked: page.playList(libraryController.pathsOf(selection.ids))
                }
                AppButton {
                    visible: !page.inTrash
                    kind: "ghost"
                    compact: true
                    text: "Extract audio"
                    iconName: "audio"
                    onClicked: extractDialog.forVideos(selection.ids, page._pickedText)
                }
                AppButton {
                    kind: "ghost"
                    compact: true
                    text: "Remove"
                    iconName: "clear"
                    toolTipText: page.inTrash ? "Remove from the trash" : "The files stay on this PC"
                    onClicked: page.removePicked()
                }
                AppButton {
                    visible: !page.inTrash
                    kind: "danger"
                    compact: true
                    text: appController.onWindows ? "Recycle Bin" : "Trash"
                    iconName: "delete"
                    onClicked: deleteDialog.ask(selection.ids)
                }
            }
        }

        ListView {
            id: view
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: !libraryController.asGrid
            clip: true
            model: libraryController.model
            spacing: Theme.spaceXs
            reuseItems: true
            cacheBuffer: 600
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationEnabled: true
            activeFocusOnTab: true
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: "Library"
            ContextMenu.onRequested: function (position) { page.handleMenuKey(view, position) }
            Keys.onReturnPressed: page.playRow(view.currentIndex)
            Keys.onDeletePressed: page.removeRow(view.currentIndex)
            Keys.onPressed: function (event) { page.handleKey(view, event) }

            delegate: DelegateChooser {
                role: "rowType"

                DelegateChoice {
                    roleValue: "group"

                    LibraryGroupItem {
                        id: groupRow
                        width: view.width - Theme.scrollLane
                        current: ListView.isCurrentItem
                        selected: { selection.ids; return page.groupPicked(groupRow.groupKey) }
                        selecting: selection.count > 0
                        trashed: page.inTrash
                        onDownloadAgainRequested: function (groupKey) { page.downloadAgain(libraryController.groupIds(groupKey)) }
                        onExpandToggled: function (groupKey, expanded) { libraryController.setExpanded(groupKey, expanded) }
                        onPlayAllRequested: function (groupKey) { page.playGroup(groupKey) }
                        onMenuRequested: function (groupKey, title, kind, folder) { page.openGroupMenu(groupKey, title, kind, folder, null) }
                        onSelectToggled: function (groupKey, index) { page.toggleGroup(groupKey, index) }
                        onRowClicked: function (index, modifiers) { selection.click(index, modifiers, page.toggleRow, page.selectRange) }
                    }
                }
                DelegateChoice {
                    roleValue: "file"

                    LibraryFileItem {
                        id: fileRow
                        width: view.width - Theme.scrollLane
                        current: ListView.isCurrentItem
                        selected: selection.contains(fileRow.historyId)
                        selecting: selection.count > 0
                        trashed: page.inTrash
                        onDownloadAgainRequested: function (historyId) { page.downloadAgain([historyId]) }
                        onPlayRequested: function (path, groupKey) { page.play(path, groupKey) }
                        onMenuRequested: function (historyId, url, kind, title) { page.openFileMenu(historyId, url, kind, title, null) }
                        onSelectToggled: function (historyId, index) { selection.toggle(historyId, index) }
                        onRowClicked: function (index, modifiers) { selection.click(index, modifiers, page.toggleRow, page.selectRange) }
                    }
                }
            }
        }

        CardGrid {
            id: grid
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: libraryController.asGrid
            model: libraryController.model
            Accessible.name: "Library"
            ContextMenu.onRequested: function (position) { page.handleMenuKey(grid, position) }
            Keys.onReturnPressed: page.playRow(grid.currentIndex)
            Keys.onDeletePressed: page.removeRow(grid.currentIndex)
            Keys.onPressed: function (event) { page.handleKey(grid, event) }
            delegate: LibraryCard {
                id: card
                required property int historyId
                required property string groupKey
                width: grid.cellWidth
                height: grid.cellHeight
                current: GridView.isCurrentItem
                selected: {
                    selection.ids
                    return card.rowType === "group" ? page.groupPicked(card.groupKey) : selection.contains(card.historyId)
                }
                selecting: selection.count > 0
                trashed: page.inTrash
                onDownloadAgainRequested: function (index) { page.playRow(index) }
                onActivated: function (index) { page.activateRow(index) }
                onPlayRequested: function (index) { page.playRow(index) }
                onMenuRequested: function (index) { page.openRowMenu(index, null) }
                onSelectToggled: function (index) { page.toggleRow(index) }
                onRowClicked: function (index, modifiers) { selection.click(index, modifiers, page.toggleRow, page.selectRange) }
            }
        }
    }

    EmptyState {
        anchors.centerIn: parent
        visible: view.count === 0
        readonly property bool filtered: search.text.length > 0 || page.siteFilter.length > 0
            || (page.kindFilter.length > 0 && !page.inTrash)
        iconName: page.inTrash ? "delete" : "library"
        title: filtered ? "No files match" : page.inTrash ? "Trash is empty" : "No files yet"
        text: filtered ? "Try other words or filters."
            : page.inTrash ? "Deleted downloads appear here." : "Finished downloads appear here."
    }

    AppMenu {
        id: menu
        property int historyId: -1
        property string url: ""
        property string kind: ""
        property string videoTitle: ""
        function openFor(historyId, url, kind, title, at) {
            menu.historyId = historyId
            menu.url = url
            menu.kind = kind
            menu.videoTitle = title
            menu.openAt(at || null)
        }
        AppMenuItem {
            text: menu.kind === "photo" ? "Open in another app" : "Open in another player"
            onTriggered: appController.openPath(libraryController.pathOf(menu.historyId))
        }
        AppMenuItem {
            text: "Extract audio"
            visible: menu.kind === "video"
            onTriggered: extractDialog.forVideos([menu.historyId], menu.videoTitle)
        }
        VaultMenu {
            onChosen: function (vaultId, name) { queueController.moveToVault([menu.historyId], vaultId, name) }
            onSetUpRequested: page.vaultsRequested()
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Copy link"; enabled: menu.url.length > 0; onTriggered: appController.copyText(menu.url) }
        AppMenuItem { text: "Open link in browser"; enabled: menu.url.length > 0; onTriggered: appController.openUrl(menu.url) }
        AppMenuItem { text: "Download again"; enabled: menu.url.length > 0; onTriggered: page.downloadAgainRequested(menu.url, menu.kind) }
        AppMenuSeparator {}
        AppMenuItem { text: "Remove from the library (keep the file)"; onTriggered: libraryController.remove([menu.historyId]) }
        AppMenuItem {
            text: "Move the file to the " + appController.trashName
            danger: true
            onTriggered: deleteDialog.ask([menu.historyId])
        }
    }

    // A playlist's or channel's group: play it, find its folder, extract its videos' sound, or let it go.
    AppMenu {
        id: groupMenu
        property string groupKey: ""
        property string groupTitle: ""
        property string kind: ""
        property string folder: ""
        function openFor(groupKey, title, kind, folder, at) {
            groupMenu.groupKey = groupKey
            groupMenu.groupTitle = title
            groupMenu.kind = kind
            groupMenu.folder = folder
            groupMenu.openAt(at || null)
        }
        AppMenuItem { text: groupMenu.kind === "photo" ? "View all" : "Play all"; onTriggered: page.playGroup(groupMenu.groupKey) }
        AppMenuItem { text: "Open folder"; onTriggered: appController.openPath(groupMenu.folder) }
        AppMenuItem {
            text: "Extract audio"
            visible: groupMenu.kind === "video"
            onTriggered: extractDialog.forVideos(libraryController.groupIds(groupMenu.groupKey), groupMenu.groupTitle)
        }
        VaultMenu {
            onChosen: function (vaultId, name) {
                queueController.moveToVault(libraryController.groupIds(groupMenu.groupKey), vaultId, name)
            }
            onSetUpRequested: page.vaultsRequested()
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: "Remove from the library (keep the files)"
            onTriggered: libraryController.remove(libraryController.groupIds(groupMenu.groupKey))
        }
        AppMenuItem {
            text: "Move the files to the " + appController.trashName
            danger: true
            onTriggered: deleteDialog.ask(libraryController.groupIds(groupMenu.groupKey))
        }
    }

    // Several files picked.
    AppMenu {
        id: pickedMenu
        AppMenuItem { text: "Play"; onTriggered: page.playList(libraryController.pathsOf(selection.ids)) }
        AppMenuItem { text: "Extract audio"; onTriggered: extractDialog.forVideos(selection.ids, page._pickedText) }
        VaultMenu {
            onChosen: function (vaultId, name) { queueController.moveToVault(selection.ids, vaultId, name) }
            onSetUpRequested: page.vaultsRequested()
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Remove from the library (keep the files)"; onTriggered: page.removePicked() }
        AppMenuItem {
            text: "Move " + page._pickedText + " to the " + appController.trashName
            danger: true
            onTriggered: deleteDialog.ask(selection.ids)
        }
    }

    // In the Trash: one file, a group, or all that are picked.
    AppMenu {
        id: trashMenu
        property var ids: []
        property string url: ""
        function openFor(ids, url, at) {
            trashMenu.ids = ids
            trashMenu.url = url
            trashMenu.openAt(at || null)
        }
        AppMenuItem { text: "Download again"; onTriggered: page.downloadAgain(trashMenu.ids) }
        AppMenuItem { text: "Copy link"; visible: trashMenu.url.length > 0; onTriggered: appController.copyText(trashMenu.url) }
        AppMenuItem { text: "Open link in browser"; visible: trashMenu.url.length > 0; onTriggered: appController.openUrl(trashMenu.url) }
        AppMenuSeparator {}
        AppMenuItem { text: "Remove from the trash"; onTriggered: page.removeFiles(trashMenu.ids) }
    }

    ExtractAudioDialog { id: extractDialog }

    AppDialog {
        id: emptyDialog
        title: "Empty the trash?"
        standardButtons: Dialog.Ok | Dialog.Cancel
        defaultButton: Dialog.Ok
        width: 420
        // With a search or a site picked, what the list shows is what goes.
        onAccepted: page.removeFiles(libraryController.allIds())
        Component.onCompleted: emptyDialog.standardButton(Dialog.Ok).text = "Empty trash"
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: (libraryController.total === 1 ? "1 deleted file leaves" : libraryController.total + " deleted files leave")
                + " this list. " + (appController.onWindows ? "The Recycle Bin" : "The system's trash") + " isn't touched."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }

    AppDialog {
        id: removeDialog
        property var ids: []
        function ask(ids) {
            removeDialog.ids = ids
            removeDialog.open()
        }
        title: "Remove " + removeDialog.ids.length + " files from the library?"
        standardButtons: Dialog.Ok | Dialog.Cancel
        defaultButton: Dialog.Ok
        width: 420
        onAccepted: {
            libraryController.remove(removeDialog.ids)
            selection.clear()
        }
        Component.onCompleted: removeDialog.standardButton(Dialog.Ok).text = "Remove"
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "The files stay on this PC."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }

    AppDialog {
        id: deleteDialog
        property var ids: []
        function ask(ids) {
            deleteDialog.ids = ids
            deleteDialog.open()
        }
        title: deleteDialog.ids.length > 1 ? "Move " + deleteDialog.ids.length + " files to the " + appController.trashName + "?"
                                           : "Move to the " + appController.trashName + "?"
        standardButtons: Dialog.Yes | Dialog.Cancel
        defaultButton: Dialog.Cancel
        width: 420
        onAccepted: {
            libraryController.deleteFiles(deleteDialog.ids)
            selection.clear()
        }
        Component.onCompleted: deleteDialog.standardButton(Dialog.Yes).text = "Move to " + appController.trashName
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: deleteDialog.ids.length > 1
                ? "The files, with their captions and lyrics, go to the " + appController.trashName + ", where you can restore them, and leave the library."
                : "The file, with its captions and lyrics, goes to the " + appController.trashName + ", where you can restore it, and leaves the library."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }
}
