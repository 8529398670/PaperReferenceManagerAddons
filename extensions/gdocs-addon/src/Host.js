// Which editor the add-on is running in, and the functions that read and
// write its file: Doc.js for Google Docs, Slides.js for Google Slides.
"use strict";

// getUi() throws in the editors a service does not belong to. It needs no
// authorisation, so onOpen can ask too.
function onSlides_() {
  try {
    SlidesApp.getUi();
    return true;
  } catch ( error ) {
    return false;
  }
}

function ui_() {
  return onSlides_() ? SlidesApp.getUi() : DocumentApp.getUi();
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
// entries of its `slides` block in place of the ones they name.
function strings_() {
  if ( !STRINGS.slides || !onSlides_() ) return STRINGS;
  function merge( base , over ) {
    const out = Object.assign( {} , base );
    Object.keys( over ).forEach( function ( key ) {
      out[ key ] = over[ key ] && typeof over[ key ] === "object" ? merge( base[ key ] || {} , over[ key ] ) : over[ key ];
    } );
    return out;
  }
  return merge( STRINGS , STRINGS.slides );
}
