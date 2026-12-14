"""Integration test against small synthetic Excel workbooks only."""

from __future__ import annotations

import tempfile
from io import BytesIO
from pathlib import Path
import unittest
import hashlib
from unittest.mock import MagicMock
from zipfile import ZipFile

import pythoncom
import win32com.client

from excel_transfer import TransferError, _open_target, _xlsx_notes, query, write


def make_workbooks(folder: Path, *, different_client: bool = False, second_service_blank: bool = False,
                   with_notes: bool = False) -> tuple[str, str]:
    source_path = str(folder / "synthetic-source.xlsx")
    target_path = str(folder / "synthetic-target.xlsx")
    pythoncom.CoInitialize()
    excel = win32com.client.DispatchEx("Excel.Application")
    excel.DisplayAlerts = False
    try:
        source = excel.Workbooks.Add()
        sheet = source.Worksheets.Item(1)
        sheet.Name = "2026-Oct"
        for column, heading in enumerate(("Contract No", "Client", "Product", "Model", "Service item"), 2):
            sheet.Cells(1, column).Value = heading
        for row, service in ((2, "Service A"), (3, "Service B")):
            for column, value in enumerate(("C0012610001", "Client A", "Product A", "Model A", service), 2):
                if different_client and row == 3 and column == 3:
                    value = "Different client"
                if second_service_blank and row == 3 and column == 6:
                    value = ""
                sheet.Cells(row, column).Value = value
        for column, value in enumerate(("C0022610002", "Client B", "Product B", "Model B", "Service C"), 2):
            sheet.Cells(4, column).Value = value
        for column, value in enumerate(("C0032610003", "Client C", "Product C", "Model C", "Service D"), 2):
            sheet.Cells(5, column).Value = value
        if with_notes:
            for row, col, note in (
                (2, 2, "Contract note"), (2, 3, "Client note first"),
                (3, 3, "Client note second"), (2, 4, "Product note"),
                (2, 5, "Model note"), (2, 6, "Service A note"),
                (3, 6, "Service B note"),
            ):
                sheet.Cells(row, col).AddComment(note)
        source.SaveAs(source_path, FileFormat=51, Password="testpass")
        source.Close(False)

        target = excel.Workbooks.Add()
        sheet = target.Worksheets.Item(1)
        sheet.Name = "Testing Project List"
        for column, heading in enumerate(("Project No.", "Client", "Product", "Model", "Service item"), 1):
            sheet.Cells(1, column).Value = heading
        sheet.Cells(5, 8).Value = "以下為新進案件，尚未啟動的案子"
        for column, value in enumerate(("C0022610002", "Client B", "Product B", "Model B", "Service C"), 1):
            sheet.Cells(6, column).Value = value
        target.SaveAs(target_path, FileFormat=51, ReadOnlyRecommended=True)
        target.Close(False)
    finally:
        excel.Quit()
        pythoncom.CoUninitialize()
    return source_path, target_path


class ExcelTransferTest(unittest.TestCase):
    def test_threaded_comment_text_is_read_without_loading_worksheet(self):
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="2026-Oct" r:id="rId1"/></sheets></workbook>')
            archive.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
            archive.writestr("xl/worksheets/_rels/sheet1.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId2" Type="http://schemas.microsoft.com/office/2017/10/relationships/threadedComment" Target="../threadedComments/threadedComment1.xml"/></Relationships>')
            archive.writestr("xl/threadedComments/threadedComment1.xml", '<ThreadedComments xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments"><threadedComment ref="B2"><text>First note</text></threadedComment><threadedComment ref="B2"><text>Reply note</text></threadedComment><threadedComment ref="B3"><text>Unrequested</text></threadedComment></ThreadedComments>')
        stream.seek(0)
        self.assertEqual(_xlsx_notes(stream, {"2026-Oct": {"B2"}}), {"2026-Oct": {"B2": "First note\n\nReply note"}})

    def test_read_only_recommendation_switches_to_writable(self):
        book = MagicMock()
        book.ReadOnly = True
        book.ChangeFileAccess.side_effect = lambda _mode: setattr(book, "ReadOnly", False)
        excel = MagicMock()
        excel.Workbooks.Open.return_value = book
        self.assertIs(_open_target(excel, "target.xlsx", True), book)
        book.ChangeFileAccess.assert_called_once_with(2)
        book.Close.assert_not_called()

    def test_unavailable_write_access_still_blocks_transfer(self):
        book = MagicMock()
        book.ReadOnly = True
        excel = MagicMock()
        excel.Workbooks.Open.return_value = book
        with self.assertRaisesRegex(TransferError, "仍是唯讀"):
            _open_target(excel, "target.xlsx", True)
        book.Close.assert_called_once_with(False)

    def test_wrong_password_fails_without_excel_prompt_or_target_change(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory))
            target_hash = hashlib.sha256(Path(target).read_bytes()).hexdigest()
            with self.assertRaisesRegex(TransferError, "密碼"):
                query(source, target, "wrong-password", "C0012610001")
            self.assertEqual(hashlib.sha256(Path(target).read_bytes()).hexdigest(), target_hash)

    def test_write_then_repeat_skips_without_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory))
            source_hash = hashlib.sha256(Path(source).read_bytes()).hexdigest()
            codes = "C0012610001\nC0022610002"
            before = query(source, target, "testpass", codes)
            self.assertEqual([(item.status, len(item.rows), item.target_row) for item in before.items], [("new", 2, 7), ("same", 1, 6)])
            self.assertTrue(before.can_write)
            write(source, target, "testpass", codes, before)
            after = query(source, target, "testpass", codes)
            self.assertEqual([item.status for item in after.items], ["same", "same"])
            self.assertFalse(after.can_write)
            self.assertEqual(hashlib.sha256(Path(source).read_bytes()).hexdigest(), source_hash)
            Path(source).unlink()

            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.DisplayAlerts = False
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=True, IgnoreReadOnlyRecommended=True)
                sheet = book.Worksheets.Item(1)
                self.assertEqual(sheet.Cells(7, 1).Value2, "C0012610001")
                self.assertTrue(sheet.Range("A7:A8").MergeCells)
                for column in (*range(2, 5), *range(6, 15)):
                    area = sheet.Cells(7, column).MergeArea
                    self.assertEqual((area.Row, area.Column, area.Rows.Count, area.Columns.Count), (7, column, 2, 1))
                self.assertEqual([sheet.Cells(7, column).Value2 for column in (2, 3, 4)],
                                 ["Client A", "Product A", "Model A"])
                self.assertEqual(sheet.Cells(8, 5).Value2, "Service B")
                self.assertFalse(sheet.Cells(9, 1).Value2)
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()

    def test_different_case_fields_block_merge_without_target_change(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory), different_client=True)
            target_hash = hashlib.sha256(Path(target).read_bytes()).hexdigest()
            plan = query(source, target, "testpass", "C0012610001")
            self.assertFalse(plan.can_write)
            self.assertIn("無法合併 B–D 欄", plan.items[0].detail)
            self.assertEqual(hashlib.sha256(Path(target).read_bytes()).hexdigest(), target_hash)

    def test_source_notes_follow_fields_and_merged_case_cells(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory), with_notes=True)
            source_hash = hashlib.sha256(Path(source).read_bytes()).hexdigest()
            plan = query(source, target, "testpass", "C0012610001")
            self.assertIn("Contract note", plan.items[0].rows[0].notes[0])
            write(source, target, "testpass", "C0012610001", plan)
            self.assertEqual(hashlib.sha256(Path(source).read_bytes()).hexdigest(), source_hash)
            self.assertEqual(query(source, target, "testpass", "C0012610001").items[0].status, "same")

            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=True, IgnoreReadOnlyRecommended=True)
                sheet = book.Worksheets.Item(1)
                for address, expected in (
                    ("A7", "Contract note"), ("B7", "Client note first"),
                    ("B7", "Client note second"), ("C7", "Product note"),
                    ("D7", "Model note"), ("E7", "Service A note"),
                    ("E8", "Service B note"),
                ):
                    self.assertIn(expected, sheet.Range(address).Comment.Text())
                self.assertFalse(sheet.Range("B8").Comment)
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()

    def test_existing_target_note_blocks_write_without_saving(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory), with_notes=True)
            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.DisplayAlerts = False
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=False, IgnoreReadOnlyRecommended=True)
                book.Worksheets.Item(1).Cells(7, 5).AddComment("Existing target note")
                book.Save()
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()
            target_hash = hashlib.sha256(Path(target).read_bytes()).hexdigest()
            plan = query(source, target, "testpass", "C0012610001")
            with self.assertRaisesRegex(TransferError, "已有註解"):
                write(source, target, "testpass", "C0012610001", plan)
            self.assertEqual(hashlib.sha256(Path(target).read_bytes()).hexdigest(), target_hash)

    def test_multiple_rows_with_one_e_value_keep_template_height(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory), second_service_blank=True)
            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.DisplayAlerts = False
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=False, IgnoreReadOnlyRecommended=True)
                book.Worksheets.Item(1).Rows(6).RowHeight = 28
                book.Save()
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()

            plan = query(source, target, "testpass", "C0012610001")
            self.assertEqual(len(plan.items[0].rows), 2)
            write(source, target, "testpass", "C0012610001", plan)
            self.assertEqual(query(source, target, "testpass", "C0012610001").items[0].status, "same")

            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=True, IgnoreReadOnlyRecommended=True)
                self.assertEqual(book.Worksheets.Item(1).Rows(7).RowHeight, 28)
                self.assertEqual(book.Worksheets.Item(1).Rows(8).RowHeight, 28)
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()

    def test_existing_f_to_n_value_blocks_merge_without_saving(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory))
            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.DisplayAlerts = False
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=False, IgnoreReadOnlyRecommended=True)
                book.Worksheets.Item(1).Cells(8, 6).Value = "Keep this value"
                book.Save()
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()
            before_hash = hashlib.sha256(Path(target).read_bytes()).hexdigest()
            plan = query(source, target, "testpass", "C0012610001")
            with self.assertRaisesRegex(TransferError, "F–N"):
                write(source, target, "testpass", "C0012610001", plan)
            self.assertEqual(hashlib.sha256(Path(target).read_bytes()).hexdigest(), before_hash)

    def test_new_f_to_n_borders_match_a_for_merged_and_single_row_cases(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory))
            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.DisplayAlerts = False
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=False, IgnoreReadOnlyRecommended=True)
                sheet = book.Worksheets.Item(1)
                sheet.Rows(6).RowHeight = 28
                for edge in (7, 8, 9, 10):
                    border = sheet.Cells(6, 1).Borders(edge)
                    border.LineStyle = 1
                    border.Weight = 2
                    border.Color = 0x336699
                for row in (7, 8, 9):
                    for col in range(6, 15):
                        sheet.Cells(row, col).Interior.Color = 0x00FFFF
                book.Save()
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()

            codes = "C0012610001\nC0032610003"
            plan = query(source, target, "testpass", codes)
            self.assertEqual([(item.target_row, len(item.rows)) for item in plan.items], [(7, 2), (9, 1)])
            write(source, target, "testpass", codes, plan)

            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.DisplayAlerts = False
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=True, IgnoreReadOnlyRecommended=True)
                sheet = book.Worksheets.Item(1)
                for start, count in ((7, 2), (9, 1)):
                    first = sheet.Range(sheet.Cells(start, 1), sheet.Cells(start + count - 1, 1))
                    for row in range(start, start + count):
                        if count > 1:
                            # Excel rounds a requested 20.3 pt to 20.25 pt.
                            self.assertAlmostEqual(sheet.Rows(row).RowHeight, 20.25, delta=0.1)
                        else:
                            self.assertEqual(sheet.Rows(row).RowHeight, 28)
                    for col in range(6, 15):
                        block = sheet.Range(sheet.Cells(start, col), sheet.Cells(start + count - 1, col))
                        self.assertEqual(block.MergeCells, count > 1)
                        for edge in (7, 8, 9, 10):
                            self.assertEqual(block.Borders(edge).LineStyle, first.Borders(edge).LineStyle)
                            self.assertEqual(block.Borders(edge).Weight, first.Borders(edge).Weight)
                            self.assertEqual(block.Borders(edge).Color, first.Borders(edge).Color)
                        self.assertEqual(sheet.Cells(start, col).Interior.Color, 0x00FFFF)
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()

    def test_changed_target_blocks_write(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = make_workbooks(Path(directory))
            before = query(source, target, "testpass", "C0012610001")
            pythoncom.CoInitialize()
            excel = win32com.client.DispatchEx("Excel.Application")
            excel.DisplayAlerts = False
            book = None
            try:
                book = excel.Workbooks.Open(target, ReadOnly=False, IgnoreReadOnlyRecommended=True)
                book.Worksheets.Item(1).Cells(7, 1).Value = "C9992610001"
                book.Save()
            finally:
                if book:
                    book.Close(False)
                excel.Quit()
                pythoncom.CoUninitialize()
            with self.assertRaises(TransferError):
                write(source, target, "testpass", "C0012610001", before)
            updated = query(source, target, "testpass", "C0012610001")
            self.assertEqual(updated.items[0].status, "new")
            self.assertEqual(updated.items[0].target_row, 8)


if __name__ == "__main__":
    unittest.main()
