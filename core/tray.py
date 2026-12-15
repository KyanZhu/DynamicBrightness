"""One Windows tray icon per session. Only the Tk thread changes window state."""
import logging
import threading

import pystray
from PIL import Image, ImageDraw

log = logging.getLogger(__name__)


def load_icon(paths):
    for path in paths:
        try:
            with Image.open(path) as image:
                return image.convert("RGBA")
        except OSError:
            log.warning("Tray image unavailable: %s", path)
    image = Image.new("RGBA", (32, 32))
    ImageDraw.Draw(image).ellipse((3, 3, 29, 29), fill="#ffc34c", outline="white")
    return image


class TrayController:
    def __init__(self, window, image):
        self.window = window
        self.image = image
        self.icon = None
        self.ready = False
        self.hidden = False
        self.pending_hide = False
        self.generation = 0
        self.quitting = threading.Event()

    def start(self):
        if self.icon is not None or self.quitting.is_set():
            return
        try:
            menu = pystray.Menu(
                pystray.MenuItem("Show", self._show_clicked, default=True),
                pystray.MenuItem("Quit", self._quit_clicked),
            )
            self.icon = pystray.Icon("DynamicBrightness", self.image, "Dynamic Brightness", menu)
            threading.Thread(target=self._run, args=(self.icon,), daemon=True).start()
        except Exception:
            log.exception("Could not start tray")
            self._failed(self.icon)

    def _run(self, icon):
        try:
            icon.run(setup=self._setup)
        except Exception:
            log.exception("Tray loop failed")
        finally:
            self.window.post(self._failed, icon)

    def _setup(self, icon):
        try:
            if icon is not self.icon or self.quitting.is_set():
                icon.stop()
                return
            icon.visible = True
            self.window.post(self._ready, icon)
        except Exception:
            log.exception("Could not display tray icon")
            self.window.post(self._failed, icon)

    def _ready(self, icon):
        if icon is self.icon and not self.quitting.is_set():
            self.ready = True
            log.info("Tray ready")
            if self.pending_hide:
                self.hide()

    def _failed(self, icon):
        if icon is not self.icon or self.quitting.is_set():
            return
        log.warning("Tray unavailable, hidden=%s", self.hidden)
        self._stop_icon()
        if self.hidden:
            # Recreate the icon, never restore the main window on an error.
            self.window.after(2000, self.start)
        elif self.pending_hide:
            self.pending_hide = False
            self.window.tray_unavailable()

    def hide(self):
        if self.quitting.is_set() or self.hidden:
            return
        if not self.ready:
            if not self.pending_hide:
                self.pending_hide = True
                self.start()
                if self.pending_hide and not self.quitting.is_set():
                    self.window.after(4000, self._check_timeout, self.icon)
            return
        self.pending_hide = False
        self.generation += 1
        self.hidden = True
        log.info("Hide to tray %d", self.generation)
        self.window.withdraw()

    def _check_timeout(self, icon):
        if self.pending_hide and not self.ready:
            self._failed(icon)

    def _show_clicked(self, icon, item):
        self.window.post(self._show, icon, self.generation)

    def _show(self, icon, generation):
        if (self.quitting.is_set() or icon is not self.icon or
                generation != self.generation or not self.hidden):
            return
        self.hidden = False
        log.info("Show from tray %d", generation)
        self.window.deiconify()
        self.window.lift()
        self.window.show_pending_notifications()

    def _quit_clicked(self, icon, item):
        if icon is self.icon:
            self.quitting.set()
            self.window.post(self.window.destroy_app)

    def _stop_icon(self):
        icon, self.icon = self.icon, None
        self.ready = False
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                log.exception("Tray stop failed")

    def stop(self):
        self.quitting.set()
        self._stop_icon()
