<?php
/**
 * LOCAL DEV ONLY (SC-DISCOVERY-01): when a request carries X-SC-Measure, append
 * "<uri>\t<queries>\t<seconds>\t<tag>" to wp-content/sc-measure.log at shutdown.
 * Never deployed; output is a log file, so page bytes are unaffected.
 */
if ( empty( $_SERVER['HTTP_X_SC_MEASURE'] ) ) { return; }
add_action( 'shutdown', static function () {
	$line = sprintf( "%s\t%d\t%.4f\t%s\n", $_SERVER['REQUEST_URI'] ?? '', get_num_queries(), timer_stop( 0, 4 ), preg_replace( '/[^a-z0-9-]/', '', (string) $_SERVER['HTTP_X_SC_MEASURE'] ) );
	file_put_contents( WP_CONTENT_DIR . '/sc-measure.log', $line, FILE_APPEND | LOCK_EX );
}, PHP_INT_MAX );
