import pandas as pd

from sophic_agent.enrich import (
    auto_map, standardize, enrich, classify_title,
    employee_category, detect_pattern
)
from sophic_agent.company_match import normalize_domain
from sophic_agent.schema import CANONICAL_COLUMNS


def prep(df):
    df = df.copy()
    df["__source_row"] = range(2, len(df) + 2)
    return standardize(
        df,
        auto_map([c for c in df.columns if not c.startswith("__")])
    )


DB = pd.DataFrame({
    "Company Name": ["Acme Inc", "Beta Ltd", "Gamma LLC"],
    "Website": ["https://www.acme.com", "N/A", ""],
    "Industry": ["Manufacturing", "Retail", "Energy"],
    "Employee Size": ["250", "", ""],
    "Physical Address": ["1 Main St", "", ""],
    "City": ["Austin", "Pune", ""],
    "Country": ["US", "India", "US"],
})

AP = pd.DataFrame({
    "First Name": ["Ann", "Bob", "Cy", "Di", "Eve"],
    "Last Name": ["Lee", "Ray", "Ng", "Fox", "Wu"],
    "Title": ["CEO", "VP Sales", "IT Manager", "Head of Finance", "Engineer"],
    "Company Name": ["Acme", "Acme Inc.", "ACME INC", "Beta Limited", "Zeta"],
    "Email": [
        "ann.lee@acme.com", "bob.ray@acme.com", "", "di@beta.com", ""
    ],
    "Email Status": ["Verified", "Verified", "", "Verified", ""],
    "Website": ["acme.com", "", "acme.com", "", ""],
    "Work Direct Phone": ["111", "", "", "", ""],
    "Mobile Phone": ["", "222", "", "", ""],
    "Country": ["US", "US", "US", "India", "UK"],
})


def test_helpers():
    assert normalize_domain("N/A") == ""
    assert normalize_domain("acme") == ""
    assert classify_title("VP Sales")[0] == "VP"
    assert employee_category("1,200") == "1001-5000"
    assert detect_pattern("ann.lee@x.com", "Ann", "Lee") == "first.last"


def test_enrich_end_to_end():
    apollo = AP.copy()

    # Add company-level fields to test safe enrichment and conflict handling.
    apollo["Industry"] = [
        "Software", "Software", "Software", "Healthcare", "Technology"
    ]
    apollo["Employee Size"] = ["500", "500", "500", "100", "10"]

    res = enrich(prep(DB), prep(apollo))
    out = res["Final Enriched DB"]

    # The final database must preserve exactly the original DB contact rows.
    assert len(out) == len(DB)
    assert list(out.columns[:23]) == CANONICAL_COLUMNS
    assert out["Company Name"].tolist() == DB["Company Name"].tolist()

    # Apollo company-level data may fill a blank DB field.
    beta = out[out["Company Name"] == "Beta Ltd"].iloc[0]
    assert beta["Employee Size"] == "50 to 100"
    assert beta["Revenue Size"] == ""  # Revenue must not be inferred from employee size.

    # Existing DB values must not be overwritten by conflicting Apollo values.
    acme = out[out["Company Name"] == "Acme Inc"].iloc[0]
    assert acme["Industry"] == "Manufacturing"
    assert acme["Employee Size"] == "100 to 250"
    assert acme["Revenue Size"] == ""  # No source revenue value; do not infer it.

    beta = out[out["Company Name"] == "Beta Ltd"].iloc[0]
    assert beta["Industry"] == "Retail"

    # Apollo person/contact details must not be copied into DB contact records.
    assert (out["First Name"] == "").all()
    assert (out["Last Name"] == "").all()
    assert (out["Phone Number"] == "").all()
    assert (out["Email"] == "").all()

    # Acme matches by exact domain; Beta matches by company name and geography.
    assert acme["Match Status"] == "Matched to Apollo"
    assert acme["Match Method"] == "Exact website domain"
    assert beta["Match Status"] == "Matched to Apollo"
    assert beta["Match Method"] == "Exact company name (no conflicting website domain)"

    # Gamma has no Apollo match.
    gamma = out[out["Company Name"] == "Gamma LLC"].iloc[0]
    assert gamma["Match Status"] == "No Apollo match"

    # Apollo-only contacts are reported separately, not appended to the DB.
    unmatched = res["Unmatched Records"]
    assert len(unmatched) == 2
    assert set(unmatched["First Name"]) == {"Bob", "Eve"}

    # Audits must be present and populated.
    assert len(res["Matching Audit"]) == 3
    assert not res["Enrichment Audit"].empty
    assert not res["Field Conflicts"].empty
    assert "QA Report" in res
    assert "Email Pattern Audit" in res
    assert "Location Audit" in res


def test_person_email_and_phone_are_enriched_only_for_matching_person():
    db = prep(pd.DataFrame({
        "Company Name": ["Bankers Fidelity Life Insurance Company"],
        "Website": ["https://bankersfidelity.com"],
        "First Name": ["McClure"],
        "Last Name": ["King"],
        "Email": [""],
        "Phone Number": [""],
    }))
    apollo = prep(pd.DataFrame({
        "Company Name": ["Bankers Fidelity Life Insurance Company"],
        "Website": ["https://bankersfidelity.com"],
        "First Name": ["McClure"],
        "Last Name": ["King"],
        "Email": ["mking@bflic.com"],
        "Phone Number": ["+1 866-458-7504"],
        "Country": ["United States"],
    }))

    result = enrich(db, apollo)
    out = result["Final Enriched DB"].iloc[0]

    assert out["Email"] == "mking@bflic.com"
    assert out["Phone Number"] == "+1 866-458-7504"

    audit = result["Enrichment Audit"]
    assert set(audit["Field"]) >= {"Email", "Phone Number"}
    assert "exact person name" in " ".join(audit["Match Method"].astype(str))


def test_person_enrichment_preserves_existing_email_and_fills_blank_phone():
    db = prep(pd.DataFrame({
        "Company Name": ["Bankers Fidelity Life Insurance Company"],
        "Website": ["https://bankersfidelity.com"],
        "First Name": ["McClure"],
        "Last Name": ["King"],
        "Email": ["existing@bflic.com"],
        "Phone Number": [""],
    }))
    apollo = prep(pd.DataFrame({
        "Company Name": ["Bankers Fidelity Life Insurance Company"],
        "Website": ["https://bankersfidelity.com"],
        "First Name": ["McClure"],
        "Last Name": ["King"],
        "Email": ["mking@bflic.com"],
        "Phone Number": ["+1 866-458-7504"],
        "Country": ["United States"],
    }))

    result = enrich(db, apollo)
    out = result["Final Enriched DB"].iloc[0]

    assert out["Email"] == "existing@bflic.com"
    assert out["Phone Number"] == "+1 866-458-7504"

    conflicts = result["Field Conflicts"]
    email_conflicts = conflicts[conflicts["Field"] == "Email"]
    assert not email_conflicts.empty
    assert email_conflicts.iloc[0]["Applied Value"] == "existing@bflic.com"


def test_company_email_pattern_applies_to_all_master_contacts():
    db = prep(pd.DataFrame({
        "Company Name": [
            "Acme Technologies",
            "Acme Technologies",
            "Acme Technologies",
        ],
        "Website": [
            "https://acme.com",
            "https://acme.com",
            "https://acme.com",
        ],
        "First Name": ["John", "David", "Sarah"],
        "Last Name": ["Smith", "Brown", "Jones"],
        "Email": ["", "", ""],
    }))

    apollo = prep(pd.DataFrame({
        "Company Name": [
            "Acme Technologies",
            "Acme Technologies",
        ],
        "Website": [
            "https://acme.com",
            "https://acme.com",
        ],
        "First Name": ["Robert", "James"],
        "Last Name": ["Taylor", "Miller"],
        "Email": [
            "robert.taylor@acme.com",
            "james.miller@acme.com",
        ],
    }))

    result = enrich(db, apollo)
    out = result["Final Enriched DB"]

    # All three original Master DB contacts must remain.
    assert len(out) == 3

    # The learned first.last pattern must apply to every eligible contact.
    assert out["Inferred Email (unverified)"].tolist() == [
        "john.smith@acme.com",
        "david.brown@acme.com",
        "sarah.jones@acme.com",
    ]

    # The learned pattern must be recorded for every inferred candidate.
    assert out["Email Pattern"].tolist() == [
        "first.last",
        "first.last",
        "first.last",
    ]

    # Inferred emails must not be presented as actual verified emails.
    assert (out["Email"] == "").all()
    assert (out["Email Source"] == "Inferred - unverified").all()

    # The pattern audit must confirm that the pattern was approved.
    audit = result["Email Pattern Audit"]
    assert not audit.empty
    assert audit["Eligible"].any()
    assert audit["Used For Inference"].any()


def test_location_audit_includes_separate_location_fields():
    db = prep(pd.DataFrame({
        "Company Name": ["Acme Inc"],
        "Website": ["https://acme.com"],
        "Physical Address": ["123 Main Street"],
        "City": ["Austin"],
        "State": ["Texas"],
        "Zip Code": ["78701"],
        "Country": ["United States"],
    }))

    apollo = prep(pd.DataFrame({
        "Company Name": ["Acme Inc"],
        "Website": ["https://acme.com"],
        "Physical Address": ["456 Market Street"],
        "City": ["Austin"],
        "State": ["Texas"],
        "Zip Code": ["78702"],
        "Country": ["United States"],
    }))

    result = enrich(db, apollo)
    audit = result["Location Audit"]

    assert not audit.empty
    assert set(audit["Source"]) == {"DB", "Apollo"}

    db_audit = audit[audit["Source"] == "DB"].iloc[0]
    assert db_audit["Input Physical Address"] == "123 Main Street"
    assert db_audit["Final City"] == "Austin"
    assert db_audit["Final State"] == "Texas"
    assert db_audit["Final Zip Code"] == "78701"
    assert db_audit["Final Country"] == "United States"

    assert (audit["Location Status"] == "Provided separately").all()
