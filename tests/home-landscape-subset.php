<?php
// Standalone regression test. Run with php tests/home-landscape-subset.php.
define('ABSPATH', __DIR__);
define('MINUTE_IN_SECONDS', 60);
require dirname(__DIR__) . '/sustainable-catalyst-library/includes/class-sc-library-home-publication-landscape.php';

class WP_REST_Request extends ArrayObject {}
class WP_REST_Response {
    public $data, $status;
    function __construct($data, $status = 200) { $this->data = $data; $this->status = $status; }
    function header($name, $value) {}
}
class SC_Library_Publications {
    function publication_post_ids($limit) { return range(1, 161); }
}
class SC_Library_Python_Backend {
    static $map;
    static function record_id($id, $type) { return "post:$id"; }
    static function publication_corpus_knowledge_map(...$args) { return self::$map; }
}
function wp_get_environment_type() { return 'production'; }
function get_post_type($id) { return 'post'; }
function get_permalink($id) { return "https://example.org/$id"; }
function esc_url_raw($url, $protocols) { return $url; }
function get_transient($key) { return false; }
function set_transient($key, $value, $ttl) {}

function fixture($n) {
    $nodes = [['kind' => 'topic', 'id' => 'topic']];
    for ($i = 1; $i <= $n; ++$i) {
        $nodes[] = ['kind' => 'publication', 'id' => "post:$i", 'corpus_member' => true];
    }
    return [
        'schema' => 'sc-library-publication-corpus-knowledge-map/1.0',
        'transport' => ['ok' => true],
        'corpus' => ['selection' => 'publication-library-manifest', 'requested_manifest_count' => $n],
        'metrics' => ['publication_count' => $n, 'topic_count' => 1, 'edge_count' => 1, 'relationship_counts' => []],
        'nodes' => $nodes,
        'edges' => [['source' => 'topic', 'target' => 'post:1']],
        'knowledge_terrain_4d' => ['topic_anchors' => []],
    ];
}
function verify($name, $map, $status, $view = 'native') {
    SC_Library_Python_Backend::$map = $map;
    $response = SC_Library_Home_Publication_Landscape::data(new WP_REST_Request(['view' => $view]));
    if ($response->status !== $status || ($status === 200 && (
        $response->data['metrics']['publication_count'] !== $map['metrics']['publication_count'] ||
        array_column($response->data['nodes'], 'id') !== ['topic', 'post:1']
    ))) { throw new RuntimeException($name); }
    echo "PASS $name\n";
}
verify('complete', fixture(161), 200);
verify('index lag', fixture(160), 200);
verify('empty', fixture(0), 503);
verify('oversized', fixture(162), 503);
verify('legacy route', fixture(160), 503, 'graph');
foreach ([
    'unknown' => ['nodes', 2, 'id', 'post:999'],
    'duplicate' => ['nodes', 2, 'id', 'post:1'],
    'missing' => ['nodes', 2, 'corpus_member', false],
    'bad count' => ['metrics', 'publication_count', 159],
    'wrong selection' => ['corpus', 'selection', 'other'],
    'backend error' => ['transport', 'ok', false],
] as $name => $mutation) {
    $map = fixture(160);
    $value = array_pop($mutation);
    $field = &$map;
    foreach ($mutation as $key) { $field = &$field[$key]; }
    $field = $value;
    unset($field);
    verify($name, $map, 503);
}
