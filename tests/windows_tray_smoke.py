"""Opt-in Windows desktop check. Uses a real Tk window and tray, no hardware writes."""
import json
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch

import main


def exercise(directory):
    main.CONFIG_FILE = str(directory / "config.json")
    main.PREFERENCE_PROFILE_FILE = str(directory / "brightness_profile_v2.json")
    main.LEGACY_PROFILE_FILE = str(directory / "brightness_profile.json")
    app = main.App()
    app.attributes("-alpha", 0)
    app.geometry("500x700+10000+10000")
    app.check_for_updates = Mock()
    app.bm.backend = Mock()
    app.bm.backend.get_brightness.return_value = 40
    app.bm._get_screen_avg_brightness = Mock(return_value=255)
    app.bm.update_settings(interval=0.2)
    icon = app.tray.icon
    deadline = time.monotonic() + 40
    errors = []
    rounds = 0
    notifications = Mock()

    def failed(exc_type, exc, tb):
        errors.append(exc)
        app.destroy_app()

    def step():
        nonlocal rounds
        assert time.monotonic() < deadline, "Tray timeout"
        if not app.tray.ready or not app.bm.learning_context():
            app.after(25, step)
            return
        assert app.tray.icon is icon and icon.visible
        if rounds == 0:
            slider = "Min Brightness (Screen White)"
            for value in (20, 30, 40):
                app.sliders[slider][0].set(value)
                app.update_params()
                app._record_learning_sample_on_slider_release(slider)
            app.on_closing()
            app.post(app._notify, notifications)
            reads = app.bm.backend.get_brightness.call_count
            app.after(1500, verify_background, reads)
        elif rounds == 50:
            notifications.assert_called_once()
            assert app.preference_learner.sample_count() == 1
            app.on_closing()
            icon.menu.items[-1](icon)
        else:
            assert app.state() == "normal"
            app.on_closing()
            show()

    def verify_background(reads):
        notifications.assert_not_called()
        assert app.bm.backend.get_brightness.call_count > reads
        show()

    def show():
        nonlocal rounds
        assert app.state() == "withdrawn" and app.tray.hidden
        rounds += 1
        icon()  # pystray default action
        app.after(25, wait_for_show)

    def wait_for_show():
        assert time.monotonic() < deadline, "Show timeout"
        if app.tray.hidden:
            app.after(25, wait_for_show)
        else:
            app.after(25, step)

    app.report_callback_exception = failed
    app.switch_var.set(True)
    app.toggle_active()
    app.after(100, step)
    app.after(45000, app.destroy_app)
    app.mainloop()
    if errors:
        raise errors[0]
    assert rounds == 50 and app.tray.quitting.is_set() and not app.bm.thread.is_alive()
    assert json.loads(Path(main.CONFIG_FILE).read_text())["min_brightness"] == 40
    assert json.loads(Path(main.PREFERENCE_PROFILE_FILE).read_text())["version"] == 2
    print("PASS: 50 hide/show cycles, background updates, slider burst, deferred notice and Quit")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp_dir, patch("main.check_for_update") as check:
        exercise(Path(temp_dir))
        check.assert_not_called()
