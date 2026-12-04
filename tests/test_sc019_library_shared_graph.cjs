"use strict";
// SC-019: Research Library knowledge graph → shared research graph contract (adapter mapping and vendored lock).
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const plugin = path.join(__dirname, "..", "sustainable-catalyst-library");
const A = require(path.join(plugin, "assets/js/sc-library-knowledge-graph-shared-sc019.js"));

// Synthetic payload in the shape of SC_Library_Knowledge_Graph::graph() (schema sc-library-knowledge-graph).
const payload = {
  nodes: [
    {id: 1, type: "record", type_label: "Record", label: "Soil carbon primer", description: "Synthetic", external_key: "post:1", source_kind: "post", visibility: "public", url: "https://example.test/a"},
    {id: 2, type: "concept", type_label: "Concept", label: "Soil organic carbon", external_key: "concept:soc", source_kind: "taxonomy"},
    {id: 3, type: "method", type_label: "Method", label: "Loss-on-ignition", external_key: "method:loi", source_kind: "editorial"},
  ],
  edges: [
    {id: 10, source: 1, target: 2, type: "about", type_label: "About", confidence: 0.9, confidence_basis: "editorial", provenance_type: "taxonomy", directionality: "directed"},
    {id: 11, source: 2, target: 3, type: "related_to", type_label: "Related to", confidence: 0.4, confidence_basis: "inferred", provenance_type: "inferred", directionality: "undirected"},
    {id: 12, source: 3, target: 99, type: "uses", type_label: "Uses", confidence: 1},
  ],
};

test("Library entities and relationships map to the contract as recorded", () => {
  const g = A.toSharedGraph(payload);
  assert.equal(g.schema, "sc-shared-research-graph/1.0");
  assert.equal(g.sourceProduct, "library");
  assert.deepEqual(g.nodes.map((n) => [n.id, n.kind]), [["1", "record"], ["2", "concept"], ["3", "method"]]);
  assert.equal(g.edges.length, 2, "relationships to entities outside the payload are not drawn");
  const [about, related] = g.edges;
  assert.equal(about.explicit, true);
  assert.equal(about.directed, true);
  assert.equal(about.confidence, 0.9);
  assert.equal(related.explicit, false, "only inferred provenance is drawn as inferred");
  assert.equal(related.directed, false, "undirected relationships keep no arrow");
  for (const e of g.edges) assert.ok(!("weight" in e) && !("uncertain" in e), "no weights or uncertainty invented");
  for (const n of g.nodes) assert.ok(!("community" in n), "no communities invented");
});

test("empty and malformed payloads are safe", () => {
  assert.equal(A.toSharedGraph({}).nodes.length, 0);
  assert.equal(A.toSharedGraph(null).edges.length, 0);
  assert.equal(A.render(null, payload, {}), false, "no canvas: legacy SVG stays");
});

test("the vendored runtime matches its lock and the legacy renderer is kept", () => {
  const dir = path.join(plugin, "assets/vendor/sc-shared-research-graph-3.84.0");
  const lock = JSON.parse(fs.readFileSync(path.join(dir, "SHARED_GRAPH_RUNTIME_LOCK.json"), "utf8"));
  assert.equal(lock.decision, "SC-019");
  for (const f of lock.files) {
    assert.equal(crypto.createHash("sha256").update(fs.readFileSync(path.join(dir, f.path))).digest("hex"), f.sha256, f.path);
  }
  const legacy = fs.readFileSync(path.join(plugin, "assets/js/sc-library-knowledge-graph.js"), "utf8");
  assert.match(legacy, /if \(!drawnByShared\) \{/);
  assert.match(legacy, /<marker id="sc-graph-arrow"/, "legacy SVG renderer is not removed");
});
