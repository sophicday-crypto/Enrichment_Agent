"""Safe company-level profile sharing and conflict reporting."""
import pandas as pd
from .company_match import resolve_company_groups, normalize_domain

COMPANY_FIELDS = [
    "Website", "Industry", "Employee Size", "Revenue Size", "Physical Address",
    "City", "State", "Zip Code", "Country", "Employee Category", "Revenue Category"
]


def consolidate_company_profiles(contacts, approved_aliases=None, fuzzy_threshold=92):
    """Fill missing company-level values only when a matched group has one consensus value.

    Existing non-empty values are never overwritten. Conflicting source values are
    logged and not propagated. Person-specific fields (name, title, email, phone,
    LinkedIn, email status) are deliberately excluded.
    """
    result = contacts.copy(deep=True)
    groups, fuzzy_suggestions = resolve_company_groups(result, approved_aliases, fuzzy_threshold)
    result["__company_group_id"] = groups
    conflicts, audit = [], []

    for group_id, indices in result.groupby("__company_group_id", sort=False).groups.items():
        if len(indices) < 2:
            continue
        for field in COMPANY_FIELDS:
            if field not in result.columns:
                continue
            values = []
            for idx in indices:
                value = str(result.at[idx, field] if pd.notna(result.at[idx, field]) else "").strip()
                comparable = normalize_domain(value) if field == "Website" else value.casefold()
                if value and all((normalize_domain(v) if field == "Website" else v.casefold()) != comparable for v in values):
                    values.append(value)
            if len(values) > 1:
                conflicts.append({"Company Key": group_id, "Company Name": " | ".join(
                    dict.fromkeys(str(result.at[i, "Company Name"]) for i in indices if "Company Name" in result.columns)),
                    "Conflicting Field": field, "Values": " | ".join(values),
                    "Source Rows": " | ".join(str(result.at[i, "Source Row ID"]) if "Source Row ID" in result.columns else str(i) for i in indices),
                    "Review Status": "Conflict — no values shared"})
                continue
            if len(values) == 1:
                source_value = values[0]
                for idx in indices:
                    current = str(result.at[idx, field] if pd.notna(result.at[idx, field]) else "").strip()
                    if not current:
                        result.at[idx, field] = source_value
                        audit.append({"Company Key": group_id, "Field": field,
                                      "Source Value": source_value, "Target Row": idx,
                                      "Action": "Filled missing company-level value"})
    result.drop(columns=["__company_group_id"], inplace=True)
    return result, pd.DataFrame(conflicts, columns=["Company Key", "Company Name", "Conflicting Field", "Values", "Source Rows", "Review Status"]), pd.DataFrame(audit, columns=["Company Key", "Field", "Source Value", "Target Row", "Action"]), pd.DataFrame(fuzzy_suggestions)
