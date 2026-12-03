# """Dedicated reader for the Sophic three-sheet master database."""
# from io import BytesIO
# from pathlib import Path

# import pandas as pd

# from .schema import CANONICAL_COLUMNS


# PLACEHOLDERS = {"", "na", "n/a", "none", "null", "nan", "nil"}


# def _clean(value):
#     if pd.isna(value):
#         return ""
#     value = str(value).strip()
#     return "" if value.casefold() in PLACEHOLDERS else value


# def _source_details(source):
#     """Support both Streamlit uploads and local file paths."""
#     if hasattr(source, "getvalue"):
#         return BytesIO(source.getvalue()), source.name
#     path = Path(source)
#     return path, path.name


# def read_master_database(source):
#     """
#     Read Sheet1 and Sheet3 as headerless contact data.
#     Read Sheet4 using its actual header row.
#     Preserve every source row and the Sheet3 old status.
#     """
#     excel_source, filename = _source_details(source)
#     book = pd.ExcelFile(excel_source, engine="openpyxl")

#     required = {"Sheet1", "Sheet3", "Sheet4"}
#     missing = required - set(book.sheet_names)
#     if missing:
#         raise ValueError(
#             "Master database is missing expected sheets: "
#             + ", ".join(sorted(missing))
#         )

#     records = []
#     inspections = []

#     # Headerless sheets: positions confirmed from the actual workbook.
#     positional_sheets = {
#         "Sheet1": {"Company Name": 1, "First Name": 2, "Last Name": 3,
#                    "Job Title": 4, "LinkedIn Link": 17},
#         "Sheet3": {"Company Name": 1, "First Name": 2, "Last Name": 3,
#                    "Job Title": 4, "LinkedIn Link": 17},
#     }

#     for sheet, mapping in positional_sheets.items():
#         frame = pd.read_excel(
#             book, sheet_name=sheet, header=None,
#             dtype=str, keep_default_na=False, engine="openpyxl"
#         )

#         if len(frame.columns) < 18:
#             raise ValueError(
#                 f"{sheet} has {len(frame.columns)} columns; expected at least 18."
#             )

#         inspections.append({
#             "Source File": filename,
#             "Sheet": sheet,
#             "Rows": len(frame),
#             "Columns": len(frame.columns),
#             "Import Mode": "Headerless contact records",
#         })

#         for index, source_row in frame.iterrows():
#             record = {column: "" for column in CANONICAL_COLUMNS}

#             for canonical, position in mapping.items():
#                 record[canonical] = _clean(source_row.iloc[position])

#             status = _clean(source_row.iloc[0]) if sheet == "Sheet3" else ""

#             record.update({
#                 "__source_file": filename,
#                 "__source_sheet": sheet,
#                 "__source_row": str(index + 1),
#                 "__db_status": status,
#             })
#             records.append(record)

#     # Sheet4 has a real header row.
#     frame = pd.read_excel(
#         book, sheet_name="Sheet4", header=0,
#         dtype=str, keep_default_na=False, engine="openpyxl"
#     )

#     header_map = {
#         "extra field": "Extra Field",
#         "company name": "Company Name",
#         "first name": "First Name",
#         "last name": "Last Name",
#         "job title": "Job Title",
#         "email": "Email",
#         "phone number": "Phone Number",
#         "website": "Website",
#         "employee size": "Employee Size",
#         "industry": "Industry",
#         "physical address": "Physical Address",
#         "city": "City",
#         "state": "State",
#         "zipcode": "Zip Code",
#         "zip code": "Zip Code",
#         "country": "Country",
#         "linkedin id": "LinkedIn Link",
#         "linkedin link": "LinkedIn Link",
#     }

#     actual_headers = {
#         str(column).strip().casefold(): column for column in frame.columns
#     }

#     inspections.append({
#         "Source File": filename,
#         "Sheet": "Sheet4",
#         "Rows": len(frame),
#         "Columns": len(frame.columns),
#         "Import Mode": "Header row detected",
#     })

#     for index, source_row in frame.iterrows():
#         record = {column: "" for column in CANONICAL_COLUMNS}

#         for header, canonical in header_map.items():
#             source_column = actual_headers.get(header)
#             if source_column is not None and not record[canonical]:
#                 record[canonical] = _clean(source_row[source_column])

#         record.update({
#             "__source_file": filename,
#             "__source_sheet": "Sheet4",
#             "__source_row": str(index + 2),
#             "__db_status": "",
#         })
#         records.append(record)

#     result = pd.DataFrame(records)
#     result.insert(0, "__sophic_row_id", range(1, len(result) + 1))

#     return result, pd.DataFrame(inspections)


# def iter_master_database_batches(source, batch_size=5000):
#     """
#     Stream the three-sheet master database in batches.

#     Records are read directly from Excel in read-only mode.
#     Stable row IDs continue across all three sheets.
#     """
#     from openpyxl import load_workbook

#     if not isinstance(batch_size, int) or batch_size < 1:
#         raise ValueError("batch_size must be a positive integer.")

#     excel_source, filename = _source_details(source)
#     book = load_workbook(
#         excel_source,
#         read_only=True,
#         data_only=True,
#     )

#     required = {"Sheet1", "Sheet3", "Sheet4"}
#     missing = required - set(book.sheetnames)

#     if missing:
#         book.close()
#         raise ValueError(
#             "Master database is missing expected sheets: "
#             + ", ".join(sorted(missing))
#         )

#     batch = []
#     next_id = 1

#     positional_sheets = {
#         "Sheet1": {"Company Name": 1, "First Name": 2, "Last Name": 3,
#                    "Job Title": 4, "LinkedIn Link": 17},
#         "Sheet3": {"Company Name": 1, "First Name": 2, "Last Name": 3,
#                    "Job Title": 4, "LinkedIn Link": 17},
#     }

#     header_map = {
#         "extra field": "Extra Field",
#         "company name": "Company Name",
#         "first name": "First Name",
#         "last name": "Last Name",
#         "job title": "Job Title",
#         "email": "Email",
#         "phone number": "Phone Number",
#         "website": "Website",
#         "employee size": "Employee Size",
#         "industry": "Industry",
#         "physical address": "Physical Address",
#         "city": "City",
#         "state": "State",
#         "zipcode": "Zip Code",
#         "zip code": "Zip Code",
#         "country": "Country",
#         "linkedin id": "LinkedIn Link",
#         "linkedin link": "LinkedIn Link",
#     }

#     output_columns = (
#         ["__sophic_row_id"]
#         + CANONICAL_COLUMNS
#         + [
#             "__source_file",
#             "__source_sheet",
#             "__source_row",
#             "__db_status",
#         ]
#     )

#     try:
#         for sheet, mapping in positional_sheets.items():
#             ws = book[sheet]

#             if ws.max_column < 18:
#                 raise ValueError(
#                     f"{sheet} has {ws.max_column} columns; expected at least 18."
#                 )

#             for row_number, values in enumerate(
#                 ws.iter_rows(min_col=1, max_col=18, values_only=True),
#                 start=1,
#             ):
#                 record = {column: "" for column in CANONICAL_COLUMNS}

#                 for canonical, position in mapping.items():
#                     record[canonical] = _clean(values[position])

#                 record.update({
#                     "__sophic_row_id": next_id,
#                     "__source_file": filename,
#                     "__source_sheet": sheet,
#                     "__source_row": str(row_number),
#                     "__db_status": (
#                         _clean(values[0]) if sheet == "Sheet3" else ""
#                     ),
#                 })

#                 batch.append(record)
#                 next_id += 1

#                 if len(batch) >= batch_size:
#                     yield pd.DataFrame(batch, columns=output_columns)
#                     batch = []

#         ws = book["Sheet4"]

#         header_values = next(
#             ws.iter_rows(min_row=1, max_row=1, values_only=True),
#             (),
#         )

#         actual_headers = {
#             str(value).strip().casefold(): index
#             for index, value in enumerate(header_values)
#             if value is not None
#         }

#         for row_number, values in enumerate(
#             ws.iter_rows(min_row=2, values_only=True),
#             start=2,
#         ):
#             record = {column: "" for column in CANONICAL_COLUMNS}

#             for header, canonical in header_map.items():
#                 position = actual_headers.get(header)

#                 if position is not None and position < len(values):
#                     if not record[canonical]:
#                         record[canonical] = _clean(values[position])

#             record.update({
#                 "__sophic_row_id": next_id,
#                 "__source_file": filename,
#                 "__source_sheet": "Sheet4",
#                 "__source_row": str(row_number),
#                 "__db_status": "",
#             })

#             batch.append(record)
#             next_id += 1

#             if len(batch) >= batch_size:
#                 yield pd.DataFrame(batch, columns=output_columns)
#                 batch = []

#         if batch:
#             yield pd.DataFrame(batch, columns=output_columns)

#     finally:
#         book.close()

"""Dynamic Excel master database reader for Sophic."""

from io import BytesIO
from pathlib import Path

import pandas as pd

from openpyxl import load_workbook

from .schema import CANONICAL_COLUMNS


PLACEHOLDERS = {
    "", "na", "n/a", "none", "null", "nan", "nil"
}


# Recognized Excel column names.
HEADER_MAP = {
    "extra field": "Extra Field",
    "company": "Company Name",
    "company name": "Company Name",
    "organization": "Company Name",
    "organization name": "Company Name",

    "first name": "First Name",
    "firstname": "First Name",
    "last name": "Last Name",
    "lastname": "Last Name",

    "job title": "Job Title",
    "title": "Job Title",

    "email": "Email",
    "email address": "Email",
    "email status": "Email Status",

    "phone": "Phone Number",
    "phone number": "Phone Number",
    "telephone": "Phone Number",
    "mobile": "Phone Number",

    "website": "Website",
    "company website": "Website",
    "domain": "Website",

    "industry": "Industry",
    "employee size": "Employee Size",
    "employees": "Employee Size",
    "revenue size": "Revenue Size",
    "revenue": "Revenue Size",

    "physical address": "Physical Address",
    "address": "Physical Address",

    "city": "City",
    "state": "State",
    "zip": "Zip Code",
    "zipcode": "Zip Code",
    "zip code": "Zip Code",
    "postal code": "Zip Code",

    "country": "Country",

    "linkedin": "LinkedIn Link",
    "linkedin id": "LinkedIn Link",
    "linkedin link": "LinkedIn Link",
    "linkedin url": "LinkedIn Link",

    "level": "Level",
    "department": "Department",
    "job function": "Job Function",
    "employee category": "Employee Category",
    "revenue category": "Revenue Category",
}


# Legacy positional layout for headerless Sophic databases.
# Positions are zero-based.
POSITIONAL_MAPPING = {
    "Extra Field": 0,
    "Company Name": 1,
    "First Name": 2,
    "Last Name": 3,
    "Job Title": 4,
    "Email": 5,
    "Phone Number": 6,
    "Website": 7,
    "Employee Size": 8,
    "Revenue Size": 9,
    "Industry": 10,
    "Physical Address": 11,
    "City": 12,
    "State": 13,
    "Zip Code": 14,
    "Country": 15,
}


OUTPUT_COLUMNS = (
    ["__sophic_row_id"]
    + CANONICAL_COLUMNS
    + [
        "__source_file",
        "__source_sheet",
        "__source_row",
        "__db_status",
    ]
)


def _clean(value):

    if value is None:
        return ""

    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass

    value = str(value).strip()

    if value.casefold() in PLACEHOLDERS:
        return ""

    return value


def _source_details(source):
    """Support Streamlit uploads and local Excel paths."""

    if hasattr(source, "getvalue"):
        return BytesIO(source.getvalue()), source.name

    path = Path(source)

    return path, path.name


def _empty_record():

    return {
        column: ""
        for column in CANONICAL_COLUMNS
    }


def _normalize_header(value):

    return str(value).strip().casefold() if value is not None else ""


def _detect_sheet_structure(first_row):
    """
    Detect whether a worksheet has a header row.

    A recognized header identifies a header-based worksheet.
    Otherwise, use the legacy positional layout.
    """

    headers = {}

    for index, value in enumerate(first_row):

        normalized = _normalize_header(value)

        if normalized in HEADER_MAP:
            headers[normalized] = index

    if headers:
        return "header", headers

    return "positional", {}


def _map_header_row(values, headers):

    record = _empty_record()

    for header, canonical in HEADER_MAP.items():

        position = headers.get(header)

        if position is None:
            continue

        if position >= len(values):
            continue

        if not record[canonical]:

            record[canonical] = _clean(
                values[position]
            )

    return record


def _map_positional_row(values):

    record = _empty_record()

    for canonical, position in POSITIONAL_MAPPING.items():

        if position < len(values):

            record[canonical] = _clean(
                values[position]
            )

    return record


def _is_empty_row(values):

    return not any(
        _clean(value)
        for value in values
    )


def _build_record(
    values,
    mode,
    headers,
    filename,
    sheet_name,
    source_row,
    row_id,
):

    if mode == "header":
        record = _map_header_row(values, headers)

    else:
        record = _map_positional_row(values)

    # Preserve Sheet3's legacy old-status behavior
    # without depending on the worksheet name.
        # Preserve the legacy "old" marker only when explicitly present.
    status = ""

    if mode == "positional" and values:
        first_value = _clean(values[0])

        if first_value.casefold() == "old":
            status = "old"

    record.update({
        "__sophic_row_id": row_id,
        "__source_file": filename,
        "__source_sheet": sheet_name,
        "__source_row": str(source_row),
        "__db_status": status,
    })

    return record

def iter_master_database_batches(source, batch_size=5000):
    """
    Dynamically process ALL worksheets.

    No fixed worksheet names.
    No fixed worksheet count.
    No fixed minimum column count.

    Header-based sheets are mapped by column names.
    Headerless sheets use the legacy Sophic positional layout.
    """

    if not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError(
            "batch_size must be a positive integer."
        )

    excel_source, filename = _source_details(source)

    book = load_workbook(
        excel_source,
        read_only=True,
        data_only=True,
    )

    batch = []

    next_id = 1

    try:

        sheet_names = book.sheetnames

        if not sheet_names:
            raise ValueError(
                "The uploaded workbook contains no worksheets."
            )

        print(
            f"\n[SOPHIC] Workbook: {filename}"
        )

        print(
            f"[SOPHIC] Worksheets detected: {len(sheet_names)}"
        )

        # Automatically process every worksheet.
        for sheet_name in sheet_names:

            ws = book[sheet_name]

            print(
                f"\n[SOPHIC] Inspecting worksheet: {sheet_name}"
            )

            rows = ws.iter_rows(values_only=True)

            first_row = next(rows, None)

            if first_row is None:
                print(
                    f"[SOPHIC] Skipping empty worksheet: {sheet_name}"
                )
                continue

            mode, headers = _detect_sheet_structure(
                first_row
            )

            print(
                f"[SOPHIC] Import mode: {mode}"
            )

            print(
                f"[SOPHIC] Detected columns: {ws.max_column}"
            )

            if mode == "header":

                data_rows = enumerate(
                    rows,
                    start=2,
                )

            else:

                # The first row is actual data.
                def include_first_row():
                    yield 1, first_row

                    for number, values in enumerate(
                        rows,
                        start=2,
                    ):
                        yield number, values

                data_rows = include_first_row()

            sheet_records = 0

            for row_number, values in data_rows:

                if _is_empty_row(values):
                    continue

                record = _build_record(
                    values=values,
                    mode=mode,
                    headers=headers,
                    filename=filename,
                    sheet_name=sheet_name,
                    source_row=row_number,
                    row_id=next_id,
                )

                batch.append(record)

                next_id += 1
                sheet_records += 1

                if len(batch) >= batch_size:

                    yield pd.DataFrame(
                        batch,
                        columns=OUTPUT_COLUMNS,
                    )

                    batch = []

            print(
                f"[SOPHIC] Records imported from "
                f"{sheet_name}: {sheet_records}"
            )

        # Deliver remaining records.
        if batch:

            yield pd.DataFrame(
                batch,
                columns=OUTPUT_COLUMNS,
            )

        print(
            f"\n[SOPHIC] Total records processed: {next_id - 1}"
        )

    finally:

        book.close()


def read_master_database(source):
    """
    Non-streaming reader using the same dynamic logic.

    Returns:
        result DataFrame
        inspection DataFrame
    """

    batches = list(
        iter_master_database_batches(
            source,
            batch_size=5000,
        )
    )

    if batches:

        result = pd.concat(
            batches,
            ignore_index=True,
        )

    else:

        result = pd.DataFrame(
            columns=OUTPUT_COLUMNS
        )

    inspections = []

    excel_source, filename = _source_details(source)

    book = load_workbook(
        excel_source,
        read_only=True,
        data_only=True,
    )

    try:

        for sheet_name in book.sheetnames:

            ws = book[sheet_name]

            rows = ws.iter_rows(values_only=True)

            first_row = next(rows, None)

            if first_row is None:

                inspections.append({
                    "Source File": filename,
                    "Sheet": sheet_name,
                    "Rows": 0,
                    "Columns": 0,
                    "Import Mode": "Empty worksheet",
                })

                continue

            mode, headers = _detect_sheet_structure(
                first_row
            )

            if mode == "header":

                data_rows = rows

            else:

                def include_first():
                    yield first_row

                    yield from rows

                data_rows = include_first()

            row_count = sum(
                1
                for values in data_rows
                if not _is_empty_row(values)
            )

            inspections.append({
                "Source File": filename,
                "Sheet": sheet_name,
                "Rows": row_count,
                "Columns": ws.max_column,
                "Import Mode": (
                    "Header-based"
                    if mode == "header"
                    else "Headerless positional"
                ),
            })

    finally:

        book.close()

    return result, pd.DataFrame(inspections)

