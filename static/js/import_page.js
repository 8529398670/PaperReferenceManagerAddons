// The Import screen (/import): everything that brings papers in, one pane per
// way in, picked by pills that are real links (/import/pdf, /import/urls,
// /import/zotero, /import/mendeley, /import/research-log, /import/missing-pdfs). The path is the only state, so Back,
// reload and a pasted link open the same pane; /import alone is the PDFs pane.
//
// The panes' own code lives elsewhere: the Zotero and Mendeley panes in library_transfer.js,
// the Research log pane in research_log.js, the Missing PDFs pane in missing_pdfs.js. This file only shows the pane the
// path names, and says so: ImportPage.pane is the open pane's name, and a
// "import-pane" event ({detail: {pane}}) is sent on window whenever it
// changes, and on every visit to the screen (detail.entered is true then); on leaving
// the screen it says pane "".
const ImportPage = {
  panes: [ "pdf" , "urls" , "zotero" , "mendeley" , "research-log" , "missing-pdfs" ],
  fallback: "pdf",
  pane: "",

  init() {
    Dom.show( Dom.get( "import-panel" ) , true );
    window.addEventListener( "nav" , ( event ) => {
      if ( event.detail.screen === "import" ) this.apply( event.detail.route );
      else if ( this.pane !== "" ) {
        // Left the screen: pane is "" until it is opened again.
        this.pane = "";
        window.dispatchEvent( new CustomEvent( "import-pane" , { detail: { pane: "" , entered: false } } ) );
      }
    } );
  },

  // route is "import" or "import/<pane>" (Nav.route()).
  apply( route ) {
    const named = String( route || "" ).split( "/" )[ 1 ] || "";
    const pane = this.panes.includes( named ) ? named : this.fallback;
    // Nothing named (or a pane that does not exist): the address says which one shows.
    if ( named !== pane ) Nav.replace( "/import/" + pane );
    Dom.all( "[data-import-pane]" , Dom.get( "import-panel" ) ).forEach( ( node ) => {
      Dom.show( node , node.getAttribute( "data-import-pane" ) === pane );
    } );
    Dom.all( "[data-import-pill]" , Dom.get( "import-panel" ) ).forEach( ( pill ) => {
      const active = pill.getAttribute( "data-import-pill" ) === pane;
      pill.classList.toggle( "active" , active );
      if ( active ) pill.setAttribute( "aria-current" , "page" );
      else pill.removeAttribute( "aria-current" );
    } );
    const entered = this.pane === "";
    const changed = pane !== this.pane;
    this.pane = pane;
    if ( changed ) window.dispatchEvent( new CustomEvent( "import-pane" , { detail: { pane , entered } } ) );
  },
};
