from decimal import Decimal
from unittest import TestCase

from .fees import quote_processing_charge


class ProcessingChargeTests(TestCase):
    def test_charge_covers_provider_rate_on_final_total(self):
        for percent in ('3.90', '5.00'):
            with self.subTest(percent=percent):
                charge, vat, total = quote_processing_charge('21.00', percent)
                self.assertEqual(total, Decimal('21.00') + charge + vat)
                provider_cost = (total * Decimal(percent) / 100 * Decimal('1.15')).quantize(Decimal('0.01'))
                self.assertGreaterEqual(total - provider_cost, Decimal('21.00'))

    def test_zero_rate_keeps_base_price(self):
        self.assertEqual(quote_processing_charge('21.00', '0'),
                         (Decimal('0.00'), Decimal('0.00'), Decimal('21.00')))

    def test_small_and_large_prices_preserve_base_after_provider_cost(self):
        for cents in (1, 2, 5, 99, 800, 1299, 2100, 12999, 49999):
            base = Decimal(cents) / 100
            for rate in ('3.90', '5'):
                charge, vat, total = quote_processing_charge(base, rate)
                self.assertEqual(total, base + charge + vat)
                provider_cost = (total * Decimal(rate) / 100 * Decimal('1.15')).quantize(Decimal('0.01'))
                self.assertGreaterEqual(total - provider_cost, base)

    def test_rejects_invalid_rates(self):
        for rate in ('NaN', '-1', '100', 'abc'):
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                quote_processing_charge('21.00', rate)
