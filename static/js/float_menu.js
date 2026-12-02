// A small menu that opens where it is asked: at the pointer for a right-click,
// or under a button. One Bootstrap .dropdown-menu on <body>, kept on screen,
// closed by Escape, a click elsewhere, a scroll or a resize; the arrow keys
// step through its items. The tag menu and the paper menu (tag_menu.js,
// paper_menu.js) each have one.
//
//   const menu = new FloatMenu( "tag-menu" , { keepOpen: ( event ) => ... } );
//   menu.open( x , y , [ ...items ] );   menu.close( true );
//   FloatMenu.item( "bi-pencil" , "Rename" , () => ... , "danger" )
//
// keepOpen( pointerdown ): true leaves it open (a right-click that will open
// it somewhere else).
class FloatMenu {
  constructor( className , options ) {
    this.options = options || {};
    this.returnTo = null;
    this.menu = Dom.el( "div" , { class: "dropdown-menu shadow float-menu " + className , attrs: { role: "menu" , tabindex: "-1" } } );
    document.body.appendChild( this.menu );
    document.addEventListener( "pointerdown" , ( event ) => {
      if ( this.options.keepOpen && this.options.keepOpen( event ) ) return;
      if ( this.isOpen() && !this.menu.contains( event.target ) ) this.close( false );
    } , true );
    document.addEventListener( "keydown" , ( event ) => {
      if ( !this.isOpen() ) return;
      if ( event.key === "Escape" ) {
        event.preventDefault();
        event.stopPropagation();
        this.close( true );
      } else if ( event.key === "ArrowDown" || event.key === "ArrowUp" ) {
        event.preventDefault();
        this.step( event.key === "ArrowDown" ? 1 : -1 );
      }
    } , true );
    // It belongs to a spot on the screen; once that moves, it goes.
    window.addEventListener( "resize" , () => this.close( false ) );
    document.addEventListener( "scroll" , ( event ) => {
      if ( this.isOpen() && !this.menu.contains( event.target ) ) this.close( false );
    } , { capture: true , passive: true } );
  }

  isOpen() {
    return this.menu.classList.contains( "show" );
  }

  close( refocus ) {
    if ( !this.isOpen() ) return;
    this.menu.classList.remove( "show" );
    if ( this.options.onClose ) this.options.onClose();
    if ( refocus && this.returnTo && this.returnTo.isConnected ) this.returnTo.focus( { preventScroll: true } );
  }

  step( by ) {
    const items = Array.from( this.menu.querySelectorAll( ".dropdown-item:not(:disabled), .tag-swatch, input" ) );
    if ( !items.length ) return;
    const at = items.indexOf( document.activeElement );
    items[ ( at + by + items.length ) % items.length ].focus();
  }

  // Draws parts into the menu and shows it at x, y (flipped left or up when
  // it would run off an edge), the first item focused.
  open( x , y , parts ) {
    this.returnTo = document.activeElement;
    const menu = this.menu;
    if ( parts ) menu.replaceChildren( ...parts );
    menu.style.left = "0px";
    menu.style.top = "0px";
    menu.classList.add( "show" );
    const box = menu.getBoundingClientRect();
    const left = x + box.width > window.innerWidth - 8 ? Math.max( 8 , x - box.width ) : x;
    const top = y + box.height > window.innerHeight - 8 ? Math.max( 8 , y - box.height ) : y;
    menu.style.left = Math.round( left ) + "px";
    menu.style.top = Math.round( top ) + "px";
    const first = menu.querySelector( ".dropdown-item" );
    if ( first ) first.focus( { preventScroll: true } );
  }

  // Where a menu opened from the keyboard (no pointer) or a button goes:
  // under the element, from its left edge.
  static under( element ) {
    const box = element.getBoundingClientRect();
    return [ box.left , box.bottom ];
  }

  // One item: an icon, its text, and what it does. The menu closes first.
  item( icon , text , run , tone ) {
    return Dom.el( "button" , {
      class: "dropdown-item d-flex align-items-center gap-2" + ( tone ? " text-" + tone : "" ),
      attrs: { type: "button" , role: "menuitem" },
      children: [ Dom.el( "i" , { class: "bi " + icon , attrs: { "aria-hidden": "true" } } ) , Dom.el( "span" , { text: text } ) ],
      on: { click: () => {
        this.close( true );
        return run();
      } },
    } );
  }
}
