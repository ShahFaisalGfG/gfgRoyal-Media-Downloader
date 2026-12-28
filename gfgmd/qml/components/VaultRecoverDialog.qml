// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A new password for a vault, from its current password, or, with `recovery`, from its recovery key when
// the password is forgotten (gfgLock then replaces the key, and the new one shows).
AppDialog {
    id: dialog
    property real maxWidth: 480
    property var vault: ({})
    property bool recovery: false
    property string error: ""
    property bool confirmFinished: false
    readonly property bool working: vaultController.busyVaults.indexOf(dialog.vault.vaultId || "") >= 0
    readonly property string _proof: dialog.recovery ? keyField.text : currentField.text
    readonly property string blocker: dialog._proof.trim().length === 0
        ? (dialog.recovery ? "Type the recovery key." : "Type the current password.")
        : vaultController.passwordBlocker(newField.text, confirmField.text, dialog.confirmFinished)

    function ask(vault, recovery) {
        dialog.vault = vault
        dialog.recovery = recovery
        dialog.error = ""
        dialog._forget()
        dialog.open()
        if (recovery) keyField.selectInput()
        else currentField.selectInput()
    }
    function submit() {
        if (dialog.working || dialog.blocker.length > 0) return
        dialog.error = ""
        if (dialog.recovery) vaultController.recover(dialog.vault.vaultId, keyField.text.trim(), newField.text)
        else vaultController.changePassword(dialog.vault.vaultId, currentField.text, newField.text)
    }
    function _forget() {
        keyField.text = ""
        currentField.text = ""
        newField.text = ""
        confirmField.text = ""
        dialog.confirmFinished = false
    }

    title: (dialog.recovery ? "Recover access to " : "Change the password of ") + (dialog.vault.name || "")
    width: Math.min(dialog.maxWidth, 480)
    closePolicy: dialog.working ? Popup.NoAutoClose : Popup.CloseOnEscape
    onClosed: dialog._forget()
    footer: DialogFooter {
        Spinner { running: dialog.working }
        Item { Layout.fillWidth: true }
        AppButton { text: "Cancel"; enabled: !dialog.working; onClicked: dialog.close() }
        AppButton {
            kind: "primary"
            text: dialog.recovery ? "Set password" : "Change password"
            enabled: !dialog.working && dialog.blocker.length === 0
            onClicked: dialog.submit()
        }
    }

    Connections {
        target: vaultController
        function onDone(vaultId) { if (vaultId === dialog.vault.vaultId) dialog.close() }
        function onFailed(vaultId, message) { if (vaultId === dialog.vault.vaultId) dialog.error = message }
    }

    ColumnLayout {
        width: parent.width
        spacing: Theme.spaceMd
        StyledTextField {
            id: keyField
            Layout.fillWidth: true
            visible: dialog.recovery
            enabled: !dialog.working
            label: "Recovery key"
            placeholderText: "ABCD-EFGH-..."
            errorText: dialog.error
            helpText: "The 14 groups from the saved key. Case and hyphens don't matter."
        }
        PasswordField {
            id: currentField
            Layout.fillWidth: true
            visible: !dialog.recovery
            enabled: !dialog.working
            label: "Current password"
            errorText: dialog.error
        }
        PasswordField { id: newField; Layout.fillWidth: true; enabled: !dialog.working; label: "New password"; showStrength: true }
        PasswordField {
            id: confirmField
            Layout.fillWidth: true
            enabled: !dialog.working
            label: "Confirm the new password"
            errorText: vaultController.passwordMismatch(newField.text, confirmField.text, dialog.confirmFinished)
                ? "The passwords don't match" : ""
            onEditingFinished: dialog.confirmFinished = true
            onAccepted: dialog.submit()
        }
        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: dialog.recovery ? "A new recovery key replaces the one you use." : "The recovery key keeps working."
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.textMuted
            wrapMode: Text.WordWrap
        }
    }
}
