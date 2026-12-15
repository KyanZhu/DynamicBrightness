import unittest

from main import DEFAULT_PREFERENCE_LEARNING_ENABLED


class AppDefaultTests(unittest.TestCase):
    def test_preference_learning_is_enabled_by_default(self):
        self.assertTrue(DEFAULT_PREFERENCE_LEARNING_ENABLED)


if __name__ == "__main__":
    unittest.main()
