// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "MediaTime.js" as MediaTime

// Download options: a link's details and the choices for downloading it, starting from the Video
// or Audio defaults in Preferences. The everyday choices come first (quality and file type, or the
// audio format and quality; subtitles; dubbed tracks; lyrics); compatibility, where subtitles go,
// what goes inside the file, the cover's shape, and SponsorBlock fold away under Advanced. A video
// inside a playlist chooses between itself and the playlist; a playlist or channel lists its videos
// as they are read. A picture link shows its first pictures instead of the choices, and a post that
// can hold pictures offers to save them too. Several links share one set of choices.
Rectangle {
    id: panel
    Accessible.role: Accessible.Pane
    Accessible.name: "Download options"

    // "video" or "audio": the Video | Audio switch beside the link box.
    property string kind: "video"
    // The tallest the panel grows; the rest scrolls.
    property real maxHeight: 520
    // Dubbed audio languages ticked for this video (codes).
    property var pickedLangs: []
    // The subtitle languages ticked (a video's own codes, or plain language codes for a list).
    property var subtitleCodes: []
    property bool _subtitlesEdited: false
    // The highest quality asked for: a video offered only lower shows as Best, and keeps the limit.
    property int heightLimit: 0
    // Open in Browser, when the page may hold a better video than the link gave.
    property bool offerBrowser: true
    // Asked for by Download again, so what was downloaded before is downloaded all the same.
    property bool again: false
    // The file this link was saved as before, while it is there; "same" when these choices would give it again.
    readonly property var saved: panel.visible && analyzeController.hasResult && !panel.many
        ? analyzeController.savedCopy(panel.options()) : ({})
    readonly property bool haveIt: panel.saved.same === true
    // Advanced stays open or closed for the session.
    property bool advancedOpen: false

    // A Spotify link's songs are audio whatever the Video | Audio switch says.
    readonly property bool audio: panel.kind === "audio" || analyzeController.songsOnly
    readonly property bool lossless: prefsController.losslessAudio.indexOf(audioBox.currentValue) >= 0
    // A list's videos (or several links) differ, so their choices can't name one video's tracks.
    readonly property bool many: analyzeController.isPlaylist || analyzeController.linkCount > 0
    // This video's own subtitles; a list gets the common languages to pick from.
    readonly property var subtitleModel: panel.many ? prefsController.options.subtitleLanguages
                                                    : analyzeController.subtitleTracks
    readonly property bool hasSubtitles: panel.subtitleCodes.length > 0
    // Lyrics captions in the song's own language first, then the subtitle languages from Preferences.
    readonly property string lyricLangs: (analyzeController.language ? analyzeController.language + ".*," : "")
        + panel._pref("formats.subtitle_langs")
    // One video that isn't live can be downloaded in part; a typed time that can't be read is -1.
    readonly property bool canPart: !panel.many && analyzeController.duration > 0 && !analyzeController.songsOnly
        && analyzeController.liveStatus !== "is_live" && analyzeController.liveStatus !== "is_upcoming"
    readonly property real partFrom: partStart.text.trim().length > 0 ? MediaTime.parse(partStart.text) : 0
    readonly property real partTo: partEnd.text.trim().length > 0 ? MediaTime.parse(partEnd.text) : analyzeController.duration
    readonly property bool partSet: panel.canPart && (partStart.text.trim().length > 0 || partEnd.text.trim().length > 0)
    readonly property string partError: !panel.partSet ? ""
        : panel.partFrom < 0 || panel.partTo < 0 ? "Type times such as 1:30, or 1:02:30 with hours."
        : panel.partTo <= panel.partFrom ? "The part has to end after it starts." : ""

    signal closed()
    // The link was added to the queue with these choices.
    signal queued()
    signal browserRequested(string url)

    function _pref(key) { return prefsController.value(key) }

    function openSaved() {
        playerController.playFrom(panel.saved.path, [panel.saved.path])
        analyzeController.clear()
        panel.queued()
        panel.closed()
    }

    // Fill the controls from the Video and Audio defaults in Preferences.
    function reset() {
        panel.heightLimit = panel._pref("formats.max_height")
        containerBox.value = panel._pref("formats.container")
        codecBox.value = panel._pref("formats.codec_profile")
        audioBox.value = panel._pref("formats.audio_format")
        qualityBox.value = panel._pref("formats.audio_quality")
        coverBox.value = panel._pref("formats.cover")
        lyricsSwitch.checked = panel._pref("formats.lyrics")
        tracksBox.value = panel._pref("formats.audio_tracks")
        trackLangs.text = panel._pref("formats.audio_langs").join(", ")
        panel.pickedLangs = panel._pref("formats.audio_langs")
        placementBox.value = panel._pref("formats.subtitle_placement")
        subFormatBox.value = panel._pref("formats.subtitle_format")
        autoSubs.checked = panel._pref("formats.auto_subtitles")
        sponsorBox.value = panel._pref("formats.sponsorblock")
        fromStart.checked = panel._pref("downloads.live_from_start")
        exactCut.checked = panel._pref("formats.exact_cut")
        savePhotos.checked = panel._pref("downloads.save_photos")
        atOnceBox.value = 1
        vaultSwitch.checked = true
        partStart.text = ""
        partEnd.text = ""
        panel._resetEmbeds()
        panel._subtitlesEdited = false
        panel._resetSubtitles()
    }
    // Video and audio each have their own "Save in the file" and chapter defaults.
    function _resetEmbeds() {
        splitSwitch.checked = panel._pref(panel.audio ? "formats.audio_split_chapters" : "formats.split_chapters")
        embedThumb.checked = panel._pref(panel.audio ? "formats.audio_embed_cover" : "formats.embed_thumbnail")
        embedMeta.checked = panel._pref(panel.audio ? "formats.audio_embed_metadata" : "formats.embed_metadata")
        embedChapters.checked = panel._pref(panel.audio ? "formats.audio_embed_chapters" : "formats.embed_chapters")
    }
    // The languages Preferences names, ticked in this video's list (its machine-made captions only
    // when Preferences takes automatic captions), or in the common list.
    function _resetSubtitles() {
        if (panel._pref("formats.subtitles") === "none") {
            panel.subtitleCodes = []
            return
        }
        var patterns = String(panel._pref("formats.subtitle_langs")).split(",").filter(part => part.length > 0)
        var automatic = panel._pref("formats.auto_subtitles")
        panel.subtitleCodes = panel.subtitleModel
            .filter(item => (item.kind === "creator" || item.kind === "language" || automatic)
                    && patterns.some(pattern => panel._matches(pattern, item.code)))
            .map(item => item.code)
    }
    // yt-dlp's language patterns are regular expressions ("en.*").
    function _matches(pattern, code) {
        try {
            return new RegExp("^(?:" + pattern + ")$").test(code)
        } catch (error) {
            return pattern === code
        }
    }

    // The dubbed languages to keep: every one, the ticked ones, or (lists) the typed codes.
    function extraLangs() {
        var mode = tracksBox.currentValue
        if (mode === "original") return []
        var tracks = analyzeController.audioTracks
        if (tracks.length > 1) {
            var others = tracks.filter(track => !track.original).map(track => track.code)
            return mode === "all" ? others : panel.pickedLangs.filter(code => others.indexOf(code) >= 0)
        }
        return trackLangs.text.split(",").map(code => code.trim()).filter(code => code.length > 0)
    }

    function options() {
        var audio = panel.audio
        var extra = audio ? [] : panel.extraLangs()
        // Until a video's own subtitles are read, the defaults stand in for them, as with Smart Mode.
        var pending = !audio && !panel.many && !analyzeController.complete
        var codes = audio ? [] : panel.subtitleCodes
        var tracks = analyzeController.subtitleTracks
        // A video's own list names exact tracks (machine-made ones need automatic captions); a list's
        // languages are patterns each video matches with what it has.
        var languages = panel.many ? codes.map(code => code + ".*") : codes
        var automatic = panel.many ? autoSubs.checked
            : codes.some(code => tracks.some(track => track.code === code && track.kind !== "creator"))
        var chosen = {
            "kind": audio ? "audio" : "video",
            "max_height": panel.heightLimit,
            // Several audio tracks need MP4 or MKV; a WebM choice becomes MKV.
            "container": extra.length > 0 && containerBox.currentValue === "webm" ? "mkv" : containerBox.currentValue,
            "codec_profile": codecBox.currentValue,
            "audio_tracks": extra.length > 0 ? tracksBox.currentValue : "original",
            "audio_langs": extra,
            "audio_format": audioBox.currentValue,
            "audio_quality": qualityBox.currentValue,
            "cover": coverBox.currentValue,
            "lyrics": lyricsSwitch.checked,
            "subtitles": pending ? panel._pref("formats.subtitles") : codes.length > 0 ? placementBox.currentValue : "none",
            "subtitle_format": subFormatBox.currentValue,
            "subtitle_langs": audio ? panel.lyricLangs
                : languages.length > 0 ? languages.join(",") : panel._pref("formats.subtitle_langs"),
            "auto_subtitles": audio || pending ? panel._pref("formats.auto_subtitles") : automatic,
            "embed_thumbnail": embedThumb.checked,
            "embed_metadata": embedMeta.checked,
            "embed_chapters": embedChapters.checked,
            "sponsorblock": analyzeController.siteKey === "youtube" || analyzeController.linkCount > 0
                ? sponsorBox.currentValue : "off",
            "live_from_start": analyzeController.liveStatus === "is_live" && fromStart.checked,
            "section_start": panel.partSet ? partStart.text.trim() : "",
            "section_end": panel.partSet ? partEnd.text.trim() : "",
            "exact_cut": exactCut.checked,
            "split_chapters": (chaptersRow.visible || !analyzeController.complete) && !panel.partSet && splitSwitch.checked,
            "save_photos": savePhotos.checked,
            "videos_at_once": atOnceRow.visible ? atOnceBox.currentValue : 1,
            "ignore_archive": panel.again,
        }
        if (!vaultSwitch.checked) {
            chosen["vault"] = ""
            chosen["vault_pin"] = ""
        }
        return chosen
    }

    // A chapter's times as the Part fields take them.
    function pickChapter(index) {
        var chapter = analyzeController.chapters[index]
        if (!chapter) {
            partStart.text = ""
            partEnd.text = ""
            return
        }
        partStart.text = MediaTime.format(chapter.start * 1000)
        partEnd.text = MediaTime.format(chapter.end * 1000)
    }

    // What Advanced holds, in a few words, while it is folded.
    function _advancedSummary() {
        var parts = []
        // A part chosen here shows in the summary, so it isn't missed while Advanced is folded.
        if (panel.partSet) {
            parts.push(panel.partError.length > 0 ? "Part: check its times"
                : "Part " + MediaTime.format(panel.partFrom * 1000) + " to " + MediaTime.format(panel.partTo * 1000)
                  + (exactCut.checked ? ", exact cut" : ""))
        }
        if (!panel.audio) {
            parts.push(codecBox.currentText.split(" (")[0])
            if (panel.hasSubtitles) parts.push("Subtitles " + placementBox.currentText.toLowerCase())
        } else if (embedThumb.checked) {
            parts.push(coverBox.currentValue === "square" ? "Square cover" : "Cover in its own shape")
        }
        var inside = [embedThumb.checked ? (panel.audio ? "cover" : "thumbnail") : "",
                      embedMeta.checked ? "details" : "", embedChapters.checked ? "chapters" : ""]
            .filter(part => part.length > 0)
        // Each part starts with a capital, so the list's first word takes it.
        if (inside.length > 0) inside[0] = inside[0].charAt(0).toUpperCase() + inside[0].slice(1)
        parts.push(inside.length > 0 ? inside.join(", ") + " in the file" : "Nothing extra in the file")
        if (sponsorRow.visible) parts.push("SponsorBlock " + (sponsorBox.currentValue === "off" ? "off"
                                                             : sponsorBox.currentValue === "mark" ? "marks sponsors" : "cuts sponsors"))
        return parts.join("  ·  ")
    }

    implicitHeight: Math.min(column.implicitHeight + 2 * Theme.spaceLg
                             + (actions.visible ? actions.implicitHeight + Theme.spaceMd : 0), panel.maxHeight)
    radius: Theme.radiusLarge
    color: Theme.surface
    border.width: 1
    border.color: Theme.border

    onVisibleChanged: if (visible) panel.reset()
    onKindChanged: {
        panel._resetEmbeds()
        analyzeController.refreshArchived(panel.options())
    }
    // A video's subtitles arrive once it is read; Preferences' languages are ticked in its list then,
    // unless the list was already changed by hand.
    onSubtitleModelChanged: if (!panel._subtitlesEdited) panel._resetSubtitles()

    // The keys the buttons' tooltips name: Esc closes the options, Ctrl+Enter downloads. An open list
    // takes Esc first, so Esc there closes only that.
    Shortcut {
        sequence: "Escape"
        enabled: panel.visible
        onActivated: closeButton.clicked()
    }
    Shortcut {
        sequences: ["Ctrl+Return", "Ctrl+Enter"]
        enabled: panel.visible && downloadButton.enabled
        onActivated: panel.haveIt ? panel.openSaved() : downloadButton.clicked()
    }
    FocusScroll { flickable: scroller }

    // The panel scrolls inside maxHeight, so a long playlist never squeezes the queue below it; the
    // action row stays pinned below the scrolling part. A Flickable rather than a ScrollView: the
    // content's width must not depend on whether the scroll bar shows. A ScrollView narrows its content
    // for the bar, so rows that wrap taller or shorter can make the bar show or hide again. The bar
    // sits in a lane kept free on the right instead (Theme.scrollLane).
    Flickable {
        id: scroller
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: actions.visible ? actions.top : parent.bottom
        anchors.margins: Theme.spaceLg
        anchors.rightMargin: Theme.spaceXs
        anchors.bottomMargin: actions.visible ? Theme.spaceMd : Theme.spaceLg
        contentWidth: width
        contentHeight: column.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        ColumnLayout {
            id: column
            // Always the same width, whether or not the bar shows: the lane holds the bar.
            width: scroller.width - Theme.scrollLane
            spacing: Theme.spaceMd

            // The panel's name, which the tooltips and the README use, and its close button.
            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: -Theme.spaceXs
                spacing: Theme.spaceSm
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: "Download options"
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    font.weight: Font.DemiBold
                    color: Theme.textMuted
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                AppButton {
                    id: closeButton
                    kind: "ghost"
                    compact: true
                    iconName: "close"
                    toolTipText: "Close the options (Esc)"
                    onClicked: {
                        analyzeController.clear()
                        panel.closed()
                    }
                }
            }

            // Details
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spaceMd

                Thumb {
                    Layout.preferredWidth: 160
                    Layout.preferredHeight: 90
                    visible: analyzeController.linkCount === 0
                    source: analyzeController.thumbnail
                    // Follows the Video | Audio switch: audio previews the song's square cover.
                    kind: analyzeController.photos ? "photo" : panel.audio ? "audio"
                        : analyzeController.liveStatus === "is_live" || analyzeController.liveStatus === "is_upcoming"
                        ? "live" : "video"
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spaceXs
                    Text {
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        text: analyzeController.title || (analyzeController.busy ? "Reading the link..." : "")
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontSubtitle
                        font.weight: Font.DemiBold
                        color: Theme.text
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }
                    Text {
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        text: [analyzeController.uploader, analyzeController.siteLabel,
                               analyzeController.busy ? analyzeController.status : "", analyzeController.details]
                                .filter(part => part.length > 0).join("  ·  ")
                        font.family: Theme.fontFamilySmall
                        font.pixelSize: Theme.fontCaption
                        color: Theme.textMuted
                        elide: Text.ElideRight
                    }
                    RowLayout {
                        spacing: Theme.spaceSm
                        StatusBadge {
                            visible: analyzeController.liveStatus === "is_live"
                            text: "Live now"
                            iconName: "live"
                            tone: "danger"
                        }
                        StatusBadge {
                            visible: analyzeController.liveStatus === "is_upcoming"
                            text: analyzeController.startsText ? "Starts " + analyzeController.startsText : "Scheduled"
                            iconName: "clock"
                            tone: "warning"
                        }
                    }
                    RowLayout {
                        visible: panel.saved.path !== undefined
                        spacing: Theme.spaceSm
                        StatusBadge {
                            text: panel.saved.text || ""
                            iconName: "completed"
                            tone: "success"
                        }
                        AppButton {
                            visible: !panel.haveIt
                            kind: "ghost"
                            compact: true
                            text: "Open"
                            onClicked: panel.openSaved()
                        }
                    }
                    Spinner { running: analyzeController.busy; size: 24 }
                }
            }

            // A video opened inside a playlist: that video, or every video of the playlist.
            FormRow {
                Layout.fillWidth: true
                visible: analyzeController.inPlaylist
                label: "Download"
                labelWidth: Theme.labelWidth
                SegmentedChoice {
                    accessibleName: "Download this video or its whole playlist"
                    value: analyzeController.scope
                    options: [
                        {"label": "This video", "code": "video", "icon": "video"},
                        {"label": "Whole playlist", "code": "playlist", "icon": "list"}
                    ]
                    onActivated: function (code) { analyzeController.analyze(analyzeController.link, code) }
                }
            }

            // A picture link: its first pictures. They all save as they are, so there is nothing to choose.
            ColumnLayout {
                Layout.fillWidth: true
                visible: analyzeController.photos
                spacing: Theme.spaceSm

                Flow {
                    Layout.fillWidth: true
                    spacing: Theme.spaceSm
                    Repeater {
                        model: analyzeController.pictures
                        delegate: Thumb {
                            required property var modelData
                            width: 96
                            height: 72
                            source: modelData.preview
                            kind: "photo"
                            badge: false
                            Accessible.role: Accessible.Graphic
                            Accessible.name: modelData.name
                        }
                    }
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: "Saves into " + prefsController.photoFolder
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                }
            }

            // Everyday choices
            GridLayout {
                id: everyday
                Layout.fillWidth: true
                visible: analyzeController.hasResult && !analyzeController.photos
                columns: width > 760 ? 2 : 1
                // Equal columns: sized by their content, the rows (which stack their labels when narrow)
                // and the column widths would keep resizing each other.
                uniformCellWidths: true
                columnSpacing: Theme.spaceXl
                rowSpacing: Theme.spaceSm

                FormRow {
                    Layout.fillWidth: true
                    label: panel.audio ? "Audio format" : "Quality"
                    labelWidth: Theme.labelWidth
                    StyledComboBox {
                        id: heightBox
                        Layout.fillWidth: true
                        visible: !panel.audio
                        model: analyzeController.heightOptions
                        value: model.some(option => option.code === panel.heightLimit) ? panel.heightLimit : 0
                        accessibleName: "Quality"
                        onActivated: {
                            panel.heightLimit = currentValue
                            analyzeController.refreshArchived(panel.options())
                        }
                    }
                    StyledComboBox {
                        id: audioBox
                        Layout.fillWidth: true
                        visible: panel.audio
                        model: prefsController.options.audio
                        accessibleName: "Audio format"
                        onActivated: analyzeController.refreshArchived(panel.options())
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    visible: panel.audio && !panel.lossless
                    label: "Audio quality"
                    labelWidth: Theme.labelWidth
                    StyledComboBox {
                        id: qualityBox
                        Layout.fillWidth: true
                        model: prefsController.options.audioQuality
                        accessibleName: "Audio quality"
                        onActivated: analyzeController.refreshArchived(panel.options())
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    visible: panel.audio
                    label: "Lyrics"
                    labelWidth: Theme.labelWidth
                    AppSwitch {
                        id: lyricsSwitch
                        accessibleName: "Save lyrics"
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    visible: !panel.audio
                    label: "File type"
                    labelWidth: Theme.labelWidth
                    StyledComboBox {
                        id: containerBox
                        Layout.fillWidth: true
                        model: prefsController.options.container
                        accessibleName: "File type"
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    visible: !panel.audio
                    label: "Subtitles"
                    labelWidth: Theme.labelWidth
                    LanguagePicker {
                        id: subtitlesPicker
                        Layout.fillWidth: true
                        enabled: panel.subtitleModel.length > 0
                        model: panel.subtitleModel
                        codes: panel.subtitleCodes
                        emptyText: panel.subtitleModel.length > 0 ? "No subtitles"
                            : analyzeController.complete ? "This video has no subtitles" : "Reading subtitles..."
                        accessibleName: "Subtitles"
                        onEdited: function (codes) {
                            panel._subtitlesEdited = true
                            panel.subtitleCodes = codes
                        }
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    visible: !panel.audio && (analyzeController.audioTracks.length > 1 || panel.many)
                    label: "Audio tracks"
                    labelWidth: Theme.labelWidth
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spaceXs
                        StyledComboBox {
                            id: tracksBox
                            Layout.fillWidth: true
                            // "Every language" needs this video's own list, so lists get the first two.
                            model: analyzeController.audioTracks.length > 1 ? prefsController.options.audioTracks
                                : prefsController.options.audioTracks.slice(0, 2)
                            accessibleName: "Audio tracks"
                        }
                        Flow {
                            Layout.fillWidth: true
                            visible: tracksBox.currentValue === "languages" && analyzeController.audioTracks.length > 1
                            spacing: Theme.spaceSm
                            Repeater {
                                model: analyzeController.audioTracks.filter(track => !track.original)
                                delegate: AppCheckBox {
                                    required property var modelData
                                    text: modelData.label
                                    checked: panel.pickedLangs.indexOf(modelData.code) >= 0
                                    onToggled: {
                                        var picked = panel.pickedLangs.filter(code => code !== modelData.code)
                                        if (checked) picked.push(modelData.code)
                                        panel.pickedLangs = picked
                                    }
                                }
                            }
                        }
                        StyledTextField {
                            id: trackLangs
                            Layout.fillWidth: true
                            visible: tracksBox.currentValue === "languages" && analyzeController.audioTracks.length <= 1
                            placeholderText: "es, fr"
                            accessibleName: "Extra audio languages"
                            toolTipText: "Language codes separated by commas"
                        }
                        Text {
                            textFormat: Text.PlainText
                            Layout.fillWidth: true
                            visible: tracksBox.currentValue !== "original" && containerBox.currentValue === "webm"
                            text: "Saved as MKV."
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                            wrapMode: Text.WordWrap
                        }
                    }
                }
                FormRow {
                    Layout.fillWidth: true
                    visible: analyzeController.liveStatus === "is_live"
                    label: "Live stream"
                    labelWidth: Theme.labelWidth
                    AppSwitch {
                        id: fromStart
                        accessibleName: "Record from the start"
                    }
                }
                // One file per chapter: for a video with chapters, or a list, where each video uses its own.
                FormRow {
                    id: chaptersRow
                    Layout.fillWidth: true
                    visible: analyzeController.liveStatus !== "is_live" && analyzeController.liveStatus !== "is_upcoming"
                        && !analyzeController.songsOnly && (panel.many || analyzeController.chapters.length > 0)
                    label: "Chapters"
                    hint: panel.audio ? "One song per chapter" : "One file per chapter"
                    labelWidth: Theme.labelWidth
                    AppSwitch {
                        id: splitSwitch
                        enabled: !panel.partSet
                        accessibleName: panel.audio ? "Save one song per chapter" : "Save one file per chapter"
                        toolTipText: panel.partSet ? "Not with a part of the video" : "In a folder named after the video"
                    }
                }
                // A list's videos side by side, for this download only (its ⋯ menu in Downloads changes it later).
                FormRow {
                    id: atOnceRow
                    Layout.fillWidth: true
                    visible: analyzeController.isPlaylist && analyzeController.selectable && !analyzeController.songsOnly
                    label: panel.audio ? "Songs at once" : "Videos at once"
                    hint: "For this list only"
                    labelWidth: Theme.labelWidth
                    StyledComboBox {
                        id: atOnceBox
                        Layout.fillWidth: true
                        model: queueController.videosAtOnceChoices
                        accessibleName: atOnceRow.label
                    }
                }
                // The vault chosen in Vaults for new downloads; off keeps this one in the download folders.
                FormRow {
                    Layout.fillWidth: true
                    visible: vaultController.chosenName !== ""
                    label: "Save to vault"
                    hint: vaultController.chosenName
                    labelWidth: Theme.labelWidth
                    AppSwitch {
                        id: vaultSwitch
                        checked: true
                        accessibleName: "Save to the vault " + vaultController.chosenName
                    }
                }
                // A post on Instagram, X, Reddit, ...: its pictures save after its videos.
                FormRow {
                    Layout.fillWidth: true
                    visible: analyzeController.postPictures && !panel.audio
                    label: "Pictures"
                    hint: "Also save the post's pictures"
                    labelWidth: Theme.labelWidth
                    AppSwitch {
                        id: savePhotos
                        accessibleName: "Also save the post's pictures"
                        toolTipText: "Into " + prefsController.photoFolder
                    }
                }
            }

            // Advanced choices, folded away with a summary of what they are set to.
            Disclosure {
                Layout.fillWidth: true
                visible: analyzeController.hasResult && !analyzeController.photos
                expanded: panel.advancedOpen
                onExpandedChanged: panel.advancedOpen = expanded
                summary: panel._advancedSummary()

                GridLayout {
                    id: advancedGrid
                    Layout.fillWidth: true
                    columns: width > 760 ? 2 : 1
                    uniformCellWidths: true
                    columnSpacing: Theme.spaceXl
                    rowSpacing: Theme.spaceSm

                    // Only part of the video: from and to (empty means the start and the end), or a chapter.
                    FormRow {
                        Layout.fillWidth: true
                        Layout.columnSpan: advancedGrid.columns
                        visible: panel.canPart
                        label: "Part"
                        labelWidth: Theme.labelWidth
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: Theme.spaceXs
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spaceSm
                                StyledComboBox {
                                    id: chapterBox
                                    Layout.preferredWidth: 220
                                    visible: analyzeController.chapters.length > 0
                                    model: [{"label": "The whole video", "code": -1}].concat(analyzeController.chapters.map(
                                        (chapter, index) => ({"label": MediaTime.format(chapter.start * 1000) + "  " + chapter.title,
                                                              "code": index})))
                                    accessibleName: "Chapter to download"
                                    onActivated: panel.pickChapter(currentValue)
                                }
                                StyledTextField {
                                    id: partStart
                                    Layout.preferredWidth: 96
                                    placeholderText: "0:00"
                                    accessibleName: "Part from"
                                    errorText: panel.partFrom < 0 ? " " : ""
                                }
                                Text {
                                    textFormat: Text.PlainText
                                    text: "to"
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fontBody
                                    color: Theme.textMuted
                                    Accessible.ignored: true
                                }
                                StyledTextField {
                                    id: partEnd
                                    Layout.preferredWidth: 96
                                    placeholderText: MediaTime.format(analyzeController.duration * 1000)
                                    accessibleName: "Part until"
                                    errorText: panel.partTo < 0 ? " " : ""
                                }
                                AppButton {
                                    kind: "ghost"
                                    compact: true
                                    visible: panel.partSet
                                    text: "Whole video"
                                    onClicked: {
                                        partStart.text = ""
                                        partEnd.text = ""
                                        chapterBox.currentIndex = 0
                                    }
                                }
                                Item { Layout.fillWidth: true }
                            }
                            Text {
                                textFormat: Text.PlainText
                                Layout.fillWidth: true
                                visible: panel.partError.length > 0
                                text: panel.partError
                                font.family: Theme.fontFamilySmall
                                font.pixelSize: Theme.fontCaption
                                color: Theme.danger
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                    FormRow {
                        Layout.fillWidth: true
                        visible: panel.partSet
                        label: "Exact cut"
                        labelWidth: Theme.labelWidth
                        AppSwitch {
                            id: exactCut
                            accessibleName: "Cut the part at the exact times"
                            toolTipText: "Slower: the part is converted again"
                        }
                    }
                    FormRow {
                        Layout.fillWidth: true
                        visible: !panel.audio
                        label: "Compatibility"
                        labelWidth: Theme.labelWidth
                        StyledComboBox {
                            id: codecBox
                            Layout.fillWidth: true
                            model: prefsController.options.codec
                            accessibleName: "Compatibility"
                        }
                    }
                    FormRow {
                        Layout.fillWidth: true
                        visible: !panel.audio && panel.hasSubtitles
                        label: "Subtitle placement"
                        labelWidth: Theme.labelWidth
                        StyledComboBox {
                            id: placementBox
                            Layout.fillWidth: true
                            model: prefsController.options.subtitlePlacement
                            accessibleName: "Subtitle placement"
                        }
                    }
                    FormRow {
                        Layout.fillWidth: true
                        visible: !panel.audio && panel.hasSubtitles && placementBox.currentValue !== "embed"
                        label: "Subtitle file type"
                        labelWidth: Theme.labelWidth
                        StyledComboBox {
                            id: subFormatBox
                            Layout.fillWidth: true
                            model: prefsController.options.subtitleFormat
                            accessibleName: "Subtitle file type"
                        }
                    }
                    FormRow {
                        Layout.fillWidth: true
                        visible: !panel.audio && panel.many && panel.hasSubtitles
                        label: "Automatic captions"
                        labelWidth: Theme.labelWidth
                        AppSwitch {
                            id: autoSubs
                            accessibleName: "Use automatic captions"
                            toolTipText: "For videos without written subtitles"
                        }
                    }
                    FormRow {
                        Layout.fillWidth: true
                        visible: panel.audio && embedThumb.checked
                        label: "Cover shape"
                        labelWidth: Theme.labelWidth
                        StyledComboBox {
                            id: coverBox
                            Layout.fillWidth: true
                            model: prefsController.options.cover
                            accessibleName: "Cover shape"
                        }
                    }
                    FormRow {
                        Layout.fillWidth: true
                        label: "Save in the file"
                        labelWidth: Theme.labelWidth
                        RowLayout {
                            spacing: Theme.spaceLg
                            AppCheckBox { id: embedThumb; text: panel.audio ? "Cover" : "Thumbnail" }
                            AppCheckBox { id: embedMeta; text: "Details"; toolTipText: "Title, uploader, date, and description" }
                            AppCheckBox { id: embedChapters; text: "Chapters" }
                        }
                    }
                    FormRow {
                        id: sponsorRow
                        Layout.fillWidth: true
                        visible: analyzeController.siteKey === "youtube" || analyzeController.linkCount > 0
                        label: "SponsorBlock"
                        labelWidth: Theme.labelWidth
                        StyledComboBox {
                            id: sponsorBox
                            Layout.fillWidth: true
                            model: prefsController.options.sponsorblock
                            accessibleName: "SponsorBlock"
                            toolTipText: "Sponsor messages the community has tagged"
                        }
                    }
                }
            }

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                visible: analyzeController.liveStatus === "is_upcoming"
                text: "Recording starts when the stream does."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                visible: text.length > 0
                text: analyzeController.songsOnly
                    ? "Downloaded from YouTube, matched by title, artist, and length. " + analyzeController.listNote
                    : ""
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }

            EntryList {
                Layout.fillWidth: true
                visible: analyzeController.isPlaylist && analyzeController.selectable
                model: analyzeController.entries
                kind: analyzeController.songsOnly ? "audio" : "video"
            }

            Text {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                visible: analyzeController.isPlaylist && !analyzeController.selectable
                // A channel's tabs, or a signed-in account's own playlists: lists of lists.
                text: "Each playlist downloads into its own folder."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }
        }
    }

    RowLayout {
        id: actions
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: Theme.spaceLg
        visible: analyzeController.hasResult
        spacing: Theme.spaceSm

        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            visible: !analyzeController.ready
            text: "Listing the videos..."
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.textMuted
            elide: Text.ElideRight
        }
        Item { Layout.fillWidth: true; visible: analyzeController.ready }
        AppButton {
            visible: panel.offerBrowser && analyzeController.suggestsBrowser
            text: "Open in Browser"
            iconName: "globe"
            toolTipText: "The page may have a higher quality"
            onClicked: panel.browserRequested(analyzeController.link)
        }
        AppButton {
            visible: panel.haveIt
            kind: "primary"
            text: "Open"
            iconName: "play"
            onClicked: panel.openSaved()
        }
        AppButton {
            id: downloadButton
            kind: panel.haveIt ? "secondary" : "primary"
            enabled: analyzeController.ready
            text: analyzeController.liveStatus === "is_upcoming" ? "Wait and record"
                : analyzeController.liveStatus === "is_live" ? "Record" : panel.haveIt ? "Download again" : "Download"
            iconName: analyzeController.liveStatus ? "live" : "download"
            onClicked: if (analyzeController.addToQueue(Object.assign(panel.options(), {"ignore_archive": panel.again || panel.haveIt}))) {
                panel.queued()
                panel.closed()
            }
        }
    }
}
