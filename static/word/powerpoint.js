// PRMA References for PowerPoint: the presentation half of the add-in.
// Loaded after common.js; Prma.adapt() puts these methods in place of the
// Word ones when the host is PowerPoint. The ribbon, picker, pane and API
// calls are the same as in Word.
//
// The presentation model:
// - The citation style is the same document setting as in Word, prma.style,
//   saved inside the .pptx.
// - PowerPoint has no content controls, so each text box remembers its own
//   citations in a shape tag, PRMACITES: JSON [{k: [keys], t: "text"}], in
//   the order they appear in its text. t is exactly what PRMA last wrote.
//   Refresh finds each t in the box's text, in order, each after the one
//   before; a citation whose text is gone was deleted (or retyped) and is
//   dropped. Typing inside a citation's text loses it the same way.
// - Citations are rendered in reading order: slide by slide, and on a slide
//   box by box from the top, then from the left.
// - The bibliography is one or more slides tagged PRMABIB, added at the end
//   of the presentation. Its text box is tagged PRMABIBBODY. A long one
//   spills onto more slides; extras are removed when it shrinks. Moved
//   reference slides stay where they were moved.
// - A note style (Chicago full note) puts a superscript number in the text,
//   and that slide's notes in a text box along the bottom of the slide,
//   tagged PRMANOTES. Numbers start at 1 on each slide.
// - A citation that is only numbers (a note number, or a numeric style such
//   as Nature or IEEE) goes between invisible word joiners, U+2060, so it is
//   told apart from digits in the slide's own text (joinBareNumber).
//
// Needs PowerPointApi 1.5 (the text selection). Superscript (1.8) and the
// slide size (1.10) are used where the host has them.
"use strict";

const PrmaSlides = {
  host: "powerpoint",
  CITES_TAG: "PRMACITES",
  NOTES_TAG: "PRMANOTES",
  BIB_SLIDE_TAG: "PRMABIB",
  BIB_BODY_TAG: "PRMABIBBODY",
  BIB_TITLE_TAG: "PRMABIBTITLE",
  PLACEHOLDER: "[…]",
  BIB_FONT: 14,
  NOTES_FONT: 10,

  supported() {
    return Office.context.requirements.isSetSupported( "PowerPointApi" , "1.5" );
  },

  oldHostText() {
    return Prma.t( "word.errors.old_powerpoint" );
  },

  hasFootnotes() {
    return false;
  },

  canSuperscript() {
    return Office.context.requirements.isSetSupported( "PowerPointApi" , "1.8" );
  },

  // -- tags ------------------------------------------------------------------

  parseCites( value ) {
    let list;
    try {
      list = JSON.parse( String( value || "[]" ) );
    } catch ( error ) {
      return [];
    }
    if ( !Array.isArray( list ) ) return [];
    return list.filter( function ( entry ) {
      return entry && Array.isArray( entry.k ) && typeof entry.t === "string" && entry.t;
    } ).map( function ( entry ) {
      return { k: entry.k.map( String ).filter( function ( key ) { return Prma.KEY_PATTERN.test( key ); } ) , t: entry.t };
    } ).filter( function ( entry ) {
      return entry.k.length;
    } );
  },

  saveCites( shape , entries ) {
    if ( entries.length ) {
      shape.tags.add( this.CITES_TAG , JSON.stringify( entries.map( function ( entry ) { return { k: entry.k , t: entry.t }; } ) ) );
    } else {
      shape.tags.delete( this.CITES_TAG );
    }
  },

  // Each entry's place in the text, in order; entries not found are dropped.
  locate( text , entries ) {
    const found = [];
    let from = 0;
    entries.forEach( function ( entry ) {
      const at = text.indexOf( entry.t , from );
      if ( at < 0 ) return;
      found.push( { k: entry.k , t: entry.t , start: at } );
      from = at + entry.t.length;
    } );
    return found;
  },

  tagValue( tags , key ) {
    const tag = tags.items.find( function ( item ) { return String( item.key ).toUpperCase() === key; } );
    return tag ? tag.value : null;
  },

  // -- reading the presentation ------------------------------------------------

  async slideSize( context ) {
    if ( Office.context.requirements.isSetSupported( "PowerPointApi" , "1.10" ) ) {
      const setup = context.presentation.pageSetup;
      setup.load( "slideWidth,slideHeight" );
      await context.sync();
      return { width: setup.slideWidth , height: setup.slideHeight };
    }
    return { width: 960 , height: 540 };
  },

  // Every slide with its tagged shapes: {slides: [{slide, bib, notes, boxes:
  // [{shape, text, entries, changed}]}], cites: [{box, entry}] in reading order}.
  async collect( context ) {
    const slides = context.presentation.slides;
    slides.load( "items/id" );
    await context.sync();
    const perSlide = slides.items.map( function ( slide ) {
      const shapes = slide.shapes;
      shapes.load( "items/id,items/left,items/top" );
      const tags = slide.tags;
      tags.load( "items/key,items/value" );
      return { slide: slide , shapes: shapes , tags: tags };
    } );
    await context.sync();
    const shapeTags = [];
    perSlide.forEach( function ( entry ) {
      entry.shapes.items.forEach( function ( shape ) {
        const tags = shape.tags;
        tags.load( "items/key,items/value" );
        shapeTags.push( { slide: entry , shape: shape , tags: tags } );
      } );
    } );
    await context.sync();
    const out = perSlide.map( function ( entry ) {
      return { slide: entry.slide , bib: PrmaSlides.tagValue( entry.tags , PrmaSlides.BIB_SLIDE_TAG ) != null , notes: [] , bibBody: null , boxes: [] };
    } );
    const texts = [];
    shapeTags.forEach( function ( item ) {
      const at = out[ perSlide.indexOf( item.slide ) ];
      if ( PrmaSlides.tagValue( item.tags , PrmaSlides.NOTES_TAG ) != null ) at.notes.push( item.shape );
      if ( PrmaSlides.tagValue( item.tags , PrmaSlides.BIB_BODY_TAG ) != null && !at.bibBody ) at.bibBody = item.shape;
      const value = PrmaSlides.tagValue( item.tags , PrmaSlides.CITES_TAG );
      if ( value == null ) return;
      const range = item.shape.textFrame.textRange;
      range.load( "text" );
      texts.push( { at: at , shape: item.shape , range: range , entries: PrmaSlides.parseCites( value ) } );
    } );
    await context.sync();
    texts.forEach( function ( item ) {
      const text = String( item.range.text || "" );
      const entries = PrmaSlides.locate( text , item.entries );
      item.at.boxes.push( { shape: item.shape , text: text , entries: entries , changed: entries.length !== item.entries.length } );
    } );
    out.forEach( function ( slide ) {
      slide.boxes.sort( function ( a , b ) {
        return ( a.shape.top - b.shape.top ) || ( a.shape.left - b.shape.left );
      } );
    } );
    const cites = [];
    out.forEach( function ( slide ) {
      slide.boxes.forEach( function ( box ) {
        box.entries.forEach( function ( entry ) { cites.push( { slide: slide , box: box , entry: entry } ); } );
      } );
    } );
    return { slides: out , cites: cites };
  },

  // -- writing text ------------------------------------------------------------

  plain( runs ) {
    return runs.map( function ( run ) { return run.text; } ).join( "" );
  },

  // Replaces length characters at start in this text frame with the runs,
  // each with its own font settings.
  writeRuns( frame , start , length , runs ) {
    frame.textRange.getSubstring( start , length ).text = this.plain( runs );
    this.formatRuns( frame , start , runs );
  },

  formatRuns( frame , start , runs ) {
    const superscript = this.canSuperscript();
    let offset = start;
    runs.forEach( function ( run ) {
      if ( !run.text.length ) return;
      const font = frame.textRange.getSubstring( offset , run.text.length ).font;
      font.italic = Boolean( run.italic );
      font.bold = Boolean( run.bold );
      if ( superscript ) {
        // One baseline setting underneath: setting subscript false after
        // superscript true would undo the superscript.
        if ( run.superscript ) font.superscript = true;
        else if ( run.subscript ) font.subscript = true;
        else font.superscript = false;
        font.smallCaps = Boolean( run.smallCaps );
      }
      offset += run.text.length;
    } );
  },

  // Replaces a frame's whole text with paragraphs of runs.
  writeParagraphs( frame , paragraphs ) {
    const all = [];
    paragraphs.forEach( function ( runs , index ) {
      if ( index ) all.push( this.run( "\n" ) );
      runs.forEach( function ( run ) { all.push( run ); } );
    } , this );
    frame.textRange.text = this.plain( all );
    this.formatRuns( frame , 0 , all );
  },

  run( text , flags ) {
    return Object.assign( { text: text , italic: false , bold: false , superscript: false , subscript: false , smallCaps: false } , flags || {} );
  },

  // A citation that is only numbers (a note number, or a numeric style such
  // as Nature or IEEE: "1", "2,3", "4-6") gets invisible word joiners (U+2060)
  // at both ends. Its saved text is then unique, so the next refresh cannot
  // take the same digits in the slide's own text for it and overwrite them.
  BARE_NUMBER: /^[\d\s,;\-\u2010-\u2015]+$/,
  JOINER: "\u2060",

  joinBareNumber( runs ) {
    if ( !runs.length || !this.BARE_NUMBER.test( this.plain( runs ) ) ) return runs;
    const out = runs.map( function ( run ) { return Object.assign( {} , run ); } );
    out[ 0 ].text = this.JOINER + out[ 0 ].text;
    out[ out.length - 1 ].text += this.JOINER;
    return out;
  },

  citeRuns( rendered , keys ) {
    let runs = Prma.runs( rendered.html );
    const missing = rendered.missing || [];
    if ( missing.length ) {
      const label = Prma.t( "word.errors.missing_label" , { keys: missing.join( ", " ) } ) || "[" + missing.join( ", " ) + "]";
      runs = runs.concat( [ this.run( ( runs.length ? " " : "" ) + label ) ] );
    }
    if ( !this.plain( runs ) ) runs = [ this.run( "[" + keys.join( ", " ) + "]" ) ];
    return runs;
  },

  // -- render ----------------------------------------------------------------

  // The refresh of managed citations alone; Prma.refresh (common.js) adopts
  // citations written as text first, then calls this.
  async render() {
    const style = Prma.docStyle();
    return PowerPoint.run( async function ( context ) {
      const doc = await PrmaSlides.collect( context );
      const size = await PrmaSlides.slideSize( context );
      const reply = await Prma.api( "/api/cite/document" , { json: { style: style , clusters: doc.cites.map( function ( cite ) { return cite.entry.k; } ) } } );
      const note = Boolean( reply.note );

      // What each citation becomes, and each slide's notes.
      const notesBySlide = new Map();
      doc.cites.forEach( function ( cite , index ) {
        const rendered = reply.clusters[ index ] || { html: "" , missing: cite.entry.k };
        const runs = PrmaSlides.citeRuns( rendered , cite.entry.k );
        if ( note ) {
          const list = notesBySlide.get( cite.slide ) || [];
          list.push( runs );
          notesBySlide.set( cite.slide , list );
          const number = PrmaSlides.joinBareNumber( [ PrmaSlides.run( String( list.length ) , { superscript: true } ) ] );
          cite.entry.runs = PrmaSlides.canSuperscript() ? number : [ PrmaSlides.run( "(" + PrmaSlides.plain( number ) + ")" ) ];
        } else {
          cite.entry.runs = PrmaSlides.joinBareNumber( runs );
        }
      } );

      // Rewrite each box from its last citation back, so earlier places hold.
      doc.slides.forEach( function ( slide ) {
        slide.boxes.forEach( function ( box ) {
          const frame = box.shape.textFrame;
          box.entries.slice().reverse().forEach( function ( entry ) {
            PrmaSlides.writeRuns( frame , entry.start , entry.t.length , entry.runs );
            entry.t = PrmaSlides.plain( entry.runs );
          } );
          PrmaSlides.saveCites( box.shape , box.entries );
        } );
        PrmaSlides.writeNotes( slide , notesBySlide.get( slide ) || [] , size );
      } );
      await context.sync();
      await PrmaSlides.writeBibliography( context , doc , reply , size );
      reply.count = doc.cites.length;
      return reply;
    } );
  },

  // -- citations written as text ----------------------------------------------

  // Shapes whose text frame can be read. Groups, pictures, tables and charts
  // have none (asking for it would fail the whole read).
  TEXT_TYPES: new Set( [ "GeometricShape" , "TextBox" , "Placeholder" , "Callout" , "Freeform" ] ),

  // A shape's text as paragraphs: [{start, text}], start being the offset in
  // the shape's text. Line breaks inside a paragraph (vertical tab) stay in it.
  paragraphsOf( text ) {
    const out = [];
    const pattern = /\r\n|\r|\n/g;
    let from = 0;
    let match;
    while ( ( match = pattern.exec( text ) ) !== null ) {
      out.push( { start: from , text: text.slice( from , match.index ) } );
      from = match.index + match[ 0 ].length;
    }
    out.push( { start: from , text: text.slice( from ) } );
    return out;
  },

  // text with each located citation blanked to spaces of the same length.
  mask( text , entries ) {
    let out = text;
    entries.forEach( function ( entry ) {
      out = out.slice( 0 , entry.start ) + " ".repeat( entry.t.length ) + out.slice( entry.start + entry.t.length );
    } );
    return out;
  },

  // Every text shape, slide by slide and in reading order (top, then left):
  // [{slideId, shape, id, text, entries, tagged, skip}] with text the shape's
  // text, entries its located citations, skip true for the add-in's own
  // bibliography, bibliography title and notes boxes (a rendered reference
  // list is not a pasted one).
  async readShapes( context ) {
    const slides = context.presentation.slides;
    slides.load( "items/id" );
    await context.sync();
    const perSlide = slides.items.map( function ( slide ) {
      slide.shapes.load( "items/id,items/type,items/left,items/top" );
      slide.tags.load( "items/key,items/value" );
      return slide;
    } );
    await context.sync();
    const rows = [];
    perSlide.forEach( function ( slide ) {
      slide.shapes.items.slice().sort( function ( a , b ) {
        return ( a.top - b.top ) || ( a.left - b.left );
      } ).forEach( function ( shape ) {
        if ( !PrmaSlides.TEXT_TYPES.has( shape.type ) ) return;
        shape.tags.load( "items/key,items/value" );
        const range = shape.textFrame.textRange;
        range.load( "text" );
        rows.push( { slide: slide , slideId: slide.id , shape: shape , range: range } );
      } );
    } );
    await context.sync();
    return rows.map( function ( row ) {
      const text = String( row.range.text || "" );
      const value = PrmaSlides.tagValue( row.shape.tags , PrmaSlides.CITES_TAG );
      const entries = PrmaSlides.locate( text , value == null ? [] : PrmaSlides.parseCites( value ) );
      const own = PrmaSlides.tagValue( row.slide.tags , PrmaSlides.BIB_SLIDE_TAG ) != null
        || PrmaSlides.tagValue( row.shape.tags , PrmaSlides.NOTES_TAG ) != null
        || PrmaSlides.tagValue( row.shape.tags , PrmaSlides.BIB_BODY_TAG ) != null
        || PrmaSlides.tagValue( row.shape.tags , PrmaSlides.BIB_TITLE_TAG ) != null;
      return { slideId: row.slideId , shape: row.shape , id: row.slideId + ":" + row.shape.id , text: text , entries: entries , tagged: value != null , skip: own };
    } );
  },

  // {paragraphs: [{id, text, sup}], clusters}: one paragraph per paragraph of
  // each text shape, citations blanked. The clusters are the managed citations
  // in the order render() sends them. Superscript runs are not sent: PowerPoint
  // gives no cheap way to read them, so a superscript number is not found.
  async scanText() {
    return PowerPoint.run( async function ( context ) {
      const rows = await PrmaSlides.readShapes( context );
      const paragraphs = [];
      let chars = 0;
      rows.forEach( function ( row ) {
        if ( row.skip || !row.text.trim() ) return;
        const masked = PrmaSlides.mask( row.text , row.entries );
        PrmaSlides.paragraphsOf( masked ).forEach( function ( part , index ) {
          if ( !part.text.trim() || paragraphs.length >= 20000 || chars + part.text.length > 1900000 ) return;
          chars += part.text.length;
          paragraphs.push( { id: row.id + ":" + index , text: part.text , sup: [] } );
        } );
      } );
      const clusters = [];
      const bySlide = new Map();
      rows.forEach( function ( row ) {
        if ( !row.tagged ) return;
        const list = bySlide.get( row.slideId ) || [];
        list.push( row );
        bySlide.set( row.slideId , list );
      } );
      bySlide.forEach( function ( list ) {
        list.forEach( function ( row ) {
          row.entries.forEach( function ( entry ) { clusters.push( entry.k ); } );
        } );
      } );
      return { paragraphs: paragraphs , clusters: clusters };
    } );
  },

  // Makes each span (paragraph id, start, end, text, keys) a managed citation:
  // an entry in its shape's PRMACITES tag, placed among the shape's others by
  // position. A span whose text is no longer there is skipped.
  async wrapSpans( spans ) {
    return PowerPoint.run( async function ( context ) {
      const rows = await PrmaSlides.readShapes( context );
      const parts = new Map();
      rows.forEach( function ( row ) {
        if ( row.skip ) return;
        const masked = PrmaSlides.mask( row.text , row.entries );
        PrmaSlides.paragraphsOf( masked ).forEach( function ( part , index ) {
          parts.set( row.id + ":" + index , { row: row , start: part.start , text: part.text } );
        } );
      } );
      const skipped = [];
      let wrapped = 0;
      const touched = new Set();
      spans.forEach( function ( span ) {
        const part = parts.get( String( span.paragraph ) );
        const keys = ( span.keys || [] ).filter( function ( key ) { return Prma.KEY_PATTERN.test( key ); } );
        if ( !part || !keys.length || part.text.slice( span.start , span.end ) !== span.text ) {
          skipped.push( { text: span.text , reason: "changed" } );
          return;
        }
        const entries = part.row.entries.concat( [ { k: keys , t: span.text , start: part.start + span.start } ] ).sort( function ( a , b ) {
          return a.start - b.start;
        } );
        // locate() reads the tag in order, first match after the one before:
        // the new entry must come out where it was put, not at an earlier
        // copy of the same text.
        const check = PrmaSlides.locate( part.row.text , entries );
        if ( check.length !== entries.length || check.some( function ( entry , index ) { return entry.start !== entries[ index ].start; } ) ) {
          skipped.push( { text: span.text , reason: "changed" } );
          return;
        }
        part.row.entries = entries;
        touched.add( part.row );
        wrapped += 1;
      } );
      touched.forEach( function ( row ) { PrmaSlides.saveCites( row.shape , row.entries ); } );
      if ( wrapped ) await context.sync();
      return { wrapped: wrapped , skipped: skipped };
    } );
  },

  // Reference lists are removed by hand in a presentation.
  replaceReflist: null,

  // The slide's notes box: made, rewritten, or removed when it has none.
  writeNotes( slide , notes , size ) {
    if ( !notes.length ) {
      slide.notes.forEach( function ( shape ) { shape.delete(); } );
      return;
    }
    const lines = notes.map( function ( runs , index ) {
      return [ PrmaSlides.run( String( index + 1 ) + ". " ) ].concat( runs );
    } );
    const chars = Math.max( 20 , Math.floor( size.width * 0.9 / ( this.NOTES_FONT * 0.5 ) ) );
    const rows = lines.reduce( function ( sum , runs ) {
      return sum + Math.max( 1 , Math.ceil( PrmaSlides.plain( runs ).length / chars ) );
    } , 0 );
    const height = Math.min( size.height * 0.4 , rows * this.NOTES_FONT * 1.25 + 8 );
    const box = { left: size.width * 0.05 , top: size.height - height - size.height * 0.02 , width: size.width * 0.9 , height: height };
    let shape = slide.notes[ 0 ];
    slide.notes.slice( 1 ).forEach( function ( extra ) { extra.delete(); } );
    if ( !shape ) {
      shape = slide.slide.shapes.addTextBox( "" , box );
      shape.name = "PRMA notes";
      shape.tags.add( this.NOTES_TAG , "1" );
    } else {
      shape.top = box.top;
      shape.height = box.height;
    }
    shape.textFrame.wordWrap = true;
    shape.textFrame.verticalAlignment = "Bottom";
    this.writeParagraphs( shape.textFrame , lines );
    shape.textFrame.textRange.font.size = this.NOTES_FONT;
  },

  // -- bibliography slides -----------------------------------------------------

  // Splits the entries into slide-sized pages, by an estimate of their lines.
  pages( paragraphs , size ) {
    const chars = Math.max( 20 , Math.floor( size.width * 0.88 / ( this.BIB_FONT * 0.5 ) ) );
    const room = Math.floor( size.height * 0.72 / ( this.BIB_FONT * 1.2 ) );
    const pages = [ [] ];
    let used = 0;
    paragraphs.forEach( function ( runs ) {
      const lines = Math.max( 1 , Math.ceil( PrmaSlides.plain( runs ).length / chars ) ) + 0.5;
      if ( used + lines > room && pages[ pages.length - 1 ].length ) {
        pages.push( [] );
        used = 0;
      }
      pages[ pages.length - 1 ].push( runs );
      used += lines;
    } );
    return pages;
  },

  bodyBox( size ) {
    return { left: size.width * 0.06 , top: size.height * 0.2 , width: size.width * 0.88 , height: size.height * 0.74 };
  },

  // A blank layout when the master has one, so the slide holds only our boxes.
  async blankLayout( context ) {
    const masters = context.presentation.slideMasters;
    masters.load( "items/id" );
    await context.sync();
    if ( !masters.items.length ) return null;
    const layouts = masters.items[ 0 ].layouts;
    layouts.load( "items/id,items/name" );
    await context.sync();
    const blank = layouts.items.find( function ( layout ) { return /blank/i.test( layout.name ); } );
    return blank ? { layoutId: blank.id , slideMasterId: masters.items[ 0 ].id } : null;
  },

  // Adds one references slide at the end, with its title and body boxes.
  async addBibSlide( context , size , title ) {
    const layout = await this.blankLayout( context );
    const slides = context.presentation.slides;
    const count = slides.getCount();
    await context.sync();
    slides.add( layout || undefined );
    await context.sync();
    const slide = slides.getItemAt( count.value );
    slide.load( "id" );
    slide.tags.add( this.BIB_SLIDE_TAG , "1" );
    const head = slide.shapes.addTextBox( title , { left: size.width * 0.06 , top: size.height * 0.05 , width: size.width * 0.88 , height: size.height * 0.12 } );
    head.name = "PRMA references title";
    head.tags.add( this.BIB_TITLE_TAG , "1" );
    head.textFrame.textRange.font.size = 28;
    head.textFrame.textRange.font.bold = true;
    const body = slide.shapes.addTextBox( "" , this.bodyBox( size ) );
    body.name = "PRMA references";
    body.tags.add( this.BIB_BODY_TAG , "1" );
    body.textFrame.wordWrap = true;
    body.textFrame.verticalAlignment = "Top";
    await context.sync();
    return { slide: slide , body: body };
  },

  async writeBibliography( context , doc , reply , size ) {
    const existing = doc.slides.filter( function ( slide ) { return slide.bib; } );
    if ( !existing.length ) return;
    const entries = reply.bibliography || [];
    const paragraphs = entries.length
      ? entries.map( function ( entry ) { return Prma.runs( entry.html ); } )
      : [ [ this.run( Prma.t( "word.bibliography_placeholder" ) || "[Bibliography]" ) ] ];
    const pages = this.pages( paragraphs , size );
    const title = Prma.t( "word.references_title" ) || "References";
    const targets = existing.map( function ( slide ) { return { slide: slide.slide , body: slide.bibBody }; } );
    // More pages than slides: add slides, right after the last one when the
    // host can move slides.
    while ( targets.length < pages.length ) {
      const added = await this.addBibSlide( context , size , title + " (" + ( targets.length + 1 ) + ")" );
      if ( Office.context.requirements.isSetSupported( "PowerPointApi" , "1.8" ) ) {
        const last = targets[ targets.length - 1 ].slide;
        last.load( "index" );
        await context.sync();
        added.slide.moveTo( last.index + 1 );
      }
      targets.push( added );
    }
    // Fewer: remove the spare ones from the end.
    targets.splice( pages.length ).forEach( function ( spare ) { spare.slide.delete(); } );
    targets.forEach( function ( target , index ) {
      if ( !target.body ) {
        target.body = target.slide.shapes.addTextBox( "" , PrmaSlides.bodyBox( size ) );
        target.body.name = "PRMA references";
        target.body.tags.add( PrmaSlides.BIB_BODY_TAG , "1" );
        target.body.textFrame.wordWrap = true;
        target.body.textFrame.verticalAlignment = "Top";
      }
      PrmaSlides.writeParagraphs( target.body.textFrame , pages[ index ] );
      target.body.textFrame.textRange.font.size = PrmaSlides.BIB_FONT;
    } );
    await context.sync();
  },

  // Adds the references slide at the end, unless there is one already; then
  // shows it. Returns whether it added one.
  async placeBibliography() {
    return PowerPoint.run( async function ( context ) {
      const doc = await PrmaSlides.collect( context );
      const first = doc.slides.find( function ( slide ) { return slide.bib; } );
      if ( first ) {
        context.presentation.setSelectedSlides( [ first.slide.id ] );
        await context.sync();
        return false;
      }
      const size = await PrmaSlides.slideSize( context );
      const added = await PrmaSlides.addBibSlide( context , size , Prma.t( "word.references_title" ) || "References" );
      context.presentation.setSelectedSlides( [ added.slide.id ] );
      await context.sync();
      return true;
    } );
  },

  // -- the cursor ----------------------------------------------------------------

  // The text box the cursor is in: {slide, shape, range, text, entries}, or
  // null when the cursor is not in text.
  async cursor( context ) {
    const range = context.presentation.getSelectedTextRangeOrNullObject();
    range.load( "start,length" );
    const shapes = context.presentation.getSelectedShapes();
    shapes.load( "items/id" );
    const slides = context.presentation.getSelectedSlides();
    slides.load( "items/id" );
    await context.sync();
    if ( range.isNullObject || shapes.items.length !== 1 || !slides.items.length ) return null;
    const shape = shapes.items[ 0 ];
    const tag = shape.tags.getItemOrNullObject( this.CITES_TAG );
    tag.load( "value" );
    const all = shape.textFrame.textRange;
    all.load( "text" );
    await context.sync();
    const text = String( all.text || "" );
    const entries = this.locate( text , tag.isNullObject ? [] : this.parseCites( tag.value ) );
    return { slideId: slides.items[ 0 ].id , shape: shape , range: range , text: text , entries: entries };
  },

  // The citation the cursor is in, if any: {id, keys}.
  async citationAtCursor() {
    return PowerPoint.run( async function ( context ) {
      const at = await PrmaSlides.cursor( context );
      if ( !at ) return null;
      const start = at.range.start;
      const end = start + at.range.length;
      // With nothing selected, PowerPoint for Mac reports the word beside the
      // cursor, so a cursor just after a citation counts as in it: editing it
      // is harmless, while inserting there could split it.
      const index = at.entries.findIndex( function ( entry ) {
        const last = entry.start + entry.t.length;
        return at.range.length ? ( start < last && end > entry.start ) : ( start > entry.start && start < last );
      } );
      if ( index < 0 ) return null;
      return { id: JSON.stringify( [ at.slideId , at.shape.id , index ] ) , keys: at.entries[ index ].k };
    } );
  },

  // The selected text, through the common API: "" when nothing is selected.
  // PowerPoint's own selection range cannot tell: with no selection, Mac
  // reports the word beside the cursor as selected.
  selectedText() {
    return new Promise( function ( resolve ) {
      Office.context.document.getSelectedDataAsync( Office.CoercionType.Text , function ( result ) {
        resolve( result.status === Office.AsyncResultStatus.Succeeded ? String( result.value || "" ) : "" );
      } );
    } );
  },

  // Writes text at the real cursor, in place of any selected text.
  insertAtCursor( text ) {
    return new Promise( function ( resolve , reject ) {
      Office.context.document.setSelectedDataAsync( text , { coercionType: Office.CoercionType.Text } , function ( result ) {
        if ( result.status === Office.AsyncResultStatus.Succeeded ) resolve();
        else reject( new PrmaError( String( result.error && result.error.message || "could not insert the reference" ) , "insert" ) );
      } );
    } );
  },

  // Inserts a new citation at the cursor (in place of any selected text), or
  // changes the one citationAtCursor named.
  async placeCitation( keys , id ) {
    if ( id != null ) {
      await PowerPoint.run( async function ( context ) {
        const parts = JSON.parse( id );
        const shape = context.presentation.slides.getItem( parts[ 0 ] ).shapes.getItem( parts[ 1 ] );
        const tag = shape.tags.getItemOrNullObject( PrmaSlides.CITES_TAG );
        tag.load( "value" );
        const all = shape.textFrame.textRange;
        all.load( "text" );
        await context.sync();
        const entries = PrmaSlides.locate( String( all.text || "" ) , tag.isNullObject ? [] : PrmaSlides.parseCites( tag.value ) );
        if ( entries[ parts[ 2 ] ] ) entries[ parts[ 2 ] ].k = keys;
        PrmaSlides.saveCites( shape , entries );
        await context.sync();
      } );
      return;
    }
    const selected = await this.selectedText();
    const where = await PowerPoint.run( async function ( context ) {
      const at = await PrmaSlides.cursor( context );
      if ( !at ) throw new PrmaError( Prma.t( "word.errors.no_text_cursor" ) , "cursor" );
      // A selection that cuts into a citation would leave half of it behind.
      const start = at.range.start;
      const end = start + at.range.length;
      if ( selected && at.entries.some( function ( entry ) { return start < entry.start + entry.t.length && end > entry.start; } ) ) {
        throw new PrmaError( Prma.t( "word.errors.inside_citation" ) , "cursor" );
      }
      return { slideId: at.slideId , shapeId: at.shape.id };
    } );
    await this.insertAtCursor( this.PLACEHOLDER );
    await PowerPoint.run( async function ( context ) {
      const shape = context.presentation.slides.getItem( where.slideId ).shapes.getItem( where.shapeId );
      const tag = shape.tags.getItemOrNullObject( PrmaSlides.CITES_TAG );
      tag.load( "value" );
      const all = shape.textFrame.textRange;
      all.load( "text" );
      await context.sync();
      const text = String( all.text || "" );
      const entries = PrmaSlides.locate( text , tag.isNullObject ? [] : PrmaSlides.parseCites( tag.value ) );
      // The new placeholder is the one no earlier citation accounts for.
      const taken = new Set( entries.map( function ( entry ) { return entry.start; } ) );
      let at = text.indexOf( PrmaSlides.PLACEHOLDER );
      while ( at >= 0 && taken.has( at ) ) at = text.indexOf( PrmaSlides.PLACEHOLDER , at + 1 );
      if ( at < 0 ) throw new PrmaError( "could not find the inserted reference" , "insert" );
      const before = entries.filter( function ( entry ) { return entry.start < at; } ).length;
      entries.splice( before , 0 , { k: keys , t: PrmaSlides.PLACEHOLDER , start: at } );
      PrmaSlides.saveCites( shape , entries );
      await context.sync();
    } );
  },
};
