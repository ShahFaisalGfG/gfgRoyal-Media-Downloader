// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// First run (or after a tool goes missing): yt-dlp, FFmpeg, and Deno, with gallery-dl and spotDL, download
// on their own, and this card above the queue shows how far they are. Only when they can't (no connection)
// does it offer them: Download tools, or copies already on this PC. While only gallery-dl or spotDL is
// missing, which most downloads work without, the card shows their progress and nothing else.
Rectangle {
    id: card

    signal chooseLocations()

    // An InfoBar, as Windows 11 draws an offer: a quiet card with its icon on an accent circle.
    implicitHeight: column.implicitHeight + 2 * Theme.spaceLg
    radius: Theme.radiusLarge
    color: Theme.surface
    border.width: 1
    border.color: Theme.border

    ColumnLayout {
        id: column
        anchors.fill: parent
        anchors.margins: Theme.spaceLg
        spacing: Theme.spaceSm

        RowLayout {
            spacing: Theme.spaceSm
            SeverityIcon { name: "download" }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: toolsController.busy ? "Getting the download tools..." : "Get the download tools"
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
            }
        }
        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: (toolsController.partlyMissing ? "Some are missing or damaged. " : "")
                  + "Free programs from their official sources, " + toolsController.downloadSize + "."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.textMuted
            wrapMode: Text.WordWrap
        }
        ProgressBar {
            Layout.fillWidth: true
            visible: toolsController.busy
            from: 0
            to: 1
            value: Math.max(0, toolsController.progress)
            indeterminate: toolsController.progress < 0
            Accessible.name: "Tool download progress"
        }
        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            visible: text.length > 0
            text: toolsController.stage
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.textMuted
            elide: Text.ElideRight
        }
        RowLayout {
            visible: !toolsController.busy
            spacing: Theme.spaceSm
            AppButton {
                visible: toolsController.canInstall
                kind: "primary"
                text: "Download tools"
                iconName: "download"
                onClicked: toolsController.installMissing()
            }
            AppButton {
                visible: toolsController.foundOnPath
                text: "Use the installed tools"
                iconName: "check"
                onClicked: prefsController.saveSettings({"tools.source": "path"})
            }
            AppButton {
                kind: "ghost"
                text: "Choose locations"
                iconName: "folder"
                onClicked: card.chooseLocations()
            }
        }
    }
}
