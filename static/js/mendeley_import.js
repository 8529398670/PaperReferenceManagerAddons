// The Mendeley import screen (/mendeley-import): what an import would do,
// worked out with nothing written (GET /api/account/mendeley/preview), and
// the choices that decide what it does (POST /api/account/mendeley/import):
//
//   - which papers: all, only those already in the library (they get their
//     empty fields filled, and Mendeley's notes, PDFs and highlights), or
//     only those not in it yet, only papers added to Mendeley from now on
//     (none of the ones listed here), or none at all;
//   - where each Mendeley folder goes: a collection already here, a new one,
//     or nowhere;
//   - a tick per paper (Select all / Deselect all act on the rows shown);
//   - whether later changes come by themselves every hour, by the same choices.
//
// A paper left unticked stays left out in later syncs too, until it is ticked
// here and imported again.
//
// Two more tabs belong to two-way sync (Mendeley 3): First push, what the
// first push to Mendeley would do (GET /api/account/mendeley/push-preview),
// a tick per paper that would be created there, approved with
// POST /api/account/mendeley/push-approve; and Conflicts, the papers edited on
// both sides, a choice per field (GET .../conflicts, POST .../resolve).
const MendeleyImport = {
  rows: [],
  folders: [],
  collections: [],
  ticked: new Set(),
  kinds: new Set(),
  loaded: false,
  kindNames: [ "new" , "existing" , "mendeley" , "duplicate" , "deleted" ],
  tab: "import",
  partsShown: false,
  pushRows: [],
  pushTicked: new Set(),
  pushReady: false,

  init( me ) {
    const panel = Dom.get( "mendeley-import-panel" );
    if ( !panel || me.role === "viewer" ) return;
    Dom.show( panel , true );
    Dom.typed( Dom.get( "mi-search" ) , () => this.draw() , 200 );
    Dom.all( 'input[name="mi-papers"]' ).forEach( ( radio ) => radio.addEventListener( "change" , () => this.setMode( radio.value ) ) );
    Dom.all( 'input[name="mi-ticked"]' ).forEach( ( radio ) => radio.addEventListener( "change" , () => this.draw() ) );
    Dom.onPress( Dom.get( "mi-select-all" ) , () => this.tickShown( true ) );
    Dom.onPress( Dom.get( "mi-select-none" ) , () => this.tickShown( false ) );
    Dom.onPress( Dom.get( "mi-import" ) , () => this.submit() );
    Dom.onPress( Dom.get( "mi-again" ) , () => this.again() );
    Dom.onPress( Dom.get( "mi-start" ) , () => this.again() );
    Dom.all( "[data-mi-tab]" ).forEach( ( button ) => button.addEventListener( "click" , () => this.setTab( button.getAttribute( "data-mi-tab" ) ) ) );
    Dom.typed( Dom.get( "mp-search" ) , () => this.drawPush() , 200 );
    Dom.onPress( Dom.get( "mp-select-all" ) , () => this.tickPush( true ) );
    Dom.onPress( Dom.get( "mp-select-none" ) , () => this.tickPush( false ) );
    Dom.onPress( Dom.get( "mp-approve" ) , () => this.approve() );
    Dom.onPress( Dom.get( "mp-again" ) , () => this.pushAgain() );
    this.pushTable = new DataTable( {
      name: "mendeley-push",
      holder: Dom.get( "mp-table" ),
      menu: Dom.get( "mp-columns" ),
      columns: this.pushColumns(),
      sort: [ { col: "title" , desc: false } ],
      rowClass: ( row ) => this.pushSelectable( row ) ? "" : "text-body-tertiary",
    } );
    this.drawKinds();
    this.table = new DataTable( {
      name: "mendeley-import",
      holder: Dom.get( "mi-table" ),
      menu: Dom.get( "mi-columns" ),
      columns: this.columns(),
      sort: [ { col: "title" , desc: false } ],
      rowClass: ( row ) => this.selectable( row ) ? "" : "text-body-tertiary",
    } );
    this.paintFilter = DataTable.filters( Dom.get( "mi-filter" ) ,
      () => this.kinds.size + ( this.tickedFilter() ? 1 : 0 ),
      () => {
        this.kinds.clear();
        Dom.all( "[data-mi-kind]" ).forEach( ( box ) => { box.checked = false; } );
        Dom.get( "mi-ticked-any" ).checked = true;
        this.draw();
      } );
    window.addEventListener( "nav" , () => {
      if ( Nav.current() === "mendeley-import" ) {
        // The Account screen's links name the tab they want.
        const want = sessionStorage.getItem( "mendeley-import-tab" );
        sessionStorage.removeItem( "mendeley-import-tab" );
        if ( want ) this.setTab( want );
        else this.load();
      } else clearTimeout( this.timer );
    } );
  },

  // -- loading --------------------------------------------------------------

  async load() {
    clearTimeout( this.timer );
    let state;
    try {
      state = await Api.request( "/api/account/mendeley" );
    } catch ( error ) {
      this.status( error.message );
      return;
    }
    this.state = state;
    if ( !state.connected ) {
      this.status( I18n.get( "mendeley_import.not_connected" ) );
      this.showParts( false );
      return;
    }
    this.countConflicts( state.conflict_count );
    if ( state.running ) {
      const key = state.running_kind === "preview" ? "mendeley_import.previewing"
        : state.running_kind === "push_preview" ? "account.mendeley_push_previewing" : "mendeley_import.syncing";
      this.status( I18n.get( key ).replace( "{step}" , () => state.running ) );
      this.showParts( false );
      this.timer = setTimeout( () => this.load() , 2000 );
      return;
    }
    if ( this.tab === "push" ) {
      await this.loadPush( state );
      return;
    }
    if ( this.tab === "conflicts" ) {
      await this.loadConflicts();
      return;
    }
    if ( !state.preview_at ) {
      this.status( I18n.get( "mendeley_import.no_preview" ) );
      this.showParts( false );
      Dom.show( Dom.get( "mi-start" ) , true );
      return;
    }
    let preview;
    try {
      preview = await Api.request( "/api/account/mendeley/preview" );
    } catch ( error ) {
      this.status( error.message );
      return;
    }
    if ( !preview.ok ) {
      this.status( I18n.get( "mendeley_import.preview_failed" ).replace( "{error}" , () => preview.error ) );
      this.showParts( false );
      Dom.show( Dom.get( "mi-start" ) , true );
      return;
    }
    this.take( preview );
  },

  take( preview ) {
    this.loaded = true;
    this.preview = preview;
    this.rows = preview.rows || [];
    this.folders = preview.folders || [];
    this.collections = preview.collections || [];
    this.folderNames = new Map( this.folders.map( ( folder ) => [ folder.id , folder.name ] ) );
    this.mode = preview.papers || "all";
    const left = new Set( preview.unticked || [] );
    this.ticked = new Set( this.rows.filter( ( row ) => this.selectable( row ) && !left.has( row.id ) ).map( ( row ) => row.id ) );
    Dom.get( "mi-papers-" + this.mode ).checked = true;
    Dom.get( "mi-auto" ).checked = Boolean( preview.auto );
    this.status( I18n.get( "mendeley_import.preview_from" ).replace( "{when}" , () => Dom.ago( new Date( preview.at * 1000 ) ) )
      + ( preview.approved ? " " + I18n.get( "mendeley_import.approved_note" ) : "" ) );
    this.showParts( true );
    this.drawFolders();
    this.draw();
  },

  status( text ) {
    const ids = { import: "mi-status" , push: "mp-status" , conflicts: "mc-status" };
    Dom.text( Dom.get( ids[ this.tab ] ) , text );
  },

  showParts( shown ) {
    this.partsShown = shown;
    this.layout();
    Dom.show( Dom.get( "mi-start" ) , false );
  },

  // What each tab shows. The import tab's parts come and go with showParts;
  // the push tab's with pushReady (a preview to look at).
  layout() {
    const onImport = this.tab === "import";
    const shown = this.partsShown && onImport;
    Dom.show( Dom.get( "mi-head-card" ) , onImport );
    [ "mi-controls" , "mi-folders-card" , "mi-papers-card" ].forEach( ( id ) => Dom.show( Dom.get( id ) , shown ) );
    // With no papers coming, folders have nothing to file.
    Dom.show( Dom.get( "mi-folders-card" ) , shown && this.folders.length > 0 && this.mode !== "none" );
    Dom.show( Dom.get( "mp-head-card" ) , this.tab === "push" );
    Dom.show( Dom.get( "mp-papers-card" ) , this.tab === "push" && this.pushReady );
    Dom.show( Dom.get( "mc-card" ) , this.tab === "conflicts" );
  },

  setTab( name ) {
    this.tab = [ "import" , "push" , "conflicts" ].includes( name ) ? name : "import";
    Dom.all( "[data-mi-tab]" ).forEach( ( button ) => button.classList.toggle( "active" , button.getAttribute( "data-mi-tab" ) === this.tab ) );
    this.layout();
    this.load();
  },

  async again() {
    try {
      await Api.post( "/api/account/mendeley/preview" , {} );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    this.showParts( false );
    this.timer = setTimeout( () => this.load() , 800 );
  },

  // -- which rows can be ticked --------------------------------------------

  // Whether an import would do anything to the paper.
  hasWork( row ) {
    if ( row.action === "add" || row.action === "fill" ) return true;
    return row.action === "same" && ( row.notes + row.pdfs + row.highlights + row.filed ) > 0;
  },

  // Out by the choice of papers (the one made, or mode).
  outByMode( row , mode = this.mode ) {
    if ( mode === "have" ) return row.kind === "new";
    if ( mode === "missing" ) return row.kind === "existing";
    if ( mode === "none" ) return true;
    // Future: from the time that choice was first imported, else from now (so every row listed is out).
    if ( mode === "future" ) return !this.preview.future_since || ( row.created || "0" ) < this.preview.future_since;
    return false;
  },

  selectable( row ) {
    return ( row.kind === "new" || row.kind === "existing" || row.kind === "mendeley" ) && this.hasWork( row ) && !this.outByMode( row );
  },

  // Rows the new choice lets in come ticked; the ones it shuts out are unticked.
  setMode( mode ) {
    const before = this.mode;
    this.mode = mode;
    this.rows.forEach( ( row ) => {
      if ( !this.selectable( row ) ) this.ticked.delete( row.id );
      else if ( this.outByMode( row , before ) ) this.ticked.add( row.id );
    } );
    this.showParts( true );
    this.draw();
  },

  tickShown( on ) {
    this.shown().forEach( ( row ) => {
      if ( !this.selectable( row ) ) return;
      if ( on ) this.ticked.add( row.id );
      else this.ticked.delete( row.id );
    } );
    this.draw();
  },

  // -- filtering ------------------------------------------------------------

  drawKinds() {
    const holder = Dom.get( "mi-kinds" );
    Dom.clear( holder );
    this.kindNames.forEach( ( name ) => {
      const id = "mi-kind-" + name;
      const box = Dom.el( "input" , { class: "form-check-input" , attrs: { type: "checkbox" , id: id , "data-mi-kind": name } } );
      box.addEventListener( "change" , () => {
        if ( box.checked ) this.kinds.add( name );
        else this.kinds.delete( name );
        this.draw();
      } );
      holder.appendChild( Dom.el( "div" , { class: "form-check" , children: [ box ,
        Dom.el( "label" , { class: "form-check-label" , attrs: { for: id } , text: I18n.get( "mendeley_import.kind_" + name ) } ) ] } ) );
    } );
  },

  tickedFilter() {
    const picked = document.querySelector( 'input[name="mi-ticked"]:checked' );
    return picked ? picked.value : "";
  },

  shown() {
    const words = Dom.get( "mi-search" ).value.trim().toLowerCase().split( /\s+/ ).filter( Boolean );
    const ticked = this.tickedFilter();
    return this.rows.filter( ( row ) => {
      if ( this.kinds.size && !this.kinds.has( row.kind ) ) return false;
      if ( ticked === "yes" && !this.ticked.has( row.id ) ) return false;
      if ( ticked === "no" && ( this.ticked.has( row.id ) || !this.selectable( row ) ) ) return false;
      if ( !words.length ) return true;
      const text = [ row.title , row.authors , row.year , row.matched ,
        row.folders.map( ( id ) => this.folderNames.get( id ) || "" ).join( " " ) ].join( " " ).toLowerCase();
      return words.every( ( word ) => text.includes( word ) );
    } );
  },

  draw() {
    if ( !this.loaded ) return;
    const shown = this.shown();
    this.table.rows( shown , false );
    this.paintFilter();
    this.shownCount = shown.length;
    this.summarize();
  },

  paintCount() {
    const selectable = this.rows.filter( ( row ) => this.selectable( row ) ).length;
    Dom.text( Dom.get( "mi-count" ) , I18n.get( "mendeley_import.count" )
      .replace( "{ticked}" , () => this.ticked.size.toLocaleString() )
      .replace( "{selectable}" , () => selectable.toLocaleString() )
      .replace( "{shown}" , () => ( this.shownCount || 0 ).toLocaleString() )
      .replace( "{total}" , () => this.rows.length.toLocaleString() ) );
  },

  summarize() {
    this.paintCount();
    let add = 0;
    let fill = 0;
    this.rows.forEach( ( row ) => {
      if ( !this.ticked.has( row.id ) ) return;
      if ( row.action === "add" ) add += 1;
      else fill += 1;
    } );
    const made = this.mode === "none" ? 0 : Dom.all( "[data-mi-folder]" ).filter( ( select ) => select.value === "new" ).length;
    let text = I18n.get( "mendeley_import.summary" )
      .replace( "{add}" , () => add.toLocaleString() )
      .replace( "{fill}" , () => fill.toLocaleString() )
      .replace( "{collections}" , () => made.toLocaleString() );
    if ( this.mode === "none" ) text = I18n.get( "mendeley_import.summary_none" );
    else if ( this.mode === "future" && add + fill === 0 ) text = I18n.get( "mendeley_import.summary_future" );
    Dom.text( Dom.get( "mi-summary" ) , text );
    // Future and None are worth saving even when nothing comes now.
    Dom.get( "mi-import" ).disabled = add + fill === 0 && !this.preview.approved && this.mode !== "future" && this.mode !== "none";
  },

  // -- folders --------------------------------------------------------------

  drawFolders() {
    const body = Dom.get( "mi-folders" );
    Dom.clear( body );
    const children = new Map();
    this.folders.forEach( ( folder ) => {
      const parent = folder.parent || "";
      if ( !children.has( parent ) ) children.set( parent , [] );
      children.get( parent ).push( folder );
    } );
    const byName = ( a , b ) => a.name.localeCompare( b.name );
    const walk = ( parent , depth , seen ) => {
      ( children.get( parent ) || [] ).slice().sort( byName ).forEach( ( folder ) => {
        if ( seen.has( folder.id ) ) return;
        seen.add( folder.id );
        body.appendChild( this.folderRow( folder , depth ) );
        walk( folder.id , depth + 1 , seen );
      } );
    };
    walk( "" , 0 , new Set() );
  },

  folderRow( folder , depth ) {
    const id = "mi-folder-" + folder.id;
    const select = Dom.el( "select" , { class: "form-select form-select-sm" , attrs: { id: id , "data-mi-folder": folder.id } } );
    select.appendChild( Dom.el( "option" , { text: I18n.get( "mendeley_import.folder_new" ) , attrs: { value: "new" } } ) );
    select.appendChild( Dom.el( "option" , { text: I18n.get( "mendeley_import.folder_skip" ) , attrs: { value: "skip" } } ) );
    if ( this.collections.length ) {
      const group = Dom.el( "optgroup" , { attrs: { label: I18n.get( "mendeley_import.folder_existing" ) } } );
      this.collections.forEach( ( collection ) => group.appendChild( Dom.el( "option" , { text: collection.path , attrs: { value: collection.key } } ) ) );
      select.appendChild( group );
    }
    const want = folder.choice || folder.suggested || "new";
    select.value = Array.from( select.options ).some( ( option ) => option.value === want ) ? want : "new";
    select.addEventListener( "change" , () => this.summarize() );
    const name = Dom.el( "label" , { class: "mi-folder-name" , attrs: { for: id } , text: folder.name } );
    name.classList.add( "ps-" + Math.min( 5 , depth * 2 ) );
    return Dom.el( "tr" , { children: [
      Dom.el( "td" , { children: [ name ] } ),
      Dom.el( "td" , { class: "text-end" , text: String( folder.papers || 0 ) } ),
      Dom.el( "td" , { children: [ select ] } ),
    ] } );
  },

  folderChoices() {
    const choices = {};
    Dom.all( "[data-mi-folder]" ).forEach( ( select ) => { choices[ select.getAttribute( "data-mi-folder" ) ] = select.value; } );
    return choices;
  },

  // -- the table ------------------------------------------------------------

  columns() {
    return [
      { id: "tick" , text: "" , width: 2.5 , lock: true , cell: ( row ) => this.tickCell( row ) ,
        sort: true , value: ( row ) => this.ticked.has( row.id ) ? 0 : this.selectable( row ) ? 1 : 2 },
      { id: "title" , label: "mendeley_import.col_title" , sort: true , flex: true , lock: true , width: 18 ,
        value: ( row ) => ( row.title || "" ).toLowerCase() , cell: ( row ) => row.title },
      { id: "authors" , label: "mendeley_import.col_authors" , sort: true , width: 10 , value: ( row ) => ( row.authors || "" ).toLowerCase() , cell: ( row ) => row.authors },
      { id: "year" , label: "table.col_year" , sort: true , align: "end" , width: 4.5 , value: ( row ) => row.year || null , cell: ( row ) => row.year },
      { id: "what" , label: "mendeley_import.col_what" , sort: true , width: 14 , value: ( row ) => this.whatText( row ) , cell: ( row ) => this.whatCell( row ) },
      { id: "matched" , label: "mendeley_import.col_matched" , sort: true , width: 14 , hide: true ,
        value: ( row ) => ( row.matched || "" ).toLowerCase() , cell: ( row ) => this.matchedCell( row ) },
      { id: "folders" , label: "mendeley_import.col_folders" , sort: true , width: 10 ,
        value: ( row ) => this.folderText( row ).toLowerCase() , cell: ( row ) => this.folderText( row ) , cellClass: "small" },
      { id: "notes" , label: "mendeley_import.col_notes" , sort: true , align: "end" , width: 4.5 , value: ( row ) => row.notes || null , cell: ( row ) => row.notes || "" },
      { id: "pdfs" , label: "mendeley_import.col_pdfs" , sort: true , align: "end" , width: 4.5 , value: ( row ) => row.pdfs || null , cell: ( row ) => row.pdfs || "" },
      { id: "highlights" , label: "mendeley_import.col_highlights" , sort: true , align: "end" , width: 5.5 , value: ( row ) => row.highlights || null , cell: ( row ) => row.highlights || "" },
    ];
  },

  tickCell( row ) {
    if ( !this.selectable( row ) ) return null;
    const box = Dom.el( "input" , { class: "form-check-input" , attrs: { type: "checkbox" , "aria-label": I18n.get( "mendeley_import.tick_label" ).replace( "{title}" , () => row.title ) } } );
    box.checked = this.ticked.has( row.id );
    box.addEventListener( "change" , () => {
      if ( box.checked ) this.ticked.add( row.id );
      else this.ticked.delete( row.id );
      this.summarize();
    } );
    return box;
  },

  whatText( row ) {
    if ( this.outByMode( row ) && this.hasWork( row ) ) return I18n.get( "mendeley_import.what_out" );
    if ( row.kind === "duplicate" ) return I18n.get( "mendeley_import.what_duplicate" );
    if ( row.kind === "deleted" ) return I18n.get( "mendeley_import.what_deleted" );
    if ( row.action === "add" ) return I18n.get( "mendeley_import.what_add" );
    if ( row.action === "fill" ) return I18n.get( "mendeley_import.what_fill" ).replace( "{fields}" , () => row.fields.join( ", " ) );
    if ( this.hasWork( row ) ) return I18n.get( "mendeley_import.what_extras" );
    return I18n.get( "mendeley_import.what_same" );
  },

  whatCell( row ) {
    const tones = { add: "success" , fill: "info" };
    const tone = this.selectable( row ) ? ( tones[ row.action ] || "secondary" ) : "light";
    const badge = Dom.badge( I18n.get( "mendeley_import.kind_" + row.kind ) , tone );
    return Dom.el( "span" , { children: [ badge , Dom.el( "span" , { class: "ms-1 small" , text: this.whatText( row ) } ) ] } );
  },

  matchedCell( row ) {
    if ( !row.key || row.kind === "new" ) return null;
    return Dom.el( "a" , { text: row.matched || row.key , attrs: { href: "/paper/" + encodeURIComponent( row.key ) } } );
  },

  folderText( row ) {
    return ( row.folders || [] ).map( ( id ) => this.folderNames.get( id ) || "" ).filter( Boolean ).join( ", " );
  },

  // -- first push -----------------------------------------------------------

  async loadPush( state ) {
    this.pushReady = false;
    Dom.show( Dom.get( "mp-actions" ) , true );
    Dom.show( Dom.get( "mp-errors" ) , false );
    Dom.show( Dom.get( "mp-approve" ) , false );
    Dom.text( Dom.get( "mp-summary" ) , "" );
    const again = Dom.get( "mp-again" );
    again.classList.remove( "ms-auto" );
    Dom.text( again , I18n.get( state.push_preview_at ? "mendeley_import.push_again" : "mendeley_import.push_start" ) );
    if ( !state.approved ) {
      this.status( I18n.get( "mendeley_import.no_preview" ) );
      Dom.show( Dom.get( "mp-actions" ) , false );
      this.layout();
      return;
    }
    if ( !state.push_preview_at ) {
      this.status( I18n.get( "mendeley_import.push_none" ) );
      this.layout();
      return;
    }
    if ( !state.push_preview_ok ) {
      this.status( I18n.get( "mendeley_import.push_failed" ).replace( "{error}" , () => state.push_preview_error ) );
      this.layout();
      return;
    }
    let preview;
    try {
      preview = await Api.request( "/api/account/mendeley/push-preview" );
    } catch ( error ) {
      this.status( error.message );
      this.layout();
      return;
    }
    this.takePush( preview );
  },

  takePush( preview ) {
    this.pushPreview = preview;
    this.pushRows = preview.rows || [];
    const left = new Set( preview.unticked || [] );
    this.pushTicked = new Set( this.pushRows.filter( ( row ) => this.pushSelectable( row ) && !left.has( this.pushId( row ) ) ).map( ( row ) => this.pushId( row ) ) );
    this.pushReady = true;
    this.status( I18n.get( "mendeley_import.push_from" ).replace( "{when}" , () => Dom.ago( new Date( preview.at * 1000 ) ) ) );
    const errors = Dom.get( "mp-errors" );
    Dom.clear( errors );
    ( ( preview.report || {} ).push_errors || [] ).forEach( ( text ) => errors.appendChild( Dom.el( "li" , { text: text } ) ) );
    Dom.show( errors , errors.children.length > 0 );
    Dom.show( Dom.get( "mp-approve" ) , true );
    Dom.get( "mp-again" ).classList.add( "ms-auto" );
    this.layout();
    this.drawPush();
  },

  pushId( row ) {
    return row.key || row.doc_id || "";
  },

  // Only a paper that would be created in Mendeley can be left out.
  pushSelectable( row ) {
    return row.action === "create" && Boolean( row.key );
  },

  pushShown() {
    const words = Dom.get( "mp-search" ).value.trim().toLowerCase().split( /\s+/ ).filter( Boolean );
    if ( !words.length ) return this.pushRows;
    return this.pushRows.filter( ( row ) => {
      const text = [ row.title , row.authors , row.year ].join( " " ).toLowerCase();
      return words.every( ( word ) => text.includes( word ) );
    } );
  },

  drawPush() {
    if ( !this.pushReady ) return;
    const shown = this.pushShown();
    this.pushTable.rows( shown , false );
    this.pushShownCount = shown.length;
    this.summarizePush();
  },

  summarizePush() {
    const selectable = this.pushRows.filter( ( row ) => this.pushSelectable( row ) ).length;
    Dom.text( Dom.get( "mp-count" ) , I18n.get( "mendeley_import.push_count" )
      .replace( "{ticked}" , () => this.pushTicked.size.toLocaleString() )
      .replace( "{selectable}" , () => selectable.toLocaleString() )
      .replace( "{shown}" , () => ( this.pushShownCount || 0 ).toLocaleString() )
      .replace( "{total}" , () => this.pushRows.length.toLocaleString() ) );
    const report = ( this.pushPreview || {} ).report || {};
    const update = this.pushRows.filter( ( row ) => row.action === "update" ).length;
    const trash = this.pushRows.filter( ( row ) => row.trash ).length;
    Dom.text( Dom.get( "mp-summary" ) , I18n.get( "mendeley_import.push_summary" )
      .replace( "{create}" , () => this.pushTicked.size.toLocaleString() )
      .replace( "{update}" , () => update.toLocaleString() )
      .replace( "{held}" , () => ( report.push_held || 0 ).toLocaleString() )
      .replace( "{conflicts}" , () => ( report.conflicts || 0 ).toLocaleString() )
      .replace( "{trash}" , () => trash.toLocaleString() ) );
  },

  tickPush( on ) {
    this.pushShown().forEach( ( row ) => {
      if ( !this.pushSelectable( row ) ) return;
      if ( on ) this.pushTicked.add( this.pushId( row ) );
      else this.pushTicked.delete( this.pushId( row ) );
    } );
    this.drawPush();
  },

  pushColumns() {
    const count = ( id , label , field , width ) => ( { id: id , label: label , sort: true , align: "end" , width: width ,
      value: ( row ) => ( row[ field ] || 0 ) || null , cell: ( row ) => row[ field ] || "" } );
    return [
      { id: "tick" , text: "" , width: 2.5 , lock: true , cell: ( row ) => this.pushTickCell( row ) ,
        sort: true , value: ( row ) => this.pushTicked.has( this.pushId( row ) ) ? 0 : this.pushSelectable( row ) ? 1 : 2 },
      { id: "title" , label: "mendeley_import.col_title" , sort: true , flex: true , lock: true , width: 18 ,
        value: ( row ) => ( row.title || "" ).toLowerCase() , cell: ( row ) => row.title },
      { id: "authors" , label: "mendeley_import.col_authors" , sort: true , width: 10 , value: ( row ) => ( row.authors || "" ).toLowerCase() , cell: ( row ) => row.authors },
      { id: "year" , label: "table.col_year" , sort: true , align: "end" , width: 4.5 , value: ( row ) => row.year || null , cell: ( row ) => row.year },
      { id: "action" , label: "mendeley_import.col_action" , sort: true , width: 9 , value: ( row ) => row.action || "" , cell: ( row ) => this.actionCell( row ) },
      { id: "fields" , label: "mendeley_import.col_fields" , sort: true , width: 12 , cellClass: "small" ,
        value: ( row ) => ( row.fields || [] ).join( ", " ).toLowerCase() , cell: ( row ) => ( row.fields || [] ).join( ", " ) },
      count( "notes" , "mendeley_import.col_notes" , "notes" , 4.5 ),
      count( "pdfs" , "mendeley_import.col_pdfs" , "pdfs" , 4.5 ),
      count( "highlights" , "mendeley_import.col_highlights" , "highlights" , 5.5 ),
      count( "folders" , "mendeley_import.col_folders" , "folders" , 5 ),
      { id: "trash" , label: "mendeley_import.col_trash" , sort: true , width: 8 , value: ( row ) => row.trash || "" ,
        cell: ( row ) => row.trash ? I18n.get( "mendeley_import.trash_" + row.trash ) : "" },
    ];
  },

  actionCell( row ) {
    const tones = { create: "success" , update: "info" , held: "warning" , conflict: "warning" , failed: "danger" , skipped: "secondary" };
    return Dom.badge( I18n.get( "mendeley_import.action_" + ( row.action || "none" ) ) , tones[ row.action ] || "light" );
  },

  pushTickCell( row ) {
    if ( !this.pushSelectable( row ) ) return null;
    const id = this.pushId( row );
    const box = Dom.el( "input" , { class: "form-check-input" , attrs: { type: "checkbox" , "aria-label": I18n.get( "mendeley_import.push_tick_label" ).replace( "{title}" , () => row.title ) } } );
    box.checked = this.pushTicked.has( id );
    box.addEventListener( "change" , () => {
      if ( box.checked ) this.pushTicked.add( id );
      else this.pushTicked.delete( id );
      this.summarizePush();
    } );
    return box;
  },

  async pushAgain() {
    try {
      await Api.post( "/api/account/mendeley/push-preview" , {} );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    this.pushReady = false;
    this.layout();
    this.timer = setTimeout( () => this.load() , 800 );
  },

  async approve() {
    const unticked = this.pushRows.filter( ( row ) => this.pushSelectable( row ) && !this.pushTicked.has( this.pushId( row ) ) ).map( ( row ) => this.pushId( row ) );
    const question = I18n.get( "mendeley_import.push_confirm" ).replace( "{summary}" , () => Dom.get( "mp-summary" ).textContent );
    if ( !await Dom.confirm( question ) ) return;
    try {
      await Api.post( "/api/account/mendeley/push-approve" , { unticked: unticked } );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    Dom.toast( I18n.get( "mendeley_import.push_started" ) , "success" );
    Nav.go( "/account/mendeley" );
  },

  // -- conflicts ------------------------------------------------------------

  countConflicts( count ) {
    const n = Number( count || 0 );
    Dom.text( Dom.get( "mi-tab-conflicts" ) , n > 0
      ? I18n.get( "mendeley_import.tab_conflicts_count" ).replace( "{count}" , () => String( n ) )
      : I18n.get( "mendeley_import.tab_conflicts" ) );
  },

  async loadConflicts( failed ) {
    let answer;
    try {
      answer = await Api.request( "/api/account/mendeley/conflicts" );
    } catch ( error ) {
      this.status( error.message );
      return;
    }
    const list = answer.conflicts || [];
    this.countConflicts( list.length );
    this.status( list.length ? "" : I18n.get( "mendeley_import.conflicts_none" ) );
    const holder = Dom.get( "mc-list" );
    Dom.clear( holder );
    list.forEach( ( held ) => holder.appendChild( this.conflictCard( held , failed && failed.docId === held.doc_id ? failed.text : "" ) ) );
  },

  conflictCard( held , error ) {
    const radios = [];
    const rows = Object.entries( held.fields || {} ).map( ( [ name , values ] ) => {
      const group = "mc-" + held.doc_id + "-" + name;
      const pick = ( side ) => {
        const id = group + "-" + side;
        const input = Dom.el( "input" , { class: "form-check-input" , attrs: { type: "radio" , name: group , id: id , value: side , "data-field": name } } );
        input.checked = side === "here";
        radios.push( input );
        return input;
      };
      const cell = ( side , value ) => {
        const input = pick( side );
        return Dom.el( "td" , { children: [ Dom.el( "div" , { class: "form-check" , children: [ input ,
          Dom.el( "label" , { class: "form-check-label" , attrs: { for: input.id } , children: [ this.valueNode( value ) ] } ) ] } ) ] } );
      };
      return Dom.el( "tr" , { children: [ Dom.el( "th" , { class: "fw-normal" , attrs: { scope: "row" } , text: name } ) ,
        cell( "here" , values.here ) , cell( "there" , values.there ) ] } );
    } );
    const choose = ( side ) => {
      const choice = {};
      radios.forEach( ( input ) => {
        if ( side ) input.checked = input.value === side;
        if ( input.checked ) choice[ input.getAttribute( "data-field" ) ] = input.value;
      } );
      return this.resolve( held.doc_id , choice );
    };
    const head = Dom.el( "tr" , { children: [
      Dom.el( "th" , { attrs: { scope: "col" } , text: I18n.get( "mendeley_import.conflicts_field" ) } ),
      Dom.el( "th" , { attrs: { scope: "col" } , text: I18n.get( "mendeley_import.conflicts_here" ) } ),
      Dom.el( "th" , { attrs: { scope: "col" } , text: I18n.get( "mendeley_import.conflicts_there" ) } ),
    ] } );
    const message = Dom.el( "p" , { class: "small text-danger mb-2" , attrs: { role: "alert" } , text: error } );
    message.hidden = !error;
    return Dom.el( "div" , { class: "card" , children: [ Dom.el( "div" , { class: "card-body" , children: [
      Dom.el( "h3" , { class: "h6 card-title" , text: held.title || held.key } ),
      Dom.el( "div" , { class: "table-responsive" , children: [ Dom.el( "table" , { class: "table table-sm align-top mb-2" , children: [
        Dom.el( "thead" , { children: [ head ] } ), Dom.el( "tbody" , { children: rows } ) ] } ) ] } ),
      message,
      Dom.el( "div" , { class: "d-flex flex-wrap gap-2" , children: [
        Dom.el( "button" , { class: "btn btn-outline-secondary" , text: I18n.get( "mendeley_import.conflicts_keep_here" ) , attrs: { type: "button" } , on: { click: () => choose( "here" ) } } ),
        Dom.el( "button" , { class: "btn btn-outline-secondary" , text: I18n.get( "mendeley_import.conflicts_keep_there" ) , attrs: { type: "button" } , on: { click: () => choose( "there" ) } } ),
        Dom.el( "button" , { class: "btn btn-primary" , text: I18n.get( "mendeley_import.conflicts_apply" ) , attrs: { type: "button" } , on: { click: () => choose( "" ) } } ),
      ] } ),
    ] } ) ] } );
  },

  async resolve( docId , choice ) {
    let answer;
    try {
      answer = await Api.post( "/api/account/mendeley/resolve" , { doc_id: docId , choice: choice } );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    if ( answer.ok ) Dom.toast( I18n.get( "mendeley_import.conflicts_applied" ) , "success" );
    await this.loadConflicts( answer.ok ? null : { docId: docId , text: I18n.get( "mendeley_import.conflicts_error" ).replace( "{error}" , () => answer.error ) } );
  },

  // A field's value as a reader would write it: a string as it is, tags
  // joined, creators ([type, first, last]) one a line.
  valueNode( value ) {
    const empty = () => Dom.el( "span" , { class: "text-body-secondary fst-italic" , text: I18n.get( "mendeley_import.value_empty" ) } );
    if ( value == null || value === "" || ( Array.isArray( value ) && !value.length ) ) return empty();
    if ( !Array.isArray( value ) ) return Dom.el( "span" , { text: typeof value === "object" ? JSON.stringify( value ) : String( value ) } );
    if ( value.every( ( item ) => Array.isArray( item ) ) ) {
      return Dom.el( "div" , { children: value.map( ( item ) => Dom.el( "div" , { text: item.slice( 1 ).filter( Boolean ).join( " " ) } ) ) } );
    }
    return Dom.el( "span" , { text: value.map( ( item ) => typeof item === "object" ? JSON.stringify( item ) : String( item ) ).join( ", " ) } );
  },

  // -- importing ------------------------------------------------------------

  async submit() {
    const unticked = this.rows.filter( ( row ) => this.selectable( row ) && !this.ticked.has( row.id ) ).map( ( row ) => row.id );
    const question = I18n.get( "mendeley_import.confirm" ).replace( "{summary}" , () => Dom.get( "mi-summary" ).textContent );
    if ( !await Dom.confirm( question ) ) return;
    try {
      await Api.post( "/api/account/mendeley/import" , {
        papers: this.mode,
        auto: Dom.get( "mi-auto" ).checked,
        folders: this.folderChoices(),
        unticked: unticked,
      } );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    Dom.toast( I18n.get( "mendeley_import.started" ) , "success" );
    Nav.go( "/account/mendeley" );
  },
};
