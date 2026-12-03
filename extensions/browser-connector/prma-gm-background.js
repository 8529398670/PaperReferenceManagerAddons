// PRMA References: background side of prma-gm-shim.js, for the DOI buttons
// (extensions/userscripts/doi-button.user.js) running as a content script.
//
// Messages are objects with prmaGm: true. Zotero's own messages are arrays and
// its listener ignores everything else, so the two never meet.
//
//   { op: "get", name }          -> { value }
//   { op: "set", name, value }   -> {}
//   { op: "xhr", method, url, headers, data, timeout }
//                                -> { ok: true, status, responseText }
//                                 | { ok: false, error: "timeout" | "network" | "refused" }
//
// The script's PRMA address and key are the extension's prma.url and prma.key,
// so the Options page and the in-page settings dialog edit the same values. The
// Options page also has the library proxy and the on/off switch (doiButtons).
// Requests are limited to http(s) URLs under /api/: the script only talks to
// PRMA's API, and nothing else should use this to fetch on a page's behalf.

( function () {
  "use strict";

  // The script's setting names -> the extension's prefs (defaults in zotero.js).
  const PREFS = {
    prmaBase: "prma.url" , prmaKey: "prma.key" , proxyBase: "prma.proxyBase" , doiButtons: "prma.doiButtons" ,
  };
  // The ones the in-page dialog may change; the on/off switch is the Options page's.
  const WRITABLE = new Set( [ "prmaBase" , "prmaKey" , "proxyBase" ] );

  function allowedUrl ( raw ) {
    try {
      const u = new URL( raw );
      return ( u.protocol === "https:" || u.protocol === "http:" ) && /\/api\//.test( u.pathname );
    } catch ( e ) { return false; }
  }

  async function xhr ( msg ) {
    if ( !allowedUrl( msg.url ) ) return { ok: false , error: "refused" };
    const ctl = new AbortController();
    let timedOut = false;
    const timer = msg.timeout > 0 ? setTimeout( () => { timedOut = true; ctl.abort(); } , msg.timeout ) : null;
    try {
      const r = await fetch( msg.url , {
        method: msg.method ,
        headers: msg.headers ,
        body: msg.data == null ? undefined : msg.data ,
        credentials: "omit" ,
        cache: "no-store" ,
        signal: ctl.signal ,
      } );
      return { ok: true , status: r.status , responseText: await r.text() };
    } catch ( e ) {
      return { ok: false , error: timedOut ? "timeout" : "network" };
    } finally {
      if ( timer ) clearTimeout( timer );
    }
  }

  async function handle ( msg ) {
    const pref = PREFS[ msg.name ];
    switch ( msg.op ) {
      case "get": {
        if ( !pref ) return { value: null };
        // Zotero's cache, with its defaults; always current, since the Options
        // page saves through the background too.
        await Zotero.initDeferred.promise;
        const value = await Zotero.Prefs.getAsync( pref );
        return { value: value == null ? null : value };
      }
      case "set":
        // Through Zotero.Prefs, so the background's cached copy (which saving
        // uses) changes too. After Zotero has loaded its prefs: a message can
        // wake the background, and a write made before that load finishes
        // would be overwritten in the cache by the older stored values.
        if ( pref && WRITABLE.has( msg.name ) ) {
          await Zotero.initDeferred.promise;
          await Zotero.Prefs.set( pref , String( msg.value == null ? "" : msg.value ) );
        }
        return {};
      case "xhr":
        return xhr( msg );
    }
    return {};
  }

  // Right-click menu: Copy DOI / Copy cite / Copy ref. The click is handed to
  // the page's content script (doi-button.user.js), which has the DOI
  // detection and makes the PRMA requests. Zotero's own menu items are not
  // touched, but its background clears every menu (contextMenus.removeAll)
  // each time a tab changes and then makes its own, so ours are made again
  // after each clearing. A duplicate-id error is ignored.
  const MENU = [
    { id: "prma-menu" , title: "PRMA References" } ,
    { id: "prma-menu-doi" , parentId: "prma-menu" , title: "Copy DOI" , op: "doi" } ,
    { id: "prma-menu-cite" , parentId: "prma-menu" , title: "Copy cite" , op: "cite" } ,
    { id: "prma-menu-ref" , parentId: "prma-menu" , title: "Copy ref" , op: "ref" } ,
  ];
  const OPS = {};
  for ( const item of MENU ) if ( item.op ) OPS[ item.id ] = item.op;
  const menus = ( globalThis.browser || globalThis.chrome || {} ).contextMenus;
  const extApi = globalThis.browser || globalThis.chrome;

  function makeMenus () {
    for ( const item of MENU ) {
      const props = { id: item.id , title: item.title , contexts: [ "page" , "link" , "selection" ] };
      if ( item.parentId ) props.parentId = item.parentId;
      try { menus.create( props , () => void extApi.runtime.lastError ); } catch ( e ) {}
    }
  }

  if ( menus ) {
    const clearAll = menus.removeAll;
    try {
      menus.removeAll = function () {
        const done = clearAll.apply( menus , arguments );
        Promise.resolve( done ).then( makeMenus , makeMenus );
        return done;
      };
    } catch ( e ) {}
    makeMenus();
    menus.onClicked.addListener( ( info , tab ) => {
      const op = OPS[ info.menuItemId ];
      if ( !op || !tab || tab.id == null ) return;
      const msg = { prmaMenu: op , linkUrl: info.linkUrl || "" , selectionText: info.selectionText || "" };
      // The content script runs in the top frame only.
      try { Promise.resolve( extApi.tabs.sendMessage( tab.id , msg , { frameId: 0 } ) ).catch( () => {} ); } catch ( e ) {}
    } );
  }

  browser.runtime.onMessage.addListener( ( msg , sender ) => {
    if ( !msg || Array.isArray( msg ) || msg.prmaGm !== true ) return;
    if ( !sender || sender.id !== browser.runtime.id ) return;
    return handle( msg );
  } );
} )();
