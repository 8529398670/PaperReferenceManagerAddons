// The Style & Settings pane: the document's citation style, a refresh that
// lists papers that could not be cited (and opens the Pasted citations
// dialog, adopt.html, for citations written as text it was not sure of), and
// the PRMA address and API key for this computer.
"use strict";

const Pane = {
  status( id , text , ok ) {
    const node = document.getElementById( id );
    node.textContent = text || "";
    node.classList.toggle( "text-danger" , ok === false );
    node.classList.toggle( "text-success" , ok === true );
  },

  async loadStyles() {
    const select = document.getElementById( "style" );
    select.replaceChildren( new Option( Prma.t( "word.pane.style_none" ) , "" ) );
    // A failure from an earlier try (a key since replaced) must not linger.
    Pane.status( "style-status" , "" );
    try {
      const reply = await Prma.api( "/api/cite/styles" );
      reply.styles.filter( function ( style ) { return style.ok; } ).forEach( function ( style ) {
        select.appendChild( new Option( style.title , style.id ) );
      } );
    } catch ( error ) {
      Pane.status( "style-status" , error.message , false );
    }
    // A document without a style takes the default one now, as Add/Edit
    // Reference would, so the pane shows the style that is really in use.
    if ( !Prma.docStyle() && Prma.defaultStyle() ) {
      try {
        await Prma.saveDocStyle( Prma.defaultStyle() );
        Pane.status( "style-status" , Prma.t( "word.pane.style_default" ) , true );
      } catch ( error ) {
        // Left unchosen; picking one saves it.
      }
    }
    select.value = Prma.docStyle();
  },

  // What is saved on this computer, so reopening the pane shows it. With no
  // key yet, the welcome stands in for the parts that need a connection.
  showSaved() {
    const key = Prma.apiKey();
    document.getElementById( "welcome" ).hidden = Boolean( key );
    document.getElementById( "style-section" ).hidden = !key;
    document.getElementById( "document-section" ).hidden = !key;
    document.getElementById( "server" ).value = Prma.server();
    document.getElementById( "key" ).value = key ? "••••••••" : "";
    if ( key ) Pane.status( "key-status" , Prma.t( "word.pane.saved_state" , { server: Prma.server() , tail: key.slice( -4 ) } ) , true );
    else Pane.status( "key-status" , Prma.t( "word.pane.nothing_saved" ) );
  },

  // Refresh, then the Pasted citations dialog when something is left to
  // ask about, then its choices (Prma.refreshAndAsk).
  async refresh( statusId ) {
    const reply = await Prma.refreshAndAsk();
    let text = Prma.t( "word.pane.refreshed" , { citations: reply.count } );
    const adopted = ( reply.adopted || 0 ) + ( reply.picked || 0 );
    if ( adopted ) text += " " + Prma.t( "word.pane.adopted" , { adopted: adopted } );
    if ( reply.adoptError ) text += " " + Prma.t( "word.pane.adopt_failed" , { error: reply.adoptError } );
    Pane.status( statusId , text , !reply.adoptError );
    const list = document.getElementById( "missing" );
    list.replaceChildren();
    ( reply.missing || [] ).forEach( function ( key ) { list.appendChild( Prma.el( "li" , "" , key ) ); } );
    document.getElementById( "missing-box" ).hidden = !( reply.missing || [] ).length;
    const waiting = ( reply.asks || [] ).length;
    document.getElementById( "adopt-waiting" ).hidden = !waiting;
    document.getElementById( "adopt-waiting-text" ).textContent = waiting ? Prma.t( "word.pane.adopt_waiting" , { count: waiting } ) : "";
    return reply;
  },

  async start() {
    Prma.adapt();
    await Prma.loadText();
    I18n.apply( document );
    if ( Prma.standalone() ) document.getElementById( "server-help" ).textContent = Prma.t( "word.pane.server_help_standalone" );
    const server = document.getElementById( "server" );
    Pane.showSaved();

    document.getElementById( "style" ).addEventListener( "change" , async function ( event ) {
      try {
        await Prma.saveDocStyle( event.target.value );
        if ( event.target.value ) Prma.setDefaultStyle( event.target.value );
        await Pane.refresh( "refresh-status" );
        Pane.status( "style-status" , Prma.t( "word.pane.style_saved" ) , true );
      } catch ( error ) {
        Pane.status( "style-status" , error.message , false );
      }
    } );
    document.getElementById( "adopt-open" ).addEventListener( "click" , async function () {
      try {
        await Pane.refresh( "refresh-status" );
      } catch ( error ) {
        Pane.status( "refresh-status" , error.message , false );
      }
    } );
    document.getElementById( "refresh" ).addEventListener( "click" , async function () {
      try {
        await Pane.refresh( "refresh-status" );
      } catch ( error ) {
        Pane.status( "refresh-status" , error.message , false );
      }
    } );
    // Saves the address, and the key unless it is left as it was.
    document.getElementById( "save-key" ).addEventListener( "click" , function () {
      const value = document.getElementById( "key" ).value.trim();
      try {
        Prma.setServer( server.value );
      } catch ( error ) {
        Pane.status( "key-status" , error.message , false );
        return;
      }
      if ( value && value !== "••••••••" ) Prma.setApiKey( value );
      Pane.showSaved();
      if ( Prma.apiKey() ) Pane.loadStyles();
    } );
    document.getElementById( "forget-key" ).addEventListener( "click" , function () {
      Prma.setApiKey( "" );
      Prma.setServer( "" );
      Pane.showSaved();
      Pane.status( "key-status" , Prma.t( "word.pane.key_forgotten" ) , true );
    } );
    document.getElementById( "test" ).addEventListener( "click" , async function () {
      Pane.status( "key-status" , Prma.t( "word.pane.testing" ) );
      try {
        const status = await Prma.api( "/api/library/status" );
        Pane.status( "key-status" , Prma.t( "word.pane.test_ok" , { papers: status.papers } ) , true );
      } catch ( error ) {
        Pane.status( "key-status" , Prma.t( "word.pane.test_failed" , { error: error.message } ) , false );
      }
    } );
    if ( !Prma.supported() ) {
      document.getElementById( "style-section" ).hidden = false;
      Pane.status( "style-status" , Prma.oldHostText() , false );
      return;
    }
    if ( Prma.apiKey() ) Pane.loadStyles();
  },
};

Office.onReady( function () { Pane.start(); } );
