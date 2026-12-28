"""Qdrant vector retrieval over section-sized policy chunks."""
import hashlib
import math
import os
import re
import threading
import time
import logging
from collections import Counter
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models
from clerix.config import ROOT
from clerix.policy_reasoning import REMOTE_WORK
from clerix.domain import policy_topics

DIM = 512
COLLECTION = "policies"
EMBEDDING_VERSION = "signed-feature-hash-v1-512"
MANAGED = models.Filter(must=[models.FieldCondition(key="managed_by", match=models.MatchValue(value="clerix"))])
logger = logging.getLogger(__name__)
STOP = set("a an the is are was were be been how what when where why who do does did can could would should i me my we our you your of to for in on at by with and or it this that as from have has get about many much please tell company employee employees days".split())
SYNONYMS = {"vacation":"leave","pto":"leave","holiday":"leave","holidays":"leave","passwords":"password","resetting":"reset","working":"work","remotely":"remote","times":"days","weeks":"week","wfh":"remote","reimbursement":"reimburse","reimbursed":"reimburse","expenses":"expense","claims":"claim","receipts":"receipt","laptops":"laptop","devices":"device","stolen":"lost","phishing":"phishing","authentication":"mfa","payslips":"payslip","locked":"lock","installation":"install","replacement":"replace","replace":"replace","faulty":"repair"}

def tokens(text):
    # Canonical multi-word concepts improve the actual vector query for language
    # such as "work from home", "working remotely", and "telecommute".
    text = REMOTE_WORK.sub("remote work", text)
    text = re.sub(r"\b(?:paid time off|time off)\b", "leave", text, flags=re.I)
    text = re.sub(r"\b(?:doctor['’]s note|doctor['’]s certificate|medical note)\b", "medical certificate", text, flags=re.I)
    text = re.sub(r"\b(?:carry over|roll over|rollover)\b", "carry forward", text, flags=re.I)
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [SYNONYMS.get(w,w) for w in words if w not in STOP]

def vector(text):
    words = tokens(text)
    features = Counter(words + [a+"_"+b for a,b in zip(words, words[1:])])
    v = [0.0]*DIM
    for term, count in features.items():
        h = int.from_bytes(hashlib.blake2b(term.encode(), digest_size=8).digest(),"little")
        v[h % DIM] += (1 if h >> 63 else -1) * (1 + math.log(count))
    norm = math.sqrt(sum(x*x for x in v)) or 1
    return [x/norm for x in v]

def connect_qdrant(url):
    """Wait for the Compose service; never silently fall back to RAM in Docker."""
    client = QdrantClient(url=url, timeout=4, check_compatibility=False)
    deadline = time.monotonic() + 45
    while True:
        try:
            client.get_collections()
            return client
        except Exception as exc:
            if time.monotonic() >= deadline:
                client.close()
                raise RuntimeError("Configured Qdrant service is unavailable. Check Docker Compose.") from exc
            time.sleep(1)


class PolicyIndex:
    def __init__(self, url=None, *, client=None, policy_dir=None, collection=COLLECTION):
        url = os.getenv("CLERIX_QDRANT_URL", "").strip() if url is None else url
        self.client = client if client is not None else (connect_qdrant(url) if url else QdrantClient(":memory:"))
        self.backend = "remote" if url else ("local" if client is not None else "memory")
        self.collection = collection
        self.policy_dir = ROOT / "policies" if policy_dir is None else policy_dir
        self.lock = threading.Lock()
        self.sync()

    def sync(self):
        """Upsert only new/modified sections, keep unchanged points, remove stale managed points."""
        desired = {}
        for path in sorted(self.policy_dir.glob("*.md")):
            for section in path.read_text(encoding="utf-8").split("\n## ")[1:]:
                title, _, body = section.partition("\n")
                body = body.strip()
                title = title.strip()
                if not title or not body:
                    continue
                point_id = str(uuid5(NAMESPACE_URL, f"clerix-policy:{path.name}:{title}"))
                if point_id in desired:
                    raise ValueError(f"Duplicate policy section: {path.name} / {title}")
                desired[point_id] = {"source":path.name,"section":title,"text":body,
                                     "managed_by":"clerix","embedding_version":EMBEDDING_VERSION}
        if not desired:
            raise ValueError("No policy sections found; refusing to replace the policy index with an empty index.")
        with self.lock:
            if not self.client.collection_exists(self.collection):
                try:
                    self.client.create_collection(self.collection, vectors_config=models.VectorParams(size=DIM,distance=models.Distance.COSINE))
                except Exception:
                    # A second startup process may have created it concurrently.
                    if not self.client.collection_exists(self.collection):
                        raise
            config = self.client.get_collection(self.collection).config.params.vectors
            if not isinstance(config, models.VectorParams) or config.size != DIM or config.distance != models.Distance.COSINE:
                raise ValueError("Qdrant policy collection has incompatible vector configuration.")
            existing = {}
            offset = None
            while True:
                records, offset = self.client.scroll(self.collection, scroll_filter=MANAGED,
                    with_payload=True, with_vectors=False, limit=100, offset=offset)
                existing.update({str(record.id): record.payload for record in records})
                if offset is None:
                    break
            points = [models.PointStruct(id=point_id,
                        vector=vector((payload["section"]+" ")*4+payload["text"]), payload=payload)
                      for point_id,payload in desired.items() if existing.get(point_id) != payload]
            if points:
                self.client.upsert(self.collection, points=points, wait=True)
            stale = list(existing.keys() - desired.keys())
            if stale:
                self.client.delete(self.collection, points_selector=models.PointIdsList(points=stale), wait=True)
        logger.info("Qdrant policy index ready (%s): %d sections, %d updated, %d removed", self.backend,len(desired),len(points),len(stale))
        return {"indexed":len(desired),"updated":len(points),"removed":len(stale)}

    def status(self):
        with self.lock:
            count = self.client.count(self.collection, count_filter=MANAGED, exact=True).count
        return {"backend":self.backend,"collection":self.collection,"indexed_sections":count,"dimensions":DIM,"distance":"cosine"}

    def search(self, question):
        # Topic aliases expand the actual vector query, while the policy content
        # and evidence still come only from the indexed handbook.
        topics = policy_topics(question)
        weights = dict(topics)
        # Query the original and strongest canonical topics independently so
        # "I received a suspicious email" retrieves the actual security section,
        # even if the wording has little literal overlap with its body.
        queries = [question] + [(title+" ")*3+question for title,weight in topics[:3] if weight>=2]
        merged = {}
        for query in queries:
            terms = set(tokens(query))
            with self.lock:
                hits = self.client.query_points(self.collection,query=vector(query),query_filter=MANAGED,limit=6).points
            for hit in hits:
                payload = hit.payload
                overlap = terms.intersection(tokens(payload["section"]+" "+payload["text"]))
                if hit.score < .16 or not overlap:
                    continue
                score = hit.score + min(.36,weights.get(payload["section"],0)*.065)
                key = (payload["source"],payload["section"])
                if key not in merged or score > merged[key]["score"]:
                    merged[key] = {**payload,"score":round(score,3)}
        return sorted(merged.values(),key=lambda hit:hit["score"],reverse=True)[:5]

INDEX = PolicyIndex()
