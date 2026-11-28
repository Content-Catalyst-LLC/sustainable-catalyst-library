<?php
if ( ! defined( 'ABSPATH' ) ) { exit; }

/** Resolve directory links against this WordPress instance at render time. */
final class SC_Library_Publications_Directory {
    private array $destinations = array();
    private array $route_ids = array();

    private function absolute( string $url ): string {
        return str_starts_with( $url, '/' ) && ! str_starts_with( $url, '//' ) ? home_url( $url ) : $url;
    }

    /**
     * SC-SEO-STAB-01: resolve every flat directory link in bulk through the shared Field Spotlight
     * resolver (one query per 200 links) and load the matching posts. Links the resolver cannot
     * answer conservatively keep WordPress's url_to_postid() in destination(); destination() still
     * verifies status, visibility and the exact permalink. The batch lives for one classification.
     */
    private function prime_flat_routes( array $fields ): void {
        if ( ! class_exists( 'SC_Library_Field_Spotlights' ) || ! method_exists( 'SC_Library_Field_Spotlights', 'prime_url_ids' ) ) {
            return;
        }
        $urls = array();
        foreach ( $fields as $field ) {
            foreach ( $field['panels'] as $panel ) {
                $targets = array_column( $panel['articles'] ?? array(), 'url' );
                $targets[] = $panel['canonical_url'] ?? '';
                foreach ( $targets as $value ) {
                    $url = $this->absolute( (string) $value );
                    if ( '' !== $url ) { $urls[ $url ] = true; }
                }
            }
        }
        if ( ! $urls ) { return; }
        SC_Library_Field_Spotlights::prime_url_ids( array_keys( $urls ) );
        $ids = array();
        foreach ( array_keys( $urls ) as $url ) {
            $id = SC_Library_Field_Spotlights::primed_url_id( $url );
            if ( null === $id ) { continue; }
            $this->route_ids[ $url ] = $id;
            if ( $id > 0 ) { $ids[] = $id; }
        }
        if ( $ids ) { _prime_post_caches( array_values( array_unique( $ids ) ), false, false ); }
    }

    /**
     * Phase PUB-RELEASE-01: preserve the existing local/staging preview and
     * require TWO explicit, independent config flags for any production render.
     *
     * This has no data writes and does not alter the WordPress publication,
     * permalink, or SEO records. Removing either constant immediately
     * restores the established shortcode HTML on the next uncached request.
     */
    public static function enabled(): bool {
        if ( ! defined( 'SC_LIBRARY_PUBLICATIONS_DIRECTORY' )
            || true !== SC_LIBRARY_PUBLICATIONS_DIRECTORY ) {
            return false;
        }

        $environment = wp_get_environment_type();
        if ( in_array( $environment, array( 'local', 'staging' ), true ) ) {
            return true;
        }

        return 'production' === $environment
            && defined( 'SC_LIBRARY_PUBLICATIONS_DIRECTORY_PRODUCTION_RELEASE' )
            && true === SC_LIBRARY_PUBLICATIONS_DIRECTORY_PRODUCTION_RELEASE;
    }

    private function destination( string $url ): array {
        $url = $this->absolute( $url );
        if ( isset( $this->destinations[ $url ] ) ) {
            return $this->destinations[ $url ];
        }
        $result = array( 'url' => null, 'post' => null, 'status' => 'unresolved' );
        $parts = wp_parse_url( $url );
        $home = wp_parse_url( home_url( '/' ) );
        if ( ! is_array( $parts ) || empty( $parts['path'] )
            || array_intersect( array( 'user', 'pass', 'query', 'fragment' ), array_keys( $parts ) )
            || array_intersect_key( $parts, array_flip( array( 'scheme', 'host', 'port' ) ) )
                !== array_intersect_key( $home, array_flip( array( 'scheme', 'host', 'port' ) ) ) ) {
            return $this->destinations[ $url ] = $result;
        }
        $post_id = $this->route_ids[ $url ] ?? url_to_postid( $url );
        $post = $post_id ? get_post( $post_id ) : null;
        if ( ! $post instanceof WP_Post ) {
            return $this->destinations[ $url ] = $result;
        }
        if ( 'publish' !== $post->post_status || '' !== (string) $post->post_password
            || ! is_post_publicly_viewable( $post ) || 'attachment' === $post->post_type ) {
            $result['status'] = 'unavailable';
            return $this->destinations[ $url ] = $result;
        }
        if ( get_permalink( $post ) === $url ) {
            $result = array( 'url' => $url, 'post' => $post, 'status' => 'verified' );
        }
        return $this->destinations[ $url ] = $result;
    }

    /** This model includes private diagnostics. The template only renders populated entries. */
    public function classify( array $fields ): array {
        $this->destinations = array();
        $this->route_ids = array();
        $this->prime_flat_routes( $fields );
        $classified = array();
        foreach ( $fields as $field ) {
            foreach ( $field['panels'] as $panel ) {
                $map = $this->destination( (string) ( $panel['canonical_url'] ?? '' ) );
                $articles = array();
                $status = $map['status'];
                if ( 'verified' === $status ) {
                    foreach ( $panel['articles'] ?? array() as $article ) {
                        $destination = $this->destination( (string) ( $article['url'] ?? '' ) );
                        if ( 'verified' === $destination['status'] && $destination['url'] !== $map['url'] ) {
                            $articles[ $destination['url'] ] = array(
                                'url' => $destination['url'],
                                'title' => (string) get_the_title( $destination['post'] ),
                            );
                        }
                    }
                    $content = trim( wp_strip_all_tags( strip_shortcodes( $map['post']->post_content ) ) );
                    if ( '' === $content || empty( $panel['articles'] ) ) {
                        $status = 'empty';
                    } else {
                        $status = $articles ? 'populated' : 'unresolved';
                    }
                }
                $classified[] = array(
                    'field' => (string) $field['title'],
                    'key' => (string) $field['key'],
                    'map_key' => (string) $panel['key'],
                    'registry_url' => (string) ( $panel['canonical_url'] ?? '' ),
                    'url' => $map['url'],
                    'title' => 'verified' === $map['status'] ? (string) get_the_title( $map['post'] ) : '',
                    'status' => $status,
                    'articles' => array_values( $articles ),
                );
            }
        }
        return $classified;
    }

    public function groups( array $fields ): array {
        $groups = array();
        $linked_maps = array();
        $linked_articles = array();
        $classified = $this->classify( $fields );
        foreach ( $classified as $map ) {
            if ( 'populated' === $map['status'] && '' !== trim( $map['title'] ) ) {
                $linked_maps[ $map['url'] ] = false;
            }
        }
        // The first eligible occurrence gets the directory link, in editorial order.
        foreach ( $classified as $map ) {
            if ( ! isset( $linked_maps[ $map['url'] ] ) || $linked_maps[ $map['url'] ]
                || 'populated' !== $map['status'] || '' === trim( $map['title'] ) ) {
                continue;
            }
            $linked_maps[ $map['url'] ] = true;
            $articles = array();
            foreach ( $map['articles'] as $article ) {
                $url = $article['url'];
                if ( isset( $linked_maps[ $url ] ) || isset( $linked_articles[ $url ] ) || '' === trim( $article['title'] ) ) {
                    continue;
                }
                $linked_articles[ $url ] = true;
                $articles[] = $article;
            }
            $map['articles'] = $articles;
            $key = $map['key'];
            $groups[ $key ]['title'] = $map['field'];
            $groups[ $key ]['maps'][] = $map;
        }
        return $groups;
    }
}
