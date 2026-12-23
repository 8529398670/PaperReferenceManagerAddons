// The Add/Edit Reference dialog. Empty search: the papers added to the
// library most recently. Typing searches the library. "Search in" narrows
// both to one list, remembered for next time. Clicking a paper adds
// it to the citation; Enter (or Insert) sends the keys back to commands.js.
// When the document has no style yet, the style is picked here first.
"use strict";

const Picker = {
  chosen: [],          // [{key, line}] in citing order
  known: {},           // key -> paper, for the chips
  needStyle: false,
  editing: false,
  list: "",            // the slug searched, "" for the whole library
  timer: 0,
  asked: 0,

  send( message ) {
    Office.context.ui.messageParent( JSON.stringify( message ) );
  },

  label( paper ) {
    const line = Prma.paperLine( paper );
    return line.who ? line.who : line.title;
  },

  drawChosen() {
    const box = document.getElementById( "chosen" );
    box.replaceChildren();
    Picker.chosen.forEach( function ( key ) {
      const paper = Picker.known[ key ] || { key: key };
      const chip = Prma.el( "span" , "badge text-bg-primary d-inline-flex align-items-center gap-1 chip" );
      chip.appendChild( Prma.el( "span" , "" , Picker.label( paper ) ) );
      const remove = Prma.el( "button" , "btn-close btn-close-white chip-x" );
      remove.type = "button";
      remove.setAttribute( "aria-label" , Prma.t( "word.picker.remove" ) );
      remove.addEventListener( "click" , function () {
        Picker.chosen = Picker.chosen.filter( function ( other ) { return other !== key; } );
        Picker.drawChosen();
      } );
      chip.appendChild( remove );
      box.appendChild( chip );
    } );
    document.getElementById( "chosen-box" ).hidden = Picker.chosen.length === 0;
    const button = document.getElementById( "insert" );
    button.textContent = Prma.t( Picker.editing ? "word.picker.update" : "word.picker.insert" );
    button.disabled = !Picker.ready();
  },

  ready() {
    if ( Picker.needStyle && !document.getElementById( "style" ).value ) return false;
    return Picker.chosen.length > 0;
  },

  drawPapers( papers , label ) {
    document.getElementById( "list-label" ).textContent = label;
    const list = document.getElementById( "papers" );
    list.replaceChildren();
    if ( !papers.length ) {
      list.appendChild( Prma.el( "li" , "list-group-item small text-body-secondary" , Prma.t( Picker.list ? "word.picker.no_results_list" : "word.picker.no_results" ) ) );
      return;
    }
    papers.forEach( function ( paper ) {
      const id = Prma.paperId( paper );
      Picker.known[ id ] = paper;
      const line = Prma.paperLine( paper );
      const item = Prma.el( "li" , "list-group-item list-group-item-action paper" );
      item.tabIndex = 0;
      if ( Picker.chosen.includes( id ) ) item.classList.add( "active" );
      item.appendChild( Prma.el( "div" , "paper-title" , line.title ) );
      item.appendChild( Prma.el( "div" , "small paper-meta" , [ line.who , line.journal ].filter( Boolean ).join( " · " ) ) );
      function toggle() {
        if ( Picker.chosen.includes( id ) ) {
          Picker.chosen = Picker.chosen.filter( function ( key ) { return key !== id; } );
          item.classList.remove( "active" );
        } else {
          Picker.chosen.push( id );
          item.classList.add( "active" );
        }
        Picker.drawChosen();
        document.getElementById( "search" ).focus();
      }
      item.addEventListener( "click" , toggle );
      item.addEventListener( "keydown" , function ( event ) {
        if ( event.key === " " ) {
          event.preventDefault();
          toggle();
        }
      } );
      list.appendChild( item );
    } );
  },

  // Fills "Search in" with the library and the lists. It stays hidden, and the
  // whole library is searched, when PRMA has no lists or is too old to search
  // one (404). A saved list that is gone falls back to the library.
  async loadLists() {
    let lists = [];
    try {
      lists = ( await Prma.api( "/api/papers/lists" ) ).lists || [];
    } catch ( error ) {
      // load() shows the error, if it is one.
    }
    const select = document.getElementById( "lists" );
    select.replaceChildren( new Option( Prma.t( "word.picker.whole_library" ) , "" ) );
    [ "list" , "scratch" ].forEach( function ( kind ) {
      const some = lists.filter( function ( list ) { return ( list.kind === "scratch" ) === ( kind === "scratch" ); } );
      if ( !some.length ) return;
      const group = document.createElement( "optgroup" );
      group.label = Prma.t( kind === "scratch" ? "word.picker.scratch_lists" : "word.picker.lists" );
      some.forEach( function ( list ) { group.appendChild( new Option( list.name + " (" + list.count + ")" , list.slug ) ); } );
      select.appendChild( group );
    } );
    const known = lists.some( function ( list ) { return list.slug === Picker.list; } );
    if ( !known ) Picker.list = "";
    select.value = Picker.list;
    document.getElementById( "lists-box" ).hidden = !lists.length;
  },

  async load( query ) {
    const ticket = ++Picker.asked;
    document.getElementById( "list-label" ).textContent = Prma.t( "word.picker.loading" );
    const on = Picker.list ? "&on=" + encodeURIComponent( Picker.list ) : "";
    try {
      let papers;
      if ( !query ) {
        papers = ( await Prma.api( "/api/papers/recent?limit=30" + on ) ).papers;
      } else {
        const q = encodeURIComponent( query.slice( 0 , 300 ) );
        papers = ( await Prma.api( "/api/papers?limit=25&q=" + q + on ) ).papers;
        // A half-remembered title, typos and all, or a DOI.
        if ( !papers.length ) papers = ( await Prma.api( "/api/papers?limit=25&mode=title&q=" + q + on ) ).papers;
      }
      if ( ticket !== Picker.asked ) return;
      Picker.drawPapers( papers , Prma.t( query ? "word.picker.results" : "word.picker.recent" ) );
    } catch ( error ) {
      if ( ticket !== Picker.asked ) return;
      document.getElementById( "list-label" ).textContent = error.message;
      if ( error.kind === "no_key" || error.kind === "unauthorized" ) document.getElementById( "no-key" ).hidden = false;
    }
  },

  async loadStyles() {
    const select = document.getElementById( "style" );
    select.replaceChildren( new Option( Prma.t( "word.pane.style_none" ) , "" ) );
    try {
      const reply = await Prma.api( "/api/cite/styles" );
      reply.styles.filter( function ( style ) { return style.ok; } ).forEach( function ( style ) {
        select.appendChild( new Option( style.title , style.id ) );
      } );
      if ( reply.default ) select.value = reply.default;
    } catch ( error ) {
      // load() shows the error.
    }
    Picker.drawChosen();
  },

  // Papers already in the citation being edited, for their chips.
  async loadChosen() {
    await Promise.all( Picker.chosen.map( async function ( key ) {
      try {
        const reply = await Prma.api( "/api/paper?key=" + encodeURIComponent( key ) );
        Picker.known[ key ] = reply.paper;
      } catch ( error ) {
        Picker.known[ key ] = { key: key , title: key };
      }
    } ) );
    Picker.drawChosen();
  },

  submit() {
    if ( !Picker.ready() ) return;
    const message = { action: "insert" , keys: Picker.chosen.slice() };
    if ( Picker.needStyle ) message.style = document.getElementById( "style" ).value;
    Picker.send( message );
  },

  async start() {
    await Prma.loadText();
    I18n.apply( document );
    const params = new URLSearchParams( window.location.hash.slice( 1 ) );
    Picker.chosen = ( params.get( "keys" ) || "" ).split( Prma.SEPARATOR ).filter( function ( key ) { return Prma.KEY_PATTERN.test( key ); } );
    Picker.editing = Picker.chosen.length > 0;
    Picker.needStyle = params.get( "style" ) === "1";
    document.getElementById( "style-step" ).hidden = !Picker.needStyle;
    const search = document.getElementById( "search" );
    Picker.list = Prma.searchList();
    // Searches wait for the lists only when one of them is to be searched.
    const connected = Prma.askParent();
    const listed = connected.then( function () { return Prma.apiKey() ? Picker.loadLists() : null; } );
    const ready = Picker.list ? listed : connected;
    search.addEventListener( "input" , function () {
      window.clearTimeout( Picker.timer );
      Picker.timer = window.setTimeout( async function () {
        await ready;
        Picker.load( search.value.trim() );
      } , 250 );
    } );
    document.addEventListener( "keydown" , function ( event ) {
      if ( event.key === "Enter" && !event.isComposing ) {
        event.preventDefault();
        Picker.submit();
      } else if ( event.key === "Escape" ) {
        Picker.send( { action: "cancel" } );
      }
    } );
    document.getElementById( "style" ).addEventListener( "change" , Picker.drawChosen );
    document.getElementById( "lists" ).addEventListener( "change" , function ( event ) {
      Picker.list = event.target.value;
      Prma.setSearchList( Picker.list );
      window.clearTimeout( Picker.timer );
      Picker.load( search.value.trim() );
      search.focus();
    } );
    document.getElementById( "insert" ).addEventListener( "click" , Picker.submit );
    document.getElementById( "cancel" ).addEventListener( "click" , function () { Picker.send( { action: "cancel" } ); } );
    Picker.drawChosen();
    search.focus();
    document.getElementById( "list-label" ).textContent = Prma.t( "word.picker.loading" );
    await connected;
    document.getElementById( "no-key" ).hidden = Boolean( Prma.apiKey() );
    if ( Picker.needStyle ) Picker.loadStyles();
    if ( Picker.editing ) Picker.loadChosen();
    await ready;
    if ( !search.value.trim() ) Picker.load( "" );
  },
};

Office.onReady( function () { Picker.start(); } );
