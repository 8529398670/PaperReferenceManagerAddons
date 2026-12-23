// ==UserScript==
// @name         PRMA References: Google Docs toolbar button and shortcut
// @namespace    prma
// @version      1.6.0
// @description  Adds a PRMA References button to the Google Docs, Slides and Sheets toolbars and a keyboard shortcut (Ctrl+Alt+C by default; right-click the button to change it) that open the PRMA References add-on's "Add/Edit reference".
// @match        https://docs.google.com/document/*
// @match        https://docs.google.com/presentation/*
// @match        https://docs.google.com/spreadsheets/*
// @grant        none
// @updateURL    https://raw.githubusercontent.com/8529398670/PaperReferenceManagerAddons/master/extensions/userscripts/prma-docs.user.js
// @downloadURL  https://raw.githubusercontent.com/8529398670/PaperReferenceManagerAddons/master/extensions/userscripts/prma-docs.user.js
// @run-at       document-idle
// @noframes
// ==/UserScript==

// The PRMA References add-on (extensions/gdocs-addon/) is an Editor add-on, which can only
// live under Extensions. This script gives it a toolbar button and a shortcut
// by opening Extensions -> PRMA References -> Add/Edit reference for you, the
// way a mouse would. It sends nothing anywhere and reads nothing from the
// document. If Google renames the menus, change the labels below.
//
// It runs in Google Docs, Slides and Sheets, whose menus are built the same
// way. The @name still says only Google Docs because userscript managers
// recognise an installed script by its name when they update it.
//
// PRMA References (extensions/browser-connector/) ships this same file as a content
// script, so people with the extension don't need a userscript manager.
// This copy stays for people who use the add-on without the extension.
// If both run, the first one to start marks the page and the other stops.

( function () {
  "use strict";

  if ( document.documentElement.hasAttribute( "data-prma-docs" ) ) return;
  document.documentElement.setAttribute( "data-prma-docs" , "" );

  const LABELS = {
    extensions: "Extensions" ,
    addon: "PRMA References" ,
    cite: "Add/Edit reference" ,
  };
  // The default shortcut is Ctrl+Alt+C (Ctrl+Option+C on a Mac). Right-click
  // the PRMA button to record another one; it is kept in this browser's
  // storage for docs.google.com. KeyboardEvent.code is used, so a Mac's
  // Option key, which changes the typed character, doesn't matter.
  const DEFAULT_SHORTCUT = { code: "KeyC" , ctrl: true , alt: true , shift: false , meta: false };
  const STORAGE_KEY = "prma-docs-shortcut";
  let SHORTCUT = loadShortcut();
  const BUTTON_ID = "prma-cite-button";
  const STEP_TIMEOUT_MS = 3000;

  // -- driving the menus -------------------------------------------------

  function fire( el , type ) {
    const box = el.getBoundingClientRect();
    const init = {
      bubbles: true , cancelable: true , view: window , button: 0 ,
      clientX: box.left + box.width / 2 , clientY: box.top + box.height / 2 ,
    };
    el.dispatchEvent( type.startsWith( "pointer" ) ? new PointerEvent( type , init ) : new MouseEvent( type , init ) );
  }

  function press( el ) {
    [ "pointerover" , "mouseover" , "pointerdown" , "mousedown" , "pointerup" , "mouseup" , "click" ].forEach( function ( type ) { fire( el , type ); } );
  }

  function visible( el ) {
    return el.offsetParent !== null && el.getClientRects().length > 0;
  }

  function labelOf( el ) {
    const label = el.querySelector( ".goog-menuitem-label" ) || el;
    return ( label.textContent || "" ).replace( /\s+/g , " " ).trim();
  }

  function visibleMenuItems() {
    return Array.from( document.querySelectorAll( ".goog-menuitem, [role='menuitem']" ) ).filter( visible );
  }

  function findMenuItem( text ) {
    const items = visibleMenuItems();
    return items.find( function ( item ) { return labelOf( item ) === text; } ) ||
      items.find( function ( item ) { return labelOf( item ).indexOf( text ) !== -1; } ) || null;
  }

  // What the open menu shows, for the message when an item isn't found.
  function shownItems() {
    const labels = visibleMenuItems().map( labelOf ).filter( Boolean );
    return labels.length ? " Menu shows: " + labels.slice( 0 , 12 ).join( " | " ) : " No menu opened.";
  }

  function findExtensionsMenu() {
    const byId = document.getElementById( "docs-extensions-menu" );
    if ( byId ) return byId;
    for ( const el of document.querySelectorAll( "#docs-menubar .menu-button" ) ) {
      if ( ( el.textContent || "" ).trim() === LABELS.extensions ) return el;
    }
    return null;
  }

  function waitFor( find ) {
    return new Promise( function ( resolve , reject ) {
      const started = Date.now();
      ( function poll() {
        const found = find();
        if ( found ) return resolve( found );
        if ( Date.now() - started > STEP_TIMEOUT_MS ) return reject( new Error( "not found" ) );
        setTimeout( poll , 50 );
      } )();
    } );
  }

  let busy = false;

  async function openCitation() {
    if ( busy ) return;
    busy = true;
    try {
      const menu = findExtensionsMenu();
      if ( !menu ) throw new Error( "The Extensions menu was not found." );
      press( menu );
      const addon = await waitFor( function () { return findMenuItem( LABELS.addon ); } ).catch( function () {
        throw new Error( "\"" + LABELS.addon + "\" is not under Extensions in this file." + shownItems() );
      } );
      press( addon );
      const cite = await waitFor( function () { return findMenuItem( LABELS.cite ); } ).catch( function () {
        throw new Error( "\"" + LABELS.cite + "\" did not appear under " + LABELS.addon + "." + shownItems() );
      } );
      press( cite );
    } catch ( err ) {
      document.dispatchEvent( new KeyboardEvent( "keydown" , { key: "Escape" , code: "Escape" , keyCode: 27 , bubbles: true } ) );
      toast( "PRMA: " + err.message );
    } finally {
      busy = false;
    }
  }

  function toast( text ) {
    const el = document.createElement( "div" );
    el.textContent = text;
    el.style.cssText = "position:fixed;bottom:24px;left:50%;transform:translateX(-50%);z-index:99999;" +
      "background:#323232;color:#fff;font:14px/1.4 Arial,sans-serif;padding:10px 16px;border-radius:4px;" +
      "box-shadow:0 2px 6px rgba(0,0,0,.3);max-width:80vw";
    document.body.appendChild( el );
    setTimeout( function () { el.remove(); } , 10000 );
  }

  // -- the toolbar button -------------------------------------------------------

  // Builds an element from [tag, attributes, ...children]. Docs enforces
  // Trusted Types, so markup strings (innerHTML) can't be used on its pages.
  function build( spec , ns ) {
    if ( typeof spec === "string" ) return document.createTextNode( spec );
    const tag = spec[ 0 ];
    const el = ns ? document.createElementNS( ns , tag ) : document.createElement( tag );
    const attrs = spec[ 1 ] || {};
    Object.keys( attrs ).forEach( function ( name ) { el.setAttribute( name , attrs[ name ] ); } );
    spec.slice( 2 ).forEach( function ( child ) { el.appendChild( build( child , ns ) ); } );
    return el;
  }

  // The app icon, the same drawing as static/icon.svg.
  function appIcon( size ) {
    return build( [ "svg" , { width: size , height: size , viewBox: "0 0 64 64" , "aria-hidden": "true" } ,
      [ "rect" , { width: 64 , height: 64 , rx: 14 , fill: "#046a38" } ] ,
      [ "rect" , { x: 21 , y: 8 , width: 31 , height: 41 , rx: 4 , fill: "#9cc27a" } ] ,
      [ "rect" , { x: 12 , y: 15 , width: 32 , height: 42 , rx: 4 , fill: "#fff" , stroke: "#00482b" , "stroke-width": 3 } ] ,
      [ "path" , { d: "M27 14h11v26l-5.5-5-5.5 5z" , fill: "#cba052" , stroke: "#ae8643" , "stroke-width": 1 } ] ,
      [ "rect" , { x: 18 , y: 43 , width: 20 , height: 3.5 , rx: 1.75 , fill: "#046a38" } ] ,
      [ "rect" , { x: 18 , y: 49 , width: 13 , height: 3.5 , rx: 1.75 , fill: "#046a38" } ] ,
    ] , "http://www.w3.org/2000/svg" );
  }

  function makeButton() {
    const button = document.createElement( "div" );
    button.id = BUTTON_ID;
    button.setAttribute( "role" , "button" );
    button.setAttribute( "aria-label" , LABELS.cite + " (PRMA)" );
    button.title = LABELS.cite + " (" + shortcutText() + "). Right-click to change the shortcut.";
    button.addEventListener( "contextmenu" , function ( e ) { e.preventDefault(); e.stopPropagation(); recordShortcut(); } );
    button.className = "goog-toolbar-button goog-inline-block";
    button.style.cssText = "user-select:none;cursor:pointer;margin:0 4px";
    const inner = document.createElement( "div" );
    inner.className = "goog-toolbar-button-outer-box goog-inline-block";
    inner.style.cssText = "display:inline-flex;align-items:center;justify-content:center;vertical-align:middle;width:28px;height:24px";
    inner.appendChild( appIcon( 20 ) );
    button.appendChild( inner );
    // Docs moves focus on mousedown; keep it in the document so the
    // citation goes where the cursor is.
    button.addEventListener( "mousedown" , function ( e ) { e.preventDefault(); e.stopPropagation(); } );
    button.addEventListener( "mouseenter" , function () { button.style.background = "rgba(68,71,70,.08)"; button.style.borderRadius = "4px"; } );
    button.addEventListener( "mouseleave" , function () { button.style.background = ""; } );
    button.addEventListener( "click" , function ( e ) { e.preventDefault(); e.stopPropagation(); openCitation(); } );
    return button;
  }

  // The toolbar button that PRMA's goes right after, with a separator between
  // them, like Google's own groups:
  // - Docs: the last formatting button, Clear formatting.
  // - Slides: Add comment. Clear formatting is there too, but hidden until
  //   text is selected.
  // - Sheets: the zoom box. The later buttons move into the More menu when
  //   the window is narrow.
  const EDITOR = location.pathname.split( "/" )[ 1 ];
  const ANCHORS = {
    document: "#clearFormattingButton, #docs-toolbar [aria-label^='Clear formatting']" ,
    presentation: "#insertCommentButton" ,
    spreadsheets: "#t-zoom" ,
  };

  // If Google moves that button, it falls back to just before the Editing
  // mode switcher (Docs), then to the end of the toolbar.
  function placeButton() {
    if ( document.getElementById( BUTTON_ID ) ) return;
    const old = document.getElementById( BUTTON_ID + "-sep" );
    if ( old ) old.remove();
    const anchor = document.querySelector( ANCHORS[ EDITOR ] || ANCHORS.document );
    if ( anchor && anchor.parentNode ) {
      const sep = document.createElement( "div" );
      sep.id = BUTTON_ID + "-sep";
      sep.className = "goog-toolbar-separator goog-inline-block";
      sep.setAttribute( "role" , "separator" );
      sep.setAttribute( "aria-disabled" , "true" );
      sep.style.userSelect = "none";
      anchor.after( sep , makeButton() );
      return;
    }
    const modeSwitcher = document.getElementById( "docs-toolbar-mode-switcher" );
    const toolbar = document.getElementById( "docs-toolbar" );
    if ( modeSwitcher && modeSwitcher.parentNode ) {
      modeSwitcher.parentNode.insertBefore( makeButton() , modeSwitcher );
    } else if ( toolbar ) {
      toolbar.appendChild( makeButton() );
    }
  }

  // -- the shortcut ---------------------------------------------------------------

  const MAC = /Mac/.test( navigator.platform );

  function loadShortcut() {
    try {
      const saved = JSON.parse( localStorage.getItem( STORAGE_KEY ) || "null" );
      if ( saved && typeof saved.code === "string" ) return saved;
    } catch ( err ) { /* fall back to the default */ }
    return DEFAULT_SHORTCUT;
  }

  function keyName( code ) {
    if ( /^Key[A-Z]$/.test( code ) ) return code.slice( 3 );
    if ( /^Digit[0-9]$/.test( code ) ) return code.slice( 5 );
    return code;
  }

  function shortcutText( s ) {
    s = s || SHORTCUT;
    const parts = [];
    if ( s.ctrl ) parts.push( "Ctrl" );
    if ( s.alt ) parts.push( MAC ? "Option" : "Alt" );
    if ( s.shift ) parts.push( "Shift" );
    if ( s.meta ) parts.push( MAC ? "Cmd" : "Win" );
    parts.push( keyName( s.code ) );
    return parts.join( "+" );
  }

  function updateTitle() {
    const button = document.getElementById( BUTTON_ID );
    if ( button ) button.title = LABELS.cite + " (" + shortcutText() + "). Right-click to change the shortcut.";
  }

  // Shows a box that waits for the next key combination and saves it.
  // Escape cancels; Backspace puts back the default.
  let recording = false;
  function recordShortcut() {
    if ( recording ) return;
    recording = true;
    const box = document.createElement( "div" );
    box.style.cssText = "position:fixed;top:30%;left:50%;transform:translateX(-50%);z-index:99999;" +
      "background:#fff;color:#1f1f1f;font:14px/1.5 Arial,sans-serif;padding:20px 24px;border-radius:8px;" +
      "box-shadow:0 4px 16px rgba(0,0,0,.3);text-align:center;min-width:320px";
    [
      [ "div" , { style: "font-weight:bold;margin-bottom:8px" } , "PRMA References shortcut" ] ,
      [ "div" , {} , "Press the new key combination." ] ,
      [ "div" , { style: "color:#5f6368;font-size:12px;margin-top:8px" } ,
        "Use Ctrl, " + ( MAC ? "Option or Cmd" : "Alt or Win" ) + " with a key. Esc cancels, Backspace restores " +
        shortcutText( DEFAULT_SHORTCUT ) + "." ] ,
      [ "div" , { style: "margin-top:12px" } , "Now: " , [ "b" , {} , shortcutText() ] ] ,
    ].forEach( function ( spec ) { box.appendChild( build( spec ) ); } );
    document.body.appendChild( box );

    const docs = [ document ];
    document.querySelectorAll( "iframe.docs-texteventtarget-iframe" ).forEach( function ( frame ) {
      try { if ( frame.contentDocument ) docs.push( frame.contentDocument ); } catch ( err ) { /* skip */ }
    } );

    function finish( message ) {
      docs.forEach( function ( d ) { d.removeEventListener( "keydown" , onRecord , true ); } );
      box.remove();
      recording = false;
      updateTitle();
      if ( message ) toast( message );
    }

    function onRecord( e ) {
      e.preventDefault();
      e.stopImmediatePropagation();
      if ( /^(Control|Alt|Shift|Meta|OS)(Left|Right)?$/.test( e.code ) ) return;
      if ( e.code === "Escape" ) return finish( "" );
      if ( e.code === "Backspace" && !e.ctrlKey && !e.altKey && !e.metaKey ) {
        localStorage.removeItem( STORAGE_KEY );
        SHORTCUT = DEFAULT_SHORTCUT;
        return finish( "PRMA shortcut reset to " + shortcutText() + "." );
      }
      if ( !e.ctrlKey && !e.altKey && !e.metaKey ) {
        box.querySelector( "b" ).textContent = "Add Ctrl, " + ( MAC ? "Option or Cmd" : "Alt or Win" ) + ", so typing isn't caught.";
        return;
      }
      SHORTCUT = { code: e.code , ctrl: e.ctrlKey , alt: e.altKey , shift: e.shiftKey , meta: e.metaKey };
      localStorage.setItem( STORAGE_KEY , JSON.stringify( SHORTCUT ) );
      finish( "PRMA shortcut set to " + shortcutText() + "." );
    }

    docs.forEach( function ( d ) { d.addEventListener( "keydown" , onRecord , true ); } );
  }

  function onKey( e ) {
    if ( recording ) return;
    // Published and embedded pages have no toolbar and no Extensions menu.
    if ( !document.getElementById( "docs-toolbar" ) ) return;
    if ( e.code !== SHORTCUT.code ) return;
    if ( e.ctrlKey !== SHORTCUT.ctrl || e.altKey !== SHORTCUT.alt || e.shiftKey !== SHORTCUT.shift || e.metaKey !== SHORTCUT.meta ) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    openCitation();
  }

  // Typing in Docs and Slides goes to a hidden same-origin iframe, so listen
  // there too. Sheets types into the page itself.
  const watched = new WeakSet();
  function watchKeys( doc ) {
    if ( !doc || watched.has( doc ) ) return;
    watched.add( doc );
    doc.addEventListener( "keydown" , onKey , true );
  }

  function watchEditorFrames() {
    document.querySelectorAll( "iframe.docs-texteventtarget-iframe" ).forEach( function ( frame ) {
      try { watchKeys( frame.contentDocument ); } catch ( err ) { /* not same-origin */ }
    } );
  }

  // -- start ------------------------------------------------------------------------

  watchKeys( document );
  placeButton();
  watchEditorFrames();
  // Docs builds and rebuilds its toolbar and editor frame after load.
  let pending = false;
  new MutationObserver( function () {
    if ( pending ) return;
    pending = true;
    setTimeout( function () { pending = false; placeButton(); watchEditorFrames(); } , 250 );
  } ).observe( document.body , { childList: true , subtree: true } );
} )();
