import pandas as pd

from sophic_agent import batch_engine
from sophic_agent.enrich import auto_map, standardize


def make_db_batch(rows, start_id):
    frame = pd.DataFrame(rows)

    frame["__source_file"] = "Master.xlsx"
    frame["__source_sheet"] = "Sheet1"
    frame["__source_row"] = range(start_id + 1, start_id + len(frame) + 1)
    frame["__sophic_row_id"] = range(start_id, start_id + len(frame))
    frame["__db_status"] = ""

    return frame


def make_apollo():
    raw = pd.DataFrame({
        "Company Name": ["Acme Inc"],
        "Website": ["acme.com"],
        "Industry": ["Manufacturing"],
        "__source_file": ["Apollo.xlsx"],
        "__source_sheet": ["Companies"],
        "__source_row": [2],
        "__sophic_row_id": [1],
    })

    return standardize(
        raw,
        auto_map([c for c in raw.columns if not c.startswith("__")])
    )


def test_global_email_learning_across_batches(tmp_path, monkeypatch):
    first = make_db_batch([
        {
            "Company Name": "Acme Inc",
            "Website": "acme.com",
            "First Name": "Alice",
            "Last Name": "Smith",
            "Email": "alice.smith@acme.com",
        },
        {
            "Company Name": "Acme Inc",
            "Website": "acme.com",
            "First Name": "Bob",
            "Last Name": "Jones",
            "Email": "bob.jones@acme.com",
        },
    ], 1)

    second = make_db_batch([
        {
            "Company Name": "Acme Inc",
            "Website": "acme.com",
            "First Name": "Carol",
            "Last Name": "White",
            "Email": "",
        },
    ], 3)

    monkeypatch.setattr(
        batch_engine,
        "iter_master_database_batches",
        lambda source, batch_size: iter([first, second]),
    )

    results = batch_engine.process_master_in_batches(
        "fake.xlsx",
        make_apollo(),
        tmp_path / "batch_job",
        batch_size=2,
    )

    final = results["Final Enriched DB"]

    assert len(final) == 3
    assert list(final.columns[:23]) == batch_engine.CANONICAL_COLUMNS
    assert final.iloc[2]["Inferred Email (unverified)"] == "carol.white@acme.com"
    assert final.iloc[2]["Email Source"] == "Inferred - unverified"
    assert len(results["Unmatched Records"]) == 0


def test_apollo_match_is_tracked_across_batches(tmp_path, monkeypatch):
    first = make_db_batch([
        {
            "Company Name": "Acme Inc",
            "Website": "acme.com",
            "First Name": "Alice",
            "Last Name": "Smith",
        },
    ], 1)

    second = make_db_batch([
        {
            "Company Name": "Acme Inc",
            "Website": "acme.com",
            "First Name": "Bob",
            "Last Name": "Jones",
        },
    ], 2)

    monkeypatch.setattr(
        batch_engine,
        "iter_master_database_batches",
        lambda source, batch_size: iter([first, second]),
    )

    results = batch_engine.process_master_in_batches(
        "fake.xlsx",
        make_apollo(),
        tmp_path / "global_match_job",
        batch_size=1,
    )

    assert len(results["Final Enriched DB"]) == 2
    assert len(results["Matching Audit"]) == 2
    assert (results["Matching Audit"]["Match Status"] == "Matched to Apollo").all()
    assert len(results["Unmatched Records"]) == 0
