// A PDF for a paper already in the library, from the Lists screen: drop the
// file onto the paper's row, or pick it with "Upload PDF…" in the row's
// options menu (paper_menu.js). Also "Merge" for selected rows that are the
// same paper saved twice.
//
// The file goes in as the browser extension's do: an attachment item under
// the paper (POST /api/ingest/items), then the file in pieces (POST
// /api/ingest/file), into the library this person reads. The row shows its
// PDF once the library has read it back, seconds later.
const PdfUpload = {
  lists: null,
  KEY_CHARS: "23456789ABCDEFGHIJKLMNPQRSTUVWXYZ",
  busy: false,

  init( lists ) {
    this.lists = lists;
    const panel = Dom.get( "lists-panel" );
    const isFile = ( event ) => Array.from( ( event.dataTransfer && event.dataTransfer.types ) || [] ).includes( "Files" );
    const rowOf = ( event ) => event.target.closest && event.target.closest( "#list-rows .board-row[data-key]" );
    const clear = () => Dom.all( ".pdf-drop-target" ).forEach( ( row ) => row.classList.remove( "pdf-drop-target" ) );
    // Capture, so the rows' own drag-to-reorder never sees a file.
    panel.addEventListener( "dragover" , ( event ) => {
      if ( !isFile( event ) ) return;
      const row = rowOf( event );
      const key = row && row.getAttribute( "data-key" );
      event.stopPropagation();
      if ( !row || !this.allowed( key ) ) {
        event.dataTransfer.dropEffect = "none";
        clear();
        return;
      }
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
      if ( !row.classList.contains( "pdf-drop-target" ) ) {
        clear();
        row.classList.add( "pdf-drop-target" );
      }
    } , true );
    panel.addEventListener( "dragleave" , ( event ) => {
      if ( isFile( event ) && !panel.contains( event.relatedTarget ) ) clear();
    } , true );
    panel.addEventListener( "drop" , ( event ) => {
      if ( !isFile( event ) ) return;
      event.stopPropagation();
      clear();
      const row = rowOf( event );
      const key = row && row.getAttribute( "data-key" );
      if ( !row || !this.allowed( key ) ) return;
      event.preventDefault();
      const files = Array.from( event.dataTransfer.files || [] );
      if ( files.length ) this.upload( key , files[ 0 ] );
    } , true );
    // A file dropped beside the rows must not open in the tab.
    window.addEventListener( "dragover" , ( event ) => {
      if ( isFile( event ) && panel.contains( event.target ) ) event.preventDefault();
    } );
  },

  // Whether a row's paper can take a PDF: in the library, and this page may write.
  allowed( key ) {
    if ( !key || document.documentElement.hasAttribute( "data-view-only" ) ) return false;
    const papers = ( this.lists.view && this.lists.view.papers ) || {};
    return ( papers[ key ] || {} ).in_library !== false;
  },

  // "Upload PDF…": the file picker.
  pick( key ) {
    const input = Dom.el( "input" , { attrs: { type: "file" , accept: "application/pdf,.pdf" } } );
    input.addEventListener( "change" , () => {
      const file = input.files && input.files[ 0 ];
      if ( file ) this.upload( key , file );
    } );
    input.click();
  },

  newKey() {
    const bytes = new Uint8Array( 8 );
    crypto.getRandomValues( bytes );
    return Array.from( bytes , ( b ) => this.KEY_CHARS[ b % this.KEY_CHARS.length ] ).join( "" );
  },

  async isPdf( file ) {
    const head = new Uint8Array( await file.slice( 0 , 1024 ).arrayBuffer() );
    return String.fromCharCode.apply( null , head ).trimStart().startsWith( "%PDF-" );
  },

  async upload( key , file ) {
    if ( this.busy ) {
      Dom.toast( I18n.get( "lists.pdf_busy" ) , "error" );
      return;
    }
    const item = this.lists.items.get( key ) || {};
    const title = item.title || key;
    if ( !( await this.isPdf( file ) ) ) {
      Dom.toast( I18n.get( "lists.pdf_not_pdf" ).replace( "{name}" , () => file.name ) , "error" );
      return;
    }
    this.busy = true;
    Dom.toast( I18n.get( "lists.pdf_sending" ).replace( "{title}" , () => title ) );
    try {
      const target = await Api.request( "/api/ingest/target" );
      if ( !target.writable ) throw new Error( target.reason );
      const paper = ( await Api.request( "/api/paper?key=" + encodeURIComponent( key ) ) ).paper || {};
      if ( !paper.zkey ) throw new Error( I18n.get( "lists.pdf_no_zkey" ) );
      const attach = this.newKey();
      const filename = ( file.name || "paper.pdf" ).replace( /[\/\\]/g , "_" );
      const now = new Date().toISOString().replace( /\.\d{3}Z$/ , "Z" );
      await Api.post( "/api/ingest/items" , { items: [ { key: attach , data: {
        key: attach, itemType: "attachment", parentItem: paper.zkey, linkMode: "imported_file",
        title: "Full Text PDF", contentType: "application/pdf", filename: filename,
        tags: [], relations: {}, dateAdded: now, dateModified: now,
      } } ] } );
      const piece = target.chunk_bytes || 4 * 1024 * 1024;
      const mtime = String( file.lastModified || Date.now() );
      for ( let offset = 0; offset < file.size; offset += piece ) {
        const query = new URLSearchParams( { key: attach , filename , size: String( file.size ) , offset: String( offset ) , mtime } );
        const response = await fetch( "/api/ingest/file?" + query.toString() , {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/octet-stream" , "X-CSRF-Token": Api.csrfToken },
          body: file.slice( offset , Math.min( offset + piece , file.size ) ),
        } );
        if ( !response.ok ) {
          const answer = await response.json().catch( () => ( {} ) );
          throw new Error( answer.error || response.statusText );
        }
      }
      Dom.toast( I18n.get( "lists.pdf_sent" ).replace( "{title}" , () => title ) , "success" );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    } finally {
      this.busy = false;
    }
  },

  // "Merge": the selected rows are one paper saved more than once.
  async merge( keys ) {
    const question = I18n.get( "lists.merge_confirm" ).replace( "{count}" , keys.length.toLocaleString() );
    if ( !( await Dom.confirm( question ) ) ) return;
    try {
      const answer = await Api.post( "/api/library/merge" , { keys } );
      const kept = ( this.lists.items.get( answer.kept ) || {} ).title || answer.kept;
      Dom.toast( I18n.get( "lists.merge_done" ).replace( "{count}" , String( answer.merged.length + 1 ) ).replace( "{title}" , () => kept ) , "success" );
      if ( typeof ListTools !== "undefined" && ListTools.clearSelection ) ListTools.clearSelection();
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },
};
