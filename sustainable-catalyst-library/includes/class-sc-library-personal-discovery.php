<?php
/**
 * SC-DISCOVERY-01 R2: opt-in, device-local personalized discovery on Publications.
 *
 * Reuses the R1 recommendation capability; it adds no scoring engine of its own:
 *
 *  - Source: the Library backend manifest (`/v1/recommendations/manifest`), i.e. the
 *    same R1 related lists, scores and reason codes for every publication.
 *  - WordPress revalidates that manifest off the request path (WP-Cron) against live
 *    state (published, public, unprotected, not noindex, live permalink and title, live
 *    field/series/tags) and serves it at `GET /wp-json/sc-library-discovery/v1/manifest`.
 *    The response is identical for every visitor and takes no parameters.
 *  - The browser (assets/js/sc-library-personal-discovery.js) combines the R1 lists with the
 *    visitor's own choices. Choices and reading history stay in that browser's
 *    localStorage, only after the visitor opts in, and can be reset at any time.
 *    Nothing about the visitor is sent to WordPress, the backend or anyone else.
 *
 * The server-rendered Publications catalogue, fields, Article Maps and links are
 * unchanged; the personal section is an additional, script-only enhancement.
 *
 * Flag (wp-config.php), default off:
 *   define( 'SC_LIBRARY_PERSONAL_DISCOVERY', true );
 *
 * @package Sustainable_Catalyst_Library
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

final class SC_Library_Personal_Discovery {
	public const VERSION         = '1.0.0';
	public const SCHEMA          = 'sc-library-discovery-manifest/1.0';
	public const SOURCE_SCHEMA   = 'sc-library-recommendation-manifest/1.0';
	public const OPTION          = 'sc_library_discovery_manifest_v1';
	public const STATUS_OPTION   = 'sc_library_discovery_manifest_status_v1'; // small, autoloaded
	public const REFRESH_HOOK    = 'sc_library_discovery_manifest_refresh';
	public const REST_NAMESPACE  = 'sc-library-discovery/v1';
	public const REST_ROUTE      = '/manifest';
	public const STORAGE_KEY     = 'sc-discovery/v1';
	public const HANDLE          = 'sc-library-personal-discovery';
	public const FETCH_TIMEOUT   = 20;
	public const MAX_AGE         = 2 * DAY_IN_SECONDS;
	private const REASON_CODES   = array( 'shared_tags', 'same_series', 'same_field', 'similar_text' );

	public function __construct() {
		add_action( self::REFRESH_HOOK, array( __CLASS__, 'refresh' ) );
		add_action( 'init', array( __CLASS__, 'sync_schedule' ) );
		if ( ! self::enabled() ) {
			return;
		}
		add_action( 'rest_api_init', array( __CLASS__, 'register_route' ) );
		add_action( 'sc_library_publications_after_interest_entry', array( __CLASS__, 'render_section' ), 10, 1 );
		add_action( 'wp_enqueue_scripts', array( __CLASS__, 'enqueue_reading_recorder' ), 40 );
		if ( defined( 'WP_CLI' ) && WP_CLI && class_exists( 'WP_CLI' ) ) {
			WP_CLI::add_command( 'sc-library discovery', 'SC_Library_Personal_Discovery_CLI' );
		}
	}

	public static function enabled(): bool {
		$enabled = defined( 'SC_LIBRARY_PERSONAL_DISCOVERY' ) && true === SC_LIBRARY_PERSONAL_DISCOVERY;
		return (bool) apply_filters( 'sc_library_personal_discovery_enabled', $enabled );
	}

	public static function sync_schedule(): void {
		$scheduled = wp_next_scheduled( self::REFRESH_HOOK );
		if ( self::enabled() && ! $scheduled ) {
			wp_schedule_event( time() + MINUTE_IN_SECONDS, 'hourly', self::REFRESH_HOOK );
		} elseif ( ! self::enabled() && $scheduled ) {
			wp_clear_scheduled_hook( self::REFRESH_HOOK );
		}
	}

	// ------------------------------------------------------------------
	// Manifest: fetch from the backend, revalidate, store (off the request path)
	// ------------------------------------------------------------------

	/** @return array{ok:bool,state:string,publications?:int,dropped?:int} */
	public static function refresh(): array {
		if ( ! class_exists( 'SC_Library_Python_Backend' ) || ! SC_Library_Python_Backend::configured() ) {
			return array( 'ok' => false, 'state' => 'backend_not_configured' );
		}
		$response = wp_remote_get(
			SC_Library_Python_Backend::base_url() . '/v1/recommendations/manifest',
			array( 'timeout' => self::FETCH_TIMEOUT, 'redirection' => 0, 'headers' => array( 'Accept' => 'application/json' ) )
		);
		if ( is_wp_error( $response ) || 200 !== (int) wp_remote_retrieve_response_code( $response ) ) {
			return array( 'ok' => false, 'state' => 'backend_unavailable' );
		}
		$source = json_decode( (string) wp_remote_retrieve_body( $response ), true );
		if ( ! is_array( $source ) || self::SOURCE_SCHEMA !== ( $source['schema'] ?? '' ) ) {
			return array( 'ok' => false, 'state' => 'invalid_response' );
		}
		$built = self::build( $source );
		if ( ! $built['publications'] ) {
			return array( 'ok' => false, 'state' => 'empty' ); // keep the previous good manifest
		}
		update_option( self::OPTION, $built, false );
		update_option( self::STATUS_OPTION, array( 'generated' => $built['generated'], 'publications' => count( $built['publications'] ) ), true );
		return array( 'ok' => true, 'state' => 'stored', 'publications' => count( $built['publications'] ), 'dropped' => (int) $built['revalidation']['dropped'] );
	}

	/**
	 * Revalidate a backend manifest against live WordPress state.
	 * Public for tests; pure apart from WordPress reads.
	 *
	 * @param array<string,mixed> $source
	 * @return array<string,mixed>
	 */
	public static function build( array $source ): array {
		$rows = is_array( $source['publications'] ?? null ) ? $source['publications'] : array();
		$ids  = array();
		foreach ( $rows as $row ) {
			if ( is_array( $row ) && isset( $row[0] ) ) {
				$ids[] = absint( $row[0] );
			}
		}
		$ids = array_values( array_filter( array_unique( $ids ) ) );
		foreach ( array_chunk( $ids, 200 ) as $chunk ) {
			_prime_post_caches( $chunk, true, true );
		}

		$home     = untrailingslashit( home_url() );
		$fields   = array();
		$series   = array();
		$tags     = array();
		$field_ix = array();
		$serie_ix = array();
		$tag_ix   = array();
		$pubs     = array();
		$live     = array();
		$tax_by   = array();
		$tags_by  = array();
		$dropped  = 0;
		$intern   = static function ( string $value, array &$list, array &$index ): int {
			if ( ! isset( $index[ $value ] ) ) {
				$index[ $value ] = count( $list );
				$list[]          = $value;
			}
			return $index[ $value ];
		};

		foreach ( $ids as $post_id ) {
			$post = get_post( $post_id );
			if ( ! SC_Library_Publication_Recommendations::publicly_linkable( $post, 0 ) ) {
				$dropped++;
				continue;
			}
			$url = (string) get_permalink( $post );
			$tax = SC_Library_Publication_Recommendations::taxonomy( $post_id );
			if ( '' === $tax['field'] || '' === $tax['series'] ) {
				$dropped++;
				continue;
			}
			$path = 0 === strpos( $url, $home ) ? substr( $url, strlen( $home ) ) : $url;
			$tag_names = array_slice( array_values( SC_Library_Publication_Recommendations::tag_map( $post_id ) ), 0, 8 );
			$tag_refs  = array();
			foreach ( $tag_names as $name ) {
				$tag_refs[] = $intern( $name, $tags, $tag_ix );
			}
			$pubs[] = array(
				$post_id,
				html_entity_decode( wp_strip_all_tags( get_the_title( $post ) ), ENT_QUOTES | ENT_HTML5, 'UTF-8' ),
				$path,
				$intern( $tax['field'], $fields, $field_ix ),
				$intern( $tax['series'], $series, $serie_ix ),
				$tag_refs,
				substr( (string) $post->post_date_gmt, 0, 10 ),
			);
			$live[ $post_id ]    = true;
			$tax_by[ $post_id ]  = $tax;
			$tags_by[ $post_id ] = array_map( array( 'SC_Library_Publication_Recommendations', 'normalize_tag' ), $tag_names );
		}

		$codes   = is_array( $source['reason_codes'] ?? null ) ? array_values( $source['reason_codes'] ) : array();
		$related = array();
		foreach ( (array) ( $source['related'] ?? array() ) as $seed => $items ) {
			$seed = absint( $seed );
			if ( ! isset( $live[ $seed ] ) || ! is_array( $items ) ) {
				continue;
			}
			$out = array();
			foreach ( $items as $item ) {
				if ( ! is_array( $item ) || count( $item ) < 3 ) {
					continue;
				}
				$other = absint( $item[0] );
				if ( $other === $seed || ! isset( $live[ $other ] ) ) {
					continue;
				}
				$reasons = array();
				foreach ( (array) $item[2] as $code_ix ) {
					$code = $codes[ (int) $code_ix ] ?? '';
					if ( ! in_array( $code, self::REASON_CODES, true ) ) {
						continue;
					}
					$ok = false;
					if ( 'same_series' === $code ) {
						$ok = $tax_by[ $seed ]['series_id'] && $tax_by[ $seed ]['series_id'] === $tax_by[ $other ]['series_id'];
					} elseif ( 'same_field' === $code ) {
						$ok = $tax_by[ $seed ]['field_slug'] === $tax_by[ $other ]['field_slug'] && $tax_by[ $seed ]['series_id'] !== $tax_by[ $other ]['series_id'];
					} elseif ( 'shared_tags' === $code ) {
						$ok = (bool) array_intersect( $tags_by[ $seed ], $tags_by[ $other ] );
					} else {
						$ok = true; // similar_text: shown only as "similar subject matter", no terms
					}
					if ( $ok ) {
						$reasons[] = array_search( $code, self::REASON_CODES, true );
					}
				}
				if ( ! $reasons ) {
					continue;
				}
				$out[] = array( $other, round( (float) $item[1], 3 ), $reasons );
			}
			if ( $out ) {
				$related[ (string) $seed ] = $out;
			}
		}

		return array(
			'schema'            => self::SCHEMA,
			'source_schema'     => (string) ( $source['schema'] ?? '' ),
			'scoring_version'   => sanitize_text_field( (string) ( $source['scoring_version'] ?? '' ) ),
			'generated'         => gmdate( 'c' ),
			'personalized'      => false,
			'visitor_data_used' => false,
			'base'              => $home,
			'columns'           => array( 'wordpress_post_id', 'title', 'path', 'field', 'series', 'tags', 'published' ),
			'fields'            => $fields,
			'series'            => $series,
			'tags'              => $tags,
			'reason_codes'      => self::REASON_CODES,
			'publications'      => $pubs,
			'related'           => $related,
			'revalidation'      => array( 'source_publications' => count( $ids ), 'dropped' => $dropped ),
		);
	}

	/** @return array<string,mixed>|null */
	public static function stored(): ?array {
		$value = get_option( self::OPTION );
		return is_array( $value ) && self::SCHEMA === ( $value['schema'] ?? '' ) ? $value : null;
	}

	// ------------------------------------------------------------------
	// Public REST endpoint (same bytes for everyone; no parameters, no cookies)
	// ------------------------------------------------------------------

	public static function register_route(): void {
		register_rest_route(
			self::REST_NAMESPACE,
			self::REST_ROUTE,
			array(
				'methods'             => 'GET',
				'callback'            => array( __CLASS__, 'rest_manifest' ),
				'permission_callback' => '__return_true',
				'args'                => array(),
			)
		);
	}

	public static function rest_manifest( WP_REST_Request $request ) {
		$manifest = self::stored();
		if ( ! $manifest || ( time() - (int) strtotime( (string) $manifest['generated'] ) ) > self::MAX_AGE ) {
			return new WP_REST_Response( array( 'code' => 'sc_discovery_unavailable', 'message' => 'Discovery data is being prepared.' ), 503 );
		}
		$etag     = '"' . substr( hash( 'sha256', (string) $manifest['generated'] . count( $manifest['publications'] ) ), 0, 24 ) . '"';
		$response = new WP_REST_Response( $manifest, 200 );
		$response->header( 'Cache-Control', 'public, max-age=3600, stale-while-revalidate=86400' );
		$response->header( 'ETag', $etag );
		$response->header( 'X-Robots-Tag', 'noindex' );
		if ( trim( (string) $request->get_header( 'if_none_match' ) ) === $etag ) {
			return new WP_REST_Response( null, 304 );
		}
		return $response;
	}

	public static function manifest_url(): string {
		return rest_url( self::REST_NAMESPACE . self::REST_ROUTE );
	}

	// ------------------------------------------------------------------
	// Publications page: script-only section after the interest entry
	// ------------------------------------------------------------------

	/** Cheap readiness check from the small autoloaded status option (no manifest load). */
	public static function ready(): bool {
		$status = get_option( self::STATUS_OPTION );
		return is_array( $status ) && ! empty( $status['publications'] )
			&& ( time() - (int) strtotime( (string) ( $status['generated'] ?? '' ) ) ) <= self::MAX_AGE;
	}

	public static function render_section( $instance_id = '' ): void {
		if ( ! self::ready() ) {
			return; // nothing to personalize from yet (or data too old): the page stays as it was
		}
		$id = sanitize_html_class( (string) $instance_id ) . '-discovery';
		wp_enqueue_style( self::HANDLE, SC_LIBRARY_URL . 'assets/css/sc-library-personal-discovery.css', array(), self::VERSION );
		wp_enqueue_script( self::HANDLE, SC_LIBRARY_URL . 'assets/js/sc-library-personal-discovery.js', array(), self::VERSION, true );
		wp_localize_script(
			self::HANDLE,
			'scLibraryDiscovery',
			array(
				'manifestUrl' => self::manifest_url(),
				'storageKey'  => self::STORAGE_KEY,
			)
		);
		// Hidden until the script runs: readers without JavaScript and crawlers see the
		// unchanged catalogue only. The section contains no links before the visitor opts in.
		echo '<section id="' . esc_attr( $id ) . '" class="sc-discovery" aria-labelledby="' . esc_attr( $id . '-title' ) . '" data-sc-discovery hidden>';
		echo '<div class="sc-discovery__head"><div>';
		echo '<p class="sc-discovery__eyebrow">' . esc_html__( 'DISCOVER / FOR YOU', 'sustainable-catalyst-library' ) . '</p>';
		echo '<h3 id="' . esc_attr( $id . '-title' ) . '">' . esc_html__( 'Your research discovery', 'sustainable-catalyst-library' ) . '</h3>';
		echo '</div><p>' . esc_html__( 'Optional recommendations based on what you choose and what you read here. Everything stays in this browser; you can change or erase it at any time.', 'sustainable-catalyst-library' ) . '</p></div>';
		echo '<div class="sc-discovery__body" data-sc-discovery-body aria-live="polite"></div>';
		echo '</section>';
	}

	/**
	 * On single publications, remember the article in the reader's own browser, and only
	 * if that reader has turned personalization on. Nothing is sent anywhere.
	 */
	public static function enqueue_reading_recorder(): void {
		if ( ! is_singular( 'post' ) ) {
			return;
		}
		$post_id = (int) get_queried_object_id();
		if ( ! $post_id || post_password_required( $post_id ) ) {
			return;
		}
		$key = wp_json_encode( self::STORAGE_KEY );
		$js  = '(function(){try{var k=' . $key . ',s=JSON.parse(localStorage.getItem(k)||"null");'
			. 'if(!s||s.v!==1||!s.optedIn||s.history===false)return;var id=' . $post_id . ',r=(s.recent||[]).filter(function(x){return x&&x.id!==id});'
			. 'r.unshift({id:id,t:Math.floor(Date.now()/1000)});s.recent=r.slice(0,20);localStorage.setItem(k,JSON.stringify(s));}catch(e){}})();';
		wp_register_script( self::HANDLE . '-reading', false, array(), self::VERSION, true );
		wp_enqueue_script( self::HANDLE . '-reading' );
		wp_add_inline_script( self::HANDLE . '-reading', $js );
	}
}

if ( defined( 'WP_CLI' ) && WP_CLI && ! class_exists( 'SC_Library_Personal_Discovery_CLI' ) ) {
	/**
	 * Operate the personalized discovery manifest.
	 */
	final class SC_Library_Personal_Discovery_CLI {
		/**
		 * Rebuild the revalidated manifest now.
		 *
		 * @subcommand refresh
		 */
		public function refresh( $args, $assoc ) {
			WP_CLI::log( wp_json_encode( SC_Library_Personal_Discovery::refresh() ) );
		}

		/**
		 * Show manifest status.
		 *
		 * @subcommand status
		 */
		public function status( $args, $assoc ) {
			$m = SC_Library_Personal_Discovery::stored();
			WP_CLI::log( wp_json_encode( array(
				'enabled'      => SC_Library_Personal_Discovery::enabled(),
				'generated'    => $m['generated'] ?? null,
				'publications' => $m ? count( $m['publications'] ) : 0,
				'with_related' => $m ? count( $m['related'] ) : 0,
				'revalidation' => $m['revalidation'] ?? null,
				'bytes'        => $m ? strlen( (string) wp_json_encode( $m ) ) : 0,
				'next_refresh' => wp_next_scheduled( SC_Library_Personal_Discovery::REFRESH_HOOK ),
			), JSON_PRETTY_PRINT ) );
		}

		/**
		 * Delete the stored manifest (rollback).
		 *
		 * @subcommand purge
		 */
		public function purge( $args, $assoc ) {
			delete_option( SC_Library_Personal_Discovery::OPTION );
			delete_option( SC_Library_Personal_Discovery::STATUS_OPTION );
			wp_clear_scheduled_hook( SC_Library_Personal_Discovery::REFRESH_HOOK );
			WP_CLI::success( 'discovery manifest deleted' );
		}
	}
}
