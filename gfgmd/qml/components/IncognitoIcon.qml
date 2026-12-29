import QtQuick
import QtQuick.Shapes

// Incognito's hat and glasses, which the Windows icon font doesn't have: drawn with round lines on a 24 px grid.
Item {
    id: icon

    property color color: Theme.text
    property int size: Theme.iconMd

    implicitWidth: icon.size
    implicitHeight: icon.size
    Accessible.ignored: true

    Shape {
        width: 24
        height: 24
        anchors.centerIn: parent
        scale: Math.min(icon.width, icon.height) / 24 * 1.35
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: icon.color
            strokeWidth: 1.5
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg {
                path: "M3.5 11.5h17M6.5 11.5l1.2-5.6a2 2 0 0 1 2.6-1.4l1.1.4a2 2 0 0 0 1.2 0l1.1-.4a2 2 0 0 1 2.6 1.4l1.2 5.6"
                    + "M4.2 17a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0M14.2 17a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0M9.8 16.4q2.2-1.4 4.4 0"
            }
        }
    }
}
