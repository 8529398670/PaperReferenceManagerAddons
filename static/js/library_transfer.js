// Moving the library to and from Zotero and Mendeley. The export card is on
// the Export screen (export the library, a collection or the open list as
// Zotero RDF with files, RIS for Mendeley, BibTeX or CSL JSON); the import is
// the Zotero and Mendeley panes of the Import screen (a Zotero RDF, BibTeX or
// RIS export in). The server keeps one import per library, so both panes show
// the same controls: #transfer-import moves into the open pane's slot. Each
// loads when it is shown.
//
// Export is a plain download link (GET /api/library/export.zip|bib|ris|json), so
// the browser streams a whole library to disk itself. Import uploads the .zip
// in pieces (POST /api/library/import/file), then asks for a check
// (POST /api/library/import/run, apply false), shows what would change, and
// imports on Import. Both run on the server; GET /api/library/import says how
// they go, and this asks it every second while one runs.
const LibraryTransfer = {
  info: null,
  timer: null,
  // Each import pane: its file label and the files its picker offers.
  PANES: {
    zotero: { label: "zotero.file" , accept: ".zip,.rdf,application/zip" },
    mendeley: { label: "mendeley.file" , accept: ".zip,.bib,.ris,application/zip" },
  },

  init() {
    Dom.get( "zotero-scope" ).addEventListener( "change" , () => this.link() );
    Dom.get( "zotero-format" ).addEventListener( "change" , () => this.link() );
    Dom.onPress( Dom.get( "zotero-check" ) , () => this.upload() );
    Dom.onPress( Dom.get( "zotero-apply" ) , () => this.run( true ) );
    Dom.onPress( Dom.get( "zotero-discard" ) , () => this.discard() );
    window.addEventListener( "nav" , ( event ) => {
      if ( event.detail.screen === "export" ) this.open();
    } );
    window.addEventListener( "import-pane" , ( event ) => {
      if ( this.PANES[ event.detail.pane ] ) {
        this.place( event.detail.pane );
        this.open();
      } else this.stopWatching();
    } );
  },

  async open() {
    try {
      this.info = await Api.request( "/api/library/transfer" );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    this.fillScope();
    Dom.show( Dom.get( "zotero-export" ) , this.info.exportable );
    Dom.show( Dom.get( "zotero-export-off" ) , !this.info.exportable );
    Dom.show( Dom.get( "zotero-import" ) , this.info.importable );
    const off = Dom.get( "zotero-import-off" );
    Dom.text( off , this.info.reason );
    Dom.show( off , !this.info.importable );
    this.link();
    if ( this.info.importable && this.PANES[ ImportPage.pane ] ) {
      const status = await Api.request( "/api/library/import" );
      this.show( status );
      // A check or import still running when the pane was left carries on.
      if ( [ "checking" , "importing" ].includes( status.state ) ) this.watch();
    }
  },

  // The shared import controls into this pane.
  place( pane ) {
    const slot = Dom.all( `[data-transfer-slot="${ pane }"]` )[ 0 ];
    const box = Dom.get( "transfer-import" );
    if ( slot && box.parentNode !== slot ) slot.appendChild( box );
    Dom.text( Dom.get( "zotero-file-label" ) , I18n.get( this.PANES[ pane ].label ) );
    Dom.get( "zotero-file" ).setAttribute( "accept" , this.PANES[ pane ].accept );
  },

  fillScope() {
    const select = Dom.get( "zotero-scope" );
    const byKey = new Map( this.info.collections.map( ( c ) => [ c.key , c ] ) );
    const depth = ( c ) => {
      let n = 0;
      for ( let at = c; at && at.parent && byKey.has( at.parent ) && n < 20; at = byKey.get( at.parent ) ) n += 1;
      return n;
    };
    // Parents first, each followed by its children, as Zotero's pane shows them.
    const ordered = [];
    const place = ( parent ) => {
      this.info.collections.filter( ( c ) => c.parent === parent ).forEach( ( c ) => {
        ordered.push( c );
        place( c.key );
      } );
    };
    place( "" );
    const options = [ Dom.el( "option" , { text: I18n.get( "zotero.scope_library" ) , attrs: { value: "" } } ) ];
    if ( Lists.slug && Lists.slug !== Lists.LIBRARY ) {
      const name = Dom.get( "list-picker" ).selectedOptions[ 0 ]?.textContent || Lists.slug;
      options.push( Dom.el( "option" , { text: I18n.get( "zotero.scope_list" ).replace( "{name}" , () => name ) , attrs: { value: "list:" + Lists.slug } } ) );
    }
    ordered.forEach( ( c ) => {
      const text = "\u2003".repeat( depth( c ) ) + I18n.get( "zotero.scope_collection" ).replace( "{name}" , () => c.name );
      options.push( Dom.el( "option" , { text , attrs: { value: "collection:" + c.key } } ) );
    } );
    Dom.clear( select );
    options.forEach( ( option ) => select.appendChild( option ) );
  },

  // The download link for the scope and format chosen.
  link() {
    const scope = Dom.get( "zotero-scope" ).value;
    const format = Dom.get( "zotero-format" ).value;
    const query = new URLSearchParams();
    if ( scope.startsWith( "collection:" ) ) query.set( "collection" , scope.slice( 11 ) );
    if ( scope.startsWith( "list:" ) ) query.set( "list" , scope.slice( 5 ) );
    const suffix = query.toString() ? "?" + query.toString() : "";
    Dom.get( "zotero-download" ).setAttribute( "href" , "/api/library/export." + format + suffix );
    Dom.text( Dom.get( "zotero-export-help" ) , I18n.get( "zotero.help_" + format ) );
  },

  async upload() {
    const file = Dom.get( "zotero-file" ).files[ 0 ];
    if ( !file ) {
      Dom.text( Dom.get( "zotero-state" ) , I18n.get( "zotero.pick_file" ) );
      return;
    }
    const status = await Api.request( "/api/library/import" );
    const piece = status.chunk_bytes;
    const mb = ( n ) => ( n / 1048576 ).toFixed( 1 );
    Dom.show( Dom.get( "zotero-report" ) , false );
    Dom.show( Dom.get( "zotero-apply" ) , false );
    for ( let offset = 0; offset < file.size; offset += piece ) {
      this.bar( offset / file.size );
      Dom.text( Dom.get( "zotero-state" ) , I18n.get( "zotero.uploading" ).replace( "{done}" , mb( offset ) ).replace( "{total}" , mb( file.size ) ) );
      const body = file.slice( offset , Math.min( offset + piece , file.size ) );
      const response = await fetch( `/api/library/import/file?size=${ file.size }&offset=${ offset }` , {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/octet-stream" , "X-CSRF-Token": Api.csrfToken },
        body,
      } );
      if ( !response.ok ) {
        const answer = await response.json().catch( () => ( {} ) );
        this.show( { state: "failed" , error: answer.error || response.statusText , report: {} } );
        return;
      }
    }
    this.bar( 1 );
    await this.run( false );
  },

  async run( apply ) {
    this.show( await Api.post( "/api/library/import/run" , { apply } ) );
    this.watch();
  },

  async discard() {
    this.show( await Api.post( "/api/library/import/cancel" , {} ) );
  },

  watch() {
    this.stopWatching();
    this.timer = setInterval( async () => {
      let status;
      try {
        status = await Api.request( "/api/library/import" );
      } catch ( error ) {
        return;
      }
      this.show( status );
      if ( ![ "checking" , "importing" ].includes( status.state ) ) {
        this.stopWatching();
        if ( status.state === "done" ) {
          Dom.toast( I18n.get( "zotero.toast_done" ).replace( "{n}" , ( status.report.new || 0 ).toLocaleString() ) , "success" );
        }
      }
    } , 1000 );
  },

  stopWatching() {
    if ( this.timer ) clearInterval( this.timer );
    this.timer = null;
  },

  bar( fraction ) {
    Dom.show( Dom.get( "zotero-progress" ) , true );
    Dom.get( "zotero-progress-bar" ).style.width = Math.round( fraction * 100 ) + "%";
  },

  show( status ) {
    const state = Dom.get( "zotero-state" );
    const running = [ "checking" , "importing" ].includes( status.state );
    let text = "";
    if ( status.state === "failed" ) text = I18n.get( "zotero.failed" ).replace( "{error}" , () => status.error );
    else if ( running ) text = I18n.get( "zotero." + status.state ) + ( status.progress ? " " + status.progress : "" );
    else if ( status.state === "checked" || status.state === "done" ) text = I18n.get( "zotero." + status.state );
    Dom.text( state , text );
    Dom.show( Dom.get( "zotero-progress" ) , running || status.state === "uploading" );
    if ( running ) Dom.get( "zotero-progress-bar" ).classList.add( "progress-bar-striped" , "progress-bar-animated" );
    else Dom.get( "zotero-progress-bar" ).classList.remove( "progress-bar-striped" , "progress-bar-animated" );
    Dom.show( Dom.get( "zotero-apply" ) , status.state === "checked" );
    Dom.show( Dom.get( "zotero-discard" ) , [ "uploading" , "uploaded" , "checked" , "failed" ].includes( status.state ) );
    this.report( status.report || {} );
  },

  report( report ) {
    const list = Dom.get( "zotero-report" );
    Dom.clear( list );
    if ( report.papers == null ) {
      Dom.show( list , false );
      return;
    }
    const line = ( key , n , extra ) => {
      if ( !n ) return;
      let text = I18n.get( "zotero." + key ).replace( "{n}" , Number( n ).toLocaleString() );
      if ( extra ) Object.entries( extra ).forEach( ( [ k , v ] ) => { text = text.replace( "{" + k + "}" , () => v ); } );
      list.appendChild( Dom.el( "li" , { text } ) );
    };
    line( "report_papers" , report.papers || "0" );
    line( "report_new" , report.new );
    line( "report_updated" , report.updated );
    line( "report_unchanged" , report.unchanged );
    line( "report_notes" , report.notes_new );
    line( "report_files" , report.files_new , { mb: ( ( report.bytes_new || 0 ) / 1048576 ).toFixed( 1 ) } );
    line( "report_links" , report.links_new );
    line( "report_collections" , report.collections_new );
    line( "report_missing" , ( report.missing_files || [] ).length );
    ( report.skipped || [] ).slice( 0 , 20 ).forEach( ( what ) => list.appendChild( Dom.el( "li" , { text: I18n.get( "zotero.report_skipped" ).replace( "{what}" , () => what ) } ) ) );
    Dom.show( list , true );
  },
};
