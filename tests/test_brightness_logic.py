import unittest

from core.brightness_logic import compute_next_brightness, compute_target_brightness


class BrightnessLogicTests(unittest.TestCase):
    def test_target_brightness_drops_for_bright_screen(self):
        self.assertEqual(compute_target_brightness(255, 10, 100), 10)

    def test_target_brightness_rises_for_dark_screen(self):
        self.assertEqual(compute_target_brightness(0, 10, 100), 100)

    def test_brightness_does_not_change_inside_threshold(self):
        self.assertEqual(compute_next_brightness(50, 53, threshold=5, sensitivity=0.5), 50)

    def test_brightness_moves_toward_target(self):
        next_value = compute_next_brightness(20, 80, threshold=5, sensitivity=1.0)
        self.assertGreater(next_value, 20)
        self.assertLessEqual(next_value, 80)


if __name__ == "__main__":
    unittest.main()
