// A message from a ribbon command (commands.js). The text arrives in the
// address's fragment and is shown as text, never as markup.
"use strict";

Office.onReady( function () {
  const params = new URLSearchParams( window.location.hash.slice( 1 ) );
  document.getElementById( "message" ).textContent = params.get( "m" ) || "";
  document.getElementById( "ok" ).addEventListener( "click" , function () {
    Office.context.ui.messageParent( JSON.stringify( { action: "ok" } ) );
  } );
} );
