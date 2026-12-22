// qmllint disable unqualified
import QtQuick
import QtQuick.Controls

// A button drawn over a video or picture (the player's and the photo viewer's control bars): an icon
// or short text, light on the dark bar in both themes, with a checked state and a tooltip. Like
// AppButton, its fill fades between states, a press sinks it in, and its icon answers the pointer.
AbstractButton {
    id: button

    property string iconName: ""
    property string toolTipText: ""

    implicitWidth: button.text.length > 0 ? label.implicitWidth + 20 : 36
    implicitHeight: 36
    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    opacity: button.enabled ? 1 : 0.4
    scale: button.down ? Theme.pressScale : 1
    Behavior on opacity { NumberAnimation { duration: Theme.motionFast } }
    Behavior on scale { NumberAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
    Accessible.role: Accessible.Button
    Accessible.name: button.toolTipText || button.text
    Accessible.checkable: button.checkable
    Accessible.checked: button.checked
    ToolTip.visible: button.toolTipText.length > 0 && (button.hovered || button.visualFocus)
    ToolTip.text: button.toolTipText
    ToolTip.delay: 500

    background: Rectangle {
        radius: Theme.radius
        color: button.down ? Theme.overlayPressed : button.checked ? Theme.overlayChecked
            : button.hovered ? Theme.overlayHover : "transparent"
        border.width: Theme.focusRingWidth
        border.color: button.visualFocus ? Theme.overlayText : "transparent"
        Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
        Behavior on border.color { ColorAnimation { duration: Theme.motionFast } }
    }
    contentItem: Item {
        MotionIcon {
            anchors.centerIn: parent
            visible: button.text.length === 0
            name: button.iconName
            size: Theme.iconLg
            color: button.checked ? Theme.overlayAccent : Theme.overlayText
            // A toggle (Loop) shows its icon filled while on.
            selectable: button.checkable
            selected: button.checked
            hovered: button.hovered
            down: button.down
            active: button.enabled
            Behavior on color { ColorAnimation { duration: Theme.motionFast } }
        }
        Text {
            id: label
            textFormat: Text.PlainText
            anchors.centerIn: parent
            visible: button.text.length > 0
            text: button.text
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            font.weight: Font.DemiBold
            color: Theme.overlayText
        }
    }
}
