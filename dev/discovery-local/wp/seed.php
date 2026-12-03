<?php
/**
 * Seed a LOCAL WordPress from public WordPress REST exports (posts, categories, tags).
 * Run: wp eval-file /scripts/seed.php   (inside the wpcli container; reads /seed/raw/*.json)
 *
 * Keeps original post IDs, slugs, dates and category/tag assignments so local
 * record IDs (wordpress:1:post:<id>) match the public catalogue. Adds two
 * negative fixtures (password-protected, draft) that must never be recommended.
 */
if ( ! defined( 'ABSPATH' ) ) { exit; }

$raw   = '/seed/raw/';
$cats  = json_decode( file_get_contents( $raw . 'categories.json' ), true );
$tags  = json_decode( file_get_contents( $raw . 'tags.json' ), true );
$posts = json_decode( file_get_contents( $raw . 'posts.json' ), true );

wp_defer_term_counting( true );
wp_suspend_cache_invalidation( true );
remove_all_actions( 'save_post' );
remove_all_actions( 'transition_post_status' );

// Categories: parents first so the hierarchy is preserved.
$cat_map = array();
$pending = $cats;
$guard   = 0;
while ( $pending && $guard++ < 10 ) {
	$next = array();
	foreach ( $pending as $c ) {
		if ( $c['parent'] && ! isset( $cat_map[ $c['parent'] ] ) ) { $next[] = $c; continue; }
		$existing = get_term_by( 'slug', $c['slug'], 'category' );
		$name     = html_entity_decode( $c['name'], ENT_QUOTES | ENT_HTML5, 'UTF-8' );
		$args     = array( 'slug' => $c['slug'], 'parent' => $c['parent'] ? $cat_map[ $c['parent'] ] : 0 );
		$id       = $existing ? $existing->term_id : wp_insert_term( $name, 'category', $args )['term_id'];
		$cat_map[ $c['id'] ] = (int) $id;
	}
	$pending = $next;
}

$tag_names = array();
foreach ( $tags as $t ) { $tag_names[ $t['id'] ] = html_entity_decode( $t['name'], ENT_QUOTES | ENT_HTML5, 'UTF-8' ); }

$n = 0;
foreach ( $posts as $p ) {
	if ( get_post( (int) $p['id'] ) ) { continue; }
	$id = wp_insert_post( array(
		'import_id'         => (int) $p['id'],
		'post_type'         => 'post',
		'post_status'       => 'publish',
		'post_name'         => $p['slug'],
		'post_title'        => html_entity_decode( $p['title']['rendered'], ENT_QUOTES | ENT_HTML5, 'UTF-8' ),
		'post_content'      => $p['content']['rendered'],
		'post_excerpt'      => trim( wp_strip_all_tags( $p['excerpt']['rendered'] ) ),
		'post_date_gmt'     => $p['date_gmt'],
		'post_date'         => $p['date_gmt'],
		'post_modified_gmt' => $p['modified_gmt'],
		'post_modified'     => $p['modified_gmt'],
		'post_author'       => 1,
		'post_category'     => array_values( array_filter( array_map( static function ( $c ) use ( $cat_map ) { return $cat_map[ $c ] ?? 0; }, $p['categories'] ) ) ),
		'tags_input'        => array_values( array_filter( array_map( static function ( $t ) use ( $tag_names ) { return $tag_names[ $t ] ?? ''; }, $p['tags'] ) ) ),
	), true );
	if ( is_wp_error( $id ) ) { WP_CLI::warning( $p['id'] . ': ' . $id->get_error_message() ); continue; }
	if ( (int) $id !== (int) $p['id'] ) { WP_CLI::warning( "id mismatch {$p['id']} -> {$id}" ); }
	if ( ++$n % 250 === 0 ) { WP_CLI::log( "posts: {$n}" ); }
}

// Negative fixtures (high IDs, same topic as a Chemistry article).
$soil = get_post( 8661 );
if ( $soil && ! get_post( 990001 ) ) {
	wp_insert_post( array( 'import_id' => 990001, 'post_status' => 'publish', 'post_password' => 'local-fixture',
		'post_title' => 'Fixture: protected soil chemistry note', 'post_content' => $soil->post_content,
		'post_category' => wp_get_post_categories( 8661 ), 'tags_input' => wp_get_post_tags( 8661, array( 'fields' => 'names' ) ) ) );
	wp_insert_post( array( 'import_id' => 990002, 'post_status' => 'draft',
		'post_title' => 'Fixture: draft soil chemistry note', 'post_content' => $soil->post_content,
		'post_category' => wp_get_post_categories( 8661 ), 'tags_input' => wp_get_post_tags( 8661, array( 'fields' => 'names' ) ) ) );
}

wp_suspend_cache_invalidation( false );
wp_defer_term_counting( false );
delete_option( 'category_children' );
_get_term_hierarchy( 'category' );
clean_taxonomy_cache( 'category' );
clean_taxonomy_cache( 'post_tag' );
WP_CLI::success( "seeded {$n} posts, " . count( $cat_map ) . ' categories' );
