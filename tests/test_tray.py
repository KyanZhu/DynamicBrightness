import unittest
from unittest.mock import Mock, patch

from core.tray import TrayController, load_icon


class TrayTests(unittest.TestCase):
    def setUp(self):
        self.window = Mock()
        self.tray = TrayController(self.window, Mock())
        self.icon = self.tray.icon = Mock()

    def test_close_before_ready_never_flashes_and_reuses_icon(self):
        self.tray.hide()
        self.window.withdraw.assert_not_called()
        self.tray._ready(self.icon)
        self.window.withdraw.assert_called_once()
        self.tray.hide()
        self.window.withdraw.assert_called_once()
        self.tray._show_clicked(self.icon, None)
        self.window.deiconify.assert_not_called()
        callback, *args = self.window.post.call_args.args
        callback(*args)
        self.window.deiconify.assert_called_once()
        self.tray.hide()
        callback(*args)
        self.window.deiconify.assert_called_once()
        self.icon.stop.assert_not_called()

    def test_old_icon_and_late_show_after_quit_are_ignored(self):
        self.tray._ready(self.icon)
        self.tray.hide()
        self.tray._show(Mock(), self.tray.generation)
        self.tray._quit_clicked(self.icon, None)
        self.tray._show(self.icon, self.tray.generation)
        self.window.deiconify.assert_not_called()
        self.window.post.assert_called_once_with(self.window.destroy_app)
        self.tray.stop()
        self.tray.stop()
        self.icon.stop.assert_called_once()

    def test_failed_setup_keeps_window_visible(self):
        self.tray.hide()
        self.tray._failed(self.icon)
        self.window.tray_unavailable.assert_called_once()
        self.window.withdraw.assert_not_called()
        self.window.deiconify.assert_not_called()

    def test_construction_failure_never_withdraws(self):
        self.tray.icon = None
        with patch("core.tray.pystray.Icon", side_effect=OSError), self.assertLogs("core.tray"):
            self.tray.hide()
        self.window.tray_unavailable.assert_called_once()
        self.window.withdraw.assert_not_called()
        self.window.deiconify.assert_not_called()

    def test_lost_icon_retries_without_opening_hidden_window(self):
        self.tray._ready(self.icon)
        self.tray.hide()
        self.tray._failed(self.icon)
        self.window.after.assert_called_with(2000, self.tray.start)
        self.window.deiconify.assert_not_called()

    def test_missing_resources_have_in_memory_fallback(self):
        with self.assertLogs("core.tray"):
            image = load_icon(("missing.png", "missing.ico"))
        self.assertIsNotNone(image.getbbox())
