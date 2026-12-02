// PRMA References for Google Docs: the Extensions menu and its commands.
// An Editor add-on: onOpen runs before the person has authorised anything,
// so the menu's labels come from the bundled STRINGS, never from PRMA.
// Everything that needs PRMA opens a page (picker, sidebar, progress
// dialog), because only the pages can reach it.
"use strict";

function onOpen( e ) {
  DocumentApp.getUi().createAddonMenu()
    .addItem( t_( "menu.cite" ) , "menuAddCitation" )
    .addItem( t_( "menu.bibliography" ) , "menuBibliography" )
    .addItem( t_( "menu.refresh" ) , "menuRefresh" )
    .addSeparator()
    .addItem( t_( "menu.pane" ) , "menuSidebar" )
    .addToUi();
}

function onInstall( e ) {
  onOpen( e );
}

function alert_( error ) {
  const message = error && error.message ? error.message : String( error || "" );
  DocumentApp.getUi().alert( t_( "menu.name" ) || "PRMA References" , message , DocumentApp.getUi().ButtonSet.OK );
}

// Data for a page, as JSON that is safe inside a <script> element.
function boot_( data ) {
  return JSON.stringify( data ).replace( /</g , "\\u003c" ).replace( /\u2028/g , "\\u2028" ).replace( /\u2029/g , "\\u2029" );
}

function include_( name ) {
  return HtmlService.createHtmlOutputFromFile( name ).getContent();
}

// Add/Edit reference: the picker, with the style step first when the
// document has none. The picker inserts and renders through insertCitation.
function menuAddCitation() {
  try {
    const current = citationAtCursor_();
    const template = HtmlService.createTemplateFromFile( "Picker" );
    template.boot = boot_( {
      strings: STRINGS ,
      keys: current ? current.keys : [] ,
      editId: current ? current.id : "" ,
      editName: current ? current.name : "" ,
      needStyle: !docStyle_() ,
      connected: connected_() ,
    } );
    const page = template.evaluate().setWidth( 640 ).setHeight( 560 );
    DocumentApp.getUi().showModalDialog( page , t_( current ? "picker.title_edit" : "picker.title" ) );
  } catch ( error ) {
    alert_( error );
  }
}

// A small dialog that asks PRMA and writes the reply: Apps Script itself
// cannot reach the person's PRMA (see Api.js).
function showWork_( task ) {
  const template = HtmlService.createTemplateFromFile( "Work" );
  template.boot = boot_( { strings: STRINGS , task: task , connected: connected_() } );
  DocumentApp.getUi().showModalDialog( template.evaluate().setWidth( 420 ).setHeight( 170 ) , t_( "work.title" ) );
}

function menuBibliography() {
  try {
    placeBibliography_();
    showWork_( "bibliography" );
  } catch ( error ) {
    alert_( error );
  }
}

function menuRefresh() {
  try {
    showWork_( "refresh" );
  } catch ( error ) {
    alert_( error );
  }
}

function menuSidebar() {
  const template = HtmlService.createTemplateFromFile( "Sidebar" );
  template.boot = boot_( { strings: STRINGS } );
  DocumentApp.getUi().showSidebar( template.evaluate().setTitle( t_( "pane.title" ) ) );
}

// Pasted citations to check, as a dialog of its own: it looks at the document
// afresh. Opened by the menu's Refresh dialog and the sidebar (Api.js); a
// modal dialog replaces any dialog already open.
function showAdopt_() {
  const template = HtmlService.createTemplateFromFile( "Adopt" );
  template.boot = boot_( { strings: STRINGS , connected: connected_() } );
  DocumentApp.getUi().showModalDialog( template.evaluate().setWidth( 640 ).setHeight( 560 ) , t_( "adopt.title" ) );
}
