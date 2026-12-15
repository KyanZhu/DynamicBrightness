import json
import logging
import os
import sys
import threading
import webbrowser
from datetime import datetime
from logging.handlers import RotatingFileHandler
from queue import Empty, SimpleQueue
from tkinter import messagebox

import customtkinter as ctk

from brightness_manager import BrightnessManager
from core.brightness_logic import compute_target_brightness
from core.preference_learning import PreferenceLearner
from core.storage import write_json
from core.tray import TrayController, load_icon
from core.update_checker import check_for_update, download_update

ctk.set_appearance_mode("System")  # Modes: "System" (standard), "Dark", "Light"
ctk.set_default_color_theme("blue")  # Themes: "blue" (standard), "green", "dark-blue"

APP_VERSION = "1.1.1"
DEFAULT_PREFERENCE_LEARNING_ENABLED = True

APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
RESOURCE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
LEGACY_PROFILE_FILE = os.path.join(APP_DIR, "brightness_profile.json")
PREFERENCE_PROFILE_FILE = os.path.join(APP_DIR, "brightness_profile_v2.json")
ICON_ICO = os.path.join(RESOURCE_DIR, "assets", "app_icon.ico")
ICON_PNG = os.path.join(RESOURCE_DIR, "assets", "tray_icon.png")
SUPPORT_URL = "https://github.com/KyanZhu/DynamicBrightness#support"
RELEASES_URL = "https://github.com/KyanZhu/DynamicBrightness/releases"

class App(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Dynamic Screen Brightness")
        self.geometry("500x700")
        self.minsize(500, 700)
        self._set_window_icon()
        
        # 配置网格布局权重
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=0) # Title
        self.grid_rowconfigure(1, weight=0) # Status
        self.grid_rowconfigure(2, weight=1) # Settings

        # 加载配置
        self.config = self.load_config()
        self._last_learning_slider_values = None

        # 初始化管理器
        self.preference_learner = PreferenceLearner(storage_path=PREFERENCE_PROFILE_FILE)
        self.preference_learner.load(legacy_path=LEGACY_PROFILE_FILE)
        self._learning_timer = None
        self._pending_sample = None
        self.bm = BrightnessManager(
            on_status_change=self.on_bm_update,
            preference_learner=self.preference_learner,
        )
        # 设置初始显示器
        self.bm.monitor_index = self.config.get("monitor_index", 1)
        
        # 应用加载的配置到 bm
        self.bm.update_settings(
            min_b=self.config.get("min_brightness", 10),
            max_b=self.config.get("max_brightness", 100),
            sensitivity=self.config.get("sensitivity", 0.5),
            interval=self.config.get("update_interval", 0.7),
            threshold=self.config.get("threshold", 5)
        )
        self.bm.set_low_power_mode(self.config.get("low_power_mode", False))
        self.bm.set_preference_learning_enabled(
            self.config.get("preference_learning", DEFAULT_PREFERENCE_LEARNING_ENABLED)
        )
        
        self.create_widgets()
        self._remember_learning_slider_values()
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self._closed = False
        self._events = SimpleQueue()
        self._notifications = []
        self.tray = TrayController(self, load_icon((ICON_PNG, ICON_ICO)))
        self.tray.start()
        self._poll_id = self.after(75, self._drain_events)
        self._update_id = self.after(1500, self._startup_check)

    def _set_window_icon(self):
        if os.path.exists(ICON_ICO):
            try:
                self.iconbitmap(ICON_ICO)
            except Exception as e:
                print(f"Failed to set window icon: {e}")

    def post(self, callback, *args):
        # Workers never call Tk, even to schedule callbacks.
        self._events.put((callback, args))

    def _drain_events(self):
        self._poll_id = None
        while not self._closed:
            if self.tray.quitting.is_set():
                self.destroy_app()
                return
            try:
                callback, args = self._events.get_nowait()
            except Empty:
                break
            try:
                callback(*args)
            except Exception:
                logging.exception("UI callback failed")
        if not self._closed:
            self._poll_id = self.after(75, self._drain_events)

    def _startup_check(self):
        self._update_id = None
        self.check_for_updates(silent=True)

    def _notify(self, callback, *args):
        if self.tray.hidden:
            self._notifications.append((callback, args))
        elif not self.tray.quitting.is_set():
            callback(*args)

    def show_pending_notifications(self):
        pending, self._notifications = self._notifications, []
        for callback, args in pending:
            self._notify(callback, *args)

    def tray_unavailable(self):
        if messagebox.askretrycancel(
            "Tray unavailable",
            "The tray icon is unavailable. Retry to hide, or Cancel to quit.",
            parent=self,
        ):
            self.after_idle(self.on_closing)
        else:
            self.destroy_app()

    def destroy_app(self):
        if self._closed:
            return
        self._closed = True
        logging.info("Quit")
        for timer in (self._poll_id, self._update_id):
            if timer is not None:
                self.after_cancel(timer)
        try:
            self._flush_learning()
        except Exception:
            logging.exception("Pending preference could not be saved")
        finally:
            self.tray.stop()
            self.bm.stop()
            self.save_config()
            self.destroy()

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    return {}
                limits = {
                    "min_brightness": (0, 100), "max_brightness": (0, 100),
                    "sensitivity": (0.1, 2), "threshold": (0, 20),
                    "update_interval": (0.2, 2), "monitor_index": (1, 256),
                }
                config = {}
                for key, (low, high) in limits.items():
                    value = data.get(key)
                    if type(value) in (float, int) and low <= value <= high:
                        config[key] = int(value) if key == "monitor_index" else value
                for key in ("preference_learning", "low_power_mode"):
                    if isinstance(data.get(key), bool):
                        config[key] = data[key]
                return config
            except (OSError, ValueError):
                logging.exception("Error loading config")
        return {}

    def save_config(self):
        try:
            # 从 sliders 获取当前值
            config = {
                "min_brightness": int(self.sliders["Min Brightness (Screen White)"][0].get()),
                "max_brightness": int(self.sliders["Max Brightness (Screen Black)"][0].get()),
                "sensitivity": float(self.sliders["Adjustment Speed (Sensitivity)"][0].get()),
                "threshold": int(self.sliders["Change Threshold"][0].get()),
                "update_interval": float(self.sliders["Update Interval (sec)"][0].get()),
                "monitor_index": self.bm.monitor_index,
                "low_power_mode": bool(self.low_power_var.get()),
                "preference_learning": bool(self.preference_learning_var.get())
            }
            write_json(CONFIG_FILE, config)
        except Exception:
            logging.exception("Error saving config")

    def create_widgets(self):
        # --- 顶部开关 ---
        self.header_frame = ctk.CTkFrame(self)
        self.header_frame.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="ew")
        
        self.title_label = ctk.CTkLabel(self.header_frame, text="Dynamic Brightness Control", font=ctk.CTkFont(size=20, weight="bold"))
        self.title_label.pack(side="left", padx=20, pady=10)
        
        self.switch_var = ctk.BooleanVar(value=False)
        self.switch = ctk.CTkSwitch(self.header_frame, text="Enable", variable=self.switch_var, command=self.toggle_active)
        self.switch.pack(side="right", padx=20, pady=10)

        self.update_button = ctk.CTkButton(
            self.header_frame,
            text="Updates",
            width=74,
            command=lambda: self.check_for_updates(silent=False),
        )
        self.update_button.pack(side="right", padx=(0, 8), pady=10)

        # --- 状态显示 ---
        self.status_frame = ctk.CTkFrame(self)
        self.status_frame.grid(row=1, column=0, padx=20, pady=10, sticky="ew")
        self.status_frame.grid_columnconfigure(1, weight=1) # Progress bars expand

        # Screen Brightness (Detected)
        self.lbl_screen = ctk.CTkLabel(self.status_frame, text="Screen Content Brightness:")
        self.lbl_screen.grid(row=0, column=0, padx=10, pady=5, sticky="w")
        self.prog_screen = ctk.CTkProgressBar(self.status_frame)
        self.prog_screen.grid(row=0, column=1, padx=10, pady=5, sticky="ew")
        self.lbl_screen_val = ctk.CTkLabel(self.status_frame, text="0", width=30)
        self.lbl_screen_val.grid(row=0, column=2, padx=10, pady=5)

        # Target System Brightness
        self.lbl_target = ctk.CTkLabel(self.status_frame, text="Target System Brightness:")
        self.lbl_target.grid(row=1, column=0, padx=10, pady=5, sticky="w")
        self.prog_target = ctk.CTkProgressBar(self.status_frame, progress_color="green")
        self.prog_target.grid(row=1, column=1, padx=10, pady=5, sticky="ew")
        self.lbl_target_val = ctk.CTkLabel(self.status_frame, text="0%", width=30)
        self.lbl_target_val.grid(row=1, column=2, padx=10, pady=5)

        # Actual System Brightness
        self.lbl_actual = ctk.CTkLabel(self.status_frame, text="Actual System Brightness:")
        self.lbl_actual.grid(row=2, column=0, padx=10, pady=5, sticky="w")
        self.prog_actual = ctk.CTkProgressBar(self.status_frame, progress_color="orange")
        self.prog_actual.grid(row=2, column=1, padx=10, pady=5, sticky="ew")
        self.lbl_actual_val = ctk.CTkLabel(self.status_frame, text="0%", width=30)
        self.lbl_actual_val.grid(row=2, column=2, padx=10, pady=5)
        
        # --- 设置区域 ---
        self.settings_frame = ctk.CTkFrame(self)
        self.settings_frame.grid(row=2, column=0, padx=20, pady=10, sticky="nsew")
        self.settings_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(self.settings_frame, text="Configuration", font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, columnspan=3, pady=10)

        # Min Brightness (When screen is WHITE)
        self.create_slider(self.settings_frame, 1, "Min Brightness (Screen White)", 0, 100, self.bm.min_sys_brightness, self.update_params)
        
        # Max Brightness (When screen is BLACK)
        self.create_slider(self.settings_frame, 2, "Max Brightness (Screen Black)", 0, 100, self.bm.max_sys_brightness, self.update_params)

        # Sensitivity
        # 解释：控制调节的平滑度和速度。数值越大，变化越快；数值越小，变化越慢越平滑。
        self.create_slider(self.settings_frame, 3, "Adjustment Speed (Sensitivity)", 0.1, 2.0, self.bm.sensitivity, self.update_params)

        # Threshold
        self.create_slider(self.settings_frame, 4, "Change Threshold", 0, 20, self.bm.threshold, self.update_params)
        
        # Update Interval
        self.create_slider(self.settings_frame, 5, "Update Interval (sec)", 0.2, 2.0, self.bm.update_interval, self.update_params)

        # --- Monitor Selection ---
        self.monitors = self.bm.get_monitors() # [{"id": 1, "name": "Monitor 1..."}, ...]
        monitor_names = [m["name"] for m in self.monitors]
        
        if not monitor_names:
            monitor_names = ["Default Monitor"]
            
        current_monitor_name = monitor_names[0]
        # Find name for current index
        for m in self.monitors:
            if m["id"] == self.bm.monitor_index:
                current_monitor_name = m["name"]
                break
        
        ctk.CTkLabel(self.settings_frame, text="Select Monitor").grid(row=6, column=0, padx=10, pady=10, sticky="w")
        self.monitor_menu = ctk.CTkOptionMenu(self.settings_frame, values=monitor_names, command=self.change_monitor)
        self.monitor_menu.set(current_monitor_name)
        self.monitor_menu.grid(row=6, column=1, padx=10, pady=10, sticky="ew")

        self.low_power_row = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        self.low_power_row.grid(row=8, column=0, columnspan=3, padx=10, pady=(0, 10), sticky="ew")
        self.low_power_row.grid_columnconfigure(0, weight=1)
        self.low_power_row.grid_columnconfigure(1, weight=0)

        self.low_power_var = ctk.BooleanVar(value=self.bm.low_power_mode)
        self.low_power_switch = ctk.CTkSwitch(
            self.low_power_row,
            text="Low Power Mode",
            variable=self.low_power_var,
            command=self.toggle_low_power_mode,
        )
        self.low_power_switch.grid(row=0, column=0, sticky="w")

        self.support_link = ctk.CTkLabel(
            self.low_power_row,
            text="☕️ Buy me a coffee",
            text_color=("DodgerBlue3", "DeepSkyBlue"),
            cursor="hand2",
        )
        self.support_link.grid(row=0, column=1, padx=(10, 45), sticky="e")
        self.support_link.bind("<Button-1>", lambda _event: self.open_support_link())

        self.learning_row = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        self.learning_row.grid(row=7, column=0, columnspan=3, padx=10, pady=(5, 4), sticky="ew")
        self.learning_row.grid_columnconfigure(0, weight=1)
        self.learning_row.grid_columnconfigure(1, weight=0)
        self.learning_row.grid_columnconfigure(2, weight=0)

        self.preference_learning_var = ctk.BooleanVar(value=self.bm.preference_learning_enabled)
        self.preference_learning_switch = ctk.CTkSwitch(
            self.learning_row,
            text="Learn My Brightness Preference",
            variable=self.preference_learning_var,
            command=self.toggle_preference_learning,
        )
        self.preference_learning_switch.grid(row=0, column=0, sticky="w")

        self.preference_status_label = ctk.CTkLabel(
            self.learning_row,
            text=self._preference_status_text(),
            width=90,
        )
        self.preference_status_label.grid(row=0, column=1, padx=(10, 8), sticky="e")

        self.reset_preferences_button = ctk.CTkButton(
            self.learning_row,
            text="Reset",
            width=64,
            command=self.reset_preference_learning,
        )
        self.reset_preferences_button.grid(row=0, column=2, sticky="e")

    def change_monitor(self, choice):
        # Find id from name
        for m in self.monitors:
            if m["name"] == choice:
                self._flush_learning()
                self.bm.set_monitor(m["id"])
                break

    def toggle_low_power_mode(self):
        self.bm.set_low_power_mode(self.low_power_var.get())

    def toggle_preference_learning(self):
        self._cancel_learning()
        self.bm.set_preference_learning_enabled(self.preference_learning_var.get())
        self._update_preference_status()

    def reset_preference_learning(self):
        self._cancel_learning()
        self.preference_learner.clear()
        self.bm.preference_sample_count = 0
        self.bm.learned_preference_offset = 0
        self._update_preference_status()

    def open_support_link(self):
        webbrowser.open(SUPPORT_URL)

    def check_for_updates(self, silent=False):
        if hasattr(self, "update_button"):
            self.update_button.configure(state="disabled", text="Checking")

        threading.Thread(
            target=self._check_for_updates_worker,
            args=(silent,),
            daemon=True,
        ).start()

    def _check_for_updates_worker(self, silent):
        try:
            update_info = check_for_update(APP_VERSION)
        except Exception as exc:
            self.post(self._notify, self._finish_update_check, None, silent, exc)
            return

        self.post(self._notify, self._finish_update_check, update_info, silent, None)

    def _finish_update_check(self, update_info, silent, error):
        if hasattr(self, "update_button"):
            self.update_button.configure(state="normal", text="Updates")

        if error:
            if not silent:
                messagebox.showerror("Update Check Failed", f"Could not check for updates:\n\n{error}")
            return

        if not update_info.is_newer:
            if not silent:
                messagebox.showinfo("No Updates", f"You are already using the latest version ({APP_VERSION}).")
            return

        self._show_update_dialog(update_info)

    def _show_update_dialog(self, update_info):
        dialog = ctk.CTkToplevel(self)
        dialog.title("Update Available")
        dialog.geometry("460x360")
        dialog.transient(self)
        dialog.grab_set()
        dialog.grid_columnconfigure(0, weight=1)
        dialog.grid_rowconfigure(1, weight=1)

        title = ctk.CTkLabel(
            dialog,
            text=f"Dynamic Brightness {update_info.version} is available",
            font=ctk.CTkFont(size=16, weight="bold"),
        )
        title.grid(row=0, column=0, padx=18, pady=(18, 8), sticky="w")

        notes = ctk.CTkTextbox(dialog, height=170, wrap="word")
        notes.grid(row=1, column=0, padx=18, pady=8, sticky="nsew")
        notes.insert("1.0", update_info.notes or "No release notes were provided.")
        notes.configure(state="disabled")

        button_row = ctk.CTkFrame(dialog, fg_color="transparent")
        button_row.grid(row=2, column=0, padx=18, pady=(8, 18), sticky="ew")
        button_row.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            button_row,
            text="Open Release Page",
            command=lambda: webbrowser.open(update_info.page_url or RELEASES_URL),
            width=136,
        ).grid(row=0, column=1, padx=(0, 8))
        ctk.CTkButton(
            button_row,
            text="Download",
            command=lambda: self._download_update_from_dialog(dialog, update_info),
            width=96,
        ).grid(row=0, column=2, padx=(0, 8))
        ctk.CTkButton(
            button_row,
            text="Later",
            command=dialog.destroy,
            width=76,
        ).grid(row=0, column=3)

    def _download_update_from_dialog(self, dialog, update_info):
        dialog.destroy()
        threading.Thread(
            target=self._download_update_worker,
            args=(update_info,),
            daemon=True,
        ).start()

    def _download_update_worker(self, update_info):
        try:
            path = download_update(update_info)
        except Exception as exc:
            self.post(self._notify, messagebox.showerror, "Download Failed", f"Could not download update:\n\n{exc}")
            return

        self.post(self._notify, self._show_download_complete, path)

    def _show_download_complete(self, path):
        messagebox.showinfo(
            "Download Complete",
            f"Downloaded update to:\n\n{path}\n\nClose this app before running the new executable.",
        )

    def create_slider(self, parent, row, text, min_val, max_val, default_val, command):
        label = ctk.CTkLabel(parent, text=text)
        label.grid(row=row, column=0, padx=10, pady=10, sticky="w")
        
        slider = ctk.CTkSlider(parent, from_=min_val, to=max_val, command=command)
        slider.set(default_val)
        slider.grid(row=row, column=1, padx=10, pady=10, sticky="ew")
        if text in ("Min Brightness (Screen White)", "Max Brightness (Screen Black)"):
            slider.bind("<ButtonRelease-1>", lambda _event, name=text: self._record_learning_sample_on_slider_release(name))
        
        val_label = ctk.CTkLabel(parent, text=f"{default_val:.1f}", width=40)
        val_label.grid(row=row, column=2, padx=10, pady=10)
        
        # Store reference to slider and label using row as key (simple hack)
        # Better way: create a custom widget or store in a dict
        if not hasattr(self, "sliders"): self.sliders = {}
        self.sliders[text] = (slider, val_label)
        
        return slider

    def toggle_active(self):
        if self.switch_var.get():
            if not self.bm.start():
                self.switch_var.set(False)
        else:
            self._flush_learning()
            self.bm.stop()
            self._update_preference_status()

    def update_params(self, _=None):
        # 确保所有 slider 都已初始化
        if not hasattr(self, "sliders") or len(self.sliders) < 5:
            return

        # 从 sliders 读取值并更新 bm
        min_b = self.sliders["Min Brightness (Screen White)"][0].get()
        max_b = self.sliders["Max Brightness (Screen Black)"][0].get()
        sens = self.sliders["Adjustment Speed (Sensitivity)"][0].get()
        thresh = self.sliders["Change Threshold"][0].get()
        inter = self.sliders["Update Interval (sec)"][0].get()
        
        # 更新 Label
        self.sliders["Min Brightness (Screen White)"][1].configure(text=f"{int(min_b)}")
        self.sliders["Max Brightness (Screen Black)"][1].configure(text=f"{int(max_b)}")
        self.sliders["Adjustment Speed (Sensitivity)"][1].configure(text=f"{sens:.2f}")
        self.sliders["Change Threshold"][1].configure(text=f"{int(thresh)}")
        self.sliders["Update Interval (sec)"][1].configure(text=f"{inter:.1f}s")
        
        # 更新逻辑
        self.bm.update_settings(
            min_b=int(min_b),
            max_b=int(max_b),
            sensitivity=sens,
            interval=inter,
            threshold=int(thresh)
        )

    def on_bm_update(self, screen_val, target_val, actual_val):
        # 回调，需要在主线程更新 UI
        self.post(self._update_ui_values, screen_val, target_val, actual_val)

    def _update_ui_values(self, screen_val, target_val, actual_val):
        for progress, label, value, scale, unit in (
            (self.prog_screen, self.lbl_screen_val, screen_val, 255, ""),
            (self.prog_target, self.lbl_target_val, target_val, 100, "%"),
            (self.prog_actual, self.lbl_actual_val, actual_val, 100, "%"),
        ):
            progress.set(value / scale if value is not None else 0)
            label.configure(text=f"{int(value)}{unit}" if value is not None else "N/A")
        self._update_preference_status()

    def _remember_learning_slider_values(self):
        if not hasattr(self, "sliders") or len(self.sliders) < 5:
            return

        self._last_learning_slider_values = {
            "min_brightness": int(self.sliders["Min Brightness (Screen White)"][0].get()),
            "max_brightness": int(self.sliders["Max Brightness (Screen Black)"][0].get()),
        }

    def _record_learning_sample_on_slider_release(self, slider_name):
        if not hasattr(self, "sliders") or len(self.sliders) < 5:
            return

        min_b = int(self.sliders["Min Brightness (Screen White)"][0].get())
        max_b = int(self.sliders["Max Brightness (Screen Black)"][0].get())
        self._record_learning_sample_if_needed(
            self._last_learning_slider_values,
            min_b,
            max_b,
            slider_name,
        )
        self._remember_learning_slider_values()

    def _record_learning_sample_if_needed(self, previous_values, min_b, max_b, slider_name):
        if not previous_values or not self.bm.preference_learning_enabled:
            return
        kind = "min_brightness" if slider_name.startswith("Min ") else "max_brightness"
        if previous_values[kind] == (min_b if kind == "min_brightness" else max_b):
            return
        context = self.bm.learning_context()
        if context is None:
            return
        screen, monitor = context
        base = compute_target_brightness(screen, previous_values["min_brightness"],
                                         previous_values["max_brightness"])
        preferred = compute_target_brightness(screen, min_b, max_b)
        if abs(preferred - base) < 0.01:
            return
        self._cancel_learning()
        # Freeze the scene at release. A burst of edits records only the last choice.
        self._pending_sample = dict(timestamp=datetime.now(), screen_val=screen,
                                    monitor_index=monitor, sample_type=kind,
                                    preferred_brightness=preferred, base_target=base)
        self._learning_timer = self.after(1200, self._flush_learning)

    def _cancel_learning(self):
        if self._learning_timer is not None:
            self.after_cancel(self._learning_timer)
        self._pending_sample = self._learning_timer = None

    def _flush_learning(self):
        sample = self._pending_sample
        self._cancel_learning()
        if sample:
            self.bm.record_preference_sample(**sample)
            self._update_preference_status()

    def _preference_status_text(self):
        if self.preference_learner.error:
            return self.preference_learner.error
        if not self.bm.preference_learning_enabled:
            return "Off"
        if not self.bm.running:
            return "Paused"
        if self.bm.learning_context() is None:
            return "Waiting"
        if self._pending_sample or self.bm.manual_override:
            return "Manual"
        count = self.bm.preference_sample_count
        if not count:
            return "No match"
        return f"{count} near, {self.bm.learned_preference_offset:+.0f}%"

    def _update_preference_status(self):
        if hasattr(self, "preference_status_label"):
            self.preference_status_label.configure(text=self._preference_status_text())

    def on_closing(self):
        self.tray.hide()

if __name__ == "__main__":
    try:
        log_dir = os.path.join(os.environ.get("LOCALAPPDATA", APP_DIR), "DynamicBrightness")
        os.makedirs(log_dir, exist_ok=True)
        handler = RotatingFileHandler(os.path.join(log_dir, "app.log"), maxBytes=256000,
                                      backupCount=2, encoding="utf-8")
        logging.basicConfig(level=logging.INFO, handlers=[handler],
                            format="%(asctime)s %(process)d %(levelname)s %(message)s")
    except OSError:
        logging.basicConfig(handlers=[logging.NullHandler()])
    logging.info("Startup %s", APP_VERSION)
    app = App()
    app.mainloop()
