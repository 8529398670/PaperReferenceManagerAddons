// PRMA References for Excel: the workbook half of the add-in.
// Loaded after common.js; Prma.adapt() puts these methods in place of the
// Word ones when the host is Excel. The ribbon, picker, pane and API calls
// are the same as in Word and PowerPoint.
//
// The workbook model:
// - The citation style is the same document setting as in Word, prma.style,
//   saved inside the .xlsx.
// - A citation lives in one cell. Excel lets no add-in act while a cell is
//   being typed in, so there is no cursor inside a cell: a new citation goes
//   at the end of the active cell's text. One citation per cell; it can cite
//   several papers.
// - Each citation is a workbook name, PRMA_CITE_<random>, that refers to its
//   cell. Excel moves the name with the cell when rows or columns are
//   inserted or deleted, or the cell is cut and pasted, and breaks it (#REF!)
//   when the cell is deleted. What each name cites is the document setting
//   prma.cites: {name: {k: [keys], t: "text PRMA last wrote"}}. Refresh finds
//   t in the cell's text; a citation whose text is gone (deleted, retyped, or
//   the cell now holds a formula) is dropped, with its name.
// - Citations are rendered in reading order: sheet by sheet in tab order, and
//   on a sheet row by row, then column by column.
// - Excel's add-in API cannot format part of a cell, so citations and the
//   bibliography are plain text. A note style (Chicago full note) puts the
//   full note in the cell: there are no footnotes.
// - The bibliography is a References sheet: a title in A1, then one entry per
//   row below it. It is found by the workbook name PRMA_BIB (its A1), so the
//   sheet can be renamed or moved.
//
// Needs ExcelApi 1.7 (the active cell).
"use strict";

const PrmaCells = {
  host: "excel",
  CITES_SETTING: "prma.cites",
  CITE_PREFIX: "PRMA_CITE_",
  BIB_NAME: "PRMA_BIB",
  PLACEHOLDER: "[…]",
  BIB_WIDTH: 640,

  supported() {
    return Office.context.requirements.isSetSupported( "ExcelApi" , "1.7" );
  },

  oldHostText() {
    return Prma.t( "word.errors.old_excel" );
  },

  hasFootnotes() {
    return false;
  },

  // -- the citations setting ---------------------------------------------------

  readCites() {
    const value = Office.context.document.settings.get( this.CITES_SETTING );
    const out = {};
    if ( !value || typeof value !== "object" ) return out;
    Object.keys( value ).forEach( function ( name ) {
      const entry = value[ name ];
      if ( !name.startsWith( PrmaCells.CITE_PREFIX ) || !entry || !Array.isArray( entry.k ) || typeof entry.t !== "string" || !entry.t ) return;
      const keys = entry.k.map( String ).filter( function ( key ) { return Prma.KEY_PATTERN.test( key ); } );
      if ( keys.length ) out[ name ] = { k: keys , t: entry.t };
    } );
    return out;
  },

  saveCites( cites ) {
    Office.context.document.settings.set( this.CITES_SETTING , cites );
    return new Promise( function ( resolve , reject ) {
      Office.context.document.settings.saveAsync( function ( result ) {
        if ( result.status === Office.AsyncResultStatus.Succeeded ) resolve();
        else reject( new PrmaError( String( result.error && result.error.message || "could not save the references" ) , "settings" ) );
      } );
    } );
  },

  newName() {
    const bytes = new Uint8Array( 8 );
    crypto.getRandomValues( bytes );
    return this.CITE_PREFIX + Array.from( bytes , function ( byte ) { return byte.toString( 16 ).padStart( 2 , "0" ); } ).join( "" ).toUpperCase();
  },

  // -- cells -------------------------------------------------------------------

  cellText( range ) {
    const value = range.values && range.values[ 0 ] ? range.values[ 0 ][ 0 ] : "";
    return value == null ? "" : String( value );
  },

  isFormula( range ) {
    const formula = range.formulas && range.formulas[ 0 ] ? range.formulas[ 0 ][ 0 ] : "";
    return typeof formula === "string" && formula.startsWith( "=" );
  },

  // Text that Excel would read as a formula or a sign is kept as text.
  safe( text ) {
    return /^[=+\-@]/.test( text ) ? "'" + text : text;
  },

  plain( runs ) {
    return runs.map( function ( run ) { return run.text; } ).join( "" );
  },

  citeText( rendered , keys ) {
    let text = this.plain( Prma.runs( rendered.html ) );
    const missing = rendered.missing || [];
    if ( missing.length ) {
      const label = Prma.t( "word.errors.missing_label" , { keys: missing.join( ", " ) } ) || "[" + missing.join( ", " ) + "]";
      text += ( text ? " " : "" ) + label;
    }
    return text || "[" + keys.join( ", " ) + "]";
  },

  // -- reading the workbook ------------------------------------------------------

  // Every citation that still stands, in reading order: {cites: [{name,
  // item, cell, text, start, entry}], dropped: [names], all: prma.cites}.
  async collect( context ) {
    const all = this.readCites();
    const names = context.workbook.names;
    names.load( "items/name,items/type" );
    await context.sync();
    const found = names.items.filter( function ( item ) { return item.name.startsWith( PrmaCells.CITE_PREFIX ); } ).map( function ( item ) {
      const range = item.getRangeOrNullObject();
      range.load( "address" );
      return { name: item.name , item: item , range: range };
    } );
    await context.sync();
    const live = [];
    const dropped = [];
    found.forEach( function ( cite ) {
      if ( cite.range.isNullObject || !all[ cite.name ] ) {
        dropped.push( cite );
        return;
      }
      const cell = cite.range.getCell( 0 , 0 );
      cell.load( "address,values,formulas,rowIndex,columnIndex" );
      cell.worksheet.load( "position" );
      live.push( { name: cite.name , item: cite.item , cell: cell , entry: all[ cite.name ] } );
    } );
    await context.sync();
    const seen = new Set();
    const cites = [];
    live.sort( function ( a , b ) {
      return ( a.cell.worksheet.position - b.cell.worksheet.position ) || ( a.cell.rowIndex - b.cell.rowIndex ) || ( a.cell.columnIndex - b.cell.columnIndex ) || ( a.name < b.name ? -1 : 1 );
    } ).forEach( function ( cite ) {
      const text = PrmaCells.cellText( cite.cell );
      const start = PrmaCells.isFormula( cite.cell ) ? -1 : text.indexOf( cite.entry.t );
      // One citation per cell: a second name on the same cell is dropped.
      if ( start < 0 || seen.has( cite.cell.address ) ) {
        dropped.push( cite );
        return;
      }
      seen.add( cite.cell.address );
      cite.text = text;
      cite.start = start;
      cites.push( cite );
    } );
    // Names in the setting that the workbook no longer has.
    const named = new Set( found.map( function ( cite ) { return cite.name; } ) );
    Object.keys( all ).forEach( function ( name ) { if ( !named.has( name ) ) delete all[ name ]; } );
    return { cites: cites , dropped: dropped , all: all };
  },

  drop( doc ) {
    doc.dropped.forEach( function ( cite ) {
      cite.item.delete();
      delete doc.all[ cite.name ];
    } );
  },

  // -- render ------------------------------------------------------------------

  // The refresh of managed citations alone; Prma.refresh (common.js) adopts
  // citations written as text first, then calls this.
  async render() {
    const style = Prma.docStyle();
    return Excel.run( async function ( context ) {
      const doc = await PrmaCells.collect( context );
      const reply = await Prma.api( "/api/cite/document" , { json: { style: style , clusters: doc.cites.map( function ( cite ) { return cite.entry.k; } ) } } );
      doc.cites.forEach( function ( cite , index ) {
        const rendered = reply.clusters[ index ] || { html: "" , missing: cite.entry.k };
        const text = PrmaCells.citeText( rendered , cite.entry.k );
        const whole = cite.text.slice( 0 , cite.start ) + text + cite.text.slice( cite.start + cite.entry.t.length );
        cite.cell.values = [ [ PrmaCells.safe( whole ) ] ];
        doc.all[ cite.name ] = { k: cite.entry.k , t: text };
      } );
      PrmaCells.drop( doc );
      await context.sync();
      await PrmaCells.writeBibliography( context , reply );
      await PrmaCells.saveCites( doc.all );
      reply.count = doc.cites.length;
      return reply;
    } );
  },

  // -- citations written as text ---------------------------------------------------

  // A1 column letters for a zero-based column.
  columnName( index ) {
    let name = "";
    for ( let n = index + 1 ; n > 0 ; n = Math.floor( ( n - 1 ) / 26 ) ) name = String.fromCharCode( 65 + ( n - 1 ) % 26 ) + name;
    return name;
  },

  // Every non-empty text cell, sheet by sheet in tab order, row by row, then
  // column by column: [{id, sheet, row, column, real, text, cite}], text being
  // real with the cell's managed citation blanked. Formula cells, numbers and
  // the References sheet's bibliography column are left out.
  async readCells( context ) {
    const doc = await this.collect( context );
    const anchor = await this.bibAnchor( context );
    if ( anchor ) {
      anchor.load( "rowIndex,columnIndex" );
      anchor.worksheet.load( "position" );
    }
    const sheets = context.workbook.worksheets;
    sheets.load( "items/name,items/position" );
    await context.sync();
    const used = sheets.items.map( function ( sheet ) {
      const range = sheet.getUsedRangeOrNullObject( true );
      range.load( "rowIndex,columnIndex,values,formulas" );
      return { sheet: sheet , range: range };
    } );
    await context.sync();
    const managed = new Map();
    doc.cites.forEach( function ( cite ) {
      managed.set( cite.cell.worksheet.position + ":" + cite.cell.rowIndex + ":" + cite.cell.columnIndex , cite );
    } );
    const rows = [];
    let chars = 0;
    used.forEach( function ( entry ) {
      if ( entry.range.isNullObject ) return;
      const base = entry.range;
      base.values.forEach( function ( line , i ) {
        line.forEach( function ( value , j ) {
          if ( typeof value !== "string" || !value.trim() ) return;
          const formula = base.formulas[ i ][ j ];
          if ( typeof formula === "string" && formula.startsWith( "=" ) ) return;
          const row = base.rowIndex + i;
          const column = base.columnIndex + j;
          if ( anchor && anchor.worksheet.position === entry.sheet.position && column === anchor.columnIndex && row >= anchor.rowIndex ) return;
          if ( rows.length >= 20000 || chars + value.length > 1900000 ) return;
          const cite = managed.get( entry.sheet.position + ":" + row + ":" + column ) || null;
          let text = value;
          if ( cite && cite.text === value ) text = value.slice( 0 , cite.start ) + " ".repeat( cite.entry.t.length ) + value.slice( cite.start + cite.entry.t.length );
          chars += value.length;
          rows.push( { id: entry.sheet.name + "!" + PrmaCells.columnName( column ) + ( row + 1 ) , sheet: entry.sheet , row: row , column: column , real: value , text: text , cite: cite } );
        } );
      } );
    } );
    return { rows: rows , doc: doc };
  },

  // {paragraphs: [{id, text, sup}], clusters}: one paragraph per text cell.
  // Excel cannot format part of a cell, so there are no superscript runs. The
  // clusters are the managed citations in the order render() sends them.
  async scanText() {
    return Excel.run( async function ( context ) {
      const read = await PrmaCells.readCells( context );
      return {
        paragraphs: read.rows.map( function ( row ) { return { id: row.id , text: row.text , sup: [] }; } ),
        clusters: read.doc.cites.map( function ( cite ) { return cite.entry.k; } ),
      };
    } );
  },

  // Makes each span (paragraph id, start, end, text, keys) the citation of its
  // cell. A cell holds one citation, at the end of its text: a span anywhere
  // else, or in a cell that has one already, is skipped with reason "cell".
  async wrapSpans( spans ) {
    return Excel.run( async function ( context ) {
      const read = await PrmaCells.readCells( context );
      const byId = new Map();
      read.rows.forEach( function ( row ) { byId.set( row.id , row ); } );
      const skipped = [];
      let wrapped = 0;
      spans.forEach( function ( span ) {
        const row = byId.get( String( span.paragraph ) );
        const keys = ( span.keys || [] ).filter( function ( key ) { return Prma.KEY_PATTERN.test( key ); } );
        if ( !row || !keys.length || row.text.slice( span.start , span.end ) !== span.text ) {
          skipped.push( { text: span.text , reason: "changed" } );
          return;
        }
        // Refresh finds a citation by its first match in the cell, so an
        // earlier copy of the same text would be taken for it.
        if ( row.cite || row.taken || row.real.slice( span.end ).trim() || row.real.indexOf( span.text ) !== span.start ) {
          skipped.push( { text: span.text , reason: "cell" } );
          return;
        }
        const name = PrmaCells.newName();
        context.workbook.names.add( name , row.sheet.getCell( row.row , row.column ) , "PRMA reference" );
        read.doc.all[ name ] = { k: keys , t: span.text };
        row.taken = true;
        wrapped += 1;
      } );
      if ( wrapped ) {
        await context.sync();
        await PrmaCells.saveCites( read.doc.all );
      }
      return { wrapped: wrapped , skipped: skipped };
    } );
  },

  // Reference lists are removed by hand in a workbook.
  replaceReflist: null,

  // -- the bibliography sheet ------------------------------------------------------

  // The References sheet's title cell, or null when there is none.
  async bibAnchor( context ) {
    const item = context.workbook.names.getItemOrNullObject( this.BIB_NAME );
    item.load( "name" );
    await context.sync();
    if ( item.isNullObject ) return null;
    const range = item.getRangeOrNullObject();
    range.load( "address" );
    await context.sync();
    if ( range.isNullObject ) {
      item.delete();
      await context.sync();
      return null;
    }
    return range.getCell( 0 , 0 );
  },

  async writeBibliography( context , reply ) {
    const anchor = await this.bibAnchor( context );
    if ( !anchor ) return;
    const sheet = anchor.worksheet;
    anchor.load( "rowIndex,columnIndex" );
    const used = sheet.getUsedRangeOrNullObject( true );
    used.load( "rowIndex,rowCount" );
    await context.sync();
    const entries = reply.bibliography || [];
    const lines = entries.length
      ? entries.map( function ( entry ) { return PrmaCells.plain( Prma.runs( entry.html ) ); } )
      : [ Prma.t( "word.bibliography_placeholder" ) || "[Bibliography]" ];
    // Clear what an earlier, longer bibliography left below.
    const last = used.isNullObject ? anchor.rowIndex : used.rowIndex + used.rowCount - 1;
    const below = Math.max( last - anchor.rowIndex , lines.length );
    if ( below > 0 ) anchor.getOffsetRange( 1 , 0 ).getResizedRange( below - 1 , 0 ).clear( "Contents" );
    const body = anchor.getOffsetRange( 1 , 0 ).getResizedRange( lines.length - 1 , 0 );
    body.values = lines.map( function ( line ) { return [ PrmaCells.safe( line ) ]; } );
    body.format.wrapText = true;
    body.format.verticalAlignment = "Top";
    await context.sync();
  },

  // Adds the References sheet at the end, unless there is one already; then
  // shows it. Returns whether it added one.
  async placeBibliography() {
    return Excel.run( async function ( context ) {
      const anchor = await PrmaCells.bibAnchor( context );
      if ( anchor ) {
        anchor.worksheet.activate();
        anchor.select();
        await context.sync();
        return false;
      }
      const title = Prma.t( "word.references_title" ) || "References";
      const sheets = context.workbook.worksheets;
      sheets.load( "items/name" );
      await context.sync();
      const taken = new Set( sheets.items.map( function ( sheet ) { return sheet.name.toLowerCase(); } ) );
      let name = title;
      for ( let n = 2 ; taken.has( name.toLowerCase() ) ; n++ ) name = title + " " + n;
      const sheet = sheets.add( name );
      const head = sheet.getRange( "A1" );
      head.values = [ [ PrmaCells.safe( title ) ] ];
      head.format.font.bold = true;
      head.format.font.size = 14;
      sheet.getRange( "A:A" ).format.columnWidth = PrmaCells.BIB_WIDTH;
      context.workbook.names.add( PrmaCells.BIB_NAME , head , "PRMA bibliography" );
      sheet.activate();
      head.select();
      await context.sync();
      return true;
    } );
  },

  // -- the active cell -----------------------------------------------------------

  async activeCell( context ) {
    const cell = context.workbook.getActiveCell();
    cell.load( "address,values,formulas" );
    await context.sync();
    return cell;
  },

  // The citation in the active cell, if any: {id, keys}.
  async citationAtCursor() {
    return Excel.run( async function ( context ) {
      const cell = await PrmaCells.activeCell( context );
      const doc = await PrmaCells.collect( context );
      const cite = doc.cites.find( function ( item ) { return item.cell.address === cell.address; } );
      return cite ? { id: cite.name , keys: cite.entry.k } : null;
    } );
  },

  // Adds a citation at the end of the active cell's text, or changes the one
  // citationAtCursor named (or the one already in the active cell).
  async placeCitation( keys , id ) {
    const all = this.readCites();
    if ( id != null && all[ id ] ) {
      all[ id ].k = keys;
      await this.saveCites( all );
      return;
    }
    await Excel.run( async function ( context ) {
      const cell = await PrmaCells.activeCell( context );
      if ( PrmaCells.isFormula( cell ) ) throw new PrmaError( Prma.t( "word.errors.formula_cell" ) , "cursor" );
      const doc = await PrmaCells.collect( context );
      const here = doc.cites.find( function ( item ) { return item.cell.address === cell.address; } );
      if ( here ) {
        doc.all[ here.name ].k = keys;
      } else {
        const text = PrmaCells.cellText( cell );
        cell.values = [ [ PrmaCells.safe( text ? text + " " + PrmaCells.PLACEHOLDER : PrmaCells.PLACEHOLDER ) ] ];
        const name = PrmaCells.newName();
        context.workbook.names.add( name , cell , "PRMA reference" );
        doc.all[ name ] = { k: keys , t: PrmaCells.PLACEHOLDER };
      }
      PrmaCells.drop( doc );
      await context.sync();
      await PrmaCells.saveCites( doc.all );
    } );
  },
};
