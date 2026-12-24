// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../components"

// The Vault tab: gfgLock's vaults that take files while locked (virtual encrypted partitions), and
// the one new downloads go into. gfgLock's sealed vaults take nothing without their password, so
// they aren't listed; Create vault opens gfgLock's dialog for one downloads can go into.
// Vaults belong to gfgLock; without it, one Download gets it. A password typed here goes straight
// to gfgLock's command line and isn't kept; gfgLock's window stays out of sight.
Item {
    id: page

    Component.onCompleted: vaultController.refresh()
    onVisibleChanged: if (visible) vaultController.refresh()

    // Back from gfgLock (a vault made or sealed there): read the vaults again.
    Connections {
        target: Application
        function onStateChanged() {
            if (page.visible && Application.state === Qt.ApplicationActive) vaultController.refresh()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.spaceXl
        spacing: Theme.spaceLg

        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: "New downloads can go straight into a gfgLock vault, encrypted as they finish."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.textMuted
            wrapMode: Text.WordWrap
        }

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
            visible: vaultController.state === "missing" || vaultController.state === "old"
                || vaultController.state === "downloading"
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

        // ── With gfgLock ────────────────────────────────────────────────
        RowLayout {
            Layout.fillWidth: true
            visible: vaultController.state === "ready"
            spacing: Theme.spaceSm
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: vaultController.chosenName ? "Saving into " + vaultController.chosenName : "Saving into your download folders"
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
                wrapMode: Text.WordWrap
            }
            AppButton {
                visible: list.count > 0
                text: "Create vault"
                iconName: "add"
                toolTipText: "Opens gfgLock"
                onClicked: vaultController.createVault()
            }
            AppButton {
                text: "Open gfgLock"
                iconName: "openExternal"
                onClicked: vaultController.openGfgLock()
            }
            AppButton {
                kind: "ghost"
                compact: true
                iconName: "sync"
                enabled: !vaultController.busy
                toolTipText: "Refresh"
                onClicked: vaultController.refresh()
            }
        }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: vaultController.state === "ready" && count > 0
            clip: true
            spacing: Theme.spaceXs
            model: vaultController.vaults
            ScrollBar.vertical: AppScrollBar {}
            delegate: Item {
                id: row
                required property var modelData
                readonly property bool working: vaultController.busyVault === row.modelData.vaultId
                width: ListView.view.width - Theme.scrollLane
                height: Theme.controlHeight + Theme.spaceXl
                Accessible.role: Accessible.ListItem
                Accessible.name: row.modelData.name + (row.modelData.open ? ", open" : ", locked")
                    + (row.modelData.chosen ? ", new downloads are saved here" : "")

                // Each vault is a card; the one receiving downloads has an accent edge.
                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusLarge
                    color: rowHover.hovered ? Theme.surfaceHover : Theme.surface
                    border.width: 1
                    border.color: row.modelData.chosen ? Theme.accent : Theme.border
                    Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
                }
                HoverHandler { id: rowHover }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.spaceLg
                    anchors.rightMargin: Theme.spaceMd
                    spacing: Theme.spaceMd
                    Icon {
                        name: "shield"
                        selectable: true
                        selected: row.modelData.open
                        size: Theme.iconLg
                        color: row.modelData.open ? Theme.accent : Theme.textMuted
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: row.modelData.name
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontBody
                            font.weight: Font.DemiBold
                            color: Theme.text
                            elide: Text.ElideRight
                        }
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: !row.modelData.found ? "Its folder isn't there"
                                : row.working ? "Working on it..."
                                : (row.modelData.open ? "Open in gfgLock" : "Locked")
                                  + (row.modelData.chosen ? " · New downloads are saved here" : "")
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: row.modelData.found ? Theme.textMuted : Theme.warning
                            elide: Text.ElideRight
                        }
                    }
                    Spinner { running: row.working }
                    AppButton {
                        visible: row.modelData.found && !row.modelData.open
                        enabled: !row.working
                        text: "Unlock"
                        iconName: "unlock"
                        onClicked: passwordDialog.ask(row.modelData, "unlock")
                    }
                    AppButton {
                        visible: row.modelData.open
                        enabled: !row.working
                        text: "Lock"
                        iconName: "lock"
                        onClicked: vaultController.lock(row.modelData.vaultId)
                    }
                    AppButton {
                        visible: row.modelData.found && !row.modelData.chosen
                        enabled: !row.working
                        text: "Use for downloads"
                        iconName: "download"
                        onClicked: passwordDialog.ask(row.modelData, "use")
                    }
                    AppButton {
                        visible: row.modelData.chosen
                        text: "Stop using for downloads"
                        onClicked: vaultController.stopUsingForDownloads()
                    }
                }
            }
        }

        // An EmptyState can't fill the page itself (a ColumnLayout takes its content's size), so an Item
        // holds it centred.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: vaultController.state === "ready" && list.count === 0
            EmptyState {
                anchors.centerIn: parent
                width: Math.min(parent.width, 520)
                iconName: "shield"
                title: "No vaults yet"
                text: "Create one in gfgLock to keep downloads encrypted."
                AppButton {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: Theme.spaceSm
                    kind: "primary"
                    text: "Create vault"
                    iconName: "add"
                    onClicked: vaultController.createVault()
                }
            }
        }

        // gfgLock's sealed vaults take nothing while locked, so they aren't listed; this says how to
        // open one up for downloads in gfgLock.
        Disclosure {
            Layout.fillWidth: true
            visible: vaultController.state === "ready" && vaultController.sealedCount > 0
            title: "Use a sealed vault from gfgLock"
            summary: vaultController.sealedCount + (vaultController.sealedCount === 1 ? " sealed vault isn't listed"
                                                                                       : " sealed vaults aren't listed")
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: "Unlock the vault in gfgLock, then choose Allow adding files while locked in its ⋯ menu."
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    lineHeight: 1.3
                }
                AppButton {
                    text: "Open gfgLock"
                    iconName: "openExternal"
                    onClicked: vaultController.openGfgLock()
                }
            }
        }

        Item {
            Layout.fillHeight: true
            visible: vaultController.state !== "ready"
        }
    }

    // One password dialog for Unlock and Use for downloads; the password goes to gfgLock and isn't kept.
    AppDialog {
        id: passwordDialog
        property var vault: ({})
        property string purpose: "unlock"  // or "use"
        property string error: ""
        readonly property bool working: vaultController.busyVault === (passwordDialog.vault.vaultId || "")

        function ask(vault, purpose) {
            passwordDialog.vault = vault
            passwordDialog.purpose = purpose
            passwordDialog.error = ""
            passwordField.text = ""
            passwordDialog.open()
            passwordField.selectInput()
        }
        function submit() {
            if (passwordField.text.length === 0 || passwordDialog.working) return
            passwordDialog.error = ""
            if (passwordDialog.purpose === "use") vaultController.useForDownloads(passwordDialog.vault.vaultId, passwordField.text)
            else vaultController.unlock(passwordDialog.vault.vaultId, passwordField.text)
        }

        title: (passwordDialog.purpose === "use" ? "Use " : "Unlock ") + (passwordDialog.vault.name || "")
            + (passwordDialog.purpose === "use" ? " for downloads" : "")
        width: Math.min(page.width - 2 * Theme.spaceXl, 460)
        onClosed: passwordField.text = ""
        footer: DialogFooter {
            Spinner { running: passwordDialog.working }
            Item { Layout.fillWidth: true }
            AppButton { text: "Cancel"; onClicked: passwordDialog.close() }
            AppButton {
                kind: "primary"
                text: passwordDialog.working ? (passwordDialog.purpose === "use" ? "Checking..." : "Unlocking...")
                                             : (passwordDialog.purpose === "use" ? "Use for downloads" : "Unlock")
                enabled: !passwordDialog.working && passwordField.text.length > 0
                onClicked: passwordDialog.submit()
            }
        }

        Connections {
            target: vaultController
            function onDone(vaultId) { if (vaultId === passwordDialog.vault.vaultId) passwordDialog.close() }
            function onFailed(vaultId, message) { if (vaultId === passwordDialog.vault.vaultId) passwordDialog.error = message }
        }

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: passwordDialog.purpose === "use"
                    ? "Type the vault's password once, so downloads only go into a vault you can open. It isn't kept."
                    : "gfgLock opens the vault as a drive and locks it again on its own. The password isn't kept."
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }
            StyledTextField {
                id: passwordField
                Layout.fillWidth: true
                label: "Password"
                errorText: passwordDialog.error
                enabled: !passwordDialog.working
                input.echoMode: TextInput.Password
                onAccepted: passwordDialog.submit()
            }
        }
    }
}
