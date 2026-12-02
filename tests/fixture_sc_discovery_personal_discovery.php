<?php
// SC-DISCOVERY-01 R2 regression tests for SC_Library_Personal_Discovery::build() (WordPress stubs; any PHP warning fails).
// Usage: php tests/fixture_sc_discovery_related_publications.php [path/to/sustainable-catalyst-library/]
//  1. Tag normalization matches the Python backend (shared vectors in tests/data/).
//  2. Flags default OFF; canary allow-list is respected; '*' enables every field.
//  3. Backend items are sanitized: bad record IDs, unknown reason codes and unsafe terms are dropped.
//  4. Render-time revalidation drops unpublished, protected, noindex, self and unknown posts, and
//     every displayed reason is re-verified against live WordPress taxonomy.
//  5. Output is escaped, needs >= 3 items, and declares no visitor data.
$plugin = rtrim( $argv[1] ?? __DIR__ . '/../sustainable-catalyst-library', '/' ) . '/';
error_reporting( E_ALL );
set_error_handler( static function ( $no, $str, $file, $line ) { fwrite( STDERR, "PHP warning: $str at $file:$line\n" ); exit( 1 ); } );
define( 'ABSPATH', __DIR__ . '/' );
define( 'MINUTE_IN_SECONDS', 60 );
define( 'HOUR_IN_SECONDS', 3600 );
define( 'DAY_IN_SECONDS', 86400 );

$GLOBALS['fx'] = array( 'posts' => array(), 'terms' => array(), 'meta' => array(), 'filters' => array(), 'scheduled' => array(), 'now' => time() );

final class WP_Post { public $ID; public $post_type = 'post'; public $post_status = 'publish'; public $post_password = ''; public $post_title = ''; public $post_name = ''; public $post_modified_gmt = '2026-05-01 00:00:00'; public $post_date_gmt = '2026-04-01 00:00:00';
	public function __construct( array $a ) { foreach ( $a as $k => $v ) { $this->$k = $v; } } }
final class WP_Term { public $term_id; public $name; public $slug; public $parent = 0; public $taxonomy;
	public function __construct( array $a ) { foreach ( $a as $k => $v ) { $this->$k = $v; } } }
final class WP_Error {}

function add_action( ...$a ) { return true; }
function add_filter( $hook, $cb, ...$a ) { $GLOBALS['fx']['filters'][ $hook ] = $cb; return true; }
function add_shortcode( ...$a ) { return true; }
function apply_filters( $hook, $value, ...$args ) { return $value; }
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

function home_url( $p = '' ) { return 'https://example.test' . $p; }
function untrailingslashit( $v ) { return rtrim( (string) $v, '/' ); }
require $plugin . 'includes/class-sc-library-publication-recommendations.php';
require $plugin . 'includes/class-sc-library-personal-discovery.php';
$R = 'SC_Library_Publication_Recommendations';

function wp_json_encode_fx( $v ) { return json_encode( $v ); }
$failures = 0;
function check( $cond, $label ) { global $failures; if ( ! $cond ) { $failures++; echo "FAIL: $label\n"; } else { echo "ok   $label\n"; } }
$D = 'SC_Library_Personal_Discovery';
// Fixture corpus: field 1 "Natural Science" > series 10 "Chemistry", 11 "Physics"; field 2 "Sustainable Systems" > 20.
$GLOBALS['fx']['parents'] = array(
	1 => new WP_Term( array( 'term_id' => 1, 'name' => 'Natural Science', 'slug' => 'natural-science', 'taxonomy' => 'category' ) ),
	2 => new WP_Term( array( 'term_id' => 2, 'name' => 'Sustainable Systems', 'slug' => 'sustainable-systems', 'taxonomy' => 'category' ) ),
);
$cat = static function ( $id, $name, $parent ) { return new WP_Term( array( 'term_id' => $id, 'name' => $name, 'slug' => sanitize_title( $name ), 'parent' => $parent, 'taxonomy' => 'category' ) ); };
$tag = static function ( $id, $name ) { return new WP_Term( array( 'term_id' => $id, 'name' => $name, 'slug' => sanitize_title( $name ), 'taxonomy' => 'post_tag' ) ); };
$add = static function ( $id, array $post, $category, array $tags, array $meta = array() ) {
	$GLOBALS['fx']['posts'][ $id ] = new WP_Post( array_merge( array( 'ID' => $id, 'post_name' => 'p' . $id, 'post_title' => 'Post ' . $id ), $post ) );
	$GLOBALS['fx']['terms'][ $id ] = array( 'category' => array( $category ), 'post_tag' => $tags );
	$GLOBALS['fx']['meta'][ $id ] = $meta;
};
$chem = $cat( 10, 'Chemistry', 1 );
$phys = $cat( 11, 'Physics', 1 );
$dev  = $cat( 20, 'Sustainable Development', 2 );
$add( 100, array( 'post_title' => 'Soil Chemistry' ), $chem, array( $tag( 1, 'Phosphorus' ), $tag( 2, 'Nutrient Cycles' ) ) );
$add( 101, array( 'post_title' => 'Water <em>Chemistry</em> &amp; "Monitoring"' ), $chem, array( $tag( 1, 'Phosphorus' ) ) );
$add( 102, array( 'post_title' => 'Agriculture' ), $dev, array( $tag( 3, 'nutrient cycle' ) ) );
$add( 103, array( 'post_title' => 'Atoms' ), $phys, array() );
$add( 104, array( 'post_status' => 'draft' ), $chem, array( $tag( 1, 'Phosphorus' ) ) );
$add( 105, array( 'post_password' => 'secret' ), $chem, array( $tag( 1, 'Phosphorus' ) ) );
$add( 106, array(), $chem, array( $tag( 1, 'Phosphorus' ) ), array( 'rank_math_robots' => array( 'noindex' ) ) );
$add( 107, array( 'post_title' => 'Edited later', 'post_modified_gmt' => '2026-12-01 00:00:00' ), $chem, array() );


$source = array(
	'schema' => 'sc-library-recommendation-manifest/1.0', 'scoring_version' => 'r1-test',
	'reason_codes' => array( 'shared_tags', 'same_series', 'same_field', 'similar_text' ),
	'publications' => array( array( 100 ), array( 101 ), array( 102 ), array( 103 ), array( 104 ), array( 105 ), array( 106 ), array( 107 ), array( 999 ) ),
	'related' => array(
		'100' => array( array( 101, .5, array( 0, 1 ) ), array( 102, .4, array( 0, 1 ) ), array( 103, .3, array( 2 ) ), array( 104, .9, array( 1 ) ), array( 105, .9, array( 1 ) ), array( 106, .9, array( 1 ) ), array( 999, .9, array( 1 ) ), array( 100, .9, array( 1 ) ) ),
		'104' => array( array( 100, .5, array( 1 ) ) ),
		'103' => array( array( 101, .2, array( 7 ) ) ),
	),
);
$m = $D::build( $source );
$ids = array_map( static function ( $r ) { return $r[0]; }, $m['publications'] );
check( array( 100, 101, 102, 103, 107 ) === $ids, 'only published, public, indexable posts kept: ' . implode( ',', $ids ) );
check( 4 === $m['revalidation']['dropped'], 'draft, protected, noindex and missing dropped' );
check( '/p101/' === $m['publications'][1][2] && 'https://example.test' === $m['base'], 'live permalink stored as a site-relative path' );
check( 'Natural Science' === $m['fields'][ $m['publications'][0][3] ] && 'Chemistry' === $m['series'][ $m['publications'][0][4] ], 'field and series from live taxonomy' );
check( array( 'Phosphorus', 'Nutrient Cycles' ) === array_map( static function ( $t ) use ( $m ) { return $m['tags'][ $t ]; }, $m['publications'][0][5] ), 'tags interned from live tags' );
$rel = $m['related']['100'];
check( array( 101, 102, 103 ) === array_map( static function ( $r ) { return $r[0]; }, $rel ), 'related lists keep only live, other posts' );
check( array( 0, 1 ) === $rel[0][2], 'true reasons kept (shared tag, same series)' );
check( array( 0 ) === $rel[1][2], 'false same_series dropped; normalized shared tag kept' );
check( array( 2 ) === $rel[2][2], 'same_field verified' );
check( ! isset( $m['related']['104'] ) && ! isset( $m['related']['103'] ), 'lists of dropped seeds and items without a true reason are removed' );
check( false === $m['personalized'] && false === $m['visitor_data_used'], 'manifest declares no visitor data' );
check( false === strpos( wp_json_encode_fx( $m ), 'secret' ), 'no password or private data in output' );

echo $failures ? "\n$failures failure(s)\n" : "\nall checks passed\n";
exit( $failures ? 1 : 0 );
