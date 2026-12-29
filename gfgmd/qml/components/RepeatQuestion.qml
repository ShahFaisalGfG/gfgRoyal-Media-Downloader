// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// "Already downloaded" for links whose file is there with the same choices; they wait in the queue
// controller until this answers. One link offers to open its file (the default); Esc and Cancel leave it.
AppDialog {
    id: question

    property int count: 1
    readonly property bool one: question.count === 1
    // Read when it opens: the answer empties the controller's own.
    property var file: ({})

    function ask(count) {
        question.count = count
        question.file = queueController.repeated
        if (!question.opened) question.open()
    }

    title: question.one ? "Already downloaded" : question.count + " links are already downloaded"
    standardButtons: Dialog.Yes | Dialog.No | Dialog.Cancel
    defaultButton: question.one ? Dialog.Yes : Dialog.No
    width: Math.min(parent.width - 2 * Theme.spaceXl, 480)

    property bool _again: false
    onAboutToShow: question._again = false
    onAccepted: playerController.playFrom(question.file.path, [question.file.path])
    onClosed: queueController.answerRepeats(question._again)
    Component.onCompleted: {
        question.standardButton(Dialog.Yes).visible = Qt.binding(() => question.one)
        question.standardButton(Dialog.Yes).text = "Open"
        question.standardButton(Dialog.No).text = "Download again"
        question.standardButton(Dialog.No).clicked.connect(function () { question._again = true })
    }

    RowLayout {
        width: parent.width
        spacing: Theme.spaceMd

        Thumb {
            Layout.preferredWidth: 96
            Layout.preferredHeight: 54
            source: question.file.thumbnail || ""
            kind: question.file.kind || "video"
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: question.file.title || ""
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                elide: Text.ElideRight
            }
            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                text: question.one ? question.file.facts || "" : "and " + (question.count - 1) + " more"
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                elide: Text.ElideRight
            }
        }
    }
}
