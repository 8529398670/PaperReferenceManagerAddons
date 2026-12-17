// PRMA References for Google Docs: reading and writing the document.
//
// The document model, the same as the Word add-in's (static/word/common.js)
// with named ranges in place of content controls:
// - The citation style is a document property, prma.style, shared by
//   everyone who uses the add-on on this document.
// - Each citation is a named range "PRMA:CITE:<id>|<id>": the papers it
//   cites, in order, each by its Zotero item key (zkey; the paper's PRMA key
//   when it has none). A name may be at most 256 characters; a longer list
//   is kept in the document property prma.cite.<uuid> and the range is
//   named "PRMA:CITE:@<uuid>".
// - The bibliography is a named range "PRMA:BIB".
// - Refresh reads every citation in document order (tab by tab: the text,
//   then footnotes); the page that is open (the picker, the sidebar or the
//   small progress dialog) asks the person's PRMA to render them together
//   (POST /api/cite/document with format "runs"), and the reply is written
//   back into each range.
//   A note style keeps each citation in a footnote; switching between a
//   note style and an in-text one moves them.
//
// DocumentApp only knows where the cursor is; the Docs REST API (the
// advanced Docs service) knows indices, footnotes and tabs. Writing at the
// cursor puts a unique marker there with DocumentApp, saves, and finds the
// marker's index with the REST API.
"use strict";

const CITE_PREFIX = "PRMA:CITE:";
const CITE_OVERFLOW = "PRMA:CITE:@";
const OVERFLOW_PROP = "prma.cite.";
const BIB_NAME = "PRMA:BIB";
const STYLE_PROP = "prma.style";
const KEY_PATTERN = /^[^\s|]{1,300}$/;
const SEPARATOR = "|";
const NAME_MAX = 256;
const PLACEHOLDER = "[…]";
const HANGING_PT = 36;

// -- the document's style ------------------------------------------------------

function docStyle_() {
  return String( PropertiesService.getDocumentProperties().getProperty( STYLE_PROP ) || "" );
}

function saveDocStyle_( style ) {
  const props = PropertiesService.getDocumentProperties();
  if ( style ) props.setProperty( STYLE_PROP , String( style ) );
  else props.deleteProperty( STYLE_PROP );
}

// -- names -----------------------------------------------------------------------

function cleanKeys_( keys ) {
  const out = [];
  ( keys || [] ).forEach( function ( key ) {
    const text = String( key || "" ).trim();
    if ( KEY_PATTERN.test( text ) && out.indexOf( text ) < 0 ) out.push( text );
  } );
  return out;
}

// The range name for these keys. `reuse` is the name the citation has now,
// so an overflow citation keeps its property.
function citeName_( keys , reuse ) {
  const plain = CITE_PREFIX + keys.join( SEPARATOR );
  if ( plain.length <= NAME_MAX && !plain.startsWith( CITE_OVERFLOW ) ) return plain;
  const name = reuse && reuse.startsWith( CITE_OVERFLOW ) ? reuse : CITE_OVERFLOW + Utilities.getUuid();
  PropertiesService.getDocumentProperties().setProperty( OVERFLOW_PROP + name.slice( CITE_OVERFLOW.length ) , keys.join( SEPARATOR ) );
  return name;
}

// The keys a range name cites, or null when it is not a citation.
function keysOf_( name , props ) {
  if ( !String( name || "" ).startsWith( CITE_PREFIX ) ) return null;
  let list = name.slice( CITE_PREFIX.length );
  if ( name.startsWith( CITE_OVERFLOW ) ) list = props[ OVERFLOW_PROP + name.slice( CITE_OVERFLOW.length ) ] || "";
  return list.split( SEPARATOR ).map( function ( key ) { return key.trim(); } ).filter( function ( key ) { return KEY_PATTERN.test( key ); } );
}

// -- the REST API's document -----------------------------------------------------

function docId_() {
  return DocumentApp.getActiveDocument().getId();
}

function fetchDoc_( id ) {
  return Docs.Documents.get( id , { includeTabsContent: true } );
}

function update_( id , requests ) {
  if ( !requests.length ) return { replies: [] };
  return Docs.Documents.batchUpdate( { requests: requests } , id );
}

// Every tab, in the order the tab bar shows them (children after parents).
function tabs_( doc ) {
  const out = [];
  function walk( list ) {
    ( list || [] ).forEach( function ( tab ) {
      if ( tab.documentTab ) out.push( { id: tab.tabProperties.tabId , doc: tab.documentTab } );
      walk( tab.childTabs );
    } );
  }
  walk( doc.tabs );
  return out;
}

function range_( where , start , end ) {
  const range = { startIndex: start , endIndex: end , tabId: where.tabId };
  if ( where.segmentId ) range.segmentId = where.segmentId;
  return range;
}

function location_( where , index ) {
  const location = { index: index , tabId: where.tabId };
  if ( where.segmentId ) location.segmentId = where.segmentId;
  return location;
}

// Calls fn(paragraph block) for every paragraph in content, tables included.
function eachParagraph_( content , fn ) {
  ( content || [] ).forEach( function ( block ) {
    if ( block.paragraph ) fn( block );
    else if ( block.table ) {
      ( block.table.tableRows || [] ).forEach( function ( row ) {
        ( row.tableCells || [] ).forEach( function ( cell ) { eachParagraph_( cell.content , fn ); } );
      } );
    } else if ( block.tableOfContents ) eachParagraph_( block.tableOfContents.content , fn );
  } );
}

// Every segment that can hold a citation: each tab's body and footnotes.
function segments_( doc ) {
  const out = [];
  tabs_( doc ).forEach( function ( tab , order ) {
    out.push( { tabId: tab.id , segmentId: "" , order: order , content: tab.doc.body.content } );
    Object.keys( tab.doc.footnotes || {} ).forEach( function ( footnoteId ) {
      out.push( { tabId: tab.id , segmentId: footnoteId , order: order , content: tab.doc.footnotes[ footnoteId ].content } );
    } );
  } );
  return out;
}

// Where a marker string is: {tabId, segmentId, index, paragraph}.
function findMarker_( doc , marker ) {
  let found = null;
  segments_( doc ).forEach( function ( segment ) {
    if ( found ) return;
    eachParagraph_( segment.content , function ( block ) {
      if ( found ) return;
      ( block.paragraph.elements || [] ).forEach( function ( element ) {
        if ( found || !element.textRun ) return;
        const at = String( element.textRun.content || "" ).indexOf( marker );
        if ( at >= 0 ) found = { tabId: segment.tabId , segmentId: segment.segmentId , index: ( element.startIndex || 0 ) + at , paragraph: block };
      } );
    } );
  } );
  return found;
}

// -- reading the document ---------------------------------------------------------

// Every PRMA citation and bibliography: {inText, inNotes, bibs}, each item
// {id, name, tabId, segmentId, start, end, keys, order}. Citations in the
// text come first, then those in footnotes, as in the Word add-in: both at
// once only happens mid-way through a switch of style class.
function collect_( doc , props ) {
  const inText = [];
  const inNotes = [];
  const bibs = [];
  tabs_( doc ).forEach( function ( tab , order ) {
    const noteAt = {};
    const newlines = { "": {} };
    eachParagraph_( tab.doc.body.content , function ( block ) {
      newlines[ "" ][ block.endIndex - 1 ] = true;
      ( block.paragraph.elements || [] ).forEach( function ( element ) {
        if ( element.footnoteReference ) noteAt[ element.footnoteReference.footnoteId ] = element.startIndex || 0;
      } );
    } );
    Object.keys( tab.doc.footnotes || {} ).forEach( function ( footnoteId ) {
      newlines[ footnoteId ] = {};
      eachParagraph_( tab.doc.footnotes[ footnoteId ].content , function ( block ) { newlines[ footnoteId ][ block.endIndex - 1 ] = true; } );
    } );
    const named = tab.doc.namedRanges || {};
    Object.keys( named ).forEach( function ( name ) {
      ( named[ name ].namedRanges || [] ).forEach( function ( namedRange ) {
        const span = span_( namedRange.ranges );
        if ( !span || !newlines[ span.segmentId ] ) return;
        // Never take a paragraph's own end into a rewrite: deleting it
        // would join the paragraph to the next one.
        let end = span.end;
        while ( end > span.start && newlines[ span.segmentId ][ end - 1 ] ) end -= 1;
        const item = { id: namedRange.namedRangeId , name: name , tabId: tab.id , segmentId: span.segmentId , start: span.start , end: end , order: order };
        if ( name === BIB_NAME ) {
          if ( !span.segmentId ) bibs.push( item );
          return;
        }
        const keys = keysOf_( name , props );
        if ( !keys ) return;
        item.keys = keys;
        if ( !span.segmentId ) inText.push( item );
        else if ( noteAt[ span.segmentId ] != null ) {
          item.noteAt = noteAt[ span.segmentId ];
          inNotes.push( item );
        }
      } );
    } );
  } );
  inText.sort( function ( a , b ) { return a.order - b.order || a.start - b.start; } );
  inNotes.sort( function ( a , b ) { return a.order - b.order || a.noteAt - b.noteAt || a.start - b.start; } );
  return { inText: inText , inNotes: inNotes , bibs: bibs };
}

// One named range's extent. Typing can split it into pieces; they are
// taken as one span in the first piece's segment.
function span_( ranges ) {
  if ( !ranges || !ranges.length ) return null;
  const segmentId = ranges[ 0 ].segmentId || "";
  let start = Infinity;
  let end = -Infinity;
  ranges.forEach( function ( range ) {
    if ( ( range.segmentId || "" ) !== segmentId ) return;
    start = Math.min( start , range.startIndex || 0 );
    end = Math.max( end , range.endIndex || 0 );
  } );
  return end > start ? { segmentId: segmentId , start: start , end: end } : null;
}

// -- writing the document ----------------------------------------------------------

function styleRequest_( where , start , end , run ) {
  return {
    updateTextStyle: {
      range: range_( where , start , end ) ,
      textStyle: {
        italic: Boolean( run.italic ) ,
        bold: Boolean( run.bold ) ,
        smallCaps: Boolean( run.smallCaps ) ,
        baselineOffset: run.superscript ? "SUPERSCRIPT" : run.subscript ? "SUBSCRIPT" : "NONE" ,
      } ,
      fields: "italic,bold,smallCaps,baselineOffset" ,
    } ,
  };
}

// Requests that replace an item's text with runs, keeping it a named range
// called `name`. Returns {requests, length}.
function rewrite_( item , runs , name ) {
  const requests = [ { deleteNamedRange: { namedRangeId: item.id } } ];
  if ( item.end > item.start ) requests.push( { deleteContentRange: { range: range_( item , item.start , item.end ) } } );
  let parts = ( runs || [] ).filter( function ( run ) { return run.text; } );
  if ( !parts.length ) parts = [ { text: PLACEHOLDER } ];
  const text = parts.map( function ( run ) { return run.text; } ).join( "" );
  requests.push( { insertText: { location: location_( item , item.start ) , text: text } } );
  let at = item.start;
  parts.forEach( function ( run ) {
    requests.push( styleRequest_( item , at , at + run.text.length , run ) );
    at += run.text.length;
  } );
  requests.push( { createNamedRange: { name: name , range: range_( item , item.start , item.start + text.length ) } } );
  return { requests: requests , length: text.length };
}

function bibliographyRuns_( reply ) {
  const entries = reply.bibliography || [];
  if ( !entries.length ) return [ { text: t_( "bibliography_placeholder" ) || "[Bibliography]" } ];
  const runs = [];
  entries.forEach( function ( entry , index ) {
    if ( index ) runs.push( { text: "\n" } );
    cleanRuns_( entry.runs ).forEach( function ( run ) { runs.push( run ); } );
  } );
  return runs;
}

// The index just before a footnote's last newline, where its text goes.
function footnoteEnd_( doc , tabId , footnoteId ) {
  const tab = tabs_( doc ).filter( function ( one ) { return one.id === tabId; } )[ 0 ];
  const note = tab && ( tab.doc.footnotes || {} )[ footnoteId ];
  let end = 1;
  eachParagraph_( note ? note.content : [] , function ( block ) { end = block.endIndex - 1; } );
  return Math.max( end , 0 );
}

// Moves citations into footnotes for a note style, or out of them for an
// in-text one. Returns whether anything moved.
function settleNotes_( id , found , note ) {
  if ( note && found.inText.length ) {
    const cites = found.inText.slice().sort( function ( a , b ) { return b.start - a.start; } );
    const requests = [];
    cites.forEach( function ( cite ) {
      requests.push( { deleteNamedRange: { namedRangeId: cite.id } } );
      if ( cite.end > cite.start ) requests.push( { deleteContentRange: { range: range_( cite , cite.start , cite.end ) } } );
      requests.push( { createFootnote: { location: location_( cite , cite.start ) } } );
    } );
    const notes = update_( id , requests ).replies.filter( function ( reply ) { return reply && reply.createFootnote; } );
    const doc = fetchDoc_( id );
    const fill = [];
    notes.forEach( function ( reply , index ) {
      const cite = cites[ index ];
      const where = { tabId: cite.tabId , segmentId: reply.createFootnote.footnoteId };
      const at = footnoteEnd_( doc , cite.tabId , where.segmentId );
      fill.push( { insertText: { location: location_( where , at ) , text: PLACEHOLDER } } );
      fill.push( { createNamedRange: { name: cite.name , range: range_( where , at , at + PLACEHOLDER.length ) } } );
    } );
    update_( id , fill );
    return true;
  }
  if ( !note && found.inNotes.length ) {
    // Each footnote goes, and its citations take its reference's place.
    const byNote = {};
    found.inNotes.forEach( function ( cite ) {
      const key = cite.tabId + "/" + cite.segmentId;
      ( byNote[ key ] = byNote[ key ] || [] ).push( cite );
    } );
    const groups = Object.keys( byNote ).map( function ( key ) { return byNote[ key ]; } );
    groups.sort( function ( a , b ) { return b[ 0 ].noteAt - a[ 0 ].noteAt; } );
    const requests = [];
    groups.forEach( function ( cites ) {
      const where = { tabId: cites[ 0 ].tabId , segmentId: "" };
      const at = cites[ 0 ].noteAt;
      requests.push( { deleteContentRange: { range: range_( where , at , at + 1 ) } } );
      cites.slice().reverse().forEach( function ( cite , index ) {
        const text = index ? PLACEHOLDER + " " : PLACEHOLDER;
        requests.push( { insertText: { location: location_( where , at ) , text: text } } );
        requests.push( { createNamedRange: { name: cite.name , range: range_( where , at , at + PLACEHOLDER.length ) } } );
      } );
    } );
    update_( id , requests );
    return true;
  }
  return false;
}

// Drops overflow key lists no citation names any more.
function pruneOverflow_( props , cites ) {
  const used = {};
  cites.forEach( function ( cite ) { used[ cite.name ] = true; } );
  const store = PropertiesService.getDocumentProperties();
  Object.keys( props ).forEach( function ( prop ) {
    if ( prop.startsWith( OVERFLOW_PROP ) && !used[ CITE_OVERFLOW + prop.slice( OVERFLOW_PROP.length ) ] ) store.deleteProperty( prop );
  } );
}

// What PRMA is asked to render: the document's style and its citations'
// keys, in document order.
function docClusters_() {
  const found = collect_( fetchDoc_( docId_() ) , PropertiesService.getDocumentProperties().getProperties() );
  return { style: docStyle_() , clusters: found.inText.concat( found.inNotes ).map( function ( cite ) { return cite.keys; } ) };
}

// Writes PRMA's reply (POST /api/cite/document, format "runs") into the
// document. The page that asked PRMA sends the clusters it asked with: if
// the document changed in between, or the citations had to move into or
// out of footnotes first, nothing is written and the reply is {again: true}
// -- the page asks PRMA again. Otherwise {count, missing}.
function applyRender_( reply , asked ) {
  const id = docId_();
  const props = PropertiesService.getDocumentProperties().getProperties();
  const found = collect_( fetchDoc_( id ) , props );
  const cites = found.inText.concat( found.inNotes );
  const now = JSON.stringify( cites.map( function ( cite ) { return cite.keys; } ) );
  if ( now !== JSON.stringify( asked || [] ) || !reply || !Array.isArray( reply.clusters ) || reply.clusters.length !== cites.length ) return { again: true };
  if ( settleNotes_( id , found , Boolean( reply.note ) ) ) return { again: true };
  const work = [];
  cites.forEach( function ( cite , index ) {
    const rendered = reply.clusters[ index ] || { runs: [] , missing: cite.keys };
    const runs = cleanRuns_( rendered.runs );
    const missing = ( rendered.missing || [] ).map( String );
    if ( missing.length ) {
      const label = t_( "errors.missing_label" , { keys: missing.join( ", " ) } ) || "[" + missing.join( ", " ) + "]";
      runs.push( { text: ( runs.length ? " " : "" ) + label } );
    }
    work.push( { item: cite , runs: runs , name: cite.name } );
  } );
  found.bibs.forEach( function ( bib ) {
    work.push( { item: bib , runs: bibliographyRuns_( reply ) , name: BIB_NAME , bib: true } );
  } );
  // From the end of each segment backwards, so no rewrite moves another.
  work.sort( function ( a , b ) { return b.item.start - a.item.start; } );
  const requests = [];
  work.forEach( function ( job ) {
    const out = rewrite_( job.item , job.runs , job.name );
    out.requests.forEach( function ( request ) { requests.push( request ); } );
    if ( job.bib ) {
      requests.push( {
        updateParagraphStyle: {
          range: range_( job.item , job.item.start , job.item.start + out.length ) ,
          paragraphStyle: {
            indentStart: { magnitude: reply.hanging ? HANGING_PT : 0 , unit: "PT" } ,
            indentFirstLine: { magnitude: 0 , unit: "PT" } ,
          } ,
          fields: "indentStart,indentFirstLine" ,
        } ,
      } );
    }
  } );
  update_( id , requests );
  pruneOverflow_( props , cites );
  return { count: cites.length , missing: ( reply.missing || [] ).map( String ) };
}

// Runs from the page are data: only text and the five flags are kept, and
// a citation never holds a line break.
function cleanRuns_( runs , keepBreaks ) {
  const out = [];
  ( Array.isArray( runs ) ? runs : [] ).forEach( function ( run ) {
    if ( !run || typeof run.text !== "string" ) return;
    const text = keepBreaks ? run.text : run.text.replace( /[\r\n]+/g , " " );
    if ( !text ) return;
    out.push( { text: text , italic: Boolean( run.italic ) , bold: Boolean( run.bold ) , superscript: Boolean( run.superscript ) , subscript: Boolean( run.subscript ) , smallCaps: Boolean( run.smallCaps ) } );
  } );
  return out;
}

// -- the cursor ---------------------------------------------------------------------

// Puts a unique marker at the cursor (or the end of the selection), saves,
// and returns {id, marker, tabId, segmentId, index, paragraph}.
function markCursor_() {
  const document = DocumentApp.getActiveDocument();
  const id = document.getId();
  const marker = "PRMA-MARK-" + Utilities.getUuid();
  const cursor = document.getCursor();
  if ( cursor ) {
    if ( !cursor.insertText( marker ) ) throw new Error( t_( "errors.no_cursor" ) );
  } else {
    const selection = document.getSelection();
    const pieces = selection ? selection.getRangeElements() : [];
    if ( !pieces.length ) throw new Error( t_( "errors.no_cursor" ) );
    const last = pieces[ pieces.length - 1 ];
    const element = last.getElement();
    if ( last.isPartial() ) element.asText().insertText( last.getEndOffsetInclusive() + 1 , marker );
    else if ( element.editAsText ) element.editAsText().appendText( marker );
    else throw new Error( t_( "errors.no_cursor" ) );
  }
  document.saveAndClose();
  const doc = fetchDoc_( id );
  const found = findMarker_( doc , marker );
  if ( !found ) {
    // Somewhere the REST API cannot write (a header, say): take it back out.
    const again = DocumentApp.getActiveDocument();
    ( again.getTabs ? allDocTabs_( again ) : [ again ] ).forEach( function ( tab ) { tab.getBody().replaceText( marker , "" ); } );
    throw new Error( t_( "errors.no_cursor" ) );
  }
  found.id = id;
  found.marker = marker;
  return found;
}

function allDocTabs_( document ) {
  const out = [];
  function walk( list ) {
    list.forEach( function ( tab ) {
      out.push( tab.asDocumentTab() );
      walk( tab.getChildTabs() );
    } );
  }
  walk( document.getTabs() );
  return out;
}

// A stable address for a DocumentApp element: the kind of its root and its
// child indices down from there.
function pathOf_( element ) {
  const path = [];
  let node = element;
  while ( node.getParent() ) {
    const parent = node.getParent();
    path.unshift( parent.getChildIndex( node ) );
    node = parent;
  }
  path.unshift( String( node.getType() ) );
  return path.join( "/" );
}

// The citation the cursor is in, or right after: {id, name, keys}, or null.
function citationAtCursor_() {
  const document = DocumentApp.getActiveDocument();
  let element = null;
  let offset = 0;
  const cursor = document.getCursor();
  if ( cursor ) {
    element = cursor.getElement();
    offset = cursor.getOffset();
  } else {
    const selection = document.getSelection();
    const first = selection ? selection.getRangeElements()[ 0 ] : null;
    if ( first ) {
      element = first.getElement();
      offset = first.isPartial() ? first.getStartOffset() + 1 : 1;
    }
  }
  if ( !element || element.getType() !== DocumentApp.ElementType.TEXT ) return null;
  const path = pathOf_( element );
  const text = element.asText().getText();
  const tab = document.getActiveTab ? document.getActiveTab().asDocumentTab() : document;
  const props = PropertiesService.getDocumentProperties().getProperties();
  let hit = null;
  tab.getNamedRanges().forEach( function ( named ) {
    if ( hit || !named.getName().startsWith( CITE_PREFIX ) ) return;
    named.getRange().getRangeElements().forEach( function ( piece ) {
      if ( hit ) return;
      const other = piece.getElement();
      if ( other.getType() !== DocumentApp.ElementType.TEXT || other.asText().getText() !== text || pathOf_( other ) !== path ) return;
      const start = piece.isPartial() ? piece.getStartOffset() : 0;
      const end = piece.isPartial() ? piece.getEndOffsetInclusive() : text.length - 1;
      // Inside it, or just after it: a one-character citation (a
      // superscript number) has no inside.
      if ( start < offset && offset <= end + 1 ) hit = { id: named.getId() , name: named.getName() , keys: keysOf_( named.getName() , props ) };
    } );
  } );
  return hit;
}

// -- placing citations and the bibliography ------------------------------------------

// Changes the citation with this range id (or name), or inserts a new one
// at the cursor. A note style moves it into a footnote on the refresh.
function placeCitation_( keys , editId , editName ) {
  if ( editId || editName ) {
    const id = docId_();
    const doc = fetchDoc_( id );
    let target = null;
    let sameName = [];
    tabs_( doc ).forEach( function ( tab ) {
      const named = tab.doc.namedRanges || {};
      Object.keys( named ).forEach( function ( name ) {
        ( named[ name ].namedRanges || [] ).forEach( function ( namedRange ) {
          if ( namedRange.namedRangeId === editId ) target = namedRange;
          if ( name === editName ) sameName.push( namedRange );
        } );
      } );
    } );
    if ( !target && sameName.length === 1 ) target = sameName[ 0 ];
    if ( target ) {
      const span = span_( target.ranges );
      const where = { tabId: target.ranges[ 0 ].tabId , segmentId: span.segmentId };
      update_( id , [
        { deleteNamedRange: { namedRangeId: target.namedRangeId } } ,
        { createNamedRange: { name: citeName_( keys , editName ) , range: range_( where , span.start , span.end ) } } ,
      ] );
      return;
    }
  }
  const at = markCursor_();
  update_( at.id , [
    { deleteContentRange: { range: range_( at , at.index , at.index + at.marker.length ) } } ,
    { insertText: { location: location_( at , at.index ) , text: PLACEHOLDER } } ,
    { createNamedRange: { name: citeName_( keys ) , range: range_( at , at.index , at.index + PLACEHOLDER.length ) } } ,
  ] );
}

// Puts the bibliography at the cursor, in a paragraph of its own, unless
// the document has one already. Returns whether it added one.
function placeBibliography_() {
  const id = docId_();
  const existing = tabs_( fetchDoc_( id ) ).some( function ( tab ) { return Boolean( ( tab.doc.namedRanges || {} )[ BIB_NAME ] ); } );
  if ( existing ) return false;
  const at = markCursor_();
  const where = { tabId: at.tabId , segmentId: at.segmentId };
  const cleanup = { deleteContentRange: { range: range_( where , at.index , at.index + at.marker.length ) } };
  if ( at.segmentId ) {
    update_( id , [ cleanup ] );
    throw new Error( t_( "errors.bib_in_note" ) );
  }
  const paragraph = at.paragraph;
  const text = ( paragraph.paragraph.elements || [] ).map( function ( element ) { return element.textRun ? element.textRun.content : ""; } ).join( "" );
  const empty = text.replace( at.marker , "" ).trim() === "";
  const placeholder = t_( "bibliography_placeholder" ) || "[Bibliography]";
  const requests = [ cleanup ];
  let start;
  if ( empty ) {
    start = paragraph.startIndex || 0;
    requests.push( { insertText: { location: location_( where , start ) , text: placeholder } } );
  } else {
    // A new paragraph after this one: its newline, then the text.
    const end = paragraph.endIndex - 1 - at.marker.length;
    requests.push( { insertText: { location: location_( where , end ) , text: "\n" + placeholder } } );
    start = end + 1;
  }
  requests.push( { updateParagraphStyle: { range: range_( where , start , start + placeholder.length ) , paragraphStyle: { namedStyleType: "NORMAL_TEXT" } , fields: "namedStyleType" } } );
  requests.push( { createNamedRange: { name: BIB_NAME , range: range_( where , start , start + placeholder.length ) } } );
  update_( id , requests );
  return true;
}

// -- citations written as text ---------------------------------------------------------
//
// Named ranges never survive a paste, so a PRMA citation copied from another
// document arrives as plain text, and a citation typed or pasted from a PDF
// never was one. Refresh sends PRMA the document's text (POST /api/cite/adopt,
// from the page) and makes the citations it recognises managed ones: a named
// range over the text, which the render that follows rewrites. This file reads
// the text for it and makes the ranges; creating a named range changes no
// text, so every offset in one scan stays good while spans are wrapped.

const ADOPT_IGNORE_PROP = "prma.adopt.ignore";
const ADOPT_IGNORE_MAX = 2000;
// Apps Script keeps a property value to 9 KB.
const PROPERTY_MAX = 8500;
const SURROGATES = /[\uD800-\uDBFF][\uDC00-\uDFFF]/;

// Citation texts the person chose to leave as text, kept in the document.
function adoptIgnored_() {
  try {
    const list = JSON.parse( PropertiesService.getDocumentProperties().getProperty( ADOPT_IGNORE_PROP ) || "[]" );
    return Array.isArray( list ) ? list.filter( function ( text ) { return typeof text === "string"; } ).slice( -ADOPT_IGNORE_MAX ) : [];
  } catch ( error ) {
    return [];
  }
}

function addAdoptIgnore_( text ) {
  const value = String( text || "" ).slice( 0 , 600 );
  if ( !value ) return adoptIgnored_();
  const list = adoptIgnored_().filter( function ( other ) { return other !== value; } );
  list.push( value );
  // The oldest go first when the list would not fit in one property.
  while ( list.length > ADOPT_IGNORE_MAX || ( list.length > 1 && JSON.stringify( list ).length > PROPERTY_MAX ) ) list.shift();
  PropertiesService.getDocumentProperties().setProperty( ADOPT_IGNORE_PROP , JSON.stringify( list ) );
  return list;
}

// Where the document's managed citations and bibliography are, per segment:
// {"<tabId>/<segmentId>": [[start, end], ...]}. Every range counts, including
// citations in a footnote nothing refers to, so none is read as pasted text.
function managedRanges_( doc ) {
  const out = {};
  tabs_( doc ).forEach( function ( tab ) {
    const named = tab.doc.namedRanges || {};
    Object.keys( named ).forEach( function ( name ) {
      if ( name !== BIB_NAME && !name.startsWith( CITE_PREFIX ) ) return;
      ( named[ name ].namedRanges || [] ).forEach( function ( namedRange ) {
        ( namedRange.ranges || [] ).forEach( function ( one ) {
          const key = tab.id + "/" + ( one.segmentId || "" );
          ( out[ key ] = out[ key ] || [] ).push( [ one.startIndex || 0 , one.endIndex || 0 ] );
        } );
      } );
    } );
  } );
  return out;
}

// A paragraph as PRMA reads it: {text, sup, units}. Its offsets are the REST
// API's indices from the paragraph's start, with the paragraph's own newline
// left off and everything that is not text (a footnote reference, a picture)
// one space. PRMA counts code points and the API counts UTF-16 units, so each
// surrogate pair is made one character (U+FFFD) and `units` maps the text's
// offsets back to units (null when there is no such pair). `blanks` are the
// managed ranges of the paragraph's segment: spaces of the same length.
function flatten_( block , blanks ) {
  const origin = block.startIndex || 0;
  let raw = "";
  const sup = [];
  ( block.paragraph.elements || [] ).forEach( function ( element ) {
    const length = ( element.endIndex || 0 ) - ( element.startIndex || 0 );
    const content = element.textRun ? String( element.textRun.content || "" ) : "";
    // A run's length is its text's; anything else is padded or cut to what
    // the index says, so the offsets cannot drift.
    const piece = content.length === length ? content : ( content + " ".repeat( length ) ).slice( 0 , length );
    if ( element.textRun && element.textRun.textStyle && element.textRun.textStyle.baselineOffset === "SUPERSCRIPT" ) {
      const at = raw.length;
      if ( sup.length && sup[ sup.length - 1 ][ 1 ] === at ) sup[ sup.length - 1 ][ 1 ] = at + piece.length;
      else sup.push( [ at , at + piece.length ] );
    }
    raw += element.textRun ? piece : " ".repeat( length );
  } );
  ( blanks || [] ).forEach( function ( range ) {
    const from = Math.max( 0 , range[ 0 ] - origin );
    const to = Math.min( raw.length , range[ 1 ] - origin );
    if ( to > from ) raw = raw.slice( 0 , from ) + " ".repeat( to - from ) + raw.slice( to );
  } );
  if ( raw.endsWith( "\n" ) ) raw = raw.slice( 0 , -1 );
  return characters_( raw , sup );
}

// {text, sup, units} for a stretch of raw text and its superscript ranges:
// the surrogate pairs of flatten_, above.
function characters_( raw , sup ) {
  if ( !SURROGATES.test( raw ) ) return { text: raw , sup: sup , units: null };
  // units[n] is where character n starts, in units, with one more for the
  // end; forward[u] is the character that unit u belongs to.
  const units = [];
  const forward = [];
  let text = "";
  for ( let at = 0 ; at < raw.length ; at++ ) {
    forward[ at ] = units.length;
    units.push( at );
    if ( SURROGATES.test( raw.slice( at , at + 2 ) ) ) {
      text += "\uFFFD";
      at += 1;
      forward[ at ] = units.length;
    } else {
      text += raw[ at ];
    }
  }
  forward[ raw.length ] = units.length;
  units.push( raw.length );
  return {
    text: text ,
    sup: sup.map( function ( range ) { return [ forward[ range[ 0 ] ] , forward[ Math.min( range[ 1 ] , raw.length ) ] ]; } ) ,
    units: units ,
  };
}

// Calls fn(segment, block, id) for every paragraph of the document's
// segments. The id finds the paragraph again: tab, segment, first index.
function eachAdoptParagraph_( doc , fn ) {
  segments_( doc ).forEach( function ( segment ) {
    eachParagraph_( segment.content , function ( block ) {
      fn( segment , block , segment.tabId + "/" + segment.segmentId + "/" + ( block.startIndex || 0 ) );
    } );
  } );
}

// What the page sends PRMA: {style, paragraphs: [{id, text, sup}], clusters,
// ignore}. The clusters are the managed citations in the order a refresh
// renders them.
function adoptScan_() {
  const doc = fetchDoc_( docId_() );
  const found = collect_( doc , PropertiesService.getDocumentProperties().getProperties() );
  const blanks = managedRanges_( doc );
  const paragraphs = [];
  eachAdoptParagraph_( doc , function ( segment , block , id ) {
    const flat = flatten_( block , blanks[ segment.tabId + "/" + segment.segmentId ] );
    paragraphs.push( { id: id , text: flat.text , sup: flat.sup } );
  } );
  return {
    style: docStyle_() ,
    clusters: found.inText.concat( found.inNotes ).map( function ( cite ) { return cite.keys; } ) ,
    paragraphs: paragraphs ,
    ignore: adoptIgnored_() ,
  };
}

// Makes each span {paragraph, start, end, text, keys} a managed citation of
// its keys, after checking that the text there is still what PRMA read. A span
// that moved, changed or now overlaps a managed citation is skipped, not
// guessed at. Returns {wrapped, skipped: [{text, reason}]}.
function adoptWrap_( spans ) {
  const id = docId_();
  const doc = fetchDoc_( id );
  const blanks = managedRanges_( doc );
  const here = {};
  eachAdoptParagraph_( doc , function ( segment , block , paragraphId ) {
    here[ paragraphId ] = { segment: segment , block: block , flat: flatten_( block , blanks[ segment.tabId + "/" + segment.segmentId ] ) , taken: [] };
  } );
  const requests = [];
  const skipped = [];
  ( Array.isArray( spans ) ? spans : [] ).forEach( function ( span ) {
    const text = String( span && span.text || "" );
    const skip = function ( reason ) { skipped.push( { text: text , reason: reason } ); };
    const keys = cleanKeys_( span && span.keys );
    if ( !keys.length ) return skip( "unsupported" );
    const one = here[ String( span.paragraph ) ];
    const start = span.start;
    const end = span.end;
    if ( !one || !Number.isInteger( start ) || !Number.isInteger( end ) || start < 0 || end <= start || end > one.flat.text.length || one.flat.text.slice( start , end ) !== text ) return skip( "changed" );
    if ( one.taken.some( function ( other ) { return start < other[ 1 ] && other[ 0 ] < end; } ) ) return skip( "changed" );
    one.taken.push( [ start , end ] );
    const units = one.flat.units;
    const origin = one.block.startIndex || 0;
    requests.push( { createNamedRange: { name: citeName_( keys ) , range: range_( one.segment , origin + ( units ? units[ start ] : start ) , origin + ( units ? units[ end ] : end ) ) } } );
  } );
  update_( id , requests );
  return { wrapped: requests.length , skipped: skipped };
}
