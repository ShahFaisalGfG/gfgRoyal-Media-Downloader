// qmllint disable unqualified
import QtQuick

// Why a link couldn't be read, with the button that helps: Sign in, Update tools, or Open in Browser,
// where the page may show what its link didn't give. Shared by Downloads and Browser.
WarningNotice {
    id: notice

    // On the Browser page, for the tab that asked; it reads the open page's link, so it doesn't offer to open it again.
    property bool inBrowser: false

    signal signInRequested(string siteKey)
    signal browserRequested(string url)

    visible: analyzeController.error.length > 0 && analyzeController.inBrowser === notice.inBrowser
        && (!notice.inBrowser || browserController.optionsHere)
    iconName: "error"
    text: analyzeController.error

    AppButton {
        visible: analyzeController.errorAction === "signin"
        compact: true
        text: "Sign in"
        iconName: "key"
        onClicked: notice.signInRequested(analyzeController.errorSite)
    }
    AppButton {
        visible: analyzeController.errorAction === "repair_tools" || analyzeController.errorAction === "update_tools"
        compact: true
        text: "Update tools"
        iconName: "repair"
        onClicked: toolsController.updateAll()
    }
    AppButton {
        visible: !notice.inBrowser && analyzeController.suggestsBrowser
        compact: true
        text: "Open in Browser"
        iconName: "globe"
        onClicked: notice.browserRequested(analyzeController.link)
    }
    AppButton {
        kind: "ghost"
        compact: true
        iconName: "close"
        toolTipText: "Dismiss"
        onClicked: analyzeController.clear()
    }
}
