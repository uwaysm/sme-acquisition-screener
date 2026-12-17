# SME Acquisition Screener

[![Preview of the ranked shortlist, target scorecard and charts](docs/media/demo-preview.gif)](docs/media/demo.mp4)

[▶ Watch the full demo with narration and captions (MP4, 1 min 21 sec)](docs/media/demo.mp4)

*Find small Australian businesses worth buying, rank them against an investment thesis, and see exactly why each one made the list.*

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-245777)
[![MIT licence](https://img.shields.io/badge/licence-MIT-00786e)](LICENSE)
[![Tests](https://github.com/uwaysm/sme-acquisition-screener/actions/workflows/tests.yml/badge.svg)](https://github.com/uwaysm/sme-acquisition-screener/actions/workflows/tests.yml)

## What it does

Search fund and private equity analysts spend a lot of time looking for small and medium-sized businesses that might be worth buying. This tool does the first pass for them. It gathers businesses from directories and public for-sale listings, removes businesses that appear more than once, and compares each one with the buyer's investment thesis: the industry, location, size, earnings and signs that the owner may be ready to sell or retire. It then produces a ranked shortlist, and for every business it explains in plain English why it scored the way it did. The shortlist can be downloaded as a spreadsheet for outreach.

## Why it matters

- **Saves hours of manual screening.** Hundreds of businesses can be reviewed against the thesis in seconds, so analysts spend their time on the best candidates instead of sorting spreadsheets.
- **Consistent scoring.** Every business is judged against the same criteria, so the shortlist doesn't depend on who did the screening.
- **Explainable results.** Each score comes with a breakdown and a reason for every criterion, which makes it easy to defend the shortlist to a partner or investor.
- **Better deal sourcing.** Combining directories with for-sale listings helps a searcher find more potential targets, including businesses that aren't widely marketed.

## Screenshots

**The dashboard: choose a thesis, run the screen and see the ranked shortlist.**

![SME Acquisition Screener dashboard showing the ranked shortlist](docs/img/dashboard.png)

**Why a business scored the way it did: points for each criterion, with a plain-English reason for each.**

![Score breakdown and reasons for a single target, with a map and charts](docs/img/breakdown.png)

## Results at a glance

These figures come from a sample run using the bundled Perth & WA services thesis. The sample is **synthetic** (300 fictional Australian businesses, listed 325 times across two made-up directories). The optional live mode also collects **real public listings from bsale.com.au**.

| | Sample run |
| --- | ---: |
| Business records screened | 325 |
| Duplicates found and merged | 25 |
| Unique businesses after merging | 300 |
| Businesses in WA that passed the must-have rules | 141 |
| Top-tier (A) targets | 12 |
| Highest score | 95.99 / 100 (Dorobryn Fire Safety, a fictional sample business) |

When 40 real public bsale.com.au listings from WA were added, the screen reviewed 365 records and 340 unique businesses. Listing pages rarely show revenue or earnings, so those listings receive partial-data scores and need follow-up before they're prioritised.

*The sample data is fictional and is only for demonstration. Don't use it for real outreach.*

## Key features

- **Set your own investment thesis:** industry, state, revenue, earnings, margin, distance from a city, business maturity, repeat revenue and signs the owner may be selling.
- **Three ready-made theses:** Perth & WA services, national healthcare and a classic search fund thesis.
- **Removes duplicates** that appear in more than one source, and keeps a record of what was merged.
- **Ranks and grades** every business out of 100, with an A, B or C tier.
- **Explains every score**, criterion by criterion.
- **Interactive dashboard** to adjust the importance of each criterion, filter the shortlist, see where businesses are on a map and download results.
- **Spreadsheet exports** (CSV and formatted Excel) ready to share with a team.
- **Optional live collection** of public bsale.com.au for-sale listings, which respects the site's robots.txt rules and pauses between requests.
- **Works offline** with no accounts, API keys or paid services.

---

## For developers

The rest of this README covers installation, commands, configuration and how the scoring works.

### Quickstart

Python 3.11 or newer. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
sme-screener screen --criteria criteria/example_perth_services.yaml --input data/sample --top 15 --out exports/shortlist.xlsx
sme-screener explain SYN-270 --criteria criteria/example_perth_services.yaml --input data/sample
streamlit run app/streamlit_app.py
```

`screen` writes `exports/shortlist.csv` and `exports/shortlist.xlsx`. `explain` prints the score breakdown for one target; repeat the same inputs and criteria as the screen.

The Streamlit dashboard opens on the sample data. Choose a thesis or upload a YAML file, adjust weights under **Edit weights**, read the active requirements under **Thesis**, and click **Run screen**. Filters narrow the table, charts and downloads while keeping overall ranks and summary counts. Select a business under the table to see its breakdown.

To inspect merges separately:

```bash
sme-screener dedupe --input data/sample --out exports/unique.csv   # also writes exports/unique_merges.csv
```

To regenerate the screenshots, start the dashboard, then in a second terminal (Playwright and Chromium required):

```bash
python scripts/capture_screenshots.py --url http://localhost:8501   # saves docs/img/dashboard.png and breakdown.png
```

### Record the narrated demo

From the repository root, activate the project's `.venv`. For a fresh environment, install the browser dependencies once.

```bash
python -m pip install -r scripts/requirements-demo.txt
python -m playwright install chromium
```

The recorder uses FFmpeg with libass and libx264, FFprobe, DejaVu Sans and Piper. It looks for Piper in `../_staging/tts/bin/piper` or on your PATH. Keep the voice model and its matching `.onnx.json` file together in `../_staging/voices/`, or pass a local `.onnx` path with `--voice`.

```bash
python scripts/record_demo.py
```

The default voice is `en_GB-cori-high`. To change it, append `--voice en_GB-alba-medium` or `--voice en_GB-jenny_dioco-medium`. The script starts and stops its own local Streamlit server and needs permission to open a loopback port and launch Chromium. Once the dependencies are installed, it works offline.

Edit [the scenes and narration](scripts/demo_narration.json) to change the walkthrough. Each run measures the speech, writes the timeline to `exports/demo_work/timeline.json` and saves the video and silent preview as `docs/media/demo.mp4` and `docs/media/demo-preview.gif`. The recorder extracts six frames from the finished video into `exports/demo_work/stills/` so you can check the opening frame, changed rankings, scorecard, charts, Excel preview and credits.

### Directory imports

`--input` accepts a CSV, an XLSX workbook (first sheet) or a directory containing both. Repeat `--input` to combine sources before de-duplication. A `--mapping` applies to all inputs. Keep outputs in a separate directory so they aren't re-ingested.

Only `business_name` is required. Optional canonical headings are defined in [Target](src/sme_screener/models.py); unrecognised columns are ignored. A flat YAML file can map original headings to those fields, for example `data/raw/headings.yaml`:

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

Margins and recurring revenue shares can be fractions or percent strings. Blank fields, `N/A`, `unknown`, `not disclosed`, `NaN` and `null` count as missing. Sample IDs beginning with `SYN-` are deliberately invalid ABNs. Regenerate the [sample data](data/sample/README.md) with `python scripts/generate_sample_data.py`.

### Configuration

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
| `name` | Required thesis name |
| `missing_credit` | Score for an unknown value, 0 to 1, default 0.4 |
| `criteria` | Mapping of field names to rules |
| `weight` | Non-negative relative weight, default 0. At least one must be positive |
| `hard` | Exclude records that are missing or outside the rule when true |
| `in` | List of accepted values for categorical rules (case-insensitive) |
| `min`, `max` | Inclusive bounds for numeric rules |
| `ideal` | Optional sweet spot strictly inside the bounds |
| `floor` | Credit at each bound when an ideal is set, 0 to 1, default 0.6 |
| `near` | For `location`: `{lat: -31.9523, lon: 115.8613, radius_km: 50, label: Perth CBD}` |

Supported criteria: `state`, `location`, `industry`, `revenue_aud`, `ebitda_aud`, `ebitda_margin` (derived from revenue and EBITDA if missing), `recurring_revenue_share`, `employees`, `years_operating`, `est_owner_age`, `asking_price_aud` and `succession_signals` (pipe-separated cues such as retirement, succession, health reasons, owner relocating, long tenure, no family successor and owner 60+).

### Matching and scoring

1. **De-duplicate.** Group identical ABNs first. Otherwise compare cleaned names with RapidFuzz token-set similarity of at least 93/100 in the same suburb or postcode, with states agreeing where known. Distinct known ABNs stay separate. The most complete record is kept and fields, sources and signals are combined.
2. **Hard filters.** Every required rule must pass; a zero-weight rule can still exclude.
3. **Fit.** Each rule returns a fit from 0 to 1. Missing soft inputs earn `missing_credit`.
4. **Rank.** Weights are normalised; the score is the sum of `100 × normalised weight × fit`, rounded to two decimals. 80+ is tier A, 60+ is B, the rest C. Ties favour greater data completeness, then ascending ID.

| Rule | How fit is earned |
| --- | --- |
| State and industry | Full credit for a match, zero otherwise. |
| Numeric band | Without an ideal, any in-band value earns full credit. With an ideal, fit falls linearly from 1 at the ideal to the floor at each bound. |
| Outside a band | Credit at the nearest bound multiplied by `value / min` below or `max / value` above, floored at zero. |
| Location | Haversine distance: full credit within the radius, falling linearly to zero at three radii. |
| Succession | Strongest matching cue plus 0.10 for each additional distinct cue, capped at 1. |

Scores measure fit to a thesis. They don't establish valuation or willingness to sell; verify earnings and ownership independently.

### Live scraping and ethics

Live scraping covers **bsale.com.au search pages only** and respects `robots.txt`. Check the site's current terms before running it.

```bash
sme-screener scrape bsale --region wa --max-pages 2 --out data/raw/bsale_wa.csv
sme-screener screen --criteria criteria/example_perth_services.yaml --input data/raw/bsale_wa.csv
sme-screener screen --criteria criteria/example_perth_services.yaml --input data/raw/bsale_wa.csv --input data/sample --out exports/combined.xlsx
```

The scraper checks robots.txt before each results page (following up to three same-site redirects), identifies itself with a project user agent, waits at least three seconds between requests, and refuses disallowed paths or off-site redirects. A missing robots file (404) is treated as no rules. Optional `--cache .cache/bsale` stores raw HTML locally.

Only collect permitted public business data, avoid personal contact details, and review exports before sharing. Listing pages rarely disclose revenue or EBITDA, so scraped targets get partial-data scores. POA prices stay missing, and net profit or forecasts are never substituted for EBITDA.

### Architecture and testing

See the [architecture diagram and design notes](docs/architecture.md).

```bash
pytest -q
```

97 tests cover file mapping, normalisation, fixture extraction, mocked HTTP and robots checks, de-duplication, validation, scoring and ties, CLI commands, workbook contents and Streamlit AppTest interactions. GitHub Actions runs the suite on Python 3.11 and 3.12.

### Roadmap

- Review queue for ambiguous duplicate matches with analyst overrides.
- Snapshot comparison for new prospects and score changes.
- Source-specific financial period and verification fields.

## Licence

[MIT licence](LICENSE) © 2026 Uways Minty · [Project on GitHub](https://github.com/uwaysm/sme-acquisition-screener)
