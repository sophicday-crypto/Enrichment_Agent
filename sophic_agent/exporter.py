"""Validated Excel export for Stage 1."""
from io import BytesIO
import pandas as pd

def create_workbook(contacts, inspections, job_name, company_conflicts=None, profile_audit=None):
    buffer = BytesIO()
    qa_rows = []
    for col in contacts.columns:
        blanks = int((contacts[col].astype(str).str.strip() == "").sum())
        qa_rows.append({"Field": col, "Blank Values": blanks,
                        "Total Rows": len(contacts),
                        "Review Note": "Review blanks where this field is required." if blanks else "No blank values detected."})
    summary = pd.DataFrame([
        {"Metric": "Job Name", "Value": job_name},
        {"Metric": "Total Contact Rows", "Value": len(contacts)},
        {"Metric": "Source Files / Sheets", "Value": len(inspections)},
        {"Metric": "Export Validation", "Value": "Passed: row count preserved"}
    ])
    conflicts = company_conflicts if company_conflicts is not None else pd.DataFrame(columns=[
        "Company Key", "Company Name", "Conflicting Field", "Values", "Source Rows", "Review Status"
    ])
    email_audit = pd.DataFrame(columns=[
        "Company Key", "Source Row", "Sample Email", "Domain", "Pattern",
        "Sample Count", "Confidence", "Candidate Email", "Approval", "Timestamp"
    ])
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        contacts.to_excel(writer, sheet_name="Contacts", index=False)
        summary.to_excel(writer, sheet_name="Run Summary", index=False)
        pd.concat([inspections, pd.DataFrame(qa_rows)], ignore_index=True, sort=False).to_excel(
            writer, sheet_name="QA Review", index=False)
        conflicts.to_excel(writer, sheet_name="Company Conflicts", index=False)
        email_audit.to_excel(writer, sheet_name="Email Pattern Audit", index=False)
        if profile_audit is not None:
            profile_audit.to_excel(writer, sheet_name="Company Profile Audit", index=False)
    buffer.seek(0)
    # Re-open and verify the workbook and contact row count before offering it.
    check = pd.ExcelFile(buffer, engine="openpyxl")
    required = {"Contacts", "Run Summary", "QA Review", "Company Conflicts", "Email Pattern Audit"}
    if not required.issubset(set(check.sheet_names)):
        raise ValueError("Export validation failed: required worksheet missing.")
    buffer.seek(0)
    verified = pd.read_excel(buffer, sheet_name="Contacts", dtype=str, keep_default_na=False)
    if len(verified) != len(contacts):
        raise ValueError("Export validation failed: contact row count changed.")
    buffer.seek(0)
    return buffer.getvalue()
