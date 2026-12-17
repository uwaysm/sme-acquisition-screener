# SME Acquisition Screener

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-245777)
[![MIT licence](https://img.shields.io/badge/licence-MIT-00786e)](LICENSE)
[![68 tests](https://img.shields.io/badge/tests-68%20passing-00786e)](tests/)

Turn Australian business directories and for-sale listings into a ranked outreach list. The screener reconciles duplicate records, applies an acquisition thesis from YAML and shows how each business earned its score. Run a repeatable batch from the command line or explore the sample portfolio in Streamlit. Screening and exports work offline without credentials.

**Sample data is synthetic.** The 300 businesses, owners, identifiers and financials are fictional. Never use the demonstration list for outreach. A separate, trimmed public listing fixture is used only in parser tests.

## Why this matters for searchers

A search fund pursuing entrepreneurship through acquisition (ETA) may review hundreds of businesses before making a handful of calls. A consistent screen helps an intern work through a large directory while keeping the searcher's geography, operating history and earnings preferences visible. Combining permitted directory data with broker listings also supports proprietary deal sourcing beyond the advertised market.

A weekly workflow might look like this.

1. Save dated directory exports and permitted listing snapshots locally. Map headings and review the duplicate clusters.
2. Screen the combined sources against the agreed thesis. Inspect the top 25 alongside their missing fields and reasons.
3. Verify identity, recurring contracts, earnings quality and ownership context with primary evidence. Select candidates for appropriate outreach and record follow-up in the team's CRM.
4. Keep the input snapshot, thesis and workbook together so next week's changes can be explained.

### Sample run

The bundled Perth thesis gives the following result with the default weights.

| Input rows | Duplicate rows merged | Unique businesses | Pass WA filter | Tier A |
| ---: | ---: | ---: | ---: | ---: |
| 325 | 25 | 300 | 141 | 43 |

## Features

- CSV and Excel imports with optional heading maps, Australian state and currency handling, and indicative ANZSIC division codes.
- Exact ABN and locality-constrained fuzzy matching with a source and merge audit trail.
- Three editable theses, required filters, partial credit for missing fields and per-target explanations.
- Dashboard with weight sliders, shortlist filters, geographic distribution, score contributions and downloads.
- Paired CSV and formatted Excel exports with frozen headers, autofilters, AUD formats, criteria and score breakdown sheets.
- Optional, rate-limited Bsale snapshot command and offline fixture tests.

## Quickstart

Use Python 3.11 or newer. Run commands from the repository root. For a fresh environment with access to dependencies, install the project and test extras.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
```

For the **pre-provisioned offline environment**, use its existing dependencies, setuptools 77+ and wheel. This is the editable installation tested with Python 3.13.

```bash
source .venv/bin/activate
python -m pip install --no-index --no-build-isolation -e .
```

Run the example and inspect the first business.

```bash
sme-screener screen --criteria criteria/example_perth_services.yaml \
  --input data/sample/ --top 25 --out exports/shortlist.xlsx
sme-screener explain SYN-055
sme-screener dedupe --input data/sample/ --out exports/unique.csv
streamlit run app/streamlit_app.py
```

The screen writes `exports/shortlist.csv` and `exports/shortlist.xlsx`. The dedupe command writes `unique.csv` and `unique_merges.csv`. The default input and criteria for `explain` are the sample directory and Perth thesis. Pass the same `--input`, `--mapping` and `--criteria` used for a custom run. Explanations are recomputed for retained IDs.

The dashboard opens with the sample screen. Choose a thesis or upload a YAML file, adjust weights and narrow the results. **Run screen** reloads the sample. KPI counts describe the full screen. Filters preserve the original ranks and narrow the table, details, charts and downloads.

## Screenshots

Planned captures are linked here for the [dashboard](docs/img/dashboard.png), [score breakdown](docs/img/breakdown.png) and [CLI](docs/img/cli.png).

## Directory imports

Point `--input` at one CSV, one XLSX workbook (first sheet), or a directory containing both. Keep outputs in a separate directory to avoid re-ingesting them. Use UTF-8 CSV and unique record IDs. If omitted, IDs use the filename stem and row number, and the source defaults to the filename stem.

The only required field is `business_name`. Optional canonical headings are defined in [Target](src/sme_screener/models.py). Unrecognised columns are ignored. Use a flat YAML file mapping original headings to those fields, for example `data/raw/headings.yaml`.

```yaml
Company: business_name
Registration: abn
Category: industry
Locality: suburb
Region: state
Annual sales: revenue_aud
Operating EBITDA: ebitda_aud
```

```bash
sme-screener screen --input data/raw/directory.xlsx \
  --mapping data/raw/headings.yaml --out exports/directory.xlsx
```

Use AUD, margins as fractions or percent strings, and whole numbers for ages, employee counts and years. Blank fields, `N/A`, `unknown`, `not disclosed`, `NaN` and `null` are missing. Supply 11-digit ABNs as text. Spaces and hyphens are removed. The importer checks shape only. Sample IDs beginning with `SYN-` are deliberately invalid. Regenerate the [sample](data/sample/README.md) with `python scripts/generate_sample_data.py`.

## Configuration

Start with [Perth services](criteria/example_perth_services.yaml), [national healthcare](criteria/example_national_healthcare.yaml) or [classic search fund](criteria/example_search_fund_classic.yaml).

```yaml
name: WA maintenance
missing_credit: 0.4
criteria:
  state: {in: [WA], hard: true}
  industry: {in: [Plumbing, HVAC, Electrical], weight: 3}
  ebitda_aud: {min: 500000, max: 3000000, weight: 2}
```

| YAML key | Meaning |
| --- | --- |
| `name` | Required nonempty thesis name |
| `missing_credit` | Soft score for an unknown value, 0 to 1, default 0.4 |
| `criteria` | Required mapping of field names below to rules |
| `weight` | Non-negative relative weight, default 0. At least one must be positive |
| `hard` | Boolean, default false. Exclude missing or out-of-range records when true |
| `in` | Required nonempty list for categorical rules. Any case-insensitive match passes |
| `min`, `max` | Inclusive non-negative bounds for numeric rules. Supply one or both |

| Criterion | Input and interpretation |
| --- | --- |
| `state` | Australian state or territory code or full name |
| `industry` | Sector label. Common synonyms use the [industry mapping](src/sme_screener/normalise.py) |
| `succession_signals` | Pipe-separated flags. Recognised cues include retirement, succession, health reasons, owner relocating, long tenure, no family successor and owner over 60. Use `none` for a known absence |
| `revenue_aud` | Annual revenue in dollars |
| `ebitda_aud` | Annual EBITDA in dollars |
| `ebitda_margin` | EBITDA divided by revenue, e.g. 0.12 for 12%. Derived if missing and both amounts are available with nonzero revenue |
| `asking_price_aud` | Advertised price in dollars |
| `employees` | Headcount |
| `years_operating` | Years since establishment |
| `est_owner_age` | Estimated age in years when explicitly provided |

## Matching and scoring methodology

1. **Resolve identity.** Group identical ABNs first. For unkeyed rows, compare cleaned names using RapidFuzz token-set similarity of at least 93/100 in the same suburb or postcode. Known states must agree for fuzzy matches. Distinct known ABNs stay separate. Prefer the record with the most populated fields, fill gaps and combine sources, URLs and signal flags. Inspect the report for shared trading names and false positives.
2. **Apply hard filters.** Each required rule must match exactly or fall within its bounds. A zero-weight rule can still exclude. Required rules with positive weights also contribute points.
3. **Compute fit.** A known categorical match earns 1, otherwise 0. In-band numeric values earn 1. Below the minimum use `max(0, value / min)`, with zero fit below a zero minimum. Above the maximum use `max / value`. Missing soft inputs use `missing_credit`.
4. **Rank.** Divide each weight by total weight. Sum `100 × normalised weight × fit` and round to two decimals. At least 80 points earns A, at least 60 earns B and the remainder earn C. Ties favour greater data completeness, then ascending ID. Completeness is the observed fraction of all configured criteria, including required rules.

For the small WA example above, a WA plumber with A$250,000 EBITDA earns 60 industry points and 20 EBITDA points for a total of 80. With undisclosed EBITDA the total falls to 76 and completeness to two-thirds.

Scores measure thesis fit. They cannot establish valuation or willingness to sell. Sector preferences are a proxy for recurring work. Confirm contracts, transition cues and financial periods independently.

## Live scraping and ethics

The following **optional command requires internet access**. Check the site's current terms and your permission to collect and reuse the data before running it.

```bash
sme-screener scrape bsale --region wa --max-pages 2 --out data/raw/bsale_wa.csv
```

The adapter requests robots.txt before each results page, identifies itself with a project user agent, waits at least three seconds between requests and honours longer crawl delays. It treats a missing robots file (404) as no rules. It refuses disallowed paths, redirects and robots verification errors. Requests use a 15-second timeout. Optional `--cache .cache/bsale` stores raw HTML locally and still checks robots on reuse. Avoid retaining unnecessary copies.

Only collect permitted public business data. Avoid personal contact details, limit access and retention, and never bypass restrictions. A robots allowance alone cannot establish reuse rights. The parser reads search cards and skips contact controls. Free text can still contain personal information. Review and redact before sharing any exports.

The eight-card fixture captures one page structure. Live markup and policies may change. Prices use the midpoint of advertised ranges and exclude unspecified stock adjustments. POA remains missing. Net profit and forecasts are never substituted for EBITDA. Incomplete listings should prompt further research.

## Architecture and testing

See the [pipeline diagram and design notes](docs/architecture.md). From the repository root run the offline suite.

```bash
.venv/bin/pytest -q
```

Tests cover file mapping, normalisation, fixture extraction, mocked HTTP and robots checks, duplicate resolution, validation, scoring and ties, CLI commands, workbook contents and Streamlit AppTest interactions. The tests badge is a static local result.

## Roadmap

- Review queue for ambiguous duplicate matches with analyst overrides.
- Snapshot comparison for new prospects and score changes.
- Source-specific financial period and verification fields.

## Licence and author

[MIT licence](LICENSE) © 2026 Uways Minty · [Project on GitHub](https://github.com/uwaysm/sme-acquisition-screener)
