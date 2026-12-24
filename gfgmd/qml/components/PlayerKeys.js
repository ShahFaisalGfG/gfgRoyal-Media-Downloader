.pragma library

// The players' keyboard shortcuts, one set for the video player window and the audio bar: the action
// a key asks for, or "" for a key the player leaves alone. Each player does the actions it has (the
// audio bar has no fullscreen or subtitles, the video window no shuffle or repeat).
function action(key) {
    switch (key) {
    case Qt.Key_Space: case Qt.Key_K: case Qt.Key_MediaTogglePlayPause: case Qt.Key_MediaPlay: return "toggle"
    case Qt.Key_J: return "back10"
    case Qt.Key_L: return "forward10"
    case Qt.Key_Left: return "back5"
    case Qt.Key_Right: return "forward5"
    case Qt.Key_Up: return "louder"
    case Qt.Key_Down: return "quieter"
    case Qt.Key_M: return "mute"
    case Qt.Key_BracketLeft: return "slower"
    case Qt.Key_BracketRight: return "faster"
    case Qt.Key_N: case Qt.Key_MediaNext: return "next"
    case Qt.Key_P: case Qt.Key_MediaPrevious: return "previous"
    case Qt.Key_Home: return "start"
    case Qt.Key_End: return "end"
    case Qt.Key_F: return "fullscreen"
    case Qt.Key_C: return "subtitles"
    case Qt.Key_S: return "shuffle"
    case Qt.Key_R: return "repeat"
    default: return ""
    }
}

// How far a seek moves, in milliseconds, for the seek actions.
function seekStep(action) {
    return { "back10": -10000, "forward10": 10000, "back5": -5000, "forward5": 5000 }[action] || 0
}
