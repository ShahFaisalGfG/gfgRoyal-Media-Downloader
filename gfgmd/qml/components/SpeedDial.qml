// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A new tab's page: tiles of sites to open, and one that adds a site. A right click (or the Menu key) opens
// a tile's menu; Ctrl with Left or Right moves it.
Flickable {
    id: dial

    readonly property int _cell: 112
    readonly property int _columns: Math.max(2, Math.min(6, Math.floor((dial.width - 2 * Theme.spaceLg) / dial._cell)))

    signal opened(string address)

    contentWidth: width
    contentHeight: Math.max(height, page.implicitHeight + 2 * Theme.spaceXl)
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: AppScrollBar {}

    onVisibleChanged: if (dial.visible) speedDialController.prepare()
    Component.onCompleted: if (dial.visible) speedDialController.prepare()

    AppMenu {
        id: tileMenu
        property int tile: -1
        property int place: -1
        property string address: ""
        property string tileName: ""
        AppMenuItem { text: "Open in new tab"; onTriggered: browserController.openInNewTab(tileMenu.address) }
        AppMenuItem { text: "Edit"; onTriggered: siteDialog.openFor(tileMenu.tile, tileMenu.address, tileMenu.tileName) }
        AppMenuItem {
            enabled: tileMenu.place > 0
            text: "Move back"
            onTriggered: speedDialController.move(tileMenu.tile, -1)
        }
        AppMenuItem {
            enabled: tileMenu.place < tiles.count - 1
            text: "Move forward"
            onTriggered: speedDialController.move(tileMenu.tile, 1)
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Remove"; danger: true; onTriggered: speedDialController.remove(tileMenu.tile) }
    }

    AppDialog {
        id: siteDialog
        property int tile: -1
        function openFor(tile, address, title) {
            siteDialog.tile = tile
            siteAddress.text = address
            siteAddress.errorText = ""
            siteName.text = title
            siteDialog.open()
            siteAddress.selectInput()
        }
        function save() {
            var taken = siteDialog.tile < 0 ? speedDialController.add(siteAddress.text, siteName.text)
                                            : speedDialController.change(siteDialog.tile, siteAddress.text, siteName.text)
            if (taken) siteDialog.close()
            else siteAddress.errorText = "Type a web address, such as vimeo.com."
        }
        parent: Overlay.overlay
        title: siteDialog.tile < 0 ? "Add site" : "Edit site"
        width: Math.min(parent ? parent.width - 2 * Theme.spaceXl : 420, 420)
        contentItem: ColumnLayout {
            spacing: Theme.spaceMd
            StyledTextField {
                id: siteAddress
                Layout.fillWidth: true
                label: "Address"
                onAccepted: siteDialog.save()
                Connections {
                    target: siteAddress.input
                    function onTextEdited() { siteAddress.errorText = "" }
                }
            }
            StyledTextField {
                id: siteName
                Layout.fillWidth: true
                label: "Name"
                onAccepted: siteDialog.save()
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: Theme.spaceSm
                Layout.bottomMargin: Theme.spaceMd
                spacing: Theme.spaceSm
                Item { Layout.fillWidth: true }
                AppButton { kind: "primary"; text: "Save"; onClicked: siteDialog.save() }
                AppButton { text: "Cancel"; onClicked: siteDialog.close() }
            }
        }
    }

    component Tile: AbstractButton {
        id: tile
        property string iconSource: ""
        property string letter: ""
        property string iconName: ""
        width: dial._cell
        height: 104
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.role: Accessible.Button
        Accessible.name: tile.text
        Keys.onReturnPressed: tile.clicked()
        Keys.onEnterPressed: tile.clicked()
        background: RowBackground { hovered: tile.hovered; focused: tile.visualFocus }
        contentItem: Column {
            topPadding: Theme.spaceSm
            spacing: Theme.spaceSm
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 56
                height: 56
                radius: Theme.radiusLarge
                color: Theme.surface
                border.width: 1
                border.color: Theme.border
                RoundedImage {
                    id: picture
                    anchors.centerIn: parent
                    width: 36
                    height: 36
                    source: tile.iconSource
                    sourceSize: Qt.size(96, 96)
                    fillMode: Image.PreserveAspectFit
                }
                Icon {
                    anchors.centerIn: parent
                    visible: tile.iconName.length > 0
                    name: tile.iconName
                    color: Theme.textMuted
                }
                Text {
                    textFormat: Text.PlainText
                    anchors.centerIn: parent
                    visible: picture.image.status !== Image.Ready
                    text: tile.letter
                    font.family: Theme.fontFamilyDisplay
                    font.pixelSize: Theme.fontTitle
                    font.weight: Font.DemiBold
                    color: Theme.accent
                    Accessible.ignored: true
                }
            }
            Text {
                textFormat: Text.PlainText
                width: parent.width
                leftPadding: Theme.spaceXs
                rightPadding: Theme.spaceXs
                text: tile.text
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontCaption
                color: Theme.text
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignHCenter
                Accessible.ignored: true
            }
        }
    }

    Column {
        id: page
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.max(Theme.spaceXl, (dial.contentHeight - page.implicitHeight) / 3)
        width: dial._columns * dial._cell
        spacing: Theme.spaceXl

        EmptyState {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: browserController.private
            iconComponent: IncognitoIcon { size: Theme.iconXl; color: Theme.textMuted }
            title: "Incognito"
            text: "Nothing you open here is kept. Saved files stay."
        }
        Grid {
            columns: dial._columns
            rowSpacing: Theme.spaceSm

            Repeater {
                id: tiles
                model: speedDialController.tiles
                delegate: Tile {
                    id: site
                    required property int index
                    required property int dialId
                    required property string title
                    required property string address
                    required property string siteIcon
                    function openMenu(item) {
                        tileMenu.tile = site.dialId
                        tileMenu.place = site.index
                        tileMenu.address = site.address
                        tileMenu.tileName = site.title
                        tileMenu.openAt(item)
                    }
                    text: site.title
                    letter: site.title.charAt(0).toUpperCase()
                    iconSource: site.siteIcon
                    onClicked: dial.opened(site.address)
                    TapHandler { acceptedButtons: Qt.RightButton; onTapped: site.openMenu(null) }
                    TapHandler { acceptedButtons: Qt.MiddleButton; onTapped: browserController.openInNewTab(site.address) }
                    Keys.onPressed: function (event) {
                        var step = event.key === Qt.Key_Left ? -1 : event.key === Qt.Key_Right ? 1 : 0
                        if (step !== 0 && event.modifiers & Qt.ControlModifier) speedDialController.move(site.dialId, step)
                        else if (event.key === Qt.Key_Menu) site.openMenu(site)
                        else if (event.key === Qt.Key_Delete) speedDialController.remove(site.dialId)
                        else return
                        event.accepted = true
                    }
                }
            }
            Tile {
                text: "Add site"
                iconName: "add"
                onClicked: siteDialog.openFor(-1, "", "")
            }
        }
    }
}
