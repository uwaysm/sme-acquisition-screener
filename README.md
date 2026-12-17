# SME Acquisition Screener

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-245777)
[![MIT licence](https://img.shields.io/badge/licence-MIT-00786e)](LICENSE)
[![Tests](https://github.com/uwaysm/sme-acquisition-screener/actions/workflows/tests.yml/badge.svg)](https://github.com/uwaysm/sme-acquisition-screener/actions/workflows/tests.yml)

Turn Australian business directories and for-sale listings into a ranked outreach list. The screener reconciles duplicate records, applies an acquisition thesis from YAML and shows how each business earned its score. Run a repeatable batch from the command line or explore the sample portfolio in Streamlit. Screening and exports work offline without credentials.

**Sample data is synthetic.** The 300 businesses, owners, identifiers and financials are fictional. Never use the demonstration list for outreach. A separate, trimmed public listing fixture is used only in offline tests.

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
| 325 | 25 | 300 | 141 | 12 |

## Features

- CSV and Excel imports with optional heading maps, Australian state and currency handling, and indicative ANZSIC division codes.
- Exact ABN and locality-constrained fuzzy matching with a source and merge audit trail.
- Three editable theses, required filters, partial credit for missing fields and per-target explanations.
- Dashboard with weight sliders, shortlist filters, geographic distribution, score contributions and downloads.
- Paired CSV and formatted Excel exports with frozen headers, autofilters, AUD formats, criteria and score breakdown sheets.
- Optional, rate-limited Bsale snapshot command and offline fixture tests.

## Run the demo

Use Python 3.11 or newer. From the repository root, create an environment, install the project and run the Perth screen.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
sme-screener screen --criteria criteria/example_perth_services.yaml --input data/sample --top 15 --out exports/shortlist.xlsx
sme-screener explain SYN-270 --criteria criteria/example_perth_services.yaml --input data/sample
streamlit run app/streamlit_app.py
```

The screen writes `exports/shortlist.csv` and `exports/shortlist.xlsx`. In this sample, Dorobryn Fire Safety (`SYN-270`) ranks first at 95.99. For another result, use `sme-screener explain <ID> --criteria criteria/example_perth_services.yaml --input data/sample`, replacing `<ID>` with the retained ID. Explanations recompute the screen, so repeat the same inputs, mapping and criteria.

The dashboard opens on the sample portfolio. Choose a thesis or upload a YAML file. **Thesis** shows the active requirements and normalised weights. **Run screen** reloads the sample. Filters narrow the table, charts and downloads while preserving the overall ranks and summary counts. Select a business below the table to inspect its score.

To inspect the merge decisions separately, run `sme-screener dedupe --input data/sample --out exports/unique.csv`. This also writes `exports/unique_merges.csv`.

### Screenshots

With the app running and Playwright and Chromium already available, use a second terminal in the same environment.

```bash
python scripts/capture_screenshots.py --url http://localhost:8501
```

The script saves 1600 × 1000 stills to `docs/img/dashboard.png` and `docs/img/breakdown.png`.

## Directory imports

Point `--input` at a CSV, XLSX workbook (first sheet) or directory containing both. Repeat `--input` to combine sources before deduplication. A supplied mapping applies to all inputs. Keep outputs in a separate directory to avoid re-ingesting them. Use UTF-8 CSV and unique record IDs. If omitted, IDs use the filename stem and row number, and the source defaults to the filename stem.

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

Use AUD, margins and recurring revenue shares as fractions or percent strings, and whole numbers for ages, employee counts and years. Blank fields, `N/A`, `unknown`, `not disclosed`, `NaN` and `null` are missing. Supply 11-digit ABNs as text. Spaces and hyphens are removed. The importer checks shape only. Sample IDs beginning with `SYN-` are deliberately invalid. Regenerate the [sample](data/sample/README.md) with `python scripts/generate_sample_data.py`.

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
| `ideal` | Optional numeric sweet spot strictly inside the supplied bounds |
| `floor` | Credit at each supplied bound with an ideal, from 0 to 1, default 0.6 |
| `near` | For location rules, supply `{lat: -31.9523, lon: 115.8613, radius_km: 50, label: Perth CBD}` |

| Criterion | Input and interpretation |
| --- | --- |
| `state` | Australian state or territory code or full name |
| `location` | Great-circle distance from the target's `lat` and `lon` to the centre in `near` |
| `recurring_revenue_share` | Fraction of annual revenue that recurs, e.g. 0.7 for 70% |
| `industry` | Sector label. Common synonyms use the [industry mapping](src/sme_screener/normalise.py) |
| `succession_signals` | Pipe-separated flags. Recognised cues include retirement, succession, health reasons, owner relocating, long tenure, no family successor and owner 60+ (also accepts `owner over 60`). Use `none` for a known absence |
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
3. **Compute fit.** Use the rules below. Missing soft inputs earn `missing_credit`.
4. **Rank.** Divide each weight by total weight. Sum `100 × normalised weight × fit` and round to two decimals. At least 80 points earns A, at least 60 earns B and the remainder earn C. Ties favour greater data completeness, then ascending ID. Completeness is the observed fraction of all configured criteria, including required rules.

| Rule | How the score is earned |
| --- | --- |
| State and industry | A matching choice earns full credit. Other known values earn zero. |
| Numeric band | Without an ideal, every in-band value earns full credit. With an ideal, fit falls linearly from 1 at the ideal to the floor at each bound. On an unbounded side, fit stays at 1 beyond the ideal. |
| Outside a numeric band | Multiply the credit at the nearest bound by `max(0, value / min)` below the minimum or `max / value` above the maximum. Negative values below a zero minimum earn zero. |
| Location | Haversine distance earns full credit through the radius, then falls linearly to zero at three radii. A required location excludes targets beyond the radius or missing either coordinate. |
| Succession | Use the strongest matching cue and add 0.10 for each additional distinct match, capped at 1. Any match passes a required rule. |

Retirement starts at 0.90, no family successor at 0.80, succession discussions at 0.75, health reasons or relocation at 0.70, owner age 60+ or custom cues at 0.50 and long tenure at 0.25. Where flags are absent, the importer looks for explicit wording in the description and an owner age of at least 60. The sample uses `none` for a known absence of cues.

For the small WA example above, a WA plumber with A$250,000 EBITDA earns 60 industry points and 20 EBITDA points for a total of 80. With undisclosed EBITDA the total falls to 76 and completeness to two-thirds.

Scores measure thesis fit. They cannot establish valuation or willingness to sell. Confirm contracts, transition cues and financial periods independently.

## Live scraping and ethics

Live scraping covers **bsale.com.au search pages only** and respects `robots.txt`. Only the first command below requires internet access. Check the site's current terms and your permission to collect and reuse the data before running it.

```bash
sme-screener scrape bsale --region wa --max-pages 2 --out data/raw/bsale_wa.csv
sme-screener screen --input data/raw/bsale_wa.csv
sme-screener screen --input data/raw/bsale_wa.csv --input data/sample --out exports/combined.xlsx
```

The adapter requests robots.txt before each results page, identifies itself with a project user agent, waits at least three seconds between requests and honours longer crawl delays. It treats a missing robots file (404) as no rules. It follows up to three redirects within bsale.com.au and www.bsale.com.au, checking robots again for every redirected results page. It refuses disallowed paths, off-site redirects and other robots verification failures. Requests use a 15-second timeout. Optional `--cache .cache/bsale` stores raw HTML locally and still checks robots on reuse. Avoid retaining unnecessary copies.

Only collect permitted public business data. Avoid personal contact details, limit access and retention, and never bypass restrictions. A robots allowance alone cannot establish reuse rights. The parser reads search cards and skips contact controls. Free text can still contain personal information. Review and redact before sharing any exports.

The eight-card fixture captures one page structure. Live markup and policies may change. Prices use the midpoint of advertised ranges and exclude unspecified stock adjustments. POA remains missing. Net profit and forecasts are never substituted for EBITDA. Listing pages rarely disclose EBITDA. Scraped targets receive partial-data scores for missing soft criteria. Review completeness and verify earnings before prioritising a lead.

## Architecture and testing

See the [pipeline diagram and design notes](docs/architecture.md). From the repository root run the offline suite.

```bash
.venv/bin/pytest -q
```

Tests cover file mapping, normalisation, fixture extraction, mocked HTTP and robots checks, duplicate resolution, validation, scoring and ties, CLI commands, workbook contents and Streamlit AppTest interactions. GitHub Actions runs the suite on Python 3.11 and 3.12.

## Roadmap

- Review queue for ambiguous duplicate matches with analyst overrides.
- Snapshot comparison for new prospects and score changes.
- Source-specific financial period and verification fields.

## Licence and author

[MIT licence](LICENSE) © 2026 Uways Minty · [Project on GitHub](https://github.com/uwaysm/sme-acquisition-screener)
