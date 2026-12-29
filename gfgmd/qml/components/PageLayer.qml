import QtQuick
import QtQuick.Templates as T

// Put in a `popup` that can show over a web page: there it is a window of its own (a page is drawn over the
// app's own window), and elsewhere part of the app's window. It keeps its kind while it is open: Qt would leave
// the window of one that changed, unseen but taking the clicks on whatever it covers.
Binding {
    required property T.Popup popup

    target: popup
    property: "popupType"
    value: Theme.overWebPage ? T.Popup.Window : T.Popup.Item
    when: !popup.visible
    restoreMode: Binding.RestoreNone
}
