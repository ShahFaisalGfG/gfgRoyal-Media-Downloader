// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// Sets up the browser extension: pick a browser, then finish the steps only the user can do there.
AppDialog {
    id: dialog

    readonly property bool ready: extensionController.browserName !== ""

    title: dialog.ready ? "Finish in " + extensionController.browserName : "Install the browser extension"
    onAboutToShow: extensionController.begin()

    component Step: RowLayout {
        id: step
        property int number: 1
        property string text: ""
        default property alias actions: actionRow.data
        Layout.fillWidth: true
        spacing: Theme.spaceMd
        Rectangle {
            Layout.alignment: Qt.AlignVCenter
            implicitWidth: 24
            implicitHeight: 24
            radius: 12
            color: Theme.accentSoft
            Text {
                anchors.centerIn: parent
                text: step.number
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontCaption
                font.weight: Font.DemiBold
                color: Theme.accent
            }
        }
        BodyText { text: step.text }
        RowLayout { id: actionRow; spacing: Theme.spaceSm }
    }

    ColumnLayout {
        width: parent.width
        spacing: Theme.spaceMd

        RowLayout {
            visible: extensionController.error !== ""
            Layout.fillWidth: true
            spacing: Theme.spaceSm
            SeverityIcon { name: "warning"; tone: "danger" }
            BodyText { text: extensionController.error }
        }

        BodyText {
            visible: !dialog.ready && browserBox.count === 0 && !extensionController.busy
            text: "No browser that takes the extension was found. It works in Chrome, Edge, Brave, Opera, and Vivaldi."
        }
        StyledComboBox {
            id: browserBox
            visible: !dialog.ready && browserBox.count > 0
            Layout.fillWidth: true
            model: extensionController.browsers
            accessibleName: "Browser"
        }
        BodyText {
            visible: browserBox.visible
            caption: true
            text: "Continue opens the browser's extensions page."
        }

        Step {
            visible: dialog.ready
            number: 1
            text: "Open " + extensionController.address + " if it isn't open."
            AppButton { text: "Copy"; iconName: "copy"; Accessible.name: "Copy the address"; onClicked: extensionController.copyText(extensionController.address) }
        }
        Step { visible: dialog.ready; number: 2; text: "Turn on Developer mode." }
        Step {
            visible: dialog.ready
            number: 3
            text: "Choose Load unpacked, then pick this folder:\n" + extensionController.folder
            AppButton { text: "Copy"; iconName: "copy"; Accessible.name: "Copy the folder's path"; onClicked: extensionController.copyText(extensionController.folder) }
            AppButton { kind: "ghost"; iconName: "folderOpen"; toolTipText: "Show the folder"; onClicked: extensionController.showFolder() }
        }
    }

    footer: DialogFooter {
        Spinner { visible: extensionController.busy; running: visible }
        Item { Layout.fillWidth: true }
        AppButton {
            visible: !dialog.ready
            kind: "primary"
            text: "Continue"
            enabled: browserBox.count > 0 && !extensionController.busy
            onClicked: extensionController.install(browserBox.currentValue)
        }
        AppButton { visible: dialog.ready; text: "Another browser"; onClicked: extensionController.begin() }
        AppButton { kind: dialog.ready ? "primary" : "secondary"; text: dialog.ready ? "Done" : "Cancel"; onClicked: dialog.close() }
    }
}
