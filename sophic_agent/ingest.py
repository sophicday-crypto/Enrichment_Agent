"""File ingestion with source-row traceability."""
from io import BytesIO, StringIO
import csv
import pandas as pd

SUPPORTED = {".csv", ".xls", ".xlsx"}

# Known headerless Sophic spreadsheet layouts.
LAYOUT_18 = [
    "Extra Field", "Company Name", "First Name", "Last Name", "Job Title",
    "Email", "Email Status", "Phone Number", "Website", "Employee Size",
    "Revenue Size", "Industry", "Physical Address", "City", "State",
    "Zip Code", "Country", "LinkedIn Link",
]

LAYOUT_16 = [
    "Extra Field", "Company Name", "First Name", "Last Name", "Job Title",
    "Email", "Phone Number", "Website", "Employee Size", "Industry",
    "Physical Address", "City", "State", "Zip Code", "Country", "LinkedIn Link",
]

LAYOUTS = {18: LAYOUT_18, 16: LAYOUT_16}

HEADER_WORDS = {
    "company name", "company", "first name", "last name", "job title",
    "title", "email", "email address", "phone number", "phone",
    "website", "employee size", "revenue size", "industry",
    "city", "state", "country", "zipcode", "zip", "zip code",
    "linkedin", "linkedin link", "extra field", "physical",
    "physical address", "address",
}


def _looks_like_header(values):
    normalized = [str(v).strip().casefold() for v in values]
    hits = sum(value in HEADER_WORDS for value in normalized)
    return hits >= 3


def _fix_headers(values):
    layout = LAYOUTS.get(len(values))
    names = []

    for i, value in enumerate(values):
        name = str(value).strip()

        if name.casefold() in {"", "na", "n/a", "nan", "none"}:
            name = layout[i] if layout else f"Unnamed: {i}"

        names.append(name)

    return names


def _read_sheet(raw, sheet, engine):
    """Read an Excel sheet without accidentally discarding its first data row."""
    df = pd.read_excel(
        BytesIO(raw),
        sheet_name=sheet,
        header=None,
        dtype=str,
        keep_default_na=False,
        engine=engine,
    )

    if df.empty:
        return df, "empty"

    first_row = list(df.iloc[0])

    if _looks_like_header(first_row):
        frame = df.iloc[1:].reset_index(drop=True)
        frame.columns = _fix_headers(first_row)
        return frame, "header row found"

    layout = LAYOUTS.get(len(df.columns))

    if layout:
        df.columns = layout
        return df, f"no header row; columns named by position ({len(layout)}-column layout)"

    df.columns = [f"Column {i + 1}" for i in range(len(df.columns))]
    return df, "no header row and unknown layout; map the columns manually"


def _read_csv(raw: bytes) -> pd.DataFrame:
    # Try common encodings and delimiter sniffing; retain all fields as text.
    last_error = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            sample = raw[:8192].decode(encoding)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                sep = dialect.delimiter
            except csv.Error:
                sep = ","
            return pd.read_csv(BytesIO(raw), sep=sep, dtype=str, keep_default_na=False,
                               encoding=encoding, on_bad_lines="error")
        except Exception as exc:
            last_error = exc
    raise ValueError(f"Could not read CSV: {last_error}")

def read_upload(uploaded_file):
    name = uploaded_file.name
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    raw = uploaded_file.getvalue()
    if suffix not in SUPPORTED:
        raise ValueError(f"Unsupported file type: {suffix or 'unknown'}")
    frames = []
    if suffix == ".csv":
        df = _read_csv(raw)
        frames.append((name, "CSV", df))
    else:
        engine = "xlrd" if suffix == ".xls" else "openpyxl"
        book = pd.ExcelFile(BytesIO(raw), engine=engine)
        for sheet in book.sheet_names:
            df, note = _read_sheet(raw, sheet, engine)
            if len(df.columns):
                df.attrs["header_note"] = note
                frames.append((name, sheet, df))
    return frames

def combine_frames(uploaded_files):
    all_frames = []
    inspections = []
    for file in uploaded_files:
        frames = read_upload(file)
        for source_file, sheet, df in frames:
            inspections.append({
                "Source File": source_file, "Sheet": sheet,
                "Rows": len(df), "Columns": len(df.columns),
                "Header": df.attrs.get("header_note", ""),
                "Headers": ", ".join(map(str, df.columns))
            })
            if df.empty:
                continue
            work = df.copy()
            work.columns = [str(c).strip() for c in work.columns]
            header_note = df.attrs.get("header_note", "")
            first_source_row = 2 if (
                header_note == "header row found" or sheet == "CSV"
            ) else 1

            work.insert(
                0,
                "__source_row",
                range(first_source_row, first_source_row + len(work)),
            )
            work.insert(0, "__source_sheet", sheet)
            work.insert(0, "__source_file", source_file)
            all_frames.append(work)
    if not all_frames:
        raise ValueError("No data rows were found in the uploaded files.")
    combined = pd.concat(all_frames, ignore_index=True, sort=False).fillna("")
    combined.insert(0, "__sophic_row_id", range(1, len(combined) + 1))
    return combined, pd.DataFrame(inspections)
