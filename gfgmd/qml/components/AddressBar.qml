// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick

// The Browser page's address bar: an address, or words to search the web for. It shows the open page's
// address, in full only while it has the keyboard, until something is typed; while typing, pages from Normal's
// history that match list under it (Up and Down pick one, Enter opens it). Esc puts the page's address back. At its
// end, Download shows on a playlist or a channel, and the heart is filled while the page is on the speed dial.
StyledTextField {
    id: bar

    property var anchorWindow: null
    property var _pages: []
    property int _picked: -1
    // Typed by hand, so the page's address doesn't replace it.
    property bool _typed: false

    signal opened(string text)
    // Esc or Enter: the keyboard goes back to the page.
    signal finished()

    function _show() {
        if (bar._typed) return
        bar.text = bar.input.activeFocus ? browserController.address : browserController.shownAddress
        if (bar.input.activeFocus) bar.input.selectAll()
        else bar.input.cursorPosition = 0
    }
    function _open(text) {
        bar._typed = false
        bar._pages = []
        bar.text = text
        bar.opened(text)
        bar.finished()
    }
    function _pick(step) {
        var count = bar._pages.length
        if (count === 0) return
        bar._picked = (bar._picked + step + count + (bar._picked < 0 && step < 0 ? 1 : 0)) % count
    }

    pill: true
    leadingIcon: browserController.address.length === 0 ? "search" : browserController.address.startsWith("https:") ? "lock" : "globe"
    placeholderText: "Search the web, or type an address"
    accessibleName: "Address"
    // A page with several videos is downloaded from here, as no player on it stands for them all; then the page's
    // place on the speed dial, which Incognito leaves no trace on.
    trailing: [AppButton {
        readonly property string _holds: browserController.pageHolds
        visible: _holds.length > 0
        kind: "ghost"
        compact: true
        implicitWidth: Theme.controlCompact
        implicitHeight: Theme.controlCompact
        iconName: "download"
        toolTipText: "Download this " + _holds
        enabled: !browserController.finding
        onClicked: browserController.findVideos()
    },
    AppButton {
        id: heart
        readonly property bool _added: speedDialController.holds(browserController.address, speedDialController.revision)
        visible: !browserController.blank && !browserController.private
        kind: "ghost"
        compact: true
        implicitWidth: Theme.controlCompact
        implicitHeight: Theme.controlCompact
        leftPadding: (width - Theme.iconLg) / 2
        iconComponent: Icon {
            name: heart._added ? "heartFilled" : "heart"
            selected: heart._added
            color: heart._added || heart.hovered ? Theme.accent : Theme.textMuted
        }
        toolTipText: heart._added ? "Remove from the speed dial" : "Add to the speed dial"
        Accessible.checkable: true
        Accessible.checked: heart._added
        onClicked: speedDialController.togglePage(browserController.address, browserController.title)
    }]

    onAccepted: bar._open(bar._picked >= 0 ? bar._pages[bar._picked].address : bar.text)
    Component.onCompleted: bar._show()
    Connections {
        target: browserController
        function onChanged() { bar._show() }
    }
    Connections {
        target: bar.input
        function onTextEdited() {
            bar._typed = true
            bar._picked = -1
            bar._pages = browserController.suggest(bar.text)
        }
        function onActiveFocusChanged() {
            if (bar.input.activeFocus) {
                browserController.takeKeyboard()
                bar._show()
                Qt.callLater(bar.input.selectAll)
            } else {
                bar._typed = false
                bar._pages = []
                bar._show()
            }
        }
    }
    input.Keys.onPressed: function (event) {
        if (event.key === Qt.Key_Down) bar._pick(1)
        else if (event.key === Qt.Key_Up) bar._pick(-1)
        else if (event.key === Qt.Key_Escape && bar._pages.length > 0) bar._pages = []
        else if (event.key === Qt.Key_Escape) {
            bar._typed = false
            bar._show()
            bar.finished()
        }
        else return
        event.accepted = true
    }

    FloatingWindow {
        id: suggestions
        anchorWindow: bar.anchorWindow
        width: bar.width
        height: list.implicitHeight + 2 * Theme.spaceXs
        visible: bar._pages.length > 0 && bar.input.activeFocus && bar.visible
        onVisibleChanged: if (visible) suggestions.placeAt(bar, 0, bar.height + 4)

        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusLarge
            color: Theme.surface
            border.width: 1
            border.color: Theme.borderStrong

            Column {
                id: list
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.margins: Theme.spaceXs
                Accessible.role: Accessible.List
                Accessible.name: "Pages opened before"

                Repeater {
                    model: bar._pages
                    delegate: Item {
                        id: suggestion
                        required property var modelData
                        required property int index
                        width: list.width
                        height: Theme.controlHeight
                        Accessible.role: Accessible.ListItem
                        Accessible.name: suggestion.modelData.title + ", " + suggestion.modelData.address

                        HoverHandler { id: hover }
                        TapHandler { onTapped: bar._open(suggestion.modelData.address) }
                        RowBackground {
                            anchors.fill: parent
                            hovered: hover.hovered
                            selected: suggestion.index === bar._picked
                        }
                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: Theme.spaceSm
                            anchors.rightMargin: Theme.spaceSm
                            spacing: Theme.spaceSm
                            Text {
                                id: name
                                textFormat: Text.PlainText
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.min(implicitWidth, parent.width * 0.55)
                                text: suggestion.modelData.title
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontBody
                                color: Theme.text
                                elide: Text.ElideRight
                            }
                            Text {
                                textFormat: Text.PlainText
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - name.width - parent.spacing
                                text: suggestion.modelData.address
                                font.family: Theme.fontFamilySmall
                                font.pixelSize: Theme.fontCaption
                                color: Theme.textMuted
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
        }
    }
}
