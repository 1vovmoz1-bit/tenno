"""A confirmed WFM mutation is not undone by a failed UI refresh."""
import unittest
from unittest.mock import Mock, call

from electron_bridge import Engine


class OrderRefreshAfterMutationTests(unittest.TestCase):
    def make_engine(self):
        engine = Engine.__new__(Engine)
        engine.trade = Mock()
        engine.journal = Mock()
        engine.trade.my_orders.return_value = [{'id': 'one', 'quantity': 5}]
        engine.orders_list = Mock()
        return engine

    def test_confirmed_mutations_keep_success_if_list_reload_fails(self):
        cases = (
            ('update_order', {'id': 'one', 'platinum': 10}, None),
            ('close_order', {'id': 'one', 'quantity': 2}, call('one', 2)),
            ('delete_order', {'id': 'one'}, call('one')),
        )
        for operation, args, expected_call in cases:
            with self.subTest(operation=operation):
                engine = self.make_engine()
                if operation == 'update_order':
                    expected_call = call('one', platinum=10, quantity=None, check_sell=engine._check_sell_edit)
                engine.orders_list.side_effect = TimeoutError('list unavailable')
                result = getattr(engine, operation)(args)
                self.assertIs(result['mutation_confirmed'], True)
                self.assertIn('не повторяй', result['refresh_warning'])
                self.assertNotIn('orders', result)
                self.assertEqual(getattr(engine.trade, operation).call_args_list, [expected_call])

    def test_real_mutation_failure_is_still_an_error(self):
        engine = self.make_engine()
        engine.trade.update_order.side_effect = ValueError('mutation rejected')
        with self.assertRaisesRegex(ValueError, 'mutation rejected'):
            engine.update_order({'id': 'one', 'platinum': 10})
        engine.orders_list.assert_not_called()

    def test_successful_refresh_returns_new_orders(self):
        engine = self.make_engine()
        engine.orders_list.return_value = {'state': {'connected': True}, 'orders': []}
        self.assertEqual(engine.delete_order({'id': 'one'}), {
            'mutation_confirmed': True, 'state': {'connected': True}, 'orders': [],
        })
