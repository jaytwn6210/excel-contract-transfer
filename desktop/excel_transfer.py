"""Read only source lookup and guarded writes to the laboratory project list."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import posixpath
import re
from xml.etree import ElementTree
from zipfile import ZipFile


CODE_RE = re.compile(r"^C\d{3}\d{2}(?:0[1-9]|1[0-2])\d{3}$")
FIELDS = ("Contract No", "Client", "Product", "Model", "Service item")
TARGET_FIELDS = ("Project No.", "Client", "Product", "Model", "Service item")
MARKER = "以下為新進案件，尚未啟動的案子"
XL_UP = -4162
XL_PASTE_FORMATS = -4122
XL_READ_WRITE = 2
XL_LINESTYLE_NONE = -4142
XL_OUTER_BORDERS = (7, 8, 9, 10)  # Left, top, bottom, right.
MULTI_SERVICE_ROW_HEIGHT = 20.3


class TransferError(Exception):
    """A validation or Excel access error safe to show to the user."""


@dataclass(frozen=True)
class SourceRow:
    client: str
    product: str
    model: str
    service_item: str
    notes: tuple[str, str, str, str, str] = ("", "", "", "", "")


@dataclass(frozen=True)
class Item:
    code: str
    month: str
    rows: tuple[SourceRow, ...] = ()
    status: str = "error"  # new, same, error
    detail: str = ""
    target_row: int | None = None


@dataclass(frozen=True)
class Plan:
    items: tuple[Item, ...]
    duplicates: int = 0

    @property
    def can_write(self) -> bool:
        return bool(self.items) and all(item.status != "error" for item in self.items) and any(
            item.status == "new" for item in self.items
        )


def parse_codes(raw: str) -> tuple[list[str], int]:
    seen: set[str] = set()
    codes: list[str] = []
    duplicates = 0
    for code in re.split(r"[\s,，;；]+", raw.upper()):
        if not code:
            continue
        if code in seen:
            duplicates += 1
            continue
        seen.add(code)
        codes.append(code)
    return codes, duplicates


def month_for(code: str) -> str:
    return f"20{code[4:6]}-{('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')[int(code[6:8])-1]}"


def _string(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _row_matches(left: SourceRow, right: SourceRow) -> bool:
    return (left.client, left.product, left.model, left.service_item) == (
        right.client, right.product, right.model, right.service_item
    )


def _source_header(sheet: object) -> dict[str, int]:
    columns = {_string(sheet.Cells(1, col).Value2): col for col in range(1, 31)}
    if not all(field in columns for field in FIELDS):
        raise TransferError(f"來源分頁 {sheet.Name} 缺少必要欄位。")
    return columns


def _source_records(workbook: object, valid_codes: list[str]) -> dict[str, tuple[SourceRow, ...]]:
    by_month: dict[str, set[str]] = {}
    for code in valid_codes:
        by_month.setdefault(month_for(code), set()).add(code)
    records: dict[str, list[SourceRow]] = {code: [] for code in valid_codes}
    for month, wanted in by_month.items():
        try:
            sheet = workbook.Worksheets.Item(month)
        except Exception as exc:
            raise TransferError(f"來源檔找不到月份分頁 {month}。") from exc
        columns = _source_header(sheet)
        contract_col = columns["Contract No"]
        last_row = sheet.Cells(sheet.Rows.Count, contract_col).End(XL_UP).Row
        # Read only the whitelisted contract column in one Excel call. The other
        # four fields are read only for requested contracts.
        contract_values = sheet.Range(sheet.Cells(2, contract_col), sheet.Cells(last_row, contract_col)).Value2
        for row, entry in enumerate(contract_values, 2):
            code = _string(entry[0]).upper()
            if code not in wanted:
                continue
            left = min(columns[field] for field in FIELDS[1:])
            right = max(columns[field] for field in FIELDS[1:])
            data = sheet.Range(sheet.Cells(row, left), sheet.Cells(row, right)).Value2[0]
            values = tuple(_string(data[columns[field] - left]) for field in FIELDS[1:])
            notes = tuple(_legacy_note_text(sheet.Cells(row, columns[field])) for field in FIELDS)
            records[code].append(SourceRow(*values, notes=notes))
    return {code: tuple(rows) for code, rows in records.items()}


def _legacy_note_text(cell: object) -> str:
    comment = cell.Comment
    if comment is None:
        return ""
    text = str(comment.Text())
    return text if text.strip() else ""


def _zip_target(base: str, target: str) -> str:
    part = target.lstrip("/") if target.startswith("/") else posixpath.normpath(
        posixpath.join(posixpath.dirname(base), target)
    )
    if part.startswith("../") or part == ".." or part.startswith("/"):
        raise TransferError("來源 Excel 的註解關聯路徑無效。")
    return part


def _xlsx_notes(stream: object, wanted: dict[str, set[str]]) -> dict[str, dict[str, str]]:
    """Read only comment XML for selected cells; do not load raw worksheets again."""
    main_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    doc_rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg_rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    found: dict[str, dict[str, str]] = {name: {} for name in wanted}
    with ZipFile(stream) as archive:
        parts = set(archive.namelist())
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        relationships = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {rel.get("Id"): rel.get("Target", "") for rel in relationships.findall(f"{{{pkg_rel_ns}}}Relationship")}
        for sheet in workbook.findall(f".//{{{main_ns}}}sheet"):
            name = sheet.get("name", "")
            if name not in wanted:
                continue
            target = targets.get(sheet.get(f"{{{doc_rel_ns}}}id"))
            if not target:
                continue
            sheet_part = _zip_target("xl/workbook.xml", target)
            rel_part = posixpath.join(posixpath.dirname(sheet_part), "_rels", posixpath.basename(sheet_part) + ".rels")
            if rel_part not in parts:
                continue
            sheet_rels = ElementTree.fromstring(archive.read(rel_part))
            for rel in sheet_rels.findall(f"{{{pkg_rel_ns}}}Relationship"):
                kind = rel.get("Type", "").lower()
                if not (kind.endswith("/comments") or "threadedcomment" in kind):
                    continue
                note_part = _zip_target(sheet_part, rel.get("Target", ""))
                if note_part not in parts:
                    continue
                note_xml = ElementTree.fromstring(archive.read(note_part))
                for note in note_xml.iter():
                    if note.tag.rsplit("}", 1)[-1] not in {"comment", "threadedComment"}:
                        continue
                    ref = note.get("ref", "").replace("$", "").upper()
                    if ref not in wanted[name]:
                        continue
                    text_nodes = [node for node in note if node.tag.rsplit("}", 1)[-1] == "text"]
                    value = "".join("".join(node.itertext()) for node in text_nodes)
                    if value.strip():
                        old = found[name].get(ref, "")
                        found[name][ref] = f"{old}\n\n{value}" if old else value
    return found


def _target_structure(sheet: object) -> tuple[int, int]:
    headers = tuple(_string(sheet.Cells(1, col).Value2) for col in range(1, 6))
    if headers != TARGET_FIELDS:
        raise TransferError("目標第一頁 A–E 欄標題與預期不符，已停止寫入。")
    found = sheet.Cells.Find(MARKER, LookAt=1)
    if found is None:
        raise TransferError("目標第一頁找不到「以下為新進案件，尚未啟動的案子」。")
    used = sheet.UsedRange
    return int(found.Row), int(used.Row + used.Rows.Count - 1)


def _target_values(sheet: object, row: int) -> tuple[str, ...]:
    return tuple(_string(sheet.Cells(row, col).Value2) for col in range(1, 6))


def _grid_row(grid: tuple, row: int) -> tuple[str, ...]:
    if row < 2 or row - 2 >= len(grid):
        return ("", "", "", "", "")
    return tuple(_string(value) for value in grid[row - 2])


def _target_records(grid: tuple, sheet: object, codes: set[str], last_row: int) -> dict[str, list[tuple[int, tuple[SourceRow, ...]]]]:
    found: dict[str, list[tuple[int, tuple[SourceRow, ...]]]] = {code: [] for code in codes}
    row = 2
    while row <= last_row:
        code = _grid_row(grid, row)[0].upper()
        if code not in codes:
            row += 1
            continue
        start = row
        first_cell = sheet.Cells(start, 1)
        merged_last = start + first_cell.MergeArea.Rows.Count - 1 if first_cell.MergeCells else start
        rows: list[SourceRow] = []
        while row <= last_row:
            values = list(_grid_row(grid, row))
            if row > start and (values[0] or (not any(values) and row > merged_last)):
                break
            if row > start:
                for col in (2, 3, 4):
                    if values[col - 1]:
                        continue
                    cell = sheet.Cells(row, col)
                    if cell.MergeCells:
                        area = cell.MergeArea
                        if area.Row == start and area.Column == col and area.Columns.Count == 1:
                            values[col - 1] = _grid_row(grid, start)[col - 1]
            rows.append(SourceRow(*values[1:]))
            row += 1
        found[code].append((start, tuple(rows)))
    return found


def _blank_block(sheet: object, start: int, count: int) -> bool:
    return all(not any(_target_values(sheet, row)) for row in range(start, start + count))


def _assign_target_rows(grid: tuple, items: list[Item], marker_row: int, last_row: int) -> list[Item]:
    assigned: list[Item] = []
    cursor = marker_row + 1
    limit = last_row + sum(len(item.rows) for item in items) + 1
    for item in items:
        if item.status != "new":
            assigned.append(item)
            continue
        while cursor <= limit and not all(not any(_grid_row(grid, row)) for row in range(cursor, cursor + len(item.rows))):
            cursor += 1
        if cursor > limit:
            raise TransferError("目標檔找不到足夠的連續空白列。")
        assigned.append(replace(item, target_row=cursor, detail=f"新增至第 {cursor} 列"))
        cursor += len(item.rows)
    return assigned


def _build_plan(records: dict[str, tuple[SourceRow, ...]], target: object, codes: list[str], duplicates: int) -> Plan:
    sheet = target.Worksheets.Item(1)
    marker_row, last_row = _target_structure(sheet)
    grid = sheet.Range(sheet.Cells(2, 1), sheet.Cells(last_row, 5)).Value2
    existing = _target_records(grid, sheet, set(codes), last_row)
    items: list[Item] = []
    for code in codes:
        rows = records[code]
        month = month_for(code)
        matches = existing[code]
        if not rows:
            items.append(Item(code, month, detail="來源分頁找不到此編號"))
        elif len(matches) > 1:
            items.append(Item(code, month, rows, detail="目標檔有重複案件，請人工檢查"))
        elif matches:
            start, old_rows = matches[0]
            if len(rows) == len(old_rows) and all(_row_matches(a, b) for a, b in zip(rows, old_rows)):
                items.append(Item(code, month, rows, "same", "已存在且內容相同，略過", start))
            else:
                items.append(Item(code, month, rows, detail="目標已有此編號但內容不同，請人工檢查", target_row=start))
        else:
            case_fields = {(entry.client, entry.product, entry.model) for entry in rows}
            if len(case_fields) > 1:
                items.append(Item(code, month, rows, detail="同一案件的 Client、Product、Model 不一致，無法合併 B–D 欄，請人工檢查"))
            else:
                items.append(Item(code, month, rows, "new"))
    return Plan(tuple(_assign_target_rows(grid, items, marker_row, last_row)), duplicates)


def _source_records_from_xlsx(path: str, password: str, valid_codes: list[str]) -> dict[str, tuple[SourceRow, ...]]:
    """Read the requested fields without launching Excel or retaining source bytes."""
    from io import BytesIO
    import msoffcrypto
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    wanted_by_month: dict[str, set[str]] = {}
    for code in valid_codes:
        wanted_by_month.setdefault(month_for(code), set()).add(code)
    records: dict[str, list[SourceRow]] = {code: [] for code in valid_codes}
    note_targets: dict[str, dict[str, tuple[str, int, int]]] = {}
    decrypted = BytesIO()
    workbook = None
    try:
        with open(path, "rb") as source_file:
            encrypted_file = msoffcrypto.OfficeFile(source_file)
            if encrypted_file.is_encrypted():
                try:
                    encrypted_file.load_key(password=password, verify_password=True)
                    encrypted_file.decrypt(decrypted)
                except Exception as exc:
                    raise TransferError("來源 Excel 密碼不正確，或檔案無法解密。請在程式中修正密碼後重試。") from exc
                decrypted.seek(0)
                workbook = load_workbook(decrypted, read_only=True, data_only=True)
            else:
                workbook = load_workbook(source_file, read_only=True, data_only=True)
            for month, wanted in wanted_by_month.items():
                if month not in workbook.sheetnames:
                    raise TransferError(f"來源檔找不到月份分頁 {month}。")
                sheet = workbook[month]
                row_iter = sheet.iter_rows(values_only=True)
                headers = next(row_iter, ())
                columns = {_string(value): index for index, value in enumerate(headers[:30])}
                if not all(field in columns for field in FIELDS):
                    raise TransferError(f"來源分頁 {month} 缺少必要欄位。")
                note_targets[month] = {}
                for source_row, values in enumerate(row_iter, 2):
                    code = _string(values[columns["Contract No"]] if columns["Contract No"] < len(values) else None).upper()
                    if code not in wanted:
                        continue
                    fields = [
                        _string(values[columns[field]] if columns[field] < len(values) else None)
                        for field in FIELDS[1:]
                    ]
                    record_index = len(records[code])
                    records[code].append(SourceRow(*fields))
                    for field_index, field in enumerate(FIELDS):
                        ref = f"{get_column_letter(columns[field] + 1)}{source_row}"
                        note_targets[month][ref] = (code, record_index, field_index)
            workbook.close()
            workbook = None
            note_stream = decrypted if decrypted.getbuffer().nbytes else source_file
            note_stream.seek(0)
            notes = _xlsx_notes(note_stream, {month: set(refs) for month, refs in note_targets.items()})
            for month, by_ref in notes.items():
                for ref, note in by_ref.items():
                    code, record_index, field_index = note_targets[month][ref]
                    record = records[code][record_index]
                    updated = list(record.notes)
                    updated[field_index] = note
                    records[code][record_index] = replace(record, notes=tuple(updated))
        return {code: tuple(rows) for code, rows in records.items()}
    except TransferError:
        raise
    except Exception as exc:
        raise TransferError(f"來源 Excel 無法讀取：{exc}") from exc
    finally:
        if workbook is not None:
            workbook.close()
        decrypted.close()


def _excel():
    import win32com.client

    app = win32com.client.DispatchEx("Excel.Application")
    app.Visible = False
    app.DisplayAlerts = False
    app.AskToUpdateLinks = False
    app.EnableEvents = False
    try:
        app.AutomationSecurity = 3  # Disable macros in opened workbooks.
    except Exception:
        pass
    return app


def _open_source(excel: object, path: str, password: str):
    try:
        return excel.Workbooks.Open(path, UpdateLinks=0, ReadOnly=True, Password=password, IgnoreReadOnlyRecommended=True, AddToMru=False)
    except Exception as exc:
        raise TransferError("來源檔無法開啟。請檢查路徑、權限及密碼。") from exc


def _open_target(excel: object, path: str, writable: bool):
    try:
        book = excel.Workbooks.Open(path, UpdateLinks=0, ReadOnly=not writable, IgnoreReadOnlyRecommended=True, AddToMru=False, Notify=False)
    except Exception as exc:
        raise TransferError("目標檔無法開啟。請檢查路徑及共用檔案狀態。") from exc
    if writable and book.ReadOnly:
        # Some workbooks still open read-only despite IgnoreReadOnlyRecommended.
        # ChangeFileAccess is Excel's programmatic equivalent of selecting No
        # on the read-only recommendation. It must not save the workbook.
        try:
            book.ChangeFileAccess(XL_READ_WRITE)
        except Exception as exc:
            book.Close(False)
            raise TransferError("目標檔無法切換為可寫狀態；請確認沒有其他使用者正在編輯，並檢查共用檔案權限。") from exc
        if book.ReadOnly:
            book.Close(False)
            raise TransferError("目標檔仍是唯讀狀態；請確認沒有其他使用者正在編輯，並檢查共用檔案權限。")
    return book


def _validate_paths(source_path: str, target_path: str, password: str) -> None:
    if not source_path or not Path(source_path).is_file():
        raise TransferError("請選取可讀取的來源 Excel 檔案。")
    if not target_path or not Path(target_path).is_file():
        raise TransferError("請選取可讀取的目標 Excel 檔案。")
    if not password:
        raise TransferError("請輸入來源 Excel 開啟密碼。")
    if Path(source_path).resolve() == Path(target_path).resolve():
        raise TransferError("來源檔與目標檔不得相同。")


def _run(source_path: str, target_path: str, password: str, raw_codes: str, expected: Plan | None) -> Plan:
    import pythoncom

    _validate_paths(source_path, target_path, password)
    codes, duplicates = parse_codes(raw_codes)
    if not codes:
        raise TransferError("請先輸入至少一個 Contract No。")
    if any(not CODE_RE.fullmatch(code) for code in codes):
        return Plan(tuple(Item(code, "—", detail="編號格式錯誤") for code in codes), duplicates)
    records = None if Path(source_path).suffix.lower() == ".xls" else _source_records_from_xlsx(source_path, password, codes)
    pythoncom.CoInitialize()
    excel = source = target = None
    try:
        excel = _excel()
        if records is None:  # Legacy .xls retains the Excel reader.
            source = _open_source(excel, source_path, password)
            records = _source_records(source, codes)
        target = _open_target(excel, target_path, expected is not None)
        plan = _build_plan(records, target, codes, duplicates)
        if expected is not None:
            if plan != expected:
                raise TransferError("來源或目標資料已變更，請重新查詢後再寫入。")
            if not plan.can_write:
                raise TransferError("目前沒有可寫入的案件，或有需人工處理的錯誤。")
            _apply_plan(excel, target.Worksheets.Item(1), plan)
            target.Save()
        return plan
    except TransferError:
        raise
    except Exception as exc:
        raise TransferError(f"Excel 作業失敗：{exc}") from exc
    finally:
        if source is not None:
            source.Close(False)
        if target is not None:
            target.Close(False)
        if excel is not None:
            excel.Quit()
        pythoncom.CoUninitialize()


def query(source_path: str, target_path: str, password: str, raw_codes: str) -> Plan:
    return _run(source_path, target_path, password, raw_codes, None)


def write(source_path: str, target_path: str, password: str, raw_codes: str, expected: Plan) -> Plan:
    return _run(source_path, target_path, password, raw_codes, expected)


def _template_row(sheet: object, marker_row: int, last_row: int) -> int | None:
    for row in range(marker_row + 1, last_row + 1):
        cell = sheet.Cells(row, 1)
        if _string(cell.Value2) and not cell.MergeCells:
            return row
    return None


def _case_merge_ranges(sheet: object, start: int, count: int) -> list[object]:
    """Check every planned merge before changing the workbook."""
    if count < 2:
        return []
    ranges = []
    for col in (1, 2, 3, 4, *range(6, 15)):
        block = sheet.Range(sheet.Cells(start, col), sheet.Cells(start + count - 1, col))
        for row in range(start, start + count):
            cell = sheet.Cells(row, col)
            if cell.MergeCells:
                area = cell.MergeArea
                if (area.Row, area.Column, area.Rows.Count, area.Columns.Count) != (start, col, count, 1):
                    raise TransferError(f"第 {start}–{start + count - 1} 列的 {col} 欄已有不同範圍的合併儲存格，已停止寫入。")
            elif col >= 6 and (_string(cell.Value2) or cell.HasFormula):
                raise TransferError(f"第 {start}–{start + count - 1} 列的 F–N 欄已有資料或公式，已停止寫入以避免覆蓋。")
        ranges.append(block)
    return ranges


def _match_case_borders(sheet: object, start: int, count: int) -> None:
    """Give each new F–N case block the same outer border as its A block."""
    first = sheet.Range(sheet.Cells(start, 1), sheet.Cells(start + count - 1, 1))
    for col in range(6, 15):
        destination = sheet.Range(sheet.Cells(start, col), sheet.Cells(start + count - 1, col))
        for edge in XL_OUTER_BORDERS:
            source_border = first.Borders(edge)
            target_border = destination.Borders(edge)
            style = source_border.LineStyle
            if style is None:
                continue
            target_border.LineStyle = style
            if style != XL_LINESTYLE_NONE:
                target_border.Weight = source_border.Weight
                target_border.Color = source_border.Color


def _planned_notes(item: Item) -> list[tuple[int, int, str]]:
    assert item.target_row is not None
    planned: list[tuple[int, int, str]] = []
    for col in range(1, 5):
        entries = [(offset, row.notes[col - 1]) for offset, row in enumerate(item.rows) if row.notes[col - 1]]
        if entries:
            text = entries[0][1] if len(entries) == 1 and entries[0][0] == 0 else "\n\n".join(
                f"來源第 {offset + 1} 筆：\n{note}" for offset, note in entries
            )
            planned.append((item.target_row, col, text))
    for offset, row in enumerate(item.rows):
        if row.notes[4]:
            planned.append((item.target_row + offset, 5, row.notes[4]))
    if any(len(text) > 32767 for _, _, text in planned):
        raise TransferError(f"{item.code} 的註解過長，已停止寫入以避免截斷。")
    return planned


def _apply_plan(excel: object, sheet: object, plan: Plan) -> None:
    marker_row, last_row = _target_structure(sheet)
    template = _template_row(sheet, marker_row, last_row)
    for item in plan.items:
        if item.status != "new":
            continue
        assert item.target_row is not None
        if not _blank_block(sheet, item.target_row, len(item.rows)):
            raise TransferError(f"{item.code} 的預定列已被占用，請重新查詢。")
        merge_ranges = _case_merge_ranges(sheet, item.target_row, len(item.rows))
        note_plan = _planned_notes(item)
        for row in range(item.target_row, item.target_row + len(item.rows)):
            for col in range(1, 6):
                if sheet.Cells(row, col).Comment is not None:
                    raise TransferError(f"{item.code} 的目標儲存格已有註解，已停止寫入以避免覆蓋。")
        has_multiple_services = sum(bool(_string(entry.service_item)) for entry in item.rows) > 1
        for offset, source_row in enumerate(item.rows):
            row = item.target_row + offset
            if template is not None:
                sheet.Range(sheet.Cells(template, 1), sheet.Cells(template, 5)).Copy()
                sheet.Range(sheet.Cells(row, 1), sheet.Cells(row, 5)).PasteSpecial(Paste=XL_PASTE_FORMATS)
                sheet.Rows(row).RowHeight = sheet.Rows(template).RowHeight
                excel.CutCopyMode = False
            if has_multiple_services:
                sheet.Rows(row).RowHeight = MULTI_SERVICE_ROW_HEIGHT
            values = (item.code if offset == 0 else "", source_row.client, source_row.product, source_row.model, source_row.service_item)
            for col, value in enumerate(values, 1):
                if offset and col <= 4:
                    continue
                sheet.Cells(row, col).Value = value
        for block in merge_ranges:
            if not block.MergeCells:
                block.Merge()
        for row, col, note in note_plan:
            sheet.Cells(row, col).AddComment(note)
        _match_case_borders(sheet, item.target_row, len(item.rows))
