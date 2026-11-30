// Dev-only HTTPS front for the Word add-in (scripts/word_dev.sh starts it).
// Office loads add-ins only over https, and the local server speaks plain
// http, so this listens on https://localhost:<port> with the
// office-addin-dev-certs certificate and passes every request through to the
// local PRMA unchanged, Host header included: GET /word/manifest.xml then
// names https://localhost:<port> as the add-in's address. Plain Node, no
// packages. Never use it for anything but this machine.
"use strict";

const fs = require( "fs" );
const http = require( "http" );
const https = require( "https" );

const [ certFile , keyFile , listenPort , target ] = process.argv.slice( 2 );
const upstream = new URL( target );

const server = https.createServer( { cert: fs.readFileSync( certFile ) , key: fs.readFileSync( keyFile ) } , function ( request , response ) {
  // The method and path only: what Word fetched, for debugging the add-in.
  // Never the headers, which carry the API key.
  process.stdout.write( new Date().toISOString().slice( 11 , 19 ) + " " + request.method + " " + request.url.split( "?" )[ 0 ] + "\n" );
  const outgoing = http.request( {
    host: upstream.hostname ,
    port: upstream.port ,
    method: request.method ,
    path: request.url ,
    headers: request.headers ,
  } , function ( reply ) {
    response.writeHead( reply.statusCode , reply.headers );
    reply.pipe( response );
  } );
  outgoing.on( "error" , function ( error ) {
    response.writeHead( 502 , { "content-type": "text/plain" } );
    response.end( "PRMA is not answering at " + target + ": " + error.message + "\n" );
  } );
  request.pipe( outgoing );
} );

server.listen( Number( listenPort ) , "127.0.0.1" , function () {
  process.stdout.write( "Word add-in dev proxy: https://localhost:" + listenPort + " -> " + target + "\n" );
} );
