import json
import os
import sys
import threading
import webbrowser
import customtkinter as ctk
from PIL import Image
import pystray
from brightness_manager import BrightnessManager

ctk.set_appearance_mode("System")  # Modes: "System" (standard), "Dark", "Light"
ctk.set_default_color_theme("blue")  # Themes: "blue" (standard), "green", "dark-blue"

APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
RESOURCE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
ICON_ICO = os.path.join(RESOURCE_DIR, "assets", "app_icon.ico")
ICON_PNG = os.path.join(RESOURCE_DIR, "assets", "tray_icon.png")
SUPPORT_URL = "https://github.com/KyanZhu/DynamicBrightness#support"

class App(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Dynamic Screen Brightness")
        self.geometry("500x620")
        self._set_window_icon()
        
        # 配置网格布局权重
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=0) # Title
        self.grid_rowconfigure(1, weight=0) # Status
        self.grid_rowconfigure(2, weight=1) # Settings

        # 加载配置
        self.config = self.load_config()

        # 初始化管理器
        self.bm = BrightnessManager(on_status_change=self.on_bm_update)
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
        
        self.create_widgets()
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.tray_icon = None

    def _set_window_icon(self):
        if os.path.exists(ICON_ICO):
            try:
                self.iconbitmap(ICON_ICO)
            except Exception as e:
                print(f"Failed to set window icon: {e}")

    def create_tray_icon(self):
        if os.path.exists(ICON_PNG):
            image = Image.open(ICON_PNG)
        else:
            image = Image.open(ICON_ICO)

        menu = (
            pystray.MenuItem('Show', self.show_window, default=True),
            pystray.MenuItem('Quit', self.quit_app)
        )
        return pystray.Icon("DynamicBrightness", image, "Dynamic Brightness", menu)

    def minimize_to_tray(self):
        self.withdraw() # Hide window
        if not self.tray_icon:
            try:
                self.tray_icon = self.create_tray_icon()
                # Run in a separate thread so it doesn't block
                threading.Thread(target=self._run_tray, daemon=True).start()
            except Exception as e:
                print(f"Failed to create tray icon: {e}")
                self.deiconify() # Restore window if tray fails

    def _run_tray(self):
        try:
            self.tray_icon.run()
        except Exception as e:
            print(f"Tray icon error: {e}")


    def show_window(self, icon, item):
        # Stop the icon (removes it from tray)
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None
        
        # Show window in main thread
        self.after(0, self.deiconify)

    def quit_app(self, icon, item):
        if self.tray_icon:
            self.tray_icon.stop()
        self.after(0, self.destroy_app)

    def destroy_app(self):
        self.save_config()
        if self.bm:
            self.bm.stop()
        self.destroy()
        sys.exit(0)

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f:
                    return json.load(f)
            except Exception as e:
                print(f"Error loading config: {e}")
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
                "low_power_mode": bool(self.low_power_var.get())
            }
            with open(CONFIG_FILE, "w") as f:
                json.dump(config, f, indent=4)
        except Exception as e:
            print(f"Error saving config: {e}")

    def create_widgets(self):
        # --- 顶部开关 ---
        self.header_frame = ctk.CTkFrame(self)
        self.header_frame.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="ew")
        
        self.title_label = ctk.CTkLabel(self.header_frame, text="Dynamic Brightness Control", font=ctk.CTkFont(size=20, weight="bold"))
        self.title_label.pack(side="left", padx=20, pady=10)
        
        self.switch_var = ctk.BooleanVar(value=False)
        self.switch = ctk.CTkSwitch(self.header_frame, text="Enable", variable=self.switch_var, command=self.toggle_active)
        self.switch.pack(side="right", padx=20, pady=10)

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
        self.low_power_row.grid(row=7, column=0, columnspan=3, padx=10, pady=(5, 10), sticky="ew")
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

    def change_monitor(self, choice):
        # Find id from name
        for m in self.monitors:
            if m["name"] == choice:
                self.bm.set_monitor(m["id"])
                break

    def toggle_low_power_mode(self):
        self.bm.set_low_power_mode(self.low_power_var.get())

    def open_support_link(self):
        webbrowser.open(SUPPORT_URL)

    def create_slider(self, parent, row, text, min_val, max_val, default_val, command):
        label = ctk.CTkLabel(parent, text=text)
        label.grid(row=row, column=0, padx=10, pady=10, sticky="w")
        
        slider = ctk.CTkSlider(parent, from_=min_val, to=max_val, command=command)
        slider.set(default_val)
        slider.grid(row=row, column=1, padx=10, pady=10, sticky="ew")
        
        val_label = ctk.CTkLabel(parent, text=f"{default_val:.1f}", width=40)
        val_label.grid(row=row, column=2, padx=10, pady=10)
        
        # Store reference to slider and label using row as key (simple hack)
        # Better way: create a custom widget or store in a dict
        if not hasattr(self, "sliders"): self.sliders = {}
        self.sliders[text] = (slider, val_label)
        
        return slider

    def toggle_active(self):
        if self.switch_var.get():
            self.bm.start()
            print("Started")
        else:
            self.bm.stop()
            print("Stopped")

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
        self.after(0, lambda: self._update_ui_values(screen_val, target_val, actual_val))

    def _update_ui_values(self, screen_val, target_val, actual_val):
        # screen_val: 0-255
        self.prog_screen.set(screen_val / 255.0)
        self.lbl_screen_val.configure(text=f"{int(screen_val)}")
        
        # target_val: 0-100
        self.prog_target.set(target_val / 100.0)
        self.lbl_target_val.configure(text=f"{int(target_val)}%")
        
        # actual_val: 0-100
        self.prog_actual.set(actual_val / 100.0)
        self.lbl_actual_val.configure(text=f"{int(actual_val)}%")

    def on_closing(self):
        self.minimize_to_tray()

if __name__ == "__main__":
    app = App()
    app.mainloop()
