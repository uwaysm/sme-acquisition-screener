"""Two-pass entity resolution with an auditable merge report."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from itertools import chain

from rapidfuzz.fuzz import token_set_ratio
from rapidfuzz.utils import default_process

from .models import Target
from .normalise import clean_name


@dataclass(frozen=True)
class Merge:
    """Audit entry for one group consolidated into a single target."""

    kept_id: str
    member_ids: str
    sources: str
    method: str


def _combine(rows: list[Target]) -> Target:
    """Prefer the richest record, filling gaps and retaining all provenance."""
    records = [asdict(row) for row in rows]
    records.sort(key=lambda record: (
        -sum(value is not None for value in record.values()), record["id"], record["source"]
    ))
    data = {key: value for record in reversed(records)
            for key, value in record.items() if value is not None}
    for field in ("source", "source_url", "succession_signals"):
        values = {item for record in records
                  for item in (record[field] or "").split(" | ") if item}
        if len(values) > 1:
            values.discard("none")
        if values:
            data[field] = " | ".join(sorted(values))
    if "ebitda_margin" not in data and data.get("revenue_aud") and "ebitda_aud" in data:
        data["ebitda_margin"] = data["ebitda_aud"] / data["revenue_aud"]
    return Target(**data)


def _locations(row: Target) -> list[str]:
    return [value.casefold() for value in (row.postcode, row.suburb) if value]


def _best_match(row: Target, candidates: list[int], groups: list[list[Target]],
                threshold: float) -> int:
    """Return the closest compatible group index, or the index for a new group."""
    best, cutoff = len(groups), threshold
    for index in candidates:
        for other in groups[index]:
            if row.abn and other.abn and row.abn != other.abn:
                continue
            if row.state and other.state and row.state != other.state:
                continue
            if not set(_locations(row)).intersection(_locations(other)):
                continue
            similarity = token_set_ratio(clean_name(row.business_name),
                                         clean_name(other.business_name),
                                         processor=default_process)
            if similarity >= cutoff:
                best, cutoff = index, similarity
    return best


def deduplicate(rows: list[Target], threshold: float = 93) -> tuple[list[Target], list[Merge]]:
    """Match ABNs first, then names within locality blocks. Never join conflicting ABNs."""
    exact: dict[str, list[Target]] = defaultdict(list)
    unknown = []
    for row in sorted(rows, key=lambda row: (row.id, row.source)):
        if row.abn:
            exact[row.abn].append(row)
        else:
            unknown.append([row])

    groups: list[list[Target]] = []
    blocks: dict[str, set[int]] = defaultdict(set)
    fuzzy = set()
    for cluster in chain(exact.values(), unknown):
        row = cluster[0]
        candidates = sorted(set().union(*(blocks[key] for key in _locations(row))))
        best = _best_match(row, candidates, groups, threshold)
        if best == len(groups):
            groups.append(cluster)
        else:
            groups[best].extend(cluster)
            fuzzy.add(best)
        for member in cluster:
            for key in _locations(member):
                blocks[key].add(best)

    return _consolidate(groups, fuzzy)


def _consolidate(groups: list[list[Target]], fuzzy: set[int]) -> tuple[list[Target], list[Merge]]:
    unique, report = [], []
    for index, members in enumerate(groups):
        merged = _combine(members) if len(members) > 1 else members[0]
        unique.append(merged)
        if len(members) > 1:
            methods = []
            if sum(bool(member.abn) for member in members) > 1:
                methods.append("ABN")
            if index in fuzzy:
                methods.append("name + locality")
            report.append(Merge(merged.id, " | ".join(member.id for member in members),
                                merged.source, ", ".join(methods)))
    if len({target.id for target in unique}) != len(unique):
        raise ValueError("Duplicate IDs across distinct businesses. Supply unique IDs or omit id.")
    return unique, report
