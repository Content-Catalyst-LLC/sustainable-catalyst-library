/* Research Library knowledge graph drawn with the shared research graph runtime (SC-019). Opt-in, default off.
 *
 * The Library remains the source of record: its REST endpoint, filters, relationship list and inspector are
 * unchanged. This adapter only maps the graph payload (schema sc-library-knowledge-graph) to the shared contract
 * (sc-shared-research-graph/1.0, revision 1.1) and asks the vendored runtime
 * (assets/vendor/sc-shared-research-graph-3.84.0, lock-verified by PHP) to draw it in place of the legacy SVG.
 * Selections open the Library's own inspector. Nothing is computed: confidence, basis and provenance are passed
 * through as recorded; only relationships whose provenance or basis is "inferred" are drawn as inferred.
 */
(function (W, factory) {
  'use strict';
  const api = factory(W);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (W) W.SCLibraryGraphSharedSC019 = api;
})(typeof window !== 'undefined' ? window : undefined, function (W) {
  'use strict';
  const VERSION = '0.1.0';
  const str = (v) => (v === undefined || v === null ? '' : String(v));
  const isInferred = (e) => str(e.provenance_type).toLowerCase() === 'inferred' || str(e.confidence_basis).toLowerCase() === 'inferred';

  function toSharedGraph(data, opts) {
    const o = opts || {};
    const nodes = (Array.isArray(data && data.nodes) ? data.nodes : []).map((n) => ({
      id: str(n.id), kind: str(n.type || 'other'), group: str(n.type || 'other'), label: str(n.label || n.external_key || n.id),
      summary: str(n.description), sourceProduct: 'library', authority: str(n.source_kind || 'library'),
      externalKey: str(n.external_key), typeLabel: str(n.type_label), visibility: str(n.visibility || 'public'), url: str(n.url),
    }));
    const ids = new Set(nodes.map((n) => n.id));
    const edges = (Array.isArray(data && data.edges) ? data.edges : [])
      .filter((e) => ids.has(str(e.source)) && ids.has(str(e.target)))
      .map((e) => ({
        id: str(e.id), source: str(e.source), target: str(e.target), relation: str(e.type_label || e.type || 'related_to'),
        relationType: str(e.type), explicit: !isInferred(e), directed: e.directionality !== 'undirected', traceable: true,
        confidence: e.confidence === undefined || e.confidence === null ? null : Number(e.confidence),
        confidenceBasis: str(e.confidence_basis), provenanceType: str(e.provenance_type),
      }));
    return {
      schema: 'sc-shared-research-graph/1.0', contractRevision: '1.1', graphId: 'library:knowledge-graph',
      sourceProduct: 'library', project: { id: null, title: o.title || 'Knowledge graph' }, lens: 'knowledge', availableLenses: ['knowledge'],
      nodes, edges,
      limitations: ['Relationships are shown as recorded in the Research Library; confidence and provenance are not recalculated.'],
      boundaries: { automaticTruthDetermination: false, automaticCausalityInference: false, productAuthority: 'research-library' },
    };
  }

  /** Draw into `canvas` (replacing its contents). Returns false when the runtime is absent, so the caller keeps the legacy SVG. */
  function render(canvas, data, callbacks) {
    const R = W && W.SCSharedResearchGraphRuntime;
    if (!canvas || !R || typeof R.create !== 'function') return false;
    const cb = callbacks || {};
    const nodeById = new Map(((data && data.nodes) || []).map((n) => [str(n.id), n]));
    const edgeById = new Map(((data && data.edges) || []).map((e) => [str(e.id), e]));
    const mount = W.document.createElement('div');
    canvas.replaceChildren(mount);
    canvas.dataset.graphRenderer = 'shared-sc019';
    R.create().render(mount, toSharedGraph(data, { title: cb.title }), {
      title: cb.title || 'Knowledge graph', inspector: false, colorBy: 'group',
      labels: { kicker: 'RESEARCH LIBRARY / KNOWLEDGE GRAPH', footLeft: 'Shared renderer · the Research Library is the source of record', footRight: 'Select an entity or relationship to inspect it' },
      onSelect: (n) => { if (cb.onNode) cb.onNode(nodeById.get(str(n.id))); },
      onEdgeSelect: (e) => { if (cb.onEdge) cb.onEdge(edgeById.get(str(e.id))); },
    });
    return true;
  }

  return Object.freeze({ version: VERSION, toSharedGraph, render });
});
