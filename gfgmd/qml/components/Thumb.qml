// qmllint disable unqualified
import QtQuick

// A media thumbnail from the disk cache, with an icon for its kind until (or unless) it loads.
// Videos fill a wide card and songs show a square one, their cover, as music players show artwork.
// The square sits in the middle of the room a video's card takes, so titles beside a list of both
// line up. A small chip in the card's corner gives the length ("31:20") when known, else the kind's
// icon with `label` (a group's file count), dark in both themes since it sits on the picture. A
// playable thumbnail shows a round Play button under the pointer. A saved picture is its own
// thumbnail: `source` is then its file:// address (or a data: one, for a vault's files), shown as it is. What a row puts inside a Thumb
// (its SelectMark) sits on the card, so it takes the card's corner.
Item {
    id: thumb

    property string source: ""
    // A download for a vault: its picture is kept in memory, never in the disk cache.
    property bool secret: false
    property string kind: "video"
    property string label: ""
    // The video's or song's length, as the row shows it ("31:20"); "" leaves the kind's icon.
    property string duration: ""
    // The corner chip; a grid of one kind (a post's pictures) leaves it off.
    property bool badge: true
    // How wide the picture is decoded; a grid's cards are larger than a list's.
    property int pictureWidth: 192
    // Shows the Play button under the pointer; `playRequested` fires on its click.
    property bool playable: false
    // A list (a playlist, channel, or post): sheets stacked behind the picture, and a panel on its
    // right with the list's icon and `count`, so a list never looks like one video.
    property bool stack: false
    property int count: 0
    default property alias content: card.data

    signal playRequested()

    // The Play button's tooltip and accessible name: a list plays all of it.
    readonly property string playText: thumb.stack ? "Play all" : "Play"
    readonly property bool _audio: thumb.kind === "audio"
    readonly property string _kindIcon: thumb._audio ? "audio" : thumb.kind === "live" ? "live"
                                      : thumb.kind === "playlist" ? "list" : thumb.kind === "photo" ? "photo"
                                      : thumb.kind === "folder" || thumb.kind === "file" ? thumb.kind : "video"

    implicitWidth: Theme.thumbLargeWidth
    implicitHeight: Theme.thumbLargeHeight

    Rectangle {
        id: card
        anchors.centerIn: parent
        width: thumb._audio ? Math.min(thumb.width, thumb.height) : thumb.width
        height: thumb.height
        radius: Theme.radius
        color: Theme.surfaceAlt
        border.width: 1
        border.color: Theme.border

        HoverHandler { id: hover }

        // A list's stacked sheets, peeking out above the picture.
        Rectangle {
            z: -1
            visible: thumb.stack
            anchors.horizontalCenter: parent.horizontalCenter
            y: -6
            width: parent.width - 16
            height: parent.height
            radius: card.radius
            color: Theme.border
        }
        Rectangle {
            z: -1
            visible: thumb.stack
            anchors.horizontalCenter: parent.horizontalCenter
            y: -3
            width: parent.width - 8
            height: parent.height
            radius: card.radius
            color: Theme.borderStrong
        }

        Icon {
            anchors.centerIn: parent
            visible: picture.image.status !== Image.Ready
            name: thumb._kindIcon
            size: Theme.iconLg
            color: Theme.textMuted
        }

        RoundedImage {
            id: picture
            anchors.centerIn: parent
            width: card.width - 2
            height: card.height - 2
            radius: card.radius - 1
            // revision re-runs this binding when a fetched thumbnail arrives in the cache.
            source: thumb.source.startsWith("file:") || thumb.source.startsWith("data:") ? thumb.source
                  : !thumb.source ? ""
                  : thumb.secret ? thumbnails.privateFor(thumb.source, thumbnails.revision)
                  : thumbnails.localFor(thumb.source, thumbnails.revision)
            // A song's cover is the thumbnail's middle square, as its file's cover is. Portrait video
            // thumbnails (Shorts, TikToks, Reels) fit whole between bars instead of being cut to a strip.
            fillMode: !thumb._audio && picture.image.implicitHeight > picture.image.implicitWidth
                ? Image.PreserveAspectFit : Image.PreserveAspectCrop
            sourceSize.width: thumb.pictureWidth
        }

        // A list's panel over the picture's right side: its icon and how many it holds (on a square
        // card, wide enough still for a four-digit count).
        Rectangle {
            visible: thumb.stack
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.margins: 1
            width: Math.max(Math.round(card.width * 0.36), 30)
            topRightRadius: card.radius - 1
            bottomRightRadius: card.radius - 1
            color: Theme.mediaBadge
            Accessible.ignored: true

            Column {
                anchors.centerIn: parent
                spacing: 2
                Icon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: thumb.kind === "photo" ? "photo" : "list"
                    size: Theme.iconMd
                    color: Theme.mediaBadgeText
                }
                Text {
                    textFormat: Text.PlainText
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: thumb.count > 0
                    text: thumb.count
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    font.weight: Font.DemiBold
                    font.features: { "tnum": 1 }
                    color: Theme.mediaBadgeText
                }
            }
        }

        // The corner chip: the length, or the kind's icon (and a label).
        Rectangle {
            visible: thumb.badge && !thumb.stack
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 3
            width: chip.implicitWidth + 8
            height: 15
            radius: 4
            color: Theme.mediaBadge
            Accessible.ignored: true

            Row {
                id: chip
                anchors.centerIn: parent
                spacing: 3

                Icon {
                    id: chipIcon
                    anchors.verticalCenter: parent.verticalCenter
                    visible: thumb.duration.length === 0
                    name: thumb._kindIcon
                    size: Theme.iconXs - 1
                    color: Theme.mediaBadgeText
                }
                Text {
                    textFormat: Text.PlainText
                    anchors.verticalCenter: parent.verticalCenter
                    // Never wider than the card leaves room for: a long label is cut short.
                    width: Math.min(implicitWidth, card.width - 14 - (chipIcon.visible ? chipIcon.width + chip.spacing : 0))
                    visible: text.length > 0
                    text: thumb.duration.length > 0 ? thumb.duration : thumb.label
                    elide: Text.ElideRight
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontBadge
                    font.weight: Font.DemiBold
                    font.features: { "tnum": 1 }
                    color: Theme.mediaBadgeText
                }
            }
        }

        // Play, under the pointer: a dark round button on the picture.
        Rectangle {
            anchors.centerIn: parent
            width: Math.min(30, card.height - 8)
            height: width
            radius: width / 2
            visible: opacity > 0
            opacity: thumb.playable && hover.hovered ? 1 : 0
            scale: playArea.pressed ? Theme.pressScale : playHover.hovered ? 1.08 : 1
            color: playHover.hovered ? Theme.accentFill : Theme.mediaBadge
            Behavior on opacity { NumberAnimation { duration: Theme.motionFast } }
            Behavior on scale { NumberAnimation { duration: Theme.motionMedium; easing.type: Theme.easeSpring } }
            Behavior on color { ColorAnimation { duration: Theme.motionFast } }
            // Rows play from the keyboard with Enter; this names the button for the pointer and
            // screen readers.
            Accessible.role: Accessible.Button
            Accessible.name: thumb.playText
            Accessible.onPressAction: thumb.playRequested()

            MotionIcon {
                anchors.centerIn: parent
                anchors.horizontalCenterOffset: 1
                name: "play"
                size: Theme.iconSm
                color: Theme.mediaBadgeText
                hovered: playHover.hovered
                down: playArea.pressed
            }
            HoverHandler { id: playHover }
            MouseArea {
                id: playArea
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: thumb.playRequested()
            }
        }
    }
}
