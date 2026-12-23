// The sidebar: which signed-in screen is showing.
//
// Every screen is a <section class="view" data-view="name" data-path="/area/name">
// in index.html, and a sidebar link to that path. The URL's path is the only
// state -- back, forward, reload and a pasted link all land on the same
// screen, with no router library. The server serves index.html for exactly
// the paths index.html declares (app/core/static_files.py reads them), so a
// reload works and any other path is still a real 404.
//
// A screen that opens on a thing says so with data-subpaths: /lists/<slug>,
// /paper/<key>, /missing/<key>, /review/missing. Nav.route() gives a screen
// its name and what follows it ("lists/<slug>"), the shape the old #hash had.
//
// A card can have a path too (/account/two-factor): that opens the screen it
// is on and scrolls to it. Links from before screens had paths (#lists/x,
// #users, #two-factor) are turned into their path on load, so old bookmarks
// work.
//
// Whether a screen exists for this user is not decided here. The screen's own
// file un-hides its section (Keys.init shows the All API keys screen, and only
// if the server has them switched on); Nav only offers what was un-hidden. So
// app.js calls Nav.init() last, once every screen has had its say.
//
// After every change of screen Nav sends a "nav" event on window, which is
// how a screen hears it was opened, or opened on another thing.
const Nav = {
  fallback: "lists",
  // Matches Bootstrap's lg breakpoint, where offcanvas-lg becomes a column.
  wide: window.matchMedia( "(min-width: 992px)" ),
  // Collapsed-or-not is a per-browser convenience, like the theme.
  storageKey: "sidebar-collapsed",
  // Old hash links to screens that are now cards on Account: hash -> card id.
  moved: {
    "pin": "pin-panel",
    "two-factor": "two-factor-panel",
    "api-keys": "api-keys-panel",
  },
  // Screens and cards with a path. Only sections: the review rules editor
  // uses data-path on its own form fields.
  pathNodes: "section[data-path]",

  init() {
    Dom.all( "[data-nav]" ).forEach( ( link ) => {
      Dom.show( link , this.available( link.getAttribute( "data-nav" ) ) );
      link.addEventListener( "click" , () => this.closeSidebar() );
    } );
    // Info lists only the screens this person has.
    Dom.all( "[data-info]" ).forEach( ( item ) => Dom.show( item , this.available( item.getAttribute( "data-info" ) ) ) );
    Dom.show( Dom.get( "nav-screen" ) , true );
    // A group heading with nothing left under it goes too.
    Dom.all( ".sidebar-group" ).forEach( function ( group ) {
      Dom.show( group , Dom.all( "[data-nav]:not([hidden])" , group ).length > 0 );
    } );
    // Before the sidebar appears, so a collapsed one never flashes open.
    this.setCollapsed( this.savedCollapsed() );
    Dom.show( Dom.get( "sidebar" ) , true );
    const toggle = Dom.get( "sidebar-toggle" );
    toggle.addEventListener( "click" , () => this.toggleSidebar() );
    Dom.show( toggle , true );

    // Any link to a screen's or card's path changes screen without a page
    // load: the sidebar, and links inside screens (a paper, a list).
    document.addEventListener( "click" , ( event ) => this.follow( event ) );
    // Moving between screens is not an undo step: Back and Forward already
    // are that, and an undo that only changed the screen would get in the way
    // of undoing what was done on it.
    // With a newer build waiting, the switch is a page load instead (fresh.js).
    // An old #link followed while the page is open is a popstate too.
    window.addEventListener( "popstate" , () => {
      this.adoptHash();
      if ( !Fresh.swap() ) this.render();
    } );
    this.adoptHash();
    this.autoHide();
    this.render();
  },

  // A plain click on a link to a path this page shows. A new tab, a
  // download, or a path that is not a screen here is left to the browser.
  follow( event ) {
    if ( event.defaultPrevented || event.button !== 0 ) return;
    if ( event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ) return;
    const link = event.target.closest ? event.target.closest( "a[href^='/']" ) : null;
    if ( !link || link.target || link.hasAttribute( "download" ) ) return;
    const href = link.getAttribute( "href" );
    if ( href.indexOf( "//" ) === 0 || !this.find( this.clean( href ) ) ) return;
    event.preventDefault();
    this.go( href );
  },

  // Undo uses this to go back to the screen an action happened on.
  show( name ) {
    this.go( this.pathOf( name ) );
  },

  // Opens a path ("/paper/KEY") as a new history entry.
  go( path ) {
    const target = this.clean( path );
    if ( target !== this.clean( window.location.pathname ) ) window.history.pushState( null , "" , target );
    if ( !Fresh.swap() ) this.render();
  },

  // Changes the address without a new history entry or a re-render: a
  // screen saying which thing it shows (the list picked on Lists).
  replace( path ) {
    const target = this.clean( path );
    if ( target !== this.clean( window.location.pathname ) ) window.history.replaceState( null , "" , target );
  },

  available( name ) {
    const view = document.querySelector( '.view[data-view="' + name + '"]' );
    return Boolean( view ) && !view.hidden;
  },

  pathOf( name ) {
    const view = document.querySelector( '.view[data-view="' + name + '"]' );
    return view ? view.getAttribute( "data-path" ) : "/";
  },

  // "/admin/users/" and "/admin/users" are the same screen.
  clean( path ) {
    return String( path ).replace( /[?#].*$/ , "" ).replace( /\/+$/ , "" ) || "/";
  },

  // The screen (and card, if the path names one) a path opens, when this user
  // has that screen and the card is showing: {name, card, rest}, where rest
  // is what follows a data-subpaths screen's path (a list's slug, still
  // URL-encoded). null for anything else. With anyScreen, a screen that is
  // still hidden counts too: a screen reading its route as it starts up,
  // before it has shown itself.
  find( path , anyScreen ) {
    let node = Dom.all( this.pathNodes ).find( ( each ) => each.getAttribute( "data-path" ) === path );
    let rest = "";
    if ( !node ) {
      node = Dom.all( "section[data-subpaths]" ).find( ( each ) => path.indexOf( each.getAttribute( "data-subpaths" ) + "/" ) === 0 );
      if ( node ) rest = path.slice( node.getAttribute( "data-subpaths" ).length + 1 );
    }
    const view = node && node.closest( ".view" );
    if ( !view || ( !anyScreen && !this.available( view.getAttribute( "data-view" ) ) ) ) return null;
    if ( node !== view && node.hidden && !anyScreen ) return null;
    return { name: view.getAttribute( "data-view" ) , card: node === view ? null : node , rest: rest };
  },

  // A path naming a screen this user does not have (an admin link opened by a
  // non-admin, a typo, or just "/") shows the fallback screen rather than nothing.
  current() {
    const found = this.find( this.clean( window.location.pathname ) );
    return found ? found.name : this.fallback;
  },

  // The open screen's name and what it is open on, in the shape the old
  // #hash had: "lists/<slug>", "paper/<key>/<part>", "review/missing". The
  // parts are still URL-encoded. "" on a path that is no screen ("/"), until
  // render() has put the fallback screen's path in the address.
  route() {
    const found = this.find( this.clean( window.location.pathname ) , true );
    if ( !found ) return "";
    return found.rest ? found.name + "/" + found.rest : found.name;
  },

  // A link from before screens had paths: #lists/<slug>, #users, #two-factor,
  // #two-factor-panel. Swapped for the path, in place, so Back does not
  // return to it. Runs as soon as this file loads (below), before any screen
  // starts and reads its route.
  adoptHash() {
    // The old /research-log path (and anything under it) is the Research log pane of Import.
    const here = window.location.pathname;
    if ( here === "/research-log" || here.indexOf( "/research-log/" ) === 0 ) window.history.replaceState( null , "" , "/import/research-log" );
    let old = window.location.hash.replace( /^#/ , "" );
    if ( old === "" ) return;
    // The Library screen became the Library entry on Lists.
    if ( old === "library" ) old = "lists/library";
    // The Research log moved into the Import screen.
    if ( old === "research-log" || old.indexOf( "research-log/" ) === 0 ) {
      window.history.replaceState( null , "" , "/import/research-log" );
      return;
    }
    const slash = old.indexOf( "/" );
    const name = slash < 0 ? old : old.slice( 0 , slash );
    const view = document.querySelector( '.view[data-view="' + CSS.escape( name ) + '"]' );
    if ( view && view.getAttribute( "data-path" ) ) {
      const sub = slash < 0 ? "" : old.slice( slash );
      window.history.replaceState( null , "" , view.getAttribute( "data-path" ) + ( sub && view.hasAttribute( "data-subpaths" ) ? sub : "" ) );
      return;
    }
    const id = Object.prototype.hasOwnProperty.call( this.moved , old ) ? this.moved[ old ] : old;
    const node = document.getElementById( id );
    const path = node && node.matches( this.pathNodes ) && node.getAttribute( "data-path" );
    if ( path ) window.history.replaceState( null , "" , path );
  },

  // The screens that do this are each person's to pick on Appearance
  // (account sidebar_folds, themes_editor.js); none until they do.
  // On those, on a wide window, the sidebar shows when the screen is opened
  // and folds away once the reader starts scrolling down it, giving the screen
  // the width. Not remembered (the menu button's choice is, see saveCollapsed): the next
  // screen opened shows it again. Any scroll on the screen counts -- the page,
  // or a table's own rows -- but not the sidebar's, a menu's or a dialog's.
  folds: [],

  setFolds( screens ) {
    this.folds = screens || [];
    this.hideArmed = false;
  },

  autoHide() {
    this.hideArmed = false;
    document.addEventListener( "scroll" , ( event ) => {
      if ( !this.hideArmed || !this.wide.matches ) return;
      const target = event.target === document ? document.scrollingElement : event.target;
      if ( !target || !( target === document.scrollingElement || target.closest( ".app-main" ) ) ) return;
      if ( target.closest && target.closest( ".dropdown-menu, .modal" ) ) return;
      if ( target.scrollTop < 60 ) return;
      this.hideArmed = false;
      this.setCollapsed( true );
    } , { capture: true , passive: true } );
  },

  // A screen was opened: the sidebar back as the reader left it, and ready to
  // fold away on the screens picked for it.
  armAutoHide( name ) {
    const collapsed = this.savedCollapsed();
    this.setCollapsed( collapsed );
    this.hideArmed = !collapsed && this.folds.includes( name );
  },

  // Each screen's one-line summary in the top bar, beside its name (the
  // Library entry's paper count). Kept per screen and shown while it is showing.
  summaries: {},

  summary( name , text ) {
    this.summaries[ name ] = text || "";
    if ( this.shown === name ) Dom.text( Dom.get( "nav-screen-summary" ) , this.summaries[ name ] );
  },

  render() {
    const found = this.find( this.clean( window.location.pathname ) );
    const name = found ? found.name : this.fallback;
    // The address bar says where they are, also after "/" or an unknown path.
    if ( !found ) window.history.replaceState( null , "" , this.pathOf( name ) );
    if ( name !== this.shown ) this.armAutoHide( name );
    Track.nav( name );
    Dom.all( ".view" ).forEach( function ( view ) {
      view.classList.toggle( "view-active" , view.getAttribute( "data-view" ) === name );
    } );
    Dom.all( "[data-nav]" ).forEach( function ( link ) {
      const active = link.getAttribute( "data-nav" ) === name;
      link.classList.toggle( "active" , active );
      if ( active ) link.setAttribute( "aria-current" , "page" );
      else link.removeAttribute( "aria-current" );
    } );
    if ( found && found.card ) Dom.reveal( found.card , "start" );
    else {
      Dom.movedOnPurpose();
      window.scrollTo( 0 , 0 );
    }
    this.announce( name );
    window.dispatchEvent( new CustomEvent( "nav" , { detail: { screen: name , route: this.route() } } ) );
  },

  // Changing screen reloads nothing, so nothing tells a screen reader or the
  // browser's tab that anything happened. The title names the screen, and the
  // focus moves to its heading, except on load, when it belongs to the page.
  announce( name ) {
    const view = document.querySelector( '.view[data-view="' + name + '"]' );
    const heading = view && view.querySelector( "h2" );
    if ( !heading ) return;
    // The top bar names the screen. The paper screen's heading is the paper's
    // title, so it names itself with data-nav-title instead.
    const key = view.getAttribute( "data-nav-title" );
    Dom.text( Dom.get( "nav-screen-title" ) , key ? I18n.get( key ) : heading.textContent );
    Dom.text( Dom.get( "nav-screen-summary" ) , this.summaries[ name ] || "" );
    const title = I18n.get( "nav.page_title" );
    if ( title !== "" ) document.title = title.replace( "{screen}" , heading.textContent ).replace( "{app}" , I18n.get( "app.title" ) );
    const moved = this.shown !== undefined && this.shown !== name;
    this.shown = name;
    if ( !moved ) return;
    heading.setAttribute( "tabindex" , "-1" );
    heading.focus( { preventScroll: true } );
  },

  // The menu button: on a wide screen it folds the sidebar column away and
  // back; on a phone it slides the panel in and out. Only the folding is
  // undoable: the phone panel is gone again as soon as a screen is picked.
  toggleSidebar() {
    // The reader is choosing: no folding it away under them this visit.
    this.hideArmed = false;
    if ( this.wide.matches ) {
      const collapsed = !document.documentElement.classList.contains( "sidebar-collapsed" );
      Undo.run( {
        label: I18n.get( "undo.sidebar" ),
        screen: null,
        do: () => this.saveCollapsed( collapsed ),
        undo: () => this.saveCollapsed( !collapsed ),
      } );
    } else if ( window.bootstrap ) {
      bootstrap.Offcanvas.getOrCreateInstance( Dom.get( "sidebar" ) ).toggle();
    }
  },

  setCollapsed( collapsed ) {
    document.documentElement.classList.toggle( "sidebar-collapsed" , collapsed );
    Dom.get( "sidebar-toggle" ).setAttribute( "aria-expanded" , String( !collapsed ) );
  },

  saveCollapsed( collapsed ) {
    this.setCollapsed( collapsed );
    try {
      if ( collapsed ) window.localStorage.setItem( this.storageKey , "1" );
      else window.localStorage.removeItem( this.storageKey );
    } catch ( error ) { /* storage blocked: it just is not remembered */ }
  },

  savedCollapsed() {
    try {
      return window.localStorage.getItem( this.storageKey ) === "1";
    } catch ( error ) {
      return false;
    }
  },

  // On a phone the sidebar is a slide-in panel; picking a screen closes it,
  // including the one already showing.
  closeSidebar() {
    const panel = window.bootstrap && bootstrap.Offcanvas.getInstance( Dom.get( "sidebar" ) );
    if ( panel ) panel.hide();
  },
};

// index.html's sections are all parsed by the time this file runs.
Nav.adoptHash();
