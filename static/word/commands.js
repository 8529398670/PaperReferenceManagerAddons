// The ribbon buttons (manifest ExecuteFunction). Each one must call
// event.completed() exactly once, whatever happens, or Word keeps the button
// busy. Errors are shown in a small dialog: a function file has no page.
"use strict";

const Commands = {
  dialog: null,

  // displayInIframe: Office on the web shows the dialog inside its own page,
  // where a separate window may be stopped by the browser's pop-up blocker.
  // Desktop Office ignores it.
  open( page , hash , size , onMessage , onClosed ) {
    const url = window.location.origin + "/word/" + page + ( hash ? "#" + hash : "" );
    Office.context.ui.displayDialogAsync( url , { height: size.height , width: size.width , displayInIframe: true } , function ( result ) {
      if ( result.status !== Office.AsyncResultStatus.Succeeded ) {
        onClosed( new PrmaError( String( result.error && result.error.message || "could not open the dialog" ) , "dialog" ) );
        return;
      }
      const dialog = result.value;
      Commands.dialog = dialog;
      dialog.addEventHandler( Office.EventType.DialogMessageReceived , function ( arg ) {
        let message = null;
        try {
          message = JSON.parse( arg.message );
        } catch ( error ) {
          message = null;
        }
        if ( Prma.answerDialog( dialog , message ) ) return;
        onMessage( dialog , message );
      } );
      dialog.addEventHandler( Office.EventType.DialogEventReceived , function () {
        Commands.dialog = null;
        onClosed( null );
      } );
    } );
  },

  close( dialog ) {
    try {
      dialog.close();
    } catch ( error ) {
      // Already closed.
    }
    Commands.dialog = null;
  },

  // Shows a message in a small dialog, then completes the button.
  notify( event , error ) {
    const text = error && error.message ? error.message : String( error || "" );
    Commands.open( "notify.html" , "m=" + encodeURIComponent( text ) , { height: 25 , width: 30 } , function ( dialog ) {
      Commands.close( dialog );
      event.completed();
    } , function () {
      event.completed();
    } );
  },

  // Add/Edit Reference: the picker, with the style step first when the
  // document has none, then place the citation and render the document.
  // False, after telling the user, when this Word or PowerPoint is too old.
  check( event ) {
    if ( Prma.supported() ) return true;
    Commands.notify( event , new PrmaError( Prma.oldHostText() , "old" ) );
    return false;
  },

  async addCitation( event ) {
    await Prma.loadText();
    if ( !Commands.check( event ) ) return;
    let current = null;
    try {
      current = await Prma.citationAtCursor();
    } catch ( error ) {
      current = null;
    }
    // A document without a style takes the default one (the install
    // script's, or the last one picked); the picker asks only when there is none.
    if ( !Prma.docStyle() && Prma.defaultStyle() ) {
      try {
        await Prma.saveDocStyle( Prma.defaultStyle() );
      } catch ( error ) {
        // Falls back to asking in the picker.
      }
    }
    const needStyle = !Prma.docStyle();
    const hash = [ "keys=" + encodeURIComponent( current ? current.keys.join( Prma.SEPARATOR ) : "" ) , "style=" + ( needStyle ? "1" : "0" ) ].join( "&" );
    let done = false;
    Commands.open( "picker.html" , hash , { height: 70 , width: 45 } , async function ( dialog , message ) {
      if ( !message || done ) return;
      if ( message.action === "cancel" ) {
        done = true;
        Commands.close( dialog );
        event.completed();
        return;
      }
      if ( message.action !== "insert" ) return;
      done = true;
      Commands.close( dialog );
      try {
        if ( message.style ) {
          await Prma.saveDocStyle( message.style );
          Prma.setDefaultStyle( message.style );
        }
        const keys = ( message.keys || [] ).filter( function ( key ) { return Prma.KEY_PATTERN.test( key ); } );
        if ( keys.length ) {
          const probe = await Prma.api( "/api/cite/document" , { json: { style: Prma.docStyle() , clusters: [] } } );
          await Prma.placeCitation( keys , current ? current.id : null , probe.note );
        }
        await Prma.refresh();
        event.completed();
      } catch ( error ) {
        Commands.notify( event , error );
      }
    } , function ( error ) {
      if ( done ) return;
      done = true;
      if ( error ) Commands.notify( event , error );
      else event.completed();
    } );
  },

  async insertBibliography( event ) {
    await Prma.loadText();
    if ( !Commands.check( event ) ) return;
    try {
      await Prma.placeBibliography();
      await Prma.refresh();
      event.completed();
    } catch ( error ) {
      Commands.notify( event , error );
    }
  },

  async refreshAll( event ) {
    await Prma.loadText();
    if ( !Commands.check( event ) ) return;
    try {
      // Citations written as text it was not sure of are asked about in
      // the Pasted citations dialog.
      const reply = await Prma.refreshAndAsk();
      if ( reply.adoptError ) {
        Commands.notify( event , new PrmaError( Prma.t( "word.pane.adopt_failed" , { error: reply.adoptError } ) , "adopt" ) );
        return;
      }
      event.completed();
    } catch ( error ) {
      Commands.notify( event , error );
    }
  },
};

// Both ways of naming a function to Word: Office.actions.associate where the
// host has it, and globals for hosts that look the name up on window.
function addCitation( event ) { Commands.addCitation( event ); }
function insertBibliography( event ) { Commands.insertBibliography( event ); }
function refreshAll( event ) { Commands.refreshAll( event ); }

Office.onReady( function () {
  Prma.adapt();
  if ( Office.actions && Office.actions.associate ) {
    Office.actions.associate( "addCitation" , addCitation );
    Office.actions.associate( "insertBibliography" , insertBibliography );
    Office.actions.associate( "refreshAll" , refreshAll );
  }
} );
