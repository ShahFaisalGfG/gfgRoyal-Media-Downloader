// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The Browser page's tabs: a click shows one, its x or the middle button closes it, and a right click
// opens its menu. With the keyboard, Left and Right change tabs, Delete closes one, and the Menu key opens
// the menu. The tabs share the width there is, and scroll once they are at their narrowest.
RowLayout {
    id: strip

    readonly property int _widest: 220
    readonly property int _narrowest: 72

    spacing: Theme.spaceXs

    AppMenu {
        id: tabMenu
        property int tab: -1
        property string address: ""
        function openFor(key, address, item) {
            tabMenu.tab = key
            tabMenu.address = address
            tabMenu.openAt(item)
        }
        popupType: Theme.overWebPage ? Popup.Window : Popup.Item
        AppMenuItem { text: "New tab"; onTriggered: browserController.newTab() }
        AppMenuItem {
            visible: !browserController.private
            enabled: tabMenu.address.length > 0
            text: "Duplicate"
            onTriggered: browserController.openInNewTab(tabMenu.address)
        }
        AppMenuItem {
            enabled: browserController.canReopen
            text: "Reopen closed tab"
            onTriggered: browserController.reopenTab()
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Close"; onTriggered: browserController.closeTab(tabMenu.tab) }
        AppMenuItem {
            enabled: tabs.count > 1
            text: "Close other tabs"
            onTriggered: browserController.closeOthers(tabMenu.tab)
        }
    }

    ListView {
        id: tabs
        readonly property real _tabWidth: Math.max(strip._narrowest, Math.min(strip._widest,
            (strip.width - newTab.width - strip.spacing) / Math.max(1, tabs.count) - tabs.spacing))
        Layout.fillWidth: true
        Layout.preferredWidth: tabs.count * (tabs._tabWidth + tabs.spacing)
        Layout.maximumWidth: Layout.preferredWidth
        Layout.preferredHeight: Theme.controlHeight
        orientation: ListView.Horizontal
        model: browserController.tabs
        spacing: 2
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        activeFocusOnTab: true
        highlightMoveDuration: 0
        keyNavigationEnabled: false
        currentIndex: browserController.tabs.rowOf(browserController.frontTab)
        Accessible.role: Accessible.PageTabList
        Accessible.name: "Tabs"
        Keys.onPressed: function (event) {
            if (event.key === Qt.Key_Left) browserController.stepTab(-1)
            else if (event.key === Qt.Key_Right) browserController.stepTab(1)
            else if (event.key === Qt.Key_Delete) browserController.closeTab(browserController.frontTab)
            else if (event.key === Qt.Key_Menu || event.key === Qt.Key_F10 && event.modifiers & Qt.ShiftModifier)
                tabMenu.openFor(browserController.frontTab, browserController.address, tabs.currentItem)
            else return
            event.accepted = true
        }
        // A wheel over the strip scrolls it.
        WheelHandler {
            enabled: tabs.contentWidth > tabs.width
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: function (event) {
                var step = event.angleDelta.x || event.angleDelta.y
                tabs.contentX = Math.max(tabs.originX, Math.min(tabs.originX + tabs.contentWidth - tabs.width, tabs.contentX - step))
            }
        }

        delegate: Item {
            id: tab
            required property int index
            required property int key
            required property string name
            required property string address
            required property bool loading
            required property bool sounding
            readonly property bool front: tab.key === browserController.frontTab
            readonly property string site: speedDialController.iconFor(tab.address, speedDialController.revision)

            width: tabs._tabWidth
            height: ListView.view.height
            Accessible.role: Accessible.PageTab
            Accessible.name: tab.name + (tab.sounding ? ", playing" : "")
            Accessible.selected: tab.front
            Accessible.onPressAction: browserController.showTab(tab.key)

            HoverHandler { id: hover }
            TapHandler {
                onTapped: {
                    browserController.showTab(tab.key)
                    browserController.focusFront()
                }
            }
            TapHandler { acceptedButtons: Qt.MiddleButton; onTapped: browserController.closeTab(tab.key) }
            TapHandler { acceptedButtons: Qt.RightButton; onTapped: tabMenu.openFor(tab.key, tab.address, null) }
            ToolTip.visible: hover.hovered && !tabMenu.visible
            ToolTip.text: tab.name
            ToolTip.delay: 700

            RowBackground {
                anchors.fill: parent
                hovered: hover.hovered
                focused: tab.front && tabs.activeFocus
                card: tab.front
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceSm
                anchors.rightMargin: 2
                spacing: Theme.spaceXs

                Item {
                    Layout.preferredWidth: Theme.iconMd
                    Layout.preferredHeight: Theme.iconMd
                    Spinner { anchors.fill: parent; visible: tab.loading; running: tab.loading }
                    Image {
                        id: picture
                        anchors.fill: parent
                        visible: !tab.loading && !tab.sounding && picture.status === Image.Ready
                        source: tab.site
                        sourceSize: Qt.size(48, 48)
                        asynchronous: true
                        fillMode: Image.PreserveAspectFit
                        Accessible.ignored: true
                    }
                    Icon {
                        anchors.centerIn: parent
                        visible: !tab.loading && !picture.visible
                        name: tab.sounding ? "volume" : tab.address.length === 0 ? "add" : "globe"
                        size: Theme.iconMd
                        color: tab.sounding ? Theme.accent : Theme.textMuted
                    }
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: tab.name
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                    color: tab.front ? Theme.text : Theme.textMuted
                    elide: Text.ElideRight
                    Accessible.ignored: true
                }
                AppButton {
                    visible: tab.front || hover.hovered
                    kind: "ghost"
                    compact: true
                    iconName: "close"
                    toolTipText: "Close tab (Ctrl+W)"
                    focusPolicy: Qt.NoFocus
                    implicitWidth: Theme.controlCompact - 4
                    implicitHeight: Theme.controlCompact - 4
                    onClicked: browserController.closeTab(tab.key)
                }
            }
        }
    }
    AppButton {
        id: newTab
        kind: "ghost"
        iconName: "add"
        toolTipText: "New tab (Ctrl+T)"
        onClicked: browserController.newTab()
    }
    Item { Layout.fillWidth: true }
}
