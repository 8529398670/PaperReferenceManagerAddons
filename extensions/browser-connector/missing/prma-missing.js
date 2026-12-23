// PRMA References: Get missing PDFs. Goes through the PRMA papers that have no
// PDF, opening each in a tab of this browser and saving it with the same call
// the toolbar button makes; PRMA puts the PDF under the paper already there.
// With ?list=<slug>, only that scratch list's papers: the PDF of one that is
// not in the library goes to its copy on the scratch pad.
//
// Several papers at once, but one at a time from each publisher, whose papers
// open at least PAUSE apart: only different publishers run side by side, so
// none is asked faster than before. It answers no sign-in and no browser check.
// A check sets that publisher's papers aside and leaves the tab for the person;
// a sign-in (the library proxy's, so everyone's) stops the run.
//
// The loop runs in this page, so closing the page ends it. The background half
// (prma-missing-background.js) knows which translators a tab has and starts
// the save; PRMA requests go through prma-gm-background.js.
"use strict";

const PAGE = 200;
const TABS = 4;               // open at once
const PAUSE = 20000;          // between opening two papers of one publisher
const LOAD_LIMIT = 60000;     // for a page to settle and be recognized
const SAVE_LIMIT = 180000;    // for the PDF to reach PRMA
const MAX_UNANSWERED = 5;     // checks in a row on one save, 3 s apart
const SETTLE = 3000;          // an address unchanged this long is the last redirect
const MAX_FAILED = 3;         // in a row from one publisher, then its others are left
const MAX_FAILED_ALL = 6;     // in a row from anyone, then stop
const SHOWN = 200;
// 2: before 5.0.218.18 papers were also marked failed when nothing was wrong with them.
const TRIED = "prmaMissingTried2";
const LIST = new URLSearchParams(location.search).get("list") || "";

const el = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let papers = [];
let tried = {};
let results = {};
let running = false;
let stopping = false;
let left = [];                // tabs waiting for the person
let base = "";
let key = "";
let proxy = "";

class NeedsPerson extends Error {
	constructor(message, everyone) {
		super(message);
		this.everyone = everyone;
	}
}

// A DOI's prefix is its publisher's.
const publisher = (paper) => paper.doi.toLowerCase().split("/")[0];

async function pref(name) {
	const reply = await browser.runtime.sendMessage({ prmaGm: true, op: "get", name });
	return String((reply && reply.value) || "").trim();
}

async function prma(path) {
	const reply = await browser.runtime.sendMessage({
		prmaGm: true, op: "xhr", method: "GET", url: base + path, timeout: 60000,
		headers: { Authorization: "Bearer " + key, Accept: "application/json" },
	});
	if (!reply || !reply.ok) throw new Error("PRMA could not be reached");
	if (reply.status !== 200) throw new Error("PRMA answered " + reply.status);
	return JSON.parse(reply.responseText);
}

async function background(op, tabId, scratch = "") {
	const reply = await browser.runtime.sendMessage({ prmaMissing: true, op, tabId, scratch });
	if (!reply) throw new Error("the extension did not answer: reload it");
	return reply;
}

// Chrome reads this page from the extension's folder each time, but keeps
// running the background it loaded before. After an update in place the two
// differ until the extension is reloaded, and the old background cannot save.
async function outdated() {
	const loaded = browser.runtime.getManifest().version;
	try {
		const onDisk = await (await fetch(browser.runtime.getURL("manifest.json"), { cache: "no-store" })).json();
		return onDisk.version === loaded ? "" : `The browser is still running version ${loaded} of this extension. Reload it to use ${onDisk.version}; this page opens again by itself.`;
	}
	catch (e) { return ""; }
}

// The scratch list's papers with a DOI and no PDF. scratch: the list's slug,
// for a paper only the scratch pad has.
async function readList() {
	const { list } = await prma("/api/lists/" + encodeURIComponent(LIST));
	document.title = `Get missing PDFs: ${list.name}`;
	document.querySelector("h1").textContent = document.title;
	const out = [];
	for (const row of list.doc.items) {
		const known = list.papers[row.key] || {};
		if (known.has_pdf || !row.doi || !(known.in_library || known.scratch)) continue;
		out.push({ key: row.key, title: row.title, journal: row.journal, doi: row.doi, scratch: known.scratch ? list.slug : "" });
	}
	return out;
}

async function hasPdf(paper) {
	if (!paper.scratch) return (await prma("/api/paper?key=" + encodeURIComponent(paper.key))).paper.has_pdf;
	const { list } = await prma("/api/lists/" + encodeURIComponent(paper.scratch));
	return !!(list.papers[paper.key] || {}).has_pdf;
}

async function readLibrary() {
	const out = [];
	let offset = 0;
	while (offset !== null) {
		const reply = await prma(`/api/papers?sort=added&limit=${PAGE}&offset=${offset}`);
		for (const paper of reply.papers) if (!paper.has_pdf && paper.doi) out.push(paper);
		offset = reply.next;
	}
	return out;
}

function waiting() {
	const words = el("filter").value.trim().toLowerCase();
	return papers.filter((paper) => {
		if (results[paper.key] && results[paper.key].state === "saved") return false;
		if (!el("again").checked && tried[paper.key]) return false;
		return !words || [paper.title, paper.journal, paper.doi].join(" ").toLowerCase().includes(words);
	});
}

function render() {
	const queue = waiting();
	const done = papers.filter((paper) => results[paper.key]);
	const listed = done.concat(queue.filter((paper) => !results[paper.key])).slice(0, SHOWN);
	el("rows").replaceChildren(...listed.map((paper) => {
		const row = document.createElement("tr");
		const result = results[paper.key] || { state: "", text: "" };
		for (const text of [paper.title || paper.doi, paper.journal || "", result.text]) {
			const cell = document.createElement("td");
			cell.textContent = text;
			row.append(cell);
		}
		row.lastChild.className = result.state;
		return row;
	}));
	el("start").disabled = running || !queue.length;
	el("stop").disabled = !running || stopping;
	for (const id of ["filter", "count", "again"]) el(id).disabled = running;
	return queue.length;
}

function say(text) {
	el("status").textContent = text;
}

function mark(paper, state, text) {
	results[paper.key] = { state, text };
	render();
}

async function look(tabId, doi) {
	const [reply] = await browser.scripting.executeScript({
		target: { tabId },
		args: [doi.toLowerCase()],
		func: (wanted) => {
			const text = (document.title + " " + (document.body ? document.body.innerText.slice(0, 3000) : "")).toLowerCase();
			return {
				matches: document.documentElement.outerHTML.toLowerCase().includes(wanted),
				check: /just a moment|are you a robot|verify you are human|captcha|unusual traffic|checking your browser/.test(text),
				password: !!document.querySelector("input[type=password]"),
			};
		},
	});
	return reply.result;
}

// Waits for the paper's own page, after its redirects, to be recognized.
async function settle(tabId, paper) {
	const until = Date.now() + LOAD_LIMIT;
	let address = "";
	let since = Date.now();
	let seen = null;
	while (Date.now() < until) {
		await sleep(1000);
		const tab = await browser.tabs.get(tabId);
		if (tab.url !== address || tab.status !== "complete") {
			address = tab.url;
			since = Date.now();
			continue;
		}
		if (Date.now() - since < SETTLE) continue;
		try { seen = await look(tabId, paper.doi); }
		catch (e) { continue; }
		const found = await background("translator", tabId);
		if (seen.matches && found.type && found.type !== "multiple") return;
	}
	if (seen && (seen.check || (seen.password && !seen.matches))) {
		throw new NeedsPerson(seen.check ? "the site asks for a browser check" : "the site asks you to sign in", !seen.check);
	}
	throw new Error(seen && seen.matches ? "no paper was recognized on the page" : "the page that opened is not this paper");
}

async function fetchOne(paper) {
	// Encoded whole: EZproxy's login?url= takes the rest of the address as is.
	const address = proxy + "https://doi.org/" + encodeURI(paper.doi).replace(/[?#]/g, encodeURIComponent);
	const tab = await browser.tabs.create({ url: address, active: false });
	let keep = false;
	try {
		await settle(tab.id, paper);
		mark(paper, "", "Saving…");
		await background("save", tab.id, paper.scratch);
		const until = Date.now() + SAVE_LIMIT;
		let finished = 0;
		let unanswered = 0;
		while (Date.now() < until) {
			await sleep(3000);
			let state;
			try {
				if (await hasPdf(paper)) return;
				state = await background("state", tab.id);
				unanswered = 0;
			}
			catch (e) {
				// The save goes on without these checks, and closing the tab would end it.
				if (++unanswered >= MAX_UNANSWERED) throw e;
				continue;
			}
			// PRMA lists a new PDF a few seconds after the save ends.
			if (state.done && !finished) finished = Date.now();
			if (finished && Date.now() - finished > (state.error ? 6000 : 30000)) {
				throw new Error(state.error ? `no PDF: ${state.error}` : "saved, but the page offered no PDF");
			}
		}
		throw new Error("the PDF took too long");
	}
	catch (e) {
		keep = e instanceof NeedsPerson;
		throw e;
	}
	finally {
		if (keep) left.push(tab.id);
		else await browser.tabs.remove(tab.id).catch(() => {});
	}
}

async function run() {
	const queue = waiting().slice(0, Number(el("count").value));
	const total = queue.length;
	const sites = new Map();
	for (const paper of queue) sites.set(publisher(paper), { busy: false, next: 0, failed: 0 });
	running = true;
	stopping = false;
	left = [];
	let saved = 0;
	let ended = 0;
	let failed = 0;
	let aside = 0;
	let why = "";

	const progress = () => {
		if (!stopping) say(`${ended} of ${total} done, ${saved} PDF${saved === 1 ? "" : "s"} saved`);
	};
	const stop = (reason) => {
		why = why || reason;
		stopping = true;
	};
	const setAside = (site, reason) => {
		for (let i = queue.length - 1; i >= 0; i--) {
			if (publisher(queue[i]) !== site) continue;
			mark(queue[i], "failed", reason);
			queue.splice(i, 1);
			aside++;
		}
	};

	async function one(paper) {
		const name = publisher(paper);
		const site = sites.get(name);
		site.busy = true;
		site.next = Date.now() + PAUSE;
		mark(paper, "", "Opening…");
		try {
			await fetchOne(paper);
			saved++;
			failed = site.failed = 0;
			delete tried[paper.key];
			mark(paper, "saved", "PDF saved");
		}
		catch (e) {
			mark(paper, "failed", e.message);
			if (e instanceof NeedsPerson) {
				if (e.everyone) stop(`Stopped: ${e.message}. Finish it in the tab left open, then press Start.`);
				else setAside(name, `Left: ${e.message}`);
			}
			else {
				tried[paper.key] = Date.now();
				if (++site.failed >= MAX_FAILED) setAside(name, `Left: ${site.failed} in a row from this publisher failed`);
				if (++failed >= MAX_FAILED_ALL) stop(`Stopped after ${failed} papers in a row failed.`);
			}
		}
		finally {
			ended++;
			site.busy = false;
			await browser.storage.local.set({ [TRIED]: tried });
		}
	}

	// Each lane takes the next paper whose publisher is free, and waits while
	// there is none.
	async function lane() {
		while (!stopping && queue.length) {
			const i = queue.findIndex((paper) => {
				const site = sites.get(publisher(paper));
				return !site.busy && Date.now() >= site.next;
			});
			if (i < 0) {
				await sleep(500);
				continue;
			}
			const [paper] = queue.splice(i, 1);
			await one(paper);
			progress();
		}
	}

	progress();
	await Promise.all(Array.from({ length: TABS }, lane));
	running = false;
	const remaining = render();
	if (!why && left.length) why = "Done, but a site asks for a browser check. Finish it in the tab left open, then press Start.";
	say(`${why || (stopping ? "Stopped." : "Done.")} ${saved} PDF${saved === 1 ? "" : "s"} saved, ${remaining} still to try${aside ? `, ${aside} of them left for now` : ""}.`);
	if (left.length) await browser.tabs.update(left[0], { active: true }).catch(() => {});
}

async function start() {
	const old = await outdated();
	if (old) {
		say(old);
		el("reload").hidden = false;
		return;
	}
	[base, key, proxy] = await Promise.all([pref("prmaBase"), pref("prmaKey"), pref("proxyBase")]);
	base = base.replace(/\/+$/, "");
	if (!base || !key) {
		say("Set your PRMA address and API key in the extension's settings first.");
		return;
	}
	tried = (await browser.storage.local.get(TRIED))[TRIED] || {};
	try { papers = await (LIST ? readList() : readLibrary()); }
	catch (e) {
		say(e.message);
		return;
	}
	const remaining = render();
	say(`${papers.length} ${papers.length === 1 ? "paper" : "papers"} with a DOI and no PDF, ${remaining} still to try.`);
}

if (LIST) say("Reading the list\u2026");
el("start").addEventListener("click", run);
el("reload").addEventListener("click", async () => {
	// prma-missing-background.js opens the page again once the extension is back.
	await browser.storage.local.set({ prmaMissingReopen: LIST || true });
	browser.runtime.reload();
});
el("stop").addEventListener("click", () => {
	stopping = true;
	say("Stopping after the papers that are open…");
	render();
});
el("filter").addEventListener("input", render);
el("again").addEventListener("change", render);
window.addEventListener("beforeunload", (event) => { if (running) event.preventDefault(); });
start();
