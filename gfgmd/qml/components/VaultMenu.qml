// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick

// "Move to vault" as a submenu: gfgLock's vaults that take files while locked, or the way to set one up.
AppMenu {
    id: vaultMenu

    signal chosen(string vaultId, string name)
    signal setUpRequested()

    // A sealed vault takes nothing without its password.
    readonly property var _vaults: vaultController.vaults.filter(vault => !vault.sealed)

    title: "Move to vault"

    Instantiator {
        model: vaultMenu._vaults
        delegate: AppMenuItem {
            required property var modelData
            text: modelData.name
            enabled: !modelData.problem
            onTriggered: vaultMenu.chosen(modelData.vaultId, modelData.name)
        }
        onObjectAdded: function (index, item) { vaultMenu.insertItem(index, item as AppMenuItem) }
        onObjectRemoved: function (index, item) { vaultMenu.removeItem(item as AppMenuItem) }
    }
    AppMenuItem {
        text: "Set up a vault..."
        visible: vaultMenu._vaults.length === 0
        onTriggered: vaultMenu.setUpRequested()
    }
}
