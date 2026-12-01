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
// - Refresh reads every citation in document order, asks PRMA to render them
//   together (POST /api/cite/document: numbering, 2020a/b, sorting), and
//   rewrites each control and the bibliography. Moving or deleting a
//   citation is followed by the next refresh.
// - A note style (Chicago full note) keeps each citation in a footnote;
//   switching between a note style and an in-text one moves them.
//
// The PRMA address and API key are kept in this origin's localStorage on this
// computer. The address is empty until someone types one, which means the
// PRMA that serves these pages. The key is sent only as the Authorization
// header to that address, and never logged.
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
  SETUP_STORE: "prma.word.setup",
  SETUP_PARAM: "prma_setup",
  SERVER_PATTERN: /^https:\/\/[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?$/,
  STYLE_SETTING: "prma.style",
  CITE_TAG: "PRMA:CITE:",
  BIB_TAG: "PRMA:BIB",
  TITLE_CITE: "PRMA reference",
  TITLE_BIB: "PRMA bibliography",
  KEY_PATTERN: /^[^\s|]{1,300}$/,
  SEPARATOR: "|",
  host: "word",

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

  // The address typed in Style & Settings, or "" for the PRMA serving these pages.
  savedServer() {
    try {
      return window.localStorage.getItem( this.SERVER_STORE ) || "";
    } catch ( error ) {
      return "";
    }
  },

  // The PRMA the calls go to.
  server() {
    return this.savedServer() || window.location.origin;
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

  async api( path , options ) {
    const settings = options || {};
    const key = this.apiKey();
    if ( !key ) throw new PrmaError( this.t( "word.errors.no_key" ) , "no_key" );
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
      throw new PrmaError( typeof message === "string" ? message : "HTTP " + response.status , "http" );
    }
    return data;
  },

  // -- the document's style ----------------------------------------------------

  docStyle() {
    return String( Office.context.document.settings.get( this.STYLE_SETTING ) || "" );
  },

  saveDocStyle( style ) {
    Office.context.document.settings.set( this.STYLE_SETTING , String( style || "" ) );
    return new Promise( function ( resolve , reject ) {
      Office.context.document.settings.saveAsync( function ( result ) {
        if ( result.status === Office.AsyncResultStatus.Succeeded ) resolve();
        else reject( new PrmaError( String( result.error && result.error.message || "could not save the style" ) , "settings" ) );
      } );
    } );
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

  // Renders every citation and the bibliography. Returns PRMA's reply, with
  // how many citations there were.
  async refresh() {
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
  constructor( message , kind ) {
    super( message );
    this.kind = kind;
  }
}

Prma.applySetup();
