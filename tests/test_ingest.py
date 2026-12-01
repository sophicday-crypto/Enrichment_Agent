from io import BytesIO

import pandas as pd

from sophic_agent.ingest import _read_sheet


def make_excel_bytes(rows, columns=None):
    buffer = BytesIO()
    df = pd.DataFrame(rows, columns=columns)
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Sheet1", index=False, header=False)
    return buffer.getvalue()


def test_header_row_is_detected_without_losing_data():
    raw = make_excel_bytes([
        ["Company Name", "First Name", "Last Name", "Email"],
        ["Acme", "John", "Smith", "john@acme.com"],
        ["Beta", "Jane", "Doe", "jane@beta.com"],
    ])

    result, note = _read_sheet(raw, "Sheet1", "openpyxl")

    assert list(result.columns) == [
        "Company Name", "First Name", "Last Name", "Email"
    ]
    assert len(result) == 2
    assert result.iloc[0]["Company Name"] == "Acme"
    assert note == "header row found"


def test_headerless_18_column_layout_preserves_first_contact():
    row = [
        "X", "Acme", "John", "Smith", "Manager", "john@acme.com",
        "Verified", "123456", "acme.com", "1 to 5", "", "Technology",
        "123 Main Street", "New York", "NY", "10001", "United States",
        "linkedin.com/in/john"
    ]

    raw = make_excel_bytes([row])

    result, note = _read_sheet(raw, "Sheet1", "openpyxl")

    assert len(result) == 1
    assert result.iloc[0]["Company Name"] == "Acme"
    assert result.iloc[0]["First Name"] == "John"
    assert result.iloc[0]["Email"] == "john@acme.com"
    assert note.startswith("no header row")


def test_unknown_headerless_layout_preserves_all_columns():
    raw = make_excel_bytes([
        ["Value A", "Value B", "Value C"]
    ])

    result, note = _read_sheet(raw, "Sheet1", "openpyxl")

    assert len(result) == 1
    assert list(result.columns) == [
        "Column 1", "Column 2", "Column 3"
    ]
    assert result.iloc[0].tolist() == [
        "Value A", "Value B", "Value C"
    ]
    assert "unknown layout" in note


def test_headerless_excel_source_row_starts_at_one():
    from types import SimpleNamespace
    from sophic_agent.ingest import combine_frames

    row = [
        "X", "Acme", "John", "Smith", "Manager", "john@acme.com",
        "Verified", "123456", "acme.com", "1 to 5", "", "Technology",
        "123 Main Street", "New York", "NY", "10001", "United States",
        "linkedin.com/in/john"
    ]
    raw = make_excel_bytes([row])
    upload = SimpleNamespace(name="contacts.xlsx", getvalue=lambda: raw)

    combined, _ = combine_frames([upload])

    assert combined.iloc[0]["__source_row"] == 1
    assert combined.iloc[0]["Company Name"] == "Acme"


def test_headered_excel_source_row_starts_at_two():
    from types import SimpleNamespace
    from sophic_agent.ingest import combine_frames

    raw = make_excel_bytes([
        ["Company Name", "First Name", "Last Name", "Email"],
        ["Acme", "John", "Smith", "john@acme.com"],
    ])
    upload = SimpleNamespace(name="contacts.xlsx", getvalue=lambda: raw)

    combined, _ = combine_frames([upload])

    assert combined.iloc[0]["__source_row"] == 2
    assert combined.iloc[0]["Company Name"] == "Acme"
