<?php
if (!defined('ABSPATH')) { exit; }

final class SC_Library_Home_Publication_Landscape {
    public const OPTION = 'sc_library_home_publication_landscape';
    private const ROUTE = '/home-publication-landscape';
    private const VIEWS = [
        'knowledge-landscape' => 'Knowledge Landscape',
        'knowledge-terrain-4d' => '4D Knowledge Terrain',
        'topic-graph' => 'Topic Graph',
        'topic-regions' => 'Topic Regions',
        'temporal-dynamics' => 'Temporal Dynamics',
        'relationship-matrix' => 'Relationship Matrix',
    ];

    /** The native widget is the homepage default. The option is an emergency override. */
    public static function enabled(): bool {
        return '0' !== (string) get_option(self::OPTION, '1');
    }

    public static function register(): void {
        register_rest_route(SC_Library_Python_Backend::REST_NAMESPACE, self::ROUTE . '/(?P<view>graph|regions|terrain|time|matrix|native)', [
            'methods' => 'GET',
            'permission_callback' => [self::class, 'enabled'],
            'callback' => [self::class, 'data'],
        ]);
    }

    public static function data(WP_REST_Request $request): WP_REST_Response {
        $public_source = self::development_source();
        $posts = [];
        if (!$public_source) {
            $manifest = new SC_Library_Publications();
            foreach ($manifest->publication_post_ids(250) as $post_id) {
                $posts[SC_Library_Python_Backend::record_id($post_id, get_post_type($post_id))] = $post_id;
            }
        }
        $view = $request['view'];
        $native = 'native' === $view;
        $key = 'sc_home_pub_v4_' . md5(serialize([$public_source, $posts, $native]));
        $preview = get_transient($key);
        if (false === $preview) {
            // Mirror the corpus shortcode defaults. An empty manifest must never select the backend fallback corpus.
            if ($public_source) {
                $map = self::public_corpus($public_source);
                foreach ($map['nodes'] ?? [] as $node) {
                    if ('publication' === ($node['kind'] ?? '') && !empty($node['corpus_member'])) {
                        $url = esc_url_raw((string) ($node['canonical_url'] ?? ''), ['https']);
                        $posts[$node['id']] = wp_parse_url($url, PHP_URL_HOST) === wp_parse_url($public_source, PHP_URL_HOST) ? $url : '';
                    }
                }
            } else {
                $map = $posts ? SC_Library_Python_Backend::publication_corpus_knowledge_map(
                    'wordpress-main', '', 0.72, 250, 36, array_keys($posts)
                ) : [];
            }
            if (
                empty($map['transport']['ok']) ||
                'sc-library-publication-corpus-knowledge-map/1.0' !== ($map['schema'] ?? '') ||
                'publication-library-manifest' !== ($map['corpus']['selection'] ?? '') ||
                !is_int($map['corpus']['requested_manifest_count'] ?? null) ||
                ($public_source && count($posts) !== ($map['metrics']['publication_count'] ?? null)) ||
                !is_int($map['metrics']['publication_count'] ?? null) ||
                !is_int($map['metrics']['topic_count'] ?? null) ||
                !is_int($map['metrics']['edge_count'] ?? null) ||
                !is_array($map['metrics']['relationship_counts'] ?? null) ||
                !is_array($map['nodes'] ?? null) ||
                !is_array($map['edges'] ?? null) ||
                !is_array($map['knowledge_terrain_4d']['topic_anchors'] ?? null)
            ) {
                return new WP_REST_Response(['state' => 'unavailable'], 503);
            }
            // The index may lag WordPress. Only the native homepage may use a
            // smaller manifest, after checking every member against public IDs.
            if (!$public_source && count($posts) !== $map['corpus']['requested_manifest_count']) {
                $requested = $map['corpus']['requested_manifest_count'];
                if (!$native || $requested < 1 || $requested > count($posts) ||
                    $requested !== $map['metrics']['publication_count']) {
                    return new WP_REST_Response(['state' => 'unavailable'], 503);
                }
                $members = [];
                foreach ($map['nodes'] as $node) {
                    if ('publication' !== ($node['kind'] ?? '') || empty($node['corpus_member'])) {
                        continue;
                    }
                    $id = $node['id'] ?? null;
                    if (!is_string($id) || !isset($posts[$id]) || isset($members[$id])) {
                        return new WP_REST_Response(['state' => 'unavailable'], 503);
                    }
                    $members[$id] = $posts[$id];
                }
                if (count($members) !== $requested) {
                    return new WP_REST_Response(['state' => 'unavailable'], 503);
                }
                $posts = $members;
            }
            $preview = $native ? self::native_preview($map, $posts) : self::project($map, $posts);
            set_transient($key, $preview, MINUTE_IN_SECONDS);
        }
        if ($native) {
            $response = new WP_REST_Response($preview);
            $response->header('Cache-Control', 'no-store');
            return $response;
        }
        $data = $preview['views'][$view];
        // Resolve links against the current approved WordPress records on every response.
        if ('graph' === $view) {
            foreach ($data['nodes'] as &$node) {
                if ('publication' === $node['kind'] && !$public_source) {
                    $node['url'] = esc_url_raw((string) get_permalink($posts[$node['id']]), ['http', 'https']);
                } elseif ('topic' === $node['kind'] && !$public_source) {
                    $tag = get_term_by('name', $node['label'], 'post_tag');
                    if ($tag && $tag->count > 0 && is_taxonomy_viewable('post_tag')) {
                        $url = get_term_link($tag);
                        if (!is_wp_error($url)) {
                            $node['url'] = esc_url_raw($url, ['http', 'https']);
                        }
                    }
                }
            }
            unset($node);
        }
        $response = new WP_REST_Response(['summary' => $preview['summary'], 'data' => $data]);
        $response->header('Cache-Control', 'no-store');
        return $response;
    }

    private static function development_source(): string {
        if (!in_array(wp_get_environment_type(), ['development', 'local'], true) ||
            !defined('SC_LIBRARY_HOME_PUBLIC_CORPUS_URL')) {
            return '';
        }
        return (string) SC_LIBRARY_HOME_PUBLIC_CORPUS_URL;
    }

    private static function public_corpus(string $url): array {
        $response = wp_safe_remote_get($url, [
            'timeout' => 35,
            'redirection' => 0,
            'limit_response_size' => 16 * MB_IN_BYTES,
            'headers' => ['Accept' => 'application/json'],
        ]);
        if (is_wp_error($response) || 200 !== wp_remote_retrieve_response_code($response)) {
            return [];
        }
        $map = json_decode(wp_remote_retrieve_body($response), true);
        return is_array($map) ? $map : [];
    }

    /**
     * Keep Library-native structures while limiting force layout and excluding
     * source excerpts, embeddings, findings and other full-application data.
     */
    private static function native_preview(array $map, array $posts): array {
        $topics = [];
        $publications = [];
        foreach ($map['nodes'] as $node) {
            $id = (string) $node['id'];
            if ('topic' === $node['kind']) {
                $topics[$id] = $node;
            } elseif ('publication' === $node['kind'] && isset($posts[$id])) {
                $node['canonical_url'] = is_int($posts[$id]) ? esc_url_raw((string) get_permalink($posts[$id]), ['http', 'https']) : $posts[$id];
                $publications[$id] = $node;
            }
        }
        $rank = static fn($a, $b) => ($b['metrics']['weighted_degree'] ?? 0) <=> ($a['metrics']['weighted_degree'] ?? 0);
        uasort($topics, $rank);
        uasort($publications, $rank);
        $topics = array_slice($topics, 0, 62, true);
        $linked = [];
        foreach ($map['edges'] as $edge) {
            [$a, $b] = [$edge['source'], $edge['target']];
            if (isset($topics[$a], $publications[$b])) { $linked[$b] = true; }
            if (isset($topics[$b], $publications[$a])) { $linked[$a] = true; }
        }
        $nodes = $topics + array_slice(array_intersect_key($publications, $linked), 0, 34, true);
        $node_fields = array_flip(['id', 'kind', 'label', 'metrics', 'region_id', 'time_year', 'year', 'canonical_url']);
        $edge_fields = array_flip(['source', 'target', 'relationship_basis', 'weight', 'similarity', 'directed', 'evidence_count', 'source_type']);
        $edges = [];
        foreach ($map['edges'] as $edge) {
            if (isset($nodes[$edge['source']], $nodes[$edge['target']])) {
                $edges[] = array_intersect_key($edge, $edge_fields);
            }
        }
        $regions = [];
        foreach ($map['topic_regions'] ?? [] as $region) {
            $member_ids = array_values(array_intersect($region['topic_ids'], array_keys($topics)));
            if ($member_ids) {
                $region['topic_ids'] = $member_ids;
                $regions[] = $region;
            }
        }
        $indices = [];
        $node_ids = array_keys($nodes);
        foreach ($map['visual_query']['indexes'] ?? [] as $index => $lookup) {
            if ('adjacency' !== $index) {
                foreach ($lookup as $key => $ids) {
                    $visible = array_values(array_intersect($ids, $node_ids));
                    if ($visible) { $indices[$index][$key] = $visible; }
                }
            }
        }
        foreach ($node_ids as $id) {
            $neighbors = $map['visual_query']['indexes']['adjacency'][$id] ?? [];
            $indices['adjacency'][$id] = array_values(array_filter($neighbors,
                static fn($neighbor) => isset($nodes[$neighbor['node_id']])));
        }
        $temporal = array_intersect_key($map['temporal_dynamics'] ?? [], array_flip(['years', 'bins', 'time_dimension_available']));
        $terrain = $map['knowledge_terrain_4d'];
        $terrain['publication_anchors'] = array_values(array_filter($terrain['publication_anchors'] ?? [],
            static fn($anchor) => isset($nodes[$anchor['record_id'] ?? $anchor['id'] ?? ''])));
        return [
            'metrics' => $map['metrics'],
            'nodes' => array_values(array_map(static fn($node) => array_intersect_key($node, $node_fields), $nodes)),
            'edges' => $edges,
            'topic_regions' => $regions,
            'temporal_dynamics' => $temporal,
            'publication_relationships' => array_values(array_filter($map['publication_relationships'] ?? [],
                static fn($relationship) => isset($nodes[$relationship['source']], $nodes[$relationship['target']]))),
            'knowledge_terrain_4d' => $terrain,
            'visual_query' => ['schema' => $map['visual_query']['schema'] ?? '', 'indexes' => $indices],
        ];
    }

    private static function project(array $map, array $posts): array {
        $metrics = $map['metrics'];
        $topics = [];
        $publications = [];
        foreach ($map['nodes'] as $node) {
            $id = (string) $node['id'];
            $kind = $node['kind'];
            if ('topic' !== $kind && ('publication' !== $kind || !isset($posts[$id]))) {
                continue;
            }
            $entry = [
                'id' => $id, 'kind' => $kind,
                'label' => sanitize_text_field((string) $node['label']),
                'degree' => (float) ($node['metrics']['weighted_degree'] ?? 0),
            ];
            if ('topic' === $kind) {
                $topics[$id] = $entry;
            } else {
                if (is_string($posts[$id]) && $posts[$id] !== '') {
                    $entry['url'] = $posts[$id];
                }
                $publications[$id] = $entry;
            }
        }
        $rank = static fn($a, $b) => ($b['degree'] <=> $a['degree']) ?: strcmp($a['id'], $b['id']);
        uasort($topics, $rank);
        uasort($publications, $rank);
        $graph_nodes = array_slice($topics, 0, 12, true) + array_slice($publications, 0, 12, true);
        $matrix_nodes = array_slice($topics, 0, 8, true);
        $edges = [];
        $cells = [];
        foreach ($map['edges'] as $edge) {
            $a = (string) $edge['source'];
            $b = (string) $edge['target'];
            if (isset($graph_nodes[$a], $graph_nodes[$b])) {
                $edges[] = [$a, $b];
            }
            if (isset($matrix_nodes[$a], $matrix_nodes[$b])) {
                $cells[$a][$b] = ($cells[$a][$b] ?? 0) + 1;
                if ($a !== $b) {
                    $cells[$b][$a] = ($cells[$b][$a] ?? 0) + 1;
                }
            }
        }
        $terrain = $map['knowledge_terrain_4d'];
        $anchors = [];
        foreach ($terrain['topic_anchors'] as $anchor) {
            $id = (string) $anchor['topic_id'];
            if (isset($topics[$id])) {
                $anchors[] = [
                    'id' => $id, 'label' => $topics[$id]['label'],
                    'x' => (float) $anchor['x'], 'y' => (float) $anchor['y'],
                    'density' => (float) $anchor['publication_density'],
                ];
            }
        }
        $anchor_ids = array_fill_keys(array_column($anchors, 'id'), true);
        $years = [];
        foreach ($terrain['temporal_keyframes'] ?? [] as $frame) {
            $years[(int) $frame['year']] = array_intersect_key($frame['topic_heights'], $anchor_ids);
        }
        $regions = [];
        foreach (array_slice($map['topic_regions'] ?? [], 0, 8) as $region) {
            $members = array_intersect_key($topics, array_fill_keys($region['topic_ids'], true));
            $regions[] = [
                'label' => sanitize_text_field((string) $region['representative_label']),
                'topics' => (int) $region['topic_count'],
                'publications' => (int) $region['publication_count'],
                'members' => array_column(array_slice($members, 0, 6), 'label'),
            ];
        }
        $bins = [];
        foreach ($map['temporal_dynamics']['bins'] ?? [] as $bin) {
            $bins[] = ['year' => (int) $bin['year'], 'count' => (int) $bin['publication_count']];
        }
        return [
            'summary' => [
                'metrics' => [
                    'publications' => (int) $metrics['publication_count'],
                    'topics' => (int) $metrics['topic_count'],
                    'relationships' => (int) $metrics['edge_count'],
                    'anchors' => count($terrain['topic_anchors']),
                ],
                'manifestCount' => $map['corpus']['requested_manifest_count'],
            ],
            'views' => [
                'graph' => [
                    'nodes' => array_values($graph_nodes), 'edges' => $edges,
                    'citations' => (int) ($metrics['relationship_counts']['explicit-citation'] ?? 0),
                    'semantic' => !empty($map['semantic_analysis']['available']),
                ],
                'regions' => ['items' => $regions, 'total' => count($map['topic_regions'] ?? [])],
                'terrain' => ['anchors' => $anchors, 'years' => (object) $years],
                'time' => ['bins' => $bins],
                'matrix' => ['topics' => array_values($matrix_nodes), 'cells' => (object) $cells],
            ],
        ];
    }

    public static function render(): string {
        SC_Library_Knowledge_Landscape::enqueue_assets();
        wp_enqueue_style('sc-home-publication-landscape', SC_LIBRARY_URL . 'assets/css/sc-home-publication-landscape.css', ['sc-library-knowledge-landscape-v5270'], '3.0.1');
        wp_enqueue_script('sc-home-publication-landscape', SC_LIBRARY_URL . 'assets/js/sc-home-publication-landscape.js', ['sc-library-knowledge-landscape-v5270'], '3.0.1', true);
        $id = wp_unique_id('sc-home-publications-');
        $source = self::development_source();
        $origin = $source ? 'https://' . wp_parse_url($source, PHP_URL_HOST) : '';
        $analysis = add_query_arg('library_legacy', '1', $origin ? $origin . '/knowledge-libraries/' : home_url('/knowledge-libraries/')) . '#publication-corpus-analysis';
        $metrics = [
            'publication_count' => ['Publications', 'Public manifest records included in the analysis.'],
            'topic_count' => ['Topics', 'Distinct topic nodes identified in the analyzed records.'],
            'edge_count' => ['Relationships', 'Graph links include associations and documented citations. A graph link alone does not establish citation verification, causality, or scientific consensus.'],
            'terrain_anchors' => ['Terrain anchors', 'Topic points used to plot the Library’s analytical terrain.'],
        ];
        $endpoint = rest_url(SC_Library_Python_Backend::REST_NAMESPACE . self::ROUTE . '/native');
        ob_start();
        ?>
        <section id="<?php echo esc_attr($id); ?>-preview" class="sc-kl sc-hpl" style="--sc-kl-height:380px" aria-labelledby="<?php echo esc_attr($id); ?>" data-sc-hpl data-sc-kl-root data-sc-kl-async="1">
            <p class="sc-hpl__eyebrow">Publication Corpus Analysis</p>
            <h2 id="<?php echo esc_attr($id); ?>">Publication Knowledge Landscape</h2>
            <p class="sc-hpl__intro">Explore a subset of the public Research Library’s publications, topics, and recorded relationships.</p>
            <dl class="sc-hpl__metrics">
                <?php foreach ($metrics as $key => [$label,$description]) : ?>
                    <div><dt title="<?php echo esc_attr($description); ?>"><?php echo esc_html($label); ?></dt><dd data-sc-kl-metric="<?php echo esc_attr($key); ?>">—</dd><dd class="screen-reader-text"><?php echo esc_html($description); ?></dd></div>
                <?php endforeach; ?>
            </dl>
            <nav class="sc-kl__viewbar" aria-label="Library views" data-controls hidden>
                <?php foreach (self::VIEWS as $key => $label) : ?>
                    <button type="button" data-sc-kl-view="<?php echo esc_attr($key); ?>"<?php echo 'knowledge-landscape' === $key ? ' class="is-active" aria-pressed="true"' : ' aria-pressed="false"'; ?>><?php echo esc_html($label); ?></button>
                <?php endforeach; ?>
            </nav>
            <div class="sc-hpl__tools" data-tools hidden>
                <label><span class="screen-reader-text">Search the preview</span><input type="search" data-sc-kl-query-text placeholder="Find a topic or publication"></label>
                <button type="button" data-sc-kl-zoom="out" aria-label="Zoom out">−</button>
                <button type="button" data-sc-kl-zoom="in" aria-label="Zoom in">+</button>
                <button type="button" data-sc-kl-fit>Fit map</button>
                <div class="sc-kl__terrain-controls" data-sc-kl-terrain-controls hidden>
                    <label>Elevation <select data-sc-kl-elevation><option value="relationship_density">Relationship density</option><option value="publication_density">Publication density</option><option value="temporal_activity">Temporal activity</option></select></label>
                    <label>Year <input type="range" data-sc-kl-time min="0" max="0" value="0" step="1"><output data-sc-kl-time-output></output></label>
                </div>
            </div>
            <div class="sc-hpl__body">
                <div class="sc-kl__stage" tabindex="0" aria-label="Interactive Library visualization">
                    <div class="sc-kl__load-state" data-sc-kl-load-state role="status" aria-live="polite">
                        <strong data-sc-kl-load-title>Publication corpus preview</strong>
                        <span data-sc-kl-load-detail>Explore all visualizations in the complete Library analysis.</span>
                        <button type="button" data-sc-kl-retry hidden>Retry preview</button>
                    </div>
                    <svg class="sc-kl__svg" viewBox="0 0 1200 760" aria-label="Publication corpus graph"></svg>
                    <canvas class="sc-kl__terrain" data-sc-kl-terrain hidden aria-label="Interactive 4D publication knowledge terrain"></canvas>
                    <div class="sc-kl__terrain-hud" data-sc-kl-terrain-hud hidden><span data-sc-kl-terrain-year></span><span data-sc-kl-terrain-metric></span><span>Drag to orbit · Wheel to zoom</span></div>
                    <div class="sc-kl__matrix" data-sc-kl-matrix role="region" aria-label="Relationships between topics" tabindex="0" hidden></div>
                    <div class="sc-kl__axis" data-sc-kl-axis></div>
                </div>
                <details class="sc-hpl__inspector" open>
                    <summary>Research Inspector</summary>
                    <div class="sc-kl__inspector" data-sc-kl-inspector><p>Select a node to inspect its Library context.</p></div>
                </details>
            </div>
            <footer class="sc-hpl__footer">
                <div data-rotation hidden role="group" aria-label="View rotation">
                    <button type="button" data-prev aria-label="Previous view">←</button>
                    <button type="button" data-play>Pause rotation</button>
                    <button type="button" data-next aria-label="Next view">→</button>
                </div>
                <div class="sc-hpl__links">
                    <a href="<?php echo esc_url($analysis); ?>">Open full corpus analysis ↗</a>
                    <a href="<?php echo esc_url($origin ? $origin . '/publications/' : home_url('/publications/')); ?>">Browse Publications ↗</a>
                </div>
            </footer>
            <script type="application/json" class="sc-kl__data">{}</script>
            <script type="application/json" class="sc-kl__config"><?php echo wp_json_encode(['endpoint' => $endpoint, 'homepage_preview' => true], JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT); ?></script>
        </section>
        <?php
        return (string) ob_get_clean();
    }
}
