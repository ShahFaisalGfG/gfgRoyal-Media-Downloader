// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A gfgLock vault's downloads as one card of the queue: how far they are together. What they are is listed
// under it only while the vault is unlocked here; locked, a click asks for its password.
Rectangle {
    id: card

    signal openRequested(string vaultId, string name)
    signal menuRequested(string vaultId)

    required property int index
    required property string vaultId
    required property string title
    required property string jobState
    required property string statusText
    required property real progress
    required property string detail
    required property string itemText
    required property bool canPause
    required property bool canResume
    required property bool canRetry
    required property bool expanded
    property bool current: false

    readonly property bool isOpen: card.expanded
    readonly property color _tone: card.jobState === "running" ? Theme.accent
        : card.jobState === "failed" ? Theme.warning : Theme.textMuted

    function activate() {
        if (!card.isOpen) card.openRequested(card.vaultId, card.title)
    }

    implicitHeight: Math.max(Theme.rowEntry, texts.implicitHeight + 2 * Theme.spaceMd)
    color: "transparent"

    Accessible.role: Accessible.ListItem
    Accessible.onPressAction: card.activate()
    Accessible.name: card.title + ", vault, " + (card.isOpen ? "unlocked" : "locked") + ", "
        + [card.statusText, card.itemText, card.detail].filter(part => part.length > 0).join(", ")

    HoverHandler {
        id: hover
        cursorShape: card.isOpen ? Qt.ArrowCursor : Qt.PointingHandCursor
    }

    RowBackground {
        anchors.fill: parent
        z: -2
        hovered: hover.hovered
        focused: card.current && !!card.ListView.view && card.ListView.view.activeFocus
        card: true
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceSm
        anchors.rightMargin: Theme.spaceSm
        spacing: Theme.spaceMd

        // As wide as the downloads' thumbnails, so the titles line up.
        Rectangle {
            Layout.preferredWidth: Theme.thumbLargeWidth
            Layout.preferredHeight: Theme.controlHeight + Theme.spaceSm
            radius: Theme.radius
            color: Theme.surfaceAlt
            border.width: 1
            border.color: card.isOpen ? Theme.accent : Theme.border
            Icon {
                anchors.centerIn: parent
                name: card.isOpen ? "unlock" : "lock"
                size: Theme.iconLg
                color: card.isOpen ? Theme.accent : Theme.textMuted
            }
        }

        ColumnLayout {
            id: texts
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            spacing: 3

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: card.title
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
                elide: Text.ElideRight
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceSm

                Icon {
                    name: card.jobState === "running" ? "download" : card.jobState === "paused" ? "pause"
                        : card.jobState === "failed" ? "error" : card.jobState === "cancelled" ? "cancel" : "more"
                    size: Theme.iconSm
                    color: card._tone
                }
                Text {
                    textFormat: Text.PlainText
                    text: card.statusText
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    font.weight: Font.DemiBold
                    color: card._tone
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: [card.itemText, card.detail].filter(part => part.length > 0).join(Theme.dot)
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    font.features: { "tnum": 1 }
                    color: Theme.textMuted
                    elide: Text.ElideRight
                }
            }
            ProgressBar {
                Layout.fillWidth: true
                Layout.preferredHeight: 4
                from: 0
                to: 1
                value: card.progress
                Accessible.name: "Progress of " + card.title
            }
        }

        AppButton {
            Accessible.description: card.title
            visible: card.canPause
            kind: "ghost"
            compact: true
            iconName: "pause"
            toolTipText: "Pause all (Space)"
            onClicked: queueController.applyToVault("pause", card.vaultId)
        }
        AppButton {
            Accessible.description: card.title
            visible: card.canResume
            kind: "ghost"
            compact: true
            iconName: "play"
            toolTipText: card.canPause ? "Resume all" : "Resume all (Space)"
            onClicked: queueController.applyToVault("resume", card.vaultId)
        }
        AppButton {
            Accessible.description: card.title
            visible: card.canRetry
            kind: "ghost"
            compact: true
            iconName: "refresh"
            toolTipText: "Try again"
            onClicked: queueController.applyToVault("retry", card.vaultId)
        }
        AppButton {
            kind: "ghost"
            compact: true
            text: card.isOpen ? "Lock" : "Unlock"
            iconName: card.isOpen ? "lock" : "unlock"
            Accessible.name: text + " " + card.title
            onClicked: card.isOpen ? vaultController.lock(card.vaultId) : card.activate()
        }
        AppButton {
            Accessible.description: card.title
            kind: "ghost"
            compact: true
            iconName: "more"
            toolTipText: "More actions"
            onClicked: card.menuRequested(card.vaultId)
        }
    }

    MouseArea {
        anchors.fill: parent
        z: -1
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: function (mouse) {
            if (card.ListView.view) card.ListView.view.currentIndex = card.index
            if (mouse.button === Qt.RightButton) card.menuRequested(card.vaultId)
            else card.activate()
        }
    }
}
