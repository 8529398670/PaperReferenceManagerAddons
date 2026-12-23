// PRMA References for Word: what the ribbon commands, the pane and the picker
// share. One Office.js add-in for Word, PowerPoint and Excel on Mac, Windows
// and the web. The document methods below are Word's; Prma.adapt() replaces
// them with powerpoint.js's (PrmaSlides) in PowerPoint and excel.js's
// (PrmaCells) in Excel, which keep the same names.
//
// The document model:
// - The document's citation style is a document setting, prma.style, saved
//   inside the .docx, so it travels with the file.
// - Each citation is a content control tagged "PRMA:CITE:<id>|<id>": the
//   papers it cites, in order, each by its Zotero item key (zkey; the
//   paper's PRMA key when it has none). Its text is only what PRMA rendered.
// - The bibliography is a content control tagged "PRMA:BIB".
// - Refresh first looks for citations written as plain text -- pasted from
//   elsewhere, or managed ones copied without their content control -- and
//   wraps those PRMA is sure of (POST /api/cite/adopt; see refresh() below).
//   Then it reads every citation in document order, asks PRMA to render them
//   together (POST /api/cite/document: numbering, 2020a/b, sorting), and
//   rewrites each control and the bibliography. Moving or deleting a
//   citation is followed by the next refresh.
// - A note style (Chicago full note) keeps each citation in a footnote;
//   switching between a note style and an in-text one moves them.
//
// The PRMA address and API key are kept in this origin's localStorage on this
// computer. The address is empty until someone types one, which means the
// PRMA that serves these pages. The store copy of these pages is served by a
// plain web host (scripts/build_office_site.py marks its pages with
// <meta name="prma-standalone">), so there an address must be typed. The key
// is sent only as the Authorization header to that address, and never logged.
// A dialog may not share that storage: in Office on the web the pane and the
// ribbon commands run in frames inside office.com, whose storage browsers
// keep apart from a dialog window's. So a dialog asks the page that opened it
// for the connection (askParent and answerDialog below).
//
// The install scripts can bake a setup into the installed manifest: the
// pages' URLs carry ?prma_setup=<base64url JSON {server, key, style}>. Each
// page applies it at load whenever it differs from the one applied last, so
// Word, PowerPoint and Excel share one setup, and storage that Office wipes
// is filled again. A change made in the pane lasts until the next install.
// The style there is the default for documents that have none yet.
"use strict";

const Prma = {
  KEY_STORE: "prma.word.apiKey",
  SERVER_STORE: "prma.word.server",
  STYLE_STORE: "prma.word.defaultStyle",
  LIST_STORE: "prma.word.searchList",
  SETUP_STORE: "prma.word.setup",
  SETUP_PARAM: "prma_setup",
  SERVER_PATTERN: /^https:\/\/[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?$/,
  STYLE_SETTING: "prma.style",
  ADOPT_IGNORE_SETTING: "prma.adopt.ignore",
  ADOPT_STORE: "prma.word.adoptAsks",
  CITE_TAG: "PRMA:CITE:",
  BIB_TAG: "PRMA:BIB",
  TITLE_CITE: "PRMA reference",
  TITLE_BIB: "PRMA bibliography",
  KEY_PATTERN: /^[^\s|]{1,300}$/,
  SEPARATOR: "|",
  host: "word",
  given: null,         // in a dialog: what its parent page handed over

  // -- the host --------------------------------------------------------------

  // Called once Office is ready, before anything touches the document.
  adapt() {
    if ( Office.context.host === Office.HostType.PowerPoint && typeof PrmaSlides !== "undefined" ) {
      Object.assign( this , PrmaSlides );
    } else if ( Office.context.host === Office.HostType.Excel && typeof PrmaCells !== "undefined" ) {
      Object.assign( this , PrmaCells );
    }
  },

  supported() {
    return Office.context.requirements.isSetSupported( "WordApi" , "1.3" );
  },

  oldHostText() {
    return this.t( "word.errors.old_word" );
  },

  // -- text ------------------------------------------------------------------

  async loadText() {
    if ( Object.keys( I18n.data ).length ) return;
    try {
      await I18n.load();
    } catch ( error ) {
      // The pages still work with blank labels; errors below say what failed.
    }
  },

  t( key , values ) {
    let text = I18n.get( key );
    Object.entries( values || {} ).forEach( function ( entry ) {
      text = text.split( "{" + entry[ 0 ] + "}" ).join( String( entry[ 1 ] ) );
    } );
    return text;
  },

  // -- the PRMA address, the API key and calls ----------------------------------

  // Applies the install script's setup from this page's URL (see the top).
  applySetup() {
    try {
      const raw = new URLSearchParams( window.location.search ).get( this.SETUP_PARAM ) || "";
      if ( !raw || window.localStorage.getItem( this.SETUP_STORE ) === raw ) return;
      const text = atob( raw.replace( /-/g , "+" ).replace( /_/g , "/" ) );
      const setup = JSON.parse( decodeURIComponent( escape( text ) ) );
      if ( !setup || typeof setup !== "object" ) return;
      if ( typeof setup.server === "string" ) this.setServer( setup.server );
      if ( typeof setup.key === "string" && setup.key.trim() ) this.setApiKey( setup.key );
      if ( typeof setup.style === "string" ) this.setDefaultStyle( setup.style );
      window.localStorage.setItem( this.SETUP_STORE , raw );
    } catch ( error ) {
      // A setup that cannot be read is ignored; the pane still works.
    }
  },

  // The style for documents that have none yet, or "".
  defaultStyle() {
    try {
      return window.localStorage.getItem( this.STYLE_STORE ) || "";
    } catch ( error ) {
      return "";
    }
  },

  setDefaultStyle( value ) {
    const style = String( value || "" ).trim();
    if ( style ) window.localStorage.setItem( this.STYLE_STORE , style );
    else window.localStorage.removeItem( this.STYLE_STORE );
  },

  // The list the picker searches (its slug), or "" for the whole library.
  searchList() {
    try {
      return window.localStorage.getItem( this.LIST_STORE ) || "";
    } catch ( error ) {
      return "";
    }
  },

  setSearchList( slug ) {
    try {
      if ( slug ) window.localStorage.setItem( this.LIST_STORE , slug );
      else window.localStorage.removeItem( this.LIST_STORE );
    } catch ( error ) {
      // Not remembered; this search still uses it.
    }
  },

  // The address typed in Style & Settings, or "" for the PRMA serving these pages.
  savedServer() {
    if ( this.given ) return this.given.server;
    try {
      return window.localStorage.getItem( this.SERVER_STORE ) || "";
    } catch ( error ) {
      return "";
    }
  },

  // Whether these pages are the store copy, served by a host that is not a PRMA.
  standalone() {
    return Boolean( document.querySelector( 'meta[name="prma-standalone"]' ) );
  },

  // The PRMA the calls go to, or "" when none is set (store copy only).
  server() {
    return this.savedServer() || ( this.standalone() ? "" : window.location.origin );
  },

  // Saves an address as PRMA's origin (https, a host name, maybe a port, no
  // path), or clears it with "". Throws on anything else.
  setServer( value ) {
    const server = String( value || "" ).trim().replace( /\/+$/ , "" ).toLowerCase();
    if ( !server || server === window.location.origin ) {
      window.localStorage.removeItem( this.SERVER_STORE );
      return;
    }
    if ( !this.SERVER_PATTERN.test( server ) ) throw new PrmaError( this.t( "word.errors.bad_server" ) , "bad_server" );
    window.localStorage.setItem( this.SERVER_STORE , server );
  },

  apiKey() {
    if ( this.given ) return this.given.key;
    try {
      return window.localStorage.getItem( this.KEY_STORE ) || "";
    } catch ( error ) {
      return "";
    }
  },

  setApiKey( value ) {
    const key = String( value || "" ).trim();
    if ( key ) window.localStorage.setItem( this.KEY_STORE , key );
    else window.localStorage.removeItem( this.KEY_STORE );
  },

  // In a dialog: asks the page that opened it for the PRMA address, the key
  // and whatever else that page has for it, and uses them from then on. The
  // question is repeated until answered, since the parent may not be
  // listening yet. Resolves with the answer, or null when none comes (an
  // Office without DialogApi 1.2), which leaves this window's own storage.
  askParent() {
    if ( !Office.context.requirements.isSetSupported( "DialogApi" , "1.2" ) ) return Promise.resolve( null );
    const wait = this.apiKey() ? 2000 : 6000;
    return new Promise( function ( resolve ) {
      let repeat = 0;
      let limit = 0;
      const finish = function ( value ) {
        window.clearInterval( repeat );
        window.clearTimeout( limit );
        resolve( value );
      };
      const ask = function () {
        Office.context.ui.messageParent( JSON.stringify( { action: "hello" } ) );
      };
      limit = window.setTimeout( function () { finish( null ); } , wait );
      Office.context.ui.addHandlerAsync( Office.EventType.DialogParentMessageReceived , function ( arg ) {
        let answer = null;
        try {
          answer = JSON.parse( arg.message );
        } catch ( error ) {
          answer = null;
        }
        if ( !answer || answer.action !== "connection" ) return;
        Prma.given = { server: String( answer.server || "" ) , key: String( answer.key || "" ) };
        finish( answer );
      } , function ( result ) {
        if ( result.status !== Office.AsyncResultStatus.Succeeded ) {
          finish( null );
          return;
        }
        ask();
        repeat = window.setInterval( ask , 500 );
      } );
    } );
  },

  // The parent's side: true when the message was a dialog's askParent, which
  // is answered here. messageChild reaches only pages of this same origin.
  answerDialog( dialog , message , extra ) {
    if ( !message || message.action !== "hello" ) return false;
    if ( typeof dialog.messageChild === "function" ) {
      dialog.messageChild( JSON.stringify( Object.assign( { action: "connection" , server: this.savedServer() , key: this.apiKey() } , extra || {} ) ) );
    }
    return true;
  },

  async api( path , options ) {
    const settings = options || {};
    const key = this.apiKey();
    if ( !key ) throw new PrmaError( this.t( "word.errors.no_key" ) , "no_key" );
    if ( !this.server() ) throw new PrmaError( this.t( "word.errors.no_server" ) , "no_server" );
    const headers = { Accept: "application/json" , Authorization: "Bearer " + key };
    let body;
    if ( settings.json !== undefined ) {
      headers[ "Content-Type" ] = "application/json";
      body = JSON.stringify( settings.json );
    }
    let response;
    try {
      response = await fetch( this.server() + path , { method: settings.method || ( body ? "POST" : "GET" ) , headers: headers , body: body , credentials: "omit" , cache: "no-store" } );
    } catch ( error ) {
      throw new PrmaError( this.t( "word.errors.network" , { server: this.server() } ) , "network" );
    }
    if ( response.status === 401 || response.status === 403 ) {
      throw new PrmaError( this.t( "word.errors.unauthorized" ) , "unauthorized" );
    }
    let data = null;
    try {
      data = await response.json();
    } catch ( error ) {
      data = null;
    }
    if ( !response.ok ) {
      const message = data && ( data.error || data.message || data.detail );
      throw new PrmaError( typeof message === "string" ? message : "HTTP " + response.status , "http" , response.status );
    }
    return data;
  },

  // -- the document's style ----------------------------------------------------

  docStyle() {
    return String( Office.context.document.settings.get( this.STYLE_SETTING ) || "" );
  },

  saveDocStyle( style ) {
    return this.saveSetting( this.STYLE_SETTING , String( style || "" ) );
  },

  // Document settings work the same in Word, PowerPoint and Excel.
  saveSetting( name , value ) {
    Office.context.document.settings.set( name , value );
    return new Promise( function ( resolve , reject ) {
      Office.context.document.settings.saveAsync( function ( result ) {
        if ( result.status === Office.AsyncResultStatus.Succeeded ) resolve();
        else reject( new PrmaError( String( result.error && result.error.message || "could not save the document setting" ) , "settings" ) );
      } );
    } );
  },

  // -- citations written as text (shared by every host) -------------------------
  //
  // Each host gives scanText() -> {paragraphs: [{id, text, sup}], clusters}
  // (managed citations' text blanked with spaces), wrapSpans(spans) ->
  // {wrapped, skipped: [{text, reason}]}, which makes each span a managed
  // citation of span.keys after checking the text there is still span.text,
  // and render(), the refresh of managed citations alone.

  // Citation texts the person chose to leave as text, kept in the document.
  adoptIgnored() {
    const value = Office.context.document.settings.get( this.ADOPT_IGNORE_SETTING );
    return Array.isArray( value ) ? value.filter( function ( text ) { return typeof text === "string"; } ).slice( -2000 ) : [];
  },

  async ignoreAdopt( text ) {
    const list = this.adoptIgnored().filter( function ( other ) { return other !== text; } );
    list.push( String( text ) );
    await this.saveSetting( this.ADOPT_IGNORE_SETTING , list.slice( -2000 ) );
  },

  async findPasted( style ) {
    const scan = await this.scanText();
    // Offsets in UTF-16 units, as JavaScript counts them (an emoji is 2).
    return this.api( "/api/cite/adopt" , { json: { style: style , paragraphs: scan.paragraphs , clusters: scan.clusters , ignore: this.adoptIgnored() , offsets: "utf16" } } );
  },

  // Refresh: wrap the citations written as text that PRMA is sure of, render
  // everything, then look again for what is left to ask about (the render
  // moved text, so the first look's offsets are stale). PRMA's reply gains
  // adopted (how many were wrapped), asks (the rest: status "unsure",
  // "none", or "sure" with stuck and a reason when the host could not wrap
  // it), reflist and adoptError. A PRMA too old to have /api/cite/adopt
  // (404) just renders.
  async refresh() {
    const style = this.docStyle();
    let first = null;
    let wrapped = { wrapped: 0 , skipped: [] };
    let adoptError = "";
    try {
      first = await this.findPasted( style );
      const sure = first.found.filter( function ( span ) { return span.status === "sure"; } );
      if ( sure.length ) wrapped = await this.wrapSpans( sure );
    } catch ( error ) {
      if ( error.kind === "no_key" || error.kind === "unauthorized" || error.kind === "network" ) throw error;
      first = null;
      if ( error.status !== 404 ) adoptError = error.message;
    }
    const reply = await this.render();
    reply.adopted = wrapped.wrapped;
    reply.asks = [];
    reply.reflist = null;
    reply.adoptError = adoptError;
    const pending = first && ( first.reflist || first.found.length > wrapped.wrapped );
    if ( pending ) {
      try {
        const again = await this.findPasted( style );
        reply.asks = again.found.map( function ( span ) {
          if ( span.status !== "sure" ) return span;
          const skipped = wrapped.skipped.find( function ( other ) { return other.text === span.text; } );
          return Object.assign( {} , span , { stuck: true , reason: skipped ? skipped.reason : "" } );
        } );
        reply.reflist = again.reflist;
        reply.moreFound = again.more;
      } catch ( error ) {
        reply.adoptError = error.message;
      }
    }
    return reply;
  },

  // The Pasted citations dialog (adopt.html) for what refresh left to ask
  // about. Resolves with its choices, {picks: [{span, keys}], leave: [text],
  // replaceReflist}, or null when it was closed without them.
  askAdopt( reply ) {
    const handed = {
      asks: reply.asks || [] ,
      reflist: reply.reflist || null ,
      canReplace: typeof this.replaceReflist === "function" ,
    };
    window.localStorage.setItem( this.ADOPT_STORE , JSON.stringify( handed ) );
    const url = window.location.origin + "/word/adopt.html";
    return new Promise( function ( resolve , reject ) {
      Office.context.ui.displayDialogAsync( url , { height: 75 , width: 50 , displayInIframe: true } , function ( result ) {
        if ( result.status !== Office.AsyncResultStatus.Succeeded ) {
          reject( new PrmaError( String( result.error && result.error.message || "could not open the dialog" ) , "dialog" ) );
          return;
        }
        const dialog = result.value;
        let done = false;
        const finish = function ( value ) {
          if ( done ) return;
          done = true;
          window.localStorage.removeItem( Prma.ADOPT_STORE );
          try {
            dialog.close();
          } catch ( error ) {
            // Already closed.
          }
          resolve( value );
        };
        dialog.addEventHandler( Office.EventType.DialogMessageReceived , function ( arg ) {
          let message = null;
          try {
            message = JSON.parse( arg.message );
          } catch ( error ) {
            message = null;
          }
          if ( Prma.answerDialog( dialog , message , { adopt: handed } ) ) return;
          finish( message && message.action === "apply" ? message : null );
        } );
        dialog.addEventHandler( Office.EventType.DialogEventReceived , function () { finish( null ); } );
      } );
    } );
  },

  // Carries out the dialog's choices, then refreshes. All the picks are
  // wrapped in one go: they come from one look at the document, which the
  // dialog left alone. Returns the refresh's reply, with picked.
  async applyAdopt( message ) {
    for ( const text of message.leave || [] ) await this.ignoreAdopt( text );
    const picks = ( message.picks || [] ).map( function ( pick ) { return Object.assign( {} , pick.span , { keys: pick.keys } ); } );
    const done = picks.length ? await this.wrapSpans( picks ) : { wrapped: 0 };
    if ( message.replaceReflist && typeof this.replaceReflist === "function" ) await this.replaceReflist();
    const reply = await this.refresh();
    reply.picked = done.wrapped;
    return reply;
  },

  // Refresh, then the dialog when something is left to ask about, then its
  // choices. What the ribbon's Refresh and the pane's do.
  async refreshAndAsk() {
    let reply = await this.refresh();
    if ( ( reply.asks || [] ).length ) {
      const message = await this.askAdopt( reply );
      if ( message ) reply = await this.applyAdopt( message );
    }
    return reply;
  },

  // -- tags ------------------------------------------------------------------

  citeTag( keys ) {
    return this.CITE_TAG + keys.join( this.SEPARATOR );
  },

  keysOf( tag ) {
    if ( !String( tag || "" ).startsWith( this.CITE_TAG ) ) return null;
    return tag.slice( this.CITE_TAG.length ).split( this.SEPARATOR ).map( function ( key ) {
      return key.trim();
    } ).filter( function ( key ) {
      return Prma.KEY_PATTERN.test( key );
    } );
  },

  hasFootnotes() {
    return Office.context.requirements.isSetSupported( "WordApi" , "1.5" );
  },

  // -- rendered HTML -> formatted runs ----------------------------------------

  // citeproc's HTML uses a handful of inline tags. They are read as runs of
  // plain text with flags, through DOMParser (never innerHTML on the page),
  // and written to Word as text with font settings: no HTML is ever inserted
  // into the document, so the document's own font is kept.
  runs( html ) {
    const out = [];
    const doc = new DOMParser().parseFromString( "<body>" + String( html || "" ) + "</body>" , "text/html" );
    function walk( node , flags ) {
      node.childNodes.forEach( function ( child ) {
        if ( child.nodeType === Node.TEXT_NODE ) {
          if ( child.nodeValue ) out.push( Object.assign( { text: child.nodeValue } , flags ) );
          return;
        }
        if ( child.nodeType !== Node.ELEMENT_NODE ) return;
        const tag = child.tagName.toLowerCase();
        const next = Object.assign( {} , flags );
        if ( tag === "i" || tag === "em" ) next.italic = !flags.italic;
        if ( tag === "b" || tag === "strong" ) next.bold = true;
        if ( tag === "sup" ) next.superscript = true;
        if ( tag === "sub" ) next.subscript = true;
        if ( tag === "span" && /small-caps/.test( child.getAttribute( "style" ) || "" ) ) next.smallCaps = true;
        walk( child , next );
      } );
    }
    walk( doc.body , { italic: false , bold: false , superscript: false , subscript: false , smallCaps: false } );
    return out;
  },

  writeRuns( target , runs , location ) {
    runs.forEach( function ( run ) {
      const range = target.insertText( run.text , location || "End" );
      range.font.italic = run.italic;
      range.font.bold = run.bold;
      range.font.superscript = run.superscript;
      range.font.subscript = run.subscript;
    } );
  },

  // -- reading the document ---------------------------------------------------

  // Every PRMA citation, in document order: {control, keys, note}. Citations
  // in the text come first, then those in footnotes. Both at once only
  // happens mid-way through a switch of style class, which refresh resolves
  // before rendering.
  async collect( context ) {
    const body = context.document.body.contentControls;
    body.load( "items/id,items/tag" );
    let notes = null;
    if ( this.hasFootnotes() ) {
      notes = context.document.body.footnotes;
      notes.load( "items" );
    }
    await context.sync();
    const inText = [];
    const bibs = [];
    body.items.forEach( function ( control ) {
      if ( control.tag === Prma.BIB_TAG ) bibs.push( control );
      const keys = Prma.keysOf( control.tag );
      if ( keys ) inText.push( { control: control , keys: keys , note: null } );
    } );
    const inNotes = [];
    if ( notes ) {
      const lists = notes.items.map( function ( note ) {
        const controls = note.body.contentControls;
        controls.load( "items/id,items/tag" );
        return { note: note , controls: controls };
      } );
      await context.sync();
      lists.forEach( function ( entry ) {
        entry.controls.items.forEach( function ( control ) {
          const keys = Prma.keysOf( control.tag );
          if ( keys ) inNotes.push( { control: control , keys: keys , note: entry.note } );
        } );
      } );
    }
    return { inText: inText , inNotes: inNotes , bibs: bibs };
  },

  // -- writing the document ----------------------------------------------------

  newCiteControl( range , keys ) {
    const control = range.insertContentControl();
    control.tag = this.citeTag( keys );
    control.title = this.TITLE_CITE;
    control.appearance = "BoundingBox";
    return control;
  },

  // Moves citations into footnotes for a note style, or out of them for an
  // in-text one. Returns whether anything moved.
  async settleNotes( context , found , note ) {
    if ( note && this.hasFootnotes() && found.inText.length ) {
      found.inText.forEach( function ( cite ) {
        const footnote = cite.control.getRange( "End" ).insertFootnote( "" );
        const control = footnote.body.paragraphs.getFirst().insertContentControl();
        control.tag = Prma.citeTag( cite.keys );
        control.title = Prma.TITLE_CITE;
        cite.control.delete( false );
      } );
      await context.sync();
      return true;
    }
    if ( !note && found.inNotes.length ) {
      found.inNotes.forEach( function ( cite ) {
        Prma.newCiteControl( cite.note.reference.getRange( "After" ) , cite.keys );
        cite.note.delete();
      } );
      await context.sync();
      return true;
    }
    return false;
  },

  // Renders every managed citation and the bibliography. Returns PRMA's
  // reply, with how many citations there were.
  async render() {
    const style = this.docStyle();
    return Word.run( async function ( context ) {
      let found = await Prma.collect( context );
      const cites = found.inText.concat( found.inNotes );
      // Which kind of style this is, PRMA says; ask with whatever is cited.
      let reply = await Prma.api( "/api/cite/document" , { json: { style: style , clusters: cites.map( function ( cite ) { return cite.keys; } ) } } );
      if ( await Prma.settleNotes( context , found , reply.note ) ) {
        found = await Prma.collect( context );
        const moved = found.inText.concat( found.inNotes );
        reply = await Prma.api( "/api/cite/document" , { json: { style: style , clusters: moved.map( function ( cite ) { return cite.keys; } ) } } );
      }
      const all = found.inText.concat( found.inNotes );
      all.forEach( function ( cite , index ) {
        const rendered = reply.clusters[ index ] || { html: "" , missing: cite.keys };
        cite.control.clear();
        let runs = Prma.runs( rendered.html );
        if ( rendered.missing && rendered.missing.length ) {
          const label = Prma.t( "word.errors.missing_label" , { keys: rendered.missing.join( ", " ) } ) || "[" + rendered.missing.join( ", " ) + "]";
          runs = runs.concat( [ { text: ( runs.length ? " " : "" ) + label , italic: false , bold: false , superscript: false , subscript: false } ] );
        }
        Prma.writeRuns( cite.control , runs , "End" );
      } );
      found.bibs.forEach( function ( control ) {
        Prma.writeBibliography( control , reply );
      } );
      await context.sync();
      reply.count = all.length;
      return reply;
    } );
  },

  writeBibliography( control , reply ) {
    control.clear();
    const entries = reply.bibliography || [];
    if ( !entries.length ) {
      control.insertText( this.t( "word.bibliography_placeholder" ) || "[Bibliography]" , "Start" );
      return;
    }
    entries.forEach( function ( entry , index ) {
      const paragraph = index === 0 ? control.paragraphs.getFirst() : control.insertParagraph( "" , "End" );
      Prma.writeRuns( paragraph , Prma.runs( entry.html ) , "End" );
      paragraph.leftIndent = reply.hanging ? 36 : 0;
      paragraph.firstLineIndent = reply.hanging ? -36 : 0;
    } );
  },

  // Inserts a new citation at the cursor, or changes the one with this id.
  async placeCitation( keys , controlId , note ) {
    await Word.run( async function ( context ) {
      if ( controlId != null ) {
        const control = context.document.contentControls.getById( controlId );
        control.tag = Prma.citeTag( keys );
        await context.sync();
        return;
      }
      const at = context.document.getSelection().getRange( "End" );
      if ( note && Prma.hasFootnotes() ) {
        const footnote = at.insertFootnote( "" );
        const control = footnote.body.paragraphs.getFirst().insertContentControl();
        control.tag = Prma.citeTag( keys );
        control.title = Prma.TITLE_CITE;
      } else {
        const control = Prma.newCiteControl( at , keys );
        control.insertText( "[…]" , "Start" );
      }
      await context.sync();
    } );
  },

  // The citation the cursor is in, if any: {id, keys}.
  async citationAtCursor() {
    return Word.run( async function ( context ) {
      const control = context.document.getSelection().parentContentControlOrNullObject;
      control.load( "id,tag" );
      await context.sync();
      if ( control.isNullObject ) return null;
      const keys = Prma.keysOf( control.tag );
      return keys ? { id: control.id , keys: keys } : null;
    } );
  },

  // Puts the bibliography at the cursor, in a paragraph of its own, unless
  // the document has one already. Returns whether it added one.
  async placeBibliography() {
    return Word.run( async function ( context ) {
      const existing = context.document.contentControls.getByTag( Prma.BIB_TAG );
      existing.load( "items/id" );
      const paragraph = context.document.getSelection().paragraphs.getFirst();
      paragraph.load( "text" );
      await context.sync();
      if ( existing.items.length ) {
        existing.items[ 0 ].select( "Start" );
        await context.sync();
        return false;
      }
      const target = paragraph.text.trim() === "" ? paragraph : paragraph.insertParagraph( "" , "After" );
      const control = target.insertContentControl();
      control.tag = Prma.BIB_TAG;
      control.title = Prma.TITLE_BIB;
      control.appearance = "BoundingBox";
      await context.sync();
      return true;
    } );
  },

  // -- citations written as text: Word ---------------------------------------------

  // Every paragraph (tables' too): {paragraph, real, text}, text being real
  // with PRMA citations and the bibliography blanked to spaces.
  async readParagraphs( context ) {
    const paragraphs = context.document.body.paragraphs;
    paragraphs.load( "items/text" );
    await context.sync();
    const parents = paragraphs.items.map( function ( paragraph ) {
      const parent = paragraph.parentContentControlOrNullObject;
      parent.load( "tag" );
      return parent;
    } );
    const inner = paragraphs.items.map( function ( paragraph ) {
      const controls = paragraph.contentControls;
      controls.load( "items/tag,items/text" );
      return controls;
    } );
    await context.sync();
    const managed = function ( tag ) { return tag === Prma.BIB_TAG || Prma.keysOf( tag ) !== null; };
    return paragraphs.items.map( function ( paragraph , index ) {
      const real = paragraph.text || "";
      let text = real;
      if ( !parents[ index ].isNullObject && managed( parents[ index ].tag ) ) {
        text = " ".repeat( real.length );
      } else {
        let from = 0;
        inner[ index ].items.forEach( function ( control ) {
          if ( !managed( control.tag ) || !control.text ) return;
          const at = text.indexOf( control.text , from );
          if ( at < 0 ) return;
          text = text.slice( 0 , at ) + " ".repeat( control.text.length ) + text.slice( at + control.text.length );
          from = at + control.text.length;
        } );
      }
      return { paragraph: paragraph , real: real , text: text , sup: [] };
    } );
  },

  // Superscript digit runs ("brain1,2"), as [start, end) offsets. Only
  // paragraphs with a digit right after other text are searched.
  async superscripts( context , rows ) {
    const searched = rows.filter( function ( row ) { return /[^\s\d][\d]/.test( row.text ); } ).slice( 0 , 400 ).map( function ( row ) {
      const hits = row.paragraph.search( "[0-9]{1,4}" , { matchWildcards: true } );
      hits.load( "items/text,items/font/superscript" );
      return { row: row , hits: hits };
    } );
    if ( !searched.length ) return;
    await context.sync();
    searched.forEach( function ( entry ) {
      const runs = [];
      let from = 0;
      entry.hits.items.forEach( function ( range ) {
        const at = entry.row.real.indexOf( range.text , from );
        if ( at < 0 ) return;
        from = at + range.text.length;
        if ( range.font.superscript === true ) runs.push( [ at , from ] );
      } );
      const merged = [];
      runs.forEach( function ( run ) {
        const last = merged[ merged.length - 1 ];
        if ( last && /^[\s,\u2013\u2014-]*$/.test( entry.row.real.slice( last[ 1 ] , run[ 0 ] ) ) ) last[ 1 ] = run[ 1 ];
        else merged.push( run.slice() );
      } );
      entry.row.sup = merged;
    } );
  },

  async scanText() {
    return Word.run( async function ( context ) {
      const found = await Prma.collect( context );
      const rows = await Prma.readParagraphs( context );
      try {
        await Prma.superscripts( context , rows );
      } catch ( error ) {
        // A Word without wildcard search: superscript citations are not found.
      }
      return {
        paragraphs: rows.map( function ( row , index ) { return { id: index , text: row.text , sup: row.sup }; } ),
        clusters: found.inText.concat( found.inNotes ).map( function ( cite ) { return cite.keys; } ),
      };
    } );
  },

  // Wraps each span (paragraph index, start, end, text, keys) in a citation
  // control. Word finds text by searching, so the span is the k-th match of
  // its text in its paragraph, k counted in the paragraph's text now.
  async wrapSpans( spans ) {
    return Word.run( async function ( context ) {
      const rows = await Prma.readParagraphs( context );
      const jobs = [];
      const skipped = [];
      spans.forEach( function ( span ) {
        const row = rows[ span.paragraph ];
        const keys = ( span.keys || [] ).filter( function ( key ) { return Prma.KEY_PATTERN.test( key ); } );
        if ( !row || !keys.length || row.text.slice( span.start , span.end ) !== span.text ) {
          skipped.push( { text: span.text , reason: "changed" } );
          return;
        }
        if ( span.text.length > 255 || span.text.indexOf( "^" ) >= 0 ) {
          skipped.push( { text: span.text , reason: "long" } );
          return;
        }
        let k = 0;
        let at = row.real.indexOf( span.text );
        while ( at >= 0 && at < span.start ) {
          k += 1;
          at = row.real.indexOf( span.text , at + span.text.length );
        }
        if ( at !== span.start ) {
          skipped.push( { text: span.text , reason: "changed" } );
          return;
        }
        const hits = row.paragraph.search( span.text , { matchCase: true } );
        hits.load( "items/text" );
        jobs.push( { span: span , keys: keys , hits: hits , k: k } );
      } );
      if ( jobs.length ) await context.sync();
      let wrapped = 0;
      jobs.forEach( function ( job ) {
        const range = job.hits.items[ job.k ];
        if ( !range || range.text !== job.span.text ) {
          skipped.push( { text: job.span.text , reason: "changed" } );
          return;
        }
        Prma.newCiteControl( range , job.keys );
        wrapped += 1;
      } );
      if ( wrapped ) await context.sync();
      return { wrapped: wrapped , skipped: skipped };
    } );
  },

  // Replaces a reference list written as text with the managed bibliography
  // (or just removes it, when the document has one). Looks for it afresh, so
  // only what PRMA reads as that list now is removed.
  async replaceReflist() {
    const found = await this.findPasted( this.docStyle() );
    if ( !found.reflist || !found.reflist.paragraphs.length ) return false;
    await Word.run( async function ( context ) {
      const existing = context.document.contentControls.getByTag( Prma.BIB_TAG );
      existing.load( "items/id" );
      const paragraphs = context.document.body.paragraphs;
      paragraphs.load( "items" );
      await context.sync();
      const doomed = found.reflist.paragraphs.map( function ( index ) { return paragraphs.items[ index ]; } ).filter( Boolean );
      if ( !doomed.length ) return;
      if ( !existing.items.length ) {
        const control = doomed[ 0 ].insertParagraph( "" , "Before" ).insertContentControl();
        control.tag = Prma.BIB_TAG;
        control.title = Prma.TITLE_BIB;
        control.appearance = "BoundingBox";
      }
      doomed.forEach( function ( paragraph ) { paragraph.delete(); } );
      await context.sync();
    } );
    return true;
  },

  // -- small UI helpers for the pane and picker -------------------------------

  el( tag , className , text ) {
    const node = document.createElement( tag );
    if ( className ) node.className = className;
    if ( text != null ) node.textContent = String( text );
    return node;
  },

  // What a citation names a paper by: its Zotero key, short and the same
  // as in Zotero; its PRMA key (a DOI) only when it has none.
  paperId( paper ) {
    return String( paper.zkey || paper.key || "" );
  },

  paperLine( paper ) {
    const authors = Array.isArray( paper.authors ) ? paper.authors : [];
    let who = authors.length ? String( authors[ 0 ] ) : "";
    if ( authors.length > 2 ) who += " et al.";
    else if ( authors.length === 2 ) who += " & " + String( authors[ 1 ] );
    const year = paper.year ? " (" + paper.year + ")" : "";
    return { who: who + year , title: String( paper.title || paper.key ) , journal: String( paper.journal || "" ) };
  },
};

class PrmaError extends Error {
  constructor( message , kind , status ) {
    super( message );
    this.kind = kind;
    this.status = status || 0;
  }
}

Prma.applySetup();
