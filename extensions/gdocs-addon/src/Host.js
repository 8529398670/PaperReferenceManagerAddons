// Which editor the add-on is running in, and the functions that read and
// write its file: Doc.js for Google Docs, Slides.js for Google Slides,
// Sheets.js for Google Sheets.
"use strict";

// getUi() throws in the editors a service does not belong to. It needs no
// authorisation, so onOpen can ask too. Asked once per run.
let EDITOR_ = "";

function editor_() {
  if ( EDITOR_ ) return EDITOR_;
  const tries = [ [ "slides" , function () { SlidesApp.getUi(); } ] , [ "sheets" , function () { SpreadsheetApp.getUi(); } ] ];
  EDITOR_ = "docs";
  tries.some( function ( pair ) {
    try {
      pair[ 1 ]();
      EDITOR_ = pair[ 0 ];
      return true;
    } catch ( error ) {
      return false;
    }
  } );
  return EDITOR_;
}

function onSlides_() {
  return editor_() === "slides";
}

function onSheets_() {
  return editor_() === "sheets";
}

// Google Docs: the one editor that needs the file chooser (Main.js).
function onDocs_() {
  return !onSlides_() && !onSheets_();
}

function ui_() {
  if ( onSlides_() ) return SlidesApp.getUi();
  if ( onSheets_() ) return SpreadsheetApp.getUi();
  return DocumentApp.getUi();
}

// A function, not a constant: files load one by one, and the functions named
// here may be in files that load later.
function host_() {
  if ( onSlides_() ) {
    return {
      clusters: slidesClusters_ ,
      applyRender: slidesApplyRender_ ,
      citationAtCursor: slidesCitationAtCursor_ ,
      placeCitation: slidesPlaceCitation_ ,
      placeBibliography: slidesPlaceBibliography_ ,
      adoptScan: slidesAdoptScan_ ,
      adoptWrap: slidesAdoptWrap_ ,
    };
  }
  if ( onSheets_() ) {
    return {
      clusters: sheetsClusters_ ,
      applyRender: sheetsApplyRender_ ,
      citationAtCursor: sheetsCitationAtCursor_ ,
      placeCitation: sheetsPlaceCitation_ ,
      placeBibliography: sheetsPlaceBibliography_ ,
      adoptScan: sheetsAdoptScan_ ,
      adoptWrap: sheetsAdoptWrap_ ,
      adoptCheck: function ( spans ) { return sheetsAdoptWrap_( spans , true ); } ,
    };
  }
  return {
    clusters: docClusters_ ,
    applyRender: applyRender_ ,
    citationAtCursor: citationAtCursor_ ,
    placeCitation: placeCitation_ ,
    placeBibliography: placeBibliography_ ,
    adoptScan: adoptScan_ ,
    adoptWrap: adoptWrap_ ,
  };
}

// The text for this editor: the gdocs block of language.yaml, with the
// entries of its `slides` or `sheets` block in place of the ones they name.
function strings_() {
  const over = onSlides_() ? STRINGS.slides : onSheets_() ? STRINGS.sheets : null;
  if ( !over ) return STRINGS;
  function merge( base , over ) {
    const out = Object.assign( {} , base );
    Object.keys( over ).forEach( function ( key ) {
      out[ key ] = over[ key ] && typeof over[ key ] === "object" ? merge( base[ key ] || {} , over[ key ] ) : over[ key ];
    } );
    return out;
  }
  return merge( STRINGS , over );
}
