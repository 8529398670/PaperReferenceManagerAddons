// PRMA References: lets the Import screen and the scratch lists of the person's
// own PRMA open the Get missing PDFs page. Runs on every page, but does nothing unless the page is at
// the PRMA address in the extension's settings; the background checks again.
// The screen sees data-prma-connector on <html> and sends a
// "prma-open-missing" event; its detail, if any, is the slug of the scratch
// list whose papers are wanted (data-prma-connector-lists says that works).
// Nothing else can be asked for, or is answered.
( async function () {
  "use strict";
  const api = globalThis.browser || globalThis.chrome;
  let mine = false;
  try { mine = await api.runtime.sendMessage( { prmaMissing: true , op: "mine" } ); } catch ( e ) {}
  if ( mine !== true ) return;
  document.documentElement.dataset.prmaConnector = api.runtime.getManifest().version;
  document.documentElement.dataset.prmaConnectorLists = "1";
  document.addEventListener( "prma-open-missing" , ( event ) => {
    const list = typeof event.detail === "string" ? event.detail : "";
    api.runtime.sendMessage( { prmaMissing: true , op: "open" , list } ).catch( () => {} );
  } );
} )();
