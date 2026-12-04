import hashlib
import io
import json
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from sophic_agent.ingest import combine_frames
from sophic_agent.schema import CANONICAL_COLUMNS
from sophic_agent.enrich import auto_map, standardize
from sophic_agent.batch_engine import process_master_in_batches


st.set_page_config(
    page_title="Sophic — DB + Apollo Enrichment",
    page_icon="📊",
    layout="wide",
)

st.title("Sophic Enrichment")
st.caption(
    "Our master database + Apollo company export → enriched master database. "
    "DB contacts are preserved; Apollo supplies company-level enrichment only."
)

OUTPUT_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def file_bytes(upload):
    upload.seek(0)
    return upload.getvalue()


def make_job_key(db_upload, apollo_uploads, mapping):
    """Create a resumable job key from inputs, mapping, and processing code."""
    digest = hashlib.sha256()

    digest.update(file_bytes(db_upload))

    for upload in apollo_uploads:
        digest.update(upload.name.encode("utf-8"))
        digest.update(file_bytes(upload))

    digest.update(
        json.dumps(mapping, sort_keys=True).encode("utf-8")
    )

    # Invalidate cached batches whenever relevant processing code changes.
    code_files = [
        "enrich.py",
        "batch_engine.py",
        "location_intelligence.py",
        "company_match.py",
        "schema.py",
    ]

    agent_dir = Path(__file__).parent / "sophic_agent"

    for filename in code_files:
        source_file = agent_dir / filename
        digest.update(filename.encode("utf-8"))
        digest.update(source_file.read_bytes())

    return digest.hexdigest()


def safe_excel_value(value):
    if (
        isinstance(value, str)
        and value[:1] in ("=", "+", "@", "-")
        and len(value) > 1
    ):
        return "'" + value

    return value


def create_workbook(results):
    buffer = io.BytesIO()

    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for sheet_name, frame in results.items():
            safe_frame = frame.map(safe_excel_value)

            safe_frame.to_excel(
                writer,
                sheet_name=sheet_name[:31],
                index=False,
            )

    buffer.seek(0)
    return buffer.getvalue()


def load_apollo():
    uploads = st.file_uploader(
        "Upload actual Apollo company export file(s)",
        type=["csv", "xls", "xlsx"],
        accept_multiple_files=True,
        key="apollo_upload",
    )

    if not uploads:
        return None, None, None

    raw, inspection = combine_frames(uploads)

    columns = [
        column for column in raw.columns
        if not column.startswith("__")
    ]

    st.success(
        f"Apollo imported: {len(raw):,} rows · {len(columns)} columns"
    )

    mapping = auto_map(columns)

    with st.expander("Review Apollo column mapping", expanded=True):
        left, right = st.columns(2)

        for i, canonical in enumerate(CANONICAL_COLUMNS):
            options = ["(Not mapped)"] + columns
            current = mapping.get(canonical, "(Not mapped)")

            if current not in options:
                current = "(Not mapped)"

            mapping[canonical] = (
                left if i % 2 == 0 else right
            ).selectbox(
                canonical,
                options,
                index=options.index(current),
                key=f"apollo_{canonical}",
            )

    return raw, mapping, uploads


try:
    left, right = st.columns(2)

    with left:
        st.subheader("1. Our Master DB")

        db_upload = st.file_uploader(
            "Upload your master database (.xlsx)",
            type=["xlsx"],
            accept_multiple_files=False,
            key="master_db_upload",
        )

        if db_upload is not None:
            st.success(
                f"Master DB selected: {db_upload.name} "
                f"({len(file_bytes(db_upload)) / (1024 * 1024):.2f} MB)"
            )

            st.caption(
                "The master DB will be read progressively in batches "
                "of 5,000 records. Available sheets are detected automatically. "
                "Single-sheet and multi-sheet workbooks are supported."
            )

    with right:
        st.subheader("2. Apollo Export")

        apollo_result = load_apollo()

    if db_upload is not None and apollo_result is not None:
        ap_raw, ap_map, ap_uploads = apollo_result

        st.divider()

        if st.button(
            "Match & Enrich Master DB",
            type="primary",
            use_container_width=True,
        ):
            job_key = make_job_key(
                db_upload,
                ap_uploads,
                ap_map,
            )

            work_dir = (
                Path(tempfile.gettempdir())
                / "sophic_stage2_jobs"
                / job_key
            )

            with st.spinner("Preparing Apollo company data..."):
                ap_standard = standardize(ap_raw, ap_map)

            progress_bar = st.progress(0)
            progress_text = st.empty()

            def update_progress(batch_number, batch_rows, status):
                progress_text.info(
                    f"Batch {batch_number:,} · "
                    f"{batch_rows:,} DB records · {status}"
                )

                # Indeterminate total: show progress activity without
                # claiming that the complete DB has been processed.
                progress_bar.progress(
                    min(95, 5 + (batch_number % 90))
                )

            try:
                with st.spinner(
                    "Processing master DB in resumable batches of 5,000..."
                ):
                    results = process_master_in_batches(
                        db_source=db_upload,
                        apollo_standard=ap_standard,
                        work_dir=work_dir,
                        batch_size=5000,
                        progress_callback=update_progress,
                    )

                progress_bar.progress(100)
                progress_text.success(
                    "All DB batches processed and combined."
                )

                with st.spinner("Creating final Excel workbook..."):
                    workbook_bytes = create_workbook(results)

                st.session_state["res"] = results
                st.session_state["xlsx"] = workbook_bytes
                st.session_state["job_key"] = job_key

                st.success("Enrichment completed successfully.")

            except Exception as exc:
                st.error(f"Processing stopped safely: {exc}")
                st.exception(exc)

    if "res" in st.session_state and "xlsx" in st.session_state:
        results = st.session_state["res"]
        output = results["Final Enriched DB"]

        st.divider()
        st.subheader("Enrichment Results")

        matched = (
            output["Match Status"] == "Matched to Apollo"
        ).sum()

        inferred = (
            output["Email Source"] == "Inferred - unverified"
        ).sum()

        metrics = st.columns(5)

        metrics[0].metric(
            "Final DB records",
            f"{len(output):,}",
        )

        metrics[1].metric(
            "Matched DB records",
            f"{matched:,}",
        )

        metrics[2].metric(
            "Unmatched Apollo records",
            f"{len(results['Unmatched Records']):,}",
        )

        metrics[3].metric(
            "Unverified email candidates",
            f"{inferred:,}",
        )

        metrics[4].metric(
            "Field conflicts",
            f"{len(results['Field Conflicts']):,}",
        )

        st.download_button(
            "⬇ Download enriched master workbook",
            data=st.session_state["xlsx"],
            file_name="Sophic_Final_Enriched_DB.xlsx",
            mime=OUTPUT_MIME,
            type="primary",
        )

        st.caption(
            f"Resumable job ID: {st.session_state.get('job_key', '')[:16]}"
        )

        tabs = st.tabs(list(results))

        for tab, (name, frame) in zip(tabs, results.items()):
            with tab:
                st.caption(f"{len(frame):,} rows")
                st.dataframe(
                    frame,
                    width="stretch",
                    height=420,
                )

except Exception as exc:
    st.error(f"Stopped safely: {exc}")
    st.exception(exc)
