// PRMA References: background half of the Get missing PDFs page
// (prma-missing.js). Messages are { prmaMissing: true, op, tabId }. These are
// taken only from that page:
//
//   "translator" -> { type }          what Zotero recognized in the tab
//   "save"       -> {}                starts saving it, as the toolbar button does;
//                                    with scratch (a list's slug), onto that list's copy
//   "state"      -> { done, error }   how that save is going: done once the
//                                    page says so, error why no PDF came
//
// this one from the page being saved (PageSaving._reportFinished):
//
//   "finished"   { error }           the save has ended
//
// and these from any page (prma-missing-bridge.js), answered only for the PRMA
// address in the settings:
//
//   "mine"       -> true | false      whether the page is that PRMA
//   "open"       -> true | false      opens the Get missing PDFs page, for the
//                                     scratch list named by list, if any
( function () {
  "use strict";

  const PAGE = browser.runtime.getURL( "prma-missing.html" );
  const saves = new Map();

  function handle ( msg ) {
    const tabId = msg.tabId;
    if ( msg.op === "translator" ) {
      const found = Zotero.Connector_Browser.getTabInfo( tabId ).translators;
      return { type: found && found.length ? found[ 0 ].itemType : "" };
    }
    if ( msg.op === "save" ) {
      const state = { done: false , error: "" };
      saves.set( tabId , state );
      Zotero.API.saveOnto( tabId , String( msg.scratch || "" ) );
      browser.tabs.get( tabId )
        .then( ( tab ) => Zotero.Connector_Browser.saveWithTranslator( tab , 0 , {} ) )
        // Not done yet when this answers: any frame of the page may answer first.
        .catch( ( e ) => { state.done = true; state.error = String( ( e && e.message ) || e ); } );
      return {};
    }
    if ( msg.op === "state" ) return saves.get( tabId ) || { done: true , error: "" };
    return {};
  }

  // Several tabs save at once, so what is kept for one goes when it closes.
  browser.tabs.onRemoved.addListener( ( tabId ) => {
    saves.delete( tabId );
    Zotero.initDeferred.promise.then( () => Zotero.API.saveOnto( tabId , "" ) );
  } );

  function openPage ( list ) {
    return browser.tabs.create( { url: PAGE + ( typeof list === "string" && list ? "?list=" + encodeURIComponent( list ) : "" ) } );
  }

  // The page's Reload button reloads the whole extension, which closes the
  // page: open it again. Always false or absent otherwise.
  browser.storage.local.get( "prmaMissingReopen" ).then( async ( { prmaMissingReopen } ) => {
    if ( !prmaMissingReopen ) return;
    await browser.storage.local.remove( "prmaMissingReopen" );
    await openPage( prmaMissingReopen );
  } ).catch( () => {} );

  async function fromPrma ( op , sender , list ) {
    let mine = false;
    try {
      const base = new URL( String( await Zotero.Prefs.getAsync( "prma.url" ) || "" ).trim() );
      const page = new URL( sender.url );
      const root = base.pathname.replace( /\/+$/ , "" ) + "/";
      mine = page.origin === base.origin && page.pathname.startsWith( root );
    } catch ( e ) {}
    if ( mine && op === "open" ) await openPage( list );
    return mine;
  }

  browser.runtime.onMessage.addListener( ( msg , sender ) => {
    if ( !msg || msg.prmaMissing !== true ) return;
    if ( !sender || sender.id !== browser.runtime.id ) return;
    if ( msg.op === "mine" || msg.op === "open" ) return Zotero.initDeferred.promise.then( () => fromPrma( msg.op , sender , msg.list ) );
    if ( msg.op === "finished" ) {
      const state = sender.tab && saves.get( sender.tab.id );
      if ( state ) {
        state.done = true;
        state.error = String( msg.error || "" ).slice( 0 , 300 );
      }
      return;
    }
    if ( String( sender.url || "" ).split( /[?#]/ )[ 0 ] !== PAGE ) return;
    return Zotero.initDeferred.promise.then( () => handle( msg ) );
  } );

  // "Get missing PDFs" on the toolbar button's right-click menu. The menu
  // itself is made in prma-gm-background.js, with the other items.
  browser.contextMenus.onClicked.addListener( ( info ) => {
    if ( info.menuItemId === "prma-menu-missing" ) openPage();
  } );
} )();
