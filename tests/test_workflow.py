import unittest

from sls.workflow import validate_review


class ReviewTests(unittest.TestCase):
    def test_t_shirt_with_optional_colors(self):
        for colors in ([], ["blue"], ["blue", "white"]):
            validate_review("t-shirt", colors)

    def test_rejects_unknown_category(self):
        with self.assertRaises(ValueError):
            validate_review("unlisted", [])

    def test_rejects_three_colors(self):
        with self.assertRaises(ValueError):
            validate_review("top", ["red", "blue", "green"])
