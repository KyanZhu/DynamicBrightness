from abc import ABC, abstractmethod


class BrightnessBackend(ABC):
    @abstractmethod
    def get_brightness(self):
        raise NotImplementedError

    @abstractmethod
    def set_brightness(self, value):
        raise NotImplementedError

    def select_monitor(self, region):
        return True

    def get_active_window_id(self):
        return None
