// qmllint disable unqualified
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

import "../components"

// The Vaults tab: gfgLock's vaults (virtual encrypted partitions), made, unlocked, and browsed here
// without gfgLock's window; vaultController runs its command line. A click on a vault shows its files,
// asking for its password first. A vault made here takes files while locked, as downloads need. Without
// gfgLock, one Download gets it.
Item {
    id: page

    // The vault a dialog acts on.
    property var _vault: ({})
    readonly property bool _browsing: vaultFiles.vaultId.length > 0
    readonly property bool _ready: vaultController.state === "ready"
    readonly property int _count: vaultController.vaults.length
    readonly property int _openCount: vaultController.vaults.filter(vault => vault.open).length
    readonly property bool _grid: vaultFiles.vaultsAsGrid
    readonly property real _dialogWidth: page.width - 2 * Theme.spaceXl

    Component.onCompleted: vaultController.refresh()
    onVisibleChanged: if (visible) vaultController.refresh()

    function createVault() { createDialog.openFresh() }

    // "2 vaults · 1 open": the toolbar's line.
    function _summary() {
        var text = page._count + (page._count === 1 ? " vault" : " vaults")
        return text + (page._openCount > 0 ? " · " + page._openCount + " open" : " · all locked")
    }
    function _find(id) { return vaultController.vaults.find(vault => vault.vaultId === id) || null }
    function _activate(view) { if (view.currentItem) view.currentItem.activate() }
    function _openMenu(view) { if (view.currentItem) view.currentItem.openMenu(false) }

    // Something may have changed in gfgLock's own window meanwhile.
    Connections {
        target: Application
        function onStateChanged() {
            if (page.visible && Application.state === Qt.ApplicationActive) vaultController.refresh()
        }
    }
    Connections {
        target: vaultFiles
        function onPasswordNeeded(vaultId, name) { passwordDialog.ask(page._find(vaultId) || { vaultId: vaultId, name: name }, "unlock") }
        function onOpened(vaultId) { if (vaultId === passwordDialog.vault.vaultId) passwordDialog.close() }
    }
    Connections {
        target: vaultController
        function onKeyShown(vaultId, name, key) {
            createDialog.close()
            recoveryDialog.showKey(vaultId, name, key)
        }
        function onCreateFailed(message) { createDialog.error = message }
        function onChanged() { if (settingsDialog.opened) settingsDialog.showVault() }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.spaceXl
        spacing: Theme.spaceMd

        // ── Looking for gfgLock (its command line can take a few seconds to answer) ──
        RowLayout {
            visible: vaultController.state === "checking"
            spacing: Theme.spaceSm
            Spinner { running: vaultController.state === "checking" }
            Text {
                textFormat: Text.PlainText
                text: "Looking for gfgLock..."
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.textMuted
            }
        }

        // ── Without gfgLock (or with one older than vaults) ─────────────
        Card {
            Layout.fillWidth: true
            visible: ["missing", "old", "downloading"].indexOf(vaultController.state) >= 0
            title: vaultController.state === "old" ? "Update gfgLock" : "Get gfgLock"
            iconName: "shield"
            description: vaultController.state === "old"
                ? "Vaults need gfgLock " + vaultController.minVersion + " or later; this PC has " + vaultController.version + "."
                : "Vaults come from gfgLock, a free encryption app by the same developer."

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm
                ProgressBar {
                    Layout.fillWidth: true
                    visible: vaultController.state === "downloading"
                    value: vaultController.progress
                    indeterminate: vaultController.progress <= 0
                }
                RowLayout {
                    spacing: Theme.spaceSm
                    AppButton {
                        kind: "primary"
                        visible: vaultController.state !== "downloading"
                        text: vaultController.state === "old" ? "Update gfgLock" : "Download"
                        iconName: "download"
                        onClicked: vaultController.download()
                    }
                    AppButton {
                        visible: vaultController.state === "downloading"
                        text: "Cancel"
                        onClicked: vaultController.cancelDownload()
                    }
                    Text {
                        textFormat: Text.PlainText
                        visible: vaultController.state === "downloading"
                        text: vaultController.progress > 0 ? "Downloading " + Math.round(vaultController.progress * 100) + "%"
                                                           : "Getting gfgLock ready..."
                        font.family: Theme.fontFamilySmall
                        font.pixelSize: Theme.fontCaption
                        color: Theme.textMuted
                    }
                }
            }
        }
        Item {
            Layout.fillHeight: true
            visible: !page._ready
        }

        // ── Toolbar: how many vaults, and the two ways to get one ────────
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm
            visible: page._ready && !page._browsing && page._count > 0

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: page._summary()
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.textMuted
                elide: Text.ElideRight
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            AppButton {
                visible: page._openCount > 1
                text: "Lock all"
                iconName: "lock"
                onClicked: vaultController.lockAll()
            }
            AppButton {
                text: "Add existing vault"
                iconName: "folder"
                onClicked: existingPicker.open()
            }
            AppButton {
                kind: "primary"
                text: "Create vault"
                iconName: "add"
                onClicked: page.createVault()
            }
            SegmentedChoice {
                compact: true
                accessibleName: "View"
                options: [{ label: "", code: "list", icon: "list", name: "List" }, { label: "", code: "grid", icon: "grid", name: "Grid" }]
                value: page._grid ? "grid" : "list"
                onActivated: function (code) { vaultFiles.remember("list_grid", code === "grid") }
            }
        }

        // WinFsp or FUSE missing: say what it is for, with the install button (a Windows 11 InfoBar).
        Rectangle {
            Layout.fillWidth: true
            visible: page._ready && !page._browsing && !vaultController.driverInstalled
            implicitHeight: driverRow.implicitHeight + 2 * Theme.spaceMd
            radius: Theme.radiusLarge
            color: Theme.warningSoft
            border.width: 1
            border.color: Qt.alpha(Theme.warning, 0.25)
            RowLayout {
                id: driverRow
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                spacing: Theme.spaceMd
                SeverityIcon { name: "warning"; tone: "warning" }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: appController.onWindows ? "Vaults open here through WinFsp, a free driver."
                        : "Vaults open here through the fuse3 package."
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                    wrapMode: Text.WordWrap
                }
                AppButton {
                    visible: appController.onWindows
                    kind: "primary"
                    text: vaultController.driverBusy ? "Installing..." : "Install WinFsp"
                    iconName: "download"
                    enabled: !vaultController.driverBusy
                    onClicked: vaultController.installDriver()
                }
            }
        }

        // ── The vaults, as a list or a grid: Enter opens the current one, the Menu key its actions ──
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: page._ready && !page._browsing && !page._grid && page._count > 0
            clip: true
            spacing: Theme.spaceSm
            keyNavigationEnabled: true
            activeFocusOnTab: true
            model: list.visible ? vaultController.model : null
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: "Vaults"
            Keys.onReturnPressed: page._activate(list)
            Keys.onEnterPressed: page._activate(list)
            ContextMenu.onRequested: page._openMenu(list)
            delegate: vaultCard
        }
        CardGrid {
            id: grid
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: page._ready && !page._browsing && page._grid && page._count > 0
            cardWidth: 320
            cellHeight: measure.implicitHeight
            reuseItems: false
            model: grid.visible ? vaultController.model : null
            Accessible.name: "Vaults"
            Keys.onReturnPressed: page._activate(grid)
            Keys.onEnterPressed: page._activate(grid)
            ContextMenu.onRequested: page._openMenu(grid)
            delegate: vaultCard
        }
        Component {
            id: vaultCard
            VaultItem {
                id: item
                required property var entry
                required property int index
                readonly property var view: item.ListView.view || item.GridView.view
                vault: item.entry
                card: item.GridView.view !== null
                focused: !!item.view && item.view.activeFocus && item.view.currentIndex === item.index
                width: item.GridView.view ? item.GridView.view.cellWidth
                    : item.ListView.view ? item.ListView.view.width - Theme.scrollLane : 0
                height: item.implicitHeight
                onPressed: if (item.view) item.view.currentIndex = item.index
                onAddFilesRequested: { page._vault = vault; addFilesPicker.open() }
                onAddFolderRequested: { page._vault = vault; addFolderPicker.open() }
                onUnlockRequested: vaultFiles.open(vault.vaultId)
                onRecoverRequested: newPasswordDialog.ask(vault, true)
                onBrowseRequested: vaultFiles.open(vault.vaultId)
                onSettingsRequested: settingsDialog.openFor(vault)
                onChangePasswordRequested: newPasswordDialog.ask(vault, false)
                onRemoveRequested: { page._vault = vault; removeDialog.open() }
                onDeleteRequested: { page._vault = vault; deleteVaultDialog.open() }
            }
        }

        // No vaults yet. An empty state is a layout, which can't grow past its content, so an Item takes the space.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: page._ready && !page._browsing && page._count === 0

            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(parent.width, 520)
                spacing: Theme.spaceLg

                EmptyState {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.fillWidth: true
                    iconName: "shield"
                    title: "No vaults yet"
                    text: "Encrypted storage that opens with your password."
                }
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: Theme.spaceSm
                    AppButton {
                        kind: "primary"
                        text: "Create vault"
                        iconName: "add"
                        onClicked: page.createVault()
                    }
                    AppButton {
                        text: "Add existing vault"
                        iconName: "folder"
                        onClicked: existingPicker.open()
                    }
                }
            }
        }

        // ── An open vault's files ───────────────────────────────────────
        VaultFiles {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: page._ready && page._browsing
        }
    }

    // A grid card's height: every one is as tall.
    VaultItem {
        id: measure
        visible: false
        card: true
        width: 320
        vault: ({ vaultId: "", name: "X", state: "locked", letter: "", detail: "X", locksIn: "",
                  extendText: "", sealed: true, chosen: false, canDelete: false })
    }

    // ── Pickers ─────────────────────────────────────────────────────────
    FileDialog {
        id: addFilesPicker
        currentFolder: appController.documentsFolder
        title: "Add files to " + (page._vault.name || "")
        fileMode: FileDialog.OpenFiles
        onAccepted: vaultFiles.addTo(page._vault.vaultId, selectedFiles)
    }
    FolderDialog {
        id: addFolderPicker
        currentFolder: appController.documentsFolder
        title: "Add a folder to " + (page._vault.name || "")
        onAccepted: vaultFiles.addTo(page._vault.vaultId, [selectedFolder])
    }
    FolderDialog {
        id: existingPicker
        currentFolder: appController.documentsFolder
        title: "Choose a vault folder"
        onAccepted: vaultController.addExisting(selectedFolder.toString())
    }
    FolderDialog {
        id: locationPicker
        currentFolder: appController.documentsFolder
        title: "Choose where to keep the vault's encrypted folder"
        onAccepted: createDialog.folder = vaultController.folderInside(selectedFolder.toString())
    }

    // ── Create ──────────────────────────────────────────────────────────
    AppDialog {
        id: createDialog
        property string folder: ""
        property string error: ""
        property bool confirmFinished: false
        readonly property bool busy: vaultController.creating
        // Without a typed name, the vault takes the one the empty box shows.
        readonly property string vaultName: nameField.text.trim() || nameField.placeholderText
        readonly property string blocker:
            vaultController.passwordBlocker(createPassword.text, createConfirm.text, createDialog.confirmFinished)

        function openFresh() {
            createDialog._forget()
            nameField.text = ""
            createDialog.folder = ""
            createDialog.error = ""
            saveHere.checked = !vaultController.chosenName
            createDialog.open()
            nameField.selectInput()
        }
        function submit() {
            if (createDialog.busy || createDialog.blocker.length > 0) return
            createDialog.error = ""
            vaultController.createVault(createDialog.vaultName, createDialog.folder, createPassword.text, saveHere.checked)
        }
        function _forget() {
            createPassword.text = ""
            createConfirm.text = ""
            createDialog.confirmFinished = false
        }

        title: "Create a vault"
        width: Math.min(page._dialogWidth, 520)
        closePolicy: createDialog.busy ? Popup.NoAutoClose : Popup.CloseOnEscape
        onClosed: createDialog._forget()
        footer: DialogFooter {
            Spinner { running: createDialog.busy }
            Item { Layout.fillWidth: true }
            AppButton {
                text: "Cancel"
                enabled: !createDialog.busy
                onClicked: createDialog.close()
            }
            AppButton {
                kind: "primary"
                text: createDialog.busy ? "Creating..." : "Create"
                iconName: "shield"
                enabled: !createDialog.busy && createDialog.blocker.length === 0
                onClicked: createDialog.submit()
            }
        }

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd
            enabled: !createDialog.busy

            StyledTextField {
                id: nameField
                Layout.fillWidth: true
                label: "Name"
                placeholderText: "Downloads"
            }
            PasswordField {
                id: createPassword
                Layout.fillWidth: true
                label: "Password"
                showStrength: true
            }
            PasswordField {
                id: createConfirm
                Layout.fillWidth: true
                label: "Confirm the password"
                errorText: vaultController.passwordMismatch(createPassword.text, createConfirm.text, createDialog.confirmFinished)
                    ? "The passwords don't match" : ""
                onEditingFinished: createDialog.confirmFinished = true
                onAccepted: createDialog.submit()
            }
            FormRow {
                Layout.fillWidth: true
                label: "Encrypted folder"
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm
                    Text {
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        text: createDialog.folder || "gfgLock's own folder"
                        font.family: Theme.fontFamilySmall
                        font.pixelSize: Theme.fontCaption
                        color: Theme.textMuted
                        elide: Text.ElideMiddle
                    }
                    AppButton {
                        compact: true
                        text: "Change..."
                        onClicked: locationPicker.open()
                    }
                }
            }
            FormRow {
                Layout.fillWidth: true
                label: "Save new downloads here"
                AppSwitch { id: saveHere; accessibleName: "Save new downloads here" }
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: createDialog.error || "Next you save its recovery key, the only way in without the password."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: createDialog.error ? Theme.danger : Theme.textMuted
                wrapMode: Text.WordWrap
            }
        }
    }

    RecoveryKeyDialog { id: recoveryDialog }
    VaultPasswordDialog {
        id: passwordDialog
        maxWidth: page._dialogWidth
        onRejected: vaultFiles.forgetWanted()
        onRecoverRequested: function (vault) { newPasswordDialog.ask(vault, true) }
    }
    VaultRecoverDialog { id: newPasswordDialog; maxWidth: page._dialogWidth }

    // ── A vault's own settings ─────────────────────────────────────────
    AppDialog {
        id: settingsDialog
        property var vault: ({})
        // As gfgLock has them now, unless something is being changed.
        function showVault() {
            var vault = page._find(settingsDialog.vault.vaultId)
            if (!vault) {
                settingsDialog.close()
                return
            }
            settingsDialog.vault = vault
            if (vault.state === "busy") return
            saveSwitch.checked = vault.chosen
            driveSwitch.checked = vault.showDrive
            lockCombo.value = vault.ownMinutes
            closeFilesSwitch.checked = vault.closeFiles
            lockedFilesSwitch.checked = !vault.sealed
        }
        function openFor(vault) {
            settingsDialog.vault = vault
            settingsDialog.showVault()
            settingsDialog.open()
        }
        title: (settingsDialog.vault.name || "") + " settings"
        width: Math.min(page._dialogWidth, 520)
        standardButtons: Dialog.Close
        defaultButton: Dialog.Close

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd
            enabled: settingsDialog.vault.state !== "busy"
            FormRow {
                Layout.fillWidth: true
                label: "Save new downloads here"
                hint: settingsDialog.vault.sealed ? "Needs a vault that accepts files while locked." : ""
                AppSwitch {
                    id: saveSwitch
                    accessibleName: "Save new downloads here"
                    enabled: !settingsDialog.vault.sealed && !settingsDialog.vault.problem
                    onToggled: {
                        if (!checked) {
                            vaultController.stopUsingForDownloads()
                            return
                        }
                        settingsDialog.close()
                        passwordDialog.ask(settingsDialog.vault, "use")
                    }
                }
            }
            FormRow {
                Layout.fillWidth: true
                label: "Show as a drive"
                hint: vaultController.driverInstalled ? "Applies at the next unlock."
                    : "Applies at the next unlock. Needs " + vaultController.driverName + "."
                AppSwitch {
                    id: driveSwitch
                    accessibleName: "Show as a drive"
                    onToggled: vaultController.setShowDrive(settingsDialog.vault.vaultId, checked)
                }
            }
            FormRow {
                Layout.fillWidth: true
                label: "Auto-lock"
                StyledComboBox {
                    id: lockCombo
                    Layout.fillWidth: true
                    accessibleName: "Auto-lock"
                    model: [{ label: "gfgLock's default", code: -1 }].concat(vaultController.autoLockOptions)
                    onActivated: vaultController.setAutoLock(settingsDialog.vault.vaultId, currentValue)
                }
            }
            FormRow {
                Layout.fillWidth: true
                label: "Close open files when locking"
                hint: "Unsaved changes in them are lost."
                AppSwitch {
                    id: closeFilesSwitch
                    accessibleName: "Close open files when locking"
                    onToggled: vaultController.setCloseFiles(settingsDialog.vault.vaultId, checked)
                }
            }
            // Its kind is part of the encrypted vault, so only an unlocked one can change it, and only
            // gfgLock's own window seals one: downloads need it this way.
            FormRow {
                Layout.fillWidth: true
                label: "Accept files while locked"
                hint: !settingsDialog.vault.sealed ? "Only gfgLock can seal this vault."
                    : settingsDialog.vault.open ? "Downloads can then go into it." : "Unlock the vault to change this."
                AppSwitch {
                    id: lockedFilesSwitch
                    accessibleName: "Accept files while locked"
                    enabled: !!settingsDialog.vault.sealed && !!settingsDialog.vault.open
                    onToggled: vaultController.acceptFiles(settingsDialog.vault.vaultId)
                }
            }
        }
    }

    // ── Confirmations ──────────────────────────────────────────────────
    AppDialog {
        id: deleteVaultDialog
        title: "Delete " + (page._vault.name || "") + "?"
        width: Math.min(page._dialogWidth, 460)
        standardButtons: Dialog.Yes | Dialog.Cancel
        defaultButton: Dialog.Cancel
        onAccepted: vaultController.deleteVault(page._vault.vaultId)
        Component.onCompleted: deleteVaultDialog.standardButton(Dialog.Yes).text = "Delete"
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Its encrypted folder goes to the " + appController.trashName + ". Export anything you want to keep first."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }
    AppDialog {
        id: removeDialog
        title: "Remove " + (page._vault.name || "") + " from the list?"
        width: Math.min(page._dialogWidth, 440)
        standardButtons: Dialog.Yes | Dialog.Cancel
        defaultButton: Dialog.Cancel
        onAccepted: vaultController.removeFromList(page._vault.vaultId)
        Component.onCompleted: removeDialog.standardButton(Dialog.Yes).text = "Remove"
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Its encrypted folder stays. Add existing vault brings it back."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }
}
