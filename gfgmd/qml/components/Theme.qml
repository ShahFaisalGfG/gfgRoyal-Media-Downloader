pragma Singleton
import QtQuick

// Design tokens shared by every window, following the same structure as gfgLock, CC-Gen-Ultimate,
// and gfgShield so the apps feel like one family; gfgRoyal Media Downloader carries a rose accent.
// Colors keep at least a 4.5:1 contrast ratio for body and muted text against their surfaces in
// both themes (WCAG 2.1 AA).
QtObject {
    id: theme

    // Bound by every AppWindow to appController.currentTheme.
    property bool dark: false
    // Bound by every AppWindow to appController.animations: false while Windows' Animation effects
    // setting is off, which makes every duration below 0.
    property bool motion: true

    // ── Motion ───────────────────────────────────────────────────────────────
    // Windows 11's timings (Fluent's fast, normal, and slow), so a control answers at once and only
    // eases into its new look.
    readonly property int motionFast:   motion ? 83 : 0   // hover, press, and checked colors
    readonly property int motionMedium: motion ? 167 : 0  // fades: dialogs, toasts, check marks, pages
    readonly property int motionSlow:   motion ? 250 : 0  // Smart Mode's bulb lighting up, the nav pane
    // Moves and colors settle without overshoot; a scale springs a touch past its mark and back.
    readonly property int easeOut: Easing.OutCubic
    readonly property int easeSpring: Easing.OutBack
    // A pressed button sinks in a little; a button's icon grows under the pointer and squeezes when
    // pressed, or moves its own way (iconMotions). All of it stays still while motion is off.
    readonly property real pressScale:     motion ? 0.96 : 1.0
    readonly property real iconHoverScale: motion ? 1.12 : 1.0
    readonly property real iconPressScale: motion ? 0.86 : 1.0
    readonly property real nudge:          motion ? 2 : 0
    // How an icon answers the pointer, by name (see MotionIcon.qml); any other icon grows a little.
    // "dip" moves down, "right"/"left" slide that way, "lift" moves up, "spin" turns half a turn,
    // "turn" an eighth, "quarter" a quarter, and "pulse" grows and springs back.
    readonly property var iconMotions: ({
        download: "dip", downArrow: "dip", "import": "dip",
        chevronRight: "right", next: "right", forward: "right", skip: "right", openExternal: "right",
        previous: "left", rewind: "left", back: "left", onward: "right",
        up: "lift", folder: "lift", folderOpen: "lift", chevronUp: "lift",
        sync: "spin", refresh: "spin", repeatAll: "spin", repeatOne: "spin", rotate: "spin",
        settings: "turn", repair: "turn", close: "quarter", cancel: "quarter", clear: "quarter",
        play: "pulse", pause: "pulse", stop: "pulse", bell: "pulse"
    })

    // A web page (the Browser page's) covers part of the main window: popups there need their own windows.
    property bool overWebPage: false

    // ── Surfaces ─────────────────────────────────────────────────────────────
    // Windows 11's neutral greys. On Windows 11 the window itself is Mica (ui/window_chrome.py) and
    // `background` only shows where Mica isn't available; cards, menus, and dialogs sit on it as
    // `surface`, and the page area as `layer` (a light wash over Mica, as WinUI's content area).
    readonly property color background:   dark ? "#202020" : "#f3f3f3"
    readonly property color layer:        dark ? "#4d3a3a3a" : "#80ffffff"
    readonly property color surface:      dark ? "#2b2b2b" : "#fbfbfb"
    readonly property color surfaceAlt:   dark ? "#323232" : "#f6f6f6"
    readonly property color surfaceHover: dark ? "#373737" : "#f0f0f0"
    readonly property color titleBar:     dark ? "#1c1c1c" : "#ebebeb"
    readonly property color border:       dark ? "#3d3d3d" : "#e2e2e2"
    readonly property color borderStrong: dark ? "#525252" : "#cbcbcb"
    // Windows 11's raised edge on buttons: a darker line along the bottom in the light theme, a
    // lighter one along the top in the dark theme; accent buttons take a stronger one.
    readonly property color controlEdge: dark ? "#14ffffff" : "#29000000"
    readonly property color accentEdge:  dark ? "#24ffffff" : "#66000000"
    // Outlines of text boxes, combo boxes, and switch tracks: at least 3:1 against surface and
    // surfaceHover (WCAG 1.4.11), where border is kept light for card edges and dividers.
    readonly property color inputBorder:  dark ? "#8b8b8b" : "#868686"

    // ── Text ─────────────────────────────────────────────────────────────────
    readonly property color text:      dark ? "#f3f3f3" : "#1b1b1b"
    readonly property color textMuted: dark ? "#c3c3c3" : "#5c5c5c"
    readonly property color textOnAccent: "#ffffff"

    // ── Accent and status (gfgRoyal Media Downloader rose) ───────────────────
    readonly property color accent:      dark ? "#fb7185" : "#be123c"
    readonly property color accentFill:  dark ? "#c81e4a" : "#be123c"
    readonly property color accentHover: dark ? "#a8173d" : "#9f1239"
    readonly property color accentPressed: dark ? "#8c1333" : "#881337"
    readonly property color accentSoft:  dark ? "#3b1620" : "#ffe4e6"
    // A selected row (accentSoft) under the pointer.
    readonly property color selectedHover: dark ? "#4a1b28" : "#fecdd3"
    readonly property color success:     dark ? "#4ac26b" : "#17733a"
    readonly property color successSoft: dark ? "#16301f" : "#e3f4e8"
    readonly property color danger:      dark ? "#ff6b63" : "#c62828"
    readonly property color dangerSoft:  dark ? "#3a1d1d" : "#fdecec"
    readonly property color dangerPressed: dark ? "#4d2424" : "#f9d4d4"
    // Hover and press drawn over any fill (a row, a checked button, a tinted card): a wash of the
    // text color, so a button shows its hover even on a row that is itself hovered.
    readonly property color hoverLayer:  dark ? "#17ffffff" : "#0f000000"
    readonly property color pressLayer:  dark ? "#29ffffff" : "#1f000000"
    // Scroll bars (AppScrollBar): a muted handle, stronger under the pointer and the accent while
    // dragged, over a faint track.
    readonly property color scrollHandle:      Qt.alpha(textMuted, 0.5)
    readonly property color scrollHandleHover: Qt.alpha(textMuted, 0.85)
    readonly property color scrollTrack:       hoverLayer
    readonly property color warning:    dark ? "#e0b341" : "#8a5a00"
    readonly property color warningSoft: dark ? "#332a16" : "#fbf2dd"
    readonly property color focusRing:   dark ? "#fda4af" : "#be123c"
    // The groups of the Browser's tabs, the same as on Android, and the text on them.
    readonly property list<color> tabSetColors: ["#e8629a", "#9b7bea", "#4f9cf0", "#45b483", "#e6a33a", "#e5645c"]
    readonly property color onTabSet: "#141414"
    // Smart Mode's lit bulb: a golden glass, with its edge, base, and rays in a deeper gold that
    // stands out from the warm tint (warningSoft) behind it.
    readonly property color bulbLit:     dark ? "#ffcc33" : "#f5b800"
    readonly property color bulbEdge:    dark ? "#ffe08a" : "#8a5a00"
    // The overlay shown while links or files are dragged over the window.
    readonly property color dropFill:    dark ? "#33c81e4a" : "#1abe123c"
    // Dims the window behind a dialog. Dark in both themes: a pale wash over the dark theme looks
    // like Windows fading out a frozen app.
    readonly property color scrim:       dark ? "#8c000000" : "#4d000000"
    // A media thumbnail's kind badge sits on a picture, so it is dark in both themes.
    readonly property color mediaBadge:     "#d914161b"
    readonly property color mediaBadgeText: "#ffffff"
    // The video player's text and controls sit on the picture under a dark shade, so they are
    // light in both themes; the hover, checked, and pressed fills are white washes over the video.
    readonly property color overlayText:    "#ffffff"
    readonly property color overlayAccent:  "#fda4af"
    readonly property color overlayHover:   "#26ffffff"
    readonly property color overlayChecked: "#33ffffff"
    readonly property color overlayPressed: "#40ffffff"
    // The players' stage behind the picture, which also outlines the video's captions: black in
    // both themes.
    readonly property color videoBackdrop:  "#000000"
    // The shade under the players' controls: clear at its top edge, scrimTop a third of the way
    // down, and scrimBottom at the window's edge.
    readonly property color scrimTop:       "#99000000"
    readonly property color scrimBottom:    "#cc000000"
    // A slider's unfilled track over video (AppSlider's `light`).
    readonly property color trackOnDark:    "#4dffffff"
    // Tooltips (GfgmdStyle/ToolTip.qml): a raised card in the window's own theme, as Windows 11 draws them.
    readonly property color toolTip:       dark ? "#2b303b" : "#ffffff"
    readonly property color toolTipBorder: dark ? "#4a5263" : "#c3c9d2"
    // Toasts (Toast.qml) and desktop notifications (NotificationCard.qml) use the same soft edge.
    readonly property color toolTipShadow: dark ? "#59000000" : "#1f000000"
    // The title bar's close button turns Windows red on hover in both themes.
    readonly property color closeHover:     "#c42b1c"
    readonly property color closeHoverText: "#ffffff"

    // ── Typography (pixel sizes) ─────────────────────────────────────────────
    // Windows 11's Segoe UI Variable in its optical sizes, as Windows draws its own text: Text for
    // body text, Small for captions and chips (open and sturdy at 10 to 12 px), Display for titles
    // (tighter at 18 px and up). Windows 10 has plain Segoe UI for all three, and Linux its
    // desktop's own font.
    readonly property bool _variableFont: Qt.fontFamilies().indexOf("Segoe UI Variable Text") >= 0
    readonly property bool _windows: Qt.platform.os === "windows"
    readonly property string _plainFont: _windows ? "Segoe UI" : Qt.application.font.family
    readonly property string fontFamily: _variableFont ? "Segoe UI Variable Text" : _plainFont
    readonly property string fontFamilySmall: _variableFont ? "Segoe UI Variable Small" : _plainFont
    // For a key or a code that is read letter by letter.
    readonly property string fontFamilyFixed: _windows ? "Consolas" : "monospace"
    readonly property string fontFamilyDisplay: _variableFont ? "Segoe UI Variable Display" : _plainFont
    // Windows 11's type ramp: caption 12, body 14, subtitle, title.
    readonly property int fontCaption: 12
    readonly property int fontBody: 14
    readonly property int fontSubtitle: 16
    readonly property int fontTitle: 20
    // Between the facts of one line ("3 files  •  12 MB"); utils/helpers.py has the same for Python.
    readonly property string dot: "  •  "
    // The small chip on a thumbnail (a video's length).
    readonly property int fontBadge: 10

    // ── Spacing and shape ────────────────────────────────────────────────────
    readonly property int spaceXs: 4
    readonly property int spaceSm: 8
    readonly property int spaceMd: 12
    readonly property int spaceLg: 16
    readonly property int spaceXl: 24
    // Windows 11's corners: 4 on controls, 8 on cards, dialogs, and flyouts.
    readonly property int radius: 4
    readonly property int radiusLarge: 8
    readonly property int controlHeight: 34
    // A compact button: row actions, the audio bar, chips.
    readonly property int controlCompact: 28
    readonly property int focusRingWidth: 2
    readonly property int focusRingGap: 3
    // Form labels' column, and how far a list's items sit in under their list's row.
    readonly property int labelWidth: 110
    readonly property int indent: 40

    // ── Rows and thumbnails ──────────────────────────────────────────────────
    // One rhythm for every list: a download, a video under it, a library file, and their 16:9 pictures.
    // Pictures large enough to tell videos apart at a glance, as video apps show them.
    readonly property int rowJob: 88
    readonly property int rowEntry: 79
    readonly property int rowLibrary: 88
    readonly property int thumbLargeWidth: 128
    readonly property int thumbLargeHeight: 72
    readonly property int thumbSmallWidth: 112
    // The narrowest a card in a grid gets; the cards of a row share what is left.
    readonly property int cardWidth: 200
    readonly property int thumbSmallHeight: 63

    // ── Scroll bars (AppScrollBar) ───────────────────────────────────────────
    // A handle this thin at rest and this wide under the pointer or while dragged, inside a small
    // inset, never shorter than scrollHandleMin; it fades out scrollIdle ms after the last scroll.
    readonly property int scrollBarThin: 6
    readonly property int scrollBarWidth: 10
    readonly property int scrollBarInset: 1
    readonly property int scrollHandleMin: 32
    readonly property int scrollIdle: 1000
    // The room every list and scrolling page keeps free on its right for the bar and a gap, so the bar
    // never covers a row, a card, or a button.
    readonly property int scrollLane: scrollBarWidth + 2 * scrollBarInset + spaceXs

    // ── Icon sizes (pixel sizes) ─────────────────────────────────────────────
    readonly property int iconXs: 10
    readonly property int iconSm: 12
    readonly property int iconMd: 14
    readonly property int iconLg: 16
    readonly property int iconXl: 28

    // A tooltip shown because a control took keyboard focus closes after this many ms, so it
    // can't cover the window while focus stays put. Hover tooltips stay until the pointer leaves.
    readonly property int focusTipTimeout: 5000

    // ── Icons (Segoe Fluent Icons on Windows 11, MDL2 Assets on Windows 10) ──
    readonly property bool segoeIcons: _windows
    readonly property string iconFont: Qt.fontFamilies().indexOf("Segoe Fluent Icons") >= 0
        ? "Segoe Fluent Icons" : "Segoe MDL2 Assets"
    readonly property var icons: ({
        add: "\uE710",
        remove: "\uE738",
        delete: "\uE74D",
        clear: "\uE894",
        cancel: "\uE711",
        close: "\uE8BB",
        minimize: "\uE921",
        maximize: "\uE922",
        restore: "\uE923",
        settings: "\uE713",
        info: "\uE946",
        completed: "\uE930",
        check: "\uE73E",
        error: "\uEA39",
        warning: "\uE7BA",
        refresh: "\uE72C",
        back: "\uE72B",
        onward: "\uE72A",
        sync: "\uE895",
        download: "\uE896",
        chevronDown: "\uE70D",
        chevronUp: "\uE70E",
        chevronRight: "\uE76C",
        openExternal: "\uE8A7",
        more: "\uE712",
        globe: "\uE774",
        home: "\uE80F",
        video: "\uE714",
        audio: "\uE8D6",
        menu: "\uE700",
        auto: "\uE945",
        play: "\uE768",
        pause: "\uE769",
        stop: "\uE71A",
        folder: "\uE8B7",
        file: "\uE7C3",
        grid: "\uF0E2",
        folderOpen: "\uE838",
        link: "\uE71B",
        paste: "\uE77F",
        copy: "\uE8C8",
        library: "\uE8F1",
        history: "\uE81C",
        account: "\uE77B",
        key: "\uE8D7",
        lock: "\uE72E",
        unlock: "\uE785",
        shield: "\uEA18",
        hide: "\uED1A",
        view: "\uE890",
        save: "\uE74E",
        print: "\uE749",
        newFolder: "\uE8F4",
        search: "\uE721",
        filter: "\uE71C",
        calendar: "\uE787",
        clock: "\uE823",
        bell: "\uEA8F",
        live: "\uE7C8",
        subtitles: "\uE7F0",
        repair: "\uE90F",
        speed: "\uEC4A",
        power: "\uE7E8",
        moon: "\uE708",
        up: "\uE74A",
        downArrow: "\uE74B",
        skip: "\uE893",
        import: "\uE8B5",
        list: "\uEA37",
        fullscreen: "\uE740",
        exitFullscreen: "\uE73F",
        volume: "\uE767",
        mute: "\uE74F",
        shuffle: "\uE8B1",
        repeatAll: "\uE8EE",
        repeatOne: "\uE8ED",
        previous: "\uE892",
        next: "\uE893",
        rewind: "\uEB9E",
        forward: "\uEB9D",
        lyrics: "\uE8E4",
        pin: "\uE718",
        heart: "\uEB51",
        heartFilled: "\uEB52",
        unpin: "\uE77A",
        photo: "\uE91B",
        rotate: "\uE7AD",
        zoomIn: "\uE8A3",
        zoomOut: "\uE71F",
        fitPage: "\uE9A6",
        slideshow: "\uE786"
    })

    // ── Selectable icons (bundled Fluent System Icons) ───────────────────────
    // A page tab, a Preferences section, a chosen segment, or a toggle that is on shows its icon
    // filled, and outlined otherwise (Icon's `selectable` and `selected`). Segoe Fluent Icons has no
    // filled form for most of them, so both forms come from two small fonts cut from Microsoft's Fluent
    // System Icons (MIT): assets/fonts, made by scripts/make_icon_fonts.py, the same files in every
    // gfgRoyal app. Until they load, or if they can't, these icons stay Segoe's.
    readonly property FontLoader _fluentRegular: FontLoader { source: "../../assets/fonts/FluentSystemIcons-Regular.ttf" }
    readonly property FontLoader _fluentFilled: FontLoader { source: "../../assets/fonts/FluentSystemIcons-Filled.ttf" }
    readonly property bool fluentReady: _fluentRegular.status === FontLoader.Ready && _fluentFilled.status === FontLoader.Ready
    readonly property string fluentRegular: _fluentRegular.name
    readonly property string fluentFilled: _fluentFilled.name
    // Their designs keep a margin inside the em that Segoe's fill, so they're drawn this much larger.
    readonly property real fluentScale: 1.25
    // An icon name and its glyphs, outlined and filled.
    readonly property var fluentIcons: ({
        download: ["\uF150", "\uF150"],
        library: ["\uE762", "\uE770"],
        bell: ["\uF114", "\uF114"],
        key: ["\uF4B6", "\uF4C0"],
        settings: ["\uF6A9", "\uF6B2"],
        video: ["\uF84C", "\uF864"],
        audio: ["\uE854", "\uE862"],
        globe: ["\uF45A", "\uF45E"],
        repair: ["\uEE86", "\uEE86"],
        sync: ["\uF190", "\uF190"],
        speed: ["\uED9B", "\uED9B"],
        list: ["\uECD9", "\uECD7"],
        photo: ["\uF488", "\uF48F"],
        auto: ["\uE618", "\uE625"],
        shuffle: ["\uEF36", "\uEF36"],
        repeatAll: ["\uF171", "\uF171"],
        repeatOne: ["\uEF33", "\uEF33"],
        hide: ["\uE5F5", "\uE602"],
        shield: ["\uF6BE", "\uF6C7"],
        // The rest are drawn from here on Linux only.
        add: ["\uF109", "\uF109"],
        remove: ["\uEBD0", "\uEBCA"],
        delete: ["\uF34C", "\uF34C"],
        clear: ["\uF36D", "\uF36D"],
        cancel: ["\uF369", "\uF369"],
        close: ["\uF369", "\uF369"],
        minimize: ["\uEBD0", "\uEBCA"],
        maximize: ["\uE7EB", "\uE7F9"],
        restore: ["\uEB96", "\uEB9F"],
        info: ["\uF4A3", "\uF4AA"],
        completed: ["\uF298", "\uF298"],
        check: ["\uF294", "\uF294"],
        error: ["\uF3F1", "\uF3F0"],
        warning: ["\uF869", "\uF881"],
        refresh: ["\uF13D", "\uF13D"],
        back: ["\uF15B", "\uF15B"],
        onward: ["\uF181", "\uF181"],
        chevronDown: ["\uF2A3", "\uF2A3"],
        chevronUp: ["\uF2B6", "\uF2B6"],
        chevronRight: ["\uF2B0", "\uF2B0"],
        openExternal: ["\uF582", "\uF58C"],
        more: ["\uE824", "\uE832"],
        home: ["\uF480", "\uF487"],
        menu: ["\uF560", "\uF56A"],
        play: ["\uF605", "\uF60F"],
        pause: ["\uF5A1", "\uF5AB"],
        stop: ["\uF72A", "\uF742"],
        folder: ["\uF418", "\uF41C"],
        file: ["\uF378", "\uF378"],
        grid: ["\uF462", "\uF466"],
        folderOpen: ["\uF42E", "\uF432"],
        link: ["\uF4E4", "\uF4EE"],
        paste: ["\uF2D5", "\uF2D5"],
        copy: ["\uF32B", "\uF32B"],
        history: ["\uF47E", "\uF485"],
        account: ["\uF5BD", "\uF5C7"],
        lock: ["\uE78F", "\uE79D"],
        unlock: ["\uE795", "\uE7A3"],
        view: ["\uE5F2", "\uE5FF"],
        save: ["\uF67F", "\uF689"],
        print: ["\uF62A", "\uF634"],
        newFolder: ["\uF41C", "\uF420"],
        search: ["\uF68F", "\uF699"],
        filter: ["\uF406", "\uF405"],
        calendar: ["\uE24E", "\uE262"],
        clock: ["\uF2DD", "\uF2DD"],
        live: ["\uF4F0", "\uF4FA"],
        subtitles: ["\uEBCC", "\uEBC6"],
        power: ["\uF60E", "\uF618"],
        moon: ["\uF87D", "\uF895"],
        up: ["\uF19B", "\uF19B"],
        downArrow: ["\uF148", "\uF148"],
        skip: ["\uF569", "\uF573"],
        import: ["\uF159", "\uF159"],
        fullscreen: ["\uE684", "\uE691"],
        exitFullscreen: ["\uE687", "\uE694"],
        volume: ["\uEB42", "\uEB4B"],
        mute: ["\uEB4A", "\uEB53"],
        previous: ["\uF628", "\uF632"],
        next: ["\uF569", "\uF573"],
        rewind: ["\uF674", "\uF67E"],
        forward: ["\uF3FE", "\uF3FD"],
        lyrics: ["\uF800", "\uF819"],
        pin: ["\uF601", "\uF60B"],
        heart: ["\uF479", "\uF47D"],
        heartFilled: ["\uF479", "\uF47D"],
        unpin: ["\uF603", "\uF60D"],
        rotate: ["\uF185", "\uF185"],
        zoomIn: ["\uF8C4", "\uF8DC"],
        zoomOut: ["\uF8C6", "\uF8DE"],
        fitPage: ["\uF58F", "\uF599"],
        slideshow: ["\uEB1E", "\uEB27"]
    })
}
