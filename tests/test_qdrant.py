"""Policy indexing, persistence, safe synchronization, and optional live server check."""
import os
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient, models
from clerix import retrieval
from clerix.retrieval import INDEX, PolicyIndex, DIM, vector


def test_policy_index_has_all_handbook_sections():
    expected = sum(p.read_text(encoding="utf-8").count("\n## ")
                   for p in INDEX.policy_dir.glob("*.md"))
    assert INDEX.status()["indexed_sections"] == expected
    assert INDEX.status()["dimensions"] == DIM
    assert INDEX.search("Can I work from home six times a week?")[0]["section"] == "Remote work and working hours"


def test_index_persists_and_syncs_only_changed_sections(tmp_path):
    policies = tmp_path / "policies"
    policies.mkdir()
    handbook = policies / "hr.md"
    handbook.write_text("# HR\n\n## Annual leave\nEmployees receive 24 days of paid annual leave.\n\n## Sick leave\nEmployees receive 10 paid sick leave days.",encoding="utf-8")
    storage = str(tmp_path / "vectors")
    client = QdrantClient(path=storage)
    try:
        index = PolicyIndex(url="", client=client, policy_dir=policies)
        assert index.status()["indexed_sections"] == 2
        original, _ = client.scroll("policies",with_vectors=True)
        assert len(original[0].vector) == DIM
        assert index.sync() == {"indexed":2,"updated":0,"removed":0}
        foreign = str(uuid4())
        client.upsert("policies", points=[models.PointStruct(id=foreign,vector=vector("annual leave"),payload={"section":"Unmanaged","source":"other.md","text":"Untrusted unrelated data"})])
    finally:
        client.close()
    # Reopen the same disk-backed database; do not erase/recreate its collection.
    client = QdrantClient(path=storage)
    try:
        assert client.count("policies",exact=True).count == 3
        index = PolicyIndex(url="", client=client, policy_dir=policies)
        assert index.sync() == {"indexed":2,"updated":0,"removed":0}
        handbook.write_text("# HR\n\n## Annual leave\nEmployees receive 30 days of paid annual leave.",encoding="utf-8")
        assert index.sync() == {"indexed":1,"updated":1,"removed":1}
        assert index.status()["indexed_sections"] == 1
        assert client.count("policies",exact=True).count == 2  # unmanaged record preserved
        hits = index.search("How many annual leave days do employees receive?")
        assert hits[0]["text"] == "Employees receive 30 days of paid annual leave."
        assert all(hit["source"] == "hr.md" for hit in hits)
        assert any(row.id == foreign for row in client.retrieve("policies",ids=[foreign]))
        # Empty source files cannot accidentally erase the indexed policies.
        handbook.write_text("# Empty handbook",encoding="utf-8")
        with pytest.raises(ValueError,match="No policy sections"):
            index.sync()
        assert index.status()["indexed_sections"] == 1
    finally:
        client.close()


def test_configured_qdrant_does_not_silently_fall_back(monkeypatch):
    class Unavailable:
        def get_collections(self):
            raise ConnectionError("unavailable")
        def close(self):
            pass
    monkeypatch.setattr(retrieval,"QdrantClient",lambda **kwargs: Unavailable())
    times = iter([0,46])
    monkeypatch.setattr(retrieval.time,"monotonic",lambda: next(times))
    with pytest.raises(RuntimeError,match="Configured Qdrant service is unavailable"):
        retrieval.connect_qdrant("http://example.invalid:6333")


@pytest.mark.skipif(not os.getenv("CLERIX_QDRANT_URL"), reason="Persistent server enabled by Docker Compose")
def test_live_qdrant_server_is_used():
    assert INDEX.backend == "remote"
    assert INDEX.client.get_collection("policies").config.params.vectors.size == DIM
    assert INDEX.status()["indexed_sections"] > 0
    assert INDEX.search("What is the VPN policy?")[0]["section"] == "VPN and remote access"
