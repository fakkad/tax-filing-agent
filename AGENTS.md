# Agent Instructions — Tax Filing Agent

You are helping the user prepare their 2025 US personal tax return. This project automates parsing tax documents and producing a verified summary. The user's only job is to download their tax documents and drop them into the right folders. **You do everything else.**

## Your Workflow

### Phase 1: Setup (first session only)

1. **Check Python environment.** If `venv/` does not exist, create it:
   ```bash
   python3.11 -m venv venv && source venv/bin/activate && pip install -e .
   ```
   If it does exist, just activate: `source venv/bin/activate`

2. **Check for `tax_agent/taxpayer_config.py`.** If it does not exist, copy the sample:
   ```bash
   cp tax_agent/taxpayer_config.sample.py tax_agent/taxpayer_config.py
   ```

3. **Populate the config by reading the user's documents.** This is critical:
   - Scan `Tax Documents/` for PDFs. Read each one to extract:
     - **Taxpayer and spouse names** (from W-2 employee fields, 1099 recipient fields)
     - **Employer names** (from W-2 employer fields — build the `EMPLOYER_MAP`)
     - **Filing address** (from W-2 Box e/f or 1099 recipient address)
     - **States involved** (from W-2 state fields)
   - Scan `Business Expenses/` for credit card statements. Extract:
     - **Card label and last 4 digits** (from statement header)
   - Ask the user to confirm or correct what you found before writing the config.
   - If the user has a home office, ask for the details (address, square footage, rent, period) and populate `HOME_OFFICE`.
   - If the user has an LLC or business entity, ask for the name and populate `BUSINESS_ENTITY_NAME`.

4. **Write `taxpayer_config.py`** with the populated values.

### Phase 2: Run the Summary Pipeline

```bash
source venv/bin/activate
python -m tax_agent.summary.run --verbose
```

This produces `output/TAX_SUMMARY_2025.md`. Read it and present the key findings to the user.

### Phase 3: Review and Resolve

1. **Read `output/TAX_SUMMARY_2025.md`** — the full generated summary.
2. **Present a concise overview** to the user:
   - Total household income (W-2 + 1099 + investment)
   - Total business deductions
   - Home office deduction (if applicable)
   - Capital gains/losses
   - Open questions that need resolution
3. **Work through Open Questions** one at a time with the user. These are items the parser flagged for manual review:
   - Documents that couldn't be classified (`UNKNOWN` type)
   - Income that couldn't be attributed to taxpayer vs. spouse
   - Amounts that need verification (rollovers, backdoor Roth, etc.)
4. **For UNKNOWN documents**: read the PDF, determine what it is, and either:
   - Add a new parser in `parsers.py` if it's a common format
   - Manually extract the data and note it for the user
5. **For image-only PDFs** (OCR failures): tell the user the file couldn't be read and ask them to provide the key numbers manually.

### Phase 4: Iterate

After resolving questions:
- Update `taxpayer_config.py` if needed (new open questions, corrected info)
- Re-run: `python -m tax_agent.summary.run --verbose`
- The pipeline is incremental — only new/changed files are re-parsed
- To force a full re-parse: `rm output/summary_state.json`
- Review the updated summary and repeat until all questions are resolved

## Key Files

| File | Purpose |
|------|---------|
| `tax_agent/taxpayer_config.py` | **All personal info lives here.** Names, addresses, employers, home office params, standing questions. Gitignored. |
| `tax_agent/summary/run.py` | Main orchestrator. Entry point: `run_summary()` |
| `tax_agent/summary/parsers.py` | All document parsing. ~1300 lines. This is where you add new parsers. |
| `tax_agent/summary/formatter.py` | Generates the Markdown output. Edit to change what the summary shows. |
| `tax_agent/summary/home_office.py` | Home office deduction calculator (IRS regular method). |
| `tax_agent/summary/scanner.py` | SHA-256 checksum-based change detection. |
| `tax_agent/config.py` | Tax constants — 2025 brackets, deductions, IRS category mappings. |
| `output/TAX_SUMMARY_2025.md` | **The main output.** Single source of truth for all parsed data. |
| `output/summary_data.json` | Parsed data cache (for incremental runs). |
| `output/summary_state.json` | File checksums. Delete to force full re-parse. |

## Document Folders

| Folder | What Goes Here |
|--------|---------------|
| `Tax Documents/` | W-2s, 1099s (NEC, INT, DIV, R, K, B, Q), K-1s, 1095s, Form 3922, any IRS tax form |
| `Business Expenses/` | Credit card statements (monthly PDFs), rent receipts, expense CSVs |
| `Health Coverage/` | 1095-B and 1095-C forms |

## How Document Parsing Works

1. `scanner.py` finds all `.pdf`, `.xls`, `.xlsx` files in the scan directories
2. `parsers.py:classify_document()` identifies the type from filename + text content
3. The appropriate parser extracts structured data into a dict
4. `run.py:_aggregate_parsed_documents()` routes parsed data into income, expenses, investments
5. `formatter.py` renders everything into Markdown

### Person Attribution

The parsers use `_identify_person(text)` to determine if a document belongs to the taxpayer or spouse. This searches for first/last name fragments from `taxpayer_config.py`. If neither name is found, the document is flagged as `person: "unknown"` and appears in Open Questions.

### Employer Attribution

The parsers use `_identify_employer(text)` to look up employer names from `EMPLOYER_MAP` in the config. If you find a W-2 that isn't matched, add the employer to the map.

## Adding a New Document Parser

When the pipeline classifies a document as `UNKNOWN`:

1. Read the PDF to understand its format
2. Add a classification rule in `classify_document()` (match on text content)
3. Write a `parse_<type>()` function that returns a dict with the extracted data
4. Route the new type in `parse_document()` at the bottom of parsers.py
5. Handle it in `_aggregate_parsed_documents()` in run.py
6. Add display logic in `formatter.py` if it introduces a new section

## Important Rules

- **Decimal precision**: All dollar amounts must use `Decimal`, never `float`. Use `_parse_dec()` for parsing.
- **Source citations**: Every extracted data point must carry a `source` field pointing to the originating file.
- **No silent guessing**: If something is ambiguous, add it to Open Questions rather than making an assumption.
- **Incremental safety**: Never modify `summary_state.json` by hand. Delete it to force a full re-parse.
- **Config is PII**: `taxpayer_config.py` is gitignored. Never commit it or echo its contents in responses visible to others.
- **The summary is the source of truth**: After running the pipeline, `TAX_SUMMARY_2025.md` is the authoritative document. All decisions should be traceable back to it.

## Common Tasks

### "I just added new documents"
```bash
python -m tax_agent.summary.run --verbose
```
Only the new files will be parsed. Read the updated summary.

### "The parser got something wrong"
Fix the parser in `parsers.py`, then force re-parse:
```bash
rm output/summary_state.json
python -m tax_agent.summary.run --verbose
```

### "I need to add a document type you don't support"
Follow the "Adding a New Document Parser" section above. The pattern is always: classify -> parse -> aggregate -> format.

### "What's my tax situation?"
Read `output/TAX_SUMMARY_2025.md` and summarize:
- Total income by person
- Total deductions (Schedule C + standard)
- Investment gains/losses
- Open questions remaining
- Withholding vs. estimated liability (if calculable)

## What This Tool Does NOT Do

- It does not file taxes. It produces a summary for a human or CPA to review.
- It does not calculate final tax liability (the scaffolded `logic/` modules are not yet wired up).
- It does not handle state-specific forms (scaffolded but not implemented).
- It does not provide tax advice. Flag uncertainties as Open Questions for professional review.
