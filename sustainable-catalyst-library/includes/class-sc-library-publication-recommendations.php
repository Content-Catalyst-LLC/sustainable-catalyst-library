<?php
/**
 * SC-DISCOVERY-01 R1: explained related publications.
 *
 * WordPress side of the Library recommendation capability. The Library Python
 * backend (`/v1/recommendations/related/{record_id}`) computes candidates and
 * reasons from the public catalogue; this class only:
 *
 *  - fetches candidates off the request path (WP-Cron), caching them per post;
 *  - revalidates every candidate against live WordPress state on render
 *    (published, public, unprotected, not noindex, current permalink and title);
 *  - re-verifies every displayed reason against live WordPress taxonomy;
 *  - renders a small server-side block that is identical for every visitor.
 *
 * Nothing here reads or stores visitor data, sets cookies, adds scripts or
 * changes canonical, robots, title, meta or structured data. With the feature
 * flag off, output is byte-identical to the previous release.
 *
 * Flags (wp-config.php):
 *   define( 'SC_LIBRARY_RELATED_PUBLICATIONS', true );                  // master switch (default off)
 *   define( 'SC_LIBRARY_RELATED_PUBLICATIONS_FIELDS', 'natural-science' ); // canary allow-list of field slugs, or '*'
 *
 * @package Sustainable_Catalyst_Library
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

final class SC_Library_Publication_Recommendations {
	public const VERSION        = '1.0.0';
	public const SCHEMA         = 'sc-library-recommendations/1.0';
	public const CACHE_META     = '_sc_library_related_publications_v1';
	public const CACHE_TTL      = 7 * DAY_IN_SECONDS;
	public const REFRESH_AFTER  = DAY_IN_SECONDS;
	public const FETCH_HOOK     = 'sc_library_related_publications_fetch';
	public const PREFILL_HOOK   = 'sc_library_related_publications_prefill';
	public const PREFILL_BATCH  = 40;
	public const LIMIT          = 6;
	public const MIN_ITEMS      = 3;
	public const FETCH_TIMEOUT  = 4;
	public const STYLE_HANDLE   = 'sc-library-related-publications';
	private const REASON_CODES  = array( 'shared_tags', 'same_series', 'same_field', 'similar_text' );

	/** @var array<int,array<string,mixed>> */
	private static $taxonomy_cache = array();

	/** @var array<string,array<int,array<string,mixed>>> per-request memo of verified items */
	private static $items_memo = array();

	public function __construct() {
		add_action( self::FETCH_HOOK, array( __CLASS__, 'fetch_and_cache' ) );
		add_action( self::PREFILL_HOOK, array( __CLASS__, 'prefill' ) );
		add_action( 'init', array( __CLASS__, 'sync_schedule' ) );
		add_shortcode( 'sc_related_publications', array( __CLASS__, 'shortcode' ) );
		if ( self::enabled() ) {
			add_filter( 'the_content', array( __CLASS__, 'append_to_content' ), 99 );
			add_action( 'wp_enqueue_scripts', array( __CLASS__, 'enqueue_inline_style' ), 30 );
		}
		if ( defined( 'WP_CLI' ) && WP_CLI && class_exists( 'WP_CLI' ) ) {
			WP_CLI::add_command( 'sc-library related-publications', 'SC_Library_Publication_Recommendations_CLI' );
		}
	}

	// ------------------------------------------------------------------
	// Flags
	// ------------------------------------------------------------------

	public static function enabled(): bool {
		$enabled = defined( 'SC_LIBRARY_RELATED_PUBLICATIONS' ) && true === SC_LIBRARY_RELATED_PUBLICATIONS;
		return (bool) apply_filters( 'sc_library_related_publications_enabled', $enabled );
	}

	/** @return string[]|null null = every field */
	public static function allowed_fields(): ?array {
		$raw = defined( 'SC_LIBRARY_RELATED_PUBLICATIONS_FIELDS' ) ? (string) SC_LIBRARY_RELATED_PUBLICATIONS_FIELDS : '';
		$raw = (string) apply_filters( 'sc_library_related_publications_fields', $raw );
		if ( '*' === trim( $raw ) ) {
			return null;
		}
		$fields = array_values( array_filter( array_map( 'sanitize_title', explode( ',', $raw ) ) ) );
		return $fields; // empty array = no field enabled (safe default)
	}

	public static function field_allowed( int $post_id ): bool {
		$allowed = self::allowed_fields();
		if ( null === $allowed ) {
			return true;
		}
		$taxonomy = self::taxonomy( $post_id );
		return '' !== $taxonomy['field_slug'] && in_array( $taxonomy['field_slug'], $allowed, true );
	}

	public static function sync_schedule(): void {
		$scheduled = wp_next_scheduled( self::PREFILL_HOOK );
		if ( self::enabled() && ! $scheduled ) {
			wp_schedule_event( time() + MINUTE_IN_SECONDS, 'hourly', self::PREFILL_HOOK );
		} elseif ( ! self::enabled() && $scheduled ) {
			wp_clear_scheduled_hook( self::PREFILL_HOOK );
		}
	}

	// ------------------------------------------------------------------
	// Taxonomy (WordPress categories are the authority for field / series)
	// ------------------------------------------------------------------

	/**
	 * Field = top-level category; series = the post's assigned category.
	 *
	 * @return array{field:string,field_slug:string,series:string,series_slug:string,series_id:int,path:string[]}
	 */
	public static function taxonomy( int $post_id ): array {
		if ( isset( self::$taxonomy_cache[ $post_id ] ) ) {
			return self::$taxonomy_cache[ $post_id ];
		}
		$empty = array( 'field' => '', 'field_slug' => '', 'series' => '', 'series_slug' => '', 'series_id' => 0, 'path' => array() );
		$terms = get_the_terms( $post_id, 'category' );
		if ( is_wp_error( $terms ) || ! $terms ) {
			return self::$taxonomy_cache[ $post_id ] = $empty;
		}
		usort( $terms, static function ( $a, $b ) { return $a->term_id <=> $b->term_id; } );
		$primary = $terms[0];
		$chain   = array( $primary );
		$guard   = 0;
		while ( $chain[0]->parent && $guard++ < 10 ) {
			$parent = get_term( (int) $chain[0]->parent, 'category' );
			if ( ! $parent instanceof WP_Term ) {
				break;
			}
			array_unshift( $chain, $parent );
		}
		$name = static function ( WP_Term $t ): string {
			return html_entity_decode( (string) $t->name, ENT_QUOTES | ENT_HTML5, 'UTF-8' );
		};
		return self::$taxonomy_cache[ $post_id ] = array(
			'field'       => $name( $chain[0] ),
			'field_slug'  => (string) $chain[0]->slug,
			'series'      => $name( $primary ),
			'series_slug' => (string) $primary->slug,
			'series_id'   => (int) $primary->term_id,
			'path'        => array_map( $name, $chain ),
		);
	}

	/** Load every ancestor category of the given posts in one query (field names). */
	private static function prime_category_ancestors( array $post_ids ): void {
		// Walk parents through the cached hierarchy option (no per-term queries).
		$parent_of = array();
		foreach ( (array) _get_term_hierarchy( 'category' ) as $parent => $children ) {
			foreach ( (array) $children as $child ) {
				$parent_of[ (int) $child ] = (int) $parent;
			}
		}
		$ancestors = array();
		foreach ( $post_ids as $id ) {
			$terms = get_the_terms( (int) $id, 'category' );
			if ( is_array( $terms ) ) {
				foreach ( $terms as $term ) {
					$cursor = (int) $term->term_id;
					$guard  = 0;
					while ( isset( $parent_of[ $cursor ] ) && $guard++ < 10 ) {
						$cursor      = $parent_of[ $cursor ];
						$ancestors[] = $cursor;
					}
				}
			}
		}
		if ( $ancestors ) {
			_prime_term_caches( array_values( array_unique( array_map( 'intval', $ancestors ) ) ), false );
		}
	}

	/** Same normalization as library-backend publication_recommendations.normalize_tag(). */
	public static function normalize_tag( string $value ): string {
		$value = strtolower( html_entity_decode( $value, ENT_QUOTES | ENT_HTML5, 'UTF-8' ) );
		$value = trim( (string) preg_replace( '/[^a-z0-9]+/', ' ', $value ) );
		if ( '' === $value ) {
			return '';
		}
		$words = array_map(
			static function ( string $w ): string {
				$len = strlen( $w );
				if ( $len > 4 && 'ies' === substr( $w, -3 ) ) {
					return substr( $w, 0, -3 ) . 'y';
				}
				if ( $len > 4 && 's' === substr( $w, -1 ) && ! preg_match( '/(ss|is|us|ys|as|os|ics)$/', $w ) ) {
					return substr( $w, 0, -1 );
				}
				return $w;
			},
			preg_split( '/\s+/', $value )
		);
		return implode( ' ', $words );
	}

	/** @return array<string,string> normalized key => current display name */
	private static function tag_map( int $post_id ): array {
		$terms = get_the_terms( $post_id, 'post_tag' );
		$map   = array();
		if ( is_wp_error( $terms ) || ! $terms ) {
			return $map;
		}
		foreach ( $terms as $term ) {
			$display = html_entity_decode( (string) $term->name, ENT_QUOTES | ENT_HTML5, 'UTF-8' );
			$key     = self::normalize_tag( $display );
			if ( '' !== $key && ! isset( $map[ $key ] ) ) {
				$map[ $key ] = $display;
			}
		}
		return $map;
	}

	// ------------------------------------------------------------------
	// Backend fetch (never on the page request path)
	// ------------------------------------------------------------------

	public static function record_id( int $post_id ): string {
		return 'wordpress:' . get_current_blog_id() . ':post:' . $post_id;
	}

	/**
	 * Candidate cache lives in the seed post's own (protected, underscore) meta: WordPress
	 * already loads it with the main query, so reading it costs no extra database query.
	 * Writing meta never touches post_modified, revisions, REST output or SEO fields.
	 *
	 * @return array<string,mixed>|null
	 */
	public static function cached( int $post_id ): ?array {
		$value = get_post_meta( $post_id, self::CACHE_META, true );
		if ( ! is_array( $value ) || ! isset( $value['items'] ) || ! is_array( $value['items'] ) ) {
			return null;
		}
		if ( ( time() - (int) ( $value['fetched'] ?? 0 ) ) > self::CACHE_TTL ) {
			return null; // expired: render nothing until refreshed
		}
		return $value;
	}

	private static function store( int $post_id, array $value ): void {
		update_post_meta( $post_id, self::CACHE_META, $value );
	}

	public static function forget( int $post_id ): void {
		delete_post_meta( $post_id, self::CACHE_META );
	}

	public static function schedule_fetch( int $post_id ): void {
		if ( ! wp_next_scheduled( self::FETCH_HOOK, array( $post_id ) ) ) {
			wp_schedule_single_event( time() + 5, self::FETCH_HOOK, array( $post_id ) );
		}
	}

	/**
	 * Fetch candidates for one post and cache only schema-valid, sanitized data.
	 *
	 * @return array{ok:bool,state:string,items:int}
	 */
	public static function fetch_and_cache( $post_id ): array {
		$post_id = absint( $post_id );
		$post    = get_post( $post_id );
		if ( ! $post instanceof WP_Post || 'post' !== $post->post_type || 'publish' !== $post->post_status ) {
			self::forget( $post_id );
			return array( 'ok' => false, 'state' => 'not_eligible', 'items' => 0 );
		}
		if ( ! class_exists( 'SC_Library_Python_Backend' ) || ! SC_Library_Python_Backend::configured() ) {
			return array( 'ok' => false, 'state' => 'backend_not_configured', 'items' => 0 );
		}
		$url      = SC_Library_Python_Backend::base_url() . '/v1/recommendations/related/' . rawurlencode( self::record_id( $post_id ) );
		$response = wp_remote_get(
			add_query_arg( 'limit', self::LIMIT + 4, $url ),
			array( 'timeout' => self::FETCH_TIMEOUT, 'redirection' => 0, 'headers' => array( 'Accept' => 'application/json' ) )
		);
		if ( is_wp_error( $response ) ) {
			return array( 'ok' => false, 'state' => 'backend_unavailable', 'items' => 0 );
		}
		$code = (int) wp_remote_retrieve_response_code( $response );
		$data = json_decode( (string) wp_remote_retrieve_body( $response ), true );
		if ( 404 === $code ) {
			self::store( $post_id, array( 'v' => 1, 'fetched' => time(), 'state' => 'not_in_catalogue', 'items' => array() ) );
			return array( 'ok' => true, 'state' => 'not_in_catalogue', 'items' => 0 );
		}
		if ( 200 !== $code || ! is_array( $data ) || self::SCHEMA !== ( $data['schema'] ?? '' ) || ! is_array( $data['results'] ?? null ) ) {
			return array( 'ok' => false, 'state' => 'invalid_response', 'items' => 0 );
		}
		$items = array();
		foreach ( $data['results'] as $row ) {
			$item = self::sanitize_backend_item( $row );
			if ( $item ) {
				$items[] = $item;
			}
		}
		self::store(
			$post_id,
			array(
				'v'           => 1,
				'fetched'     => time(),
				'seed_modified' => (string) $post->post_modified_gmt,
				'seed_catalogue_mtime' => self::utc_mysql( (string) ( $data['seed']['source_updated_at'] ?? '' ) ),
				'state'       => (string) ( $data['state'] ?? '' ),
				'scoring'     => sanitize_text_field( (string) ( $data['scoring_version'] ?? '' ) ),
				'fingerprint' => sanitize_text_field( (string) ( $data['catalogue_fingerprint'] ?? '' ) ),
				'items'       => $items,
			)
		);
		return array( 'ok' => true, 'state' => (string) ( $data['state'] ?? '' ), 'items' => count( $items ) );
	}

	/** @return array<string,mixed>|null */
	private static function sanitize_backend_item( $row ): ?array {
		if ( ! is_array( $row ) ) {
			return null;
		}
		if ( ! preg_match( '/^wordpress:\d+:post:(\d+)$/', (string) ( $row['record_id'] ?? '' ), $m ) ) {
			return null;
		}
		$reasons = array();
		foreach ( (array) ( $row['reasons'] ?? array() ) as $reason ) {
			if ( ! is_array( $reason ) || ! in_array( $reason['code'] ?? '', self::REASON_CODES, true ) ) {
				continue;
			}
			$clean = array( 'code' => (string) $reason['code'] );
			if ( 'shared_tags' === $clean['code'] ) {
				$clean['tags'] = array_slice( array_values( array_filter( array_map( 'sanitize_text_field', array_map( 'strval', (array) ( $reason['tags'] ?? array() ) ) ) ) ), 0, 3 );
			} elseif ( 'similar_text' === $clean['code'] ) {
				$clean['terms'] = array_slice( array_values( array_filter( array_map(
					static function ( $t ) {
						$t = strtolower( sanitize_text_field( (string) $t ) );
						return preg_match( '/^[a-z][a-z0-9-]{2,40}$/', $t ) ? $t : '';
					},
					(array) ( $reason['terms'] ?? array() )
				) ) ), 0, 3 );
			}
			$reasons[] = $clean;
		}
		return array(
			'post_id'         => (int) $m[1],
			'score'           => (float) ( $row['score'] ?? 0 ),
			'catalogue_mtime' => self::utc_mysql( (string) ( $row['source_updated_at'] ?? '' ) ),
			'reasons'         => $reasons,
		);
	}

	/** ISO-8601 catalogue timestamp -> 'Y-m-d H:i:s' UTC ('' when unknown). */
	private static function utc_mysql( string $iso ): string {
		$ts = '' !== $iso ? strtotime( $iso ) : false;
		return false === $ts ? '' : gmdate( 'Y-m-d H:i:s', $ts );
	}

	public static function prefill(): array {
		if ( ! self::enabled() ) {
			return array( 'fetched' => 0, 'skipped' => 'disabled' );
		}
		$args = array(
			'post_type'              => 'post',
			'post_status'            => 'publish',
			'posts_per_page'         => 400,
			'fields'                 => 'ids',
			'orderby'                => 'ID',
			'order'                  => 'ASC',
			'no_found_rows'          => true,
			'update_post_meta_cache' => false,
		);
		$allowed = self::allowed_fields();
		if ( is_array( $allowed ) ) {
			if ( ! $allowed ) {
				return array( 'fetched' => 0, 'skipped' => 'no_fields' );
			}
			$roots = array();
			foreach ( $allowed as $slug ) {
				$term = get_term_by( 'slug', $slug, 'category' );
				if ( $term instanceof WP_Term ) {
					$roots[] = (int) $term->term_id;
				}
			}
			if ( ! $roots ) {
				return array( 'fetched' => 0, 'skipped' => 'unknown_fields' );
			}
			$args['category__in'] = array_merge( $roots, ...array_map( static function ( $id ) { return get_term_children( $id, 'category' ); }, $roots ) );
			$args['posts_per_page'] = -1;
		}
		$fetched = 0;
		$failed  = 0;
		foreach ( get_posts( $args ) as $post_id ) {
			$cached = self::cached( (int) $post_id );
			if ( $cached && ( time() - (int) $cached['fetched'] ) < self::REFRESH_AFTER ) {
				continue;
			}
			$result = self::fetch_and_cache( (int) $post_id );
			$result['ok'] ? $fetched++ : $failed++;
			if ( $failed >= 3 && 0 === $fetched ) {
				break; // backend unavailable: try again next run
			}
			if ( $fetched + $failed >= self::PREFILL_BATCH ) {
				break;
			}
		}
		return array( 'fetched' => $fetched, 'failed' => $failed );
	}

	// ------------------------------------------------------------------
	// Render-time revalidation (WordPress is the publication authority)
	// ------------------------------------------------------------------

	private static function publicly_linkable( $post, int $seed_id ): bool {
		if ( ! $post instanceof WP_Post || (int) $post->ID === $seed_id ) {
			return false;
		}
		if ( 'post' !== $post->post_type || 'publish' !== $post->post_status || '' !== (string) $post->post_password ) {
			return false;
		}
		if ( function_exists( 'is_post_publicly_viewable' ) && ! is_post_publicly_viewable( $post ) ) {
			return false;
		}
		$robots = get_post_meta( (int) $post->ID, 'rank_math_robots', true );
		if ( is_array( $robots ) && in_array( 'noindex', $robots, true ) ) {
			return false;
		}
		return '' !== (string) get_permalink( $post );
	}

	/**
	 * Live-verified items for a post. Reusable by any template (article pages
	 * now; the Publications page and Workspace later).
	 *
	 * @return array<int,array<string,mixed>>
	 */
	public static function items_for_post( int $post_id, int $limit = self::LIMIT ): array {
		$memo_key = $post_id . ':' . $limit;
		if ( ! isset( self::$items_memo[ $memo_key ] ) ) {
			self::$items_memo[ $memo_key ] = self::verified_items( $post_id, $limit );
		}
		return self::$items_memo[ $memo_key ];
	}

	/** @return array<int,array<string,mixed>> */
	private static function verified_items( int $post_id, int $limit ): array {
		$cached = self::cached( $post_id );
		$seed   = get_post( $post_id );
		if ( ! $seed instanceof WP_Post ) {
			return array();
		}
		if ( ! $cached ) {
			self::schedule_fetch( $post_id );
			return array();
		}
		if ( ( time() - (int) $cached['fetched'] ) > self::REFRESH_AFTER || (string) ( $cached['seed_modified'] ?? '' ) !== (string) $seed->post_modified_gmt ) {
			self::schedule_fetch( $post_id ); // stale-while-revalidate
		}
		$ids = array_map( static function ( $i ) { return (int) $i['post_id']; }, $cached['items'] );
		if ( ! $ids ) {
			return array();
		}
		_prime_post_caches( $ids, true, true ); // posts, their terms and meta: one query each
		self::prime_category_ancestors( array_merge( array( $post_id ), $ids ) );
		$seed_tax  = self::taxonomy( $post_id );
		$seed_tags = self::tag_map( $post_id );
		$seen      = array();
		$out       = array();
		foreach ( $cached['items'] as $item ) {
			$post = get_post( (int) $item['post_id'] );
			if ( ! self::publicly_linkable( $post, $post_id ) ) {
				continue;
			}
			$url = (string) get_permalink( $post );
			if ( isset( $seen[ $url ] ) ) {
				continue;
			}
			$tax     = self::taxonomy( (int) $post->ID );
			$tags    = self::tag_map( (int) $post->ID );
			$reasons = array();
			foreach ( $item['reasons'] as $reason ) {
				if ( 'shared_tags' === $reason['code'] ) {
					$verified = array();
					foreach ( $reason['tags'] as $tag ) {
						$key = self::normalize_tag( $tag );
						if ( isset( $seed_tags[ $key ], $tags[ $key ] ) ) {
							$verified[] = $tags[ $key ];
						}
					}
					if ( $verified ) {
						$reasons[] = array( 'code' => 'shared_tags', 'tags' => $verified );
					}
				} elseif ( 'same_series' === $reason['code'] ) {
					if ( $seed_tax['series_id'] && $seed_tax['series_id'] === $tax['series_id'] ) {
						$reasons[] = array( 'code' => 'same_series', 'series' => $tax['series'] );
					}
				} elseif ( 'same_field' === $reason['code'] ) {
					if ( '' !== $seed_tax['field_slug'] && $seed_tax['field_slug'] === $tax['field_slug'] && $seed_tax['series_id'] !== $tax['series_id'] ) {
						$reasons[] = array( 'code' => 'same_field', 'field' => $tax['field'] );
					}
				} elseif ( 'similar_text' === $reason['code'] && $reason['terms'] ) {
					// Text reasons were verified by the backend against its catalogue copy; drop them if
					// either article was edited after that copy was indexed, rather than show an unverified claim.
					$other_mtime = (string) ( $item['catalogue_mtime'] ?? '' );
					$seed_mtime  = (string) ( $cached['seed_catalogue_mtime'] ?? '' );
					if ( '' !== $other_mtime && '' !== $seed_mtime
						&& (string) $post->post_modified_gmt <= $other_mtime && (string) $seed->post_modified_gmt <= $seed_mtime ) {
						$reasons[] = array( 'code' => 'similar_text', 'terms' => $reason['terms'] );
					}
				}
			}
			if ( ! $reasons ) {
				continue; // never show a recommendation without a true reason
			}
			$seen[ $url ] = true;
			$out[]        = array(
				'post_id' => (int) $post->ID,
				'title'   => html_entity_decode( wp_strip_all_tags( get_the_title( $post ) ), ENT_QUOTES | ENT_HTML5, 'UTF-8' ),
				'url'     => $url,
				'field'   => $tax['field'],
				'series'  => $tax['series'],
				'reasons' => array_slice( $reasons, 0, 2 ),
			);
			if ( count( $out ) >= $limit ) {
				break;
			}
		}
		return $out;
	}

	// ------------------------------------------------------------------
	// Presentation
	// ------------------------------------------------------------------

	public static function reason_text( array $reason ): string {
		switch ( $reason['code'] ) {
			case 'shared_tags':
				/* translators: %s: comma-separated list of topics */
				return sprintf( __( 'Shares topics: %s', 'sustainable-catalyst-library' ), implode( ', ', $reason['tags'] ) );
			case 'same_series':
				/* translators: %s: series name */
				return sprintf( __( 'Same series: %s', 'sustainable-catalyst-library' ), $reason['series'] );
			case 'same_field':
				/* translators: %s: research field */
				return sprintf( __( 'Same field: %s', 'sustainable-catalyst-library' ), $reason['field'] );
			case 'similar_text':
				/* translators: %s: comma-separated words */
				return sprintf( __( 'Both discuss %s', 'sustainable-catalyst-library' ), implode( ', ', $reason['terms'] ) );
		}
		return '';
	}

	public static function render( int $post_id, array $items ): string {
		if ( count( $items ) < self::MIN_ITEMS ) {
			return '';
		}
		$heading_id = 'sc-related-publications-' . $post_id;
		$html       = '<aside class="sc-related-publications" aria-labelledby="' . esc_attr( $heading_id ) . '" data-sc-recommendations="' . esc_attr( self::SCHEMA ) . '">';
		$html      .= '<p class="sc-related-publications__eyebrow">' . esc_html__( 'Continue your research', 'sustainable-catalyst-library' ) . '</p>';
		$html      .= '<h2 id="' . esc_attr( $heading_id ) . '" class="sc-related-publications__title">' . esc_html__( 'Related publications', 'sustainable-catalyst-library' ) . '</h2>';
		$html      .= '<ul class="sc-related-publications__list">';
		foreach ( $items as $item ) {
			$why = implode( ' · ', array_filter( array_map( array( __CLASS__, 'reason_text' ), $item['reasons'] ) ) );
			$html .= '<li class="sc-related-publications__item">';
			$html .= '<a class="sc-related-publications__link" href="' . esc_url( $item['url'] ) . '">' . esc_html( $item['title'] ) . '</a>';
			$html .= '<span class="sc-related-publications__meta">' . esc_html( $item['series'] ) . '</span>';
			$html .= '<span class="sc-related-publications__why"><span class="sc-related-publications__why-label">' . esc_html__( 'Why:', 'sustainable-catalyst-library' ) . '</span> ' . esc_html( $why ) . '</span>';
			$html .= '</li>';
		}
		$html .= '</ul>';
		$html .= '<p class="sc-related-publications__note">' . esc_html__( 'Suggested from shared topics, series and subject matter. The same suggestions are shown to every reader; nothing about your visit is recorded.', 'sustainable-catalyst-library' ) . '</p>';
		$html .= '</aside>';
		return $html;
	}

	private static function should_append(): bool {
		if ( is_admin() || is_feed() || ( defined( 'REST_REQUEST' ) && REST_REQUEST ) || is_embed() ) {
			return false;
		}
		if ( ! is_singular( 'post' ) || ! in_the_loop() || ! is_main_query() ) {
			return false;
		}
		$post_id = (int) get_the_ID();
		if ( $post_id !== (int) get_queried_object_id() || post_password_required( $post_id ) ) {
			return false;
		}
		return self::field_allowed( $post_id );
	}

	public static function append_to_content( $content ) {
		if ( ! is_string( $content ) || ! self::should_append() ) {
			return $content;
		}
		static $done = false; // once per request, even if the_content runs twice
		if ( $done ) {
			return $content;
		}
		$done    = true;
		$post_id = (int) get_the_ID();
		return $content . self::render( $post_id, self::items_for_post( $post_id ) );
	}

	public static function shortcode( $atts = array() ): string {
		if ( ! self::enabled() ) {
			return '';
		}
		$atts    = shortcode_atts( array( 'post_id' => 0, 'limit' => self::LIMIT ), (array) $atts, 'sc_related_publications' );
		$post_id = absint( $atts['post_id'] ) ?: (int) get_the_ID();
		if ( ! $post_id || ! self::field_allowed( $post_id ) ) {
			return '';
		}
		self::enqueue_style_now();
		return self::render( $post_id, self::items_for_post( $post_id, max( self::MIN_ITEMS, min( self::LIMIT, absint( $atts['limit'] ) ) ) ) );
	}

	public static function enqueue_inline_style(): void {
		if ( ! is_singular( 'post' ) ) {
			return;
		}
		$post_id = (int) get_queried_object_id();
		if ( ! $post_id || post_password_required( $post_id ) || ! self::field_allowed( $post_id ) ) {
			return;
		}
		// Styles only when a block will render, so pages without one stay byte-identical.
		if ( count( self::items_for_post( $post_id ) ) >= self::MIN_ITEMS ) {
			self::enqueue_style_now();
		}
	}

	private static function enqueue_style_now(): void {
		if ( wp_style_is( self::STYLE_HANDLE, 'enqueued' ) ) {
			return;
		}
		wp_register_style( self::STYLE_HANDLE, false, array(), self::VERSION );
		wp_enqueue_style( self::STYLE_HANDLE );
		wp_add_inline_style( self::STYLE_HANDLE, self::css() );
	}

	/** Scoped styles in the Publications visual language (no extra HTTP request). */
	public static function css(): string {
		return '.sc-related-publications{--scrp-ink:#202024;--scrp-muted:#5f5b58;--scrp-line:#d9d2c9;--scrp-cream:#fbf8f2;--scrp-red:#d12632;margin:3rem 0 1rem;padding:22px 24px 18px;border:1px solid var(--scrp-line);border-radius:10px;background:var(--scrp-cream);box-shadow:inset 4px 0 0 var(--scrp-red);color:var(--scrp-ink);font-family:"Montserrat",Arial,sans-serif}'
			. '.sc-related-publications__eyebrow{margin:0 0 4px;color:var(--scrp-red);font-size:.68rem;font-weight:700;letter-spacing:.12em;text-transform:uppercase}'
			. '.sc-related-publications__title{margin:0 0 14px;font-size:1.25rem;line-height:1.3;color:var(--scrp-ink)}'
			. '.sc-related-publications__list{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,260px),1fr));gap:12px 22px;margin:0;padding:0;list-style:none}'
			. '.sc-related-publications__item{display:flex;flex-direction:column;gap:4px;margin:0;padding:12px 0 0;border-top:1px solid var(--scrp-line);min-width:0}'
			. '.sc-related-publications__link{color:var(--scrp-ink);font-size:.95rem;font-weight:600;line-height:1.35;text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px;overflow-wrap:anywhere}'
			. '.sc-related-publications__link:hover{color:var(--scrp-red)}'
			. '.sc-related-publications__link:focus-visible{outline:3px solid var(--scrp-red);outline-offset:2px;border-radius:2px}'
			. '.sc-related-publications__meta{color:var(--scrp-muted);font-size:.72rem;font-weight:600;letter-spacing:.06em;text-transform:uppercase}'
			. '.sc-related-publications__why{color:var(--scrp-muted);font-size:.82rem;line-height:1.45}'
			. '.sc-related-publications__why-label{font-weight:700;color:var(--scrp-ink)}'
			. '.sc-related-publications__note{margin:14px 0 0;color:var(--scrp-muted);font-size:.76rem;line-height:1.45}'
			. '@media(max-width:480px){.sc-related-publications{padding:18px 16px 14px;margin-left:0;margin-right:0}}'
			. '@media print{.sc-related-publications{display:none}}';
	}
}

if ( defined( 'WP_CLI' ) && WP_CLI && ! class_exists( 'SC_Library_Publication_Recommendations_CLI' ) ) {
	/**
	 * Operate the related-publications cache.
	 */
	final class SC_Library_Publication_Recommendations_CLI {
		/**
		 * Show flag state and cache coverage.
		 *
		 * @subcommand status
		 */
		public function status( $args, $assoc ) {
			global $wpdb;
			$count = (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$wpdb->postmeta} WHERE meta_key = %s", SC_Library_Publication_Recommendations::CACHE_META ) );
			$fields = SC_Library_Publication_Recommendations::allowed_fields();
			WP_CLI::log( wp_json_encode( array(
				'enabled'        => SC_Library_Publication_Recommendations::enabled(),
				'fields'         => null === $fields ? '*' : $fields,
				'cached_posts'   => $count,
				'next_prefill'   => wp_next_scheduled( SC_Library_Publication_Recommendations::PREFILL_HOOK ),
			), JSON_PRETTY_PRINT ) );
		}

		/**
		 * Fetch candidates now (one batch, or one post with --post=<id>).
		 *
		 * @subcommand prefill
		 */
		public function prefill( $args, $assoc ) {
			if ( ! empty( $assoc['post'] ) ) {
				WP_CLI::log( wp_json_encode( SC_Library_Publication_Recommendations::fetch_and_cache( absint( $assoc['post'] ) ) ) );
				return;
			}
			WP_CLI::log( wp_json_encode( SC_Library_Publication_Recommendations::prefill() ) );
		}

		/**
		 * Show the live-verified items for one post.
		 *
		 * @subcommand show
		 */
		public function show( $args, $assoc ) {
			WP_CLI::log( wp_json_encode( SC_Library_Publication_Recommendations::items_for_post( absint( $args[0] ?? 0 ) ), JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE ) );
		}

		/**
		 * Delete every cached candidate list (rollback / reset).
		 *
		 * @subcommand purge
		 */
		public function purge( $args, $assoc ) {
			$deleted = delete_post_meta_by_key( SC_Library_Publication_Recommendations::CACHE_META ) ? 'all' : 0;
			wp_clear_scheduled_hook( SC_Library_Publication_Recommendations::PREFILL_HOOK );
			wp_cache_flush();
			WP_CLI::success( "deleted {$deleted} cache rows" );
		}
	}
}
