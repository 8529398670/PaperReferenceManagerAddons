// The Missing PDFs pane of the Import screen (/import/missing-pdfs). Some
// publishers give their PDFs only to a person's own browser, so the server
// cannot fetch them; the browser extension can. This pane counts the papers
// with a DOI and no PDF, and its button asks the extension to open its Get
// missing PDFs page (extensions/browser-connector/missing/).
//
// The extension announces itself by setting data-prma-connector on <html>,
// only on the PRMA address in its own settings; that can come after this page
// has drawn, so the attribute is watched. The button's click is passed on as a
// "prma-open-missing" event, which the extension's prma-missing-bridge.js hears.
const MissingPdfs = {
  init() {
    Dom.get( "missing-pdfs-go" ).addEventListener( "click" , () => {
      document.dispatchEvent( new CustomEvent( "prma-open-missing" ) );
    } );
    new MutationObserver( () => this.draw() )
      .observe( document.documentElement , { attributes: true , attributeFilter: [ "data-prma-connector" ] } );
    this.draw();
    window.addEventListener( "import-pane" , ( event ) => {
      if ( event.detail.pane === "missing-pdfs" ) return this.count();
    } );
  },

  draw() {
    const here = Boolean( document.documentElement.dataset.prmaConnector );
    Dom.get( "missing-pdfs-go" ).disabled = !here;
    Dom.show( Dom.get( "missing-pdfs-get" ) , !here );
  },

  async count() {
    const line = Dom.get( "missing-pdfs-count" );
    try {
      const library = ( await Api.request( "/api/content/status" ) ).library;
      Dom.text( line , I18n.get( library.no_pdf_doi ? "missing_pdfs.count" : "missing_pdfs.count_none" )
        .replace( "{count}" , library.no_pdf_doi.toLocaleString() )
        .replace( "{papers}" , library.papers.toLocaleString() ) );
    } catch ( error ) {
      Dom.text( line , error.message );
    }
  },
};
