"""Deterministic header mapping suggestions and canonicalization."""
import re
from .schema import CANONICAL_COLUMNS, SYNONYMS

def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).strip().lower()).strip()

def suggest_mapping(source_columns):
    suggestions = {}
    used = set()
    for canonical in CANONICAL_COLUMNS:
        candidates = {norm(x) for x in SYNONYMS.get(canonical, [])}
        candidates.add(norm(canonical))
        exact = [c for c in source_columns if norm(c) in candidates and c not in used]
        if exact:
            suggestions[canonical] = exact[0]
            used.add(exact[0])
        else:
            suggestions[canonical] = "(Not mapped)"
    return suggestions

def build_contacts(raw_df, mapping):
    output = {}
    source_columns = [c for c in raw_df.columns if not str(c).startswith("__")]
    mapped_sources = {v for v in mapping.values() if v and v != "(Not mapped)"}
    for canonical in CANONICAL_COLUMNS:
        source = mapping.get(canonical, "(Not mapped)")
        if source != "(Not mapped)" and source in raw_df.columns:
            output[canonical] = raw_df[source].astype(str)
        else:
            output[canonical] = ""
    contacts = __import__("pandas").DataFrame(output, index=raw_df.index)
    # Keep every unmapped source field as its own column, retaining original values.
    passthrough = [c for c in source_columns if c not in mapped_sources]
    for col in passthrough:
        name = str(col)
        if name in contacts.columns:
            name = f"Source: {name}"
        contacts[name] = raw_df[col].astype(str)
    # Keep the canonical 23 fields first, then passthrough fields, then provenance.
    contacts["Source Row ID"] = raw_df["__sophic_row_id"].astype(str)
    contacts["Source File"] = raw_df["__source_file"].astype(str)
    contacts["Source Sheet"] = raw_df["__source_sheet"].astype(str)
    contacts["Source Row"] = raw_df["__source_row"].astype(str)
    return contacts
