// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

import "components"

// Preferences, saved as they are changed, in sections listed down the side (as in gfgLock). Theme is
// previewed live and reconciled to the saved value when the window closes. showSection(name) turns to a
// section: Tools from the first-run card, Network from a page whose DNS server doesn't answer.
AppWindow {
    id: prefsWin

    width: 880
    height: 680
    minimumWidth: 720
    minimumHeight: 520
    showMaximize: false
    visible: false
    title: "Preferences"

    property string _status: ""
    property bool _failed: false
    property int _partsBefore: 0

    Timer {
        id: statusClear
        interval: 4000
        onTriggered: if (!prefsWin._failed) prefsWin._status = ""
    }
    Shortcut { sequence: "Escape"; onActivated: prefsWin.close() }

    // "Last checked 17 Nov 2026 10:42", or "" before the first check.
    function lastChecked() {
        var ms = updateController.lastCheckedMs
        return ms > 0 ? "Last checked " + new Date(ms).toLocaleString(Qt.locale(), Locale.ShortFormat) : ""
    }

    function v(key) { prefsController.revision; return prefsController.value(key) }
    function save(key, value) { var update = {}; update[key] = value; prefsController.saveSettings(update) }
    // Save a custom address, or say what is wrong with it; left empty, `box` goes back to what is in use.
    function saveAddress(save, text, box) {
        var wrong = text.trim().length > 0 ? save(text) : ""
        if (wrong) prefsToast.show(wrong)
        else if (text.trim().length === 0) box._sync()
    }
    // Not named show(): that would hide the window's own, which opens it.
    function showSection(name) { nav.currentIndex = prefsWin.sections.findIndex(section => section.name === name) }
    // The subtitle languages saved as yt-dlp patterns ("en.*" is every kind of English), as plain codes.
    function subtitleCodes() {
        if (prefsWin.v("formats.subtitles") === "none") return []
        return String(prefsWin.v("formats.subtitle_langs")).split(",").filter(part => part.length > 0)
            .map(part => part.replace(/\.\*$/, ""))
    }
    // No language picked means no subtitles; otherwise they go where Subtitle placement says.
    function saveSubtitleCodes(codes) {
        var update = {"formats.subtitles": codes.length > 0 ? prefsWin.v("formats.subtitle_placement") : "none"}
        if (codes.length > 0) update["formats.subtitle_langs"] = codes.map(code => code + ".*").join(",")
        prefsController.saveSettings(update)
    }

    readonly property var sections: [
        { name: "General", icon: "settings" },
        { name: "Downloads", icon: "download" },
        // Video and Audio hold the Smart Mode defaults, and say so in the list.
        { name: "Video", icon: "video", smart: true },
        { name: "Audio", icon: "audio", smart: true },
        { name: "Speed", icon: "speed" },
        { name: "Network", icon: "globe" },
        { name: "Subscriptions", icon: "bell" },
        { name: "Tools", icon: "repair" },
        { name: "Updates and logs", icon: "sync" }
    ]

    onClosing: appController.endPreview()
    onVisibleChanged: if (visible) toolsController.refresh()

    Connections {
        target: prefsController
        function onDnsTested(message) { if (prefsWin.visible) prefsToast.show(message) }
        function onSaveFinished(ok, message) {
            prefsWin._status = ok ? (message || "Saved.") : message
            prefsWin._failed = !ok
            statusClear.restart()
        }
        // A test that changed Parts at once points the new number out.
        function onOptimizeFinished(message) {
            optimizeResult.text = message
            if (partsBox.currentValue !== prefsWin._partsBefore) partsBox.flash()
        }
    }
    // While this window is open, the app's notices show here, else in the main window. `active` can't tell:
    // it is also true for a hidden window while the window that owns it has the keyboard.
    Connections {
        target: appController
        function onNotice(message) { if (prefsWin.visible) prefsToast.show(message) }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // Section navigation, as in gfgLock's Preferences (Up/Down to move, Tab to the content).
            // The Control holds the focus, so the ring shows only when it came from the keyboard.
            Rectangle {
                Layout.fillHeight: true
                Layout.preferredWidth: 210
                // Mica shows behind the sections, as behind the main window's navigation pane.
                color: prefsWin.mica ? "transparent" : Theme.surfaceAlt

                Control {
                    id: navBox
                    anchors.fill: parent
                    padding: Theme.spaceSm
                    focus: true
                    focusPolicy: Qt.TabFocus
                    Accessible.role: Accessible.PageTabList
                    Accessible.name: "Preference sections"
                    // The arrow keys are keyboard use too, so they bring up the ring.
                    Keys.onUpPressed: {
                        nav.decrementCurrentIndex()
                        navBox.focusReason = Qt.TabFocusReason
                        navBox.Accessible.announce(prefsWin.sections[nav.currentIndex].name)
                    }
                    Keys.onDownPressed: {
                        nav.incrementCurrentIndex()
                        navBox.focusReason = Qt.TabFocusReason
                        navBox.Accessible.announce(prefsWin.sections[nav.currentIndex].name)
                    }

                    contentItem: ListView {
                        id: nav
                        model: prefsWin.sections
                        spacing: 2
                        interactive: false

                        delegate: ItemDelegate {
                            id: navItem
                            required property var modelData
                            required property int index
                            width: ListView.view.width
                            height: 38
                            focusPolicy: Qt.NoFocus
                            hoverEnabled: true
                            highlighted: ListView.isCurrentItem
                            onClicked: {
                                nav.currentIndex = navItem.index
                                navBox.forceActiveFocus(Qt.MouseFocusReason)
                            }
                            Accessible.name: navItem.modelData.name + (navItem.modelData.smart ? ", Smart Mode defaults" : "")
                            Accessible.role: Accessible.PageTab
                            Accessible.selectable: true
                            Accessible.selected: navItem.highlighted

                            contentItem: RowLayout {
                                spacing: Theme.spaceSm
                                // In the title's color, filled for the chosen section, and answering
                                // the pointer like a button's icon.
                                MotionIcon {
                                    name: navItem.modelData.icon
                                    size: Theme.iconLg
                                    color: Theme.text
                                    selectable: true
                                    selected: navItem.highlighted
                                    hovered: navItem.hovered
                                    down: navItem.down
                                }
                                Text {
                                    textFormat: Text.PlainText
                                    Layout.fillWidth: true
                                    text: navItem.modelData.name
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontBody
                                    font.weight: navItem.highlighted ? Font.DemiBold : Font.Normal
                                    color: Theme.text
                                    elide: Text.ElideRight
                                }
                                // The Smart Mode defaults live on this page; its bulb is always lit here,
                                // as it marks the feature rather than its on or off state.
                                SmartBulb {
                                    visible: navItem.modelData.smart === true
                                    lit: true
                                    size: Theme.iconSm
                                    Layout.preferredWidth: Theme.iconSm
                                    Layout.preferredHeight: Theme.iconSm
                                }
                                Text {
                                    textFormat: Text.PlainText
                                    visible: navItem.modelData.smart === true
                                    text: "Smart Mode"
                                    font.family: Theme.fontFamilySmall
                                    font.pixelSize: Theme.fontCaption
                                    color: Theme.textMuted
                                    Accessible.ignored: true
                                }
                            }
                            // As the main window's navigation pane: the section in view and the one
                            // under the pointer fill lightly, the section in view has the accent
                            // mark, and the keyboard's ring shows on it.
                            background: Rectangle {
                                radius: Theme.radius
                                color: navItem.highlighted || navItem.hovered ? Theme.hoverLayer : "transparent"
                                border.width: Theme.focusRingWidth
                                border.color: navBox.visualFocus && navItem.highlighted ? Theme.focusRing : "transparent"
                                Behavior on color { ColorAnimation { duration: Theme.motionFast; easing.type: Theme.easeOut } }
                                Rectangle {
                                    visible: navItem.highlighted
                                    x: 0
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 3
                                    height: 16
                                    radius: 1.5
                                    color: Theme.accentFill
                                }
                            }
                        }
                    }
                }
            }

            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: nav.currentIndex

                // General
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Appearance"

                        SettingRow {
                            label: "App theme"
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                model: prefsController.options.theme
                                value: prefsController.theme
                                accessibleName: "Theme"
                                onActivated: {
                                    prefsController.saveSettings({ "theme": currentValue })
                                    appController.previewTheme(currentValue)
                                }
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Startup"

                        SettingRow {
                            label: "Start with " + appController.systemName
                            hint: "Opens in the tray."
                            AppSwitch { checked: prefsWin.v("startup.start_with_windows"); accessibleName: "Start with " + appController.systemName; onToggled: prefsWin.save("startup.start_with_windows", checked) }
                        }
                        SettingRow {
                            label: "Start in the tray"
                            AppSwitch { checked: prefsWin.v("tray.start_minimized"); accessibleName: "Start in the tray"; onToggled: prefsWin.save("tray.start_minimized", checked) }
                        }
                        SettingRow {
                            label: "Keep running in the tray when closed"
                            AppSwitch { checked: prefsWin.v("tray.close_to_tray"); accessibleName: "Close to the tray"; onToggled: prefsWin.save("tray.close_to_tray", checked) }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Notifications"

                        SettingRow {
                            label: "Notifications"
                            AppSwitch { checked: prefsWin.v("notifications.enabled"); accessibleName: "Notifications"; onToggled: prefsWin.save("notifications.enabled", checked) }
                        }
                        SettingRow {
                            label: "Offer copied links"
                            hint: "Asks to download a link when you copy it."
                            AppSwitch { checked: prefsWin.v("clipboard.watch"); accessibleName: "Offer copied links"; onToggled: prefsWin.save("clipboard.watch", checked) }
                        }
                    }
                }

                // Downloads
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Folders"

                        SettingRow {
                            label: "Videos"
                            hint: prefsController.downloadFolder
                            RowLayout {
                                spacing: Theme.spaceSm
                                AppButton { text: "Change"; iconName: "folder"; onClicked: folderDialog.choose("downloads.folder", prefsController.downloadFolder) }
                                AppButton { kind: "ghost"; iconName: "folderOpen"; toolTipText: "Open the video folder"; onClicked: appController.openPath(prefsController.downloadFolder) }
                            }
                        }
                        SettingRow {
                            label: "Audio"
                            hint: prefsController.audioFolder
                            RowLayout {
                                spacing: Theme.spaceSm
                                AppButton { text: "Change"; iconName: "folder"; onClicked: folderDialog.choose("downloads.audio_folder", prefsController.audioFolder) }
                                AppButton { kind: "ghost"; iconName: "folderOpen"; toolTipText: "Open the audio folder"; onClicked: appController.openPath(prefsController.audioFolder) }
                            }
                        }
                        SettingRow {
                            label: "Pictures"
                            hint: prefsController.photoFolder
                            RowLayout {
                                spacing: Theme.spaceSm
                                AppButton { text: "Change"; iconName: "folder"; onClicked: folderDialog.choose("downloads.photo_folder", prefsController.photoFolder) }
                                AppButton { kind: "ghost"; iconName: "folderOpen"; toolTipText: "Open the pictures folder"; onClicked: appController.openPath(prefsController.photoFolder) }
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "New downloads"

                        SettingRow {
                            label: "Smart Mode"
                            hint: "Download at once with your defaults."
                            AppSwitch { checked: prefsWin.v("downloads.smart_mode"); accessibleName: "Smart Mode"; onToggled: prefsWin.save("downloads.smart_mode", checked) }
                        }
                        SettingRow {
                            label: "Download as"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.kind; value: prefsWin.v("downloads.kind"); accessibleName: "Download as"; onActivated: prefsWin.save("downloads.kind", currentValue) }
                        }
                        SettingRow {
                            label: "A video in a playlist"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.playlistLinks; value: prefsWin.v("downloads.playlist_links"); accessibleName: "A video in a playlist"; onActivated: prefsWin.save("downloads.playlist_links", currentValue) }
                        }
                        SettingRow {
                            label: "File names"
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                model: prefsController.options.filename
                                value: prefsWin.v("downloads.filename_style")
                                accessibleName: "File names"
                                onActivated: prefsWin.save("downloads.filename_style", currentValue)
                            }
                        }
                        SettingRow {
                            label: "Save the pictures in posts"
                            AppSwitch { checked: prefsWin.v("downloads.save_photos"); accessibleName: "Save the pictures in posts"; onToggled: prefsWin.save("downloads.save_photos", checked) }
                        }
                        SettingRow {
                            label: "Record live streams from the start"
                            AppSwitch { checked: prefsWin.v("downloads.live_from_start"); accessibleName: "Record live streams from the start"; onToggled: prefsWin.save("downloads.live_from_start", checked) }
                        }
                        SettingRow {
                            label: "Cut parts at the exact times"
                            hint: "Slower: the part is converted again."
                            AppSwitch { checked: prefsWin.v("formats.exact_cut"); accessibleName: "Cut parts at the exact times"; onToggled: prefsWin.save("formats.exact_cut", checked) }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Vaults"

                        SettingRow {
                            label: "Remove originals"
                            hint: "Files you add to a vault move there."
                            AppSwitch { checked: prefsWin.v("vaults.remove_originals"); accessibleName: "Remove originals"; onToggled: prefsWin.save("vaults.remove_originals", checked) }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "When downloads finish"

                        SettingRow {
                            label: "Action"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.whenDone; value: prefsWin.v("schedule.when_done"); accessibleName: "When downloads finish"; onActivated: prefsWin.save("schedule.when_done", currentValue) }
                        }
                        SettingRow {
                            label: "Clear the list when the app closes"
                            AppSwitch {
                                checked: prefsWin.v("downloads.clear_finished_on_exit")
                                accessibleName: "Clear finished downloads when the app closes"
                                onToggled: prefsWin.save("downloads.clear_finished_on_exit", checked)
                            }
                        }
                        SettingRow {
                            label: "Keep the PC awake while downloading"
                            AppSwitch {
                                checked: prefsWin.v("downloads.keep_awake")
                                accessibleName: "Keep the PC awake while downloading"
                                onToggled: prefsWin.save("downloads.keep_awake", checked)
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "SponsorBlock (YouTube)"
                        description: "Sponsor messages the community has tagged."

                        SettingRow {
                            label: "Sponsor parts"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.sponsorblock; value: prefsWin.v("formats.sponsorblock"); accessibleName: "SponsorBlock"; onActivated: prefsWin.save("formats.sponsorblock", currentValue) }
                        }
                        Flow {
                            Layout.fillWidth: true
                            visible: prefsWin.v("formats.sponsorblock") !== "off"
                            spacing: Theme.spaceSm
                            Repeater {
                                model: prefsController.options.sponsorCategories
                                delegate: AppCheckBox {
                                    required property var modelData
                                    text: modelData.label
                                    checked: prefsWin.v("formats.sponsorblock_categories").indexOf(modelData.code) >= 0
                                    onToggled: {
                                        var list = prefsWin.v("formats.sponsorblock_categories").filter(code => code !== modelData.code)
                                        if (checked) list.push(modelData.code)
                                        if (list.length > 0) {
                                            prefsWin.save("formats.sponsorblock_categories", list)
                                        } else {
                                            checked = true
                                            prefsToast.show("Keep at least one selected.")
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // Video
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Video"
                        description: "Smart Mode uses these choices."

                        SettingRow {
                            label: "Quality"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.height; value: prefsWin.v("formats.max_height"); accessibleName: "Highest quality"; onActivated: prefsWin.save("formats.max_height", currentValue) }
                        }
                        SettingRow {
                            label: "File type"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.container; value: prefsWin.v("formats.container"); accessibleName: "File type"; onActivated: prefsWin.save("formats.container", currentValue) }
                        }
                        SettingRow {
                            label: "Subtitles"
                            fillControl: true
                            LanguagePicker {
                                Layout.fillWidth: true
                                model: prefsController.options.subtitleLanguages
                                codes: prefsWin.subtitleCodes()
                                accessibleName: "Subtitles"
                                onEdited: function (codes) { prefsWin.saveSubtitleCodes(codes) }
                            }
                        }
                        SettingRow {
                            label: "Audio tracks"
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                // "Every language" needs a video's own list, so it's offered in Download options only.
                                model: prefsController.options.audioTracks.slice(0, 2)
                                value: prefsWin.v("formats.audio_tracks") === "original" ? "original" : "languages"
                                accessibleName: "Audio tracks"
                                onActivated: prefsWin.save("formats.audio_tracks", currentValue)
                            }
                        }
                        SettingRow {
                            visible: prefsWin.v("formats.audio_tracks") !== "original"
                            label: "Extra audio languages"
                            hint: "Codes separated by commas: es, pt-BR"
                            fillControl: true
                            StyledTextField {
                                Layout.fillWidth: true
                                placeholderText: "es, fr"
                                accessibleName: "Extra audio languages"
                                text: prefsWin.v("formats.audio_langs").join(", ")
                                onEditingFinished: prefsWin.save("formats.audio_langs",
                                    text.split(",").map(code => code.trim()).filter(code => code.length > 0))
                            }
                        }
                        SettingRow {
                            label: "One file per chapter"
                            AppSwitch { checked: prefsWin.v("formats.split_chapters"); accessibleName: "One file per chapter"; onToggled: prefsWin.save("formats.split_chapters", checked) }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Advanced"

                        SettingRow {
                            label: "Compatibility"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.codec; value: prefsWin.v("formats.codec_profile"); accessibleName: "Compatibility"; onActivated: prefsWin.save("formats.codec_profile", currentValue) }
                        }
                        SettingRow {
                            label: "Subtitle placement"
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                model: prefsController.options.subtitlePlacement
                                value: prefsWin.v("formats.subtitle_placement")
                                accessibleName: "Subtitle placement"
                                onActivated: {
                                    var update = {"formats.subtitle_placement": currentValue}
                                    if (prefsWin.v("formats.subtitles") !== "none") update["formats.subtitles"] = currentValue
                                    prefsController.saveSettings(update)
                                }
                            }
                        }
                        SettingRow {
                            visible: prefsWin.v("formats.subtitle_placement") !== "embed"
                            label: "Subtitle file type"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.subtitleFormat; value: prefsWin.v("formats.subtitle_format"); accessibleName: "Subtitle file type"; onActivated: prefsWin.save("formats.subtitle_format", currentValue) }
                        }
                        SettingRow {
                            label: "Automatic captions"
                            hint: "For videos without written subtitles."
                            AppSwitch { checked: prefsWin.v("formats.auto_subtitles"); accessibleName: "Automatic captions"; onToggled: prefsWin.save("formats.auto_subtitles", checked) }
                        }
                        SettingRow {
                            label: "Save the thumbnail in the file"
                            AppSwitch { checked: prefsWin.v("formats.embed_thumbnail"); accessibleName: "Save the thumbnail in the file"; onToggled: prefsWin.save("formats.embed_thumbnail", checked) }
                        }
                        SettingRow {
                            label: "Save the details in the file"
                            AppSwitch { checked: prefsWin.v("formats.embed_metadata"); accessibleName: "Save the details in the file"; onToggled: prefsWin.save("formats.embed_metadata", checked) }
                        }
                        SettingRow {
                            label: "Save chapter marks in the file"
                            AppSwitch { checked: prefsWin.v("formats.embed_chapters"); accessibleName: "Save chapter marks in the file"; onToggled: prefsWin.save("formats.embed_chapters", checked) }
                        }
                    }
                }

                // Audio
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Audio"
                        description: "Smart Mode uses these choices."

                        SettingRow {
                            label: "Format"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.audio; value: prefsWin.v("formats.audio_format"); accessibleName: "Audio format"; onActivated: prefsWin.save("formats.audio_format", currentValue) }
                        }
                        SettingRow {
                            visible: prefsController.losslessAudio.indexOf(prefsWin.v("formats.audio_format")) < 0
                            label: "Quality"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.audioQuality; value: prefsWin.v("formats.audio_quality"); accessibleName: "Audio quality"; onActivated: prefsWin.save("formats.audio_quality", currentValue) }
                        }
                        SettingRow {
                            label: "Lyrics"
                            AppSwitch { checked: prefsWin.v("formats.lyrics"); accessibleName: "Save lyrics"; onToggled: prefsWin.save("formats.lyrics", checked) }
                        }
                        SettingRow {
                            visible: prefsWin.v("formats.lyrics")
                            label: "Look up lyrics online"
                            hint: "From LRCLIB, when a song has no captions."
                            AppSwitch { checked: prefsWin.v("formats.lyrics_online"); accessibleName: "Look up lyrics online"; onToggled: prefsWin.save("formats.lyrics_online", checked) }
                        }
                        SettingRow {
                            label: "One song per chapter"
                            AppSwitch { checked: prefsWin.v("formats.audio_split_chapters"); accessibleName: "One song per chapter"; onToggled: prefsWin.save("formats.audio_split_chapters", checked) }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Advanced"

                        SettingRow {
                            label: "Save the cover in the file"
                            AppSwitch { checked: prefsWin.v("formats.audio_embed_cover"); accessibleName: "Save the cover in the file"; onToggled: prefsWin.save("formats.audio_embed_cover", checked) }
                        }
                        SettingRow {
                            visible: prefsWin.v("formats.audio_embed_cover")
                            label: "Cover shape"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.cover; value: prefsWin.v("formats.cover"); accessibleName: "Cover shape"; onActivated: prefsWin.save("formats.cover", currentValue) }
                        }
                        SettingRow {
                            label: "Save the details in the file"
                            AppSwitch { checked: prefsWin.v("formats.audio_embed_metadata"); accessibleName: "Save the details in the file"; onToggled: prefsWin.save("formats.audio_embed_metadata", checked) }
                        }
                        SettingRow {
                            label: "Save chapter marks in the file"
                            AppSwitch { checked: prefsWin.v("formats.audio_embed_chapters"); accessibleName: "Save chapter marks in the file"; onToggled: prefsWin.save("formats.audio_embed_chapters", checked) }
                        }
                    }
                }

                // Speed
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Speed"

                        SettingRow {
                            label: "Downloads at once"
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                model: prefsController.options.concurrent
                                value: prefsWin.v("downloads.concurrent")
                                accessibleName: "Downloads at once"
                                onActivated: prefsWin.save("downloads.concurrent", currentValue)
                            }
                        }
                        SettingRow {
                            label: "Parts at once"
                            hint: "Pieces of one video downloaded together."
                            fillControl: true
                            StyledComboBox {
                                Layout.fillWidth: true
                                id: partsBox
                                model: prefsController.options.fragments
                                value: prefsWin.v("downloads.fragments")
                                accessibleName: "Parts at once"
                                onActivated: prefsWin.save("downloads.fragments", currentValue)
                            }
                        }
                        SettingRow {
                            label: "Keep the PC responsive"
                            hint: "Leaves a processor thread free for " + appController.systemName + "."
                            AppSwitch {
                                checked: prefsWin.v("downloads.keep_responsive")
                                accessibleName: "Keep the PC responsive"
                                onToggled: prefsWin.save("downloads.keep_responsive", checked)
                            }
                        }
                        SettingRow {
                            label: "Attempts"
                            hint: "0 keeps trying."
                            StyledSpinBox {
                                from: 0
                                to: 1000
                                value: prefsWin.v("downloads.max_attempts")
                                Accessible.name: "Attempts"
                                onValueModified: prefsWin.save("downloads.max_attempts", value)
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Best settings for this PC"
                        description: "Tests 4, 8, and 16 parts at once and keeps the fastest."

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm
                            StyledTextField {
                                id: optimizeLink
                                Layout.fillWidth: true
                                enabled: !prefsController.optimizing
                                placeholderText: "Link to a long video"
                                accessibleName: "Video link to test with"
                            }
                            AppButton {
                                text: prefsController.optimizing ? "Stop" : "Test"
                                iconName: prefsController.optimizing ? "stop" : "speed"
                                enabled: prefsController.optimizing || (optimizeLink.text.length > 0 && toolsController.ready)
                                toolTipText: prefsController.optimizing ? "" : "Takes a few seconds"
                                onClicked: {
                                    if (prefsController.optimizing) { prefsController.cancelOptimize(); return }
                                    prefsWin._partsBefore = partsBox.currentValue
                                    prefsController.startOptimize(optimizeLink.text)
                                }
                            }
                        }
                        ProgressBar {
                            Layout.fillWidth: true
                            visible: prefsController.optimizing
                            from: 0
                            to: 1
                            value: prefsController.optimizeProgress
                            Accessible.name: "Speed test progress"
                        }
                        Text {
                            id: optimizeResult
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            visible: text.length > 0
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                            wrapMode: Text.WordWrap
                        }
                    }
                }

                // Network
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Speed limit"

                        SettingRow {
                            label: "Speed limit (KB/s)"
                            hint: "0 is no limit."
                            StyledSpinBox {
                                from: 0
                                to: 1048576
                                stepSize: 128
                                value: prefsWin.v("network.limit_kib")
                                Accessible.name: "Speed limit in kilobytes per second"
                                onValueModified: prefsWin.save("network.limit_kib", value)
                            }
                        }
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            text: "Limits by time of day"
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontBody
                            color: Theme.text
                            wrapMode: Text.WordWrap
                        }
                        Repeater {
                            model: prefsWin.v("network.limit_windows")
                            delegate: RowLayout {
                                id: windowRow
                                required property var modelData
                                required property int index
                                Layout.fillWidth: true
                                Text {
                                    textFormat: Text.PlainText
                                    Layout.fillWidth: true
                                    text: windowRow.modelData.start + " to " + windowRow.modelData.end + ": " + windowRow.modelData.limit_kib + " kilobytes per second"
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontBody
                                    color: Theme.text
                                }
                                AppButton {
                                    kind: "ghost"
                                    compact: true
                                    iconName: "delete"
                                    toolTipText: "Remove this limit"
                                    onClicked: {
                                        var list = prefsWin.v("network.limit_windows").slice()
                                        list.splice(windowRow.index, 1)
                                        prefsWin.save("network.limit_windows", list)
                                    }
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm
                            StyledTextField { id: windowStart; Layout.preferredWidth: 80; placeholderText: "09:00"; accessibleName: "Limit from"; toolTipText: "From (24-hour time)" }
                            StyledTextField { id: windowEnd; Layout.preferredWidth: 80; placeholderText: "18:00"; accessibleName: "Limit until"; toolTipText: "Until (24-hour time); may pass midnight" }
                            StyledSpinBox { id: windowLimit; from: 16; to: 1048576; stepSize: 128; value: 512; Accessible.name: "Limit in kilobytes per second" }
                            Text {
                                textFormat: Text.PlainText
                                text: "KB/s"
                                font.family: Theme.fontFamilySmall
                                font.pixelSize: Theme.fontCaption
                                color: Theme.textMuted
                                Accessible.ignored: true
                            }
                            AppButton {
                                text: "Add"
                                iconName: "add"
                                onClicked: {
                                    var clock = /^([01]\d|2[0-3]):[0-5]\d$/
                                    if (!clock.test(windowStart.text) || !clock.test(windowEnd.text) || windowStart.text === windowEnd.text) {
                                        prefsToast.show("Type two different times, such as 09:00 and 18:00.")
                                        return
                                    }
                                    var list = prefsWin.v("network.limit_windows").slice()
                                    list.push({ "start": windowStart.text, "end": windowEnd.text, "limit_kib": windowLimit.value })
                                    prefsWin.save("network.limit_windows", list)
                                    windowStart.text = ""
                                    windowEnd.text = ""
                                }
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Connection"

                        SettingRow {
                            label: "Start downloads at"
                            hint: "24-hour time, once."
                            fillControl: true
                            StyledTextField {
                                Layout.fillWidth: true
                                text: prefsWin.v("schedule.queue_start")
                                placeholderText: "Start right away"
                                accessibleName: "Start downloads at"
                                onEditingFinished: {
                                    var value = text.trim()
                                    if (value === "" || /^([01]\d|2[0-3]):[0-5]\d$/.test(value)) prefsWin.save("schedule.queue_start", value)
                                    else prefsToast.show("Type a time such as 02:00.")
                                }
                            }
                        }
                        SettingRow {
                            label: "Proxy"
                            fillControl: true
                            StyledTextField {
                                Layout.fillWidth: true
                                text: prefsWin.v("network.proxy")
                                placeholderText: "No proxy"
                                accessibleName: "Proxy"
                                onEditingFinished: prefsWin.save("network.proxy", text.trim())
                            }
                        }
                        SettingRow {
                            label: "DNS"
                            hint: prefsWin.v("network.proxy") ? "The proxy looks sites up." : "For the Browser and downloads."
                            fillControl: true
                            enabled: !prefsWin.v("network.proxy")
                            StyledComboBox {
                                id: dnsBox
                                Layout.fillWidth: true
                                model: prefsController.options.dns
                                value: prefsWin.v("network.dns")
                                accessibleName: "DNS"
                                onActivated: {
                                    if (currentValue !== "custom") prefsWin.save("network.dns", currentValue)
                                    else if (prefsController.saveCustomDns(prefsWin.v("network.dns_custom"))) dnsAddress.forceActiveFocus()
                                }
                            }
                            AppButton {
                                text: prefsController.testingDns ? "Testing" : "Test"
                                Accessible.name: "Test the DNS server"
                                enabled: !prefsController.testingDns && prefsWin.v("network.dns") !== "auto"
                                onClicked: prefsController.testDns()
                            }
                        }
                        SettingRow {
                            label: "DNS server"
                            fillControl: true
                            visible: dnsBox.currentValue === "custom"
                            enabled: !prefsWin.v("network.proxy")
                            StyledTextField {
                                id: dnsAddress
                                Layout.fillWidth: true
                                text: prefsWin.v("network.dns_custom")
                                placeholderText: "https://dns.example/dns-query"
                                accessibleName: "DNS server's address"
                                onEditingFinished: prefsWin.saveAddress(prefsController.saveCustomDns, text, dnsBox)
                            }
                        }
                        SettingRow {
                            label: "Connect over IPv4 only"
                            hint: "For slow or failing connections."
                            AppSwitch { checked: prefsWin.v("network.force_ipv4"); accessibleName: "Connect over IPv4 only"; onToggled: prefsWin.save("network.force_ipv4", checked) }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Browser"

                        SettingRow {
                            label: "Search engine"
                            fillControl: true
                            StyledComboBox {
                                id: searchBox
                                Layout.fillWidth: true
                                model: prefsController.options.search
                                value: prefsWin.v("browser.search")
                                accessibleName: "Search engine"
                                onActivated: {
                                    if (currentValue !== "custom") prefsWin.save("browser.search", currentValue)
                                    else if (prefsController.saveCustomSearch(prefsWin.v("browser.search_custom"))) searchAddress.forceActiveFocus()
                                }
                            }
                        }
                        SettingRow {
                            label: "Search page"
                            hint: "%s stands for the words."
                            fillControl: true
                            visible: searchBox.currentValue === "custom"
                            StyledTextField {
                                id: searchAddress
                                Layout.fillWidth: true
                                text: prefsWin.v("browser.search_custom")
                                placeholderText: "https://site.example/?q=%s"
                                accessibleName: "Search page's address"
                                onEditingFinished: prefsWin.saveAddress(prefsController.saveCustomSearch, text, searchBox)
                            }
                        }
                        SettingRow {
                            label: "Block ads and trackers"
                            hint: appController.onWindows ? "With uBlock Origin Lite and Ghostery." : "With the lists of uBlock Origin and Ghostery."
                            AppSwitch { checked: prefsWin.v("browser.block_ads"); accessibleName: "Block ads and trackers"; onToggled: prefsWin.save("browser.block_ads", checked) }
                        }
                        SettingRow {
                            label: "Blocker updates"
                            hint: blockersController.versions || "Downloaded when the Browser first opens."
                            AppButton {
                                text: blockersController.updating ? "Checking" : "Check now"
                                Accessible.name: "Check for blocker updates"
                                enabled: !blockersController.updating
                                onClicked: blockersController.checkNow()
                            }
                        }
                        Repeater {
                            model: blockersController.allowedSites
                            delegate: SettingRow {
                                id: allowedSite
                                required property string modelData
                                label: allowedSite.modelData
                                hint: "Ads are allowed here."
                                AppButton {
                                    text: "Block"
                                    Accessible.name: "Block ads on " + allowedSite.modelData
                                    onClicked: blockersController.blockAgain(allowedSite.modelData)
                                }
                            }
                        }
                        SettingRow {
                            label: "Videos in pages"
                            hint: "H.264, HEVC, and AAC don't play here. They still download."
                            visible: !appController.onWindows
                        }
                        SettingRow {
                            label: "Browsing data"
                            hint: "History, sign-ins, and site data from the Browser page."
                            AppButton {
                                text: "Clear"
                                iconName: "delete"
                                Accessible.name: "Clear browsing data"
                                onClicked: clearDialog.open()
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Browser extension"

                        SettingRow {
                            label: "Chrome, Edge, Brave, Opera, and Vivaldi"
                            hint: "Sends pages and sign-ins to the app."
                            AppButton {
                                text: "Install"
                                iconName: "add"
                                Accessible.name: "Install the browser extension"
                                onClicked: extensionDialog.open()
                            }
                        }
                    }
                }

                // Subscriptions
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Subscriptions"

                        SettingRow {
                            label: "Check new subscriptions"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.interval; value: prefsWin.v("subscriptions.interval_hours"); accessibleName: "How often new subscriptions are checked"; onActivated: prefsWin.save("subscriptions.interval_hours", currentValue) }
                        }
                        SettingRow {
                            label: "Download new uploads automatically"
                            AppSwitch { checked: prefsWin.v("subscriptions.auto_download"); accessibleName: "Download new uploads automatically"; onToggled: prefsWin.save("subscriptions.auto_download", checked) }
                        }
                    }
                }

                // Tools
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Tools"
                        description: "The free programs that download and convert."

                        SettingRow {
                            label: "Source"
                            fillControl: true
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.toolSource; value: prefsWin.v("tools.source"); accessibleName: "Where the tools come from"; onActivated: prefsWin.save("tools.source", currentValue) }
                        }
                        SettingRow {
                            label: "Updates"
                            fillControl: true
                            visible: prefsWin.v("tools.source") === "managed"
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.toolChannel; value: prefsWin.v("tools.channel"); accessibleName: "Download tool updates"; onActivated: prefsWin.save("tools.channel", currentValue) }
                        }
                        SettingRow {
                            label: "Update automatically"
                            visible: prefsWin.v("tools.source") === "managed"
                            AppSwitch { checked: prefsWin.v("tools.auto_update"); accessibleName: "Update the tools automatically"; onToggled: prefsWin.save("tools.auto_update", checked) }
                        }
                        Repeater {
                            model: prefsWin.v("tools.source") === "custom" ? [["yt-dlp", "tools.ytdlp_path"], ["FFmpeg", "tools.ffmpeg_path"], ["Deno", "tools.deno_path"], ["gallery-dl", "tools.gallery_dl_path"], ["spotDL", "tools.spotdl_path"]] : []
                            delegate: SettingRow {
                                id: customRow
                                required property var modelData
                                label: customRow.modelData[0] + " program"
                                fillControl: true
                                StyledTextField {
                                    Layout.fillWidth: true
                                    text: prefsWin.v(customRow.modelData[1])
                                    placeholderText: (appController.onWindows ? "C:\\Tools\\%1.exe" : "/usr/bin/%1")
                                        .arg(customRow.modelData[0].toLowerCase())
                                    accessibleName: customRow.modelData[0] + " program file"
                                    onEditingFinished: prefsWin.save(customRow.modelData[1], text.trim())
                                }
                            }
                        }
                        Repeater {
                            model: toolsController.rows
                            delegate: RowLayout {
                                id: toolRow
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: Theme.spaceSm
                                Icon {
                                    name: toolRow.modelData.origin === "missing" ? "error" : "completed"
                                    size: Theme.iconSm
                                    color: toolRow.modelData.origin === "missing" ? Theme.danger : Theme.success
                                }
                                Text {
                                    textFormat: Text.PlainText
                                    Layout.fillWidth: true
                                    text: [toolRow.modelData.label, toolRow.modelData.version || "",
                                           ({"path": "Installed on this PC", "missing": "Not found"})[toolRow.modelData.origin] || ""]
                                        .filter(part => part.length > 0).join(Theme.dot)
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontBody
                                    color: Theme.text
                                    elide: Text.ElideRight
                                    ToolTip.text: toolRow.modelData.path
                                    ToolTip.visible: toolHover.hovered && toolRow.modelData.path.length > 0
                                    HoverHandler { id: toolHover }
                                }
                                AppButton {
                                    visible: toolRow.modelData.canRollBack
                                    kind: "ghost"
                                    text: "Previous version"
                                    onClicked: toolsController.rollBack(toolRow.modelData.name)
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm
                            visible: prefsWin.v("tools.source") === "managed"
                            // One button for the next step: Download tools, Check for updates, or
                            // Update tools once a check found newer versions (tools_ctrl.act).
                            AppButton {
                                kind: toolsController.actionPrimary ? "primary" : "secondary"
                                text: toolsController.actionText
                                iconName: toolsController.actionIcon
                                enabled: toolsController.actionEnabled
                                onClicked: toolsController.act()
                            }
                            AppButton { kind: "ghost"; iconName: "folderOpen"; toolTipText: "Open the tools folder"; onClicked: toolsController.openFolder() }
                        }
                        ProgressBar {
                            Layout.fillWidth: true
                            visible: toolsController.busy
                            from: 0
                            to: 1
                            value: Math.max(0, toolsController.progress)
                            indeterminate: toolsController.progress < 0
                            Accessible.name: "Tool download progress"
                        }
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            visible: text.length > 0
                            text: toolsController.stage
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                            wrapMode: Text.WordWrap
                        }
                        // An extra program (gallery-dl, spotDL) the app runs without, and what it adds.
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            visible: text.length > 0 && toolsController.ready && !toolsController.busy
                            text: toolsController.extrasNote
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.warning
                            wrapMode: Text.WordWrap
                        }
                    }
                }

                // Updates and logs
                PrefsPage {
                    Card {
                        Layout.fillWidth: true
                        title: "Updates"
                        description: updateController.canSelfUpdate ? "Nothing about you is sent to GitHub."
                            : "This copy can't update itself. It links to new versions."

                        SettingRow {
                            label: "Check automatically"
                            AppSwitch { checked: prefsController.autoCheckUpdates; accessibleName: "Check for updates automatically"; onToggled: prefsController.saveSettings({ "updates.auto_check": checked }) }
                        }
                        SettingRow {
                            visible: updateController.canSelfUpdate
                            label: "Install automatically"
                            hint: updateController.needsApproval ? "When you quit, after Windows asks for approval." : "When you quit."
                            AppSwitch { checked: prefsController.autoInstallUpdates; accessibleName: "Install updates automatically"; onToggled: prefsController.saveSettings({ "updates.auto_install": checked }) }
                        }
                        SettingRow {
                            label: "Update on metered connections"
                            AppSwitch { checked: prefsWin.v("updates.allow_metered"); accessibleName: "Update on metered connections"; onToggled: prefsWin.save("updates.allow_metered", checked) }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceMd
                            UpdateButton {
                                id: updateButton
                                controller: updateController
                                waitNote: "Available once your downloads finish"
                            }
                            Text {
                                textFormat: Text.PlainText
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: [updateController.message, updateButton.waitText, prefsWin.lastChecked()].filter(line => line.length > 0).join("\n")
                                font.family: Theme.fontFamilySmall
                                font.pixelSize: Theme.fontCaption
                                color: updateController.status === "error" ? Theme.danger : Theme.text
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Logging"
                        description: "Logs stay on this PC and never hold sign-ins."

                        SettingRow {
                            label: "Keep logs"
                            AppSwitch { checked: prefsWin.v("advanced.enable_logs"); accessibleName: "Save logs to a file"; onToggled: prefsWin.save("advanced.enable_logs", checked) }
                        }
                        SettingRow {
                            label: "What to log"
                            fillControl: true
                            enabled: prefsWin.v("advanced.enable_logs")
                            StyledComboBox { Layout.fillWidth: true; model: prefsController.options.logLevel; value: prefsWin.v("advanced.log_level"); accessibleName: "Log detail"; onActivated: prefsWin.save("advanced.log_level", currentValue) }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceSm
                            AppButton { text: "Open logs folder"; iconName: "folderOpen"; onClicked: prefsController.openLogsFolder() }
                            AppButton { kind: "danger"; text: "Clear logs"; iconName: "delete"; onClicked: prefsController.clearLogs() }
                            Item { Layout.fillWidth: true }
                        }
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 60
            color: Theme.surface

            Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.border }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spaceLg
                anchors.rightMargin: Theme.spaceLg
                spacing: Theme.spaceSm

                AppButton {
                    kind: "ghost"
                    text: "Reset to defaults..."
                    onClicked: resetDialog.open()
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: prefsWin._status || "Changes are saved as you make them."
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: prefsWin._failed && prefsWin._status ? Theme.danger : Theme.textMuted
                    elide: Text.ElideRight
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
                AppButton {
                    kind: "primary"
                    text: "Close"
                    onClicked: prefsWin.close()
                }
            }
        }
    }

    AppDialog {
        id: resetDialog
        title: "Reset all preferences?"
        standardButtons: Dialog.Ok | Dialog.Cancel
        defaultButton: Dialog.Cancel
        width: 420
        onAccepted: {
            prefsController.resetDefaults()
            appController.previewTheme(prefsController.theme)
        }
        Component.onCompleted: resetDialog.standardButton(Dialog.Ok).text = "Reset"
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Downloads, the Library, subscriptions, and sign-ins stay."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }

    AppDialog {
        id: clearDialog
        title: "Clear browsing data?"
        standardButtons: Dialog.Ok | Dialog.Cancel
        defaultButton: Dialog.Cancel
        width: 420
        onAccepted: browserController.clearData()
        Component.onCompleted: clearDialog.standardButton(Dialog.Ok).text = "Clear"
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "Sites opened in Browser sign you out. The Sign-ins page stays as it is."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }

    ExtensionDialog {
        id: extensionDialog
        width: Math.min(prefsWin.width - 2 * Theme.spaceXl, 520)
    }

    FolderDialog {
        id: folderDialog
        // The setting the chosen folder is saved to: the video, audio, or pictures folder.
        property string key: "downloads.folder"

        function choose(setting, folder) {
            folderDialog.key = setting
            folderDialog.currentFolder = appController.pickerFolder(folder)
            folderDialog.open()
        }

        title: folderDialog.key === "downloads.audio_folder" ? "Choose the audio folder"
             : folderDialog.key === "downloads.photo_folder" ? "Choose the pictures folder" : "Choose the video folder"
        onAccepted: {
            var path = appController.localPath(selectedFolder.toString())
            if (path.length > 0) prefsWin.save(folderDialog.key, path)
        }
    }

    // A scrolling column of cards for one section. A Flickable whose bar sits in the cards' right
    // margin (spaceLg, as wide as Theme.scrollLane), not a ScrollView: the content's width never
    // depends on whether the bar shows (a ScrollView narrows it for the bar, which can make rows
    // re-wrap and the bar show or hide again).
    component PrefsPage: Flickable {
        id: section
        default property alias cards: column.data
        contentWidth: width
        contentHeight: column.implicitHeight + 2 * Theme.spaceLg
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        FocusScroll { flickable: section }

        ColumnLayout {
            id: column
            x: Theme.spaceXl
            y: Theme.spaceLg
            width: section.width - 2 * Theme.spaceXl
            spacing: Theme.spaceLg
        }
    }

    Toast {
        id: prefsToast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 76
    }
}
