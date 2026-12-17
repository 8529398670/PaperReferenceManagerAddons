// PRMA References for Google Slides: reading and writing the presentation.
// Doc.js is the same for Google Docs; Host.js picks between the two.
//
// The presentation model, the same as the PowerPoint add-in's
// (static/word/powerpoint.js):
// - The citation style is the document property prma.style, as in Docs.
// - Slides has no named ranges, so each text box's citations are kept in the
//   document property prma.box.<object id>: JSON {c: [{k: [keys], t: "text"}],
//   h, o}, c in the order they appear in its text. t is exactly what was last
//   written. A refresh finds each t in the box's text, each after the one
//   before; a citation whose text is gone was deleted (or retyped) and is
//   dropped.
// - For some seconds after a script writes to a presentation, the next script
//   can still be given it as it was before. Taking that for an edit would drop
//   the citation just placed. So h is the hash of the box's text as last
//   written, and o the hashes of what it held before, with the time; a box
//   that reads as one of o, or a slide object just made (prma.made) that is
//   not there, means an old copy: {stale: true}, and the page asks again.
// - Citations are rendered in reading order: slide by slide, and on a slide
//   box by box from the top, then from the left.
// - The bibliography is one or more slides holding a text box with the alt
//   text title BIB_BODY. A long one spills onto more slides.
// - A note style puts a superscript number in the text, and that slide's notes
//   in a text box along its bottom, with the alt text title NOTES_BOX. Numbers
//   start at 1 on each slide.
//
// Only SlidesApp is used, so presentations.currentonly (this presentation
// only) is enough. Tables, charts and speaker notes are not read.
"use strict";

const BOX_PROP = "prma.box.";
const MADE_PROP = "prma.made";
const STALE_MS = 60000;
const MADE_MS = 30000;
const NOTES_BOX = "PRMA notes";
const BIB_BODY = "PRMA references";
const BIB_HEAD = "PRMA references title";
const BIB_FONT = 14;
const NOTES_FONT = 10;
const BIB_INDENT_PT = 24;
// An invisible word joiner. Around a bare number it makes the citation's text
// unique, so a refresh cannot take a digit in the slide's own text for it.
const JOINER = "⁠";
const BARE_NUMBER = /^[\d\s,;\-‐-―]+$/;

// -- a box's citations -------------------------------------------------------------

function parseJson_( value ) {
  try {
    const data = JSON.parse( String( value || "null" ) );
    return data && typeof data === "object" ? data : {};
  } catch ( error ) {
    return {};
  }
}

function parseBox_( value ) {
  const list = parseJson_( value ).c;
  if ( !Array.isArray( list ) ) return [];
  return list.filter( function ( entry ) {
    return entry && Array.isArray( entry.k ) && typeof entry.t === "string" && entry.t;
  } ).map( function ( entry ) {
    return { k: cleanKeys_( entry.k ) , t: entry.t };
  } ).filter( function ( entry ) { return entry.k.length; } );
}

// A short fingerprint of a box's text (FNV-1a, and the length).
function hash_( text ) {
  let hash = 0x811c9dc5;
  for ( let i = 0 ; i < text.length ; i++ ) hash = Math.imul( hash ^ text.charCodeAt( i ) , 0x01000193 );
  return text.length + "." + ( hash >>> 0 ).toString( 36 );
}

// The texts a box held before the latest writes: [[hash, time], ...].
function recent_( saved ) {
  return ( Array.isArray( saved.o ) ? saved.o : [] ).filter( function ( old ) { return Array.isArray( old ) && Date.now() - old[ 1 ] < STALE_MS; } );
}

// Whether `text` is what the box held before the last write to it.
function staleBox_( value , text ) {
  const saved = parseJson_( value );
  const hash = hash_( text );
  return hash !== saved.h && recent_( saved ).some( function ( old ) { return old[ 0 ] === hash; } );
}

// Saves a box's citations; `before` and `after` are its text before and after
// the write they go with.
function saveBox_( boxId , entries , before , after ) {
  const store = PropertiesService.getDocumentProperties();
  if ( !entries.length ) {
    store.deleteProperty( BOX_PROP + boxId );
    return;
  }
  const hash = hash_( after );
  const old = recent_( parseJson_( store.getProperty( BOX_PROP + boxId ) ) ).concat( [ [ hash_( before ) , Date.now() ] ] )
    .filter( function ( item ) { return item[ 0 ] !== hash; } ).slice( -8 );
  const value = JSON.stringify( { c: entries.map( function ( entry ) { return { k: entry.k , t: entry.t }; } ) , h: hash , o: old } );
  if ( value.length > PROPERTY_MAX ) throw new Error( t_( "errors.box_full" ) );
  store.setProperty( BOX_PROP + boxId , value );
}

// Notes a box this add-on has just made, to wait for it on the next read.
function made_( shape ) {
  const store = PropertiesService.getDocumentProperties();
  const list = madeNow_( store.getProperty( MADE_PROP ) ).concat( [ [ shape.getObjectId() , Date.now() ] ] );
  store.setProperty( MADE_PROP , JSON.stringify( { m: list.slice( -100 ) } ) );
}

function madeNow_( value ) {
  const list = parseJson_( value ).m;
  return ( Array.isArray( list ) ? list : [] ).filter( function ( item ) { return Array.isArray( item ) && Date.now() - item[ 1 ] < MADE_MS; } );
}

// A box this add-on removes is no longer waited for.
function unmake_( shape ) {
  const store = PropertiesService.getDocumentProperties();
  const id = shape.getObjectId();
  const list = madeNow_( store.getProperty( MADE_PROP ) );
  const left = list.filter( function ( item ) { return item[ 0 ] !== id; } );
  if ( left.length !== list.length ) store.setProperty( MADE_PROP , JSON.stringify( { m: left } ) );
}

// Each entry's place in the text, in order; entries not found are dropped.
function locate_( text , entries ) {
  const found = [];
  let from = 0;
  entries.forEach( function ( entry ) {
    const at = text.indexOf( entry.t , from );
    if ( at < 0 ) return;
    found.push( { k: entry.k , t: entry.t , start: at } );
    from = at + entry.t.length;
  } );
  return found;
}

// `entries` plus one more at its place, or null when reading them back would
// put any of them somewhere else (an earlier copy of the same text).
function withEntry_( text , entries , added ) {
  const all = entries.concat( [ added ] ).sort( function ( a , b ) { return a.start - b.start; } );
  const check = locate_( text , all );
  const same = check.length === all.length && check.every( function ( entry , index ) { return entry.start === all[ index ].start; } );
  return same ? all : null;
}

// -- reading the presentation --------------------------------------------------------

// A shape's text, without the newline every shape's text ends in; null when
// it holds something that is not plain text (a slide number), whose offsets
// could not be trusted.
function boxText_( shape ) {
  const range = shape.getText();
  const text = String( range.asString() || "" );
  if ( range.getLength() !== text.length ) return null;
  return text.endsWith( "\n" ) ? text.slice( 0 , -1 ) : text;
}

// Every shape on a page, those in groups included, from the top, then from
// the left.
function shapesOf_( page ) {
  const out = [];
  function walk( elements ) {
    elements.forEach( function ( element ) {
      const type = element.getPageElementType();
      if ( type === SlidesApp.PageElementType.SHAPE ) {
        out.push( { shape: element.asShape() , id: element.getObjectId() , top: element.getTop() , left: element.getLeft() , title: String( element.getTitle() || "" ) } );
      } else if ( type === SlidesApp.PageElementType.GROUP ) {
        walk( element.asGroup().getChildren() );
      }
    } );
  }
  walk( page.getPageElements() );
  return out.sort( function ( a , b ) { return ( a.top - b.top ) || ( a.left - b.left ); } );
}

// {slides: [{slide, notes, bibBody, boxes: [{shape, id, text, entries}]}],
// cites: [{slide, box, entry}] in reading order, live: {box id: true}, stale:
// whether this is an old copy of the presentation}. With `every`, boxes without citations are read too (for citations as text).
function readSlides_( every ) {
  const props = PropertiesService.getDocumentProperties().getProperties();
  const cites = [];
  const live = {};
  const seen = {};
  let stale = false;
  const slides = SlidesApp.getActivePresentation().getSlides().map( function ( slide ) {
    const out = { slide: slide , notes: [] , bibBody: null , boxes: [] };
    shapesOf_( slide ).forEach( function ( item ) {
      seen[ item.id ] = true;
      if ( item.title === NOTES_BOX ) return out.notes.push( item.shape );
      if ( item.title === BIB_BODY ) return out.bibBody ? null : out.bibBody = item.shape;
      if ( item.title === BIB_HEAD ) return null;
      const value = props[ BOX_PROP + item.id ];
      if ( value == null && !every ) return null;
      live[ item.id ] = true;
      const text = boxText_( item.shape );
      if ( text === null ) return null;
      if ( staleBox_( value , text ) ) stale = true;
      const box = { shape: item.shape , id: item.id , text: text , entries: locate_( text , parseBox_( value ) ) };
      out.boxes.push( box );
      box.entries.forEach( function ( entry ) { cites.push( { slide: out , box: box , entry: entry } ); } );
      return null;
    } );
    return out;
  } );
  if ( madeNow_( props[ MADE_PROP ] ).some( function ( item ) { return !seen[ item[ 0 ] ]; } ) ) stale = true;
  return { slides: slides , cites: cites , live: live , props: props , stale: stale };
}

// -- writing text --------------------------------------------------------------------

function plain_( runs ) {
  return runs.map( function ( run ) { return run.text; } ).join( "" );
}

function formatSlideRuns_( shape , start , runs ) {
  const all = shape.getText();
  let at = start;
  runs.forEach( function ( run ) {
    if ( !run.text.length ) return;
    const offset = SlidesApp.TextBaselineOffset;
    all.getRange( at , at + run.text.length ).getTextStyle()
      .setItalic( Boolean( run.italic ) )
      .setBold( Boolean( run.bold ) )
      .setSmallCaps( Boolean( run.smallCaps ) )
      .setBaselineOffset( run.superscript ? offset.SUPERSCRIPT : run.subscript ? offset.SUBSCRIPT : offset.NONE );
    at += run.text.length;
  } );
}

// Replaces `length` characters at `start` with the runs. The new text goes in
// before the old text is cleared, so it keeps that place's font and colour.
function writeSlideRuns_( shape , start , length , runs ) {
  const text = plain_( runs );
  shape.getText().insertText( start , text );
  if ( length ) shape.getText().getRange( start + text.length , start + text.length + length ).clear();
  formatSlideRuns_( shape , start , runs );
}

// Replaces a box's whole text with paragraphs of runs.
function writeParagraphs_( shape , paragraphs , size ) {
  const all = [];
  paragraphs.forEach( function ( runs , index ) {
    if ( index ) all.push( { text: "\n" } );
    runs.forEach( function ( run ) { all.push( run ); } );
  } );
  shape.getText().setText( plain_( all ) );
  formatSlideRuns_( shape , 0 , all );
  shape.getText().getTextStyle().setFontSize( size );
}

function pageSize_() {
  const presentation = SlidesApp.getActivePresentation();
  return { width: presentation.getPageWidth() , height: presentation.getPageHeight() };
}

function addBox_( slide , title , box , alignment ) {
  const shape = slide.insertTextBox( "" , box.left , box.top , box.width , box.height );
  shape.setTitle( title );
  shape.setContentAlignment( alignment );
  made_( shape );
  return shape;
}

// A slide's notes box: made, rewritten, or removed when it has no notes.
function writeNotesBox_( entry , notes , size ) {
  if ( !notes.length ) {
    entry.notes.forEach( function ( shape ) {
      unmake_( shape );
      shape.remove();
    } );
    return;
  }
  const lines = notes.map( function ( runs , index ) { return [ { text: String( index + 1 ) + ". " } ].concat( runs ); } );
  const chars = Math.max( 20 , Math.floor( size.width * 0.9 / ( NOTES_FONT * 0.5 ) ) );
  const rows = lines.reduce( function ( sum , runs ) { return sum + Math.max( 1 , Math.ceil( plain_( runs ).length / chars ) ); } , 0 );
  // A Slides text box has an inset of 7.2 pt above and below its text.
  const height = Math.min( size.height * 0.4 , rows * NOTES_FONT * 1.25 + 16 );
  const box = { left: size.width * 0.05 , top: size.height - height - size.height * 0.02 , width: size.width * 0.9 , height: height };
  let shape = entry.notes[ 0 ];
  entry.notes.slice( 1 ).forEach( function ( extra ) {
    unmake_( extra );
    extra.remove();
  } );
  if ( shape ) shape.setTop( box.top ).setHeight( box.height );
  else shape = addBox_( entry.slide , NOTES_BOX , box , SlidesApp.ContentAlignment.BOTTOM );
  writeParagraphs_( shape , lines , NOTES_FONT );
}

// -- the bibliography slides -----------------------------------------------------------

// Splits the entries into slide-sized pages, by an estimate of their lines.
function bibPages_( paragraphs , size ) {
  const chars = Math.max( 20 , Math.floor( size.width * 0.88 / ( BIB_FONT * 0.5 ) ) );
  const room = Math.floor( size.height * 0.72 / ( BIB_FONT * 1.2 ) );
  const pages = [ [] ];
  let used = 0;
  paragraphs.forEach( function ( runs ) {
    const lines = Math.max( 1 , Math.ceil( plain_( runs ).length / chars ) );
    if ( used + lines > room && pages[ pages.length - 1 ].length ) {
      pages.push( [] );
      used = 0;
    }
    pages[ pages.length - 1 ].push( runs );
    used += lines;
  } );
  return pages;
}

// The bibliography's box, in line with the theme's title when there is one.
function addBibBody_( slide , size , head ) {
  const left = head ? head.getLeft() : size.width * 0.06;
  const width = head ? head.getWidth() : size.width * 0.88;
  return addBox_( slide , BIB_BODY , { left: left , top: size.height * 0.2 , width: width , height: size.height * 0.74 } , SlidesApp.ContentAlignment.TOP );
}

// Adds one references slide at `index`: the theme's own title when it has a
// title-only layout, otherwise a plain box for it.
function addBibSlide_( index , heading , size ) {
  const presentation = SlidesApp.getActivePresentation();
  let slide;
  try {
    slide = presentation.insertSlide( index , SlidesApp.PredefinedLayout.TITLE_ONLY );
  } catch ( error ) {
    slide = presentation.insertSlide( index );
  }
  const placeholder = slide.getPlaceholder( SlidesApp.PlaceholderType.TITLE );
  if ( placeholder ) {
    placeholder.asShape().getText().setText( heading );
    placeholder.setTitle( BIB_HEAD );
  } else {
    const head = addBox_( slide , BIB_HEAD , { left: size.width * 0.06 , top: size.height * 0.05 , width: size.width * 0.88 , height: size.height * 0.12 } , SlidesApp.ContentAlignment.MIDDLE );
    head.getText().setText( heading );
    head.getText().getTextStyle().setFontSize( 28 ).setBold( true );
  }
  return { slide: slide , bibBody: addBibBody_( slide , size , placeholder ) };
}

function slideIndex_( slide ) {
  const id = slide.getObjectId();
  return SlidesApp.getActivePresentation().getSlides().findIndex( function ( other ) { return other.getObjectId() === id; } );
}

function writeBibSlides_( read , reply , size ) {
  const targets = read.slides.filter( function ( entry ) { return entry.bibBody; } );
  if ( !targets.length ) return;
  const entries = Array.isArray( reply.bibliography ) ? reply.bibliography : [];
  const paragraphs = entries.map( function ( entry ) { return cleanRuns_( entry.runs ); } ).filter( function ( runs ) { return runs.length; } );
  if ( !paragraphs.length ) paragraphs.push( [ { text: t_( "bibliography_placeholder" ) || "[Bibliography]" } ] );
  const pages = bibPages_( paragraphs , size );
  const heading = t_( "references_title" ) || "References";
  while ( targets.length < pages.length ) {
    const after = slideIndex_( targets[ targets.length - 1 ].slide );
    targets.push( addBibSlide_( after + 1 , heading + " (" + ( targets.length + 1 ) + ")" , size ) );
  }
  // Fewer pages than slides: only our boxes go when the person has put
  // something else on a spare slide.
  targets.splice( pages.length ).forEach( function ( spare ) {
    unmake_( spare.bibBody );
    const others = spare.slide.getPageElements().some( function ( element ) {
      const title = String( element.getTitle() || "" );
      return title !== BIB_BODY && title !== BIB_HEAD;
    } );
    if ( others ) spare.bibBody.remove();
    else spare.slide.remove();
  } );
  targets.forEach( function ( target , index ) {
    writeParagraphs_( target.bibBody , pages[ index ] , BIB_FONT );
    target.bibBody.getText().getParagraphStyle().setIndentStart( reply.hanging ? BIB_INDENT_PT : 0 ).setIndentFirstLine( 0 );
  } );
}

// Adds the references slide at the end, unless there is one already, and
// shows it. Returns whether it added one.
function slidesPlaceBibliography_() {
  const first = readSlides_( false ).slides.filter( function ( entry ) { return entry.bibBody; } )[ 0 ];
  if ( first ) {
    first.slide.selectAsCurrentPage();
    return false;
  }
  const size = pageSize_();
  const count = SlidesApp.getActivePresentation().getSlides().length;
  const added = addBibSlide_( count , t_( "references_title" ) || "References" , size );
  writeParagraphs_( added.bibBody , [ [ { text: t_( "bibliography_placeholder" ) || "[Bibliography]" } ] ] , BIB_FONT );
  added.slide.selectAsCurrentPage();
  return true;
}

// -- the refresh -------------------------------------------------------------------------

function slidesClusters_() {
  const read = readSlides_( false );
  return { stale: read.stale , style: docStyle_() , clusters: read.cites.map( function ( cite ) { return cite.entry.k; } ) };
}

// What one citation's text becomes.
function slideCiteRuns_( rendered , keys ) {
  const runs = cleanRuns_( rendered.runs );
  const missing = ( rendered.missing || [] ).map( String );
  if ( missing.length ) {
    const label = t_( "errors.missing_label" , { keys: missing.join( ", " ) } ) || "[" + missing.join( ", " ) + "]";
    runs.push( { text: ( runs.length ? " " : "" ) + label } );
  }
  return plain_( runs ).trim() ? runs : [ { text: "[" + keys.join( ", " ) + "]" } ];
}

function joinBareNumber_( runs ) {
  if ( !BARE_NUMBER.test( plain_( runs ) ) ) return runs;
  const out = runs.map( function ( run ) { return Object.assign( {} , run ); } );
  out[ 0 ].text = JOINER + out[ 0 ].text;
  out[ out.length - 1 ].text += JOINER;
  return out;
}

// As applyRender_ in Doc.js: {again: true} when the presentation changed
// since the page read it, otherwise {count, missing}.
function slidesApplyRender_( reply , asked ) {
  const read = readSlides_( false );
  if ( read.stale ) return { again: true };
  const now = JSON.stringify( read.cites.map( function ( cite ) { return cite.entry.k; } ) );
  if ( now !== JSON.stringify( asked || [] ) || !reply || !Array.isArray( reply.clusters ) || reply.clusters.length !== read.cites.length ) return { again: true };
  const size = pageSize_();
  const notes = read.slides.map( function () { return []; } );
  read.cites.forEach( function ( cite , index ) {
    const runs = slideCiteRuns_( reply.clusters[ index ] || { runs: [] , missing: cite.entry.k } , cite.entry.k );
    if ( reply.note ) {
      const list = notes[ read.slides.indexOf( cite.slide ) ];
      list.push( runs );
      cite.entry.runs = joinBareNumber_( [ { text: String( list.length ) , superscript: true } ] );
    } else {
      cite.entry.runs = joinBareNumber_( runs );
    }
  } );
  read.slides.forEach( function ( slide , index ) {
    slide.boxes.forEach( function ( box ) {
      // From the last citation back, so earlier places hold.
      box.entries.slice().reverse().forEach( function ( entry ) {
        writeSlideRuns_( box.shape , entry.start , entry.t.length , entry.runs );
        entry.t = plain_( entry.runs );
      } );
      saveBox_( box.id , box.entries , box.text , boxText_( box.shape ) || "" );
    } );
    writeNotesBox_( slide , notes[ index ] , size );
  } );
  writeBibSlides_( read , reply , size );
  // Boxes that were deleted.
  const store = PropertiesService.getDocumentProperties();
  Object.keys( read.props ).forEach( function ( prop ) {
    if ( prop.startsWith( BOX_PROP ) && !read.live[ prop.slice( BOX_PROP.length ) ] ) store.deleteProperty( prop );
  } );
  return { count: read.cites.length , missing: ( reply.missing || [] ).map( String ) };
}

// -- the cursor ----------------------------------------------------------------------------

// The text box the cursor is in, or the one box selected (its end):
// {id, text, start, end, entries}, or null.
function slidesCursor_() {
  const selection = SlidesApp.getActivePresentation().getSelection();
  const range = selection ? selection.getPageElementRange() : null;
  const elements = range ? range.getPageElements() : [];
  if ( elements.length !== 1 || elements[ 0 ].getPageElementType() !== SlidesApp.PageElementType.SHAPE ) return null;
  const shape = elements[ 0 ].asShape();
  const page = shape.getParentPage();
  if ( !page || page.getPageType() !== SlidesApp.PageType.SLIDE ) return null;
  if ( [ NOTES_BOX , BIB_BODY , BIB_HEAD ].indexOf( String( shape.getTitle() || "" ) ) >= 0 ) return null;
  const text = boxText_( shape );
  if ( text === null ) return null;
  const typed = selection.getTextRange();
  const start = typed ? Math.min( typed.getStartIndex() , text.length ) : text.length;
  const end = typed ? Math.min( typed.getEndIndex() , text.length ) : text.length;
  const id = shape.getObjectId();
  const value = PropertiesService.getDocumentProperties().getProperty( BOX_PROP + id );
  if ( staleBox_( value , text ) ) throw new Error( t_( "errors.busy" ) );
  const entries = locate_( text , parseBox_( value ) );
  return { id: id , text: text , start: start , end: end , typed: Boolean( typed ) , entries: entries };
}

// Where the picker's citation goes, read when the command starts: {id, name,
// keys} for the citation the cursor is in (or just after), or {place} for a
// new one. The picker sends it back to slidesPlaceCitation_.
function slidesCitationAtCursor_() {
  const at = slidesCursor_();
  if ( !at ) throw new Error( t_( "errors.no_cursor" ) );
  const index = at.typed ? at.entries.findIndex( function ( entry ) {
    const last = entry.start + entry.t.length;
    return at.end > at.start ? at.start < last && at.end > entry.start : at.start > entry.start && at.start <= last;
  } ) : -1;
  if ( index >= 0 ) return { id: at.id , name: JSON.stringify( [ index , at.entries[ index ].t ] ) , keys: at.entries[ index ].k };
  return { id: "" , name: "" , keys: [] , place: { id: at.id , index: at.end , text: at.text } };
}

function boxById_( id ) {
  const element = SlidesApp.getActivePresentation().getPageElementById( String( id || "" ) );
  if ( !element || element.getPageElementType() !== SlidesApp.PageElementType.SHAPE ) throw new Error( t_( "errors.no_cursor" ) );
  const shape = element.asShape();
  const text = boxText_( shape );
  if ( text === null ) throw new Error( t_( "errors.no_cursor" ) );
  const value = PropertiesService.getDocumentProperties().getProperty( BOX_PROP + id );
  if ( staleBox_( value , text ) ) throw new Error( t_( "errors.busy" ) );
  return { shape: shape , text: text , entries: locate_( text , parseBox_( value ) ) };
}

// Changes the citation slidesCitationAtCursor_ named, or puts a new one, as a
// placeholder, where the cursor was.
function slidesPlaceCitation_( keys , editId , editName , place ) {
  if ( editId ) {
    const box = boxById_( editId );
    const named = JSON.parse( editName );
    const entry = box.entries[ named[ 0 ] ];
    if ( !entry || entry.t !== named[ 1 ] ) throw new Error( t_( "errors.adopt_changed" ) );
    entry.k = keys;
    saveBox_( editId , box.entries , box.text , box.text );
    return;
  }
  if ( !place || !Number.isInteger( place.index ) ) throw new Error( t_( "errors.no_cursor" ) );
  const box = boxById_( place.id );
  if ( box.text !== place.text || place.index < 0 || place.index > box.text.length ) throw new Error( t_( "errors.adopt_changed" ) );
  const at = place.index;
  const text = box.text.slice( 0 , at ) + PLACEHOLDER + box.text.slice( at );
  const moved = box.entries.map( function ( entry ) {
    return { k: entry.k , t: entry.t , start: entry.start >= at ? entry.start + PLACEHOLDER.length : entry.start };
  } );
  const entries = withEntry_( text , moved , { k: keys , t: PLACEHOLDER , start: at } );
  if ( !entries ) throw new Error( t_( "errors.adopt_changed" ) );
  box.shape.getText().insertText( at , PLACEHOLDER );
  saveBox_( place.id , entries , box.text , boxText_( box.shape ) || "" );
  // The cursor goes after it, to type on from there.
  const end = at + PLACEHOLDER.length;
  box.shape.getText().getRange( end , end ).select();
}

// -- citations written as text ------------------------------------------------------------

// The superscript stretches of a box's text: [[start, end], ...].
function superscripts_( shape ) {
  const out = [];
  shape.getText().getRuns().forEach( function ( run ) {
    if ( run.getTextStyle().getBaselineOffset() !== SlidesApp.TextBaselineOffset.SUPERSCRIPT ) return;
    out.push( [ run.getStartIndex() , run.getEndIndex() ] );
  } );
  return out;
}

// A box's paragraphs as PRMA reads them: [{start, flat}], its citations
// blanked to spaces; see characters_ in Doc.js for flat.
function boxParagraphs_( box ) {
  let masked = box.text;
  box.entries.forEach( function ( entry ) {
    masked = masked.slice( 0 , entry.start ) + " ".repeat( entry.t.length ) + masked.slice( entry.start + entry.t.length );
  } );
  const sup = /\d/.test( masked ) ? superscripts_( box.shape ) : [];
  let start = 0;
  return masked.split( "\n" ).map( function ( raw ) {
    const from = start;
    start += raw.length + 1;
    const inside = sup.map( function ( range ) {
      return [ Math.max( 0 , range[ 0 ] - from ) , Math.min( raw.length , range[ 1 ] - from ) ];
    } ).filter( function ( range ) { return range[ 1 ] > range[ 0 ]; } );
    return { start: from , flat: characters_( raw , inside ) };
  } );
}

function slidesAdoptScan_() {
  const read = readSlides_( true );
  if ( read.stale ) return { stale: true };
  const paragraphs = [];
  read.slides.forEach( function ( slide ) {
    slide.boxes.forEach( function ( box ) {
      if ( !box.text.trim() ) return;
      boxParagraphs_( box ).forEach( function ( part , index ) {
        if ( part.flat.text.trim() ) paragraphs.push( { id: box.id + "/" + index , text: part.flat.text , sup: part.flat.sup } );
      } );
    } );
  } );
  return {
    style: docStyle_() ,
    clusters: read.cites.map( function ( cite ) { return cite.entry.k; } ) ,
    paragraphs: paragraphs ,
    ignore: adoptIgnored_() ,
  };
}

// As adoptWrap_ in Doc.js: {wrapped, skipped: [{text, reason}]}.
function slidesAdoptWrap_( spans ) {
  const parts = {};
  readSlides_( true ).slides.forEach( function ( slide ) {
    slide.boxes.forEach( function ( box ) {
      if ( !box.text.trim() ) return;
      boxParagraphs_( box ).forEach( function ( part , index ) { parts[ box.id + "/" + index ] = { box: box , start: part.start , flat: part.flat }; } );
    } );
  } );
  const skipped = [];
  const touched = {};
  let wrapped = 0;
  ( Array.isArray( spans ) ? spans : [] ).forEach( function ( span ) {
    const text = String( span && span.text || "" );
    const skip = function ( reason ) { skipped.push( { text: text , reason: reason } ); };
    const keys = cleanKeys_( span && span.keys );
    if ( !keys.length ) return skip( "unsupported" );
    const part = parts[ String( span.paragraph ) ];
    const start = span.start;
    const end = span.end;
    if ( !part || !Number.isInteger( start ) || !Number.isInteger( end ) || start < 0 || end <= start || end > part.flat.text.length || part.flat.text.slice( start , end ) !== text ) return skip( "changed" );
    const units = part.flat.units;
    const from = part.start + ( units ? units[ start ] : start );
    const to = part.start + ( units ? units[ end ] : end );
    if ( part.box.entries.some( function ( entry ) { return from < entry.start + entry.t.length && entry.start < to; } ) ) return skip( "changed" );
    const entries = withEntry_( part.box.text , part.box.entries , { k: keys , t: part.box.text.slice( from , to ) , start: from } );
    // An earlier copy of the same text (a bare number, mostly) would be
    // taken for this citation on the next refresh.
    if ( !entries ) return skip( "unsupported" );
    part.box.entries = entries;
    touched[ part.box.id ] = part.box;
    wrapped += 1;
    return null;
  } );
  Object.keys( touched ).forEach( function ( id ) { saveBox_( id , touched[ id ].entries , touched[ id ].text , touched[ id ].text ); } );
  return { wrapped: wrapped , skipped: skipped };
}
