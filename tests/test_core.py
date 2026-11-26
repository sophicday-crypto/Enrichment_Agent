import pandas as pd
from sophic_agent.mapper import suggest_mapping, build_contacts
from sophic_agent.schema import CANONICAL_COLUMNS

def test_schema_has_exactly_23_columns():
    assert len(CANONICAL_COLUMNS) == 23

def test_mapping_suggestion():
    result = suggest_mapping(["Company", "First Name", "Email Address", "Custom Field"])
    assert result["Company Name"] == "Company"
    assert result["First Name"] == "First Name"

def test_row_count_and_passthrough_preserved():
    raw = pd.DataFrame({
        "__sophic_row_id": ["1", "2"],
        "__source_file": ["a.csv", "a.csv"],
        "__source_sheet": ["CSV", "CSV"],
        "__source_row": ["2", "3"],
        "Company": ["Acme", "Beta"],
        "Email Address": ["a@acme.com", "b@beta.com"],
        "Custom Field": ["X", "Y"]
    })
    mapping = {c: "(Not mapped)" for c in CANONICAL_COLUMNS}
    mapping["Company Name"] = "Company"
    mapping["Email"] = "Email Address"
    out = build_contacts(raw, mapping)
    assert len(out) == 2
    assert list(out["Company Name"]) == ["Acme", "Beta"]
    assert list(out["Custom Field"]) == ["X", "Y"]


def test_company_profile_shares_missing_values_by_exact_domain_only():
    from sophic_agent.company_profile import consolidate_company_profiles
    df = pd.DataFrame({
        "Company Name": ["Acme Inc", "ACME"],
        "Website": ["https://www.acme.com/about", "acme.com"],
        "Industry": ["Manufacturing", ""],
        "Country": ["India", "India"],
        "Email": ["person1@acme.com", "person2@acme.com"],
        "Phone Number": ["111", "222"],
        "Source Row ID": ["1", "2"]
    })
    out, conflicts, audit, suggestions = consolidate_company_profiles(df)
    assert out.loc[1, "Industry"] == "Manufacturing"
    assert list(out["Email"]) == list(df["Email"])
    assert list(out["Phone Number"]) == list(df["Phone Number"])
    assert conflicts.empty
    assert len(audit) == 1


def test_company_profile_does_not_overwrite_or_spread_conflicts():
    from sophic_agent.company_profile import consolidate_company_profiles
    df = pd.DataFrame({
        "Company Name": ["Beta", "Beta"], "Website": ["beta.com", "beta.com"],
        "Industry": ["Retail", "Manufacturing"], "Country": ["US", "US"]
    })
    out, conflicts, audit, _ = consolidate_company_profiles(df)
    assert list(out["Industry"]) == ["Retail", "Manufacturing"]
    assert len(conflicts) == 1
    assert conflicts.iloc[0]["Conflicting Field"] == "Industry"


def test_company_name_geo_matching_keeps_country_conflicts_separate():
    from sophic_agent.company_match import resolve_company_groups
    df = pd.DataFrame({"Company Name": ["Northstar Ltd", "Northstar"], "Website": ["", ""],
                       "Country": ["India", "United States"]})
    groups, _ = resolve_company_groups(df)
    assert groups[0] != groups[1]


def test_canonical_23_columns_are_first_in_output():
    raw = pd.DataFrame({"__sophic_row_id": ["1"], "__source_file": ["x.csv"],
                        "__source_sheet": ["CSV"], "__source_row": ["2"],
                        "Company": ["Acme"], "Custom": ["extra"]})
    mapping = {c: "(Not mapped)" for c in CANONICAL_COLUMNS}
    mapping["Company Name"] = "Company"
    out = build_contacts(raw, mapping)
    assert list(out.columns[:23]) == CANONICAL_COLUMNS
    assert "Custom" in out.columns


def test_all_canonical_fields_unmapped_still_preserves_rows():
    raw = pd.DataFrame({
        "__sophic_row_id": ["1", "2"],
        "__source_file": ["input.csv", "input.csv"],
        "__source_sheet": ["CSV", "CSV"],
        "__source_row": ["2", "3"],
        "Custom Field": ["A", "B"],
    }, index=[10, 20])
    mapping = {column: "(Not mapped)" for column in CANONICAL_COLUMNS}

    out = build_contacts(raw, mapping)

    assert len(out) == 2
    assert list(out.index) == [10, 20]
    assert list(out["Company Name"]) == ["", ""]
    assert list(out["Custom Field"]) == ["A", "B"]
    assert list(out["Source Row ID"]) == ["1", "2"]
