<?php
// SC-019 Research Library knowledge graph drawn with the shared research graph runtime: loader contract
// (WordPress stubs; any PHP warning fails). Default off; served only when the vendored runtime matches its lock.
// Usage: php tests/fixture_sc019_shared_graph.php [path/to/sustainable-catalyst-library/] [--expect-tampered]
$plugin = rtrim( $argv[1] ?? __DIR__ . '/../sustainable-catalyst-library', '/' ) . '/';
$expect_tampered = in_array( '--expect-tampered', $argv, true );
set_error_handler( function ( $no, $msg, $file, $line ) { fwrite( STDERR, "FAIL - PHP warning: $msg ($file:$line)\n" ); exit( 1 ); } );
define( 'ABSPATH', __DIR__ . '/' );
define( 'SC_LIBRARY_DIR', $plugin );
define( 'SC_LIBRARY_URL', 'https://example.test/wp-content/plugins/sustainable-catalyst-library/' );
define( 'SC_LIBRARY_VERSION', '0.0.0-test' );
$GLOBALS['fx_options'] = array(); $GLOBALS['fx_filters'] = array(); $GLOBALS['fx_scripts'] = array(); $GLOBALS['fx_styles'] = array(); $GLOBALS['fx_localized'] = array();
function get_option( $k, $d = false ) { return $GLOBALS['fx_options'][ $k ] ?? $d; }
function apply_filters( $hook, $value, ...$args ) { return isset( $GLOBALS['fx_filters'][ $hook ] ) ? $GLOBALS['fx_filters'][ $hook ]( $value ) : $value; }
function wp_enqueue_style( $h, $src = '', $deps = array(), $ver = false ) { $GLOBALS['fx_styles'][ $h ] = array( $src, $deps ); }
function wp_enqueue_script( $h, $src = '', $deps = array(), $ver = false, $footer = false ) { $GLOBALS['fx_scripts'][ $h ] = array( $src, $deps ); }
function wp_localize_script( $h, $name, $data ) { $GLOBALS['fx_localized'][ $h ] = $data; }
function rest_url( $p = '' ) { return 'https://example.test/wp-json/' . $p; }
function esc_url_raw( $u ) { return $u; }
function wp_create_nonce( $a ) { return 'nonce'; }
function current_user_can( $c ) { return false; }
function __( $t, $d = null ) { return $t; }
function home_url( $p = '' ) { return 'https://example.test' . $p; }
require $plugin . 'includes/class-sc-library-knowledge-graph.php';
$fail = function ( $msg ) { fwrite( STDERR, "FAIL - $msg\n" ); exit( 1 ); };
$C = 'SC_Library_Knowledge_Graph';
$run = function () use ( $C ) { $GLOBALS['fx_scripts'] = array(); $GLOBALS['fx_styles'] = array(); $GLOBALS['fx_localized'] = array(); $C::enqueue_assets(); };

if ( $expect_tampered ) {
	$GLOBALS['fx_options']['sc_library_shared_graph_renderer'] = '1';
	$run();
	if ( $C::shared_renderer_verified() || isset( $GLOBALS['fx_scripts']['sc-shared-research-graph-runtime'] ) || $GLOBALS['fx_localized']['sc-library-knowledge-graph']['sharedRenderer'] !== false ) { $fail( 'a modified vendored runtime must never be served' ); }
	if ( ! isset( $GLOBALS['fx_scripts']['sc-library-knowledge-graph'] ) ) { $fail( 'the legacy graph must still load' ); }
	echo "PASS SC-019 Library shared graph: modified runtime refused, legacy graph kept\n";
	exit( 0 );
}

// 1. Default: legacy SVG only, exactly the released assets.
$run();
if ( isset( $GLOBALS['fx_scripts']['sc-shared-research-graph-runtime'] ) || $GLOBALS['fx_scripts']['sc-library-knowledge-graph'][1] !== array() ) { $fail( 'default must load only the legacy graph' ); }
if ( $GLOBALS['fx_localized']['sc-library-knowledge-graph']['sharedRenderer'] !== false ) { $fail( 'sharedRenderer must default to false' ); }
// 2. Option on but filter vetoes.
$GLOBALS['fx_options']['sc_library_shared_graph_renderer'] = '1';
$GLOBALS['fx_filters']['sc_library_shared_graph_renderer_enabled'] = function ( $v ) { return false; };
$run();
if ( isset( $GLOBALS['fx_scripts']['sc-shared-research-graph-runtime'] ) ) { $fail( 'filter must be able to veto' ); }
// 3. Enabled: lock-verified runtime, stylesheet and adapter load before the graph script.
unset( $GLOBALS['fx_filters']['sc_library_shared_graph_renderer_enabled'] );
$run();
if ( ! $C::shared_renderer_verified() ) { $fail( 'vendored runtime must match its lock' ); }
foreach ( array( 'sc-shared-research-graph-runtime', 'sc-library-knowledge-graph-shared-sc019' ) as $h ) { if ( ! isset( $GLOBALS['fx_scripts'][ $h ] ) ) { $fail( "missing script $h" ); } }
if ( ! isset( $GLOBALS['fx_styles']['sc-shared-research-graph-runtime'] ) ) { $fail( 'missing runtime stylesheet' ); }
if ( $GLOBALS['fx_scripts']['sc-library-knowledge-graph'][1] !== array( 'sc-library-knowledge-graph-shared-sc019' ) ) { $fail( 'graph script must load after the adapter' ); }
if ( $GLOBALS['fx_localized']['sc-library-knowledge-graph']['sharedRenderer'] !== true ) { $fail( 'sharedRenderer must be true when enabled' ); }
echo "PASS SC-019 Library shared graph loader: default off, filter veto, lock-verified\n";
