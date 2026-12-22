// qmllint disable unqualified
import QtQuick
import QtQuick.Layouts
import QtMultimedia

import "PlayerKeys.js" as PlayerKeys

// The audio player along the bottom of the main window: cover, title and artist, previous, play,
// next, shuffle and repeat, the position, volume, and speed. "Lyrics and up next" expands it into the
// Now playing view (synced lyrics and the play order). Media keys work while the app has focus. A
// click anywhere on the bar, or Tab, gives it the keyboard, and the video player's shortcuts work on
// it (PlayerKeys.js), with S for shuffle and R for repeat; Esc closes the Now playing view. Its
// buttons take the keyboard by Tab only, so after a click on one, Space still plays and pauses.
// Playback resumes where a song stopped last time, unless it was near the start or the end.
Rectangle {
    id: bar

    property alias player: audio
    property bool expanded: false
    readonly property bool playing: audio.playbackState === MediaPlayer.PlayingState
    // The song's own tags first (audio downloads tag the clean title and artist), else the library's.
    readonly property string title: audio.metaData.stringValue(MediaMetaData.Title) || playerController.audioTitle
    readonly property string artist: audio.metaData.stringValue(MediaMetaData.ContributingArtist)
        || audio.metaData.stringValue(MediaMetaData.AlbumArtist) || playerController.audioArtist
    property string _path: ""
    property real _pendingSeek: 0

    function toggle() { bar.playing ? audio.pause() : audio.play() }
    function seekTo(ms) { audio.position = Math.max(0, Math.min(audio.duration, ms)) }
    function savePosition() {
        if (bar._path.length > 0 && audio.duration > 0)
            playerController.savePosition(bar._path, audio.position, audio.duration)
    }
    function load() {
        bar.savePosition()
        bar._path = playerController.audioPath
        bar._pendingSeek = playerController.resumeAt(bar._path)
        audio.source = playerController.audioUrl
        audio.play()
    }
    // Previous restarts the song when it has played a few seconds, like most players.
    function previous() {
        if (audio.position > 4000 || playerController.audioIndex === 0) bar.seekTo(0)
        else playerController.stepAudio(-1)
    }
    function next() {
        if (playerController.audioIndex + 1 < playerController.audioCount || playerController.repeat === "all")
            playerController.stepAudio(1)
    }

    visible: playerController.hasAudio
    implicitHeight: visible ? 80 : 0
    color: Theme.surface
    activeFocusOnTab: true
    Accessible.role: Accessible.Grouping
    Accessible.name: "Audio player: " + bar.title + (bar.artist ? ", " + bar.artist : "")
        + (bar.playing ? ", playing" : ", paused")

    Keys.onPressed: function (event) {
        var handled = true
        var action = PlayerKeys.action(event.key)
        switch (action) {
        case "toggle": bar.toggle(); break
        case "back10": case "forward10": case "back5": case "forward5":
            bar.seekTo(audio.position + PlayerKeys.seekStep(action)); break
        case "louder": playerController.nudgeVolume(0.05); break
        case "quieter": playerController.nudgeVolume(-0.05); break
        case "mute": playerController.setMuted(!playerController.muted); break
        case "slower": playerController.stepSpeed(-1); break
        case "faster": playerController.stepSpeed(1); break
        case "next": bar.next(); break
        case "previous": bar.previous(); break
        case "start": bar.seekTo(0); break
        case "end": bar.seekTo(audio.duration - 1000); break
        case "shuffle": playerController.setShuffle(!playerController.shuffle); break
        case "repeat": playerController.cycleRepeat(); break
        default:
            handled = event.key === Qt.Key_Escape && bar.expanded
            if (handled) bar.expanded = false
        }
        event.accepted = handled
    }

    // A click on any part of the bar gives it the keyboard; the click still reaches what is under it.
    MouseArea {
        anchors.fill: parent
        z: 2
        onPressed: function (mouse) {
            bar.forceActiveFocus(Qt.MouseFocusReason)
            mouse.accepted = false
        }
    }
    // The app's focus ring while the bar has the keyboard, drawn inside it.
    Rectangle {
        anchors.fill: parent
        anchors.margins: Theme.focusRingGap
        z: 3
        visible: bar.activeFocus
        color: "transparent"
        radius: Theme.radius
        border.width: Theme.focusRingWidth
        border.color: Theme.focusRing
    }
    // The song's details on the left and the volume and view controls on the right take the same
    // width, so the play controls sit in the middle of the bar whatever the title's length.
    readonly property real _side: Math.max(sideControls.implicitWidth,
                                           Math.min(320, (bar.width - 2 * Theme.spaceXl) * 0.3))

    Connections {
        target: playerController
        // A new song was loaded by onAudioChanged; asking for the same song again plays it.
        function onAudioRequested() {
            if (playerController.audioPath !== bar._path) bar.load()
            else if (!bar.playing) audio.play()
        }
        function onAudioChanged() {
            if (playerController.audioPath !== bar._path) {
                if (playerController.hasAudio) bar.load()
                // A stopped player keeps its file open until the source is cleared.
                else { bar.savePosition(); audio.stop(); audio.source = ""; bar._path = ""; bar.expanded = false }
            }
        }
        function onTogglePlayRequested() { if (playerController.hasAudio) bar.toggle() }
    }

    MediaPlayer {
        id: audio
        audioOutput: AudioOutput {
            volume: playerController.volume
            muted: playerController.muted
        }
        playbackRate: playerController.speed
        onPlaybackStateChanged: playerController.setAudioPlaying(bar.playing)
        onMediaStatusChanged: {
            if ((audio.mediaStatus === MediaPlayer.LoadedMedia || audio.mediaStatus === MediaPlayer.BufferedMedia)
                    && bar._pendingSeek > 0 && audio.seekable) {
                audio.position = bar._pendingSeek
                bar._pendingSeek = 0
            }
            if (audio.mediaStatus === MediaPlayer.EndOfMedia) {
                playerController.savePosition(bar._path, audio.duration, audio.duration)
                // The same file again (repeat one, or a one-song list on repeat) starts over here;
                // another song is loaded by onAudioChanged.
                if (playerController.audioEnded() && playerController.audioPath === bar._path) {
                    audio.position = 0
                    audio.play()
                }
            }
        }
        // The player's own error text is for the log; the notice says what to do instead.
        onErrorOccurred: function (error, errorString) {
            playerController.logPlaybackError(bar._path, errorString)
            appController.notice.emit("This song can't be played here. In the Library, right-click it and choose Open in another player.")
        }
    }

    Timer { interval: 5000; repeat: true; running: bar.playing; onTriggered: bar.savePosition() }

    Shortcut { sequences: ["Media Play", "Toggle Media Play/Pause"]; enabled: bar.visible; onActivated: bar.toggle() }
    Shortcut { sequence: "Media Pause"; enabled: bar.visible; onActivated: audio.pause() }
    Shortcut { sequence: "Media Next"; enabled: bar.visible; onActivated: playerController.stepAudio(1) }
    Shortcut { sequence: "Media Previous"; enabled: bar.visible; onActivated: bar.previous() }
    Shortcut { sequence: "Media Stop"; enabled: bar.visible; onActivated: audio.stop() }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.spaceXl
        anchors.rightMargin: Theme.spaceXl
        anchors.topMargin: Theme.spaceSm
        anchors.bottomMargin: Theme.spaceSm
        spacing: Theme.spaceLg

        RowLayout {
            Layout.preferredWidth: bar._side
            Layout.maximumWidth: bar._side
            Layout.alignment: Qt.AlignVCenter
            spacing: Theme.spaceMd

            Cover {
                Layout.preferredWidth: 52
                Layout.preferredHeight: 52
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: bar.title
                    elide: Text.ElideRight
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: bar.artist
                    elide: Text.ElideRight
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: Theme.textMuted
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            spacing: 2
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: Theme.spaceSm
                AppButton {
                    focusPolicy: Qt.TabFocus
                    kind: "ghost"; compact: true; iconName: "shuffle"
                    toolTipText: playerController.shuffle ? "Shuffle is on (S)" : "Shuffle (S)"
                    checkable: true
                    checked: playerController.shuffle
                    onClicked: playerController.setShuffle(!playerController.shuffle)
                }
                AppButton { focusPolicy: Qt.TabFocus; kind: "ghost"; compact: true; iconName: "previous"; toolTipText: "Previous song (P)"; onClicked: bar.previous() }
                AppButton {
                    focusPolicy: Qt.TabFocus
                    kind: "primary"
                    round: true
                    implicitHeight: 32
                    iconName: bar.playing ? "pause" : "play"
                    toolTipText: bar.playing ? "Pause (Space)" : "Play (Space)"
                    onClicked: bar.toggle()
                }
                AppButton {
                    focusPolicy: Qt.TabFocus
                    kind: "ghost"; compact: true; iconName: "next"; toolTipText: "Next song (N)"
                    enabled: playerController.audioIndex + 1 < playerController.audioCount || playerController.repeat === "all"
                    onClicked: bar.next()
                }
                AppButton {
                    focusPolicy: Qt.TabFocus
                    kind: "ghost"; compact: true
                    iconName: playerController.repeat === "one" ? "repeatOne" : "repeatAll"
                    checkable: true
                    checked: playerController.repeat !== "off"
                    toolTipText: (playerController.repeat === "one" ? "Repeating this song"
                        : playerController.repeat === "all" ? "Repeating the list" : "Repeat") + " (R)"
                    onClicked: playerController.cycleRepeat()
                }
            }
            SeekBar {
                Layout.fillWidth: true
                Layout.maximumWidth: 640
                Layout.alignment: Qt.AlignHCenter
                position: audio.position
                duration: audio.duration
                seekable: audio.seekable
                onSeek: function (ms) { bar.seekTo(ms) }
            }
        }

        Item {
            Layout.preferredWidth: bar._side
            Layout.fillHeight: true

            RowLayout {
                id: sideControls
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.spaceXs
                AppButton {
                    focusPolicy: Qt.TabFocus
                    kind: "ghost"; compact: true
                    iconName: playerController.muted || playerController.volume === 0 ? "mute" : "volume"
                    toolTipText: playerController.muted ? "Unmute (M)" : "Mute (M)"
                    onClicked: playerController.setMuted(!playerController.muted)
                }
                AppSlider {
                    Layout.preferredWidth: 90
                    from: 0
                    to: 1
                    value: playerController.muted ? 0 : playerController.volume
                    focusPolicy: Qt.TabFocus
                    Accessible.name: "Volume"
                    onMoved: {
                        playerController.setVolume(value)
                        if (playerController.muted && value > 0) playerController.setMuted(false)
                    }
                }
                AppButton {
                    focusPolicy: Qt.TabFocus
                    id: speedButton
                    kind: "ghost"; compact: true
                    text: playerController.speed + "×"
                    toolTipText: "Speed ([ slower, ] faster)"
                    onClicked: speedMenu.openAbove(speedButton)
                }
                AppButton {
                    focusPolicy: Qt.TabFocus
                    kind: "ghost"; compact: true
                    iconName: bar.expanded ? "chevronDown" : "lyrics"
                    toolTipText: bar.expanded ? "Back to the app" : "Lyrics and up next"
                    onClicked: bar.expanded = !bar.expanded
                }
                AppButton {
                    focusPolicy: Qt.TabFocus
                    kind: "ghost"; compact: true; iconName: "close"; toolTipText: "Stop and close the player"
                    onClicked: { bar.savePosition(); playerController.stopAudio() }
                }
            }
        }
    }

    // The bar's top edge, over its content.
    Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.border }

    ChoiceMenu {
        id: speedMenu
        title: "Speed"
        choices: playerController.speeds.map(function (speed) { return speed === 1 ? "Normal" : speed + "×" })
        current: playerController.speeds.indexOf(playerController.speed)
        onChosen: function (index) { playerController.setSpeed(playerController.speeds[index]) }
    }

    // The song's cover: from its tags or beside it, else its online thumbnail, else a music icon.
    component Cover: Rectangle {
        radius: Theme.radius
        color: Theme.surfaceAlt
        border.width: 1
        border.color: Theme.border
        clip: true
        Icon { anchors.centerIn: parent; name: "audio"; size: Theme.iconLg; color: Theme.textMuted; visible: art.status !== Image.Ready }
        Image {
            id: art
            anchors.fill: parent
            anchors.margins: 1
            source: playerController.audioCover.length > 0 ? playerController.audioCover
                : playerController.audioThumbnail.length > 0 ? thumbnails.localFor(playerController.audioThumbnail, thumbnails.revision) : ""
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
            sourceSize.width: 160
            Accessible.ignored: true
        }
    }
}
