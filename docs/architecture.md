# Architecture

```mermaid
flowchart LR
    CSV[CSV or Excel] --> Ingest[Ingest and map fields]
    Sample[Seeded sample] --> Ingest
    Bsale[Optional Bsale search] --> Gate[Robots and pacing]
    Gate --> Parse[Parse public listings]
    Parse --> Snapshot[Local CSV]
    Snapshot --> Ingest
    Ingest --> Normalise[Normalise to Target]
    Normalise --> Dedupe[ABN then name and locality]
    Dedupe --> Audit[Merge report]
    Dedupe --> Score[Hard filters and weighted scores]
    YAML[Validated YAML] --> Score
    Score --> Rank[Rank and tier]
    Rank --> CLI[CLI and explanations]
    Rank --> Dashboard[Streamlit dashboard]
    CLI --> Export[CSV and Excel]
    Dashboard --> Export
```

## Boundaries

- `ingest/files.py` reads strings first to preserve identifiers and leading zeros.
  Column mapping happens before type conversion. Optional fields stay unknown
  unless a value can be derived, such as margin from EBITDA and revenue.
- `ingest/scrapers/` separates paced HTTP from a pure HTML parser. The optional
  live command writes a snapshot so analysts can rerun screens offline.
- `models.Target` carries a single immutable record. `normalise.py` owns sector
  heuristics, price conventions and transition phrases. Division codes are
  indicative and reflect the selected industry label.
- `dedupe.py` groups ABNs, then searches suburb and postcode blocks for
  unkeyed records. Comparing within blocks avoids scanning the full directory
  for each name, though a large single locality can still require quadratic
  comparisons. The merge report identifies the contributing records.
- `criteria.py` validates YAML into immutable rules. `scoring.py` evaluates each
  target and returns a ranked pandas frame. Both presentation layers use the
  same breakdown function and `export.py` serializers.
- Streamlit reads the bundled portfolio. It caches input and recent exports
  in memory. Its geographic view uses Plotly Scattergeo with a
  local schematic coastline. Native layers are disabled to avoid TopoJSON downloads. The CLI supports private
  directory files without putting them in the sample directory.

## Reproducibility and review

Keep the original input snapshot, criteria file, any mapping and the merge
report together. For dashboard adjustments the workbook records the actual
weights. The screen is deterministic for a fixed input and thesis. A fresh
scrape can change years operating because the parser uses the collection
year when a founding year is available.

Recheck ambiguous identity matches, qualifications in advertised prices and
source reporting periods before using a shortlist. Different directories
can describe different financial years. The merger does not reconcile periods.
