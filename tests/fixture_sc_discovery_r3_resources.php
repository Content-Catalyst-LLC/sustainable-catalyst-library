<?php
// SC-DISCOVERY-01 R3: research resources (foundation documents, Research Hub articles) in the related block.
// Usage: php tests/fixture_sc_discovery_r3_resources.php [path/to/sustainable-catalyst-library/]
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
define( 'SC_LIBRARY_DISCOVERY_RESOURCE_TYPES', 'foundation, research_article, bogus' );
$GLOBALS['fx']['options'] = array();
$GLOBALS['fx']['rest'] = array();
final class WP_REST_Request { public $route; public function __construct( $m, $route ) { $this->route = $route; } }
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
	public static function record_id( $id, $type ) { return 'wordpress:1:' . $type . ':' . $id; }
	public static function run_bulk_sync( array $ids, string $mode ) { self::$synced[] = $ids; return array( 'ok' => ! array_intersect( $ids, self::$fail ), 'failed_record_ids' => array_values( array_intersect( $ids, self::$fail ) ) ); }
	public static function signed_request( $method, $path, $body ) { self::$deleted[] = $method . ' ' . $path; return array(); }
}

require $plugin . 'includes/class-sc-library-publication-recommendations.php';
$R = 'SC_Library_Publication_Recommendations';

$failures = 0;
function wp_json_encode_stub( $v ) { return json_encode( $v ); }
function check( $cond, $label ) { global $failures; if ( ! $cond ) { $failures++; echo "FAIL: $label\n"; } else { echo "ok   $label\n"; } }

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


// SC-DISCOVERY-01 R3: research resources in the related-publications block.
check( array( 'foundation', 'research_article' ) === $R::enabled_resource_types(), 'only known resource kinds are enabled from the flag' );

$san = new ReflectionMethod( $R, 'sanitize_backend_item' );
$san->setAccessible( true );
$f = $san->invoke( null, array( 'record_id' => 'wordpress:1:sc_foundation_doc:300', 'resource_type' => 'foundation', 'source_updated_at' => '2026-05-01T00:00:00Z',
	'reasons' => array( array( 'code' => 'same_series' ), array( 'code' => 'similar_text', 'terms' => array( 'reproducibility' ) ) ) ) );
check( 'foundation' === $f['kind'] && 300 === $f['post_id'] && array( 'similar_text' ) === array_column( $f['reasons'], 'code' ), 'foundation item accepted; series/field reasons dropped' );
check( null === $san->invoke( null, array( 'record_id' => 'wordpress:1:sc_foundation_doc:300', 'reasons' => array() ) ), 'foundation id without its type label rejected' );
check( null === $san->invoke( null, array( 'record_id' => 'wordpress:1:post:101', 'resource_type' => 'foundation', 'reasons' => array() ) ), 'type label must match the identifier' );
$h = $san->invoke( null, array( 'record_id' => 'research-hub:article:soil-trial', 'resource_type' => 'research_article', 'research_slug' => 'soil-trial', 'research_version' => '1.0.0',
	'reasons' => array( array( 'code' => 'similar_text', 'terms' => array( 'nitrogen' ) ) ) ) );
check( 'research_article' === $h['kind'] && 'soil-trial' === $h['slug'] && '1.0.0' === $h['version'] && 0 === $h['post_id'], 'Hub item accepted with slug and version' );
foreach ( array( 'research-hub:article:Bad_Slug', 'research-hub:article:../x', 'research-hub:article:' ) as $bad ) {
	check( null === $san->invoke( null, array( 'record_id' => $bad, 'resource_type' => 'research_article', 'research_slug' => substr( $bad, 21 ), 'reasons' => array() ) ), "Hub id rejected: $bad" );
}
check( null === $san->invoke( null, array( 'record_id' => 'research-hub:article:a', 'resource_type' => 'research_article', 'research_slug' => 'b', 'reasons' => array() ) ), 'Hub slug must match the identifier' );

// Foundation documents (WordPress post type sc_foundation_doc) and the Hub listing.
$add( 300, array( 'post_type' => 'sc_foundation_doc', 'post_title' => 'Reproducibility Standard', 'post_name' => 'foundation-documents/repro' ), $chem, array() );
$add( 301, array( 'post_type' => 'sc_foundation_doc', 'post_status' => 'draft' ), $chem, array() );
$add( 302, array( 'post_type' => 'sc_foundation_doc', 'post_title' => 'Second Standard' ), $chem, array() );

// Hub listing: empty until refreshed -> Hub items are never shown.
check( array() === $R::hub_listed(), 'no Hub listing before the first refresh' );
$GLOBALS['fx']['rest'] = array(
	'/sc-research/v1/articles' => array( 200, array( 'items' => array(
		array( 'slug' => 'soil-trial', 'version' => '1.0.0' ),
		array( 'slug' => 'unlisted-one', 'version' => '1.0.0' ),
		array( 'slug' => 'withdrawn-one', 'version' => '1.0.0' ),
		array( 'slug' => 'Bad_Slug', 'version' => '1.0.0' ),
		array( 'slug' => 'river-study', 'version' => '2.0.0' ),
		array( 'slug' => 'third-study', 'version' => '1.0.0' ),
	) ) ),
	'/sc-research/v1/articles/soil-trial' => array( 200, array( 'slug' => 'soil-trial', 'listed' => true, 'title' => 'Soil <b>trial</b>', 'area' => array( 'title' => 'Soil Systems' ) ) ),
	'/sc-research/v1/articles/unlisted-one' => array( 200, array( 'slug' => 'unlisted-one', 'listed' => false, 'title' => 'Unlisted' ) ),
	'/sc-research/v1/articles/withdrawn-one' => array( 410, array( 'code' => 'withdrawn' ) ),
	'/sc-research/v1/articles/river-study' => array( 200, array( 'slug' => 'river-study', 'listed' => true, 'title' => 'River study', 'area' => array( 'title' => '' ) ) ),
	'/sc-research/v1/articles/third-study' => array( 200, array( 'slug' => 'third-study', 'listed' => true, 'title' => 'Third study' ) ),
);
$res = $R::refresh_hub_listing();
$listed = $R::hub_listed();
check( 'refreshed' === $res['state'] && array( 'soil-trial', 'river-study', 'third-study' ) === array_keys( $listed ), 'refresh keeps only listed articles: ' . implode( ',', array_keys( $listed ) ) );
check( 'https://example.test/research-hub/?article=soil-trial' === $listed['soil-trial']['url'] && 'Soil trial' === $listed['soil-trial']['title'], 'Hub URL is the bridge canonical; title is plain text' );
check( false === $GLOBALS['fx']['autoload'][ $R::HUB_OPTION ], 'Hub listing option is not autoloaded' );
check( ! in_array( '/sc-research/v1/articles/Bad_Slug', $GLOBALS['fx']['rest_calls'], true ), 'invalid slugs are never requested' );

// An outage keeps the previous listing (and it expires after HUB_MAX_AGE).
$GLOBALS['fx']['rest']['/sc-research/v1/articles'] = array( 503, array() );
check( 'hub_unavailable' === $R::refresh_hub_listing()['state'] && 3 === count( $R::hub_listed() ), 'outage keeps the previous listing' );
$GLOBALS['fx']['options'][ $R::HUB_OPTION ]['checked'] = time() - $R::HUB_MAX_AGE - 1;
check( array() === $R::hub_listed(), 'stale listing is treated as empty (fail closed)' );
$GLOBALS['fx']['options'][ $R::HUB_OPTION ]['checked'] = time();

// Block with publications + resources.
$pubs = array(
	array( 'post_id' => 101, 'score' => .5, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => array( array( 'code' => 'same_series' ) ) ),
	array( 'post_id' => 102, 'score' => .4, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => array( array( 'code' => 'shared_tags', 'tags' => array( 'Nutrient Cycles' ) ) ) ),
	array( 'post_id' => 103, 'score' => .3, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => array( array( 'code' => 'same_field' ) ) ),
);
$text = array( array( 'code' => 'similar_text', 'terms' => array( 'nitrogen' ) ) );
$resources = array(
	array( 'kind' => 'foundation', 'post_id' => 301, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => $text ), // draft
	array( 'kind' => 'foundation', 'post_id' => 300, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => $text ),
	array( 'kind' => 'foundation', 'post_id' => 302, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => $text ), // over the cap of 1
	array( 'kind' => 'research_article', 'post_id' => 0, 'slug' => 'gone-now', 'version' => '1.0.0', 'reasons' => $text ), // not listed
	array( 'kind' => 'research_article', 'post_id' => 0, 'slug' => 'river-study', 'version' => '1.0.0', 'reasons' => $text ), // version changed -> no true reason
	array( 'kind' => 'research_article', 'post_id' => 0, 'slug' => 'soil-trial', 'version' => '1.0.0', 'reasons' => $text ),
	array( 'kind' => 'research_article', 'post_id' => 0, 'slug' => 'third-study', 'version' => '1.0.0', 'reasons' => $text ),
	array( 'kind' => 'research_article', 'post_id' => 0, 'slug' => 'soil-trial', 'version' => '1.0.0', 'reasons' => $text ), // duplicate URL
);
$GLOBALS['fx']['meta'][100][ $R::CACHE_META ] = array(
	'v' => 1, 'fetched' => time(), 'seed_modified' => '2026-05-01 00:00:00', 'seed_catalogue_mtime' => '2026-05-01 00:00:00',
	'items' => array_merge( array( $resources[0] ), $pubs, array_slice( $resources, 1 ) ),
);
$items = $R::items_for_post( 100 );
$kinds = array_map( static function ( $i ) { return $i['kind'] ?? 'publication'; }, $items );
check( array( 'publication', 'publication', 'publication', 'foundation', 'research_article', 'research_article' ) === $kinds, 'publications first, then verified resources within caps: ' . implode( ',', $kinds ) );
check( 300 === $items[3]['post_id'] && 'Foundation document' === $items[3]['label'], 'foundation revalidated in WordPress and labelled' );
check( 'https://example.test/research-hub/?article=soil-trial' === $items[4]['url'] && 'https://example.test/research-hub/?article=third-study' === $items[5]['url'], 'only listed Hub articles, deduplicated, at their canonical URLs' );
check( 'Research Hub article · Soil Systems' === $items[4]['label'] && 'Research Hub article' === $items[5]['label'], 'Hub items labelled with their research area' );
check( 3 === $R::publication_count( $items ), 'resources never count toward the minimum' );

$html = $R::render( 100, $items );
check( 1 === substr_count( $html, 'Related research resources' ) && 2 === substr_count( $html, '<ul' ) && 6 === substr_count( $html, '<li ' ), 'resources render as a second, labelled list' );
check( strpos( $html, 'Related publications' ) < strpos( $html, 'Related research resources' ), 'publications list comes first' );
check( false !== strpos( $html, 'aria-labelledby="sc-related-publications-100-resources"' ), 'resource list is labelled by its heading' );
check( false === strpos( $html, '<b>' ), 'no markup from Hub titles' );

// Without the resource flag the block is exactly the publications-only block.
$only = $R::render( 100, array_values( array_filter( $items, static function ( $i ) { return ! isset( $i['kind'] ); } ) ) );
check( false === strpos( $only, 'resources' ) && 3 === substr_count( $only, '<li ' ), 'publications-only block has no resource markup' );
check( '' === $R::render( 100, array_merge( array_slice( $items, 0, 2 ), array_slice( $items, 3 ) ) ), 'fewer than 3 publications: no block, even with resources' );

// Fewer than one publication in cache -> nothing, even if resources are cached.
$GLOBALS['fx']['meta'][102][ $R::CACHE_META ] = array( 'v' => 1, 'fetched' => time(), 'seed_modified' => '2026-05-01 00:00:00', 'seed_catalogue_mtime' => '2026-05-01 00:00:00', 'items' => array_slice( $resources, 1, 1 ) );
check( array() === $R::items_for_post( 102 ), 'resources alone never form a block' );

// ------------------------------------------------------------------
// Owner decision 3: published, verified knowledge-base guides and protocols only.
// ------------------------------------------------------------------
$GLOBALS['fx']['override']['sc_library_discovery_resource_types'] = 'method,guidance';
$GLOBALS['fx']['override']['sc_library_related_publications_enabled'] = true;
check( array( 'method', 'guidance' ) === $R::enabled_resource_types() && $R::guides_enabled(), 'guide kinds can be enabled' );

$g = $san->invoke( null, array( 'record_id' => 'wordpress:1:sc_support_article:400', 'resource_type' => 'method', 'source_updated_at' => '2026-05-01T00:00:00Z',
	'reasons' => array( array( 'code' => 'same_field' ), array( 'code' => 'similar_text', 'terms' => array( 'sampling' ) ) ) ) );
check( 'method' === $g['kind'] && 400 === $g['post_id'] && array( 'similar_text' ) === array_column( $g['reasons'], 'code' ), 'guide item accepted; field reason dropped' );
check( null === $san->invoke( null, array( 'record_id' => 'wordpress:1:post:101', 'resource_type' => 'guidance', 'reasons' => array() ) )
	&& null === $san->invoke( null, array( 'record_id' => 'wordpress:1:sc_foundation_doc:300', 'resource_type' => 'method', 'reasons' => array() ) )
	&& null === $san->invoke( null, array( 'record_id' => 'wordpress:1:sc_support_article:400', 'reasons' => array() ) ), 'guide labels must match a knowledge-base identifier' );

$type = static function ( $slug ) { return new WP_Term( array( 'term_id' => crc32( $slug ), 'name' => $slug, 'slug' => $slug, 'taxonomy' => 'scfs_article_type' ) ); };
$verified = array( '_scfs_content_lifecycle' => 'published', '_scfs_content_verification_state' => 'verified', '_scfs_content_last_verified_at' => '2026-11-20',
	'_scfs_content_next_review_at' => '2099-01-01', '_scfs_integrity_state' => 'ready' );
$guide = static function ( $id, $title, array $types, array $meta = array(), array $post = array() ) use ( $type, $verified ) {
	$GLOBALS['fx']['posts'][ $id ] = new WP_Post( array_merge( array( 'ID' => $id, 'post_type' => 'sc_support_article', 'post_name' => 'support/guides/g' . $id, 'post_title' => $title ), $post ) );
	$GLOBALS['fx']['terms'][ $id ] = array( 'scfs_article_type' => array_map( $type, $types ), 'post_tag' => array() );
	$GLOBALS['fx']['meta'][ $id ]  = array_merge( $verified, $meta );
};
$guide( 400, 'Soil Sampling Protocol', array( 'research-protocol' ) );
$guide( 401, 'Running Soil Notebooks', array( 'how-to', 'troubleshooting' ) );
$guide( 402, 'Legacy Soil Guide', array( 'how-to' ), array( '_scfs_content_lifecycle' => 'review' ) );
$guide( 403, 'Unverified Protocol', array( 'research-protocol' ), array( '_scfs_content_verification_state' => 'not_verified' ) );
$guide( 404, 'Retyped Guide', array( 'how-to' ) ); // cached as a protocol, now a how-to guide
$guide( 405, 'Second Protocol', array( 'research-protocol' ) ); // over the cap of 1
$guide( 406, 'Overdue Protocol', array( 'research-protocol' ), array( '_scfs_content_next_review_at' => '2020-01-01' ) );
$guide( 407, 'Superseded Protocol', array( 'research-protocol' ), array( '_scfs_content_superseded_by_id' => 999 ) );
$guide( 408, 'Blocked Protocol', array( 'research-protocol' ), array( '_scfs_integrity_state' => 'blocked' ) );
$guide( 409, 'Soil FAQ', array( 'faq', 'troubleshooting' ) );
$guide( 410, 'Undated Verification', array( 'how-to' ), array( '_scfs_content_last_verified_at' => '' ) );
$guide( 411, 'Noindex Guide', array( 'how-to' ), array( 'rank_math_robots' => array( 'noindex' ) ) );
$guide( 412, 'Draft Protocol', array( 'research-protocol' ), array(), array( 'post_status' => 'draft' ) );

check( 'method' === $R::support_guide_kind( get_post( 400 ) ) && 'guidance' === $R::support_guide_kind( get_post( 401 ) ), 'protocol is a method; how-to is guidance' );
$why = array();
foreach ( array( 402, 403, 406, 407, 408, 409, 410 ) as $id ) {
	$why[ $id ] = $R::support_guide_problem( $R::support_guide_record( get_post( $id ) ) );
}
check( array( 402 => 'guide_not_published_lifecycle', 403 => 'guide_not_verified', 406 => 'guide_review_overdue', 407 => 'guide_superseded',
	408 => 'guide_integrity', 409 => 'guide_type_not_research', 410 => 'guide_not_verified' ) === $why, 'each governance safeguard excludes: ' . wp_json_encode_stub( $why ) );
check( null === $R::support_guide_kind( get_post( 412 ) ), 'unpublished guide is never eligible' );
$rec = $R::support_guide_record( get_post( 400 ) );
check( 'sc-library-support-guide/1.0' === $rec['schema'] && false === $rec['superseded'] && array( 'research-protocol' ) === $rec['article_types'] && 'method' === $rec['kind'], 'catalogue record carries the governance facts' );

$gtext = array( array( 'code' => 'similar_text', 'terms' => array( 'sampling' ) ) );
$gitem = static function ( $kind, $id ) use ( $gtext ) { return array( 'kind' => $kind, 'post_id' => $id, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => $gtext ); };
$gpubs = array_map( static function ( $id ) { return array( 'post_id' => $id, 'score' => .3, 'catalogue_mtime' => '2026-05-01 00:00:00', 'reasons' => array( array( 'code' => 'same_field' ) ) ); }, array( 100, 101, 107 ) );
$GLOBALS['fx']['meta'][103][ $R::CACHE_META ] = array(
	'v' => 1, 'fetched' => time(), 'seed_modified' => '2026-05-01 00:00:00', 'seed_catalogue_mtime' => '2026-05-01 00:00:00',
	'items' => array_merge( $gpubs, array( $gitem( 'method', 403 ), $gitem( 'method', 404 ), $gitem( 'guidance', 402 ), $gitem( 'method', 400 ), $gitem( 'method', 405 ),
		$gitem( 'guidance', 411 ), $gitem( 'guidance', 401 ), $resources[1] ) ),
);
$items = $R::items_for_post( 103 );
$res   = array_values( array_filter( $items, static function ( $i ) { return isset( $i['kind'] ); } ) );
check( array( 400, 401 ) === array_column( $res, 'post_id' ), 'only live-verified guides within caps; foundation off by flag: ' . implode( ',', array_column( $res, 'post_id' ) ) );
check( array( 'Research protocol', 'Technical guidance' ) === array_column( $res, 'label' ), 'protocols and guidance labelled distinctly' );
check( 'https://example.test/support/guides/g400/' === $res[0]['url'], 'guide links to its live permalink' );
$html = $R::render( 103, $items );
check( 3 === $R::publication_count( $items ) && false !== strpos( $html, 'sc-related-publications__item--method' ) && false !== strpos( $html, '>Research protocol<' ) && false !== strpos( $html, '>Technical guidance<' ), 'guides render in the resources list with their type' );

// Catalogue sweep: only eligible guides reach the catalogue (legacy and unverified stay out of search too).
$dry = $R::sweep_support_guides( false );
check( false === $dry['applied'] && 4 === $dry['eligible'] && array( 'method' => 2, 'guidance' => 2 ) === $dry['by_kind'] && array() === SC_Library_Python_Backend::$synced, 'dry run reports and changes nothing: ' . wp_json_encode_stub( $dry ) );
check( 1 === $dry['excluded']['guide_not_published_lifecycle'] && 2 === $dry['excluded']['guide_not_verified'] && 1 === $dry['excluded']['not_public'], 'dry run counts exclusions by reason' );
$GLOBALS['fx']['options'][ $R::GUIDE_OPTION ] = array( 'v' => 1, 'ids' => array( 402, 400 ), 'swept_gmt' => '2026-06-01 00:00:00' );
SC_Library_Python_Backend::$fail = array( 405 );
$run = $R::sweep_support_guides( true );
check( array( array( 401, 404, 405 ) ) === SC_Library_Python_Backend::$synced, 'upserts new eligible guides only (unchanged ones skipped): ' . wp_json_encode_stub( SC_Library_Python_Backend::$synced ) );
check( array( 'DELETE /v1/records/wordpress:1:sc_support_article:402' ) === SC_Library_Python_Backend::$deleted, 'guide that stopped qualifying is removed from the catalogue' );
check( array( 400, 401, 404 ) === $GLOBALS['fx']['options'][ $R::GUIDE_OPTION ]['ids'] && '2026-06-01 00:00:00' === $GLOBALS['fx']['options'][ $R::GUIDE_OPTION ]['swept_gmt'] && 1 === $run['failed'], 'failed upsert retried next sweep' );
SC_Library_Python_Backend::$fail = array(); SC_Library_Python_Backend::$synced = array(); SC_Library_Python_Backend::$deleted = array();
$GLOBALS['fx']['override']['sc_library_discovery_resource_types'] = '';
$off = $R::sweep_support_guides( true );
check( 0 === $off['eligible'] && 3 === count( SC_Library_Python_Backend::$deleted ) && array() === $GLOBALS['fx']['options'][ $R::GUIDE_OPTION ]['ids'], 'with the flag removed, a sweep removes every catalogued guide (rollback)' );
$GLOBALS['fx']['scheduled'] = array();
$R::guide_meta_changed( 1, 400, '_scfs_content_verification_state' );
$R::guide_meta_changed( 1, 400, '_edit_lock' );
$R::guide_meta_changed( 1, 100, '_scfs_content_verification_state' );
check( 1 === count( $GLOBALS['fx']['scheduled'] ), 'only governance changes on guides trigger a sweep' );

if ( $failures ) { echo "$failures failure(s)\n"; exit( 1 ); }
echo "all checks passed\n";
