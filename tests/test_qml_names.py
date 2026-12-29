"""Every controller property and slot the QML uses exists: a renamed one shows only as an empty value at run time."""

import re
from pathlib import Path

import pytest

import gfgmd

_USE = re.compile(r"\b(\w+Controller)\.(\w+)")


def _controllers() -> dict[str, type]:
    from gfgmd.controllers import (
        analyze_ctrl, app_ctrl, blockers_ctrl, browser_ctrl, extension_ctrl, history_ctrl, library_ctrl, player_ctrl,
        prefs_ctrl, queue_ctrl, search_ctrl, signins_ctrl, speed_dial_ctrl, subscriptions_ctrl, tools_ctrl, update_ctrl,
        vault_ctrl)
    return {
        "analyzeController": analyze_ctrl.AnalyzeController, "appController": app_ctrl.AppController,
        "blockersController": blockers_ctrl.BlockersController, "browserController": browser_ctrl.BrowserController,
        "extensionController": extension_ctrl.ExtensionController, "historyController": history_ctrl.HistoryController,
        "libraryController": library_ctrl.LibraryController, "playerController": player_ctrl.PlayerController,
        "prefsController": prefs_ctrl.PrefsController, "queueController": queue_ctrl.QueueController,
        "searchController": search_ctrl.SearchController, "signInsController": signins_ctrl.SignInsController,
        "speedDialController": speed_dial_ctrl.SpeedDialController,
        "subscriptionsController": subscriptions_ctrl.SubscriptionsController,
        "toolsController": tools_ctrl.ToolsController, "updateController": update_ctrl.UpdateController,
        "vaultController": vault_ctrl.VaultController,
    }


def _names(controller: type) -> set[str]:
    about = controller.staticMetaObject  # type: ignore[attr-defined]
    return ({about.property(index).name() for index in range(about.propertyCount())}
            | {about.method(index).name().toStdString() for index in range(about.methodCount())})


@pytest.mark.usefixtures("qapp")
def test_the_qml_uses_only_what_the_controllers_have() -> None:
    names = {name: _names(controller) for name, controller in _controllers().items()}
    folder = Path(gfgmd.__file__).parent / "qml"
    unknown = [f"{file.relative_to(folder)}: {owner}.{name}" for file in sorted(folder.rglob("*.qml"))
               for owner, name in _USE.findall(file.read_text(encoding="utf-8")) if name not in names[owner]]
    assert unknown == []
