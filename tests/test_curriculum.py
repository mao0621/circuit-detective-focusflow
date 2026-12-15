import unittest

from curriculum import CHAPTERS, chapter_choices, get_chapter, offline_hint


class CurriculumTests(unittest.TestCase):
    def test_verified_chapter_order_and_focus(self):
        self.assertEqual([c["number"] for c in CHAPTERS], list(range(1, 14)))
        self.assertEqual(get_chapter(8)["english_title"], "Second-Order Circuits")
        self.assertEqual(get_chapter(13)["pages"], "553–610")
        self.assertEqual([n for _, n in chapter_choices()][:6], list(range(8, 14)))
        self.assertEqual([c["number"] for c in CHAPTERS if c["focus"]], list(range(8, 14)))

    def test_every_chapter_has_original_guidance_at_all_levels(self):
        for c in CHAPTERS:
            self.assertTrue(c["goals"] and c["misconceptions"] and c["needs"])
            self.assertEqual(set(c["hints"]), {1, 2, 3})
            for level in (1, 2, 3):
                hint = offline_hint(c["number"], level, "已試著列式。")
                self.assertTrue(hint["hint"] and hint["next_action"])
                self.assertIn("離線", hint["verification"])

    def test_invalid_choices_and_level_three_without_attempt_are_rejected(self):
        for chapter in [0, 14, True, "8"]:
            with self.assertRaises(ValueError):
                get_chapter(chapter)
        for level in [0, 4, True]:
            with self.assertRaises(ValueError):
                offline_hint(8, level)
        with self.assertRaises(ValueError):
            offline_hint(8, 3, "  ")

    def test_get_chapter_does_not_allow_editing_shared_curriculum(self):
        selected = get_chapter(9)
        selected["concepts"].append("test mutation")
        self.assertNotIn("test mutation", get_chapter(9)["concepts"])


if __name__ == "__main__":
    unittest.main()
