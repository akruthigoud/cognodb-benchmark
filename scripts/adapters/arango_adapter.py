"""
ArangoDB Oasis adapter (AQL). Same logical schema as the Bolt platforms:
a `users` document collection and a `friend` edge collection, with a
persistent index on `users.region`.
"""

import time
from arango import ArangoClient

from .base import GraphDBAdapter, LoadResult, QueryTiming, FootprintResult


class ArangoAdapter(GraphDBAdapter):
    def __init__(self, label: str, uri: str, user: str, password: str, db_name: str, advertised_specs: str):
        self.label = label
        self.advertised_specs = advertised_specs
        self._uri = uri
        self._user = user
        self._password = password
        self._db_name = db_name
        self._client = None
        self._db = None

    def connect(self) -> None:
        self._client = ArangoClient(hosts=self._uri)
        sys_db = self._client.db("_system", username=self._user, password=self._password)
        if not sys_db.has_database(self._db_name):
            sys_db.create_database(self._db_name)
        self._db = self._client.db(self._db_name, username=self._user, password=self._password)
        if not self._db.has_collection("users"):
            self._db.create_collection("users")
        if not self._db.has_collection("friend"):
            self._db.create_collection("friend", edge=True)

    def close(self) -> None:
        pass  # python-arango uses stateless HTTP, nothing to close

    def wipe(self) -> None:
        self._db.collection("friend").truncate()
        self._db.collection("users").truncate()

    def create_indexes(self) -> None:
        users = self._db.collection("users")
        users.add_persistent_index(fields=["region"])
        users.add_persistent_index(fields=["ext_id"], unique=True)

    def bulk_load(self, nodes_csv: str, edges_csv: str) -> LoadResult:
        import csv as csvmod

        start = time.perf_counter()
        users = self._db.collection("users")
        friend = self._db.collection("friend")

        def chunked(seq, size):
            for i in range(0, len(seq), size):
                yield seq[i:i + size]

        node_docs = []
        id_to_key = {}
        with open(nodes_csv, newline="", encoding="utf-8") as f:
            for row in csvmod.DictReader(f):
                doc = {
                    "ext_id": int(row["id"]),
                    "age": int(row["age"]),
                    "public": row["public"] == "1",
                    "region": row["region"],
                }
                node_docs.append(doc)
        for batch in chunked(node_docs, 2000):
            result = users.insert_many(batch)
            for doc, res in zip(batch, result):
                id_to_key[doc["ext_id"]] = f"users/{res['_key']}"

        edge_docs = []
        with open(edges_csv, newline="", encoding="utf-8") as f:
            for row in csvmod.DictReader(f):
                src, dst = int(row["src"]), int(row["dst"])
                if src in id_to_key and dst in id_to_key:
                    edge_docs.append({"_from": id_to_key[src], "_to": id_to_key[dst]})
        for batch in chunked(edge_docs, 2000):
            friend.insert_many(batch)

        elapsed = time.perf_counter() - start
        return LoadResult(
            nodes_loaded=len(node_docs),
            rels_loaded=len(edge_docs),
            wall_clock_seconds=elapsed,
            load_method="python-arango insert_many bulk batches (batch size 2000)",
        )

    def _timed(self, op: str, query: str, bind_vars: dict) -> QueryTiming:
        self.last_query = query
        start = time.perf_counter()
        try:
            cursor = self._db.aql.execute(query, bind_vars=bind_vars)
            rows = list(cursor)
            elapsed_ms = (time.perf_counter() - start) * 1000
            return QueryTiming(op=op, elapsed_ms=elapsed_ms, rows_returned=len(rows))
        except Exception as e:  # noqa: BLE001
            elapsed_ms = (time.perf_counter() - start) * 1000
            return QueryTiming(op=op, elapsed_ms=elapsed_ms, error=str(e))

    def traversal(self, start_node_id: int, hops: int) -> QueryTiming:
        query = f"""
        FOR v IN {hops}..{hops} OUTBOUND
          (FOR u IN users FILTER u.ext_id == @id LIMIT 1 RETURN u)[0]._id
          friend
          RETURN DISTINCT v.ext_id
        """
        return self._timed(f"traversal_{hops}hop", query, {"id": start_node_id})

    def point_lookup(self, node_id: int) -> QueryTiming:
        query = "FOR u IN users FILTER u.ext_id == @id RETURN u"
        return self._timed("point_lookup", query, {"id": node_id})

    def filtered_lookup(self, region: str) -> QueryTiming:
        query = "FOR u IN users FILTER u.region == @region LIMIT 100 RETURN u"
        return self._timed("filtered_lookup", query, {"region": region})

    def aggregation(self) -> QueryTiming:
        query = """
        FOR u IN users
          COLLECT region = u.region WITH COUNT INTO c
          SORT c DESC
          RETURN {region, c}
        """
        return self._timed("aggregation", query, {})

    def mixed_read(self, node_id: int) -> QueryTiming:
        query = f"""
        FOR v IN 1..1 OUTBOUND
          (FOR u IN users FILTER u.ext_id == @id LIMIT 1 RETURN u)[0]._id
          friend
          LIMIT 10
          RETURN v.ext_id
        """
        return self._timed("mixed_read", query, {"id": node_id})

    def mixed_write(self, node_id: int, target_id: int) -> QueryTiming:
        query = """
        LET a = (FOR u IN users FILTER u.ext_id == @src LIMIT 1 RETURN u._id)[0]
        LET b = (FOR u IN users FILTER u.ext_id == @dst LIMIT 1 RETURN u._id)[0]
        INSERT {_from: a, _to: b} INTO friend
        """
        return self._timed("mixed_write", query, {"src": node_id, "dst": target_id})

    def footprint(self) -> FootprintResult:
        try:
            stats = self._db.collection("users").statistics()
            size = stats.get("figures", {}).get("documentsSize")
            return FootprintResult(stored_size_bytes=size, notes="From collection().statistics()")
        except Exception:
            return FootprintResult(notes="Not observable on Oasis free trial via API")
