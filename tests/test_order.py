import unittest

from stride.app import _move_in_order


class MoveInOrderTest(unittest.TestCase):
    def test_drag_up_lands_before_target(self):
        self.assertEqual(_move_in_order([1, 2, 3], 3, 1), [3, 1, 2])

    def test_drag_down_lands_after_target(self):
        self.assertEqual(_move_in_order([1, 2, 3], 1, 3), [2, 3, 1])

    def test_adjacent_down(self):
        self.assertEqual(_move_in_order([1, 2, 3], 1, 2), [2, 1, 3])

    def test_adjacent_up(self):
        self.assertEqual(_move_in_order([1, 2, 3], 2, 1), [2, 1, 3])

    def test_same_or_unknown_is_unchanged(self):
        ids = [1, 2, 3]
        self.assertEqual(_move_in_order(ids, 2, 2), ids)
        self.assertEqual(_move_in_order(ids, 9, 1), ids)
        self.assertEqual(_move_in_order(ids, 1, 9), ids)


if __name__ == "__main__":
    unittest.main()
