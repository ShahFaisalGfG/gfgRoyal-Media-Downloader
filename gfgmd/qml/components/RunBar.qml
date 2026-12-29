// qmllint disable unqualified
import QtQuick
import QtQuick.Layouts

// The footer of the Downloads page: what the queue is doing and its speed, pause or resume all, what to do
// when everything is finished, and (between downloads) the app's update notice.
Rectangle {
    id: bar

    property var updates: null

    readonly property bool _busy: queueController.runningCount > 0
    // Too narrow for every button's text.
    readonly property bool _narrow: bar.width < 960
    // Something downloads or waits to: what Pause all and the choice of what happens after are about.
    readonly property bool _unfinished: bar._busy || queueController.waitingCount > 0 || queueController.paused
    readonly property string _status: {
        var parts = []
        if (queueController.holdText.length > 0)
            parts.push("Starts at " + queueController.holdText)
        else if (queueController.paused)
            parts.push("Paused")
        if (queueController.runningCount > 0)
            parts.push(queueController.runningCount + " downloading")
        if (queueController.waitingCount > 0)
            parts.push(queueController.waitingCount + " waiting")
        if (queueController.speedText.length > 0)
            parts.push(queueController.speedText)
        if (parts.length === 0)
            return queueController.summary.length > 0 ? queueController.summary : "Ready"
        return parts.join(Theme.dot)
    }

    implicitHeight: content.implicitHeight + 2 * Theme.spaceMd
    color: Theme.surface

    Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.border }

    RowLayout {
        id: content
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceXl
        anchors.rightMargin: Theme.spaceXl
        anchors.topMargin: Theme.spaceMd
        anchors.bottomMargin: Theme.spaceMd
        spacing: Theme.spaceLg

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceXs

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: bar._status
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: queueController.paused ? Theme.warning : Theme.text
                elide: Text.ElideRight
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            UpdateNotice {
                Layout.fillWidth: true
                controller: bar.updates
                waitNote: "Available once your downloads finish"
                visible: !bar._busy && bar.updates !== null && bar.updates.bannerVisible
            }
        }

        AppButton {
            visible: queueController.holdText.length > 0
            text: "Start now"
            iconName: "play"
            onClicked: queueController.startNow()
        }

        Text {
            textFormat: Text.PlainText
            visible: whenDoneBox.visible
            text: "When done"
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.textMuted
            Accessible.ignored: true
        }
        StyledComboBox {
            id: whenDoneBox
            Layout.preferredWidth: 170
            Layout.leftMargin: -Theme.spaceSm
            visible: bar._unfinished || queueController.whenDone !== "nothing"
            model: prefsController.options.whenDone
            value: queueController.whenDone
            accessibleName: "When the downloads finish"
            onActivated: queueController.setWhenDone(currentValue)
        }

        AppButton {
            visible: queueController.finishedCount > 0
            kind: "ghost"
            text: "Clear finished"
            iconName: "clear"
            toolTipText: "The files stay in the Library"
            onClicked: queueController.clearFinished()
        }

        AppButton {
            kind: "ghost"
            text: bar._narrow ? "" : "Open folder"
            iconName: "folderOpen"
            toolTipText: "Open " + queueController.lastFolder
            Accessible.name: "Open folder"
            onClicked: appController.openPath(queueController.lastFolder)
        }

        AppButton {
            visible: bar._unfinished
            kind: queueController.paused ? "primary" : "secondary"
            text: queueController.paused ? "Resume all" : "Pause all"
            iconName: queueController.paused ? "play" : "pause"
            onClicked: queueController.paused ? queueController.resumeAll() : queueController.pauseAll()
        }
    }
}
