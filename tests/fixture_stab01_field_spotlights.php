<?php
// SC-SEO-STAB-01 regression tests for SC_Library_Field_Spotlights (WordPress stubs; any PHP warning fails).
// Usage: php tests/fixture_stab01_field_spotlights.php [path/to/sustainable-catalyst-library/]
//  1. model() completes partial saved field/panel records instead of reading missing keys
//     (previously ~2,240 "Undefined array key" warnings per hour in production).
//  2. prime_url_ids() answers a flat link only when WordPress's url_to_postid() would give the same post,
//     and leaves every ambiguous link to url_to_postid().
//  3. The Publications directory and Research Graph decorator use the shared bulk resolver.
$plugin = rtrim( $argv[1] ?? __DIR__ . '/../sustainable-catalyst-library', '/' ) . '/';
define( 'ABSPATH', __DIR__ . '/' );
define( 'SC_LIBRARY_DIR', $plugin );
define( 'MINUTE_IN_SECONDS', 60 );
define( 'HOUR_IN_SECONDS', 3600 );
define( 'DAY_IN_SECONDS', 86400 );

$GLOBALS['fx_options'] = array();
$GLOBALS['fx_filters'] = array();
$GLOBALS['fx_url_to_postid_calls'] = 0;
function get_option( $k, $d = false ) { return $GLOBALS['fx_options'][ $k ] ?? $d; }
function get_transient( $k ) { return false; }
function set_transient( $k, $v, $t = 0 ) { return true; }
function delete_transient( $k ) { return true; }
function apply_filters( $hook, $value, ...$args ) { return $value; }
function add_action( ...$a ) { return true; }
function add_filter( ...$a ) { return true; }
function add_shortcode( ...$a ) { return true; }
function has_filter( $hook ) { return ! empty( $GLOBALS['fx_filters'][ $hook ] ); }
function absint( $v ) { return abs( (int) $v ); }
function sanitize_title( $v ) { return strtolower( trim( preg_replace( '/[^A-Za-z0-9]+/', '-', (string) $v ), '-' ) ); }
function sanitize_key( $v ) { return strtolower( preg_replace( '/[^a-z0-9_\-]/i', '', (string) $v ) ); }
function home_url( $p = '' ) { return 'https://example.test' . ( $p ?: '/' ); }
function wp_parse_url( $u, $c = -1 ) { return parse_url( $u, $c ); }
function esc_url_raw( $u ) { return (string) $u; }
function get_post_types( $a = array(), $o = 'names' ) { return array( (object) array( 'name' => 'post', 'query_var' => false ), (object) array( 'name' => 'page', 'query_var' => false ) ); }
function url_to_postid( $u ) { $GLOBALS['fx_url_to_postid_calls']++; return 0; }
function __( $t, $d = null ) { return $t; }

final class SC_Library_Publications {
    public static function article_map_registry(): array {
        $file = SC_LIBRARY_DIR . 'includes/data/publications-article-map-registry-v431.php';
        $maps = is_readable( $file ) ? include $file : array();
        return is_array( $maps ) ? $maps : array();
    }
}
final class WP { public $public_query_vars = array( 'm', 'p', 'name', 'page', 'pagename', 's' ); }
final class FixtureRewrite {
    public $use_verbose_page_rules = true;
    public function wp_rewrite_rules() {
        return array(
            'robots\.txt$' => 'index.php?robots=1',
            '(.?.+?)(?:/([0-9]+))?/?$' => 'index.php?pagename=$matches[1]&page=$matches[2]',
            '([^/]+)(?:/([0-9]+))?/?$' => 'index.php?name=$matches[1]&page=$matches[2]',
        );
    }
}
final class FixtureDb {
    public $posts = 'wp_posts';
    public $last_error = '';
    public $queries = 0;
    public $rows = array();
    public function prepare( $sql, $args ) { return array( $sql, $args ); }
    public function get_results( $q ) {
        $this->queries++;
        list( , $slugs ) = $q;
        return array_values( array_filter( $this->rows, fn( $r ) => in_array( $r->post_name, $slugs, true ) && in_array( $r->post_type, array( 'post', 'page', 'attachment' ), true ) ) );
    }
}
$GLOBALS['wp'] = new WP();
$GLOBALS['wp_rewrite'] = new FixtureRewrite();
$GLOBALS['wpdb'] = new FixtureDb();

$warnings = array();
set_error_handler( function ( $no, $msg, $f, $line ) use ( &$warnings ) { $warnings[] = "$msg (" . basename( $f ) . ":$line)"; return true; } );
require_once $plugin . 'includes/class-sc-library-field-spotlights.php';

$pass = 0; $fail = 0;
function check( $cond, $label ) { global $pass, $fail; if ( $cond ) { $pass++; echo "PASS $label\n"; } else { $fail++; echo "FAIL $label\n"; } }

// ---- 1. model() with partial saved records (the production shape that produced the warnings)
$defs = SC_Library_Field_Spotlights::field_definitions();
$series = SC_Library_Field_Spotlights::series_registry();
check( count( $defs ) >= 14 && count( $series ) > 0, 'field definitions and Article Map registry load (' . count( $defs ) . ' fields, ' . count( $series ) . ' maps)' );
$first_field = array_key_first( $defs );
$first_panel = array_key_first( $series );
$GLOBALS['fx_options'][ SC_Library_Field_Spotlights::SETTINGS_OPTION ] = array(
    'fields' => array( $first_field => array( 'order' => 1, 'visible' => 1 ) ),       // no title/description
    'panels' => array( $first_panel => array( 'order' => 2, 'visible' => 1 ) ),        // no title/hero_* keys
);
$GLOBALS['fx_options'][ SC_Library_Field_Spotlights::PANEL_CONTENT_OPTION ] = array(
    $first_panel => array( 'hero_description' => 'Saved description only' ),          // content store, partial
);
$fs = ( new ReflectionClass( 'SC_Library_Field_Spotlights' ) )->newInstanceWithoutConstructor();
$warnings = array();
$model = $fs->model();
check( ! $warnings, 'model() with partial saved records raises no PHP warnings' . ( $warnings ? ': ' . $warnings[0] : '' ) );
$field = $model[ $first_field ] ?? array();
check( ( $field['title'] ?? '' ) === (string) $defs[ $first_field ]['title'], 'missing saved field title falls back to the definition title' );
$panel = null;
foreach ( $field['panels'] ?? array() as $p ) { if ( $p['key'] === $first_panel ) { $panel = $p; } }
if ( ! $panel ) { foreach ( $model as $f ) { foreach ( $f['panels'] as $p ) { if ( $p['key'] === $first_panel ) { $panel = $p; } } } }
check( $panel && $panel['hero']['title'] === (string) $series[ $first_panel ]['title'], 'missing hero_title falls back to the Article Map title' );
check( $panel && $panel['hero']['cta'] === 'Explore Article Map', 'missing hero_cta falls back to the general CTA' );
check( $panel && $panel['hero']['description'] === 'Saved description only', 'saved hero_description is kept' );
check( $panel && $panel['title'] === (string) $series[ $first_panel ]['title'], 'missing panel title falls back to the canonical title' );

// ---- 2. Bulk resolver equivalence rules
$row = fn( $id, $slug, $type, $status = 'publish', $parent = 0 ) => (object) array( 'ID' => $id, 'post_name' => $slug, 'post_type' => $type, 'post_status' => $status, 'post_parent' => $parent );
$GLOBALS['wpdb']->rows = array(
    $row( 10, 'unique-article', 'post' ),
    $row( 11, 'article-with-image', 'post' ), $row( 12, 'article-with-image', 'attachment', 'inherit', 11 ),
    $row( 20, 'about', 'page' ),
    $row( 21, 'clash', 'post' ), $row( 22, 'clash', 'page' ),
    $row( 30, 'draft-only', 'post', 'draft' ),
    $row( 40, 'front', 'page' ),
    $row( 50, 'child-page', 'page', 'publish', 20 ),
);
$GLOBALS['fx_options']['permalink_structure'] = '/%postname%/';
$GLOBALS['fx_options']['page_on_front'] = 40;
$GLOBALS['fx_options']['page_for_posts'] = 0;
$u = fn( $p ) => 'https://example.test/' . $p;
$urls = array( $u( 'unique-article/' ), $u( 'article-with-image/' ), $u( 'about/' ), $u( 'clash/' ), $u( 'draft-only/' ), $u( 'front/' ), $u( 'about/child-page/' ), $u( 'missing-slug/' ), 'https://other.test/unique-article/', $u( 'unique-article/?x=1' ) );
$warnings = array();
SC_Library_Field_Spotlights::prime_url_ids( $urls );
$r = fn( $p ) => SC_Library_Field_Spotlights::primed_url_id( $u( $p ) );
check( 1 === $GLOBALS['wpdb']->queries, 'one query resolves the whole batch' );
check( 10 === $r( 'unique-article/' ), 'unique published post resolves to its ID' );
check( 11 === $r( 'article-with-image/' ), 'image attached under the same slug does not block the post (as get_page_by_path)' );
check( 20 === $r( 'about/' ), 'top-level published page resolves' );
check( null === $r( 'clash/' ), 'post and page sharing a slug fall back to url_to_postid()' );
check( null === $r( 'draft-only/' ), 'unpublished record falls back to url_to_postid()' );
check( null === $r( 'front/' ), 'front page falls back to url_to_postid()' );
check( null === $r( 'about/child-page/' ), 'nested path falls back to url_to_postid()' );
check( 0 === $r( 'missing-slug/' ), 'slug with no record resolves to 0 (url_to_postid() also returns 0)' );
check( null === SC_Library_Field_Spotlights::primed_url_id( 'https://other.test/unique-article/' ), 'other host is not answered' );
check( null === $r( 'unique-article/?x=1' ), 'URL with a query string is not answered' );
check( ! $warnings, 'resolver raises no PHP warnings' );
$before = $GLOBALS['fx_url_to_postid_calls'];
SC_Library_Field_Spotlights::url_to_post_id( $u( 'unique-article/' ) );
SC_Library_Field_Spotlights::url_to_post_id( $u( 'clash/' ) );
check( 1 === $GLOBALS['fx_url_to_postid_calls'] - $before, 'url_to_post_id() calls url_to_postid() only for unanswered links' );

// Guards: any change to core routing disables bulk answers entirely.
$GLOBALS['fx_filters']['url_to_postid'] = true;
SC_Library_Field_Spotlights::prime_url_ids( array( $u( 'about/?guard' ) ) );
$q = $GLOBALS['wpdb']->queries;
SC_Library_Field_Spotlights::prime_url_ids( array( $u( 'new-slug-a/' ) ) );
check( null === SC_Library_Field_Spotlights::primed_url_id( $u( 'new-slug-a/' ) ) && $q === $GLOBALS['wpdb']->queries, 'a url_to_postid filter disables the resolver' );
unset( $GLOBALS['fx_filters']['url_to_postid'] );
$GLOBALS['fx_options']['permalink_structure'] = '/%year%/%postname%/';
SC_Library_Field_Spotlights::prime_url_ids( array( $u( 'new-slug-b/' ) ) );
check( null === SC_Library_Field_Spotlights::primed_url_id( $u( 'new-slug-b/' ) ), 'a different permalink structure disables the resolver' );

// ---- 3. Callers use the shared resolver (source checks)
$dir = file_get_contents( $plugin . 'includes/class-sc-library-publications-directory.php' );
$graph = file_get_contents( $plugin . 'includes/class-sc-library-publications-research-graph.php' );
$spot = file_get_contents( $plugin . 'includes/class-sc-library-field-spotlights.php' );
check( false !== strpos( $dir, 'SC_Library_Field_Spotlights::prime_url_ids(' ) && false !== strpos( $dir, 'get_permalink( $post ) === $url' ), 'directory primes links in bulk and still verifies the exact permalink' );
check( false !== strpos( $graph, 'SC_Library_Field_Spotlights::url_to_post_id(' ) && false !== strpos( $graph, 'prime_source_posts(' ), 'Research Graph decorator uses the bulk resolver' );
check( false !== strpos( $spot, '$this->prime_public_sources( $fields );' ), 'public model primes hero/article sources before enrichment' );
check( false !== strpos( $spot, "array_merge( array( 'title' => '', 'description' => '' ), \$saved_field )" ) && false !== strpos( $spot, "array_merge( array( 'title' => '', 'hero_title' => '', 'hero_description' => '', 'hero_cta' => '' ), \$saved_panel )" ), 'saved field/panel records are schema-completed before optional keys are read' );

echo "\n$pass passed, $fail failed\n";
exit( $fail ? 1 : 0 );
