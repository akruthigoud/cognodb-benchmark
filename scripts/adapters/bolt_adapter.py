"""
Shared adapter for every Bolt/openCypher-speaking platform:
CognoDB Cloud, Neo4j AuraDB, and Memgraph.

Using ONE adapter class for all three is itself part of the fairness
argument: the exact same Cypher text, the exact same driver
(`neo4j` official Python driver), and the exact same batching strategy
are used regardless of which of the three platforms is on the other end.
Any performance difference between them is therefore attributable to the
platform, not to different client-side code.
"""

import time
from neo4j import GraphDatabase

from .base import GraphDBAdapter, LoadResult, QueryTiming, FootprintResult


class BoltAdapter(GraphDBAdapter):
    def __init__(self, label: str, uri: str, user: str, password: str, advertised_specs: str):
        self.label = label
        self.advertised_specs = advertised_specs
        self._uri = uri
        self._user = user
        self._password = password
        self._driver = None

    def connect(self) -> None:
        self._driver = GraphDatabase.driver(self._uri, auth=(self._user, self._password))
        self._driver.verify_connectivity()

    def close(self) -> None:
        if self._driver:
            self._driver.close()

    def wipe(self) -> None:
        with self._driver.session() as s:
            # batched delete so we don't blow past small free-tier memory limits
            while True:
                result = s.run(
                    "MATCH (n) WITH n LIMIT 10000 DETACH DELETE n RETURN count(n) AS c"
                )
                if result.single()["c"] == 0:
                    break

    def create_indexes(self) -> None:
        self.last_query = "CREATE INDEX user_region_idx IF NOT EXISTS FOR (u:User) ON (u.region)"
        with self._driver.session() as s:
            s.run(self.last_query)
            s.run("CREATE INDEX user_id_idx IF NOT EXISTS FOR (u:User) ON (u.id)")

    def bulk_load(self, nodes_csv: str, edges_csv: str) -> LoadResult:
        import csv as csvmod

        start = time.perf_counter()
        node_count = 0
        rel_count = 0
        batch_size = 2000

        with self._driver.session() as s:
            with open(nodes_csv, newline="", encoding="utf-8") as f:
                reader = csvmod.DictReader(f)
                batch = []
                for row in reader:
                    batch.append(
                        {
                            "id": int(row["id"]),
                            "age": int(row["age"]),
                            "public": row["public"] == "1",
                            "region": row["region"],
                        }
                    )
                    if len(batch) >= batch_size:
                        s.run(
                            "UNWIND $rows AS row "
                            "CREATE (:User {id: row.id, age: row.age, public: row.public, region: row.region})",
                            rows=batch,
                        )
                        node_count += len(batch)
                        batch = []
                if batch:
                    s.run(
                        "UNWIND $rows AS row "
                        "CREATE (:User {id: row.id, age: row.age, public: row.public, region: row.region})",
                        rows=batch,
                    )
                    node_count += len(batch)

            with open(edges_csv, newline="", encoding="utf-8") as f:
                reader = csvmod.DictReader(f)
                batch = []
                for row in reader:
                    batch.append({"src": int(row["src"]), "dst": int(row["dst"])})
                    if len(batch) >= batch_size:
                        s.run(
                            "UNWIND $rows AS row "
                            "MATCH (a:User {id: row.src}), (b:User {id: row.dst}) "
                            "CREATE (a)-[:FRIEND]->(b)",
                            rows=batch,
                        )
                        rel_count += len(batch)
                        batch = []
                if batch:
                    s.run(
                        "UNWIND $rows AS row "
                        "MATCH (a:User {id: row.src}), (b:User {id: row.dst}) "
                        "CREATE (a)-[:FRIEND]->(b)",
                        rows=batch,
                    )
                    rel_count += len(batch)

        elapsed = time.perf_counter() - start
        return LoadResult(
            nodes_loaded=node_count,
            rels_loaded=rel_count,
            wall_clock_seconds=elapsed,
            load_method="driver-batched UNWIND (batch size 2000)",
        )

    def _timed(self, op: str, query: str, params: dict) -> QueryTiming:
        self.last_query = query
        start = time.perf_counter()
        try:
            with self._driver.session() as s:
                result = s.run(query, **params)
                rows = list(result)
            elapsed_ms = (time.perf_counter() - start) * 1000
            return QueryTiming(op=op, elapsed_ms=elapsed_ms, rows_returned=len(rows))
        except Exception as e:  # noqa: BLE001 - benchmark must record, not crash
            elapsed_ms = (time.perf_counter() - start) * 1000
            return QueryTiming(op=op, elapsed_ms=elapsed_ms, error=str(e))

    def traversal(self, start_node_id: int, hops: int) -> QueryTiming:
        query = f"MATCH (a:User {{id: $id}})-[:FRIEND*{hops}]->(b:User) RETURN DISTINCT b.id"
        return self._timed(f"traversal_{hops}hop", query, {"id": start_node_id})

    def point_lookup(self, node_id: int) -> QueryTiming:
        query = "MATCH (u:User {id: $id}) RETURN u"
        return self._timed("point_lookup", query, {"id": node_id})

    def filtered_lookup(self, region: str) -> QueryTiming:
        query = "MATCH (u:User {region: $region}) RETURN u LIMIT 100"
        return self._timed("filtered_lookup", query, {"region": region})

    def aggregation(self) -> QueryTiming:
        query = "MATCH (u:User) RETURN u.region AS region, count(*) AS c ORDER BY c DESC"
        return self._timed("aggregation", query, {})

    def mixed_read(self, node_id: int) -> QueryTiming:
        query = "MATCH (u:User {id: $id})-[:FRIEND]->(f:User) RETURN f.id LIMIT 10"
        return self._timed("mixed_read", query, {"id": node_id})

    def mixed_write(self, node_id: int, target_id: int) -> QueryTiming:
        query = (
            "MATCH (a:User {id: $src}), (b:User {id: $dst}) "
            "MERGE (a)-[:FRIEND]->(b)"
        )
        return self._timed("mixed_write", query, {"src": node_id, "dst": target_id})

    def footprint(self) -> FootprintResult:
        # Bolt platforms generally don't expose disk/memory over the driver;
        # try dbms.queryJmx (Neo4j-family) and fall back gracefully.
        try:
            with self._driver.session() as s:
                result = s.run(
                    "CALL dbms.queryJmx('org.neo4j:*') YIELD attributes RETURN attributes LIMIT 1"
                )
                _ = list(result)
                return FootprintResult(notes="Partial JMX data available — see raw JSON output")
        except Exception:
            return FootprintResult(
                notes="Not observable via Bolt driver on this platform's free tier; "
                "use platform console/API if it exposes storage metrics."
            )
