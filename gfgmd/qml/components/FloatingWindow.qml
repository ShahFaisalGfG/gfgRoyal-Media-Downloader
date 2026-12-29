import QtQuick

// A small window for what has to show over a web page (a notice, the address bar's suggestions): the
// page is a window of its own, drawn over everything in the app's window. It never takes the keyboard.
// placeAt() puts it at a point of an item; `anchorWindow` is the app's window, which it follows.
Window {
    id: floating

    property var anchorWindow: null
    property point _offset: Qt.point(0, 0)

    function placeAt(item, x, y) {
        var spot = item.mapToGlobal(x, y)
        floating._offset = Qt.point(spot.x - floating.anchorWindow.x, spot.y - floating.anchorWindow.y)
    }

    x: (floating.anchorWindow ? floating.anchorWindow.x : 0) + floating._offset.x
    y: (floating.anchorWindow ? floating.anchorWindow.y : 0) + floating._offset.y
    transientParent: floating.anchorWindow
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    color: "transparent"
}
