"""
TigerGraph Cloud adapter (GSQL schema + REST via pyTigerGraph, Savanna-compatible).
"""

import time
import pyTigerGraph as tg

from .base import GraphDBAdapter, LoadResult, QueryTiming, FootprintResult

TG_SECRET = "7tgcvaif2mteqvhelcvsil55l26fqt9i"

SCHEMA_GSQL = """
CREATE VERTEX User (PRIMARY_ID ext_id INT, region STRING)
  WITH primary_id_as_attribute="true"
CREATE DIRECTED EDGE FRIEND (FROM User, TO User)
CREATE GRAPH benchmark (User, FRIEND)
"""

INSTALLED_QUERIES = {
    "traversal": """USE GRAPH benchmark
CREATE QUERY traversal(INT startId, INT hops) FOR GRAPH benchmark {
  INT h = hops;
  Start = {User.*};
  Start = SELECT s FROM Start:s WHERE s.ext_id == startId;
  Frontier = Start;
  WHILE h > 0 DO
    Frontier = SELECT t FROM Frontier:s -(FRIEND:e)-> User:t;
    h = h - 1;
  END;
  PRINT Frontier;
}
INSTALL QUERY traversal""",
    "point_lookup": """USE GRAPH benchmark
CREATE QUERY point_lookup(INT nodeId) FOR GRAPH benchmark {
  Start = {User.*};
  Result = SELECT s FROM Start:s WHERE s.ext_id == nodeId;
  PRINT Result;
}
INSTALL QUERY point_lookup""",
    "filtered_lookup": """USE GRAPH benchmark
CREATE QUERY filtered_lookup(STRING regionVal) FOR GRAPH benchmark {
  Start = {User.*};
  Result = SELECT s FROM Start:s WHERE s.region == regionVal LIMIT 100;
  PRINT Result;
}
INSTALL QUERY filtered_lookup""",
    "aggregation": """USE GRAPH benchmark
CREATE QUERY aggregation() FOR GRAPH benchmark {
  GroupByAccum<STRING region, SumAccum<INT> cnt> @@byRegion;
  Start = {User.*};
  Start = SELECT s FROM Start:s ACCUM @@byRegion += (s.region -> 1);
  PRINT @@byRegion;
}
INSTALL QUERY aggregation""",
}


class TigerGraphAdapter(GraphDBAdapter):
    def __init__(self, label: str, host: str, user: str, password: str, graph_name: str, advertised_specs: str):
        self.label = label
        self.advertised_specs = advertised_specs
        self._host = host
        self._user = user
        self._password = password
        self._graph_name = graph_name
        self._conn = None

    def connect(self) -> None:
        self._conn = tg.TigerGraphConnection(
            host=self._host, username=self._user, password=self._password,
            graphname=self._graph_name, tgCloud=True, gsqlSecret=TG_SECRET
        )
        self._conn.getToken(TG_SECRET)

    def close(self) -> None:
        pass

    def wipe(self) -> None:
        try:
            print(self._conn.gsql("DROP ALL"))
        except Exception as e:
            print(f"  (wipe warning, continuing: {e})")

    def create_indexes(self) -> None:
        self.last_query = "N/A - TigerGraph has no secondary index primitive; region filtered via ACCUM scan"

    def bulk_load(self, nodes_csv: str, edges_csv: str) -> LoadResult:
        import csv as csvmod
        for stmt in [SCHEMA_GSQL] + list(INSTALLED_QUERIES.values()):
            try:
                print(self._conn.gsql(stmt))
            except Exception as e:
                print(f"  (schema step warning, continuing: {e})")

        start = time.perf_counter()
        node_count = 0
        rel_count = 0
        batch_size = 1000

        with open(nodes_csv, newline="", encoding="utf-8") as f:
            batch = []
            for row in csvmod.DictReader(f):
                batch.append((int(row["id"]), {"region": row["region"]}))
                if len(batch) >= batch_size:
                    self._conn.upsertVertices("User", batch)
                    node_count += len(batch)
                    batch = []
            if batch:
                self._conn.upsertVertices("User", batch)
                node_count += len(batch)

        with open(edges_csv, newline="", encoding="utf-8") as f:
            batch = []
            for row in csvmod.DictReader(f):
                batch.append((int(row["src"]), int(row["dst"]), {}))
                if len(batch) >= batch_size:
                    self._conn.upsertEdges("User", "FRIEND", "User", batch)
                    rel_count += len(batch)
                    batch = []
            if batch:
                self._conn.upsertEdges("User", "FRIEND", "User", batch)
                rel_count += len(batch)

        elapsed = time.perf_counter() - start
        return LoadResult(
            nodes_loaded=node_count,
            rels_loaded=rel_count,
            wall_clock_seconds=elapsed,
            load_method="pyTigerGraph batch upsertVertices/upsertEdges (batch size 1000)",
        )

    def _timed(self, op: str, query_name: str, params: dict) -> QueryTiming:
        self.last_query = INSTALLED_QUERIES.get(query_name, query_name)
        start = time.perf_counter()
        try:
            result = self._conn.runInstalledQuery(query_name, params=params)
            elapsed_ms = (time.perf_counter() - start) * 1000
            rows = len(result[0].get("Result", result)) if result else 0
            return QueryTiming(op=op, elapsed_ms=elapsed_ms, rows_returned=rows)
        except Exception as e:
            elapsed_ms = (time.perf_counter() - start) * 1000
            return QueryTiming(op=op, elapsed_ms=elapsed_ms, error=str(e))

    def traversal(self, start_node_id: int, hops: int) -> QueryTiming:
        return self._timed(f"traversal_{hops}hop", "traversal", {"startId": start_node_id, "hops": hops})

    def point_lookup(self, node_id: int) -> QueryTiming:
        return self._timed("point_lookup", "point_lookup", {"nodeId": node_id})

    def filtered_lookup(self, region: str) -> QueryTiming:
        return self._timed("filtered_lookup", "filtered_lookup", {"regionVal": region})

    def aggregation(self) -> QueryTiming:
        return self._timed("aggregation", "aggregation", {})

    def mixed_read(self, node_id: int) -> QueryTiming:
        return self._timed("mixed_read", "traversal", {"startId": node_id, "hops": 1})

    def mixed_write(self, node_id: int, target_id: int) -> QueryTiming:
        start = time.perf_counter()
        try:
            self._conn.upsertEdge("User", node_id, "FRIEND", "User", target_id)
            elapsed_ms = (time.perf_counter() - start) * 1000
            return QueryTiming(op="mixed_write", elapsed_ms=elapsed_ms, rows_returned=1)
        except Exception as e:
            elapsed_ms = (time.perf_counter() - start) * 1000
            return QueryTiming(op="mixed_write", elapsed_ms=elapsed_ms, error=str(e))

    def footprint(self) -> FootprintResult:
        try:
            stats = self._conn.getSystemMetrics()
            return FootprintResult(notes=f"From getSystemMetrics(): {stats}")
        except Exception:
            return FootprintResult(notes="Not observable via REST on TG Cloud free tier")
