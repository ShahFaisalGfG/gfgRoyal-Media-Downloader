pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls

// A saved file's facts on one line, each with its icon and a tooltip naming it: the kind and format
// ("MP4 720p"), the length, the size, CC for subtitles, and Lyrics. `facts` holds {icon, text, tip}
// (see utils/format.py file_facts); a fact without an icon shows its text alone.
Row {
    id: line

    property var facts: []
    property color color: Theme.textMuted

    spacing: Theme.spaceSm

    Repeater {
        model: line.facts

        delegate: Row {
            id: fact
            required property var modelData
            required property int index

            spacing: 3
            Accessible.role: Accessible.StaticText
            Accessible.name: fact.modelData.tip + ": " + fact.modelData.text

            Text {
                textFormat: Text.PlainText
                anchors.verticalCenter: parent.verticalCenter
                visible: fact.index > 0
                text: Theme.dot.trim()
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: line.color
                rightPadding: Theme.spaceXs
                Accessible.ignored: true
            }
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                visible: fact.modelData.icon.length > 0
                name: fact.modelData.icon
                size: Theme.iconSm
                color: line.color
            }
            Text {
                textFormat: Text.PlainText
                anchors.verticalCenter: parent.verticalCenter
                text: fact.modelData.text
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                font.features: { "tnum": 1 }
                color: line.color
                Accessible.ignored: true
            }
            HoverHandler { id: factHover }
            ToolTip.visible: factHover.hovered && fact.modelData.tip.length > 0
            ToolTip.text: fact.modelData.tip
            ToolTip.delay: 600
        }
    }
}
