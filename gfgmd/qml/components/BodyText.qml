import QtQuick
import QtQuick.Layouts

// A wrapping line of body text, or of small muted text with `caption`.
Text {
    property bool caption: false

    Layout.fillWidth: true
    textFormat: Text.PlainText
    font.family: caption ? Theme.fontFamilySmall : Theme.fontFamily
    font.pixelSize: caption ? Theme.fontCaption : Theme.fontBody
    color: caption ? Theme.textMuted : Theme.text
    wrapMode: Text.Wrap
    Accessible.role: Accessible.StaticText
    Accessible.name: text
}
