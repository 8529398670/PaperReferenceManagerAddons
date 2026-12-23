// A paper row's options menu on the Lists screen: right-click a row, or press
// the "..." after its "ref" (or the ContextMenu key on a focused row). Right-
// clicking a tag still opens the tag menu (tag_menu.js), and a link or a
// text box keeps the browser's own menu.
//
// What it offers: on a scratch list, add the paper to the library
// (list_scratch.js); add it to one of the lists last added to, or to any
// list (the Copy to list dialog); copy its reference or its DOI; take it off this list;
// move it to the trash (trash.js); upload its PDF, or merge selected rows that
// are one paper saved twice (pdf_upload.js). Adding, merging and trashing act
// on every selected row when the row is one of them (ListManage.rowsFor);
// removing and uploading, on the row.
const PaperMenu = {
  lists: null,
  float: null,

  init( lists ) {
    this.lists = lists;
    this.float = new FloatMenu( "paper-menu" );
    Dom.get( "lists-panel" ).addEventListener( "contextmenu" , ( event ) => {
      const target = event.target;
      if ( target.closest( "[data-tag], a, input, textarea, select, [contenteditable]" ) ) return;
      const row = target.closest( "#list-rows .board-row[data-key]" );
      if ( !row || !this.lists.view ) return;
      event.preventDefault();
      let x = event.clientX;
      let y = event.clientY;
      if ( !x && !y ) [ x , y ] = FloatMenu.under( row.querySelector( ".board-cell-paper" ) || row );
      this.open( row.getAttribute( "data-key" ) , x , y );
    } );
  },

  // The rows this acts on, and which of them the library holds.
  keysFor( key ) {
    return ListManage.rowsFor( key );
  },

  inLibrary( key ) {
    const papers = ( this.lists.view && this.lists.view.papers ) || {};
    return ( papers[ key ] || {} ).in_library !== false;
  },

  open( key , x , y ) {
    const lists = this.lists;
    const view = lists.view;
    const item = lists.items.get( key );
    if ( !view || !item ) return;
    const keys = this.keysFor( key );
    const many = keys.length > 1;
    const menu = this.float;
    const count = ( text ) => text.replace( "{count}" , keys.length.toLocaleString() );
    const parts = [ Dom.el( "div" , {
      class: "dropdown-header text-truncate paper-menu-title",
      text: many ? count( I18n.get( "lists.menu_selected" ) ) : ( item.title || item.key ),
    } ) ];

    const writable = !document.documentElement.hasAttribute( "data-view-only" );
    // A scratch list's papers that are not in the library yet.
    const waiting = view.kind === "scratch" ? keys.filter( ( one ) => !this.inLibrary( one ) ) : [];
    if ( writable && waiting.length ) {
      parts.push( menu.item( "bi-box-arrow-in-down" ,
        I18n.get( waiting.length > 1 ? "lists.menu_add_library_many" : "lists.menu_add_library" ).replace( "{count}" , waiting.length.toLocaleString() ) ,
        () => ListScratch.add( waiting ) ) );
    } else if ( writable && view.kind === "scratch" ) {
      const have = menu.item( "bi-check-lg" , I18n.get( "lists.menu_in_library" ) , () => {} );
      have.disabled = true;
      parts.push( have );
    }

    // One press onto a list added to lately; the Library's papers only, as
    // the quick add copies from the Library.
    // A viewer (a viewer account, or a view link) adds to no list.
    const adds = !document.documentElement.hasAttribute( "data-view-only" );
    const recent = ListManage.recent().filter( ( list ) => list.slug !== lists.slug && !list.locked );
    if ( adds && keys.some( ( one ) => this.inLibrary( one ) ) ) {
      recent.forEach( ( list ) => parts.push( menu.item( "bi-plus-lg" , I18n.get( "lists.menu_add_recent" ).replace( "{list}" , () => list.name ) ,
        () => ListManage.quickAdd( key , list.slug ) ) ) );
    }
    if ( adds ) parts.push( menu.item( "bi-collection" , I18n.get( "lists.menu_add_to" ) , () => ListManage.copyTo( keys ) ) );

    const cite = lists.cites[ key ];
    if ( !many && cite && cite.full ) {
      parts.push( menu.item( "bi-clipboard" , I18n.get( "lists.menu_copy_ref" ) , () => lists.copy( cite.full , I18n.get( "lists.copy_ref_dialog" ) ) ) );
    }
    const doi = !many && ( item.doi || ( ( view.papers || {} )[ key ] || {} ).doi );
    if ( doi ) {
      parts.push( menu.item( "bi-link-45deg" , I18n.get( "lists.menu_copy_doi" ) , () => lists.copy( doi , I18n.get( "lists.copy_doi_dialog" ) ) ) );
    }
    if ( !lists.builtin() && !view.locked ) {
      parts.push( menu.item( "bi-x-lg" , I18n.get( "lists.menu_remove" ) , () => lists.remove( key ) ) );
    }
    const held = keys.filter( ( one ) => this.inLibrary( one ) );
    if ( writable && !many && held.length ) {
      parts.push( menu.item( "bi-file-earmark-arrow-up" , I18n.get( "lists.menu_upload_pdf" ) , () => PdfUpload.pick( key ) ) );
    }
    if ( writable && held.length > 1 ) {
      parts.push( menu.item( "bi-union" , count( I18n.get( "lists.menu_merge" ) ).replace( "{count}" , held.length.toLocaleString() ) ,
        () => PdfUpload.merge( held ) ) );
    }
    const trashable = held;
    if ( trashable.length && writable ) {
      parts.push(
        Dom.el( "hr" , { class: "dropdown-divider" } ),
        menu.item( "bi-trash" , count( I18n.get( trashable.length > 1 ? "lists.menu_trash_many" : "lists.menu_trash" ) ).replace( "{count}" , trashable.length.toLocaleString() ) ,
          () => Trash.put( trashable , trashable.length === 1 ? ( lists.items.get( trashable[ 0 ] ) || {} ).title : "" ) , "danger" ),
      );
    }
    menu.open( x , y , parts );
  },
};
