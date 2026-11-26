"""Conservative company identity matching for Stage 1.

Automatic matches are limited to exact website domains or exact normalized names
with compatible geography. Fuzzy matches are suggestions only and are never applied.
"""
import re
from urllib.parse import urlparse

try:
    from rapidfuzz import fuzz, process
except Exception:  # optional for deterministic exact matching
    fuzz = None
    process = None


PLACEHOLDERS = {"n/a", "na", "none", "null", "nil", "-", "--", "not available", "unknown", "tbd"}


def is_valid_domain(host):
    return bool(re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}", host or ""))


def normalize_domain(value):
    text = str(value or "").strip().lower()
    if not text or text in PLACEHOLDERS:
        return ""
    if "://" not in text:
        text = "https://" + text
    try:
        host = (urlparse(text).hostname or "").lower().strip(".")
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host if is_valid_domain(host) else ""


def normalize_company_name(value):
    text = str(value or "").lower().strip()
    text = re.sub(r"&", " and ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Remove only common legal suffixes at the end; do not remove brand words.
    suffixes = (" private limited", " pvt ltd", " pvt limited", " limited", " ltd", " llc", " inc", " incorporated", " corporation", " corp", " plc", " gmbh", " sarl", " s a")
    changed = True
    while changed:
        changed = False
        for suffix in suffixes:
            if text.endswith(suffix):
                text = text[:-len(suffix)].strip()
                changed = True
                break
    return text


def _geo_compatible(row_a, row_b):
    """Return false only when both rows provide contradictory geo values."""
    for field in ("Country", "State", "City"):
        a = str(row_a.get(field, "") or "").strip().casefold()
        b = str(row_b.get(field, "") or "").strip().casefold()
        if a and b and a != b:
            return False
    return True


def resolve_company_groups(contacts, approved_aliases=None, fuzzy_threshold=92):
    """Return (group_ids, fuzzy_suggestions).

    approved_aliases maps normalized alias names to a canonical company name.
    Fuzzy candidates are returned for human review and never affect group_ids.
    """
    approved_aliases = approved_aliases or {}
    aliases = {normalize_company_name(k): normalize_company_name(v) for k, v in approved_aliases.items()}
    group_ids = []
    domain_groups = {}
    name_geo_groups = []
    canonical_names = []
    suggestions = []

    for idx, row in contacts.iterrows():
        domain = normalize_domain(row.get("Website", ""))
        name = normalize_company_name(row.get("Company Name", ""))
        name = aliases.get(name, name)
        if domain:
            key = "domain:" + domain
            domain_groups.setdefault(key, idx)
            group_ids.append(key)
            continue
        matched = None
        if name:
            for existing_key, existing_idx in name_geo_groups:
                existing_row = contacts.loc[existing_idx]
                existing_name = normalize_company_name(existing_row.get("Company Name", ""))
                existing_name = aliases.get(existing_name, existing_name)
                if name == existing_name and _geo_compatible(row, existing_row):
                    matched = existing_key
                    break
        if matched is None and name:
            matched = f"namegeo:{name}:{idx}"
            name_geo_groups.append((matched, idx))
            canonical_names.append((name, idx, matched))
        group_ids.append(matched or f"unmatched:{idx}")

    # Suggest likely fuzzy matches only for records with no website/domain.
    if fuzz and canonical_names:
        for idx, row in contacts.iterrows():
            if normalize_domain(row.get("Website", "")):
                continue
            name = normalize_company_name(row.get("Company Name", ""))
            if not name:
                continue
            candidates = []
            for candidate_name, candidate_idx, candidate_key in canonical_names:
                if candidate_idx == idx or candidate_name == name:
                    continue
                if _geo_compatible(row, contacts.loc[candidate_idx]):
                    score = fuzz.ratio(name, candidate_name)
                    if score >= fuzzy_threshold:
                        candidates.append({"Source Index": idx, "Candidate Index": candidate_idx,
                                           "Company Name": row.get("Company Name", ""),
                                           "Candidate Name": contacts.loc[candidate_idx].get("Company Name", ""),
                                           "Similarity": score, "Status": "Suggestion only — approval required"})
            suggestions.extend(candidates)
    return group_ids, suggestions
