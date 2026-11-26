"""Dedicated reader for the Sophic three-sheet master database."""
from io import BytesIO
from pathlib import Path

import pandas as pd

from .schema import CANONICAL_COLUMNS


PLACEHOLDERS = {"", "na", "n/a", "none", "null", "nan", "nil"}


def _clean(value):
    if pd.isna(value):
        return ""
    value = str(value).strip()
    return "" if value.casefold() in PLACEHOLDERS else value


def _source_details(source):
    """Support both Streamlit uploads and local file paths."""
    if hasattr(source, "getvalue"):
        return BytesIO(source.getvalue()), source.name
    path = Path(source)
    return path, path.name


def read_master_database(source):
    """
    Read Sheet1 and Sheet3 as headerless contact data.
    Read Sheet4 using its actual header row.
    Preserve every source row and the Sheet3 old status.
    """
    excel_source, filename = _source_details(source)
    book = pd.ExcelFile(excel_source, engine="openpyxl")

    required = {"Sheet1", "Sheet3", "Sheet4"}
    missing = required - set(book.sheet_names)
    if missing:
        raise ValueError(
            "Master database is missing expected sheets: "
            + ", ".join(sorted(missing))
        )

    records = []
    inspections = []

    # Headerless sheets: positions confirmed from the actual workbook.
    positional_sheets = {
        "Sheet1": {"Company Name": 1, "First Name": 2, "Last Name": 3,
                   "Job Title": 4, "LinkedIn Link": 17},
        "Sheet3": {"Company Name": 1, "First Name": 2, "Last Name": 3,
                   "Job Title": 4, "LinkedIn Link": 17},
    }

    for sheet, mapping in positional_sheets.items():
        frame = pd.read_excel(
            book, sheet_name=sheet, header=None,
            dtype=str, keep_default_na=False, engine="openpyxl"
        )

        if len(frame.columns) < 18:
            raise ValueError(
                f"{sheet} has {len(frame.columns)} columns; expected at least 18."
            )

        inspections.append({
            "Source File": filename,
            "Sheet": sheet,
            "Rows": len(frame),
            "Columns": len(frame.columns),
            "Import Mode": "Headerless contact records",
        })

        for index, source_row in frame.iterrows():
            record = {column: "" for column in CANONICAL_COLUMNS}

            for canonical, position in mapping.items():
                record[canonical] = _clean(source_row.iloc[position])

            status = _clean(source_row.iloc[0]) if sheet == "Sheet3" else ""

            record.update({
                "__source_file": filename,
                "__source_sheet": sheet,
                "__source_row": str(index + 1),
                "__db_status": status,
            })
            records.append(record)

    # Sheet4 has a real header row.
    frame = pd.read_excel(
        book, sheet_name="Sheet4", header=0,
        dtype=str, keep_default_na=False, engine="openpyxl"
    )

    header_map = {
        "extra field": "Extra Field",
        "company name": "Company Name",
        "first name": "First Name",
        "last name": "Last Name",
        "job title": "Job Title",
        "email": "Email",
        "phone number": "Phone Number",
        "website": "Website",
        "employee size": "Employee Size",
        "industry": "Industry",
        "physical address": "Physical Address",
        "city": "City",
        "state": "State",
        "zipcode": "Zip Code",
        "zip code": "Zip Code",
        "country": "Country",
        "linkedin id": "LinkedIn Link",
        "linkedin link": "LinkedIn Link",
    }

    actual_headers = {
        str(column).strip().casefold(): column for column in frame.columns
    }

    inspections.append({
        "Source File": filename,
        "Sheet": "Sheet4",
        "Rows": len(frame),
        "Columns": len(frame.columns),
        "Import Mode": "Header row detected",
    })

    for index, source_row in frame.iterrows():
        record = {column: "" for column in CANONICAL_COLUMNS}

        for header, canonical in header_map.items():
            source_column = actual_headers.get(header)
            if source_column is not None and not record[canonical]:
                record[canonical] = _clean(source_row[source_column])

        record.update({
            "__source_file": filename,
            "__source_sheet": "Sheet4",
            "__source_row": str(index + 2),
            "__db_status": "",
        })
        records.append(record)

    result = pd.DataFrame(records)
    result.insert(0, "__sophic_row_id", range(1, len(result) + 1))

    return result, pd.DataFrame(inspections)


def iter_master_database_batches(source, batch_size=5000):
    """
    Stream the three-sheet master database in batches.

    Records are read directly from Excel in read-only mode.
    Stable row IDs continue across all three sheets.
    """
    from openpyxl import load_workbook

    if not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError("batch_size must be a positive integer.")

    excel_source, filename = _source_details(source)
    book = load_workbook(
        excel_source,
        read_only=True,
        data_only=True,
    )

    required = {"Sheet1", "Sheet3", "Sheet4"}
    missing = required - set(book.sheetnames)

    if missing:
        book.close()
        raise ValueError(
            "Master database is missing expected sheets: "
            + ", ".join(sorted(missing))
        )

    batch = []
    next_id = 1

    positional_sheets = {
        "Sheet1": {"Company Name": 1, "First Name": 2, "Last Name": 3,
                   "Job Title": 4, "LinkedIn Link": 17},
        "Sheet3": {"Company Name": 1, "First Name": 2, "Last Name": 3,
                   "Job Title": 4, "LinkedIn Link": 17},
    }

    header_map = {
        "extra field": "Extra Field",
        "company name": "Company Name",
        "first name": "First Name",
        "last name": "Last Name",
        "job title": "Job Title",
        "email": "Email",
        "phone number": "Phone Number",
        "website": "Website",
        "employee size": "Employee Size",
        "industry": "Industry",
        "physical address": "Physical Address",
        "city": "City",
        "state": "State",
        "zipcode": "Zip Code",
        "zip code": "Zip Code",
        "country": "Country",
        "linkedin id": "LinkedIn Link",
        "linkedin link": "LinkedIn Link",
    }

    output_columns = (
        ["__sophic_row_id"]
        + CANONICAL_COLUMNS
        + [
            "__source_file",
            "__source_sheet",
            "__source_row",
            "__db_status",
        ]
    )

    try:
        for sheet, mapping in positional_sheets.items():
            ws = book[sheet]

            if ws.max_column < 18:
                raise ValueError(
                    f"{sheet} has {ws.max_column} columns; expected at least 18."
                )

            for row_number, values in enumerate(
                ws.iter_rows(min_col=1, max_col=18, values_only=True),
                start=1,
            ):
                record = {column: "" for column in CANONICAL_COLUMNS}

                for canonical, position in mapping.items():
                    record[canonical] = _clean(values[position])

                record.update({
                    "__sophic_row_id": next_id,
                    "__source_file": filename,
                    "__source_sheet": sheet,
                    "__source_row": str(row_number),
                    "__db_status": (
                        _clean(values[0]) if sheet == "Sheet3" else ""
                    ),
                })

                batch.append(record)
                next_id += 1

                if len(batch) >= batch_size:
                    yield pd.DataFrame(batch, columns=output_columns)
                    batch = []

        ws = book["Sheet4"]

        header_values = next(
            ws.iter_rows(min_row=1, max_row=1, values_only=True),
            (),
        )

        actual_headers = {
            str(value).strip().casefold(): index
            for index, value in enumerate(header_values)
            if value is not None
        }

        for row_number, values in enumerate(
            ws.iter_rows(min_row=2, values_only=True),
            start=2,
        ):
            record = {column: "" for column in CANONICAL_COLUMNS}

            for header, canonical in header_map.items():
                position = actual_headers.get(header)

                if position is not None and position < len(values):
                    if not record[canonical]:
                        record[canonical] = _clean(values[position])

            record.update({
                "__sophic_row_id": next_id,
                "__source_file": filename,
                "__source_sheet": "Sheet4",
                "__source_row": str(row_number),
                "__db_status": "",
            })

            batch.append(record)
            next_id += 1

            if len(batch) >= batch_size:
                yield pd.DataFrame(batch, columns=output_columns)
                batch = []

        if batch:
            yield pd.DataFrame(batch, columns=output_columns)

    finally:
        book.close()
