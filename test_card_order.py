"""Regression tests for automatically assigned card positions."""

import unittest

from kanapi import Card, MAX_ORDER, MIN_ORDER, generate_list_order


def make_card(card_id, order):
    return Card(card_id=card_id, card_name=str(card_id), list_id=1,
                category_id=1, list_order=order)


class CardOrderTests(unittest.TestCase):
    def test_repeated_appends_keep_distinct_positions(self):
        cards = []
        for card_id in range(1, 41):
            cards.append(make_card(card_id, generate_list_order(cards)))
            orders = [card.list_order for card in cards]
            self.assertEqual(orders, sorted(set(orders)))
            self.assertLess(orders[-1], MAX_ORDER)

    def test_prepend_at_lower_bound(self):
        first = make_card(1, MIN_ORDER)
        order = generate_list_order([first], before=1)
        self.assertLess(MIN_ORDER, order)
        self.assertLess(order, first.list_order)

    def test_insert_between_consecutive_positions(self):
        left, right = make_card(1, 10), make_card(2, 11)
        order = generate_list_order([right, left], before=2)
        self.assertLess(left.list_order, order)
        self.assertLess(order, right.list_order)

    def test_insert_after_specific_tied_card(self):
        a, b, c = [make_card(i, MAX_ORDER - 1) for i in (3, 1, 2)]
        unnumbered = make_card(4, None)
        order = generate_list_order([a, unnumbered, b, c], after=b.card_id)
        self.assertLess(a.list_order, b.list_order)
        self.assertLess(b.list_order, order)
        self.assertLess(order, c.list_order)
        self.assertIsNone(unnumbered.list_order)

    def test_available_gap_leaves_existing_positions_unchanged(self):
        left, right = make_card(1, 10), make_card(2, 20)
        self.assertEqual(generate_list_order([left, right], after=1), 15)
        self.assertEqual((left.list_order, right.list_order), (10, 20))
