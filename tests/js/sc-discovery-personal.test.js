// SC-DISCOVERY-01 R2: personal discovery core (node --test tests/js/)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const SRC = path.join(__dirname, '../../sustainable-catalyst-library/assets/js/sc-library-personal-discovery.js');
const core = require(SRC);

// Fields: 0 Natural Science, 1 Sustainable Systems. Series: 0 Chemistry, 1 Physics, 2 Sustainable Development, 3 Ecology
function manifest() {
	return {
		schema: 'sc-library-discovery-manifest/1.0',
		base: 'https://example.test',
		fields: ['Natural Science', 'Sustainable Systems'],
		series: ['Chemistry', 'Physics', 'Sustainable Development', 'Ecology'],
		tags: ['Phosphorus', 'Nitrogen', 'Energy', 'Agriculture'],
		reason_codes: ['shared_tags', 'same_series', 'same_field', 'similar_text'],
		publications: [
			[1, 'Soil Chemistry', '/soil/', 0, 0, [0, 1], '2026-01-01'],
			[2, 'Water Chemistry', '/water/', 0, 0, [0], '2026-03-01'],
			[3, 'Atmospheric Chemistry', '/air/', 0, 0, [1], '2026-02-01'],
			[4, 'Nutrient Cycles in Agriculture', '/agri/', 1, 2, [0, 3], '2026-04-01'],
			[5, 'Thermodynamics', '/thermo/', 0, 1, [2], '2026-05-01'],
			[6, 'Food Systems', '/food/', 1, 2, [3], '2026-06-01'],
			[7, 'Wetland Ecology', '/wetland/', 1, 3, [1], '2026-07-01'],
		],
		related: {
			1: [[2, 0.5, [1, 0]], [3, 0.4, [1]], [4, 0.35, [0, 3]], [5, 0.2, [2]]],
			2: [[1, 0.5, [1, 0]], [4, 0.3, [0]], [7, 0.2, [3]]],
			4: [[6, 0.45, [1]], [1, 0.35, [0]], [7, 0.25, [3]]],
			5: [[3, 0.3, [2]]],
			6: [[4, 0.45, [1]]],
			7: [[4, 0.25, [3]], [99, 0.9, [1]]], // 99 is not in the manifest: must be ignored
		},
	};
}

function state(extra) {
	return Object.assign(core.emptyState(), { optedIn: true }, extra || {});
}

test('state normalization rejects foreign or malformed data', () => {
	assert.equal(core.normalizeState(null).optedIn, false);
	assert.equal(core.normalizeState({ v: 2, optedIn: true }).optedIn, false);
	const s = core.normalizeState({ v: 1, optedIn: true, recent: [{ id: 3 }, { id: 'x' }, null, { id: -1 }], interests: { series: ['Chemistry', 5], fields: 'x' } });
	assert.deepEqual(s.recent, [{ id: 3 }]);
	assert.deepEqual(s.interests, { fields: [], series: ['Chemistry'] });
});

test('index ignores unknown ids and builds series adjacency', () => {
	const idx = core.indexManifest(manifest());
	assert.equal(idx.byId[1].url, 'https://example.test/soil/');
	assert.ok(!idx.related[7].some((e) => e.id === 99));
	assert.equal(idx.adjacency['Chemistry']['Sustainable Development'], 2);
	assert.deepEqual(idx.fields['Natural Science'], ['Chemistry', 'Physics']);
});

test('related to recent reading follows R1 order, excludes read items, explains each', () => {
	const idx = core.indexManifest(manifest());
	const items = core.recentReading(idx, state({ recent: [{ id: 1, t: 1 }] }));
	assert.deepEqual(items.map((i) => i.id), [2, 3, 4, 5]);
	assert.match(items[0].why, /^Because you read “Soil Chemistry”: Same series: Chemistry · Shares topics: Phosphorus$/);
	assert.equal(items[3].why, 'Because you read “Soil Chemistry”: Same field: Natural Science');
	const afterReading2 = core.recentReading(idx, state({ recent: [{ id: 2, t: 2 }, { id: 1, t: 1 }] }));
	assert.ok(!afterReading2.some((i) => i.id === 1 || i.id === 2));
});

test('recommended aggregates R1 scores, boosts interests and caps series', () => {
	const idx = core.indexManifest(manifest());
	const plain = core.recommended(idx, state({ recent: [{ id: 1, t: 2 }, { id: 2, t: 1 }] }));
	assert.equal(plain[0].id, 4); // linked from both reads: 0.35 + 0.8*0.3
	assert.ok(plain.every((i) => i.id !== 1 && i.id !== 2));
	// variety first: the first two Chemistry items are followed by other series before a third Chemistry item
	const firstThreeSeries = plain.slice(0, 4).map((i) => i.series);
	assert.ok(firstThreeSeries.filter((x) => x === 'Chemistry').length <= 2);
	const boosted = core.recommended(idx, state({ recent: [{ id: 1, t: 1 }], interests: { fields: [], series: ['Physics'] } }));
	assert.equal(boosted.find((i) => i.id === 5).why.endsWith('In your interests'), true);
});

test('interests without history recommend the most linked publications in that area', () => {
	const idx = core.indexManifest(manifest());
	const items = core.recommended(idx, state({ interests: { fields: [], series: ['Sustainable Development'] } }));
	assert.deepEqual(items.map((i) => i.id), [4, 6]); // only two publications in that series have inbound links
	assert.match(items[0].why, /^In your interests \(Sustainable Development\): linked from 4 related publications$/);
});

test('interest picks are newest first and alternate between interests', () => {
	const idx = core.indexManifest(manifest());
	const items = core.interestPicks(idx, state({ interests: { fields: ['Sustainable Systems'], series: ['Chemistry'] } }));
	assert.deepEqual(items.map((i) => i.id), [2, 7, 3, 6, 1, 4]);
	assert.match(items[0].why, /^In your interests: Chemistry · Published 2026-03$/);
});

test('adjacent topics come from cross-series R1 links and exclude known areas', () => {
	const idx = core.indexManifest(manifest());
	const topics = core.adjacentTopics(idx, state({ interests: { fields: [], series: ['Chemistry'] } }));
	assert.equal(topics[0].series, 'Sustainable Development');
	assert.equal(topics[0].start.id, 4);
	assert.ok(!topics.some((t) => t.series === 'Chemistry'));
	assert.match(topics[0].why, /^Often connected to Chemistry \(2 related links\)$/);
});

test('remember respects opt-in and paused history', () => {
	assert.deepEqual(core.remember(core.emptyState(), 5, 10).recent, []);
	assert.deepEqual(core.remember(state({ history: false }), 5, 10).recent, []);
	const s = core.remember(state({ recent: [{ id: 5, t: 1 }, { id: 6, t: 2 }] }), 5, 10);
	assert.deepEqual(s.recent.map((r) => r.id), [5, 6]);
});

test('privacy: the script makes one parameterless, cookieless request and nothing else', () => {
	const src = fs.readFileSync(SRC, 'utf8');
	assert.equal((src.match(/\bfetch\(/g) || []).length, 1);
	assert.match(src, /credentials: 'omit'/);
	for (const banned of ['XMLHttpRequest', 'sendBeacon', 'document.cookie', 'innerHTML', 'eval(', 'new Function', 'navigator.userAgent', 'gtag', 'dataLayer']) {
		assert.ok(!src.includes(banned), banned);
	}
	assert.ok(!/manifestUrl\s*\+/.test(src), 'manifest URL must not carry visitor data');
});

test('a single-series interest still fills the list (variety is a preference, not a cap)', () => {
	const m = manifest();
	for (let i = 0; i < 6; i++) {
		m.publications.push([20 + i, 'Chem ' + i, '/c' + i + '/', 0, 0, [0], '2026-01-0' + (i + 1)]);
		m.related['2'].push([20 + i, 0.1, [1]]);
	}
	const idx = core.indexManifest(m);
	const items = core.recommended(idx, state({ interests: { fields: [], series: ['Chemistry'] } }));
	assert.equal(items.length, 6);
});

test('panels can exclude publications already shown elsewhere', () => {
	const idx = core.indexManifest(manifest());
	const st = state({ recent: [{ id: 1, t: 1 }], interests: { fields: [], series: ['Chemistry'] } });
	const recent = core.recentReading(idx, st).map((i) => i.id);
	const forYou = core.recommended(idx, st, 6, recent).map((i) => i.id);
	assert.ok(forYou.every((id) => !recent.includes(id)));
	const picks = core.interestPicks(idx, st, 6, recent.concat(forYou)).map((i) => i.id);
	assert.ok(picks.every((id) => !recent.includes(id) && !forYou.includes(id)));
});
