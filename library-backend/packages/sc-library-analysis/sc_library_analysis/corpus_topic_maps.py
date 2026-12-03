"""Database-independent topic-map analysis shared by the Library corpus and knowledge maps.

Moved without change from `publication_knowledge_maps` (graph helpers, topic ids, cosine) and
`publication_corpus_maps` (knowledge terrain, multi-publication topic overlap with deterministic union-find topic
regions, linked visual query) under SC-DISCOVERY-01 D-D (SC-013). Inputs are plain dicts already loaded by the
caller; nothing here reads a database, settings or the network. Topic overlap is a measured co-occurrence, never a
claim that publications agree.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import math
from typing import Any

def _topic_id(label: str) -> str:
    normalized = " ".join(str(label or "").strip().lower().split())
    return "topic:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:20]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _add_node(nodes: dict[str, dict[str, Any]], node_id: str, kind: str, label: str, **extra: Any) -> None:
    if node_id in nodes:
        # Preserve the first canonical label but merge useful source metadata.
        nodes[node_id].update({k: v for k, v in extra.items() if v not in (None, "", [], {})})
        return
    nodes[node_id] = {"id": node_id, "kind": kind, "label": label, **{k: v for k, v in extra.items() if v is not None}}


def _edge_key(source: str, target: str, basis: str, directed: bool) -> tuple[str, str, str, bool]:
    if directed or source <= target:
        return source, target, basis, directed
    return target, source, basis, directed


def _add_edge(edges: dict[tuple[str, str, str, bool], dict[str, Any]], source: str, target: str, basis: str, *, directed: bool, weight: float = 1.0, **extra: Any) -> None:
    if source == target:
        return
    key = _edge_key(source, target, basis, directed)
    if key in edges:
        edges[key]["weight"] = round(float(edges[key].get("weight", 1.0)) + float(weight), 6)
        if extra.get("evidence_count"):
            edges[key]["evidence_count"] = int(edges[key].get("evidence_count", 1)) + int(extra["evidence_count"])
        return
    edges[key] = {
        "id": f"edge:{hashlib.sha256('|'.join(map(str, key)).encode('utf-8')).hexdigest()[:20]}",
        "source": key[0],
        "target": key[1],
        "relationship_basis": basis,
        "directed": directed,
        "weight": round(float(weight), 6),
        **extra,
    }


def _year(value: Any) -> int | None:
    text = str(value or "").strip()
    if len(text) >= 4 and text[:4].isdigit():
        year = int(text[:4])
        if 1000 <= year <= 3000:
            return year
    return None


def _knowledge_terrain_analysis(
    nodes: dict[str, dict[str, Any]],
    records: dict[str, dict[str, Any]],
    multi: dict[str, Any],
) -> dict[str, Any]:
    """Build a deterministic renderer-neutral 4D terrain contract.

    X/Y are topological coordinates derived from measured topic regions and
    deterministic within-region placement. Z is a selectable normalized
    analytical metric. T is publication year. No terrain feature is an
    inferred factual or causal claim.
    """
    import hashlib
    import math

    regions = list(multi.get("topic_regions") or [])
    trajectories = {str(x.get("topic_id")): x for x in (multi.get("temporal_dynamics", {}).get("topic_trajectories") or [])}
    years = [int(y) for y in (multi.get("temporal_dynamics", {}).get("years") or [])]

    def norm_map(values: dict[str, float]) -> dict[str, float]:
        if not values:
            return {}
        lo, hi = min(values.values()), max(values.values())
        if hi <= lo:
            return {k: (1.0 if hi > 0 else 0.0) for k in values}
        return {k: round((v-lo)/(hi-lo), 6) for k,v in values.items()}

    topic_nodes = {str(nid): node for nid,node in nodes.items() if node.get("kind") == "topic"}
    weighted = {tid: float((n.get("metrics") or {}).get("weighted_degree") or 0.0) for tid,n in topic_nodes.items()}
    pubdens = {tid: float((n.get("metrics") or {}).get("publication_count") or 0.0) for tid,n in topic_nodes.items()}
    weighted_n, pubdens_n = norm_map(weighted), norm_map(pubdens)

    region_centers: dict[str, tuple[float,float]] = {}
    region_anchors = []
    count=max(1,len(regions))
    golden=math.pi*(3-math.sqrt(5))
    for i,r in enumerate(regions):
        radius=0.18+0.68*math.sqrt((i+0.5)/count)
        angle=i*golden
        x=round(math.cos(angle)*radius,6); y=round(math.sin(angle)*radius,6)
        rid=str(r.get("id")); region_centers[rid]=(x,y)
        region_anchors.append({
            "region_id":rid, "label":r.get("representative_label") or rid,
            "x":x, "y":y, "topic_count":int(r.get("topic_count") or 0),
            "publication_count":int(r.get("publication_count") or 0),
        })

    topic_anchors=[]
    for tid,n in topic_nodes.items():
        rid=str(n.get("region_id") or "")
        cx,cy=region_centers.get(rid,(0.0,0.0))
        h=int(hashlib.sha256(tid.encode('utf-8')).hexdigest()[:16],16)
        angle=(h%100000)/100000*2*math.pi
        local_r=0.025+((h>>17)%1000)/1000*0.105
        x=max(-1,min(1,cx+math.cos(angle)*local_r)); y=max(-1,min(1,cy+math.sin(angle)*local_r))
        tr=trajectories.get(tid,{})
        topic_anchors.append({
            "topic_id":tid, "label":n.get("label") or tid, "region_id":rid or None,
            "x":round(x,6), "y":round(y,6),
            "relationship_density":weighted_n.get(tid,0.0),
            "publication_density":pubdens_n.get(tid,0.0),
            "weighted_degree":round(weighted.get(tid,0.0),6),
            "publication_count":int(pubdens.get(tid,0.0)),
            "first_year":tr.get("first_year"), "last_year":tr.get("last_year"),
            "trajectory_slope":tr.get("trajectory_slope"),
        })
    topic_anchors.sort(key=lambda x:(x["publication_density"],x["relationship_density"]),reverse=True)
    topic_anchors=topic_anchors[:250]

    # Publication anchors are placed at the centroid of their attached topics.
    pub_topic_edges={}
    # Recover topic memberships from analysis relationships where possible.
    for rel in multi.get("publication_relationships") or []:
        for pid in (str(rel.get("source")),str(rel.get("target"))):
            pub_topic_edges.setdefault(pid,set()).update(str(t) for t in (rel.get("shared_topics") or []))
    by_topic={x["topic_id"]:x for x in topic_anchors}
    publication_anchors=[]
    for pid,rec in records.items():
        tids=[t for t in pub_topic_edges.get(pid,set()) if t in by_topic]
        if tids:
            x=sum(by_topic[t]["x"] for t in tids)/len(tids); y=sum(by_topic[t]["y"] for t in tids)/len(tids)
        else:
            h=int(hashlib.sha256(pid.encode()).hexdigest()[:16],16); a=(h%100000)/100000*2*math.pi; rr=.72+((h>>11)%1000)/1000*.18; x=math.cos(a)*rr; y=math.sin(a)*rr
        publication_anchors.append({
            "record_id":pid,"title":rec.get("title") or pid,"x":round(x,6),"y":round(y,6),
            "year":_year(rec.get("published_at")),"canonical_url":rec.get("canonical_url"),
        })

    # Compact temporal keyframes. Heights are publication frequencies for topic/year,
    # normalized within the full corpus so playback is comparable across years.
    max_count=max([int(p.get("publication_count") or 0) for p in topic_anchors] or [1])
    keyframes=[]
    for y in years:
        heights={}
        for t in topic_anchors:
            tr=trajectories.get(t["topic_id"],{})
            series={int(x.get("year")):int(x.get("publication_count") or 0) for x in (tr.get("series") or [])}
            c=series.get(y,0)
            if c:
                heights[t["topic_id"]]=round(c/max_count,6)
        keyframes.append({"year":y,"topic_heights":heights})

    return {
        "schema":"sc-library-4d-knowledge-terrain/1.0",
        "coordinate_system":{
            "x":"deterministic topological region separation",
            "y":"deterministic within-region semantic/topic placement",
            "z":"selectable normalized analytical elevation",
            "t":"publication year",
            "unit_domain":"normalized analytical coordinates",
        },
        "topic_anchors":topic_anchors,
        "region_anchors":region_anchors,
        "publication_anchors":publication_anchors[:500],
        "temporal_keyframes":keyframes,
        "elevation_metrics":[
            {"key":"relationship_density","label":"Relationship density","basis":"normalized weighted graph degree"},
            {"key":"publication_density","label":"Publication density","basis":"normalized publication membership count"},
            {"key":"temporal_activity","label":"Temporal activity","basis":"normalized topic publication frequency at selected year"},
        ],
        "default_elevation_metric":"relationship_density",
        "surface_model":{"kernel":"gaussian-radial","sigma":0.14,"grid_columns":44,"grid_rows":30,"interpolation":"weighted analytical surface"},
        "camera":{"azimuth_degrees":-38,"elevation_degrees":42,"perspective":0.82},
        "time_playback":{"available":len(years)>=2,"years":years,"interpolation":"step-year","default_year":years[-1] if years else None},
        "interpretation":{
            "terrain_height_is_evidence_of_truth":False,
            "spatial_proximity_is_causality":False,
            "time_is_publication_time":True,
            "all_surface_peaks_trace_to_topic_anchors":True,
        },
    }


def _multi_publication_analysis(
    nodes: dict[str, dict[str, Any]],
    edge_items: list[dict[str, Any]],
    records: dict[str, dict[str, Any]],
    min_cooccurrence_evidence: int = 2,
) -> dict[str, Any]:
    """Compute deterministic cross-publication structures for linked scientific views.

    ``min_cooccurrence_evidence`` (default 2, the established rule) is exposed for sensitivity evaluation (B7) only;
    callers that do not pass it get exactly the previous behaviour.

    This layer deliberately uses only relationships already present in the corpus
    graph: metadata/reviewed concept membership, explicit citations and real
    stored-embedding similarity. It does not infer facts, causality or truth.
    """
    publication_ids = set(records)
    topic_ids = {nid for nid, node in nodes.items() if node.get("kind") == "topic"}
    pub_topics: dict[str, set[str]] = defaultdict(set)
    topic_pubs: dict[str, set[str]] = defaultdict(set)
    citation_pairs: set[tuple[str, str]] = set()
    semantic_pairs: dict[tuple[str, str], float] = {}

    for edge in edge_items:
        source, target = str(edge.get("source")), str(edge.get("target"))
        basis = str(edge.get("relationship_basis") or "")
        if basis in {"metadata-association", "reviewed-concept-association"}:
            if source in publication_ids and target in topic_ids:
                pub_topics[source].add(target); topic_pubs[target].add(source)
            elif target in publication_ids and source in topic_ids:
                pub_topics[target].add(source); topic_pubs[source].add(target)
        elif basis == "explicit-citation" and source in publication_ids and target in publication_ids:
            citation_pairs.add((source, target))
        elif basis == "embedding-cosine-similarity" and source in publication_ids and target in publication_ids:
            semantic_pairs[tuple(sorted((source, target)))] = float(edge.get("similarity") or edge.get("weight") or 0.0)

    # Pairwise publication overlap from shared observed/reviewed topic membership.
    publication_relationships: list[dict[str, Any]] = []
    ids = sorted(publication_ids)
    for i, a in enumerate(ids):
        ta = pub_topics.get(a, set())
        if not ta:
            continue
        for b in ids[i + 1:]:
            tb = pub_topics.get(b, set())
            if not tb:
                continue
            shared = ta & tb
            if not shared:
                continue
            union = ta | tb
            jaccard = len(shared) / max(1, len(union))
            semantic = semantic_pairs.get((a, b))
            cited = (a, b) in citation_pairs or (b, a) in citation_pairs
            publication_relationships.append({
                "source": a, "target": b,
                "shared_topic_count": len(shared),
                "topic_jaccard": round(jaccard, 6),
                "semantic_similarity": round(semantic, 6) if semantic is not None else None,
                "explicit_citation": cited,
                "shared_topics": sorted(shared)[:16],
            })
    publication_relationships.sort(key=lambda x: (x["topic_jaccard"], x["shared_topic_count"], bool(x["explicit_citation"])), reverse=True)
    publication_relationships = publication_relationships[:750]

    # Topic regions are deterministic connected components over repeated corpus
    # co-occurrence. A single co-occurrence is not enough to merge regions.
    parent = {tid: tid for tid in topic_ids}
    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    for edge in edge_items:
        if edge.get("relationship_basis") not in {"publication-topic-cooccurrence", "source-span-cooccurrence"}:
            continue
        a, b = str(edge.get("source")), str(edge.get("target"))
        evidence = int(edge.get("evidence_count") or round(float(edge.get("weight") or 0.0)))
        if a in topic_ids and b in topic_ids and evidence >= max(1, int(min_cooccurrence_evidence)):
            union(a, b)
    components: dict[str, list[str]] = defaultdict(list)
    for tid in topic_ids:
        components[find(tid)].append(tid)
    region_sets = sorted(components.values(), key=lambda group: (-sum(len(topic_pubs.get(t, set())) for t in group), min(group)))
    topic_regions: list[dict[str, Any]] = []
    topic_region_lookup: dict[str, str] = {}
    for idx, group in enumerate(region_sets, 1):
        pubs = set().union(*(topic_pubs.get(t, set()) for t in group)) if group else set()
        labels = sorted((nodes[t].get("label", t) for t in group), key=str.casefold)
        rid = f"region:{idx}"
        for t in group:
            topic_region_lookup[t] = rid
            nodes[t]["region_id"] = rid
        topic_regions.append({
            "id": rid, "topic_count": len(group), "publication_count": len(pubs),
            "topic_ids": sorted(group), "labels": labels[:20],
            "representative_label": labels[0] if labels else rid,
        })

    # Temporal dynamics by publication year and topic-year frequency.
    year_publications: dict[int, set[str]] = defaultdict(set)
    topic_year_counts: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for rid, rec in records.items():
        y = _year(rec.get("published_at"))
        if y is None:
            continue
        year_publications[y].add(rid)
        nodes[rid]["time_year"] = y
        for tid in pub_topics.get(rid, set()):
            topic_year_counts[tid][y] += 1
    years = sorted(year_publications)
    temporal_bins = [{"year": y, "publication_count": len(year_publications[y])} for y in years]
    topic_trajectories = []
    for tid, counts in topic_year_counts.items():
        series = [{"year": y, "publication_count": counts[y]} for y in sorted(counts)]
        if not series:
            continue
        first, last = series[0], series[-1]
        span = max(1, int(last["year"]) - int(first["year"]))
        slope = (int(last["publication_count"]) - int(first["publication_count"])) / span
        topic_trajectories.append({
            "topic_id": tid, "label": nodes.get(tid, {}).get("label", tid),
            "series": series, "first_year": first["year"], "last_year": last["year"],
            "trajectory_slope": round(slope, 6),
            "publication_count": len(topic_pubs.get(tid, set())),
        })
    topic_trajectories.sort(key=lambda x: (x["publication_count"], abs(x["trajectory_slope"])), reverse=True)

    # Cross-publication bridge candidates: high weighted degree connecting many
    # topics or publications. This is a graph structural measure only.
    bridges = []
    for nid, node in nodes.items():
        m = node.get("metrics") or {}
        bridges.append({
            "node_id": nid, "kind": node.get("kind"), "label": node.get("label"),
            "weighted_degree": float(m.get("weighted_degree") or 0.0),
            "publication_count": int(m.get("publication_count") or 0),
            "region_id": node.get("region_id"),
        })
    bridges.sort(key=lambda x: (x["weighted_degree"], x["publication_count"]), reverse=True)

    # Sparse relationship matrix for linked-view rendering.
    matrix_entries = []
    for rel in publication_relationships[:500]:
        matrix_entries.append({
            "row": rel["source"], "column": rel["target"],
            "topic_overlap": rel["topic_jaccard"],
            "shared_topic_count": rel["shared_topic_count"],
            "semantic_similarity": rel["semantic_similarity"],
            "explicit_citation": rel["explicit_citation"],
        })

    return {
        "topic_regions": topic_regions,
        "publication_relationships": publication_relationships,
        "temporal_dynamics": {
            "years": years, "bins": temporal_bins,
            "topic_trajectories": topic_trajectories[:250],
            "time_dimension_available": len(years) >= 2,
        },
        "bridge_nodes": bridges[:40],
        "linked_views": {
            "relationship_matrix": {"sparse": True, "entries": matrix_entries},
            "temporal": {"bins": temporal_bins},
            "regions": {"items": topic_regions},
        },
        "analytical_dimensions": {
            "x": "topic-region / structural separation",
            "y": "relationship density",
            "z": "selectable prominence or publication density",
            "t": "publication time",
            "four_dimensional_ready": len(years) >= 2 and bool(topic_regions),
        },
    }


def _linked_visual_query_analysis(
    nodes: dict[str, dict[str, Any]],
    edge_items: list[dict[str, Any]],
    records: dict[str, dict[str, Any]],
    multi: dict[str, Any],
) -> dict[str, Any]:
    """Build a portable, renderer-neutral linked-view query contract.

    The contract indexes only relationships already present in the corpus model.
    It supports deterministic cross-filtering/highlighting without inferring new
    scholarly claims, causality, or truth.
    """
    publication_ids=set(records)
    topic_ids={str(nid) for nid,node in nodes.items() if node.get("kind")=="topic"}
    pub_topics: dict[str,set[str]]=defaultdict(set)
    topic_pubs: dict[str,set[str]]=defaultdict(set)
    adjacency: dict[str,list[dict[str,Any]]]=defaultdict(list)
    relationship_bases=set()
    for edge in edge_items:
        a,b=str(edge.get("source")),str(edge.get("target"))
        basis=str(edge.get("relationship_basis") or "unknown")
        relationship_bases.add(basis)
        weight=float(edge.get("similarity") if edge.get("relationship_basis")=="embedding-cosine-similarity" and edge.get("similarity") is not None else edge.get("weight") or 1.0)
        adjacency[a].append({"node_id":b,"relationship_basis":basis,"weight":round(weight,6),"directed":bool(edge.get("directed"))})
        adjacency[b].append({"node_id":a,"relationship_basis":basis,"weight":round(weight,6),"directed":bool(edge.get("directed"))})
        if basis in {"metadata-association","reviewed-concept-association"}:
            if a in publication_ids and b in topic_ids:
                pub_topics[a].add(b); topic_pubs[b].add(a)
            elif b in publication_ids and a in topic_ids:
                pub_topics[b].add(a); topic_pubs[a].add(b)
    adjacency_compact={k:sorted(v,key=lambda x:(x["weight"],x["node_id"]),reverse=True)[:80] for k,v in adjacency.items()}
    region_topics={str(r.get("id")):sorted(str(x) for x in (r.get("topic_ids") or [])) for r in (multi.get("topic_regions") or [])}
    region_publications={}
    for rid,tids in region_topics.items():
        pubs=set()
        for tid in tids: pubs.update(topic_pubs.get(tid,set()))
        region_publications[rid]=sorted(pubs)
    year_publications: dict[str,list[str]]=defaultdict(list)
    for rid,rec in records.items():
        y=_year(rec.get("published_at"))
        if y is not None: year_publications[str(y)].append(rid)
    year_topics: dict[str,set[str]]=defaultdict(set)
    for y,pubs in year_publications.items():
        for rid in pubs: year_topics[y].update(pub_topics.get(rid,set()))
    return {
        "schema":"sc-library-linked-visual-query/1.0",
        "runtime":"deterministic-client-crossfilter-over-loaded-corpus",
        "default_state":{
            "selected_node_ids":[],"selected_region_id":None,"selected_year":None,
            "text":"","mode":"highlight","relationship_bases":sorted(relationship_bases),
            "minimum_relationship_strength":0.0,
        },
        "fields":[
            {"key":"node_id","operators":["equals","in"]},
            {"key":"node_kind","operators":["equals","in"]},
            {"key":"label","operators":["contains"]},
            {"key":"region_id","operators":["equals","in"]},
            {"key":"publication_year","operators":["equals","in","gte","lte"]},
            {"key":"relationship_basis","operators":["equals","in"]},
            {"key":"relationship_strength","operators":["gte"]},
        ],
        "modes":["highlight","isolate"],
        "selection_semantics":{
            "node_selection":"selected node plus directly observed graph neighbors",
            "region_selection":"topics in measured region plus publications attached to those topics",
            "year_selection":"publications dated to selected year plus their observed topics",
            "text_selection":"case-insensitive label match within loaded corpus",
            "combined_filters":"intersection of active query dimensions",
        },
        "indexes":{
            "publication_to_topics":{k:sorted(v) for k,v in pub_topics.items()},
            "topic_to_publications":{k:sorted(v) for k,v in topic_pubs.items()},
            "region_to_topics":region_topics,
            "region_to_publications":region_publications,
            "year_to_publications":{k:sorted(v) for k,v in year_publications.items()},
            "year_to_topics":{k:sorted(v) for k,v in year_topics.items()},
            "adjacency":adjacency_compact,
        },
        "linked_view_targets":[
            "knowledge-landscape","knowledge-terrain-4d","topic-graph","citation-overlay",
            "topic-regions","temporal-dynamics","relationship-matrix","semantic-overlay",
        ],
        "capabilities":{
            "cross_view_selection":True,"cross_view_highlighting":True,"cross_view_isolation":True,
            "terrain_peak_selection":True,"matrix_cell_selection":True,"region_selection":True,
            "time_crossfilter":True,"text_visual_query":True,"portable_query_state":True,
        },
        "boundaries":{
            "query_creates_new_research_claims":False,"selection_is_research_conclusion":False,
            "neighbor_highlight_implies_causality":False,"filters_mutate_source_records":False,
        },
    }
