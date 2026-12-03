<?php
// SC-DISCOVERY-01 R3-B: explorer Related from the shared engine (WordPress proxy: 2 s budget, revalidation, fallback).
// Usage: php tests/fixture_sc_discovery_r3b_explorer.php [path/to/sustainable-catalyst-library/]
$plugin = rtrim( $argv[1] ?? __DIR__ . '/../sustainable-catalyst-library', '/' ) . '/';
error_reporting( E_ALL );
set_error_handler( static function ( $no, $str, $file, $line ) { fwrite( STDERR, "PHP warning: $str at $file:$line\n" ); exit( 1 ); } );
define( 'ABSPATH', __DIR__ . '/' );
define( 'MINUTE_IN_SECONDS', 60 );
define( 'HOUR_IN_SECONDS', 3600 );
define( 'DAY_IN_SECONDS', 86400 );

$GLOBALS['fx'] = array( 'posts' => array(), 'terms' => array(), 'meta' => array(), 'filters' => array(), 'scheduled' => array(), 'now' => time() );

final class WP_Post { public $ID; public $post_type = 'post'; public $post_status = 'publish'; public $post_password = ''; public $post_title = ''; public $post_name = ''; public $post_modified_gmt = '2026-05-01 00:00:00';
	public function __construct( array $a ) { foreach ( $a as $k => $v ) { $this->$k = $v; } } }
final class WP_Term { public $term_id; public $name; public $slug; public $parent = 0; public $taxonomy;
	public function __construct( array $a ) { foreach ( $a as $k => $v ) { $this->$k = $v; } } }
final class WP_Error {}

function add_action( ...$a ) { return true; }
function add_filter( $hook, $cb, ...$a ) { $GLOBALS['fx']['filters'][ $hook ] = $cb; return true; }
function add_shortcode( ...$a ) { return true; }
function apply_filters( $hook, $value, ...$args ) { return array_key_exists( $hook, $GLOBALS['fx']['override'] ?? array() ) ? $GLOBALS['fx']['override'][ $hook ] : $value; }
function is_wp_error( $v ) { return $v instanceof WP_Error; }
function sanitize_title( $v ) { return strtolower( trim( preg_replace( '/[^A-Za-z0-9]+/', '-', (string) $v ), '-' ) ); }
function sanitize_text_field( $v ) { return trim( strip_tags( (string) $v ) ); }
function esc_html( $v ) { return htmlspecialchars( (string) $v, ENT_QUOTES, 'UTF-8' ); }
function esc_attr( $v ) { return htmlspecialchars( (string) $v, ENT_QUOTES, 'UTF-8' ); }
function esc_url( $v ) { return htmlspecialchars( (string) $v, ENT_QUOTES, 'UTF-8' ); }
function esc_html__( $t, $d = null ) { return esc_html( $t ); }
function __( $t, $d = null ) { return $t; }
function wp_strip_all_tags( $v ) { return trim( strip_tags( (string) $v ) ); }
function absint( $v ) { return abs( (int) $v ); }
function get_current_blog_id() { return 1; }
function get_post( $id ) { return $GLOBALS['fx']['posts'][ (int) $id ] ?? null; }
function get_the_title( $p ) { return $p->post_title; }
function get_permalink( $p ) { return 'https://example.test/' . $p->post_name . '/'; }
function is_post_publicly_viewable( $p ) { return 'publish' === $p->post_status; }
function get_post_meta( $id, $key, $single = false ) { return $GLOBALS['fx']['meta'][ (int) $id ][ $key ] ?? ''; }
function update_post_meta( $id, $key, $v ) { $GLOBALS['fx']['meta'][ (int) $id ][ $key ] = $v; return true; }
function delete_post_meta( $id, $key ) { unset( $GLOBALS['fx']['meta'][ (int) $id ][ $key ] ); return true; }
function get_the_terms( $id, $tax ) { return $GLOBALS['fx']['terms'][ (int) $id ][ $tax ] ?? false; }
function get_term( $id, $tax ) { foreach ( $GLOBALS['fx']['terms'] as $t ) { foreach ( (array) ( $t[ $tax ] ?? array() ) as $term ) { if ( $term->term_id === (int) $id ) { return $term; } } } return $GLOBALS['fx']['parents'][ (int) $id ] ?? null; }
function _get_term_hierarchy( $tax ) { return array( 1 => array( 10, 11 ), 2 => array( 20 ) ); }
function _prime_post_caches( $ids, $t = true, $m = true ) { return true; }
function _prime_term_caches( $ids, $u = true ) { return true; }
function wp_next_scheduled( $hook, $args = array() ) { return false; }
function wp_schedule_single_event( $t, $hook, $args = array() ) { $GLOBALS['fx']['scheduled'][] = $args; return true; }
function wp_style_is( ...$a ) { return true; }


// R3 additions
define( 'SC_LIBRARY_DISCOVERY_RESOURCE_TYPES', '' );
$GLOBALS['fx']['options'] = array();
$GLOBALS['fx']['rest'] = array();
final class WP_REST_Request implements ArrayAccess { public $route; public $p = array(); public function __construct( $m = 'GET', $route = '' ) { $this->route = $route; }
	public function offsetExists( $k ): bool { return isset( $this->p[ $k ] ); } public function offsetGet( $k ): mixed { return $this->p[ $k ] ?? null; }
	public function offsetSet( $k, $v ): void { $this->p[ $k ] = $v; } public function offsetUnset( $k ): void {} public function get_param( $k ) { return $this->p[ $k ] ?? null; } }
final class WP_REST_Response_Stub { private $s; private $d; public function __construct( $s, $d ) { $this->s = $s; $this->d = $d; }
	public function is_error() { return $this->s >= 400; } public function get_status() { return $this->s; } public function get_data() { return $this->d; } }
function rest_do_request( $req ) { $GLOBALS['fx']['rest_calls'][] = $req->route; $r = $GLOBALS['fx']['rest'][ $req->route ] ?? array( 404, array() ); return new WP_REST_Response_Stub( $r[0], $r[1] ); }
function sc_research_bridge_article_canonical( array $state ) { return $state['indexable'] ? 'https://example.test/research-hub/?article=' . $state['slug'] : 'https://example.test/research-hub/'; }
function get_option( $k, $d = false ) { return $GLOBALS['fx']['options'][ $k ] ?? $d; }
function update_option( $k, $v, $autoload = null ) { $GLOBALS['fx']['options'][ $k ] = $v; $GLOBALS['fx']['autoload'][ $k ] = $autoload; return true; }
function delete_option( $k ) { unset( $GLOBALS['fx']['options'][ $k ] ); return true; }
function esc_url_raw( $v ) { return (string) $v; }
function sanitize_html_class( $v ) { return preg_replace( '/[^A-Za-z0-9_-]/', '', (string) $v ); }
function sanitize_key( $v ) { return preg_replace( '/[^a-z0-9_\-]/', '', strtolower( (string) $v ) ); }
function wp_get_post_terms( $id, $tax, $args = array() ) { return array_map( static function ( $t ) { return $t->slug; }, (array) ( $GLOBALS['fx']['terms'][ (int) $id ][ $tax ] ?? array() ) ); }
function get_post_type( $id ) { $p = get_post( $id ); return $p ? $p->post_type : false; }
function get_posts( $q ) { $ids = array(); foreach ( $GLOBALS['fx']['posts'] as $p ) { if ( $p->post_type === $q['post_type'] && $p->post_status === $q['post_status'] ) { $ids[] = $p->ID; } } sort( $ids ); return $ids; }
function current_time( $type, $gmt = 0 ) { return gmdate( 'Y-m-d H:i:s', $GLOBALS['fx']['now'] ); }
final class SC_Library_Python_Backend {
	public static $synced = array(); public static $deleted = array(); public static $fail = array();
	public static function configured() { return true; }
	public static function base_url() { return 'http://backend.test'; }
	public static function post_types() { return array( 'post' ); }
	public static function record_id( $id, $type ) { return 'wordpress:1:' . $type . ':' . $id; }
	public static function run_bulk_sync( array $ids, string $mode ) { self::$synced[] = $ids; return array( 'ok' => ! array_intersect( $ids, self::$fail ), 'failed_record_ids' => array_values( array_intersect( $ids, self::$fail ) ) ); }
	public static function signed_request( $method, $path, $body ) { self::$deleted[] = $method . ' ' . $path; return array(); }
}


function untrailingslashit( $v ) { return rtrim( (string) $v, '/' ); }
function add_query_arg( $args, $url ) { return $url . '?' . http_build_query( $args ); }
function wp_remote_get( $url, $args ) { $GLOBALS['fx']['http'][] = array( $url, $args['timeout'] ); $r = $GLOBALS['fx']['backend']; return $r instanceof WP_Error ? $r : array( 'code' => $r[0], 'body' => json_encode( $r[1] ) ); }
function wp_remote_retrieve_response_code( $r ) { return $r['code']; }
function wp_remote_retrieve_body( $r ) { return $r['body']; }
function rest_ensure_response( $d ) { return new WP_REST_Response( $d ); }
function wp_get_post_categories( $id ) { return array(); }
final class WP_REST_Response { public $data; public $status; public function __construct( $d, $s = 200 ) { $this->data = $d; $this->status = $s; } }

require $plugin . 'includes/class-sc-library-publication-recommendations.php';
require $plugin . 'includes/class-sc-library-dynamic-explorer.php';
// WP_Error in the stub header has no message API; give the explorer one.
$failures = 0;
function check( $cond, $label ) { global $failures; if ( ! $cond ) { $failures++; echo "FAIL: $label\n"; } else { echo "ok   $label\n"; } }

$post = static function ( $id, array $a = array(), array $meta = array() ) {
	$GLOBALS['fx']['posts'][ $id ] = new WP_Post( array_merge( array( 'ID' => $id, 'post_name' => 'p' . $id, 'post_title' => 'Post ' . $id ), $a ) );
	$GLOBALS['fx']['meta'][ $id ] = $meta;
};
$post( 1 );
$post( 2 );
$post( 3, array( 'post_status' => 'draft' ) );
$post( 4, array( 'post_password' => 'x' ) );
$post( 5, array(), array( 'rank_math_robots' => array( 'noindex' ) ) );
$post( 6, array( 'post_name' => 'renamed' ) );
$post( 7, array( 'post_type' => 'sc_foundation_doc' ) );
$row = static function ( $id, $type = 'post', $slug = null ) { return array( 'record_id' => "wordpress:1:$type:$id", 'canonical_url' => 'https://example.test/' . ( $slug ?? 'p' . $id ) . '/', 'title' => "Post $id", 'reasons' => array(), 'evidence' => array( 'inferred' ) ); };

$kept = SC_Library_Dynamic_Explorer::revalidate_shared( array(
	$row( 2 ), $row( 3 ), $row( 4 ), $row( 5 ), $row( 6, 'post', 'p6' ), $row( 1 ), $row( 7, 'sc_foundation_doc' ), $row( 2, 'sc_foundation_doc' ),
	array( 'record_id' => 'research-hub:article:gone', 'canonical_url' => 'https://example.test/research-hub/?article=gone' ),
	array( 'record_id' => 'bogus', 'canonical_url' => 'https://example.test/x/' ),
), 'wordpress:1:post:1' );
check( array( 'wordpress:1:post:2', 'wordpress:1:sc_foundation_doc:7' ) === array_column( $kept, 'record_id' ), 'drops draft, protected, noindex, moved permalink, the seed, wrong type, unlisted Hub, unknown ids: ' . implode( ',', array_column( $kept, 'record_id' ) ) );
check( array( 1, 2 ) === array_column( $kept, 'rank' ), 'ranks renumbered after revalidation' );

$ex = new SC_Library_Dynamic_Explorer();
$req = new WP_REST_Request(); $req['record_id'] = 'wordpress:1:post:1'; $req['limit'] = 6;

// Flag off: legacy call, 8 s, response passed through untouched.
$GLOBALS['fx']['backend'] = array( 200, array( 'schema' => 'sc-library-related/1.0', 'record_id' => 'wordpress:1:post:1', 'results' => array( $row( 3 ) ) ) );
$r = $ex->related( $req );
check( false === strpos( $GLOBALS['fx']['http'][0][0], 'engine=' ) && 8 === $GLOBALS['fx']['http'][0][1] && array( $row( 3 ) ) === $r->data['results'], 'flag off: legacy request (8 s) and untouched results' );

// Flag on.
$GLOBALS['fx']['override']['sc_library_explorer_shared_related_enabled'] = true;
$GLOBALS['fx']['http'] = array();
$GLOBALS['fx']['backend'] = array( 200, array( 'schema' => 'sc-library-related/1.0', 'record_id' => 'wordpress:1:post:1', 'engine' => 'shared', 'results' => array( $row( 3 ), $row( 2 ) ) ) );
$r = $ex->related( $req );
check( false !== strpos( $GLOBALS['fx']['http'][0][0], 'engine=shared' ) && 2 === $GLOBALS['fx']['http'][0][1], 'flag on: shared engine requested with a 2 s budget' );
check( 'python' === $r->data['transport'] && array( 'wordpress:1:post:2' ) === array_column( $r->data['results'], 'record_id' ) && 200 === $r->status, 'flag on: shared results revalidated live' );

$GLOBALS['fx']['backend'] = array( 200, array( 'engine' => 'shared', 'results' => array( $row( 3 ) ) ) );
$r = $ex->related( $req );
check( 'wordpress-fallback' === $r->data['transport'] && 200 === $r->status, 'nothing survives revalidation: WordPress fallback, 200' );

$GLOBALS['fx']['backend'] = new WP_Error();
$r = $ex->related( $req );
check( 'wordpress-fallback' === $r->data['transport'] && 200 === $r->status, 'backend timeout or error: WordPress fallback, never a 5xx' );

$GLOBALS['fx']['backend'] = array( 503, array( 'detail' => 'x' ) );
$r = $ex->related( $req );
check( 'wordpress-fallback' === $r->data['transport'] && 200 === $r->status, 'backend 503: WordPress fallback, never a 5xx' );

$GLOBALS['fx']['backend'] = array( 200, array( 'schema' => 'sc-library-related/1.0', 'engine' => 'legacy', 'results' => array( $row( 3 ) ) ) );
$r = $ex->related( $req );
check( array( $row( 3 ) ) === $r->data['results'], 'backend chose legacy (non-seed type): results passed through as before' );

if ( $failures ) { echo "$failures failure(s)\n"; exit( 1 ); }
echo "all checks passed\n";
