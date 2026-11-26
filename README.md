# Sophic Services — Stage 2 Enrichment

Streamlit application for enriching an existing master contact database using Apollo company export data.

## Features

- Processes the existing master database in batches.
- Supports multiple Apollo CSV, XLS, and XLSX exports.
- Matches companies using website domains and conservative company-name matching.
- Preserves original database contacts and existing values.
- Fills missing company information using matched Apollo records.
- Standardizes employee size and revenue size.
- Supports company-level email-pattern inference with unverified candidates.
- Generates matching, unmatched-record, conflict, enrichment, location, and QA audit sheets.
- Exports the enriched database as an Excel workbook.

## Run locally

Install dependencies:

    pip install -r requirements.txt

Start the application:

    python -m streamlit run app_enrich.py

## Deployment

Main Streamlit entry point: app_enrich.py

Dependencies are listed in requirements.txt.

## Data privacy

Do not commit master databases, Apollo exports, customer data, or credentials to this repository.
