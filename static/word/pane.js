// The Style & Settings pane: the document's citation style, a refresh that
// lists papers that could not be cited, and the API key for this computer.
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
    try {
      const reply = await Prma.api( "/api/cite/styles" );
      reply.styles.filter( function ( style ) { return style.ok; } ).forEach( function ( style ) {
        select.appendChild( new Option( style.title , style.id ) );
      } );
    } catch ( error ) {
      Pane.status( "style-status" , error.message , false );
    }
    select.value = Prma.docStyle();
  },

  async refresh( statusId ) {
    const reply = await Prma.refresh();
    Pane.status( statusId , Prma.t( "word.pane.refreshed" , { citations: reply.count } ) , true );
    const list = document.getElementById( "missing" );
    list.replaceChildren();
    ( reply.missing || [] ).forEach( function ( key ) { list.appendChild( Prma.el( "li" , "" , key ) ); } );
    document.getElementById( "missing-box" ).hidden = !( reply.missing || [] ).length;
    return reply;
  },

  async start() {
    await Prma.loadText();
    I18n.apply( document );
    document.getElementById( "server" ).textContent = window.location.origin;
    document.getElementById( "key" ).value = Prma.apiKey() ? "••••••••" : "";

    document.getElementById( "style" ).addEventListener( "change" , async function ( event ) {
      try {
        await Prma.saveDocStyle( event.target.value );
        await Pane.refresh( "refresh-status" );
        Pane.status( "style-status" , Prma.t( "word.pane.style_saved" ) , true );
      } catch ( error ) {
        Pane.status( "style-status" , error.message , false );
      }
    } );
    document.getElementById( "refresh" ).addEventListener( "click" , async function () {
      try {
        await Pane.refresh( "refresh-status" );
      } catch ( error ) {
        Pane.status( "refresh-status" , error.message , false );
      }
    } );
    document.getElementById( "save-key" ).addEventListener( "click" , function () {
      const value = document.getElementById( "key" ).value.trim();
      if ( !value || value === "••••••••" ) return;
      Prma.setApiKey( value );
      document.getElementById( "key" ).value = "••••••••";
      Pane.status( "key-status" , Prma.t( "word.pane.key_saved" ) , true );
      Pane.loadStyles();
    } );
    document.getElementById( "forget-key" ).addEventListener( "click" , function () {
      Prma.setApiKey( "" );
      document.getElementById( "key" ).value = "";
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
    if ( !Office.context.requirements.isSetSupported( "WordApi" , "1.3" ) ) {
      Pane.status( "style-status" , Prma.t( "word.errors.old_word" ) , false );
      return;
    }
    if ( Prma.apiKey() ) Pane.loadStyles();
  },
};

Office.onReady( function () { Pane.start(); } );
