// The Export screen (/export): everything that takes papers out. Each card is
// a download. The Zotero card is wired by library_transfer.js; the rest are
// the same downloads the Library, Missing and Screener rules screens have,
// here in one place.
const ExportPage = {
  init() {
    Dom.show( Dom.get( "export-panel" ) , true );
    // One list as CSV, or every list in one .zip.
    Dom.onPress( Dom.get( "export-lists-go" ) , () => {
      const slug = Dom.get( "export-list-pick" ).value;
      return slug ? ListPanels.download( "/api/lists/" + encodeURIComponent( slug ) + "/export.csv" , slug + ".csv" ) : ListPanels.exportAll();
    } );
    window.addEventListener( "nav" , ( event ) => {
      if ( event.detail.screen === "export" ) this.loadLists();
    } );
  },

  // The picker: All lists first, then the Library and every list.
  async loadLists() {
    const pick = Dom.get( "export-list-pick" );
    const was = pick.value;
    let lists = [];
    try {
      lists = ( await Api.request( "/api/lists?limit=1000" ) ).lists || [];
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
    pick.replaceChildren(
      Dom.el( "option" , { text: I18n.get( "export_page.lists_all" ) , attrs: { value: "" } } ),
      Dom.el( "option" , { text: I18n.get( "lists.library_entry" ) , attrs: { value: Lists.LIBRARY } } ),
      ...lists.map( ( list ) => Dom.el( "option" , { text: list.name , attrs: { value: list.slug } } ) ),
    );
    if ( Array.from( pick.options ).some( ( option ) => option.value === was ) ) pick.value = was;
  },
};
