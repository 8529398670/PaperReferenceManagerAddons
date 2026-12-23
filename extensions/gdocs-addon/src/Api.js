// PRMA References for Google Docs, Slides and Sheets: the connection, the
// text, and the server functions the add-on's pages call through
// google.script.run.
//
// Everyone runs their own Paper Reference Manager, so the add-on carries no
// address. Each person enters their PRMA's address and an API key once, in
// Style & settings; both are kept in their own user properties for this
// add-on (with their Google account, in every document), never in a
// document.
//
// The calls to PRMA are made by the add-on's pages, in the person's browser
// (Client.html), not by Apps Script: a published add-on's own fetches can
// only reach addresses fixed in its manifest. PRMA lets those pages in with
// a narrow CORS rule (AddinCors in app/core/middleware.py). Apps Script only
// reads and writes the document.
"use strict";

const SERVER_PROP = "prma.server";
const KEY_PROP = "prma.apiKey";
const LIST_PROP = "prma.searchList";
const SERVER_PATTERN = /^https:\/\/[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?$/;
const API_KEY_PATTERN = /^[\x21-\x7e]{8,500}$/;

// -- text (STRINGS: language.yaml's gdocs block, in the generated Strings.js) --

function t_( key , values ) {
  let node = strings_();
  String( key ).split( "." ).forEach( function ( part ) { node = node && typeof node === "object" ? node[ part ] : undefined; } );
  let text = typeof node === "string" ? node : "";
  Object.keys( values || {} ).forEach( function ( name ) { text = text.split( "{" + name + "}" ).join( String( values[ name ] ) ); } );
  return text;
}

// -- the connection ------------------------------------------------------------------

function connection_() {
  const props = PropertiesService.getUserProperties();
  return { server: props.getProperty( SERVER_PROP ) || "" , key: props.getProperty( KEY_PROP ) || "" };
}

function connected_() {
  const now = connection_();
  return Boolean( now.server && now.key );
}

// The address as PRMA's origin: https, a host name, maybe a port, no path.
function cleanServer_( value ) {
  const server = String( value || "" ).trim().replace( /\/+$/ , "" );
  if ( !SERVER_PATTERN.test( server ) ) throw new Error( t_( "errors.bad_server" ) );
  return server.toLowerCase();
}

// -- what the pages call (google.script.run) ---------------------------------------

// The person's own address and key, for their own page to call PRMA with.
function connection() {
  return connection_();
}

// Saves the address, and the key unless it is left blank (keep the one
// saved). Returns whether both are now set.
function saveConnection( server , key ) {
  const props = PropertiesService.getUserProperties();
  const clean = cleanServer_( server );
  const newKey = String( key || "" ).trim();
  if ( newKey ) {
    if ( !API_KEY_PATTERN.test( newKey ) ) throw new Error( t_( "errors.bad_key" ) );
    props.setProperty( KEY_PROP , newKey );
  } else if ( !props.getProperty( KEY_PROP ) ) {
    throw new Error( t_( "errors.bad_key" ) );
  }
  props.setProperty( SERVER_PROP , clean );
  return connected_();
}

function forgetConnection() {
  const props = PropertiesService.getUserProperties();
  props.deleteProperty( KEY_PROP );
  props.deleteProperty( SERVER_PROP );
  props.deleteProperty( LIST_PROP );
  return true;
}

// The list the picker searches (its slug), or "" for the whole library.
function searchList_() {
  return PropertiesService.getUserProperties().getProperty( LIST_PROP ) || "";
}

function saveSearchList( slug ) {
  const props = PropertiesService.getUserProperties();
  const list = String( slug || "" ).slice( 0 , 200 );
  if ( list ) props.setProperty( LIST_PROP , list );
  else props.deleteProperty( LIST_PROP );
  return true;
}

function sidebarState() {
  const now = connection_();
  return { server: now.server , hasKey: Boolean( now.key ) , style: docStyle_() };
}

function setDocStyle( style ) {
  saveDocStyle_( String( style || "" ).slice( 0 , 200 ) );
  return true;
}

// The two halves of a refresh, with PRMA asked in between by the page.
function docClusters() {
  return host_().clusters();
}

function applyRender( reply , asked ) {
  return host_().applyRender( reply , asked );
}

// Citations written as text (see Doc.js): the document's text for PRMA to
// read, the spans PRMA recognised to make citations, and the texts the person
// chose to leave alone.
function adoptScan() {
  return host_().adoptScan();
}

function adoptWrap( spans ) {
  return host_().adoptWrap( ( Array.isArray( spans ) ? spans : [] ).slice( 0 , 1000 ) );
}

// Why spans PRMA is sure of would not be taken, without writing anything:
// {skipped: [{reason, index}]}, or null in an editor that cannot tell.
function adoptCheck( spans ) {
  const host = host_();
  return host.adoptCheck ? host.adoptCheck( ( Array.isArray( spans ) ? spans : [] ).slice( 0 , 1000 ) ) : null;
}

function adoptIgnore( text ) {
  addAdoptIgnore_( text );
  return true;
}

function showAdopt() {
  showAdopt_();
  return true;
}

// The picker's Insert: the style first when the document had none, then
// the citation as a placeholder; the picker then refreshes the document.
function insertCitation( keys , style , editId , editName , place ) {
  const clean = cleanKeys_( keys );
  if ( !clean.length ) throw new Error( t_( "errors.no_papers" ) );
  if ( style ) saveDocStyle_( String( style ).slice( 0 , 200 ) );
  host_().placeCitation( clean , editId ? String( editId ) : "" , editName ? String( editName ) : "" , place || null );
  return true;
}

// -- access to this document (Access.html) -------------------------------------------

// The picker needs the person's own token for this add-on.
function pickerToken() {
  return ScriptApp.getOAuthToken();
}

// After the picker: whether this document can now be opened, and if so the
// command that asked for it runs again (it opens its own dialog).
function accessGranted( next ) {
  if ( !fileAccess_() ) return false;
  const commands = { menuAddCitation: menuAddCitation , menuBibliography: menuBibliography , menuRefresh: menuRefresh , menuSidebar: menuSidebar };
  if ( commands[ next ] ) commands[ next ]();
  return true;
}
