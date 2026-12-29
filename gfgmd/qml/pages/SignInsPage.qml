// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

import "../components"
import "../components/ListMenu.js" as ListMenu

// Sign in to sites so their private, members-only, and age-restricted videos (and Instagram or
// Facebook posts) can download. Sign-ins stay encrypted on this PC; each download receives only
// its own site's sign-in, and only for as long as it runs.
//
// Sign in opens the site in a Browser tab, which closes once that is done. On a PC without WebView2, and for a
// site that refuses the Browser, it opens in Google Chrome or the user's default browser (in a window of its own,
// on a profile of its own); Done closes that window and saves the sign-in. The rest are under "Other ways to
// sign in".
Item {
    id: page

    // A link from a site's own lists (YouTube's Watch later, Liked videos, playlists) to read.
    signal openLink(string url)
    signal signInRequested(string siteKey)

    // Whether a site can be signed in to at all: in the Browser, or in another browser's window.
    readonly property bool canSignIn: browserController.canSignIn() || signInsController.browsers.length > 0

    function otherWays(siteKey, label) {
        methodDialog.siteKey = siteKey
        methodDialog.siteLabel = label
        methodDialog.title = "Other ways to sign in to " + label
        methodDialog.open()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.spaceXl
        spacing: Theme.spaceLg

        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: "For private and members-only videos. Sign-ins stay encrypted on this PC."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.textMuted
            wrapMode: Text.WordWrap
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spaceSm
            StyledTextField {
                id: otherSite
                Layout.fillWidth: true
                placeholderText: "Another site, such as example.com"
                accessibleName: "Another site's link or address"
                onAccepted: addButton.clicked()
            }
            AppButton {
                id: addButton
                text: "Add site"
                iconName: "add"
                onClicked: {
                    var key = signInsController.addSite(otherSite.text)
                    if (key.length > 0) otherSite.text = ""
                }
            }
        }

        ListView {
            id: view
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: signInsController.model
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            keyNavigationEnabled: true
            activeFocusOnTab: true
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: "Sites"
            // The Menu key and Shift+F10 (a context-menu request on Windows) open the current row's menu.
            ContextMenu.onRequested: function (position) {
                var index = ListMenu.rowFor(view, position)
                if (index < 0) return
                view.currentIndex = index
                var row = signInsController.model.get(index)
                if (row.siteKey !== undefined && !row.busy && !row.windowOpen) siteMenu.openFor(row, view.currentItem)
            }
            // Enter signs the current site in (again), as its main button does.
            Keys.onReturnPressed: {
                var row = signInsController.model.get(view.currentIndex)
                if (row.siteKey !== undefined && !row.busy && !row.windowOpen && page.canSignIn)
                    page.signInRequested(row.siteKey)
            }

            delegate: Rectangle {
                id: site
                required property int index
                required property string siteKey
                required property string label
                required property string status
                required property string statusText
                required property string methodText
                required property string detail
                required property bool busy
                required property bool canRefresh
                required property bool windowOpen
                required property var library

                width: view.width - Theme.scrollLane
                height: siteColumn.implicitHeight + 2 * Theme.spaceSm
                color: "transparent"
                Accessible.role: Accessible.ListItem
                Accessible.name: site.label + ", " + site.statusText
                HoverHandler { id: siteHover }
                RowBackground {
                    anchors.fill: parent
                    hovered: siteHover.hovered
                    focused: site.ListView.isCurrentItem && view.activeFocus
                }

                ColumnLayout {
                    id: siteColumn
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: Theme.spaceMd
                    anchors.rightMargin: Theme.spaceSm
                    spacing: Theme.spaceXs

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.minimumHeight: 48
                        spacing: Theme.spaceMd

                        Icon {
                            name: site.status === "ok" ? "completed" : site.status === "expired" ? "warning" : "account"
                            size: Theme.iconLg
                            color: site.status === "ok" ? Theme.success : site.status === "expired" ? Theme.warning : Theme.textMuted
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            Text {
                                textFormat: Text.PlainText
                                text: site.label
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.DemiBold
                                color: Theme.text
                            }
                            Text {
                                textFormat: Text.PlainText
                                Layout.fillWidth: true
                                text: [site.statusText, site.methodText, site.detail].filter(p => p.length > 0).join(Theme.dot)
                                font.family: Theme.fontFamilySmall
                                font.pixelSize: Theme.fontCaption
                                color: site.status === "expired" ? Theme.warning : Theme.textMuted
                                elide: Text.ElideRight
                            }
                        }
                        Spinner { running: site.busy }
                        AppButton {
                            Accessible.description: site.label
                            visible: site.windowOpen
                            kind: "ghost"
                            text: "Cancel"
                            onClicked: signInsController.cancelBrowserWindow(site.siteKey)
                        }
                        AppButton {
                            Accessible.description: site.label
                            visible: site.windowOpen
                            kind: "primary"
                            text: "Done"
                            iconName: "check"
                            onClicked: signInsController.finishBrowserWindow(site.siteKey)
                        }
                        // A disabled button shows no tooltip, so the reason sits beside it.
                        Text {
                            textFormat: Text.PlainText
                            visible: !site.busy && !site.windowOpen && !page.canSignIn
                            text: "No supported browser found"
                            font.family: Theme.fontFamilySmall
                            font.pixelSize: Theme.fontCaption
                            color: Theme.textMuted
                        }
                        AppButton {
                            Accessible.description: site.label
                            visible: !site.busy && !site.windowOpen
                            kind: site.status === "expired" ? "primary" : "secondary"
                            text: site.status === "ok" ? "Sign in again" : "Sign in"
                            iconName: "key"
                            enabled: page.canSignIn
                            toolTipText: browserController.canSignIn() || signInsController.browsers.length === 0 ? ""
                                : "In " + signInsController.browsers[0].label.replace(" (your default)", "")
                            onClicked: page.signInRequested(site.siteKey)
                        }
                        AppButton {
                            Accessible.description: site.label
                            visible: !site.busy && !site.windowOpen
                            kind: "ghost"
                            iconName: "more"
                            toolTipText: "More actions"
                            onClicked: siteMenu.openFor(site)
                        }
                    }

                    // The signed-in account's own lists, ready to download.
                    Flow {
                        Layout.fillWidth: true
                        Layout.leftMargin: Theme.iconLg + Theme.spaceMd
                        Layout.bottomMargin: Theme.spaceXs
                        visible: site.library.length > 0
                        spacing: Theme.spaceSm
                        Repeater {
                            model: site.library
                            delegate: AppButton {
                                required property var modelData
                                compact: true
                                text: modelData.label
                                iconName: "list"
                                toolTipText: "Open " + modelData.label + " to choose what to download"
                                onClicked: page.openLink(modelData.url)
                            }
                        }
                    }
                }
            }
        }
    }

    AppMenu {
        id: siteMenu
        property string siteKey: ""
        property string label: ""
        property bool signedIn: false
        property bool canRefresh: false
        function openFor(row, at) {
            siteMenu.siteKey = row.siteKey
            siteMenu.label = row.label
            siteMenu.signedIn = row.status !== "none"
            siteMenu.canRefresh = row.canRefresh
            siteMenu.openAt(at || null)
        }
        AppMenuItem { text: "Other ways to sign in"; onTriggered: page.otherWays(siteMenu.siteKey, siteMenu.label) }
        AppMenuItem {
            text: "Refresh from the browser"
            visible: siteMenu.canRefresh
            onTriggered: signInsController.refresh(siteMenu.siteKey)
        }
        AppMenuItem {
            text: "Sign out"
            visible: siteMenu.signedIn
            onTriggered: signInsController.signOut(siteMenu.siteKey)
        }
    }

    AppDialog {
        id: methodDialog
        property string siteKey: ""
        property string siteLabel: ""
        property string method: "browser"
        standardButtons: Dialog.Ok | Dialog.Cancel
        defaultButton: Dialog.Ok
        width: Math.min(page.width - 2 * Theme.spaceXl, 560)
        onOpened: {
            methodDialog.method = signInsController.browsers.length > 0 ? "browser" : "extension"
            browserBox.currentIndex = 0
        }
        onAccepted: {
            if (methodDialog.method === "browser") signInsController.openBrowserWindow(methodDialog.siteKey, browserBox.currentValue)
            else if (methodDialog.method === "firefox") signInsController.useFirefox(methodDialog.siteKey, firefoxProfile.text)
            else if (methodDialog.method === "file") cookiesDialog.open()
        }

        ColumnLayout {
            width: parent.width
            spacing: Theme.spaceMd

            AppRadioButton {
                checked: methodDialog.method === "browser"
                enabled: signInsController.browsers.length > 0
                text: "In another browser's window"
                onClicked: methodDialog.method = "browser"
            }
            RowLayout {
                Layout.leftMargin: Theme.spaceXl
                Layout.fillWidth: true
                visible: methodDialog.method === "browser"
                StyledComboBox {
                    id: browserBox
                    Layout.preferredWidth: 220
                    model: signInsController.browsers
                    accessibleName: "Browser"
                }
                Text {
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    text: "Sign in there, then click Done here."
                    font.family: Theme.fontFamilySmall
                    font.pixelSize: Theme.fontCaption
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                }
            }
            AppRadioButton {
                checked: methodDialog.method === "extension"
                text: "From your browser, with the app's extension"
                onClicked: methodDialog.method = "extension"
            }
            Text {
                textFormat: Text.PlainText
                Layout.leftMargin: Theme.spaceXl
                Layout.fillWidth: true
                visible: methodDialog.method === "extension"
                text: "While signed in there, click the extension's button and choose Sign " + methodDialog.siteLabel
                    + " in to the app." + (methodDialog.siteKey === "youtube" ? " Use a private window, or YouTube ends the sign-in." : "")
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }
            AppButton {
                Layout.leftMargin: Theme.spaceXl
                visible: methodDialog.method === "extension"
                text: "Install extension"
                iconName: "add"
                onClicked: {
                    methodDialog.close()
                    extensionDialog.open()
                }
            }
            AppRadioButton {
                checked: methodDialog.method === "firefox"
                text: "Use Firefox's sign-in on each download"
                onClicked: methodDialog.method = "firefox"
            }
            StyledTextField {
                id: firefoxProfile
                Layout.leftMargin: Theme.spaceXl
                Layout.fillWidth: true
                visible: methodDialog.method === "firefox"
                placeholderText: "Firefox profile (empty for the default)"
            }
            AppRadioButton {
                checked: methodDialog.method === "file"
                text: "Import a sign-in file from your browser"
                onClicked: methodDialog.method = "file"
            }
            Text {
                textFormat: Text.PlainText
                Layout.leftMargin: Theme.spaceXl
                Layout.fillWidth: true
                visible: methodDialog.method === "file"
                text: "A cookies.txt file saved by a browser extension."
                font.family: Theme.fontFamilySmall
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                wrapMode: Text.WordWrap
            }
        }
    }

    ExtensionDialog {
        id: extensionDialog
        width: Math.min(page.width - 2 * Theme.spaceXl, 520)
    }

    FileDialog {
        id: cookiesDialog
        currentFolder: appController.documentsFolder
        title: "Choose the sign-in file (cookies.txt)"
        nameFilters: ["Sign-in files (*.txt)", "All files (*)"]
        onAccepted: signInsController.importFile(methodDialog.siteKey, appController.localPath(selectedFile.toString()))
    }

    Connections {
        target: signInsController
        function onOfferDeleteOriginal(path) {
            deleteOriginal.path = path
            deleteOriginal.open()
        }
    }

    AppDialog {
        id: deleteOriginal
        property string path: ""
        title: "Move the sign-in file to the " + appController.trashName + "?"
        standardButtons: Dialog.Yes | Dialog.No
        defaultButton: Dialog.Yes
        width: 440
        onAccepted: signInsController.deleteOriginal(deleteOriginal.path)
        Component.onCompleted: {
            deleteOriginal.standardButton(Dialog.Yes).text = "Move to " + appController.trashName
            deleteOriginal.standardButton(Dialog.No).text = "Keep it"
        }
        Text {
            textFormat: Text.PlainText
            width: parent.width
            text: "The app keeps an encrypted copy. Anyone with the original can use your account."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }
    }
}
