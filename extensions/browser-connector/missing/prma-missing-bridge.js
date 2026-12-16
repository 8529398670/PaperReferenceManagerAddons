// PRMA References: lets the Import screen of the person's own PRMA open the Get
// missing PDFs page. Runs on every page, but does nothing unless the page is at
// the PRMA address in the extension's settings; the background checks again.
// The screen sees data-prma-connector on <html> and sends a
// "prma-open-missing" event. Nothing else can be asked for, or is answered.
( async function () {
  "use strict";
  const api = globalThis.browser || globalThis.chrome;
  let mine = false;
  try { mine = await api.runtime.sendMessage( { prmaMissing: true , op: "mine" } ); } catch ( e ) {}
  if ( mine !== true ) return;
  document.documentElement.dataset.prmaConnector = api.runtime.getManifest().version;
  document.addEventListener( "prma-open-missing" , () => {
    api.runtime.sendMessage( { prmaMissing: true , op: "open" } ).catch( () => {} );
  } );
} )();
