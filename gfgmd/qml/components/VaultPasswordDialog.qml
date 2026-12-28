// qmllint disable unqualified
import QtQuick
import QtQuick.Layouts

// A vault's password, for unlocking it or for saving new downloads into it; it goes to gfgLock and isn't kept.
AppDialog {
    id: passwordDialog
    property real maxWidth: 460
    property var vault: ({})
    property string purpose: "unlock"  // or "use"
    property string error: ""
    property string _tried: ""  // what is being checked, to tell what was typed meanwhile
    readonly property bool _use: passwordDialog.purpose === "use"
    readonly property bool working: vaultController.busyVaults.indexOf(passwordDialog.vault.vaultId || "") >= 0

    signal recoverRequested(var vault)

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
        passwordDialog._tried = passwordField.text
        if (passwordDialog._use) vaultController.useForDownloads(passwordDialog.vault.vaultId, passwordField.text)
        else vaultController.unlock(passwordDialog.vault.vaultId, passwordField.text)
    }

    title: passwordDialog._use ? "Save new downloads in " + (passwordDialog.vault.name || "")
                               : "Unlock " + (passwordDialog.vault.name || "")
    width: Math.min(passwordDialog.maxWidth, 480)
    onClosed: {
        passwordField.text = ""
        passwordDialog._tried = ""
    }
    footer: DialogFooter {
        AppButton {
            visible: !passwordDialog._use && !passwordDialog.vault.open
            enabled: !passwordDialog.working
            kind: "ghost"
            text: "Forgot the password?"
            onClicked: {
                passwordDialog.reject()
                passwordDialog.recoverRequested(passwordDialog.vault)
            }
        }
        Item { Layout.fillWidth: true }
        Spinner { running: passwordDialog.working }
        AppButton { text: "Cancel"; onClicked: passwordDialog.reject() }
        AppButton {
            kind: "primary"
            text: passwordDialog.working ? (passwordDialog._use ? "Checking..." : "Unlocking...")
                                         : (passwordDialog._use ? "Save here" : "Unlock")
            enabled: !passwordDialog.working && passwordField.text.length > 0
            onClicked: passwordDialog.submit()
        }
    }

    Connections {
        target: vaultController
        function onDone(vaultId) { if (vaultId === passwordDialog.vault.vaultId) passwordDialog.close() }
        function onFailed(vaultId, message) {
            if (vaultId !== passwordDialog.vault.vaultId) return
            passwordDialog.error = message
            // Ready to be typed over, unless the next try is being typed already.
            if (passwordField.text === passwordDialog._tried) passwordField.selectInput()
        }
    }

    PasswordField {
        id: passwordField
        width: parent.width
        label: "Password"
        errorText: passwordDialog.error
        onAccepted: passwordDialog.submit()
    }
}
