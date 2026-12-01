// PRMA References: the few userscript-manager calls that
// extensions/userscripts/doi-button.user.js uses, so the extension can run that file as a
// content script with no Tampermonkey. Loaded just before it.
//
// GM.getValue / GM.setValue and GM.xmlHttpRequest go to the extension's
// background page (prma-gm-background.js). There the PRMA address and API key
// are the extension's own settings, the ones on its Options page, and the
// requests are made with the extension's host permissions, so the page's CORS
// rules don't apply. There is no menu command: the status badge opens the
// settings dialog, and the Options page sets the same address and key.

var GM = ( function () {
  "use strict";

  const api = globalThis.browser || globalThis.chrome;
  const ask = msg => api.runtime.sendMessage( Object.assign( { prmaGm: true } , msg ) );

  return {
    prmaConnector: true ,

    async getValue ( name , fallback ) {
      const reply = await ask( { op: "get" , name } );
      return reply && reply.value != null ? reply.value : fallback;
    } ,

    async setValue ( name , value ) {
      await ask( { op: "set" , name , value } );
    } ,

    // The subset of GM.xmlHttpRequest that doi-button.user.js uses: method,
    // url, headers, data, timeout, onload({ status, responseText }), onerror,
    // ontimeout.
    xmlHttpRequest ( details ) {
      ask( {
        op: "xhr" ,
        method: details.method || "GET" ,
        url: details.url ,
        headers: details.headers || {} ,
        data: details.data ,
        timeout: details.timeout || 0 ,
      } ).then( reply => {
        if ( reply && reply.ok ) {
          if ( details.onload ) details.onload( { status: reply.status , responseText: reply.responseText } );
        } else if ( reply && reply.error === "timeout" ) {
          if ( details.ontimeout ) details.ontimeout();
        } else if ( details.onerror ) {
          details.onerror();
        }
      } , () => { if ( details.onerror ) details.onerror(); } );
    } ,
  };
} )();
