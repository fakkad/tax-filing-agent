# Tax Filing Agent — 2025 Tax Year

An open-source CLI tool that automates the preparation of complex US personal tax returns. Drop your tax documents into the project folders, configure your personal details, and run the agent to produce a single, auditable Markdown summary of all income, deductions, investments, and open questions.

**This is not a filing tool** — it produces a verified, organized summary. A human or professional CPA reviews and files based on this document.

---

## Who This Is For

Filers with complexity that makes manual organization painful:

- Multiple W-2s across different states and employers
- 1099-NEC / 1099-K nonemployee compensation
- Retirement rollovers (401k, IRA) requiring verification
- Business expenses on a dedicated credit card (Schedule C)
- Home office deduction (regular method)
- Investment income, dividends, and capital gains/losses with carry-forward
- Multi-state filing (e.g., VA + CA)
- LLC / partnership K-1 pass-through income

---

## Quick Start

### Option A: With a Coding Agent (Recommended)

If you're using Claude Code, Cursor, or another AI coding assistant:

1. **Clone the repo** and open it in your agent
2. **Download your tax documents** and drop them into the folders:
   - W-2s, 1099s, K-1s → `Tax Documents/`
   - Credit card statements → `Business Expenses/`
   - Health coverage (1095) forms → `Health Coverage/`
3. **Tell the agent**: "Set up the project and run the tax summary"

The agent will read `AGENTS.md`, set up the environment, scan your documents to auto-populate the config, run the pipeline, and walk you through the results. See `AGENTS.md` for the full agent playbook.

### Option B: Manual Setup

```bash
# 1. Clone the repo
git clone <repo-url>
cd Public_Tax_Filing_Project

# 2. Set up Python environment
python3.11 -m venv venv
source venv/bin/activate
pip install -e .

# 3. Configure your personal info
cp tax_agent/taxpayer_config.sample.py tax_agent/taxpayer_config.py
# Edit taxpayer_config.py with your names, addresses, employers, etc.

# 4. Add your tax documents
# Drop PDFs into: Tax Documents/
# Drop credit card statements into: Business Expenses/
# Drop health coverage forms into: Health Coverage/

# 5. Run the summary generator
python -m tax_agent.summary.run
# Output: output/TAX_SUMMARY_2025.md
```

---

## Project Structure

```
Public_Tax_Filing_Project/
│
├── README.md                          ← You are here
├── pyproject.toml                     ← Python package config
├── requirements.txt                   ← Dependencies
│
├── tax_agent/                         ← Main Python package
│   ├── taxpayer_config.py             ← YOUR personal info (gitignored)
│   ├── taxpayer_config.sample.py      ← Template — copy and fill in
│   ├── cli.py                         ← Click-based CLI entry point
│   ├── config.py                      ← Tax constants (brackets, deductions, IRS maps)
│   │
│   ├── summary/                       ← PRIMARY PIPELINE (this is what you run)
│   │   ├── run.py                     ← Main orchestrator — start here
│   │   ├── scanner.py                 ← Checksum-based file change detection
│   │   ├── parsers.py                 ← All document parsing logic (~1000 lines)
│   │   ├── formatter.py               ← Markdown summary generation
│   │   └── home_office.py             ← Home office deduction calculator
│   │
│   ├── ingest/                        ← Extended ingestion (scaffolded)
│   ├── logic/                         ← Business logic modules (scaffolded)
│   ├── interview/                     ← Interactive Q&A (scaffolded)
│   ├── output/                        ← Form generation (scaffolded)
│   └── models/                        ← Shared data models
│
├── Tax Documents/                     ← Drop your W-2s, 1099s, K-1s here
├── Business Expenses/                 ← Drop credit card statements here
├── Health Coverage/                   ← Drop 1095 forms here
│
├── output/                            ← Generated output (gitignored)
│   ├── TAX_SUMMARY_2025.md            ← MAIN OUTPUT
│   ├── summary_data.json              ← Parsed data cache
│   └── summary_state.json             ← File checksums for incremental runs
│
├── templates/                         ← Blank IRS PDF forms (future)
└── tests/                             ← Unit tests
```

---

## Configuration

All personal information lives in `tax_agent/taxpayer_config.py`. This file is **gitignored** and never committed.

Copy the sample and edit it:

```bash
cp tax_agent/taxpayer_config.sample.py tax_agent/taxpayer_config.py
```

Key settings:

| Setting | What It Does |
|---------|-------------|
| `TAXPAYER_FULL` / `SPOUSE_FULL` | Names used for document attribution and display |
| `FILING_STATUS` | S, MFJ, MFS, HOH, QSS |
| `FILING_ADDRESS` | Address shown on the summary |
| `EMPLOYER_MAP` | Maps employer name fragments to display names and person (taxpayer/spouse) |
| `HOME_OFFICE` | Square footage, rent, period — set to `{}` to skip |
| `STANDING_OPEN_QUESTIONS` | Items that always appear in the Open Questions section |

---

## How It Works

### Core Philosophy

1. **Single Source of Truth** — All data in `TAX_SUMMARY_2025.md` with `[Source: filename]` citations
2. **Incremental Processing** — SHA-256 checksums detect file changes; only new/modified files are re-parsed
3. **No Silent Conflicts** — Contradictions flagged in "Open Questions" rather than silently overwritten
4. **Decimal Precision** — Python `Decimal` type throughout; never floating-point

### Pipeline

1. `scanner.py` — Scans `Tax Documents/` and `Business Expenses/` for PDFs and Excel files
2. `parsers.py` — Classifies each document and extracts structured data
3. `home_office.py` — Calculates the home office deduction using the IRS regular method
4. `formatter.py` — Generates the Markdown summary with tables and collapsible sections
5. `run.py` — Orchestrates the full pipeline

### Supported Document Types

| Type | Parser | What It Extracts |
|------|--------|-----------------|
| W-2 (Gusto) | `parse_w2_gusto()` | Wages, withholding, Box 12 codes, employer EIN |
| W-2 (ADP) | `parse_w2_adp()` | Same as above, different layout |
| 1099-NEC | `parse_1099_nec()` | Nonemployee compensation, payer |
| 1099-R (Rollover) | `parse_1099_r()` | Distribution amount, Code G verification |
| 1099-R (IRA) | `parse_1099_r()` | Distribution amount, Code 2, Form 8606 flag |
| 1099 (Brokerage PDF) | `parse_wealthfront_1099()` | Interest, dividends, account numbers |
| 1099-B (Excel) | `parse_wealthfront_xls()` | Transaction-level capital gains/losses |
| Credit Card (Chase) | `parse_cc_chase()` | Date, merchant, amount per transaction |
| Rent Statement | `parse_rent_statement()` | Property address, monthly rent, payments |
| Schedule K-1 (1065) | `parse_k1_1065()` | Partnership income, capital accounts |
| 1095-B | _(acknowledged)_ | Health coverage confirmation |

### Incremental Runs

On the first run, every document is parsed. On subsequent runs:
- Only new or modified files are re-parsed
- Unchanged documents are loaded from `summary_data.json` cache
- Delete `output/summary_state.json` to force a full re-parse

---

## Key Tax Constants (2025)

Defined in `tax_agent/config.py`:

| Constant | Value |
|----------|-------|
| Standard Deduction (MFJ) | $29,200 |
| 401(k) Contribution Limit | $23,500 |
| SS Wage Base Cap | $176,100 |
| Capital Loss Annual Limit | $3,000 |

---

## Dependencies

```
pymupdf         ← PDF text extraction
pandas          ← Excel/CSV handling
openpyxl        ← Excel support
click           ← CLI framework
python-dateutil ← Date parsing
rich            ← Terminal output formatting
```

---

## Contributing

1. Fork the repo
2. Create a feature branch
3. Add tests for new parsers or logic
4. Submit a PR

### Adding a New Document Parser

1. Add a classification rule in `parsers.py:classify_document()`
2. Write a `parse_<type>()` function that returns a dict
3. Route it in `parse_document()` at the bottom of parsers.py
4. Handle the new type in `run.py:_aggregate_parsed_documents()`
5. Add display logic in `formatter.py` if needed

---

## Disclaimer

This tool assists with data organization and preparation only. It does not constitute tax advice. All figures in `TAX_SUMMARY_2025.md` must be verified against source documents before filing. Consult a qualified tax professional for advice specific to your situation.

---

## License

MIT
