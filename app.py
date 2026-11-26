import streamlit as st
import pandas as pd
from sophic_agent.ingest import combine_frames
from sophic_agent.mapper import suggest_mapping, build_contacts
from sophic_agent.schema import CANONICAL_COLUMNS
from sophic_agent.exporter import create_workbook
from sophic_agent.company_profile import consolidate_company_profiles

st.set_page_config(page_title="Sophic Services — Stage 1", page_icon="📊", layout="wide")
st.title("Sophic Services")
st.caption("Local Python Data Automation & Standardization — Stage 1")
st.info("This starter performs local file processing only. It does not perform web research or contact enrichment.")

uploads = st.file_uploader("Upload one or more CSV, XLS or XLSX files", type=["csv", "xls", "xlsx"], accept_multiple_files=True)
job_name = st.text_input("Job name", value="Sophic_Job")

if uploads:
    try:
        raw, inspections = combine_frames(uploads)
        st.subheader("1. File inspection")
        st.dataframe(inspections, use_container_width=True)
        st.write(f"Combined input rows: **{len(raw):,}**")
        st.write("Source data preview:")
        st.dataframe(raw.drop(columns=["__sophic_row_id"], errors="ignore").head(20), use_container_width=True)

        st.subheader("2. Review header mapping")
        source_cols = [c for c in raw.columns if not c.startswith("__")]
        suggested = suggest_mapping(source_cols)
        mapping = {}
        cols = st.columns(2)
        for i, canonical in enumerate(CANONICAL_COLUMNS):
            with cols[i % 2]:
                options = ["(Not mapped)"] + source_cols
                default = suggested.get(canonical, "(Not mapped)")
                idx = options.index(default) if default in options else 0
                mapping[canonical] = st.selectbox(
                    canonical, options, index=idx, key=f"map_{canonical}",
                    help="Choose the source column that supplies this output field. Unmapped source columns are retained separately."
                )

        selected = [v for v in mapping.values() if v != "(Not mapped)"]
        duplicates = sorted({x for x in selected if selected.count(x) > 1})
        if duplicates:
            st.warning("A source column is mapped to more than one canonical field: " + ", ".join(duplicates) +
                       ". Check this carefully before exporting.")

        apply_profiles = st.checkbox(
            "Apply conservative company-level profile sharing",
            value=True,
            help="Uses exact website-domain matches or exact company names with compatible geography. Fuzzy matches are suggestions only. Existing values and person-specific fields are never overwritten."
        )

        if st.button("Build and validate Stage 1 workbook", type="primary"):
            if duplicates:
                st.error("Resolve duplicate source-column mappings before export.")
            else:
                contacts = build_contacts(raw, mapping)
                conflicts = pd.DataFrame()
                profile_audit = pd.DataFrame()
                fuzzy_suggestions = pd.DataFrame()
                if apply_profiles:
                    contacts, conflicts, profile_audit, fuzzy_suggestions = consolidate_company_profiles(contacts)
                if len(contacts) != len(raw):
                    st.error("Row preservation check failed. Export stopped.")
                else:
                    data = create_workbook(contacts, inspections, job_name.strip() or "Sophic_Job",
                                           company_conflicts=conflicts, profile_audit=profile_audit)
                    st.session_state["stage1_bytes"] = data
                    st.session_state["stage1_rows"] = len(contacts)
                    st.session_state["stage1_contacts"] = contacts
                    st.success(f"Stage 1 export validated: {len(contacts):,} rows preserved.")
                    st.write(f"Company profile values filled: **{len(profile_audit):,}**")
                    st.write(f"Company conflicts requiring review: **{len(conflicts):,}**")
                    if not conflicts.empty:
                        st.dataframe(conflicts, use_container_width=True)
                    if not fuzzy_suggestions.empty:
                        st.subheader("Possible company matches — review only")
                        st.caption("These fuzzy candidates were not merged or used to share values.")
                        st.dataframe(fuzzy_suggestions, use_container_width=True)
        if "stage1_bytes" in st.session_state:
            st.subheader("3. Stage 1 export")
            st.download_button(
                "Download Stage 1 standardized workbook",
                data=st.session_state["stage1_bytes"],
                file_name=f"{job_name.strip() or 'Sophic_Job'}_Sophic_Standardized.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            st.warning("This is the initial Stage 1 build. Advanced standardization modules are still pending; do not treat this starter as the final production-complete engine.")
    except Exception as exc:
        st.error(f"Processing stopped safely: {exc}")
else:
    st.markdown("### Workflow")
    st.markdown("Upload files → inspect → map headers → preserve source fields → validate → export.")
