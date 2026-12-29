// LaterLoader.qml - a page or window built after the main window shows, or at once when it is opened sooner
//
// Give it a `source`: a type named in main.qml is read with it, before the window shows.

import QtQuick

Loader {
    id: later

    // Set once the main window has drawn: from then on it is built in small slices between frames.
    property bool allowed: false
    // Set when it is opened: what is left of it is built at once.
    property bool needed: false

    active: false
    asynchronous: !later.needed
    onAllowedChanged: if (later.allowed) later.active = true
    onNeededChanged: if (later.needed) later.active = true
}
