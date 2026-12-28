// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The Browser's tabs, in the title bar: a click shows one, its x or the middle button closes it, and a right click
// opens its menu. With the keyboard, Left and Right change tabs, Delete closes one, and the Menu key opens
// the menu. The tabs share the width there is, and scroll once they are at their narrowest. Past the New tab
// button, the strip is left for dragging the window. A group of tabs has a heading in its color: a click folds its
// tabs away or shows them, and its menu names, colors, and closes it.
RowLayout {
    id: strip

    readonly property int _widest: 220
    readonly property int _narrowest: 72
    readonly property int _dragged: 56
    // The group whose name is being typed; 0 for none.
    property int _naming: 0
    readonly property real _headings: {
        var width = 0
        var sets = browserController.tabSets
        for (var i = 0; i < sets.length; ++i) width += strip._headingWidth(sets[i].key, sets[i].name, sets[i].tabs)
        return width
    }
    readonly property real _tabWidth: Math.max(strip._narrowest, Math.min(strip._widest,
        (strip.width - newTab.width - strip._dragged - 2 * strip.spacing - strip._headings) / Math.max(1, browserController.tabsShown)))
    // From the strip's start to the end of what is clicked.
    readonly property real clickedWidth: newTab.x + newTab.width

    spacing: Theme.spaceXs

    function _headingWidth(key, name, tabs) {
        if (key === strip._naming) return 148
        return Math.min(132, Math.ceil(metrics.advanceWidth(name || String(tabs))) + 2 * Theme.spaceSm + 6)
    }
    function _name(key) {
        strip._naming = key
        browserController.takeKeyboard()
    }
    function _setLabel(tabSet) {
        return tabSet.name || (tabSet.tabs === 1 ? "1 tab" : tabSet.tabs + " tabs")
    }

    FontMetrics { id: metrics; font.family: Theme.fontFamily; font.pixelSize: Theme.fontCaption; font.weight: Font.DemiBold }

    AppMenu {
        id: tabMenu
        property int tab: -1
        property int tabSet: 0
        property string address: ""
        function openFor(key, address, tabSet, item) {
            tabMenu.tab = key
            tabMenu.tabSet = tabSet
            tabMenu.address = address
            tabMenu.openAt(item)
        }
        PageLayer { popup: tabMenu }
        AppMenuItem { text: "New tab"; onTriggered: browserController.newTab() }
        AppMenuItem {
            visible: !browserController.private
            enabled: tabMenu.address.length > 0
            text: "Duplicate"
            onTriggered: browserController.openInNewTab(tabMenu.address)
        }
        AppMenuItem {
            text: tabMenu.tabSet ? "Move to a new group" : "Add to a new group"
            onTriggered: browserController.putInSet(tabMenu.tab, 0)
        }
        AppMenu {
            id: setChoices
            title: "Move to group"
            enabled: choices.count > 0
            popupType: tabMenu.popupType
            Instantiator {
                id: choices
                model: browserController.tabSets.filter(tabSet => tabSet.key !== tabMenu.tabSet)
                delegate: AppMenuItem {
                    required property var modelData
                    text: strip._setLabel(modelData)
                    onTriggered: browserController.putInSet(tabMenu.tab, modelData.key)
                }
                onObjectAdded: function (index, object) { setChoices.insertItem(index, object) }
                onObjectRemoved: function (index, object) { setChoices.removeItem(object) }
            }
        }
        AppMenuItem {
            visible: tabMenu.tabSet > 0
            text: "Remove from group"
            onTriggered: browserController.takeOut(tabMenu.tab)
        }
        AppMenuSeparator {}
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

    AppMenu {
        id: setMenu
        property int tabSet: 0
        property int color: 0
        function openFor(key, color, item) {
            setMenu.tabSet = key
            setMenu.color = color
            setMenu.openAt(item)
        }
        PageLayer { popup: setMenu }
        AppMenuItem { text: "New tab in group"; onTriggered: browserController.newTabIn(setMenu.tabSet) }
        AppMenuItem { text: "Rename"; onTriggered: strip._name(setMenu.tabSet) }
        MenuItem {
            id: colors
            implicitHeight: Theme.controlHeight
            implicitWidth: dots.implicitWidth + 2 * Theme.spaceMd
            leftPadding: Theme.spaceMd
            rightPadding: Theme.spaceMd
            Accessible.name: "Group color"
            background: null
            Keys.onLeftPressed: colors.step(-1)
            Keys.onRightPressed: colors.step(1)
            function step(by) {
                setMenu.color = (setMenu.color + by + Theme.tabSetColors.length) % Theme.tabSetColors.length
                browserController.colorSet(setMenu.tabSet, setMenu.color)
            }
            contentItem: Row {
                id: dots
                spacing: Theme.spaceSm
                Repeater {
                    model: Theme.tabSetColors
                    Rectangle {
                        id: dot
                        required property int index
                        required property color modelData
                        anchors.verticalCenter: parent ? parent.verticalCenter : undefined
                        width: 18
                        height: 18
                        radius: 9
                        color: dot.modelData
                        border.width: dot.index === setMenu.color ? 2 : 0
                        border.color: colors.highlighted ? Theme.focusRing : Theme.text
                        TapHandler { onTapped: colors.step(dot.index - setMenu.color) }
                    }
                }
            }
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Ungroup"; onTriggered: browserController.ungroup(setMenu.tabSet) }
        AppMenuItem { text: "Close group"; onTriggered: browserController.closeSet(setMenu.tabSet) }
    }

    ListView {
        id: tabs
        Layout.fillWidth: true
        Layout.preferredWidth: browserController.tabsShown * strip._tabWidth + strip._headings
        Layout.maximumWidth: Layout.preferredWidth
        Layout.preferredHeight: Theme.controlHeight
        orientation: ListView.Horizontal
        model: browserController.tabs
        // Every tab is there from the start, as the headings between them have widths of their own.
        cacheBuffer: 100000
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
                {
                var front = browserController.tabs.get(tabs.currentIndex)
                tabMenu.openFor(front.key, front.address, front.set, tabs.currentItem)
            }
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
            required property int set
            required property int color
            required property bool folded
            required property int size
            readonly property bool heading: tab.key < 0
            readonly property color tint: tab.set ? Theme.tabSetColors[tab.color] : "transparent"
            readonly property bool front: tab.key === browserController.frontTab
            readonly property string site: speedDialController.iconFor(tab.address, speedDialController.revision)

            width: tab.heading ? strip._headingWidth(tab.set, tab.name, tab.size) : tab.folded ? 0 : strip._tabWidth
            visible: tab.width > 0
            height: ListView.view.height
            Accessible.role: Accessible.PageTab
            Accessible.name: tab.heading ? (tab.name || "Group") + (tab.folded ? ", folded, " : ", ") + tab.size + (tab.size === 1 ? " tab" : " tabs")
                : tab.name + (tab.sounding ? ", playing" : "")
            Accessible.selected: tab.front
            Accessible.onPressAction: tab.pressed()

            function pressed() {
                if (tab.heading) {
                    browserController.foldSet(tab.set)
                } else {
                    browserController.showTab(tab.key)
                    browserController.focusFront()
                }
            }
            function openMenu() {
                if (tab.heading) setMenu.openFor(tab.set, tab.color, null)
                else tabMenu.openFor(tab.key, tab.address, tab.set, null)
            }

            HoverHandler { id: hover }
            TapHandler { enabled: strip._naming !== tab.set || !tab.heading; onTapped: tab.pressed() }
            TapHandler {
                enabled: !tab.heading
                acceptedButtons: Qt.MiddleButton
                onTapped: browserController.closeTab(tab.key)
            }
            TapHandler { acceptedButtons: Qt.RightButton; onTapped: tab.openMenu() }
            ToolTip.visible: hover.hovered && !tab.heading && title.truncated && !tabMenu.visible
            ToolTip.text: tab.name
            ToolTip.delay: 700

            Loader {
                active: tab.heading
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 4
                height: 24
                x: 2
                sourceComponent: Rectangle {
                    radius: height / 2
                    color: hover.hovered ? Qt.lighter(tab.tint, 1.1) : tab.tint
                    Text {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceSm
                        anchors.rightMargin: Theme.spaceSm
                        visible: !field.visible
                        textFormat: Text.PlainText
                        text: tab.name || String(tab.size)
                        font: metrics.font
                        color: Theme.onTabSet
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        Accessible.ignored: true
                    }
                    TextInput {
                        id: field
                        function done() {
                            if (strip._naming !== tab.set) return
                            browserController.nameSet(tab.set, field.text)
                            strip._naming = 0
                        }
                        anchors.fill: parent
                        anchors.leftMargin: Theme.spaceSm
                        anchors.rightMargin: Theme.spaceSm
                        visible: strip._naming === tab.set
                        verticalAlignment: TextInput.AlignVCenter
                        font: metrics.font
                        color: Theme.onTabSet
                        selectionColor: Theme.onTabSet
                        selectedTextColor: tab.tint
                        selectByMouse: true
                        maximumLength: 40
                        clip: true
                        Accessible.role: Accessible.EditableText
                        Accessible.name: "Group name"
                        onVisibleChanged: if (visible) { text = tab.name; forceActiveFocus(); selectAll() }
                        onAccepted: field.done()
                        onActiveFocusChanged: if (!activeFocus) field.done()
                        Keys.onEscapePressed: strip._naming = 0
                    }
                }
            }
            RowBackground {
                visible: !tab.heading
                anchors.fill: parent
                anchors.rightMargin: 2
                hovered: hover.hovered
                focused: tab.front && tabs.activeFocus
                card: tab.front
                Rectangle {
                    visible: tab.set > 0
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width - 2 * Theme.spaceSm
                    height: 2
                    radius: 1
                    color: tab.tint
                }
            }
            RowLayout {
                visible: !tab.heading
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceSm
                anchors.rightMargin: 4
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
                    id: title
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
    Item { Layout.fillWidth: true; Layout.minimumWidth: strip._dragged }
}
