"""Stage 2: merge Our-DB with an Apollo export into the 23-column Sophic schema.

Rules: DB is authoritative for company fields, Apollo for person fields; values are never
invented. Inferred emails go to a separate unverified column. Conflicts are logged.
"""
import re
from collections import Counter, defaultdict
import pandas as pd
from .schema import CANONICAL_COLUMNS, SYNONYMS
from .mapper import norm
from .company_match import normalize_domain, normalize_company_name
from .location_intelligence import parse_location

# Priority-ordered extra synonyms (Apollo export headers first). Earlier = preferred.
PRIORITY = {
    "Company Name": ["company name", "company", "company name for emails"],
    "Job Title": ["title", "job title"],
    "Email": ["email", "work email", "email address"],
    "Email Status": ["email status", "email verification"],
    "Phone Number": ["work direct phone", "direct phone", "mobile phone", "phone", "phone number",
                     "corporate phone", "company phone"],
    "Website": ["website", "company website", "domain", "company domain"],
    "Industry": ["industry"],
    "Employee Size": ["# employees", "employees", "employee size", "company size"],
    "Revenue Size": ["annual revenue", "revenue", "revenue size"],
    "Physical Address": ["physical", "physical address", "company address", "street address", "address", "company street"],
    "City": ["company city", "city"],
    "State": ["company state", "state"],
    "Zip Code": ["zipcode", "company postal code", "company zip", "postal code", "zip", "zip code"],
    "Country": ["company country", "country"],
    "LinkedIn Link": ["person linkedin url", "linkedin url", "linkedin", "company linkedin url"],
    "Level": ["seniority", "level"],
    "Department": ["departments", "department"],
    "Job Function": ["sub departments", "job function", "function"],
}
PHONE_COLS = PRIORITY["Phone Number"]
PERSON = ["First Name", "Last Name", "Job Title", "Email", "Email Status", "Phone Number",
          "LinkedIn Link", "Level", "Department", "Job Function"]
COMPANY = [c for c in CANONICAL_COLUMNS if c not in PERSON + ["Extra Field"]]
FREE = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "aol.com", "icloud.com",
        "live.com", "proton.me", "protonmail.com", "rediffmail.com", "yahoo.in", "gmx.com"}
ROLE = {"info", "contact", "sales", "support", "admin", "hello", "office", "hr", "careers",
        "marketing", "enquiries", "inquiries", "mail", "team", "accounts", "billing", "help"}


def auto_map(columns):
    """canonical -> source column using priority order (exact normalized match)."""
    by_norm = {}
    for c in columns:
        by_norm.setdefault(norm(c), c)
    out = {}
    for canon in CANONICAL_COLUMNS:
        opts = [norm(x) for x in PRIORITY.get(canon, [])] + [norm(x) for x in SYNONYMS.get(canon, [])] + [norm(canon)]
        out[canon] = next((by_norm[o] for o in opts if o in by_norm), "(Not mapped)")
    return out


_PLACEHOLDERS = {"nan", "none", "n/a", "null", "nil", "n.a.", "-", "--"}
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff"), None)


def _fix_text(value):
    """Remove invisible characters and repair common mojibake."""
    if "\u00e2\u20ac" in value or "\u00c3" in value:
        try:
            value = value.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass

    return value.translate(_INVISIBLE)


def _clean_cell(value):
    """Convert missing spreadsheet values and placeholders into empty strings."""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass

    value = _fix_text(str(value)).strip()

    if value.casefold() in _PLACEHOLDERS:
        return ""

    return value


def normalize_revenue_size(value):
    """Normalize a single Apollo revenue band to the requested output format."""
    value = _clean_cell(value)
    if not value:
        return ""

    # Multiple Apollo revenue bands are ambiguous; do not choose one.
    if re.search(r",\s*(?=usd\s)", value, flags=re.IGNORECASE):
        return ""

    key = re.sub(r"[^a-z0-9]", "", value.casefold())

    bands = {
        "usdunder500000": "USD Under 500,000",
        "usd500000to1mil": "USD 500,000 to 1 mil",
        "usd1milto5mil": "USD 1 mil to 5 mil",
        "usd5milto10mil": "USD 5 mil to 10 mil",
        "usd10milto25mil": "USD 10 mil to 25 mil",
        "usd10mil25mil": "USD 10 mil to 25 mil",
        "usd25milto50mil": "USD 25 mil to 50 mil",
        "usd50milto100mil": "USD 50 mil to 100 mil",
        "usd100milto250mil": "USD 100 mil to 250 mil",
        "usd250milto500mil": "USD 250 mil to 500 mil",
        "usd500milto1bil": "USD 500 mil to 1 bil",
        "usd1bilto5bil": "USD 1 bil to 5 bil",
        "usdover5bil": "USD Over 5 bil",
    }

    if key in {"na", "n/a", "none", "null"}:
        return ""

    # Preserve an unfamiliar source value rather than invent a band.
    return bands.get(key, value)


def standardize(df, mapping):
    """Return canonical frame and preserve combined-location audit details."""
    df = df.reset_index(drop=True)
    out = pd.DataFrame(index=df.index)

    for canon in CANONICAL_COLUMNS:
        src = mapping.get(canon, "(Not mapped)")
        out[canon] = (
            df[src].map(_clean_cell)
            if src in df.columns
            else ""
        )

    # Normalize known revenue bands without deriving revenue from employee size.
    out["Revenue Size"] = out["Revenue Size"].map(normalize_revenue_size)

    # Coalesce phone values from all phone-like source columns.
    by_norm = {norm(c): c for c in df.columns}
    for p in PHONE_COLS:
        if p in by_norm:
            fill = df[by_norm[p]].map(_clean_cell)
            out["Phone Number"] = out["Phone Number"].where(
                out["Phone Number"] != "", fill
            )

    # Detect Apollo's combined City/State column without requiring manual mapping.
    combined_col = next(
        (
            c for c in df.columns
            if norm(c) in {"city state", "citystate"}
        ),
        None,
    )

    location_original = []
    location_status = []
    location_notes = []
    parsed_city = []
    parsed_state = []
    parsed_zip = []
    parsed_country = []

    for idx in df.index:
        original = _clean_cell(df.at[idx, combined_col]) if combined_col else ""
        parsed = parse_location(original)

        location_original.append(original)
        location_status.append(parsed["Location Status"])
        location_notes.append(parsed["Location Notes"])
        parsed_city.append(parsed["City"])
        parsed_state.append(parsed["State"])
        parsed_zip.append(parsed["Zip Code"])
        parsed_country.append(parsed["Country"])

        # Parsed values fill blanks only; supplied canonical values take priority.
        for field in ("City", "State", "Zip Code", "Country"):
            if not out.at[idx, field] and parsed[field]:
                out.at[idx, field] = parsed[field]

    # Internal audit fields; these are not part of the 23-column canonical schema.
    out["_location_original"] = location_original
    out["_location_input_present"] = bool(combined_col)
    out["_location_status"] = location_status
    out["_location_notes"] = location_notes
    out["_location_parsed_city"] = parsed_city
    out["_location_parsed_state"] = parsed_state
    out["_location_parsed_zip"] = parsed_zip
    out["_location_parsed_country"] = parsed_country

    out["_row"] = (
        df["__source_row"].map(_clean_cell)
        if "__source_row" in df
        else (df.index + 2).astype(str)
    )

    # Preserve master-database traceability without changing canonical columns.
    for source_field, output_field in (
        ("__source_file", "_source_file"),
        ("__source_sheet", "_source_sheet"),
        ("__db_status", "_db_status"),
        ("__sophic_row_id", "_sophic_row_id"),
    ):
        out[output_field] = (
            df[source_field].map(_clean_cell)
            if source_field in df.columns
            else ""
        )

    return out


def _ascii(s):
    return re.sub(r"[^a-z]", "", str(s).lower())


def detect_pattern(email, first, last):
    local, _, dom = str(email).lower().partition("@")
    f, l = _ascii(first), _ascii(last)
    if not (local and f and l):
        return ""
    cands = {"first.last": f"{f}.{l}", "firstlast": f + l, "first_last": f"{f}_{l}",
             "first-last": f"{f}-{l}", "f.last": f"{f[0]}.{l}", "flast": f[0] + l,
             "first.l": f"{f}.{l[0]}", "firstl": f + l[0], "last.first": f"{l}.{f}",
             "lastfirst": l + f, "last.f": f"{l}.{f[0]}", "lastf": l + f[0], "first": f, "last": l}
    return next((k for k, v in cands.items() if v == local), "")


def apply_pattern(pattern, first, last):
    f, l = _ascii(first), _ascii(last)
    if not (f and l and pattern):
        return ""
    m = {"first.last": f"{f}.{l}", "firstlast": f + l, "first_last": f"{f}_{l}", "first-last": f"{f}-{l}",
         "f.last": f"{f[0]}.{l}", "flast": f[0] + l, "first.l": f"{f}.{l[0]}", "firstl": f + l[0],
         "last.first": f"{l}.{f}", "lastfirst": l + f, "last.f": f"{l}.{f[0]}", "lastf": l + f[0],
         "first": f, "last": l}
    return m.get(pattern, "")


def email_type(email, website_domain):
    if not email or "@" not in email:
        return "Missing"
    local, dom = email.lower().rsplit("@", 1)
    if dom in FREE:
        return "Free/personal provider"
    if local in ROLE:
        return "Role-based generic"
    if website_domain and (dom == website_domain or dom.endswith("." + website_domain)):
        return "Corporate (matches website)"
    return "Corporate (domain differs from website)" if website_domain else "Corporate (website unknown)"


LEVELS = [("C-Level", r"\b(ceo|cto|cfo|coo|cio|cmo|chief|founder|co-?founder|owner|president|chairman|managing director|md)\b"),
          ("VP", r"\b(vp|vice president|svp|evp)\b"), ("Director", r"\b(director|head of|head)\b"),
          ("Manager", r"\b(manager|lead|supervisor)\b"), ("Senior", r"\b(senior|sr|principal)\b"),
          ("Entry", r"\b(intern|trainee|junior|jr|associate|assistant)\b")]
DEPTS = [("Information Technology", r"\b(it|information technology|software|engineer|developer|devops|data|security|cto|cio|infrastructure)\b"),
         ("Sales", r"\b(sales|business development|account executive|revenue)\b"),
         ("Marketing", r"\b(marketing|brand|growth|content|seo|cmo)\b"),
         ("Finance", r"\b(finance|accounting|accounts|cfo|controller|treasury)\b"),
         ("Human Resources", r"\b(hr|human resources|talent|recruit|people)\b"),
         ("Operations", r"\b(operations|supply chain|logistics|procurement|coo|production)\b"),
         ("Executive", r"\b(ceo|founder|owner|president|managing director|chairman)\b")]


def classify_title(title):
    t = str(title).lower()
    lvl = next((n for n, rx in LEVELS if re.search(rx, t)), "")
    dep = next((n for n, rx in DEPTS if re.search(rx, t)), "")
    return lvl, dep


def parse_number(text):
    s = str(text).lower().replace(",", "").replace("$", "").replace("₹", "").strip()
    m = re.findall(r"(\d+(?:\.\d+)?)\s*([kmb])?", s)
    if not m:
        return None
    mult = {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}
    vals = [float(n) * mult[u] for n, u in m]
    return max(vals) if "-" in s or "to" in s else vals[0]


def band(value, edges, labels):
    for e, lab in zip(edges, labels):
        if value <= e:
            return lab
    return labels[-1]


def employee_category(text):
    v = parse_number(text)
    return "" if v is None else band(v, [10, 50, 200, 500, 1000, 5000, 10000],
                                     ["1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10000+"])


def revenue_category(text):
    v = parse_number(text)
    return "" if v is None else band(v, [1e6, 1e7, 5e7, 1e8, 5e8, 1e9],
                                     ["<$1M", "$1M-$10M", "$10M-$50M", "$50M-$100M", "$100M-$500M", "$500M-$1B", "$1B+"])


def employee_size_range_from_text(text):
    """Convert employee counts/ranges into the exact requested employee-size labels."""
    value = str(text or "").strip().lower().replace(",", "")
    if not value or value in {"nan", "none", "n/a", "null"}:
        return ""

    numbers = re.findall(r"\d+(?:\.\d+)?", value)
    if not numbers:
        return ""

    upper = float(numbers[-1])

    if ("over" in value or "+" in value) and upper >= 10000:
        return "Over 10,000"
    if upper > 10000:
        return "Over 10,000"

    bands = [
        (5, "1 to 5"),
        (10, "5 to 10"),
        (20, "10 to 20"),
        (50, "20 to 50"),
        (100, "50 to 100"),
        (250, "100 to 250"),
        (500, "250 to 500"),
        (1000, "500 to 1,000"),
        (5000, "1,000 to 5,000"),
        (10000, "5,000 to 10,000"),
    ]

    for limit, label in bands:
        if upper <= limit:
            return label

    return "Over 10,000"


def revenue_size_from_employee_size(text):
    """Return the exact requested revenue-size label for an employee-size range."""
    employee_range = employee_size_range_from_text(text)

    mapping = {
        "1 to 5": "USD Under 500,000",
        "5 to 10": "USD 500,000 to 1 mil",
        "10 to 20": "USD 1 mil to 5 mil",
        "20 to 50": "USD 5 mil to 10 mil",
        "50 to 100": "USD 10 mil to 25 mil",
        "100 to 250": "USD 25 mil to 50 mil",
        "250 to 500": "USD 50 mil to 100 mil",
        "500 to 1,000": "USD 100 mil to 250 mil",
        "1,000 to 5,000": "USD 250 mil to 500 mil",
        "5,000 to 10,000": "USD 500 mil to 1 bil",
        "Over 10,000": "USD Over 5 bil",
    }

    return mapping.get(employee_range, "")


def _geo_ok(a, b):
    for f in ("Country", "State", "City"):
        x, y = str(a.get(f, "")).casefold(), str(b.get(f, "")).casefold()
        if x and y and x != y:
            return False
    return True


def _cmp(field, value):
    if field == "Website":
        return normalize_domain(value) or value.casefold()
    if field == "Company Name":
        return normalize_company_name(value)
    if field == "Revenue Size":
        return normalize_revenue_size(value).casefold()
    return value.casefold()


LEVEL_MAP = {"c suite": "C-Level", "founder": "C-Level", "owner": "C-Level", "partner": "C-Level", "vp": "VP",
             "head": "Director", "director": "Director", "manager": "Manager", "senior": "Senior",
             "entry": "Entry", "intern": "Entry"}


def _email_domain(email):
    return email.lower().rsplit("@", 1)[1] if "@" in email else ""

def _learn_company_email_pattern(apollo_rows):
    """
    Learn an email pattern from Apollo person records belonging
    to one matched company.

    Requires at least 2 distinct people and 80% agreement.
    Returns the selected pattern and its actual email domain.
    """
    from collections import defaultdict, Counter

    samples = defaultdict(lambda: defaultdict(set))

    for _, row in apollo_rows.iterrows():
        email = _clean_cell(row.get("Email", "")).lower()
        first = _clean_cell(row.get("First Name", ""))
        last = _clean_cell(row.get("Last Name", ""))

        if not email or "@" not in email or not first or not last:
            continue

        local, domain = email.rsplit("@", 1)

        if not domain or domain in FREE or local in ROLE:
            continue

        pattern = detect_pattern(email, first, last)

        if not pattern:
            continue

        person_key = (
            norm(first),
            norm(last),
        )

        samples[domain][person_key].add(pattern)

    valid_patterns = []
    audit_rows = []

    for email_domain, people in samples.items():

        # Ignore duplicate or contradictory examples for the same person.
        clean_samples = {
            person: next(iter(patterns))
            for person, patterns in people.items()
            if len(patterns) == 1
        }

        if not clean_samples:
            continue

        counts = Counter(clean_samples.values())
        pattern, agreeing = counts.most_common(1)[0]

        sample_count = len(clean_samples)
        confidence = agreeing / sample_count

        eligible = (
            sample_count >= 2
            and confidence >= 0.80
        )

        audit_rows.append({
            "Email Domain": email_domain,
            "Pattern": pattern,
            "Samples": sample_count,
            "Agreeing": agreeing,
            "Confidence": round(confidence, 2),
            "Eligible": eligible,
            "Used For Inference": False,
        })

        if eligible:
            valid_patterns.append({
                "Email Domain": email_domain,
                "Pattern": pattern,
                "Samples": sample_count,
                "Confidence": round(confidence, 2),
            })

    # Do not arbitrarily choose between multiple valid email domains.
    selected = valid_patterns[0] if len(valid_patterns) == 1 else None

    if selected:
        for item in audit_rows:
            if item["Email Domain"] == selected["Email Domain"]:
                item["Used For Inference"] = True

    return selected, audit_rows


def _build_location_audit(db, apollo):
    """Audit combined and separately supplied location fields by source."""
    audit_columns = [
        "Source", "Source Row", "Company Name", "Website",
        "Original Combined Location",
        "Input Physical Address", "Input City", "Input State",
        "Input Zip Code", "Input Country",
        "Parsed City", "Parsed State", "Parsed Zip Code", "Parsed Country",
        "Final City", "Final State", "Final Zip Code", "Final Country",
        "Location Status", "Location Notes",
    ]

    records = []
    location_fields = [
        "Physical Address", "City", "State", "Zip Code", "Country"
    ]

    for source_name, frame in (("DB", db), ("Apollo", apollo)):
        for _, row in frame.iterrows():
            separate_location_present = any(
                _clean_cell(row.get(field, "")) for field in location_fields
            )
            combined_location_present = bool(
                _clean_cell(row.get("_location_original", ""))
            )
            flagged_present = bool(row.get("_location_input_present", False))

            if not (
                separate_location_present
                or combined_location_present
                or flagged_present
            ):
                continue

            status = row.get("_location_status", "")
            if separate_location_present:
                status = "Provided separately"

            records.append({
                "Source": source_name,
                "Source Row": row.get("_row", ""),
                "Company Name": row.get("Company Name", ""),
                "Website": row.get("Website", ""),
                "Original Combined Location": row.get("_location_original", ""),
                "Input Physical Address": row.get("Physical Address", ""),
                "Input City": row.get("City", ""),
                "Input State": row.get("State", ""),
                "Input Zip Code": row.get("Zip Code", ""),
                "Input Country": row.get("Country", ""),
                "Parsed City": row.get("_location_parsed_city", ""),
                "Parsed State": row.get("_location_parsed_state", ""),
                "Parsed Zip Code": row.get("_location_parsed_zip", ""),
                "Parsed Country": row.get("_location_parsed_country", ""),
                "Final City": row.get("City", ""),
                "Final State": row.get("State", ""),
                "Final Zip Code": row.get("Zip Code", ""),
                "Final Country": row.get("Country", ""),
                "Location Status": status,
                "Location Notes": row.get("_location_notes", ""),
            })

    return pd.DataFrame(records, columns=audit_columns)


def enrich(db, apollo):
    """DB-first company enrichment. DB contacts remain the complete output base."""
    location_audit = _build_location_audit(db, apollo)
    db = db.copy().reset_index(drop=True)
    ap = apollo.copy().reset_index(drop=True)

    # Build Apollo indexes for fast, deterministic company matching.
    ap["_dom"] = ap["Website"].map(normalize_domain)
    ap["_name"] = ap["Company Name"].map(normalize_company_name)

    # Stable Apollo identity across all master-DB batches.
    if "_sophic_row_id" in ap.columns:
        ap["_apollo_id"] = ap["_sophic_row_id"].astype(str)
    else:
        ap["_apollo_id"] = (ap.index + 1).astype(str)

    ap_by_dom = defaultdict(list)
    ap_by_name = defaultdict(list)

    for i, row in ap.iterrows():
        if row["_dom"]:
            ap_by_dom[row["_dom"]].append(i)
        if row["_name"]:
            ap_by_name[row["_name"]].append(i)

    final = db.copy()
    matching_audit = []
    conflicts = []
    enrichment_audit = []
    matched_apollo = set()
    company_patterns = {}
    pattern_audit_by_company = {}

    for i, d in db.iterrows():
        domain = normalize_domain(d.get("Website", ""))
        name = normalize_company_name(d.get("Company Name", ""))

        candidates = []
        method = ""

        # Exact website-domain match has priority.
        if domain and domain in ap_by_dom:
            candidates = ap_by_dom[domain]
            method = "Exact website domain"

        # Fallback: exact normalized company name, provided website
        # domains do not conflict. Geography is not identity evidence.
        elif name and name in ap_by_name:
            for j in ap_by_name[name]:
                a = ap.loc[j]
                ap_domain = a["_dom"]
                if domain and ap_domain and domain != ap_domain:
                    continue
                candidates.append(j)

            if candidates:
                method = "Exact company name (no conflicting website domain)"

        matched_apollo.update(candidates)

        apollo_rows = [
            str(ap.at[j, "_row"]) for j in candidates
        ]

        matching_audit.append({
            "DB Source File": d.get("_source_file", ""),
            "DB Source Sheet": d.get("_source_sheet", ""),
            "DB Source Row": d.get("_row", ""),
            "Company Name": d.get("Company Name", ""),
            "DB Website": d.get("Website", ""),
            "Normalized Domain": domain,
            "Match Status": "Matched to Apollo" if candidates else "No Apollo match",
            "Match Method": method,
            "Apollo Candidate Count": len(candidates),
            "Matched Apollo Rows": " | ".join(apollo_rows),
            "Matched Apollo IDs": " | ".join(
                str(ap.at[j, "_apollo_id"]) for j in candidates
            ),
        })

        if not candidates:
            continue

        # Learn the email topology from Apollo records for this company.
        selected_pattern, company_pattern_audit = (
            _learn_company_email_pattern(ap.loc[candidates])
            )

        company_patterns[i] = selected_pattern

        company_key = (
            normalize_domain(d.get("Website", "")),
            normalize_company_name(d.get("Company Name", "")),
            )

        for audit_item in company_pattern_audit:
            audit_key = company_key + (audit_item["Email Domain"],)
            pattern_audit_by_company[audit_key] = {
                "Company Name": d.get("Company Name", ""),
                "Website": d.get("Website", ""),
                **audit_item,
            }




        # Person-level enrichment: exact First Name + Last Name
        # within the already-matched company.
        db_first = norm(_clean_cell(d.get("First Name", "")))
        db_last = norm(_clean_cell(d.get("Last Name", "")))

        if db_first and db_last:
            person_rows = [
                j for j in candidates
                if norm(_clean_cell(ap.at[j, "First Name"])) == db_first
                and norm(_clean_cell(ap.at[j, "Last Name"])) == db_last
            ]

            person_source_rows = [
                str(ap.at[j, "_row"]) for j in person_rows
                if _clean_cell(ap.at[j, "_row"])
            ]

            for field in ("Email", "Phone Number"):
                person_values = [
                    _clean_cell(ap.at[j, field])
                    for j in person_rows
                    if _clean_cell(ap.at[j, field])
                ]

                if not person_values:
                    continue

                distinct_person_values = {}
                for value in person_values:
                    distinct_person_values.setdefault(_cmp(field, value), value)

                db_value = _clean_cell(d.get(field, ""))

                if len(distinct_person_values) > 1:
                    conflicts.append({
                        "DB Source Sheet": d.get("_source_sheet", ""),
                        "DB Source Row": d.get("_row", ""),
                        "Company": d.get("Company Name", ""),
                        "Field": field,
                        "DB Value": db_value,
                        "Apollo Values": " | ".join(dict.fromkeys(person_values)),
                        "Applied Value": db_value,
                        "Conflict Reason": "Matched Apollo person records disagree",
                    })
                    continue

                ap_value = next(iter(distinct_person_values.values()))

                if db_value:
                    if _cmp(field, db_value) != _cmp(field, ap_value):
                        conflicts.append({
                            "DB Source Sheet": d.get("_source_sheet", ""),
                            "DB Source Row": d.get("_row", ""),
                            "Company": d.get("Company Name", ""),
                            "Field": field,
                            "DB Value": db_value,
                            "Apollo Values": ap_value,
                            "Applied Value": db_value,
                            "Conflict Reason": "Existing DB person value differs from Apollo",
                        })
                    continue

                final.at[i, field] = ap_value
                enrichment_audit.append({
                    "DB Source Sheet": d.get("_source_sheet", ""),
                    "DB Source Row": d.get("_row", ""),
                    "Company": d.get("Company Name", ""),
                    "Field": field,
                    "Previous Value": "",
                    "New Value": ap_value,
                    "Apollo Source Rows": " | ".join(person_source_rows),
                    "Match Method": method + " + exact person name",
                })

        # Company fields: retain existing company-level fill/conflict rules.
        for field in COMPANY:
            db_value = _clean_cell(d.get(field, ""))
            ap_values = [
                _clean_cell(ap.at[j, field])
                for j in candidates
                if _clean_cell(ap.at[j, field])
            ]

            if not ap_values:
                continue

            distinct = {}
            for value in ap_values:
                distinct.setdefault(_cmp(field, value), value)

            if len(distinct) > 1:
                conflicts.append({
                    "DB Source Sheet": d.get("_source_sheet", ""),
                    "DB Source Row": d.get("_row", ""),
                    "Company": d.get("Company Name", ""),
                    "Field": field,
                    "DB Value": db_value,
                    "Apollo Values": " | ".join(dict.fromkeys(ap_values)),
                    "Applied Value": db_value,
                    "Conflict Reason": "Apollo candidate records disagree",
                })
                continue

            ap_value = next(iter(distinct.values()))

            if db_value:
                if _cmp(field, db_value) != _cmp(field, ap_value):
                    conflicts.append({
                        "DB Source Sheet": d.get("_source_sheet", ""),
                        "DB Source Row": d.get("_row", ""),
                        "Company": d.get("Company Name", ""),
                        "Field": field,
                        "DB Value": db_value,
                        "Apollo Values": ap_value,
                        "Applied Value": db_value,
                        "Conflict Reason": "Existing DB value differs from Apollo",
                    })
                continue

            final.at[i, field] = ap_value
            enrichment_audit.append({
                "DB Source Sheet": d.get("_source_sheet", ""),
                "DB Source Row": d.get("_row", ""),
                "Company": d.get("Company Name", ""),
                "Field": field,
                "Previous Value": "",
                "New Value": ap_value,
                "Apollo Source Rows": " | ".join(apollo_rows),
                "Match Method": method,
            })

    # Derive classifications only where the DB/Apollo data left them blank.
    for i, row in final.iterrows():
        level, department = classify_title(row.get("Job Title", ""))
        if not row.get("Level", "") and level:
            final.at[i, "Level"] = level
        if not row.get("Department", "") and department:
            final.at[i, "Department"] = department
        # Enforce the exact Employee Size and Revenue Size formats in the final output.
        employee_range = employee_size_range_from_text(row.get("Employee Size", ""))
        if employee_range:
            final.at[i, "Employee Size"] = employee_range

        revenue_value = normalize_revenue_size(row.get("Revenue Size", ""))
        if revenue_value:
            final.at[i, "Revenue Size"] = revenue_value
        elif _clean_cell(row.get("Revenue Size", "")):
            # Ambiguous multiple-band Apollo values must not be guessed.
            final.at[i, "Revenue Size"] = ""

        if not row.get("Employee Category", ""):
            final.at[i, "Employee Category"] = employee_category(row.get("Employee Size", ""))
        if not row.get("Revenue Category", ""):
            final.at[i, "Revenue Category"] = revenue_category(row.get("Revenue Size", ""))

    # Apply the approved Apollo email pattern for each matched company.
    # The batch engine also performs global inference after combining batches.
    domains = final["Website"].map(normalize_domain)

    final["Email Type"] = [
        email_type(email, domain)
        for email, domain in zip(final["Email"], domains)
    ]

    detected_patterns = [
        detect_pattern(email, first, last)
        for email, first, last in zip(
            final["Email"], final["First Name"], final["Last Name"]
        )
    ]

    inferred = []
    output_patterns = []

    for i, row in final.iterrows():
        selected = company_patterns.get(i)
        actual_pattern = detected_patterns[len(inferred)]

        output_pattern = actual_pattern or (
            selected.get("Pattern", "") if selected else ""
        )

        candidate = ""
        if (
            not _clean_cell(row.get("Email", ""))
            and _clean_cell(row.get("First Name", ""))
            and _clean_cell(row.get("Last Name", ""))
            and selected
        ):
            local = apply_pattern(
                selected["Pattern"],
                row.get("First Name", ""),
                row.get("Last Name", ""),
            )
            email_domain = selected.get("Email Domain", "")

            if local and email_domain:
                candidate = f"{local}@{email_domain}"

        output_patterns.append(output_pattern)
        inferred.append(candidate)

    final["Email Pattern"] = output_patterns
    final["Inferred Email (unverified)"] = inferred
    pattern_audit = list(pattern_audit_by_company.values())
    final["Email Source"] = [
        "Existing" if email else (
            "Inferred - unverified" if candidate else "None"
        )
        for email, candidate in zip(final["Email"], inferred)
    ]

    duplicate_mask = (
        final["Email"].str.lower().where(final["Email"] != "").duplicated(keep=False)
        & (final["Email"] != "")
    )
    final["Duplicate Email"] = duplicate_mask.map({True: "Yes", False: ""})

    # Keep source lineage visible in the final workbook.
    final["DB Source File"] = final.get("_source_file", "")
    final["DB Source Sheet"] = final.get("_source_sheet", "")
    final["DB Source Row"] = final.get("_row", "")
    final["DB Status"] = final.get("_db_status", "")

    match_lookup = {
        (item["DB Source Sheet"], item["DB Source Row"]): item
        for item in matching_audit
    }

    statuses = []
    methods = []
    matched_rows = []

    for _, row in final.iterrows():
        item = match_lookup.get(
            (row.get("_source_sheet", ""), row.get("_row", "")), {}
        )
        statuses.append(item.get("Match Status", "No Apollo match"))
        methods.append(item.get("Match Method", ""))
        matched_rows.append(item.get("Matched Apollo Rows", ""))

    final["Match Status"] = statuses
    final["Match Method"] = methods
    final["Matched Apollo Rows"] = matched_rows

    # Unmatched Apollo rows are reported, never appended to the master DB.
    unmatched_indexes = [j for j in ap.index if j not in matched_apollo]
    unmatched = ap.loc[unmatched_indexes].copy()

    if not unmatched.empty:
        unmatched["Apollo Source Row"] = unmatched["_row"]
        unmatched["Apollo Source File"] = unmatched.get("_source_file", "")
        unmatched["Apollo Source Sheet"] = unmatched.get("_source_sheet", "")
        unmatched = unmatched[
            CANONICAL_COLUMNS
            + ["Apollo Source File", "Apollo Source Sheet", "Apollo Source Row"]
        ]
    else:
        unmatched = pd.DataFrame(
            columns=CANONICAL_COLUMNS
            + ["Apollo Source File", "Apollo Source Sheet", "Apollo Source Row"]
        )

    # Preserve the canonical 23 columns at the start of the final sheet.
    extra_columns = [
        "DB Source File", "DB Source Sheet", "DB Source Row", "DB Status",
        "Match Status", "Match Method", "Matched Apollo Rows",
        "Email Type", "Email Pattern", "Email Source",
        "Inferred Email (unverified)", "Duplicate Email",
    ]
    final_output = final[CANONICAL_COLUMNS + extra_columns].copy()

    conflict_columns = [
        "DB Source Sheet", "DB Source Row", "Company", "Field",
        "DB Value", "Apollo Values", "Applied Value", "Conflict Reason",
    ]
    conflict_frame = pd.DataFrame(conflicts, columns=conflict_columns)

    enrichment_columns = [
        "DB Source Sheet", "DB Source Row", "Company", "Field",
        "Previous Value", "New Value", "Apollo Source Rows", "Match Method",
    ]
    enrichment_frame = pd.DataFrame(enrichment_audit, columns=enrichment_columns)

    qa_rows = []
    for field in CANONICAL_COLUMNS:
        filled = int((final_output[field].astype(str).str.strip() != "").sum())
        qa_rows.append({
            "Metric": f"{field} — filled rows",
            "Value": filled,
        })
        qa_rows.append({
            "Metric": f"{field} — blank rows",
            "Value": len(final_output) - filled,
        })

    qa_rows.extend([
        {"Metric": "Total DB records", "Value": len(final_output)},
        {"Metric": "DB records matched to Apollo", "Value": sum(
            1 for item in matching_audit if item["Match Status"] == "Matched to Apollo"
        )},
        {"Metric": "DB records without Apollo match", "Value": sum(
            1 for item in matching_audit if item["Match Status"] == "No Apollo match"
        )},
        {"Metric": "Unmatched Apollo records", "Value": len(unmatched)},
        {"Metric": "Company fields filled from Apollo", "Value": len(enrichment_frame)},
        {"Metric": "Field conflicts", "Value": len(conflict_frame)},
    ])

    return {
        "Final Enriched DB": final_output,
        "Matching Audit": pd.DataFrame(matching_audit),
        "Unmatched Records": unmatched,
        "Field Conflicts": conflict_frame,
        "Enrichment Audit": enrichment_frame,
        "QA Report": pd.DataFrame(qa_rows),
        "Email Pattern Audit": pd.DataFrame(pattern_audit),
        "Location Audit": location_audit,
    }
