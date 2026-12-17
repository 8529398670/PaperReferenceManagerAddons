// PRMA References for Google Sheets: reading and writing the spreadsheet.
// Doc.js and Slides.js are the same for Google Docs and Google Slides;
// Host.js picks between them.
//
// The spreadsheet model, the same as the Excel add-in's
// (static/word/excel.js):
// - The citation style is the document property prma.style, as in Docs.
// - A citation lives in one cell. A new one goes at the end of the current
//   cell's text. One citation per cell; it can cite several papers.
// - Each citation is a named range, PRMA_CITE_<random>, on its cell. Sheets
//   moves the name with the cell when rows or columns are inserted or
//   deleted, and breaks it when the cell is deleted. What each name cites is
//   the document property prma.cell.<name>: JSON {k: [keys], t: "text PRMA
//   last wrote", f: its formatting}. A refresh finds t in the cell's text; a
//   citation whose text is gone (deleted, retyped, sorted elsewhere, or the
//   cell now holds a formula) is dropped, with its name, and its text is
//   picked up again as a pasted citation.
// - Citations are rendered in reading order: sheet by sheet in tab order,
//   and on a sheet row by row, then column by column.
// - Sheets can make part of a cell italic or bold, but not superscript or
//   small caps, so those are written as plain text. A note style (Chicago
//   full note) puts the full note in the cell: there are no footnotes.
// - The bibliography is a References sheet: a title in A1, then one entry
//   per row below it. It is found by the named range PRMA_BIB (its A1), so
//   the sheet can be renamed or moved.
//
// Only SpreadsheetApp is used, so spreadsheets.currentonly (this spreadsheet
// only) is enough. Charts, notes and comments are not read.
"use strict";

const SHEET_CITE_PREFIX = "PRMA_CITE_";
const SHEET_BIB_NAME = "PRMA_BIB";
const CELL_PROP = "prma.cell.";
const SHEET_BIB_WIDTH = 640;
const SHEET_MAX_CELLS = 20000;
const SHEET_MAX_CHARS = 1900000;

// -- reading the spreadsheet -----------------------------------------------------------

// One sheet's cells, read in four calls: {sheet, id, index, top, left,
// values, formulas, display, rich}.
function sheetGrid_( sheet ) {
  const range = sheet.getDataRange();
  return {
    sheet: sheet ,
    id: sheet.getSheetId() ,
    index: sheet.getIndex() ,
    top: range.getRow() ,
    left: range.getColumn() ,
    values: range.getValues() ,
    formulas: range.getFormulas() ,
    display: range.getDisplayValues() ,
    rich: range.getRichTextValues() ,
  };
}

// The cell at a 1-based row and column of a grid: {text, rich, formula,
// isText}, text null when the cell is outside what was read.
function gridCell_( grid , row , column ) {
  const i = row - grid.top;
  const j = column - grid.left;
  if ( i < 0 || j < 0 || i >= grid.values.length || j >= ( grid.values[ i ] || [] ).length ) return { text: "" , rich: null , formula: false , isText: false };
  const value = grid.values[ i ][ j ];
  const formula = String( grid.formulas[ i ][ j ] || "" );
  const rich = grid.rich[ i ][ j ] || null;
  const isText = typeof value === "string";
  const text = isText ? value : String( grid.display[ i ][ j ] == null ? "" : grid.display[ i ][ j ] );
  return { text: text , rich: isText ? rich : null , formula: formula.startsWith( "=" ) , isText: isText };
}

function parseCell_( value ) {
  const entry = parseJson_( value );
  if ( !Array.isArray( entry.k ) || typeof entry.t !== "string" || !entry.t ) return null;
  const keys = cleanKeys_( entry.k );
  return keys.length ? { k: keys , t: entry.t , f: typeof entry.f === "string" ? entry.f : "" } : null;
}

function sheetById_( id ) {
  const found = SpreadsheetApp.getActiveSpreadsheet().getSheets().filter( function ( sheet ) { return sheet.getSheetId() === Number( id ); } );
  return found[ 0 ] || null;
}

// A named range's top-left cell: {sheet, row, column}, or null when it is
// broken (its cell was deleted).
function namedCell_( named ) {
  try {
    const range = named.getRange();
    if ( !range ) return null;
    return { sheet: range.getSheet() , row: range.getRow() , column: range.getColumn() };
  } catch ( error ) {
    return null;
  }
}

// {cites: [{name, named, grid, row, column, cell, entry, start}] in reading
// order, dropped: [{name, named}], grids: {sheet id: grid}, bib: {sheet,
// row, column} or null, bibNamed, props}. With `every`, every sheet is read
// (for citations as text), not only those with citations.
function readBook_( every ) {
  const book = SpreadsheetApp.getActiveSpreadsheet();
  const props = PropertiesService.getDocumentProperties().getProperties();
  const grids = {};
  const gridOf = function ( sheet ) {
    const id = sheet.getSheetId();
    if ( !grids[ id ] ) grids[ id ] = sheetGrid_( sheet );
    return grids[ id ];
  };
  if ( every ) book.getSheets().forEach( gridOf );
  const live = [];
  const dropped = [];
  let bib = null;
  let bibNamed = null;
  book.getNamedRanges().forEach( function ( named ) {
    const name = named.getName();
    if ( name === SHEET_BIB_NAME ) {
      bib = namedCell_( named );
      bibNamed = named;
      return;
    }
    if ( !name.startsWith( SHEET_CITE_PREFIX ) ) return;
    const entry = parseCell_( props[ CELL_PROP + name ] );
    const at = entry ? namedCell_( named ) : null;
    if ( !at ) return dropped.push( { name: name , named: named } );
    return live.push( { name: name , named: named , at: at , entry: entry } );
  } );
  const seen = {};
  const cites = [];
  live.map( function ( cite ) {
    cite.grid = gridOf( cite.at.sheet );
    cite.row = cite.at.row;
    cite.column = cite.at.column;
    return cite;
  } ).sort( function ( a , b ) {
    return ( a.grid.index - b.grid.index ) || ( a.row - b.row ) || ( a.column - b.column ) || ( a.name < b.name ? -1 : 1 );
  } ).forEach( function ( cite ) {
    const cell = gridCell_( cite.grid , cite.row , cite.column );
    const where = cite.grid.id + "/" + cite.row + "/" + cite.column;
    const start = cell.formula ? -1 : cell.text.indexOf( cite.entry.t );
    // One citation per cell: a second name on the same cell is dropped.
    if ( start < 0 || seen[ where ] ) return dropped.push( cite );
    seen[ where ] = true;
    cite.cell = cell;
    cite.start = start;
    return cites.push( cite );
  } );
  return { book: book , props: props , cites: cites , dropped: dropped , grids: grids , bib: bib , bibNamed: bibNamed };
}

// Removes the dropped names and the properties nothing names any more.
function pruneCells_( read ) {
  const store = PropertiesService.getDocumentProperties();
  const named = {};
  read.cites.forEach( function ( cite ) { named[ cite.name ] = true; } );
  read.dropped.forEach( function ( cite ) {
    try {
      cite.named.remove();
    } catch ( error ) {
      // Already gone.
    }
  } );
  Object.keys( read.props ).forEach( function ( prop ) {
    if ( prop.startsWith( CELL_PROP ) && !named[ prop.slice( CELL_PROP.length ) ] ) store.deleteProperty( prop );
  } );
}

function saveCell_( name , entry ) {
  const value = JSON.stringify( { k: entry.k , t: entry.t , f: entry.f || "" } );
  if ( value.length > PROPERTY_MAX ) throw new Error( t_( "errors.cell_full" ) );
  PropertiesService.getDocumentProperties().setProperty( CELL_PROP + name , value );
}

function newCellName_() {
  return SHEET_CITE_PREFIX + Utilities.getUuid().replace( /-/g , "" ).slice( 0 , 16 ).toUpperCase();
}

// -- writing a cell ------------------------------------------------------------------------

// Only italic and bold exist inside a Sheets cell.
function sheetRuns_( runs ) {
  return runs.map( function ( run ) { return { text: run.text , italic: Boolean( run.italic ) , bold: Boolean( run.bold ) }; } );
}

// What the formatting of these runs is, to know when a refresh changes it.
function runsSignature_( runs ) {
  return runs.map( function ( run ) { return run.text.length + ( run.italic ? "i" : "" ) + ( run.bold ? "b" : "" ); } ).join( "," );
}

// The text style at a place in a cell's old text, as a builder; a new one
// when the cell had no text.
function styleAt_( rich , at ) {
  const runs = rich ? rich.getRuns() : [];
  let found = null;
  runs.forEach( function ( run ) {
    if ( run.getStartIndex() <= at && ( !found || run.getStartIndex() > found.getStartIndex() ) && run.getEndIndex() > run.getStartIndex() ) found = run;
  } );
  if ( !found && runs.length ) found = runs[ runs.length - 1 ];
  return found ? found.getTextStyle().copy() : SpreadsheetApp.newTextStyle();
}

// The cell's rich text with `length` characters at `start` replaced by the
// runs; the rest of its text keeps its own formatting. Rich text is always
// text, so "=…" or "1/2" stays as typed.
function replacedRich_( rich , text , start , length , runs ) {
  const inserted = plain_( runs );
  const whole = text.slice( 0 , start ) + inserted + text.slice( start + length );
  const shift = inserted.length - length;
  const builder = SpreadsheetApp.newRichTextValue().setText( whole );
  ( rich ? rich.getRuns() : [] ).forEach( function ( run ) {
    const from = run.getStartIndex();
    const to = run.getEndIndex();
    const style = run.getTextStyle();
    if ( Math.min( to , start ) > from ) builder.setTextStyle( from , Math.min( to , start ) , style );
    const after = Math.max( from , start + length );
    if ( to > after ) builder.setTextStyle( after + shift , to + shift , style );
  } );
  let at = start;
  runs.forEach( function ( run ) {
    if ( !run.text.length ) return;
    const style = styleAt_( rich , start ).setItalic( Boolean( run.italic ) ).setBold( Boolean( run.bold ) ).build();
    builder.setTextStyle( at , at + run.text.length , style );
    at += run.text.length;
  } );
  return builder.build();
}

function plainRich_( runs ) {
  return replacedRich_( null , "" , 0 , 0 , runs );
}

// -- the bibliography sheet ------------------------------------------------------------------

function writeSheetBibliography_( read , reply ) {
  if ( !read.bib ) return;
  const sheet = read.bib.sheet;
  const column = read.bib.column;
  const first = read.bib.row + 1;
  const entries = Array.isArray( reply.bibliography ) ? reply.bibliography : [];
  const lines = entries.map( function ( entry ) { return sheetRuns_( cleanRuns_( entry.runs ) ); } ).filter( function ( runs ) { return runs.length; } );
  if ( !lines.length ) lines.push( [ { text: t_( "bibliography_placeholder" ) || "[Bibliography]" } ] );
  // Clear what an earlier, longer bibliography left below.
  const rows = Math.max( sheet.getLastRow() - first + 1 , lines.length );
  if ( rows > 0 ) sheet.getRange( first , column , rows , 1 ).clearContent();
  const body = sheet.getRange( first , column , lines.length , 1 );
  body.setRichTextValues( lines.map( function ( runs ) { return [ plainRich_( runs ) ]; } ) );
  body.setWrap( true ).setVerticalAlignment( "top" );
}

// Adds the References sheet at the end, unless there is one already; then
// shows it. Returns whether it added one.
function sheetsPlaceBibliography_() {
  const read = readBook_( false );
  if ( read.bib ) {
    read.bib.sheet.activate();
    read.bib.sheet.getRange( read.bib.row , read.bib.column ).activate();
    return false;
  }
  if ( read.bibNamed ) read.bibNamed.remove();
  const book = read.book;
  const title = t_( "references_title" ) || "References";
  const taken = {};
  book.getSheets().forEach( function ( sheet ) { taken[ sheet.getName().toLowerCase() ] = true; } );
  let name = title;
  for ( let n = 2 ; taken[ name.toLowerCase() ] ; n++ ) name = title + " " + n;
  const sheet = book.insertSheet( name , book.getSheets().length );
  const head = sheet.getRange( 1 , 1 );
  head.setRichTextValue( plainRich_( [ { text: title } ] ) );
  head.setFontWeight( "bold" ).setFontSize( 14 );
  sheet.setColumnWidth( 1 , SHEET_BIB_WIDTH );
  book.setNamedRange( SHEET_BIB_NAME , head );
  sheet.getRange( 2 , 1 ).setRichTextValue( plainRich_( [ { text: t_( "bibliography_placeholder" ) || "[Bibliography]" } ] ) );
  sheet.activate();
  head.activate();
  return true;
}

// -- the refresh -------------------------------------------------------------------------------

function sheetsClusters_() {
  const read = readBook_( false );
  return { stale: false , style: docStyle_() , clusters: read.cites.map( function ( cite ) { return cite.entry.k; } ) };
}

// As applyRender_ in Doc.js: {again: true} when the spreadsheet changed since
// the page read it, otherwise {count, missing}.
function sheetsApplyRender_( reply , asked ) {
  const read = readBook_( false );
  const now = JSON.stringify( read.cites.map( function ( cite ) { return cite.entry.k; } ) );
  if ( now !== JSON.stringify( asked || [] ) || !reply || !Array.isArray( reply.clusters ) || reply.clusters.length !== read.cites.length ) return { again: true };
  read.cites.forEach( function ( cite , index ) {
    const runs = sheetRuns_( joinBareNumber_( slideCiteRuns_( reply.clusters[ index ] || { runs: [] , missing: cite.entry.k } , cite.entry.k ) ) );
    const text = plain_( runs );
    const format = runsSignature_( runs );
    if ( text !== cite.entry.t || format !== cite.entry.f ) {
      const range = cite.grid.sheet.getRange( cite.row , cite.column );
      range.setRichTextValue( replacedRich_( cite.cell.rich , cite.cell.text , cite.start , cite.entry.t.length , runs ) );
      saveCell_( cite.name , { k: cite.entry.k , t: text , f: format } );
    }
  } );
  pruneCells_( read );
  writeSheetBibliography_( read , reply );
  return { count: read.cites.length , missing: ( reply.missing || [] ).map( String ) };
}

// -- the current cell ------------------------------------------------------------------------------

// The current cell: {sheet, row, column, cell, cite} (cite: the citation in
// it, if any), or null when there is none.
function sheetCursor_() {
  const current = SpreadsheetApp.getActiveSpreadsheet().getCurrentCell();
  if ( !current ) return null;
  const read = readBook_( false );
  const sheet = current.getSheet();
  const row = current.getRow();
  const column = current.getColumn();
  const grid = read.grids[ sheet.getSheetId() ] || sheetGrid_( sheet );
  const cite = read.cites.filter( function ( one ) { return one.grid.id === grid.id && one.row === row && one.column === column; } )[ 0 ] || null;
  return { read: read , sheet: sheet , row: row , column: column , cell: gridCell_( grid , row , column ) , cite: cite };
}

// Where the picker's citation goes, read when the command starts: {id,
// name, keys} for the citation in the current cell, or {place} for a new one.
// The picker sends it back to sheetsPlaceCitation_.
function sheetsCitationAtCursor_() {
  const at = sheetCursor_();
  if ( !at ) throw new Error( t_( "errors.no_cursor" ) );
  if ( at.cite ) return { id: at.cite.name , name: at.cite.name , keys: at.cite.entry.k };
  if ( at.cell.formula ) throw new Error( t_( "errors.formula_cell" ) );
  return { id: "" , name: "" , keys: [] , place: { sheet: at.sheet.getSheetId() , row: at.row , column: at.column , text: at.cell.text } };
}

// Changes the citation sheetsCitationAtCursor_ named, or adds a new one, as
// a placeholder, at the end of the cell's text.
function sheetsPlaceCitation_( keys , editId , editName , place ) {
  const props = PropertiesService.getDocumentProperties();
  if ( editId ) {
    const entry = parseCell_( props.getProperty( CELL_PROP + editId ) );
    if ( !entry ) throw new Error( t_( "errors.adopt_changed" ) );
    entry.k = keys;
    saveCell_( editId , entry );
    return;
  }
  if ( !place || !Number.isInteger( place.row ) || !Number.isInteger( place.column ) ) throw new Error( t_( "errors.no_cursor" ) );
  const sheet = sheetById_( place.sheet );
  if ( !sheet ) throw new Error( t_( "errors.adopt_changed" ) );
  const read = readBook_( false );
  const grid = read.grids[ sheet.getSheetId() ] || sheetGrid_( sheet );
  const cell = gridCell_( grid , place.row , place.column );
  if ( cell.formula ) throw new Error( t_( "errors.formula_cell" ) );
  if ( cell.text !== place.text ) throw new Error( t_( "errors.adopt_changed" ) );
  const here = read.cites.filter( function ( one ) { return one.grid.id === grid.id && one.row === place.row && one.column === place.column; } )[ 0 ];
  if ( here ) {
    saveCell_( here.name , { k: keys , t: here.entry.t , f: here.entry.f } );
    return;
  }
  const runs = cell.text ? [ { text: " " } , { text: PLACEHOLDER } ] : [ { text: PLACEHOLDER } ];
  const range = sheet.getRange( place.row , place.column );
  range.setRichTextValue( replacedRich_( cell.rich , cell.text , cell.text.length , 0 , runs ) );
  const name = newCellName_();
  read.book.setNamedRange( name , range );
  saveCell_( name , { k: keys , t: PLACEHOLDER , f: "" } );
  pruneCells_( read );
}

// -- citations written as text ------------------------------------------------------------------

// Every non-empty text cell, sheet by sheet in tab order, row by row, then
// column by column: [{id, grid, row, column, cell, cite, flat}], flat being
// the cell's text with its managed citation blanked (see characters_ in
// Doc.js). Formula cells, numbers and the References sheet's bibliography
// column are left out.
function sheetTextCells_( read ) {
  const managed = {};
  read.cites.forEach( function ( cite ) { managed[ cite.grid.id + "/" + cite.row + "/" + cite.column ] = cite; } );
  const bibId = read.bib ? read.bib.sheet.getSheetId() : null;
  const grids = Object.keys( read.grids ).map( function ( id ) { return read.grids[ id ]; } ).sort( function ( a , b ) { return a.index - b.index; } );
  const out = [];
  let chars = 0;
  grids.forEach( function ( grid ) {
    grid.values.forEach( function ( line , i ) {
      line.forEach( function ( value , j ) {
        if ( typeof value !== "string" || !value.trim() ) return;
        const row = grid.top + i;
        const column = grid.left + j;
        if ( String( grid.formulas[ i ][ j ] || "" ).startsWith( "=" ) ) return;
        if ( grid.id === bibId && column === read.bib.column && row >= read.bib.row ) return;
        if ( out.length >= SHEET_MAX_CELLS || chars + value.length > SHEET_MAX_CHARS ) return;
        const id = grid.id + "/" + row + "/" + column;
        const cite = managed[ id ] || null;
        let text = value;
        if ( cite ) text = value.slice( 0 , cite.start ) + " ".repeat( cite.entry.t.length ) + value.slice( cite.start + cite.entry.t.length );
        chars += value.length;
        out.push( { id: id , grid: grid , row: row , column: column , cell: gridCell_( grid , row , column ) , cite: cite , flat: characters_( text , [] ) } );
      } );
    } );
  } );
  return out;
}

function sheetsAdoptScan_() {
  const read = readBook_( true );
  return {
    style: docStyle_() ,
    clusters: read.cites.map( function ( cite ) { return cite.entry.k; } ) ,
    paragraphs: sheetTextCells_( read ).map( function ( item ) { return { id: item.id , text: item.flat.text , sup: [] }; } ) ,
    ignore: adoptIgnored_() ,
  };
}

// As adoptWrap_ in Doc.js: {wrapped, skipped: [{text, reason, index}]}. A
// cell holds one citation, at the end of its text: a span anywhere else, or
// in a cell that has one already, is skipped with reason "cell". With `dry`,
// nothing is written: the Pasted citations dialog asks why a span PRMA is
// sure of is still text.
function sheetsAdoptWrap_( spans , dry ) {
  const read = readBook_( true );
  const cells = {};
  sheetTextCells_( read ).forEach( function ( item ) { cells[ item.id ] = item; } );
  const skipped = [];
  let wrapped = 0;
  ( Array.isArray( spans ) ? spans : [] ).forEach( function ( span , index ) {
    const text = String( span && span.text || "" );
    const skip = function ( reason ) { skipped.push( { text: text , reason: reason , index: index } ); };
    const keys = cleanKeys_( span && span.keys );
    if ( !keys.length && !dry ) return skip( "unsupported" );
    const item = cells[ String( span.paragraph ) ];
    const start = span.start;
    const end = span.end;
    if ( !item || !Number.isInteger( start ) || !Number.isInteger( end ) || start < 0 || end <= start || end > item.flat.text.length || item.flat.text.slice( start , end ) !== text ) return skip( "changed" );
    const units = item.flat.units;
    const from = units ? units[ start ] : start;
    const to = units ? units[ end ] : end;
    const real = item.cell.text;
    const raw = real.slice( from , to );
    // A refresh finds a citation by its first match in the cell, so an
    // earlier copy of the same text would be taken for it.
    if ( item.cite || item.taken || real.slice( to ).trim() || real.indexOf( raw ) !== from ) return skip( "cell" );
    if ( !dry ) {
      const name = newCellName_();
      read.book.setNamedRange( name , item.grid.sheet.getRange( item.row , item.column ) );
      saveCell_( name , { k: keys , t: raw , f: "" } );
    }
    item.taken = true;
    wrapped += 1;
    return null;
  } );
  return { wrapped: wrapped , skipped: skipped };
}
