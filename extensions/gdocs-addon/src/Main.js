// PRMA References for Google Docs, Google Slides and Google Sheets: the
// Extensions menu and its commands.
// An Editor add-on: onOpen runs before the person has authorised anything,
// so the menu's labels come from the bundled STRINGS, never from PRMA.
// Everything that needs PRMA opens a page (picker, sidebar, progress
// dialog), because only the pages can reach it.
//
// Scopes in Slides: presentations.currentonly (SlidesApp, this presentation
// only). In Sheets: spreadsheets.currentonly (SpreadsheetApp, this
// spreadsheet only). In Docs: documents.currentonly (DocumentApp, this document only) and
// drive.file (the Docs REST API, only files the person chose). drive.file
// does not cover the open document by itself, so the first command in a
// document opens Google's file picker, pre-set to this document
// (Access.html); choosing it grants access to this one file, once.
"use strict";

// The Cloud project's number: the picker grants drive.file to this app.
const PICKER_APP_ID = "1062862108013";

// Whether the REST API may open this document (drive.file granted for it).
function fileAccess_() {
  try {
    Docs.Documents.get( docId_() , { fields: "documentId" } );
    return true;
  } catch ( error ) {
    return false;
  }
}

// True when the command may go on; otherwise opens the access dialog, which
// runs the command `next` once this document is chosen.
function gate_( next ) {
  if ( !onDocs_() || fileAccess_() ) return true;
  const template = HtmlService.createTemplateFromFile( "Access" );
  template.boot = boot_( { strings: strings_() , next: next , fileId: docId_() , appId: PICKER_APP_ID } );
  ui_().showModalDialog( template.evaluate().setWidth( 720 ).setHeight( 520 ) , t_( "access.title" ) );
  return false;
}

function onOpen( e ) {
  ui_().createAddonMenu()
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
  ui_().alert( t_( "menu.name" ) || "PRMA References" , message , ui_().ButtonSet.OK );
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
    if ( !gate_( "menuAddCitation" ) ) return;
    // In Slides a new citation has no keys yet, only its place.
    const current = host_().citationAtCursor();
    const editing = Boolean( current && current.keys.length );
    const template = HtmlService.createTemplateFromFile( "Picker" );
    template.boot = boot_( {
      strings: strings_() ,
      styles: STYLES ,
      keys: current ? current.keys : [] ,
      editId: current ? current.id : "" ,
      editName: current ? current.name : "" ,
      place: current && current.place || null ,
      needStyle: !docStyle_() ,
      connected: connected_() ,
      searchList: searchList_() ,
    } );
    const page = template.evaluate().setWidth( 640 ).setHeight( 560 );
    ui_().showModalDialog( page , t_( editing ? "picker.title_edit" : "picker.title" ) );
  } catch ( error ) {
    alert_( error );
  }
}

// A small dialog that asks PRMA and writes the reply: Apps Script itself
// cannot reach the person's PRMA (see Api.js).
function showWork_( task ) {
  const template = HtmlService.createTemplateFromFile( "Work" );
  template.boot = boot_( { strings: strings_() , task: task , connected: connected_() } );
  ui_().showModalDialog( template.evaluate().setWidth( 420 ).setHeight( 170 ) , t_( "work.title" ) );
}

function menuBibliography() {
  try {
    if ( !gate_( "menuBibliography" ) ) return;
    host_().placeBibliography();
    showWork_( "bibliography" );
  } catch ( error ) {
    alert_( error );
  }
}

function menuRefresh() {
  try {
    if ( !gate_( "menuRefresh" ) ) return;
    showWork_( "refresh" );
  } catch ( error ) {
    alert_( error );
  }
}

function menuSidebar() {
  try {
    if ( !gate_( "menuSidebar" ) ) return;
    const template = HtmlService.createTemplateFromFile( "Sidebar" );
    template.boot = boot_( { strings: strings_() , styles: STYLES } );
    ui_().showSidebar( template.evaluate().setTitle( t_( "pane.title" ) ) );
  } catch ( error ) {
    alert_( error );
  }
}

// Pasted citations to check, as a dialog of its own: it looks at the document
// afresh. Opened by the menu's Refresh dialog and the sidebar (Api.js); a
// modal dialog replaces any dialog already open.
function showAdopt_() {
  const template = HtmlService.createTemplateFromFile( "Adopt" );
  template.boot = boot_( { strings: strings_() , connected: connected_() } );
  ui_().showModalDialog( template.evaluate().setWidth( 640 ).setHeight( 560 ) , t_( "adopt.title" ) );
}
