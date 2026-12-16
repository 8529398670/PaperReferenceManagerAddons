// The Pasted citations dialog: the citations written as text that Refresh
// was not sure of. For each, pick the paper every part of it cites (from the
// papers it may be, or a search), or mark it to leave as text. Apply sends
// the choices back to the page that opened the dialog (commands.js or the
// pane), which makes them references and refreshes: a dialog cannot reach
// the document itself. The page hands the citations over in its answer to
// Prma.askParent, or in localStorage (Prma.ADOPT_STORE) where that is missing.
"use strict";

const Adopt = {
  cards: [],   // [{span, chosen: [id per item], leave, node}]

  send( message ) {
    Office.context.ui.messageParent( JSON.stringify( message ) );
  },

  reason( span ) {
    if ( span.stuck ) return Prma.t( "word.pane.adopt_stuck_" + ( span.reason || "changed" ) ) || Prma.t( "word.pane.adopt_stuck_changed" );
    return Prma.t( span.status === "none" ? "word.pane.adopt_none" : "word.pane.adopt_unsure" );
  },

  ready( card ) {
    return !card.span.stuck && card.chosen.every( Boolean );
  },

  // What Apply would do, and whether there is anything for it to do.
  update() {
    const picks = Adopt.cards.filter( function ( card ) { return !card.leave && Adopt.ready( card ); } ).length;
    const leave = Adopt.cards.filter( function ( card ) { return card.leave; } ).length;
    const replace = document.getElementById( "reflist-replace" ).checked;
    document.getElementById( "apply" ).disabled = !( picks || leave || replace );
    document.getElementById( "summary" ).textContent = picks || leave || replace ? "" : Prma.t( "word.adopt.nothing" );
    Adopt.cards.forEach( function ( card ) { card.node.classList.toggle( "opacity-50" , card.leave ); } );
  },

  card( span ) {
    const card = { span: span , leave: false , node: Prma.el( "div" , "border rounded p-2" ) };
    card.chosen = span.items.map( function ( item ) {
      return item.candidates.length === 1 && item.candidates[ 0 ].title ? Prma.paperId( item.candidates[ 0 ] ) : "";
    } );
    const head = Prma.el( "div" , "d-flex align-items-start gap-2" );
    const label = Prma.el( "div" , "flex-grow-1" );
    label.appendChild( Prma.el( "div" , "small fw-semibold text-break" , "“" + span.text + "”" ) );
    label.appendChild( Prma.el( "div" , "small text-body-secondary" , Adopt.reason( span ) ) );
    head.appendChild( label );
    const leave = Prma.el( "button" , "btn btn-outline-secondary btn-sm text-nowrap" , Prma.t( "word.adopt.leave" ) );
    leave.type = "button";
    leave.setAttribute( "aria-pressed" , "false" );
    leave.addEventListener( "click" , function () {
      card.leave = !card.leave;
      leave.classList.toggle( "active" , card.leave );
      leave.setAttribute( "aria-pressed" , String( card.leave ) );
      Adopt.update();
    } );
    head.appendChild( leave );
    card.node.appendChild( head );
    if ( !span.stuck ) {
      span.items.forEach( function ( item , index ) {
        card.node.appendChild( Adopt.item( span , item , card.chosen[ index ] , function ( id ) {
          card.chosen[ index ] = id;
          Adopt.update();
        } ) );
      } );
    }
    return card;
  },

  // One paper a citation names: the papers it may be, and a search box.
  item( span , item , initial , pick ) {
    const box = Prma.el( "div" , "mt-1" );
    if ( span.items.length > 1 ) box.appendChild( Prma.el( "div" , "small" , item.text ) );
    if ( item.hint ) box.appendChild( Prma.el( "div" , "small text-body-secondary text-break" , Prma.t( "word.pane.adopt_hint" , { entry: item.hint } ) ) );
    const group = Prma.el( "div" , "list-group list-group-flush small" );
    const found = Prma.el( "div" , "list-group list-group-flush small" );
    let current = initial || "";
    const row = function ( paper ) {
      const line = Prma.paperLine( paper );
      const button = Prma.el( "button" , "list-group-item list-group-item-action py-1 px-2" );
      button.type = "button";
      button.dataset.id = Prma.paperId( paper );
      button.appendChild( Prma.el( "div" , "fw-medium" , line.title ) );
      button.appendChild( Prma.el( "div" , "text-body-secondary" , line.who ) );
      button.classList.toggle( "active" , button.dataset.id === current );
      button.addEventListener( "click" , function () {
        current = button.dataset.id;
        box.querySelectorAll( ".list-group-item" ).forEach( function ( other ) { other.classList.toggle( "active" , other.dataset.id === current ); } );
        pick( current );
      } );
      return button;
    };
    item.candidates.filter( function ( paper ) { return paper.title; } ).forEach( function ( paper ) { group.appendChild( row( paper ) ); } );
    box.appendChild( group );
    const search = Prma.el( "input" , "form-control form-control-sm mt-1" );
    search.type = "search";
    search.placeholder = Prma.t( "word.picker.search_placeholder" );
    let timer = 0;
    let asked = 0;
    search.addEventListener( "input" , function () {
      window.clearTimeout( timer );
      timer = window.setTimeout( async function () {
        const query = search.value.trim().slice( 0 , 300 );
        const ticket = ++asked;
        if ( !query ) {
          found.replaceChildren();
          return;
        }
        try {
          const q = encodeURIComponent( query );
          let papers = ( await Prma.api( "/api/papers?limit=5&q=" + q ) ).papers;
          if ( !papers.length ) papers = ( await Prma.api( "/api/papers?limit=5&mode=title&q=" + q ) ).papers;
          if ( ticket !== asked ) return;
          found.replaceChildren();
          papers.forEach( function ( paper ) { found.appendChild( row( paper ) ); } );
          if ( !papers.length ) found.appendChild( Prma.el( "div" , "small text-body-secondary px-2" , Prma.t( "word.picker.no_results" ) ) );
        } catch ( error ) {
          if ( ticket === asked ) found.replaceChildren( Prma.el( "div" , "small text-danger px-2" , error.message ) );
        }
      } , 250 );
    } );
    box.appendChild( search );
    box.appendChild( found );
    return box;
  },

  apply() {
    const picks = [];
    const leave = [];
    Adopt.cards.forEach( function ( card ) {
      if ( card.leave ) {
        leave.push( card.span.text );
      } else if ( Adopt.ready( card ) ) {
        const keys = card.chosen.filter( function ( id , index ) { return card.chosen.indexOf( id ) === index; } );
        picks.push( { span: card.span , keys: keys } );
      }
    } );
    Adopt.send( { action: "apply" , picks: picks , leave: leave , replaceReflist: document.getElementById( "reflist-replace" ).checked } );
  },

  async start() {
    await Prma.loadText();
    I18n.apply( document );
    const answer = await Prma.askParent();
    let handed = answer && answer.adopt || null;
    if ( !handed ) {
      try {
        handed = JSON.parse( window.localStorage.getItem( Prma.ADOPT_STORE ) || "null" );
      } catch ( error ) {
        handed = null;
      }
    }
    const asks = handed && Array.isArray( handed.asks ) ? handed.asks : [];
    const list = document.getElementById( "asks" );
    Adopt.cards = asks.map( Adopt.card );
    Adopt.cards.forEach( function ( card ) { list.appendChild( card.node ); } );
    if ( handed && handed.reflist ) {
      document.getElementById( "reflist" ).hidden = false;
      document.getElementById( "reflist-text" ).textContent = Prma.t( "word.pane.reflist_found" , { total: handed.reflist.total , matched: handed.reflist.matched } );
      document.getElementById( "reflist-choice" ).hidden = !handed.canReplace;
    }
    document.getElementById( "reflist-replace" ).addEventListener( "change" , Adopt.update );
    document.getElementById( "apply" ).addEventListener( "click" , Adopt.apply );
    document.getElementById( "cancel" ).addEventListener( "click" , function () { Adopt.send( { action: "cancel" } ); } );
    document.addEventListener( "keydown" , function ( event ) {
      if ( event.key === "Escape" ) Adopt.send( { action: "cancel" } );
    } );
    Adopt.update();
  },
};

Office.onReady( function () { Adopt.start(); } );
