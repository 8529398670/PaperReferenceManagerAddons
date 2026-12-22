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

  // Right-click menus. On a page, link or selection the copy items are flat
  // (Chrome itself groups an extension's items under its name). On the toolbar
  // button they are in a Copy submenu, since browsers show at most six items of
  // an extension there and Zotero's are among them. The click is handed to
  // the page's content script (doi-button.user.js), which has the DOI
  // detection and makes the PRMA requests. Zotero's own menu items are not
  // touched, but its background clears every menu (contextMenus.removeAll)
  // each time a tab changes and then makes its own, so ours are made again
  // after each clearing. A duplicate-id error is ignored.
  const COPY = [
    { op: "cite" , title: "Copy Cit" } ,
    { op: "ref" , title: "Copy Ref" } ,
    { op: "doi" , title: "Copy DOI" } ,
    { op: "doilink" , title: "Copy DOI Link" } ,
    { op: "proxylink" , title: "Copy Proxy Link" } ,
    { op: "title" , title: "Copy Title" , contexts: [ "page" ] } ,
  ];
  const BUTTON = [ browser.runtime.getManifest().manifest_version === 3 ? "action" : "browser_action" ];
  const MENU = [
    ...COPY.map( ( c ) => ( { id: "prma-menu-" + c.op , title: c.title , contexts: c.contexts || [ "page" , "link" , "selection" ] } ) ) ,
    { id: "prma-button-copy" , title: "Copy" , contexts: BUTTON } ,
    ...COPY.map( ( c ) => ( { id: "prma-button-" + c.op , parentId: "prma-button-copy" , title: c.title , contexts: BUTTON } ) ) ,
    // prma-missing-background.js opens it.
    { id: "prma-menu-missing" , title: "Get missing PDFs" , contexts: BUTTON } ,
  ];
  const OPS = {};
  for ( const c of COPY ) OPS[ "prma-menu-" + c.op ] = OPS[ "prma-button-" + c.op ] = c.op;
  const menus = ( globalThis.browser || globalThis.chrome || {} ).contextMenus;
  const extApi = globalThis.browser || globalThis.chrome;

  function makeMenus () {
    for ( const item of MENU ) {
      try { menus.create( item , () => void extApi.runtime.lastError ); } catch ( e ) {}
    }
  }

  // For a tab opened before the extension was last loaded: its content script is gone.
  function askForReload () {
    const box = document.createElement( "div" );
    box.textContent = "Reload this page first, then copy again.";
    box.style.cssText = "position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:2147483647;" +
      "font:600 14px/1.35 system-ui,sans-serif;color:#fff;background:#b91c1c;padding:9px 16px;border-radius:8px;";
    document.documentElement.appendChild( box );
    setTimeout( () => box.remove() , 5000 );
  }

  async function menuCopy ( info , tab ) {
    // From the toolbar button the page may not have the focus, and then only
    // this permission lets it copy. Asked first, while the click still counts;
    // the browser asks the person once. Refused, the page tries anyway.
    if ( String( info.menuItemId ).startsWith( "prma-button-" ) ) {
      try { await extApi.permissions.request( { permissions: [ "clipboardWrite" ] } ); } catch ( e ) {}
    }
    // A click inside Chrome's PDF viewer names no tab.
    if ( !tab || tab.id == null || tab.id < 0 ) [ tab ] = await extApi.tabs.query( { active: true , lastFocusedWindow: true } );
    if ( !tab ) return;
    const msg = { prmaMenu: OPS[ info.menuItemId ] , linkUrl: info.linkUrl || "" , selectionText: info.selectionText || "" };
    let heard = false;
    // The content script runs in the top frame only.
    try { heard = await extApi.tabs.sendMessage( tab.id , msg , { frameId: 0 } ); } catch ( e ) {}
    // Refused on the browser's own pages, where there is nothing to copy.
    if ( heard !== true ) await extApi.scripting.executeScript( { target: { tabId: tab.id } , func: askForReload } ).catch( () => {} );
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
      if ( OPS[ info.menuItemId ] ) menuCopy( info , tab );
    } );
  }

  browser.runtime.onMessage.addListener( ( msg , sender ) => {
    if ( !msg || Array.isArray( msg ) || msg.prmaGm !== true ) return;
    if ( !sender || sender.id !== browser.runtime.id ) return;
    return handle( msg );
  } );

  // Library proxy login: PRMA's Import screen fetches paywalled PDFs through
  // the person's EZproxy with the session cookie EZproxy sets when they sign
  // in. Whenever that cookie changes here (a fresh sign-in), the cookies of
  // the proxy's own domain -- the prefix in "Library proxy" on the Options
  // page, less its "login." -- are sent to PRMA (POST
  // /api/account/proxy/cookie, with this extension's key). Nothing is sent
  // with no PRMA address, key or proxy prefix, so blanking the proxy prefix
  // turns this off. No other site's cookies are read or sent.
  const cookiesApi = extApi && extApi.cookies;

  function proxySuffix ( base ) {
    try {
      const host = new URL( String( base || "" ) ).hostname.toLowerCase().replace( /\.$/ , "" );
      return host.startsWith( "login." ) ? host.slice( 6 ) : host;
    } catch ( e ) { return ""; }
  }

  function onProxyDomain ( domain , suffix ) {
    const d = String( domain || "" ).replace( /^\./ , "" ).toLowerCase();
    return d === suffix || d === "login." + suffix;
  }

  let lastSent = "";
  let syncTimer = null;

  async function syncProxyCookie () {
    if ( !cookiesApi ) return;
    await Zotero.initDeferred.promise;
    const url = String( await Zotero.Prefs.getAsync( "prma.url" ) || "" ).trim().replace( /\/+$/ , "" );
    const key = String( await Zotero.Prefs.getAsync( "prma.key" ) || "" ).trim();
    const base = String( await Zotero.Prefs.getAsync( "prma.proxyBase" ) || "" ).trim();
    const suffix = proxySuffix( base );
    if ( !url || !key || !suffix || !/^https?:\/\//.test( url ) ) return;
    let found = [];
    try { found = await cookiesApi.getAll( { domain: suffix } ); } catch ( e ) { return; }
    const cookies = ( found || [] ).filter( ( c ) => onProxyDomain( c.domain , suffix ) )
      .map( ( c ) => ( { name: c.name , value: c.value , domain: c.domain } ) );
    if ( !cookies.length ) return;
    const body = JSON.stringify( { cookies , login: base } );
    if ( body === lastSent ) return;
    try {
      const r = await fetch( url + "/api/account/proxy/cookie" , {
        method: "POST" ,
        headers: { "Content-Type": "application/json" , "Authorization": "Bearer " + key } ,
        body ,
        credentials: "omit" ,
        cache: "no-store" ,
      } );
      if ( r.ok ) lastSent = body;
    } catch ( e ) {}
  }

  function soon () {
    if ( syncTimer ) clearTimeout( syncTimer );
    syncTimer = setTimeout( () => { syncTimer = null; syncProxyCookie(); } , 2000 );
  }

  if ( cookiesApi && cookiesApi.onChanged ) {
    cookiesApi.onChanged.addListener( ( change ) => {
      if ( !change || !change.cookie || change.removed ) return;
      // Cheap check first; the prefs are read only for a likely proxy cookie.
      if ( !/ezproxy|login\./i.test( String( change.cookie.domain || "" ) ) && !/^ezproxy/i.test( change.cookie.name || "" ) ) return;
      soon();
    } );
    soon();
  }
} )();
