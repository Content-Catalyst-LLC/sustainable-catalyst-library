<?php
// SC-DISCOVERY-01 R1 regression tests for SC_Library_Publication_Recommendations (WordPress stubs; any PHP warning fails).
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

final class WP_Post { public $ID; public $post_type = 'post'; public $post_status = 'publish'; public $post_password = ''; public $post_title = ''; public $post_name = ''; public $post_modified_gmt = '2026-05-01 00:00:00';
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

require $plugin . 'includes/class-sc-library-publication-recommendations.php';
$R = 'SC_Library_Publication_Recommendations';

$failures = 0;
function check( $cond, $label ) { global $failures; if ( ! $cond ) { $failures++; echo "FAIL: $label\n"; } else { echo "ok   $label\n"; } }

// 1. normalization parity with Python
$vectors = json_decode( file_get_contents( __DIR__ . '/data/sc-discovery-tag-normalization.json' ), true );
$bad = array();
foreach ( $vectors['cases'] as $case ) { if ( $R::normalize_tag( $case['input'] ) !== $case['expected'] ) { $bad[] = $case['input'] . ' => ' . $R::normalize_tag( $case['input'] ); } }
check( ! $bad, 'tag normalization matches Python vectors ' . implode( '; ', $bad ) );

// 2. flags (constants are undefined here, so the master switch is off)
check( false === $R::enabled(), 'disabled by default' );
check( array() === $R::allowed_fields(), 'no fields allowed by default' );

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

$tax = $R::taxonomy( 101 );
check( 'Natural Science' === $tax['field'] && 'natural-science' === $tax['field_slug'] && 'Chemistry' === $tax['series'], 'taxonomy: field = top-level category, series = assigned category' );

// 3. sanitization of backend items (via fetch_and_cache's private sanitizer, exercised through reflection)
$san = new ReflectionMethod( $R, 'sanitize_backend_item' );
$san->setAccessible( true );
check( null === $san->invoke( null, array( 'record_id' => 'wordpress:1:page:5', 'reasons' => array() ) ), 'rejects non-post record ids' );
$item = $san->invoke( null, array( 'record_id' => 'wordpress:1:post:101', 'score' => 0.4, 'source_updated_at' => '2026-05-02T00:00:00Z', 'reasons' => array(
	array( 'code' => 'shared_tags', 'tags' => array( 'Phosphorus', '<script>x</script>' ) ),
	array( 'code' => 'similar_text', 'terms' => array( 'nitrogen', '<img onerror=1>', 'ok-term', str_repeat( 'a', 60 ) ) ),
	array( 'code' => 'made_up', 'x' => 1 ),
) ) );
check( 101 === $item['post_id'] && 2 === count( $item['reasons'] ), 'unknown reason codes dropped' );
check( array( 'nitrogen', 'ok-term' ) === $item['reasons'][1]['terms'], 'unsafe or oversized terms dropped' );
check( '2026-05-02 00:00:00' === $item['catalogue_mtime'], 'catalogue timestamp normalized to UTC' );

// 4. render-time revalidation and reason verification
$fresh = time();
$GLOBALS['fx']['meta'][100][ $R::CACHE_META ] = array(
	'v' => 1, 'fetched' => $fresh, 'seed_modified' => '2026-05-01 00:00:00', 'seed_catalogue_mtime' => '2026-05-01 00:00:00',
	'items' => array(
		array( 'post_id' => 101, 'score' => .5, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => array(
			array( 'code' => 'shared_tags', 'tags' => array( 'Phosphorus', 'Nutrient Cycles' ) ), // 2nd not on 101 -> dropped
			array( 'code' => 'same_series' ),
			array( 'code' => 'similar_text', 'terms' => array( 'nitrogen' ) ),
		) ),
		array( 'post_id' => 102, 'score' => .4, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => array(
			array( 'code' => 'shared_tags', 'tags' => array( 'Nutrient Cycles' ) ), // normalized match: "nutrient cycle"
			array( 'code' => 'same_series' ), // false: different series -> dropped
		) ),
		array( 'post_id' => 103, 'score' => .3, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => array( array( 'code' => 'same_field' ) ) ),
		array( 'post_id' => 104, 'reasons' => array( array( 'code' => 'same_series' ) ) ), // draft
		array( 'post_id' => 105, 'reasons' => array( array( 'code' => 'same_series' ) ) ), // protected
		array( 'post_id' => 106, 'reasons' => array( array( 'code' => 'same_series' ) ) ), // noindex
		array( 'post_id' => 100, 'reasons' => array( array( 'code' => 'same_series' ) ) ), // self
		array( 'post_id' => 999, 'reasons' => array( array( 'code' => 'same_series' ) ) ), // missing
		array( 'post_id' => 107, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => array( array( 'code' => 'similar_text', 'terms' => array( 'soil' ) ) ) ), // edited since indexing -> no true reason
	),
);
$items = $R::items_for_post( 100 );
$ids = array_map( static function ( $i ) { return $i['post_id']; }, $items );
check( array( 101, 102, 103 ) === $ids, 'only published, public, indexable, other posts survive: ' . implode( ',', $ids ) );
check( array( array( 'code' => 'shared_tags', 'tags' => array( 'Phosphorus' ) ), array( 'code' => 'same_series', 'series' => 'Chemistry' ) ) === $items[0]['reasons'], 'reasons re-verified against live tags and series (max 2 shown)' );
check( array( array( 'code' => 'shared_tags', 'tags' => array( 'nutrient cycle' ) ) ) === $items[1]['reasons'], 'normalized tag match shown with the live tag name; false same_series dropped' );
check( array( array( 'code' => 'same_field', 'field' => 'Natural Science' ) ) === $items[2]['reasons'], 'same field verified from category ancestry' );

// 5. rendering
$html = $R::render( 100, $items );
check( false !== strpos( $html, '>Water Chemistry &amp; &quot;Monitoring&quot;</a>' ) && false === strpos( $html, '<em>' ), 'titles: markup stripped, entities decoded once, then escaped' );
check( 1 === preg_match( '/<aside class="sc-related-publications" aria-labelledby="sc-related-publications-100"/', $html ) && false !== strpos( $html, '<h2 id="sc-related-publications-100"' ), 'landmark labelled by heading' );
check( 3 === substr_count( $html, '<li ' ), 'one list item per recommendation' );
check( 3 === substr_count( $html, 'Why:' ), 'every item has a visible reason' );
check( false !== strpos( $html, 'nothing about your visit is recorded' ), 'privacy note present' );
check( false === stripos( $html, '<script' ) && false === stripos( $html, 'cookie' ), 'no scripts or cookies' );
check( '' === $R::render( 100, array_slice( $items, 0, 2 ) ), 'fewer than 3 items renders nothing' );

// cache miss schedules a fetch and renders nothing
$GLOBALS['fx']['scheduled'] = array();
check( array() === $R::items_for_post( 101 ) && array( array( 101 ) ) === $GLOBALS['fx']['scheduled'], 'cache miss: nothing rendered, fetch scheduled' );
// expired cache renders nothing
$GLOBALS['fx']['meta'][102][ $R::CACHE_META ] = array( 'v' => 1, 'fetched' => $fresh - 8 * DAY_IN_SECONDS, 'items' => array( array( 'post_id' => 101, 'reasons' => array() ) ) );
check( null === $R::cached( 102 ), 'expired cache ignored' );
// CSS stays scoped
check( 0 === preg_match( '/(^|})\s*(body|html|a|h2|ul|li)\s*\{/', $R::css() ), 'CSS only targets .sc-related-publications' );

echo $failures ? "\n$failures failure(s)\n" : "\nall checks passed\n";
exit( $failures ? 1 : 0 );
