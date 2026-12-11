"""Logic tests that run without Excel or company files."""

import unittest

from excel_transfer import Item, Plan, SourceRow, _assign_target_rows, month_for, parse_codes


class TransferLogicTest(unittest.TestCase):
    def test_batch_parser_deduplicates_and_preserves_order(self):
        codes, duplicates = parse_codes("c0012610001\nC0022612002, c0012610001")
        self.assertEqual(codes, ["C0012610001", "C0022612002"])
        self.assertEqual(duplicates, 1)
        self.assertEqual(month_for(codes[1]), "2026-Dec")

    def test_allocation_skips_occupied_rows_for_multiline_case(self):
        grid = tuple(("", "", "", "", "") for _ in range(5)) + (("C0992610001", "Client", "Product", "Model", "Service"),)
        rows = (SourceRow("A", "P", "M", "S1"), SourceRow("A", "P", "M", "S2"))
        item = Item("C0012610001", "2026-Oct", rows, "new")
        assigned = _assign_target_rows(grid, [item], marker_row=5, last_row=7)
        self.assertEqual(assigned[0].target_row, 8)

    def test_error_blocks_whole_batch(self):
        ok = Item("C0012610001", "2026-Oct", (SourceRow("A", "P", "M", "S"),), "new", target_row=7)
        bad = Item("C0022610002", "2026-Oct", detail="來源無資料")
        self.assertFalse(Plan((ok, bad)).can_write)


if __name__ == "__main__":
    unittest.main()
