# """Flexible streaming reader for single-sheet and multi-sheet master DBs."""
# from io import BytesIO

# from pathlib import Path
# import pandas as pd

# from .schema import CANONICAL_COLUMNS


# PLACEHOLDERS = {"", "na", "n/a", "none", "null", "nan", "nil"}

# HEADER_ALIASES = {
#     "extra field": "Extra Field",
#     "company": "Company Name",
#     "company name": "Company Name",
#     "first name": "First Name",
#     "last name": "Last Name",
#     "job title": "Job Title",
#     "title": "Job Title",
#     "email": "Email",
#     "email address": "Email",
#     "email status": "Email Status",
#     "phone": "Phone Number",
#     "phone number": "Phone Number",
#     "website": "Website",
#     "company website": "Website",
#     "employee size": "Employee Size",
#     "revenue size": "Revenue Size",
#     "industry": "Industry",
#     "physical address": "Physical Address",
#     "address": "Physical Address",
#     "city": "City",
#     "state": "State",
#     "zipcode": "Zip Code",
#     "zip code": "Zip Code",
#     "postal code": "Zip Code",
#     "country": "Country",
#     "linkedin id": "LinkedIn Link",
#     "linkedin link": "LinkedIn Link",
#     "linkedin url": "LinkedIn Link",
#     "level": "Level",
#     "department": "Department",
#     "job function": "Job Function",
#     "employee category": "Employee Category",
#     "revenue category": "Revenue Category",
# }

# HEADER_WORDS = set(HEADER_ALIASES)

# LAYOUT_18 = [
#     "Extra Field", "Company Name", "First Name", "Last Name", "Job Title",
#     "Email", "Email Status", "Phone Number", "Website", "Employee Size",
#     "Revenue Size", "Industry", "Physical Address", "City", "State",
#     "Zip Code", "Country", "LinkedIn Link",
# ]

# LAYOUT_16 = [
#     "Extra Field", "Company Name", "First Name", "Last Name", "Job Title",
#     "Email", "Phone Number", "Website", "Employee Size", "Industry",
#     "Physical Address", "City", "State", "Zip Code", "Country",
#     "LinkedIn Link",
# ]

# LAYOUTS = {16: LAYOUT_16, 18: LAYOUT_18}


# def _clean(value):
#     if value is None:
#         return ""
#     try:
#         if pd.isna(value):
#             return ""
#     except (TypeError, ValueError):
#         pass

#     value = str(value).strip()
#     return "" if value.casefold() in PLACEHOLDERS else value


# def _normalize(value):
#     return " ".join(str(value or "").strip().casefold().split())


# def _header_positions(values):
#     positions = {}
#     for index, value in enumerate(values):
#         canonical = HEADER_ALIASES.get(_normalize(value))
#         if canonical and canonical not in positions:
#             positions[canonical] = index
#     return positions


# def _looks_like_header(values):
#     return sum(_normalize(v) in HEADER_WORDS for v in values) >= 3


# def _empty_record():
#     return {column: "" for column in CANONICAL_COLUMNS}


# def _record_from_headers(values, positions):
#     record = _empty_record()
#     for canonical, position in positions.items():
#         if position < len(values):
#             record[canonical] = _clean(values[position])
#     return record


# def _record_from_layout(values, layout):
#     record = _empty_record()
#     for position, canonical in enumerate(layout):
#         if position < len(values):
#             record[canonical] = _clean(values[position])
#     return record


# def iter_flexible_master_batches(source, batch_size=5000):
#     """Stream legacy or flexible master workbooks in batches."""
#     from openpyxl import load_workbook

#     from .master_db import iter_master_database_batches

#     if not isinstance(batch_size, int) or batch_size < 1:
#         raise ValueError("batch_size must be a positive integer.")

#     if hasattr(source, "getvalue"):
#         excel_source = BytesIO(source.getvalue())
#         filename = source.name
#     else:
#         excel_source = Path(source)
#         filename = excel_source.name

#     book = load_workbook(excel_source, read_only=True, data_only=True)

#     legacy_sheets = {"Sheet1", "Sheet3", "Sheet4"}

#     if legacy_sheets.issubset(set(book.sheetnames)):
#         book.close()
#         yield from iter_master_database_batches(source, batch_size)
#         return

#     output_columns = (
#         ["__sophic_row_id"] + CANONICAL_COLUMNS
#         + ["__source_file", "__source_sheet", "__source_row", "__db_status"]
#     )

#     batch = []
#     next_id = 1

#     try:
#         for ws in book.worksheets:
#             first_row = next(
#                 ws.iter_rows(min_row=1, max_row=1, values_only=True), ()
#             )
#             first_row = tuple(first_row or ())
#             has_header = _looks_like_header(first_row)

#             if has_header:
#                 positions = _header_positions(first_row)
#                 if not positions:
#                     raise ValueError(
#                         f"Could not identify columns in sheet '{ws.title}'."
#                     )
#                 layout = None
#                 start_row = 2
#             else:
#                 layout = LAYOUTS.get(ws.max_column)
#                 if layout is None:
#                     raise ValueError(
#                         f"Sheet '{ws.title}' has no recognizable header "
#                         f"and {ws.max_column} columns. Expected headers "
#                         "or a supported 16- or 18-column layout."
#                     )
#                 positions = None
#                 start_row = 1

#             for row_number, values in enumerate(
#                 ws.iter_rows(min_row=start_row, values_only=True),
#                 start=start_row,
#             ):
#                 if not values or all(_clean(v) == "" for v in values):
#                     continue

#                 record = (
#                     _record_from_headers(values, positions)
#                     if has_header
#                     else _record_from_layout(values, layout)
#                 )

#                 record.update({
#                     "__sophic_row_id": next_id,
#                     "__source_file": filename,
#                     "__source_sheet": ws.title,
#                     "__source_row": str(row_number),
#                     "__db_status": "",
#                 })

#                 batch.append(record)
#                 next_id += 1

#                 if len(batch) >= batch_size:
#                     yield pd.DataFrame(batch, columns=output_columns)
#                     batch = []

#         if batch:
#             yield pd.DataFrame(batch, columns=output_columns)

#     finally:
#         book.close()


"""
Flexible master database reader.

All worksheet detection and column mapping are handled
centrally by master_db.py.
"""


def iter_flexible_master_batches(source, batch_size=5000):
    """
    Compatibility wrapper for the dynamic master database reader.

    Supports:
    - Single-sheet workbooks
    - Multi-sheet workbooks
    - Arbitrary worksheet names
    - Header-based worksheets
    - Supported headerless positional layouts
    - Different column counts across worksheets
    - Streaming batches
    """

    from .master_db import iter_master_database_batches

    yield from iter_master_database_batches(
        source,
        batch_size=batch_size,
    )
