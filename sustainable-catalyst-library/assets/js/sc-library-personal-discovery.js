/*!
 * SC-DISCOVERY-01 R2 — opt-in, device-local personalized discovery (Publications page).
 *
 * Uses only the public R1 recommendation manifest (identical for every visitor) and the
 * visitor's own choices kept in this browser's localStorage after they opt in.
 * Nothing about the visitor is sent anywhere: the manifest request carries no
 * parameters and no cookies, and no other request is made.
 *
 * Core (pure, testable in Node): SCDiscoveryCore. UI: mounts on [data-sc-discovery].
 */
(function (root, factory) {
	var core = factory();
	if (typeof module === 'object' && module.exports) {
		module.exports = core;
	} else {
		root.SCDiscoveryCore = core;
	}
}(typeof self !== 'undefined' ? self : this, function () {
	'use strict';

	var STATE_VERSION = 1;
	var LIMIT = 6;
	var RECENT_MAX = 20;
	var DECAY = 0.8;
	var INTEREST_BOOST = 1.3;
	var MAX_PER_SERIES = 2;

	function emptyState() {
		return { v: STATE_VERSION, optedIn: false, history: true, interests: { fields: [], series: [] }, recent: [] };
	}

	function normalizeState(raw) {
		var s = emptyState();
		if (!raw || typeof raw !== 'object' || raw.v !== STATE_VERSION) { return s; }
		s.optedIn = raw.optedIn === true;
		s.history = raw.history !== false;
		s.since = typeof raw.since === 'number' ? raw.since : undefined;
		var i = raw.interests || {};
		s.interests.fields = Array.isArray(i.fields) ? i.fields.filter(isText).slice(0, 50) : [];
		s.interests.series = Array.isArray(i.series) ? i.series.filter(isText).slice(0, 200) : [];
		s.recent = Array.isArray(raw.recent) ? raw.recent.filter(function (r) {
			return r && typeof r.id === 'number' && r.id > 0;
		}).slice(0, RECENT_MAX) : [];
		return s;
	}

	function isText(v) { return typeof v === 'string' && v.length > 0 && v.length < 200; }

	function tagKey(name) { return String(name).toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim(); }

	/** Build lookup structures from the revalidated manifest. */
	function indexManifest(m) {
		var byId = {}, related = {}, inDegree = {}, seriesField = {}, seriesMembers = {}, adjacency = {};
		var base = String(m.base || '');
		(m.publications || []).forEach(function (row) {
			var p = {
				id: row[0], title: row[1], url: /^https?:/.test(row[2]) ? row[2] : base + row[2],
				field: m.fields[row[3]], series: m.series[row[4]],
				tags: (row[5] || []).map(function (t) { return m.tags ? m.tags[t] : t; }).filter(isText),
				published: row[6] || ''
			};
			byId[p.id] = p;
			seriesField[p.series] = p.field;
			(seriesMembers[p.series] = seriesMembers[p.series] || []).push(p.id);
		});
		Object.keys(m.related || {}).forEach(function (seed) {
			var sid = Number(seed);
			if (!byId[sid]) { return; }
			related[sid] = (m.related[seed] || []).filter(function (r) { return byId[r[0]] && r[0] !== sid; }).map(function (r) {
				inDegree[r[0]] = (inDegree[r[0]] || 0) + 1;
				var a = byId[sid].series, b = byId[r[0]].series;
				if (a !== b) {
					adjacency[a] = adjacency[a] || {};
					adjacency[a][b] = (adjacency[a][b] || 0) + 1;
				}
				return { id: r[0], score: Number(r[1]) || 0, codes: (r[2] || []).map(function (c) { return m.reason_codes[c]; }) };
			});
		});
		var fields = {};
		Object.keys(seriesField).forEach(function (series) {
			var f = seriesField[series];
			(fields[f] = fields[f] || []).push(series);
		});
		Object.keys(fields).forEach(function (f) { fields[f].sort(); });
		return { byId: byId, related: related, inDegree: inDegree, seriesField: seriesField, seriesMembers: seriesMembers, adjacency: adjacency, fields: fields };
	}

	function reasonText(idx, code, from, to) {
		var a = idx.byId[from], b = idx.byId[to];
		if (code === 'same_series') { return 'Same series: ' + b.series; }
		if (code === 'same_field') { return 'Same field: ' + b.field; }
		if (code === 'shared_tags') {
			var keys = {};
			a.tags.forEach(function (t) { keys[tagKey(t)] = true; });
			var shared = b.tags.filter(function (t) { return keys[tagKey(t)]; }).slice(0, 2);
			return shared.length ? 'Shares topics: ' + shared.join(', ') : '';
		}
		if (code === 'similar_text') { return 'Similar subject matter'; }
		return '';
	}

	function relationWhy(idx, edge, from) {
		return edge.codes.map(function (c) { return reasonText(idx, c, from, edge.id); }).filter(Boolean).slice(0, 2).join(' · ');
	}

	/** Read publications plus any ids already shown elsewhere on the page. */
	function readSet(state, exclude) {
		var seen = {};
		state.recent.forEach(function (r) { seen[r.id] = true; });
		(exclude || []).forEach(function (id) { seen[id] = true; });
		return seen;
	}

	function recentIds(idx, state) {
		return state.recent.map(function (r) { return r.id; }).filter(function (id) { return idx.byId[id]; });
	}

	function inInterests(state, pub) {
		return state.interests.series.indexOf(pub.series) !== -1 || state.interests.fields.indexOf(pub.field) !== -1;
	}

	/** Prefer variety (at most MAX_PER_SERIES per series), then fill remaining slots in rank order. */
	function diversify(candidates, limit) {
		var perSeries = {}, out = [], skipped = [];
		candidates.forEach(function (c) {
			if (out.length >= limit) { return; }
			var s = c.pub.series;
			if ((perSeries[s] || 0) >= MAX_PER_SERIES) { skipped.push(c); return; }
			perSeries[s] = (perSeries[s] || 0) + 1;
			out.push(c);
		});
		for (var i = 0; i < skipped.length && out.length < limit; i++) { out.push(skipped[i]); }
		return out;
	}

	function item(pub, why, source) {
		return { id: pub.id, title: pub.title, url: pub.url, field: pub.field, series: pub.series, why: why, source: source || null };
	}

	/** Related to your recent reading: R1 lists of the latest reads, unchanged in order. */
	function recentReading(idx, state, limit) {
		limit = limit || LIMIT;
		var seen = readSet(state), out = [], used = {};
		recentIds(idx, state).slice(0, 3).forEach(function (src) {
			(idx.related[src] || []).forEach(function (edge) {
				if (out.length >= limit || seen[edge.id] || used[edge.id]) { return; }
				var why = relationWhy(idx, edge, src);
				if (!why) { return; }
				used[edge.id] = true;
				out.push(item(idx.byId[edge.id], 'Because you read “' + idx.byId[src].title + '”: ' + why, src));
			});
		});
		return out;
	}

	/** Recommended for you: R1 scores aggregated over recent reads, nudged toward chosen interests. */
	function recommended(idx, state, limit, exclude) {
		limit = limit || LIMIT;
		var seen = readSet(state, exclude), score = {}, best = {};
		recentIds(idx, state).slice(0, 10).forEach(function (src, i) {
			var w = Math.pow(DECAY, i);
			(idx.related[src] || []).forEach(function (edge) {
				if (seen[edge.id]) { return; }
				var s = w * edge.score;
				score[edge.id] = (score[edge.id] || 0) + s;
				if (!best[edge.id] || s > best[edge.id].s) { best[edge.id] = { s: s, src: src, edge: edge }; }
			});
		});
		var hasInterests = state.interests.series.length || state.interests.fields.length;
		if (hasInterests) {
			Object.keys(score).forEach(function (id) {
				if (inInterests(state, idx.byId[id])) { score[id] *= INTEREST_BOOST; }
			});
			// Interests without reading history: the publications other work in that area points to most.
			if (!Object.keys(score).length) {
				Object.keys(idx.byId).forEach(function (id) {
					var p = idx.byId[id];
					if (!seen[id] && inInterests(state, p) && idx.inDegree[id]) { score[id] = idx.inDegree[id]; }
				});
			}
		}
		var ranked = Object.keys(score).sort(function (a, b) { return score[b] - score[a] || Number(a) - Number(b); }).map(function (id) {
			var pub = idx.byId[id], why;
			if (best[id]) {
				why = 'Because you read “' + idx.byId[best[id].src].title + '”: ' + relationWhy(idx, best[id].edge, best[id].src);
				if (inInterests(state, pub)) { why += ' · In your interests'; }
			} else {
				why = 'In your interests (' + pub.series + '): linked from ' + idx.inDegree[id] + ' related publications';
			}
			return { pub: pub, why: why, src: best[id] ? best[id].src : null };
		});
		return diversify(ranked, limit).map(function (c) { return item(c.pub, c.why, c.src); });
	}

	/** Publications in the selected fields and series, newest first, alternating between interests. */
	function interestPicks(idx, state, limit, exclude) {
		limit = limit || LIMIT;
		var seen = readSet(state, exclude), groups = [];
		state.interests.series.forEach(function (s) {
			if (idx.seriesMembers[s]) { groups.push({ label: s, ids: idx.seriesMembers[s] }); }
		});
		state.interests.fields.forEach(function (f) {
			var ids = [];
			(idx.fields[f] || []).forEach(function (s) { ids = ids.concat(idx.seriesMembers[s] || []); });
			if (ids.length) { groups.push({ label: f, ids: ids }); }
		});
		groups.forEach(function (g) {
			g.ids = g.ids.filter(function (id) { return !seen[id]; }).sort(function (a, b) {
				var pa = idx.byId[a].published, pb = idx.byId[b].published;
				return pa < pb ? 1 : pa > pb ? -1 : a - b;
			});
		});
		var out = [], used = {}, round = 0, added = true;
		while (out.length < limit && added) {
			added = false;
			groups.forEach(function (g) {
				var id = g.ids[round];
				if (id !== undefined && out.length < limit && !used[id]) {
					used[id] = true; added = true;
					var p = idx.byId[id];
					out.push(item(p, 'In your interests: ' + g.label + (p.published ? ' · Published ' + p.published.slice(0, 7) : '')));
				} else if (id !== undefined) { added = true; }
			});
			round++;
		}
		return out;
	}

	/** Adjacent topics: series that publications in your areas most often point to. */
	function adjacentTopics(idx, state, limit) {
		limit = limit || 4;
		var mine = {};
		state.interests.series.forEach(function (s) { mine[s] = true; });
		state.interests.fields.forEach(function (f) { (idx.fields[f] || []).forEach(function (s) { mine[s] = true; }); });
		recentIds(idx, state).slice(0, 10).forEach(function (id) { mine[idx.byId[id].series] = true; });
		var weight = {}, via = {};
		Object.keys(mine).forEach(function (s) {
			var adj = idx.adjacency[s] || {};
			Object.keys(adj).forEach(function (t) {
				if (mine[t]) { return; }
				weight[t] = (weight[t] || 0) + adj[t];
				if (!via[t] || adj[t] > via[t].n) { via[t] = { from: s, n: adj[t] }; }
			});
		});
		var seen = readSet(state);
		return Object.keys(weight).sort(function (a, b) { return weight[b] - weight[a] || (a < b ? -1 : 1); }).slice(0, limit).map(function (s) {
			var pick = (idx.seriesMembers[s] || []).filter(function (id) { return !seen[id]; })
				.sort(function (a, b) { return (idx.inDegree[b] || 0) - (idx.inDegree[a] || 0) || a - b; })[0];
			return {
				series: s, field: idx.seriesField[s], connections: weight[s],
				why: 'Often connected to ' + via[s].from + ' (' + weight[s] + ' related link' + (weight[s] === 1 ? '' : 's') + ')',
				start: pick ? item(idx.byId[pick], 'A central publication in ' + s) : null
			};
		});
	}

	function remember(state, id, now) {
		if (!state.optedIn || state.history === false) { return state; }
		var r = state.recent.filter(function (x) { return x.id !== id; });
		r.unshift({ id: id, t: now });
		state.recent = r.slice(0, RECENT_MAX);
		return state;
	}

	return {
		STATE_VERSION: STATE_VERSION, emptyState: emptyState, normalizeState: normalizeState, indexManifest: indexManifest,
		recentReading: recentReading, recommended: recommended, interestPicks: interestPicks, adjacentTopics: adjacentTopics,
		reasonText: reasonText, remember: remember
	};
}));

(function () {
	'use strict';
	if (typeof document === 'undefined' || typeof window === 'undefined') { return; }
	var core = window.SCDiscoveryCore, config = window.scLibraryDiscovery || {};
	var mount = document.querySelector('[data-sc-discovery]');
	if (!core || !mount || !config.manifestUrl) { return; }
	var body = mount.querySelector('[data-sc-discovery-body]');
	var KEY = config.storageKey || 'sc-discovery/v1';
	var storageOk = true;
	var manifest = null, idx = null, loading = null;

	function load() {
		try { return core.normalizeState(JSON.parse(window.localStorage.getItem(KEY) || 'null')); } catch (e) { storageOk = false; return core.emptyState(); }
	}
	function save(state) {
		try { window.localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { storageOk = false; }
	}
	function erase() {
		try { window.localStorage.removeItem(KEY); } catch (e) { /* nothing stored */ }
	}

	function el(tag, cls, text) {
		var n = document.createElement(tag);
		if (cls) { n.className = cls; }
		if (text !== undefined && text !== null) { n.textContent = text; }
		return n;
	}
	function button(label, cls, onClick) {
		var b = el('button', 'sc-discovery__button' + (cls ? ' ' + cls : ''), label);
		b.type = 'button';
		b.addEventListener('click', onClick);
		return b;
	}

	function fetchManifest() {
		if (idx) { return Promise.resolve(idx); }
		if (loading) { return loading; }
		loading = window.fetch(config.manifestUrl, { credentials: 'omit', headers: { Accept: 'application/json' } }).then(function (r) {
			if (!r.ok) { throw new Error('unavailable'); }
			return r.json();
		}).then(function (m) {
			if (!m || m.schema !== 'sc-library-discovery-manifest/1.0') { throw new Error('schema'); }
			manifest = m; idx = core.indexManifest(m); return idx;
		});
		loading.catch(function () { loading = null; });
		return loading;
	}

	function renderOptIn(state) {
		body.textContent = '';
		var wrap = el('div', 'sc-discovery__optin');
		var list = el('ul', 'sc-discovery__promises');
		[
			'Suggestions related to what you have recently read on this site',
			'Publications in the fields and series you choose',
			'Adjacent research areas worth exploring, with the reason for every suggestion'
		].forEach(function (t) { list.appendChild(el('li', null, t)); });
		wrap.appendChild(list);
		var privacy = el('p', 'sc-discovery__privacy', 'Off until you turn it on. Your choices and the titles you read are stored only in this browser. Nothing is sent to Sustainable Catalyst or anyone else, and you can erase it at any time.');
		wrap.appendChild(privacy);
		if (!storageOk) {
			wrap.appendChild(el('p', 'sc-discovery__notice', 'This browser is not allowing local storage, so personalization cannot be turned on here.'));
		} else {
			var on = button('Turn on personalized discovery', 'sc-discovery__button--primary', function () {
				var s = core.emptyState(); s.optedIn = true; s.since = Math.floor(Date.now() / 1000);
				var current = core.normalizeState(state);
				s.interests = current.interests;
				save(s);
				render(true);
			});
			wrap.appendChild(on);
		}
		body.appendChild(wrap);
	}

	function itemList(items, emptyText) {
		if (!items.length) { return el('p', 'sc-discovery__empty', emptyText); }
		var ul = el('ul', 'sc-discovery__list');
		items.forEach(function (it) {
			var li = el('li', 'sc-discovery__item');
			var a = el('a', 'sc-discovery__link', it.title);
			a.href = it.url;
			li.appendChild(a);
			li.appendChild(el('span', 'sc-discovery__meta', it.field + ' · ' + it.series));
			var why = el('span', 'sc-discovery__why');
			why.appendChild(el('span', 'sc-discovery__why-label', 'Why: '));
			why.appendChild(document.createTextNode(it.why));
			li.appendChild(why);
			ul.appendChild(li);
		});
		return ul;
	}

	function panel(id, title, content) {
		var sec = el('section', 'sc-discovery__panel');
		var h = el('h4', null, title);
		h.id = mount.id + '-' + id;
		h.tabIndex = -1;
		sec.setAttribute('aria-labelledby', h.id);
		sec.appendChild(h);
		sec.appendChild(content);
		return sec;
	}

	function interestsEditor(state) {
		var det = el('details', 'sc-discovery__interests');
		if (!state.interests.fields.length && !state.interests.series.length && !state.recent.length) { det.open = true; }
		var sum = el('summary', null, 'Choose research interests');
		sum.appendChild(el('small', null, state.interests.fields.length + state.interests.series.length + ' selected'));
		det.appendChild(sum);
		var grid = el('div', 'sc-discovery__interest-grid');
		Object.keys(idx.fields).sort().forEach(function (field) {
			var fs = el('fieldset', 'sc-discovery__field');
			var legend = el('legend');
			var fl = el('label');
			var fc = el('input'); fc.type = 'checkbox'; fc.checked = state.interests.fields.indexOf(field) !== -1;
			fc.addEventListener('change', function () { toggle('fields', field, fc.checked); });
			fl.appendChild(fc); fl.appendChild(document.createTextNode(' ' + field + ' (all series)'));
			legend.appendChild(fl); fs.appendChild(legend);
			var series = el('div', 'sc-discovery__series');
			idx.fields[field].forEach(function (s) {
				var l = el('label');
				var c = el('input'); c.type = 'checkbox'; c.checked = state.interests.series.indexOf(s) !== -1;
				c.addEventListener('change', function () { toggle('series', s, c.checked); });
				l.appendChild(c); l.appendChild(document.createTextNode(' ' + s));
				series.appendChild(l);
			});
			fs.appendChild(series);
			grid.appendChild(fs);
		});
		det.appendChild(grid);
		return det;
	}

	function toggle(kind, value, on) {
		var s = load();
		var list = s.interests[kind].filter(function (v) { return v !== value; });
		if (on) { list.push(value); }
		s.interests[kind] = list;
		save(s);
		renderPersonal(s, false, kind + ':' + value);
	}

	function controls(state) {
		var box = el('div', 'sc-discovery__controls');
		box.appendChild(el('p', 'sc-discovery__stored', 'Stored in this browser only: ' + (state.interests.fields.length + state.interests.series.length) + ' interests, ' + state.recent.length + ' recently read publications' + (state.history === false ? ' (reading history paused)' : '') + '.'));
		var row = el('div', 'sc-discovery__control-row');
		row.appendChild(button(state.history === false ? 'Resume reading history' : 'Pause reading history', '', function () {
			var s = load(); s.history = s.history === false; save(s); renderPersonal(s, false);
		}));
		row.appendChild(button('Clear reading history', '', function () {
			var s = load(); s.recent = []; save(s); renderPersonal(s, false);
		}));
		row.appendChild(button('Turn off and erase', 'sc-discovery__button--quiet', function () {
			erase();
			render(false);
			var first = body.querySelector('button');
			if (first) { first.focus(); }
		}));
		box.appendChild(row);
		return box;
	}

	function adjacentList(topics) {
		if (!topics.length) { return el('p', 'sc-discovery__empty', 'Choose an interest or read a publication to see neighbouring research areas.'); }
		var ul = el('ul', 'sc-discovery__list sc-discovery__list--topics');
		topics.forEach(function (t) {
			var li = el('li', 'sc-discovery__item');
			li.appendChild(el('strong', 'sc-discovery__topic', t.series));
			li.appendChild(el('span', 'sc-discovery__meta', t.field));
			var why = el('span', 'sc-discovery__why');
			why.appendChild(el('span', 'sc-discovery__why-label', 'Why: '));
			why.appendChild(document.createTextNode(t.why));
			li.appendChild(why);
			if (t.start) {
				var a = el('a', 'sc-discovery__link sc-discovery__link--small', 'Start with: ' + t.start.title);
				a.href = t.start.url;
				li.appendChild(a);
			}
			li.appendChild(button('Add ' + t.series + ' to my interests', 'sc-discovery__button--small', function () { toggle('series', t.series, true); }));
			ul.appendChild(li);
		});
		return ul;
	}

	function renderPersonal(state, focusFirst, restoreFocusKey) {
		var active = document.activeElement && mount.contains(document.activeElement) ? document.activeElement : null;
		var detailsOpen = !!body.querySelector('.sc-discovery__interests[open]');
		body.textContent = '';
		body.appendChild(interestsEditor(state));
		if (detailsOpen) { body.querySelector('.sc-discovery__interests').open = true; }
		var grid = el('div', 'sc-discovery__grid');
		// Each panel skips what an earlier panel already shows, so the four lists stay distinct.
		var recent = core.recentReading(idx, state);
		var shown = recent.map(function (i) { return i.id; });
		var forYou = core.recommended(idx, state, 6, shown);
		shown = shown.concat(forYou.map(function (i) { return i.id; }));
		var picks = core.interestPicks(idx, state, 6, shown);
		grid.appendChild(panel('for-you', 'Recommended for you', itemList(forYou, state.recent.length ? 'You have seen our closest matches in your recent reading; choose an interest for more.' : 'Read a publication or choose an interest to get recommendations.')));
		grid.appendChild(panel('recent', 'Related to your recent reading', itemList(recent, state.history === false ? 'Reading history is paused.' : 'Publications you read on this site will appear here as starting points.')));
		grid.appendChild(panel('interests', 'In your research interests', itemList(picks, 'Choose fields or series above.')));
		grid.appendChild(panel('adjacent', 'Explore adjacent topics', adjacentList(core.adjacentTopics(idx, state))));
		body.appendChild(grid);
		body.appendChild(el('p', 'sc-discovery__method', 'Suggestions reuse the Library’s related-publication links (shared topics, series and subject matter). They are worked out in this browser; the full catalogue below is unchanged.'));
		body.appendChild(controls(state));
		if (focusFirst) {
			var h = body.querySelector('h4');
			if (h) { h.focus(); }
		} else if (restoreFocusKey) {
			var editor = body.querySelector('.sc-discovery__interests');
			if (editor) { editor.open = true; }
		}
		if (active && !body.contains(active) && restoreFocusKey) {
			var summary = body.querySelector('.sc-discovery__interests summary');
			if (summary) { summary.focus(); }
		}
	}

	function render(focusFirst) {
		var state = load();
		if (!state.optedIn) { renderOptIn(state); return; }
		body.textContent = '';
		body.appendChild(el('p', 'sc-discovery__status', 'Loading your discovery…'));
		fetchManifest().then(function () { renderPersonal(load(), focusFirst); }).catch(function () {
			body.textContent = '';
			body.appendChild(el('p', 'sc-discovery__notice', 'Personal discovery is unavailable right now. The complete catalogue below is unaffected.'));
			body.appendChild(controls(load()));
		});
	}

	mount.hidden = false;
	render(false);
}());
