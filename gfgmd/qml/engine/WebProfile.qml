import QtQuick
import QtWebEngine

// What services/webengine.py needs of a Browser's profile that only QML can reach: its scripts and its downloads.
QtObject {
    id: root

    required property WebEngineProfile profile

    signal fileOffered(Item page, string address, string kind)

    // Runs in every page and frame of the profile before their own scripts, in the page's world or in the app's.
    function put(name, code, inPage) {
        const script = WebEngine.script()
        script.name = name
        script.sourceCode = code
        script.injectionPoint = WebEngineScript.DocumentCreation
        script.worldId = inPage ? WebEngineScript.MainWorld : WebEngineScript.ApplicationWorld
        script.runsOnSubFrames = true
        root.profile.userScripts.insert(script)
    }
    function drop(name) {
        for (const script of root.profile.userScripts.find(name)) root.profile.userScripts.remove(script)
    }

    // The app's own queue saves files, so only the address is passed on.
    readonly property Connections _downloads: Connections {
        target: root.profile
        function onDownloadRequested(download) {
            root.fileOffered(download.view, String(download.url), download.mimeType)
            download.cancel()
        }
    }
}
