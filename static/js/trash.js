// The Trash screen: papers deleted from the library (a row's options menu on
// the Lists screen, paper_menu.js), hidden everywhere until put back. Emptying
// the trash, or deleting one paper forever, hides them for good; nothing is
// deleted from Zotero or the WebDAV server (app/library/trash.py).
//
// Moving to the trash and putting back are undoable (Undo.run); deleting
// forever asks first and is not. The sidebar shows how many are in it.
const Trash = {
  rows: [],
  loaded: false,

  init() {
    Dom.show( Dom.get( "trash-panel" ) , true );
    Dom.typed( Dom.get( "trash-search" ) , () => this.draw() , 200 );
    Dom.onPress( Dom.get( "trash-empty" ) , () => this.empty() );
    Dom.onPress( Dom.get( "trash-restore-all" ) , () => this.restore( this.rows.map( ( row ) => row.key ) ) );
    this.table = new DataTable( {
      name: "trash",
      holder: Dom.get( "trash-table" ),
      menu: Dom.get( "trash-columns" ),
      columns: this.columns(),
      sort: [ { col: "deleted" , desc: true } ],
    } );
    // The library moved (a paper trashed or put back here, in another tab,
    // or by an agent): the count, and the screen when it is showing.
    Content.on( "changed" , Content.throttle( () => this.load() , 1500 ) );
    window.addEventListener( "nav" , () => {
      if ( Nav.current() === "trash" && !this.loaded ) this.load();
    } );
    this.load();
  },

  async load() {
    let answer;
    try {
      answer = await Api.request( "/api/library/trash" );
    } catch ( error ) {
      return;
    }
    this.loaded = true;
    this.rows = answer.papers;
    this.draw();
  },

  shown() {
    const words = Dom.get( "trash-search" ).value.trim().toLowerCase().split( /\s+/ ).filter( Boolean );
    if ( !words.length ) return this.rows;
    return this.rows.filter( ( row ) => {
      const text = [ row.title , row.doi , row.journal , ( row.authors || [] ).join( " " ) , row.year ].join( " " ).toLowerCase();
      return words.every( ( word ) => text.includes( word ) );
    } );
  },

  draw() {
    const total = this.rows.length;
    const badge = Dom.get( "sidebar-trash-count" );
    Dom.text( badge , total ? total.toLocaleString() : "" );
    Dom.show( badge , total > 0 );
    const counted = total === 1 ? I18n.get( "trash.count_one" ) : I18n.get( "trash.count" ).replace( "{count}" , total.toLocaleString() );
    Dom.text( Dom.get( "trash-count" ) , counted );
    Nav.summary( "trash" , total ? counted : "" );
    Dom.show( Dom.get( "trash-none" ) , total === 0 );
    Dom.get( "trash-empty" ).disabled = total === 0;
    Dom.get( "trash-restore-all" ).disabled = total === 0;
    this.table.rows( this.shown() );
  },

  columns() {
    const button = ( icon , label , tone , run ) => Dom.el( "button" , {
      class: "btn btn-sm btn-outline-" + tone,
      attrs: { type: "button" , title: label , "aria-label": label , "data-write": "" },
      children: [ Dom.el( "i" , { class: "bi " + icon , attrs: { "aria-hidden": "true" } } ) ],
      on: { click: run },
    } );
    return [
      { id: "title" , label: "table.col_title" , sort: true , firstDesc: false , flex: true , lock: true , width: 24 , value: ( row ) => ( row.title || "" ).toLowerCase() ,
        cell: ( row ) => Dom.el( "span" , { class: "paper-title" , text: row.title || row.key } ) },
      { id: "authors" , label: "table.col_authors" , sort: true , firstDesc: false , width: 12 , cellClass: "small" ,
        value: ( row ) => ( ( row.authors || [] )[ 0 ] || "" ).toLowerCase() ,
        cell: ( row ) => PaperLinks.authors( row.authors || [] ) },
      { id: "year" , label: "table.col_year" , sort: true , align: "end" , width: 5 , value: ( row ) => row.year || 0 , cell: ( row ) => ( row.year ? String( row.year ) : "" ) },
      { id: "journal" , label: "table.col_journal" , sort: true , firstDesc: false , width: 12 , cellClass: "small" , value: ( row ) => ( row.journal || "" ).toLowerCase() },
      { id: "doi" , label: "table.col_doi" , sort: true , width: 12 , hide: true , cellClass: "small text-break" , cell: ( row ) => (
        row.doi ? Dom.el( "a" , { text: row.doi , attrs: { href: "https://doi.org/" + row.doi , target: "_blank" , rel: "noopener" } } ) : ""
      ) },
      { id: "deleted" , label: "trash.col_deleted" , sort: true , width: 9 , cellClass: "small text-nowrap" , value: ( row ) => row.deleted_at || "" ,
        cell: ( row ) => ( row.deleted_at ? new Date( row.deleted_at ).toLocaleString() : "" ) },
      { id: "by" , label: "trash.col_by" , sort: true , width: 8 , hide: true , cellClass: "small" , value: ( row ) => row.deleted_by || "" },
      { id: "actions" , label: "table.col_actions" , align: "end" , width: 7 , cell: ( row ) => Dom.el( "div" , { class: "d-inline-flex gap-1" , children: [
        button( "bi-arrow-counterclockwise" , I18n.get( "trash.restore_label" ).replace( "{title}" , () => row.title || row.key ) , "secondary" , () => this.restore( [ row.key ] ) ),
        button( "bi-x-octagon" , I18n.get( "trash.forget_label" ).replace( "{title}" , () => row.title || row.key ) , "danger" , () => this.forget( row ) ),
      ] } ) },
    ];
  },

  // The library's lists show the change at once rather than after the
  // library's next look (the Lists screen fetches its open list again).
  async moved() {
    await this.load();
    if ( typeof Lists !== "undefined" && Lists.view && Lists.slug ) Lists.open( Lists.slug ).catch( () => {} );
  },

  async send( path , keys ) {
    const answer = await Api.post( "/api/library/trash" + path , { keys: keys } );
    await this.moved();
    return answer;
  },

  // From a row's options menu. title names a single paper in the toast.
  async put( keys , title ) {
    if ( !keys.length ) return;
    const many = keys.length > 1;
    const label = many ? I18n.get( "undo.trash_many" ).replace( "{count}" , keys.length.toLocaleString() ) : I18n.get( "undo.trash" );
    try {
      await Undo.run( {
        label: label,
        toast: true,
        do: () => this.send( "" , keys ),
        undo: () => this.send( "/restore" , keys ),
      } );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async restore( keys ) {
    if ( !keys.length ) return;
    const label = keys.length > 1 ? I18n.get( "undo.trash_restore_many" ).replace( "{count}" , keys.length.toLocaleString() ) : I18n.get( "undo.trash_restore" );
    try {
      await Undo.run( {
        label: label,
        toast: true,
        do: () => this.send( "/restore" , keys ),
        undo: () => this.send( "" , keys ),
      } );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async forget( row ) {
    const sure = await Dom.confirm( I18n.get( "trash.forget_confirm" ).replace( "{title}" , () => row.title || row.key ) );
    if ( !sure ) return;
    try {
      await this.send( "/empty" , [ row.key ] );
      Dom.toast( I18n.get( "trash.forgotten" ) , "ok" );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async empty() {
    const count = this.rows.length;
    if ( !count ) return;
    const sure = await Dom.confirm( I18n.get( "trash.empty_confirm" ).replace( "{count}" , count.toLocaleString() ) );
    if ( !sure ) return;
    try {
      await this.send( "/empty" , [] );
      Dom.toast( I18n.get( "trash.emptied" ) , "ok" );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },
};
