<?php
/**
 * SC-DISCOVERY-01 R3: seed the PUBLIC foundation documents into a LOCAL WordPress.
 * Run: wp eval-file /scripts/seed-foundations.php   (reads /seed/foundation-docs-raw.json, a public REST export:
 *   /wp-json/wp/v2/sc_foundation_doc?per_page=20&_fields=id,slug,link,title,status,content,excerpt,date_gmt,modified_gmt,tags)
 * Keeps original IDs and slugs so local record IDs (wordpress:1:sc_foundation_doc:<id>) match the public catalogue.
 */
if ( ! defined( 'ABSPATH' ) ) { exit; }
$docs = json_decode( (string) file_get_contents( '/seed/foundation-docs-raw.json' ), true );
if ( ! is_array( $docs ) ) { WP_CLI::error( 'missing /seed/foundation-docs-raw.json' ); }
remove_all_actions( 'save_post' );
remove_all_actions( 'transition_post_status' );
$made = 0;
foreach ( $docs as $d ) {
	if ( get_post( (int) $d['id'] ) ) { continue; }
	$id = wp_insert_post( array(
		'import_id'     => (int) $d['id'],
		'post_type'     => 'sc_foundation_doc',
		'post_status'   => 'publish' === $d['status'] ? 'publish' : 'draft',
		'post_name'     => $d['slug'],
		'post_title'    => html_entity_decode( $d['title']['rendered'], ENT_QUOTES | ENT_HTML5, 'UTF-8' ),
		'post_content'  => $d['content']['rendered'],
		'post_excerpt'  => wp_strip_all_tags( $d['excerpt']['rendered'] ),
		'post_date_gmt' => $d['date_gmt'],
		'post_date'     => get_date_from_gmt( $d['date_gmt'] ),
	), true );
	if ( is_wp_error( $id ) ) { WP_CLI::warning( $id->get_error_message() ); continue; }
	global $wpdb;
	// Governance hooks may hold a new document as draft; the local copy mirrors the PUBLIC status.
	$wpdb->update( $wpdb->posts, array( 'post_status' => 'publish' === $d['status'] ? 'publish' : 'draft', 'post_modified_gmt' => $d['modified_gmt'], 'post_modified' => get_date_from_gmt( $d['modified_gmt'] ) ), array( 'ID' => $id ) );
	clean_post_cache( $id );
	$made++;
}
WP_CLI::success( "foundation documents created: $made" );
