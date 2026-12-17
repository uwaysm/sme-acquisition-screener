"""Command-line entry points. Only the scrape command uses the network."""

from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Iterator

import pandas as pd
import requests
import typer
import yaml
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .criteria import Criteria, load_criteria
from .dedupe import Merge, deduplicate
from .export import csv_bytes, write_shortlist
from .ingest.files import load_targets, read_mapping
from .ingest.scrapers.base import PoliteScraper
from .ingest.scrapers.bsale import scrape as scrape_bsale
from .models import Target
from .scoring import breakdown, score_targets

app = typer.Typer(no_args_is_help=True, help="Screen Australian acquisition targets.")
console = Console()
SAMPLE = Path("data/sample")
PERTH = Path("criteria/example_perth_services.yaml")
InputPaths = Annotated[list[Path] | None, typer.Option(
    "--input", exists=True, help="CSV, XLSX or directory. Repeat to combine. Defaults to data/sample."
)]
MappingPath = Annotated[Path | None, typer.Option("--mapping", exists=True)]


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except (ValueError, OSError, requests.RequestException, yaml.YAMLError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc


def _load(paths: list[Path] | None, mapping: Path | None) -> list[Target]:
    headings = read_mapping(mapping) if mapping else None
    return [row for path in paths or [SAMPLE] for row in load_targets(path, headings)]


def _rank(paths: list[Path] | None, mapping: Path | None,
          criteria: Path) -> tuple[Criteria, pd.DataFrame]:
    thesis = load_criteria(criteria)
    rows = _load(paths, mapping)
    targets, _ = deduplicate(rows)
    frame = score_targets(targets, thesis)
    console.print(f"{len(rows)} records · {len(rows)-len(targets)} merged · {len(frame)} eligible")
    return thesis, frame


def _money(value: float | None) -> str:
    return "—" if pd.isna(value) else f"A${value/1e6:.2f}m"


@app.command()
def screen(criteria: Path = PERTH, inputs: InputPaths = None,
           top: Annotated[int, typer.Option(min=1)] = 25,
           out: Path = Path("exports/shortlist.xlsx"), mapping: MappingPath = None) -> None:
    """Rank targets and export matching CSV and XLSX shortlists."""
    with _errors():
        thesis, frame = _rank(inputs, mapping, criteria)
        frame = frame.head(top)
        write_shortlist(frame, thesis, out)
        table = Table(title=Text(thesis.name), header_style="bold cyan")
        for label in ("#", "ID", "Business", "State", "EBITDA", "Score", "Tier"):
            table.add_column(label, no_wrap=label != "Business")
        for row in frame.itertuples():
            table.add_row(str(row.rank), Text(row.id), Text(row.business_name), row.state or "—",
                          _money(row.ebitda_aud), f"{row.score:.2f}", row.tier)
        console.print(table)
        typer.echo(f"Wrote {out.with_suffix('.csv')} and {out.with_suffix('.xlsx')}")


@app.command()
def explain(target_id: str, criteria: Path = PERTH, inputs: InputPaths = None,
            mapping: MappingPath = None) -> None:
    """Explain a ranked ID using the same inputs and criteria as screen."""
    with _errors():
        thesis, frame = _rank(inputs, mapping, criteria)
        match = frame[frame.id == target_id]
        if match.empty:
            raise ValueError(f"{target_id} was not found among eligible, deduplicated targets")
        row = match.iloc[0]
        table = Table("Criterion", "Weight", "Fit", "Points", "Reason",
                      title=Text(f"{row.business_name} · {row.score:.2f}/100"))
        for part in breakdown(row, thesis).itertuples():
            table.add_row(part.criterion, f"{part.weight:.1%}", f"{part.fit:.0%}",
                          f"{part.points:.2f}", Text(part.reason))
        console.print(table)


@app.command()
def dedupe(inputs: InputPaths = None, out: Path = Path("exports/unique.csv"),
           mapping: MappingPath = None) -> None:
    """Consolidate directory records and write a companion merge report."""
    with _errors():
        targets, report = deduplicate(_load(inputs, mapping))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(csv_bytes(pd.DataFrame(map(asdict, targets))))
        audit = out.with_name(f"{out.stem}_merges.csv")
        audit.write_bytes(csv_bytes(pd.DataFrame(map(asdict, report), columns=list(Merge.__annotations__))))
        typer.echo(f"{len(targets)} targets, {len(report)} merged clusters. Report in {audit}")


@app.command()
def scrape(site: str, region: str = "wa", max_pages: Annotated[int, typer.Option(min=1)] = 2,
           out: Path = Path("data/raw/bsale_wa.csv"), cache: Path | None = None) -> None:
    """Collect public Bsale search results subject to robots and rate limits."""
    with _errors():
        if site != "bsale":
            raise ValueError("Supported site is bsale")
        targets = scrape_bsale(region, PoliteScraper(max_pages=max_pages, cache=cache))
        if not targets:
            raise ValueError("No listings parsed. Check the page structure.")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(csv_bytes(pd.DataFrame(map(asdict, targets))))
        typer.echo(f"Saved {len(targets)} listings in {out}")


if __name__ == "__main__":
    app()
