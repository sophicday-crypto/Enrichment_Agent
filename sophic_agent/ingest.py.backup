"""File ingestion with source-row traceability."""
from io import BytesIO, StringIO
import csv
import pandas as pd

SUPPORTED = {".csv", ".xls", ".xlsx"}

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
            df = pd.read_excel(BytesIO(raw), sheet_name=sheet, dtype=str,
                               keep_default_na=False, engine=engine)
            if len(df.columns):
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
                "Headers": ", ".join(map(str, df.columns))
            })
            if df.empty:
                continue
            work = df.copy()
            work.columns = [str(c).strip() for c in work.columns]
            work.insert(0, "__source_row", range(2, len(work) + 2))
            work.insert(0, "__source_sheet", sheet)
            work.insert(0, "__source_file", source_file)
            all_frames.append(work)
    if not all_frames:
        raise ValueError("No data rows were found in the uploaded files.")
    combined = pd.concat(all_frames, ignore_index=True, sort=False).fillna("")
    combined.insert(0, "__sophic_row_id", range(1, len(combined) + 1))
    return combined, pd.DataFrame(inspections)
