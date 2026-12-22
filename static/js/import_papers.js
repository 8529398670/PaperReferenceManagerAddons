// The Import screen's PDFs and URLs panes (/import/pdf, /import/urls): each
// PDF dropped or URL pasted becomes a paper in your library, with its PDF
// where one can be had (app/imports/, app/routes/imports.py).
//
// PDFs go up in pieces (POST /api/import/pdf); URLs in one request (POST
// /api/import/urls). Either way the server does the work in the background,
// one job a person, and this asks GET /api/import how each row is going every
// second and a half while it runs. Both panes share the one results table.
// Papers always land in the library; the lists ticked in "Also add to" get
// them too, once each is in (the server does it: lists, on the request).
const ImportPapers = {
  status: null,
  lists: [],
  chosen: new Set(),
  timer: null,
  writable: true,
  sending: false,
  PANES: [ "pdf" , "urls" ],
  STATE_TONES: { queued: "light" , working: "primary" , added: "success" , metadata: "info" , exists: "secondary" , login: "warning" , failed: "danger" , cancelled: "secondary" },
  VIA_KEYS: { "arXiv": "via_arxiv" , "open access": "via_oa" , "proxy": "via_proxy" , "publisher": "via_publisher" , "upload": "via_upload" },

  init( me ) {
    this.me = me;
    const input = Dom.get( "import-pdf-file" );
    input.addEventListener( "change" , () => {
      const files = Array.from( input.files || [] );
      input.value = "";
      this.sendFiles( files );
    } );
    const drop = Dom.get( "import-drop" );
    [ "dragenter" , "dragover" ].forEach( ( name ) => drop.addEventListener( name , ( event ) => {
      event.preventDefault();
      drop.classList.add( "is-over" );
    } ) );
    [ "dragleave" , "drop" ].forEach( ( name ) => drop.addEventListener( name , ( event ) => {
      event.preventDefault();
      drop.classList.remove( "is-over" );
    } ) );
    drop.addEventListener( "drop" , ( event ) => this.sendFiles( Array.from( ( event.dataTransfer && event.dataTransfer.files ) || [] ) ) );
    Dom.onSubmit( Dom.get( "import-urls-form" ) , ( event ) => {
      event.preventDefault();
      return this.sendUrls();
    } );
    Dom.onPress( Dom.get( "import-retry" ) , () => this.act( "/api/import/retry" ) );
    Dom.onPress( Dom.get( "import-cancel" ) , () => this.act( "/api/import/cancel" ) );
    Dom.onPress( Dom.get( "import-clear" ) , () => this.act( "/api/import/clear" ) );
    this.table = new DataTable( {
      name: "import",
      holder: Dom.get( "import-results" ),
      menu: null,
      columns: this.columns(),
    } );
    window.addEventListener( "import-pane" , ( event ) => {
      if ( this.PANES.includes( event.detail.pane ) ) this.open();
      else {
        this.stopWatching();
        this.place();
      }
    } );
  },

  mine() {
    return this.PANES.includes( ImportPage.pane );
  },

  async open() {
    this.place();
    try {
      const target = await Api.request( "/api/ingest/target" );
      this.writable = target.writable;
      const off = Dom.get( "import-target-off" );
      Dom.text( off , target.writable ? "" : I18n.get( "import_papers.target_off" ).replace( "{reason}" , () => target.reason ) );
      this.place();
      this.loadLists();
      this.show( await Api.request( "/api/import" ) );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    if ( this.status && this.status.running ) this.watch();
  },

  // What shows outside the panes themselves: the "nowhere to add papers"
  // note and the results, on the PDFs and URLs panes only.
  place() {
    const mine = this.mine();
    Dom.show( Dom.get( "import-target-off" ) , mine && !this.writable );
    Dom.show( Dom.get( "import-lists" ) , mine && this.writable );
    Dom.get( "import-urls-go" ).disabled = !this.writable;
    Dom.get( "import-pdf-file" ).disabled = !this.writable;
    Dom.get( "import-drop" ).classList.toggle( "is-off" , !this.writable );
    Dom.show( Dom.get( "import-results-card" ) , mine && !!this.status && this.status.rows.length > 0 );
  },

  // -- which lists ----------------------------------------------------------------

  // The lists a paper can be put on: not scratch lists, not view-only ones.
  // A ticked list that has gone since is dropped.
  async loadLists() {
    try {
      const answer = await Api.request( "/api/lists?limit=1000" );
      this.lists = ( answer.lists || [] ).filter( ( list ) => list.kind !== "scratch" && !list.locked );
    } catch ( error ) {
      this.lists = [];
    }
    const known = new Set( this.lists.map( ( list ) => list.slug ) );
    this.chosen.forEach( ( slug ) => { if ( !known.has( slug ) ) this.chosen.delete( slug ); } );
    this.drawLists();
  },

  drawLists() {
    const menu = Dom.get( "import-lists-menu" );
    if ( !this.lists.length ) {
      menu.replaceChildren( Dom.el( "li" , { children: [ Dom.el( "span" , { class: "dropdown-item-text small text-body-secondary" , text: I18n.get( "import_papers.lists_empty" ) } ) ] } ) );
    } else {
      menu.replaceChildren( ...this.lists.map( ( list ) => {
        const id = "import-list-" + list.slug;
        const box = Dom.el( "input" , { class: "form-check-input" , attrs: { type: "checkbox" , id } } );
        box.checked = this.chosen.has( list.slug );
        box.addEventListener( "change" , () => {
          if ( box.checked ) this.chosen.add( list.slug );
          else this.chosen.delete( list.slug );
          this.labelLists();
        } );
        return Dom.el( "li" , { children: [ Dom.el( "div" , { class: "dropdown-item form-check mb-0 ps-5" , children: [
          box, Dom.el( "label" , { class: "form-check-label w-100" , text: list.name , attrs: { for: id } } ),
        ] } ) ] } );
      } ) );
    }
    this.labelLists();
  },

  labelLists() {
    const picked = this.lists.filter( ( list ) => this.chosen.has( list.slug ) );
    const text = picked.length === 0 ? I18n.get( "import_papers.lists_none" )
      : picked.length === 1 ? I18n.get( "import_papers.lists_one" ).replace( "{name}" , () => picked[ 0 ].name )
        : I18n.get( "import_papers.lists_some" ).replace( "{count}" , String( picked.length ) );
    Dom.text( Dom.get( "import-lists-chosen" ) , text );
  },

  chosenSlugs() {
    return this.lists.filter( ( list ) => this.chosen.has( list.slug ) ).map( ( list ) => list.slug );
  },

  // -- sending ----------------------------------------------------------------

  async sendUrls() {
    const box = Dom.get( "import-urls-text" );
    if ( !box.value.trim() ) {
      Dom.toast( I18n.get( "import_papers.urls_nothing" ) , "error" );
      return;
    }
    try {
      this.show( await Api.post( "/api/import/urls" , { text: box.value , lists: this.chosenSlugs() } ) );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    box.value = "";
    this.watch();
  },

  uploadId() {
    const bytes = new Uint8Array( 12 );
    crypto.getRandomValues( bytes );
    return Array.from( bytes , ( b ) => b.toString( 16 ).padStart( 2 , "0" ) ).join( "" );
  },

  async sendFiles( files ) {
    if ( this.sending || !this.writable ) return;
    const pdfs = files.filter( ( file ) => /\.pdf$/i.test( file.name ) || file.type === "application/pdf" );
    if ( !pdfs.length ) {
      Dom.toast( I18n.get( "import_papers.pdf_none" ) , "error" );
      return;
    }
    const state = Dom.get( "import-pdf-state" );
    const piece = ( this.status && this.status.chunk_bytes ) || 4 * 1024 * 1024;
    const lists = this.chosenSlugs().join( "," );
    this.sending = true;
    try {
      for ( let index = 0; index < pdfs.length; index += 1 ) {
        const file = pdfs[ index ];
        Dom.text( state , I18n.get( "import_papers.pdf_sending" ).replace( "{name}" , () => file.name )
          .replace( "{n}" , String( index + 1 ) ).replace( "{total}" , String( pdfs.length ) ) );
        const upload = this.uploadId();
        for ( let offset = 0; offset < file.size; offset += piece ) {
          const query = new URLSearchParams( { upload , filename: file.name , size: String( file.size ) , offset: String( offset ) } );
          if ( lists ) query.set( "lists" , lists );
          const response = await fetch( "/api/import/pdf?" + query.toString() , {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/octet-stream" , "X-CSRF-Token": Api.csrfToken },
            body: file.slice( offset , Math.min( offset + piece , file.size ) ),
          } );
          if ( !response.ok ) {
            const answer = await response.json().catch( () => ( {} ) );
            Dom.toast( file.name + ": " + ( answer.error || response.statusText ) , "error" );
            break;
          }
        }
        // The rows appear as each file lands, not only at the end.
        this.show( await Api.request( "/api/import" ) );
        this.watch();
      }
      Dom.text( state , "" );
    } catch ( error ) {
      Dom.text( state , "" );
      Dom.toast( error.message , "error" );
    } finally {
      this.sending = false;
    }
  },

  async act( path ) {
    try {
      this.show( await Api.post( path , {} ) );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    if ( this.status.running ) this.watch();
  },

  // -- watching -----------------------------------------------------------------

  watch() {
    if ( this.timer ) return;
    this.timer = window.setInterval( async () => {
      if ( !this.mine() ) {
        this.stopWatching();
        return;
      }
      try {
        this.show( await Api.request( "/api/import" ) );
      } catch ( error ) {
        this.stopWatching();
        return;
      }
      if ( !this.status.running ) this.stopWatching();
    } , 1500 );
  },

  stopWatching() {
    if ( this.timer ) window.clearInterval( this.timer );
    this.timer = null;
  },

  // -- drawing --------------------------------------------------------------------

  show( status ) {
    this.status = status;
    const counts = status.counts || {};
    const count = ( name ) => counts[ name ] || 0;
    const waiting = count( "queued" ) + count( "working" );
    const parts = [];
    [ "added" , "metadata" , "exists" , "login" , "failed" ].forEach( ( name ) => {
      if ( count( name ) ) parts.push( I18n.get( "import_papers.count_" + name ).replace( "{n}" , count( name ).toLocaleString() ) );
    } );
    if ( waiting ) parts.unshift( I18n.get( "import_papers.count_waiting" ).replace( "{n}" , waiting.toLocaleString() ) );
    Dom.text( Dom.get( "import-summary" ) , parts.join( " · " ) );
    Dom.show( Dom.get( "import-cancel" ) , status.running );
    Dom.show( Dom.get( "import-retry" ) , !status.running && ( count( "login" ) + count( "failed" ) ) > 0 );
    Dom.show( Dom.get( "import-clear" ) , !status.running && status.rows.length > 0 );
    this.proxyLine( status );
    this.place();
    // Newest first: what was just sent is at the top.
    this.table.rows( status.rows.slice().reverse() );
  },

  proxyLine( status ) {
    const line = Dom.get( "import-proxy-state" );
    const ended = status.proxy_state === "ended";
    Dom.clear( line );
    line.classList.toggle( "text-warning-emphasis" , ended );
    line.appendChild( document.createTextNode( I18n.get( ended ? "import_papers.proxy_ended" : status.proxy ? "import_papers.proxy_on" : "import_papers.proxy_off" ) + " " ) );
    if ( status.waiting ) line.appendChild( document.createTextNode( I18n.get( "import_papers.proxy_waiting" ).replace( "{n}" , status.waiting.toLocaleString() ) + " " ) );
    line.appendChild( Dom.el( "a" , { text: I18n.get( "import_papers.proxy_link" ) , attrs: { href: "/account/proxy" } } ) );
  },

  columns() {
    return [
      { id: "state" , label: "import_papers.col_state" , sort: true , width: 9 , value: ( r ) => r.state , cell: ( r ) => (
        Dom.badge( I18n.get( "import_papers.state_" + r.state ) , this.STATE_TONES[ r.state ] || "secondary" )
      ) },
      { id: "title" , label: "table.col_title" , sort: true , firstDesc: false , flex: true , lock: true , width: 22 , value: ( r ) => r.title || r.input , cell: ( r ) => {
        const text = r.title || r.input;
        return r.key
          ? Dom.el( "a" , { class: "paper-title" , text , attrs: { href: "/paper/" + encodeURIComponent( r.key ) } } )
          : Dom.el( "span" , { class: "paper-title" , text } );
      } },
      { id: "doi" , label: "import_papers.col_doi" , sort: true , width: 12 , cellClass: "small text-break" , cell: ( r ) => (
        r.doi ? Dom.el( "a" , { text: r.doi , attrs: { href: "https://doi.org/" + r.doi , target: "_blank" , rel: "noopener" } } ) : ""
      ) },
      { id: "via" , label: "import_papers.col_via" , sort: true , width: 8 , cellClass: "small" , cell: ( r ) => (
        this.VIA_KEYS[ r.via ] ? I18n.get( "import_papers." + this.VIA_KEYS[ r.via ] ) : ""
      ) },
      { id: "input" , label: "import_papers.col_input" , width: 16 , cellClass: "small text-break text-body-secondary" , cell: ( r ) => (
        /^https?:\/\//i.test( r.input )
          ? Dom.el( "a" , { text: r.input , attrs: { href: r.input , target: "_blank" , rel: "noopener noreferrer" } } )
          : r.input
      ) },
      { id: "message" , label: "import_papers.col_message" , width: 16 , cellClass: "small text-body-secondary" },
    ];
  },
};
