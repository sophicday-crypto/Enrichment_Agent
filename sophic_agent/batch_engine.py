"""Resumable, DB-first enrichment in persistent batches."""
from pathlib import Path
import pickle

import pandas as pd

from .schema import CANONICAL_COLUMNS
from .flexible_master import iter_flexible_master_batches
iter_master_database_batches = iter_flexible_master_batches
from .enrich import (
    standardize, enrich, email_type, detect_pattern, apply_pattern,
    _email_domain, normalize_domain, revenue_size_from_employee_size,
)


AUDIT_SHEETS = [
    "Final Enriched DB",
    "Matching Audit",
    "Unmatched Records",
    "Field Conflicts",
    "Enrichment Audit",
    "QA Report",
    "Email Pattern Audit",
    "Location Audit",
]


def _combine(frames, columns=None):
    frames = [f for f in frames if f is not None and not f.empty]
    if frames:
        return pd.concat(frames, ignore_index=True, sort=False)
    return pd.DataFrame(columns=columns)



def _global_email_processing(final, apollo=None, matching_audit=None):
    """
    Learn email typology at company level from all Apollo contacts linked
    to matched companies. Generate unverified candidates for DB contacts.
    """
    final = final.copy()
    apollo = apollo.copy() if apollo is not None else pd.DataFrame()
    matching_audit = (
        matching_audit.copy()
        if matching_audit is not None
        else pd.DataFrame()
    )

    def clean(value):
        if value is None or pd.isna(value):
            return ""
        return str(value).strip()

    def company_key(website="", company_name=""):
        domain = normalize_domain(clean(website))
        if domain:
            return "domain:" + domain

        name = clean(company_name).casefold()
        name = "".join(ch for ch in name if ch.isalnum())
        return "company:" + name if name else ""

    # Use the original DB identity recorded during matching.
    # Apollo may fill a previously blank Website later, so using the
    # final Website here could produce a different company key.
    def final_row_company_key(position, row):
        if len(matching_audit) == len(final):
            match = matching_audit.iloc[position]
            website = (
                clean(match.get("Normalized Domain", ""))
                or clean(match.get("DB Website", ""))
            )
            name = (
                clean(match.get("Company Name", ""))
                or clean(row.get("Company Name", ""))
            )
            return company_key(website, name)

        return company_key(
            row.get("Website", ""),
            row.get("Company Name", ""),
        )

    # Keep the existing email classification and pattern columns.
    domains = final["Website"].map(normalize_domain)
    final["Email Type"] = [
        email_type(email, domain)
        for email, domain in zip(final["Email"], domains)
    ]
    final["Email Pattern"] = [
        detect_pattern(email, first, last)
        for email, first, last in zip(
            final["Email"], final["First Name"], final["Last Name"]
        )
    ]

    # Link each matched company to ALL Apollo contact IDs found in its
    # matching-audit rows. This does not require an exact person match.
    company_apollo_ids = {}
    company_names = {}

    if not matching_audit.empty:
        for _, match in matching_audit.iterrows():
            website = (
                clean(match.get("Normalized Domain", ""))
                or clean(match.get("DB Website", ""))
            )
            key = company_key(
                website,
                match.get("Company Name", ""),
            )
            if not key:
                continue

            company_names.setdefault(
                key, clean(match.get("Company Name", ""))
            )

            ids = [
                item.strip()
                for item in clean(
                    match.get("Matched Apollo IDs", "")
                ).split("|")
                if item.strip()
            ]
            company_apollo_ids.setdefault(key, set()).update(ids)

    # Build a stable Apollo ID -> row index lookup.
    apollo_by_id = {}
    if not apollo.empty:
        if "_sophic_row_id" in apollo.columns:
            apollo_ids = apollo["_sophic_row_id"].astype(str)
        else:
            apollo_ids = pd.Series(
                [str(i + 1) for i in range(len(apollo))],
                index=apollo.index,
            )

        for idx, apollo_id in zip(apollo.index, apollo_ids):
            apollo_by_id[str(apollo_id)] = idx

    # Evidence is grouped by company and distinct Apollo person.
    # Each person's evidence is the (pattern, actual email domain) pair.
    evidence = {}

    for key, ids in company_apollo_ids.items():
        for apollo_id in ids:
            apollo_idx = apollo_by_id.get(str(apollo_id))
            if apollo_idx is None:
                continue

            person = apollo.loc[apollo_idx]
            first = clean(person.get("First Name", ""))
            last = clean(person.get("Last Name", ""))
            email = clean(person.get("Email", "")).lower()

            if not first or not last or "@" not in email:
                continue

            if not email_type(email, "").startswith("Corporate"):
                continue

            pattern = detect_pattern(email, first, last)
            email_domain = email.rsplit("@", 1)[1].strip().lower()

            if not pattern or not email_domain:
                continue

            person_key = (first.casefold(), last.casefold())
            evidence.setdefault(key, {}).setdefault(
                person_key, set()
            ).add((pattern, email_domain))

    # Remember companies with usable Apollo evidence before adding DB fallback.
    apollo_evidence_keys = set(evidence)

    # DB emails are fallback evidence only.
    # Never mix DB evidence into a company that has usable Apollo evidence.
    for position, (_, row) in enumerate(final.iterrows()):
        key = final_row_company_key(position, row)

        if not key or key in apollo_evidence_keys:
            continue

        first = clean(row.get("First Name", ""))
        last = clean(row.get("Last Name", ""))
        email = clean(row.get("Email", "")).lower()

        if not first or not last or "@" not in email:
            continue

        website_domain = normalize_domain(row.get("Website", ""))
        if not email_type(email, website_domain).startswith("Corporate"):
            continue

        pattern = detect_pattern(email, first, last)
        email_domain = email.rsplit("@", 1)[1].strip().lower()

        if not pattern or not email_domain:
            continue

        person_key = (first.casefold(), last.casefold())
        evidence.setdefault(key, {}).setdefault(person_key, set()).add(
            (pattern, email_domain)
        )

    # Select the dominant pattern + email-domain combination.
    # Require at least 2 distinct people and 80% agreement.
    learned = {}
    audit = []

    for key, people in evidence.items():
        person_pairs = [
            next(iter(pairs))
            for pairs in people.values()
            if len(pairs) == 1
        ]

        counts = {}
        for pair in person_pairs:
            counts[pair] = counts.get(pair, 0) + 1

        if not counts:
            continue

        best_pair = sorted(
            counts.items(),
            key=lambda item: (-item[1], item[0][0], item[0][1]),
        )[0][0]

        agreeing = counts[best_pair]
        distinct_people = len(person_pairs)
        confidence = agreeing / distinct_people
        use_pattern = (
            (agreeing >= 2 and confidence >= 0.8)
            or (
                key in apollo_evidence_keys
                and distinct_people == 1
                and agreeing == 1
            )
        )

        pattern, email_domain = best_pair

        audit.append({
            "Company": company_names.get(key, ""),
            "Company Domain": key.replace("domain:", "", 1)
                if key.startswith("domain:") else "",
            "Company Key": key,
            "Pattern": pattern,
            "Email Domain": email_domain,
            "Distinct People": distinct_people,
            "Agreeing": agreeing,
            "Confidence": round(confidence, 2),
            "Evidence Sources": "Matched Apollo" if key in apollo_evidence_keys else "DB fallback",
            "Evidence Strength": (
                "Low - single Apollo contact"
                if key in apollo_evidence_keys and distinct_people == 1
                else "Strong - multiple contacts"
                if distinct_people >= 2
                else "Insufficient evidence"
            ),
            "Used For Inference": use_pattern,
        })

        if use_pattern:
            learned[key] = (pattern, email_domain)

    # Never overwrite existing emails or create duplicate candidates.
    used_emails = {
        clean(email).lower()
        for email in final["Email"]
        if clean(email)
    }

    candidates = []
    inferred_patterns = []

    for position, (_, row) in enumerate(final.iterrows()):
        candidate = ""
        inferred_pattern = ""
        existing_email = clean(row.get("Email", ""))

        if (
            not existing_email
            and clean(row.get("First Name", ""))
            and clean(row.get("Last Name", ""))
        ):
            key = final_row_company_key(position, row)
            learned_pair = learned.get(key)

            if learned_pair:
                pattern, email_domain = learned_pair
                local = apply_pattern(
                    pattern,
                    row.get("First Name", ""),
                    row.get("Last Name", ""),
                )

                if local:
                    proposed = f"{local}@{email_domain}"
                    proposed_key = proposed.lower()

                    if proposed_key not in used_emails:
                        candidate = proposed
                        inferred_pattern = pattern
                        used_emails.add(proposed_key)

        candidates.append(candidate)
        inferred_patterns.append(inferred_pattern)

    final["Email Pattern"] = [
        existing if clean(existing) else inferred
        for existing, inferred in zip(final["Email Pattern"], inferred_patterns)
    ]

    final["Inferred Email (unverified)"] = candidates
    final["Email Source"] = [
        "Existing" if clean(email) else (
            "Inferred - unverified" if candidate else "None"
        )
        for email, candidate in zip(final["Email"], candidates)
    ]

    email_values = final["Email"].map(
        lambda value: clean(value).lower()
    )
    duplicate_mask = (
        email_values.where(email_values != "").duplicated(keep=False)
        & (email_values != "")
    )
    final["Duplicate Email"] = duplicate_mask.map(
        {True: "Yes", False: ""}
    )

    return final, pd.DataFrame(audit)

def _global_unmatched_apollo(apollo, matching_audit):
    """Find Apollo records not matched by any DB batch."""
    matched_ids = set()

    if not matching_audit.empty and "Matched Apollo IDs" in matching_audit:
        for value in matching_audit["Matched Apollo IDs"].fillna(""):
            matched_ids.update(
                item.strip()
                for item in str(value).split("|")
                if item.strip()
            )

    if "_sophic_row_id" in apollo.columns:
        ids = apollo["_sophic_row_id"].astype(str)
    else:
        ids = pd.Series(
            (str(i + 1) for i in range(len(apollo))),
            index=apollo.index,
        )

    unmatched = apollo.loc[~ids.isin(matched_ids)].copy()

    if unmatched.empty:
        return pd.DataFrame(
            columns=CANONICAL_COLUMNS + [
                "Apollo Source File", "Apollo Source Sheet",
                "Apollo Source Row", "Apollo Source ID",
            ]
        )

    unmatched["Apollo Source File"] = unmatched.get("_source_file", "")
    unmatched["Apollo Source Sheet"] = unmatched.get("_source_sheet", "")
    unmatched["Apollo Source Row"] = unmatched.get("_row", "")
    unmatched["Apollo Source ID"] = ids.loc[unmatched.index]

    return unmatched[
        CANONICAL_COLUMNS + [
            "Apollo Source File", "Apollo Source Sheet",
            "Apollo Source Row", "Apollo Source ID",
        ]
    ].reset_index(drop=True)


def _global_qa(final, matching, unmatched, conflicts, enrichment):
    rows = []

    for field in CANONICAL_COLUMNS:
        filled = int(
            (final[field].astype(str).str.strip() != "").sum()
        )
        rows.extend([
            {"Metric": f"{field} — filled rows", "Value": filled},
            {
                "Metric": f"{field} — blank rows",
                "Value": len(final) - filled,
            },
        ])

    matched = (
        int((matching["Match Status"] == "Matched to Apollo").sum())
        if not matching.empty else 0
    )

    rows.extend([
        {"Metric": "Total DB records", "Value": len(final)},
        {"Metric": "DB records matched to Apollo", "Value": matched},
        {
            "Metric": "DB records without Apollo match",
            "Value": len(matching) - matched,
        },
        {"Metric": "Unmatched Apollo records", "Value": len(unmatched)},
        {
            "Metric": "Company fields filled from Apollo",
            "Value": len(enrichment),
        },
        {"Metric": "Field conflicts", "Value": len(conflicts)},
    ])

    return pd.DataFrame(rows)


def process_master_in_batches(
    db_source,
    apollo_standard,
    work_dir,
    batch_size=5000,
    progress_callback=None,
):
    """
    Process the master DB sequentially and persist each completed batch.

    Re-running with the same work_dir reuses completed batch files.
    """
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)

    batch_files = []

    for number, raw_batch in enumerate(
        iter_master_database_batches(db_source, batch_size), start=1
    ):
        batch_path = work / f"batch_{number:05d}.pkl"
        batch_files.append(batch_path)

        if batch_path.exists():
            if progress_callback:
                progress_callback(number, len(raw_batch), "Resumed")
            continue

        db_mapping = {column: column for column in CANONICAL_COLUMNS}
        db_standard = standardize(raw_batch, db_mapping)

        result = enrich(db_standard, apollo_standard)

        # Apollo unmatched records are calculated globally after all batches.
        result["Unmatched Records"] = pd.DataFrame()

        # Keep DB location audits from every batch, Apollo audit only once.
        location = result["Location Audit"]
        if number > 1 and not location.empty:
            location = location[location["Source"] == "DB"].copy()
        result["Location Audit"] = location

        # Persist the completed batch before moving to the next one.
        temporary = batch_path.with_suffix(".tmp")
        with temporary.open("wb") as handle:
            pickle.dump(result, handle, protocol=pickle.HIGHEST_PROTOCOL)
        temporary.replace(batch_path)

        if progress_callback:
            progress_callback(number, len(raw_batch), "Processed")

    # Combine saved results in original batch order.
    collected = {name: [] for name in AUDIT_SHEETS}

    for batch_path in batch_files:
        with batch_path.open("rb") as handle:
            result = pickle.load(handle)

        for name in AUDIT_SHEETS:
            if name == "Unmatched Records":
                continue
            collected[name].append(result.get(name))

    final = _combine(collected["Final Enriched DB"])
    matching = _combine(collected["Matching Audit"])
    conflicts = _combine(collected["Field Conflicts"])
    enrichment = _combine(collected["Enrichment Audit"])
    location = _combine(collected["Location Audit"])

    # Apply global email-pattern learning after every DB batch is available.
    final, pattern_audit = _global_email_processing(final, apollo_standard, matching)

    # Populate Revenue Size for every record with a recognized Employee Size.
    # This applies to matched and unmatched companies across all batches.
    # Preserve existing Revenue Size where Employee Size is unavailable.
    mapped_revenue = final["Employee Size"].map(
        revenue_size_from_employee_size
    )
    has_employee_mapping = mapped_revenue.map(bool)
    final.loc[has_employee_mapping, "Revenue Size"] = mapped_revenue[
        has_employee_mapping
    ]

    unmatched = _global_unmatched_apollo(apollo_standard, matching)

    qa = _global_qa(
        final, matching, unmatched, conflicts, enrichment
    )

    # Canonical 23 fields remain first and in their exact original order.
    extras = [
        "DB Source File", "DB Source Sheet", "DB Source Row", "DB Status",
        "Match Status", "Match Method", "Matched Apollo Rows",
        "Email Type", "Email Pattern", "Email Source",
        "Inferred Email (unverified)", "Duplicate Email",
    ]
    final = final[CANONICAL_COLUMNS + extras]

    return {
        "Final Enriched DB": final,
        "Matching Audit": matching,
        "Unmatched Records": unmatched,
        "Field Conflicts": conflicts,
        "Enrichment Audit": enrichment,
        "QA Report": qa,
        "Email Pattern Audit": pattern_audit,
        "Location Audit": location,
    }
