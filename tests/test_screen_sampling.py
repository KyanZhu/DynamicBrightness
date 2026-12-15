import unittest

from brightness_manager import compute_weighted_bgra_brightness


class ScreenSamplingTests(unittest.TestCase):
    def test_center_pixels_have_more_weight_than_edges(self):
        width = 3
        height = 3
        pixels = []

        for y in range(height):
            for x in range(width):
                value = 255 if x == 1 and y == 1 else 0
                pixels.extend([value, value, value, 255])

        weighted = compute_weighted_bgra_brightness(bytes(pixels), width, height, step=1)
        plain_average = 255 / 9

        self.assertGreater(weighted, plain_average)
        self.assertLess(weighted, 255)


if __name__ == "__main__":
    unittest.main()
