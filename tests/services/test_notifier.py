"""Desktop notifications: the window's NotificationCard shows what the notifier sends."""
from gfgmd.services.notifier import Notifier


def test_a_notification_reaches_the_card_with_its_file():
    shown: list[str] = []
    revealed: list[str] = []
    notifier = Notifier(lambda: shown.append("window"), revealed.append)
    posted: list[tuple[str, str, bool]] = []
    notifier.posted.connect(lambda title, body, has_file: posted.append((title, body, has_file)))
    notifier.notify("Download finished", "Clip (720p).mp4", r"C:\Videos\Clip (720p).mp4")
    notifier.notify("New uploads", "Channel: 2 new videos")
    assert posted == [("Download finished", "Clip (720p).mp4", True), ("New uploads", "Channel: 2 new videos", False)]
    notifier.showWindow()
    notifier.showFile()  # the latest notification has no file
    assert shown == ["window"] and revealed == []


def test_show_in_folder_shows_the_latest_file():
    revealed: list[str] = []
    notifier = Notifier(lambda: None, revealed.append)
    notifier.notify("Download finished", "Clip (720p).mp4", r"C:\Videos\Clip (720p).mp4")
    notifier.showFile()
    assert revealed == [r"C:\Videos\Clip (720p).mp4"]
