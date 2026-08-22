"""
Common interface every platform adapter must implement.

Keeping this interface identical across platforms is what makes the
benchmark fair: `run_benchmark.py` and `workloads.py` never know which
concrete database they're talking to. Each adapter is responsible for
translating the *same logical operation* into that platform's native
query language (Cypher / AQL / GSQL) and is required to log the exact
query text it used via `self.last_query` so it can be inspected/audited.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Iterable, Sequence


@dataclass
class LoadResult:
    nodes_loaded: int
    rels_loaded: int
    wall_clock_seconds: float
    load_method: str  # e.g. "driver-batched UNWIND", "arangoimport bulk", "GSQL LOAD job"


@dataclass
class QueryTiming:
    """One timed execution of a query."""
    op: str                      # e.g. "traversal_1hop", "point_lookup"
    elapsed_ms: float
    rows_returned: int = 0
    error: str | None = None


@dataclass
class FootprintResult:
    stored_size_bytes: int | None = None
    memory_bytes: int | None = None
    notes: str = ""


class GraphDBAdapter(ABC):
    """Every platform adapter (Bolt / Arango / TigerGraph) implements this."""

    label: str
    advertised_specs: str
    last_query: str = ""

    @abstractmethod
    def connect(self) -> None:
        ...

    @abstractmethod
    def close(self) -> None:
        ...

    @abstractmethod
    def wipe(self) -> None:
        """Clear all data before a fresh load — ensures no residual state
        skews ingest throughput or query timings between repeated runs."""
        ...

    @abstractmethod
    def create_indexes(self) -> None:
        """Create the same logical index (on User.region) that every
        other platform also creates, and record which property/label
        it applies to for the README's 'index used' column."""
        ...

    @abstractmethod
    def bulk_load(self, nodes_csv: str, edges_csv: str) -> LoadResult:
        ...

    @abstractmethod
    def traversal(self, start_node_id: int, hops: int) -> QueryTiming:
        ...

    @abstractmethod
    def point_lookup(self, node_id: int) -> QueryTiming:
        ...

    @abstractmethod
    def filtered_lookup(self, region: str) -> QueryTiming:
        ...

    @abstractmethod
    def aggregation(self) -> QueryTiming:
        """COUNT(*) grouped by region (or logical equivalent)."""
        ...

    @abstractmethod
    def mixed_read(self, node_id: int) -> QueryTiming:
        ...

    @abstractmethod
    def mixed_write(self, node_id: int, target_id: int) -> QueryTiming:
        """A single small write, e.g. creating one FRIEND edge, used only
        in the mixed read/write workload — never counted toward ingest
        throughput numbers."""
        ...

    @abstractmethod
    def footprint(self) -> FootprintResult:
        ...
