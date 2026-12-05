// The Export screen (/export): everything that takes papers out. Each card is
// a download. The Zotero card is wired by library_transfer.js; the rest are
// the same downloads the Library, Missing and Screener rules screens have,
// here in one place.
const ExportPage = {
  init() {
    Dom.show( Dom.get( "export-panel" ) , true );
    // The same function as the Library screen's Export all button.
    Dom.onPress( Dom.get( "export-lists-zip" ) , () => ListPanels.exportAll() );
  },
};
