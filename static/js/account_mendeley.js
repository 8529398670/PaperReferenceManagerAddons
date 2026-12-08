// Your Mendeley account on the Account screen (#mendeley): connect it, sync
// it now, see how the last sync went, disconnect it
// (app/routes/account_mendeley.py). Connecting leaves for Mendeley's consent
// page and comes back to /account?mendeley=connected (or =error&reason=).
const AccountMendeley = {
  init( me ) {
    this.panel = Dom.get( "mendeley" );
    if ( !this.panel || me.role === "viewer" ) return;
    Dom.onPress( Dom.get( "account-mendeley-connect" ) , () => this.connect() );
    Dom.onPress( Dom.get( "account-mendeley-sync" ) , () => this.sync() );
    Dom.onPress( Dom.get( "account-mendeley-disconnect" ) , () => this.disconnect() );
    this.returned();
    this.load();
  },

  // Back from Mendeley: say how it went, once, and tidy the address.
  returned() {
    const params = new URLSearchParams( window.location.search );
    const outcome = params.get( "mendeley" );
    if ( !outcome ) return;
    if ( outcome === "connected" ) Dom.toast( I18n.get( "account.mendeley_connected_toast" ) , "success" );
    else Dom.toast( I18n.get( "account.mendeley_failed_toast" ).replace( "{reason}" , () => params.get( "reason" ) || "" ) , "error" );
    params.delete( "mendeley" );
    params.delete( "reason" );
    const query = params.toString();
    window.history.replaceState( null , "" , window.location.pathname + ( query ? "?" + query : "" ) + window.location.hash );
    this.panel.scrollIntoView( { block: "start" } );
  },

  async load() {
    try {
      this.fill( await Api.request( "/api/account/mendeley" ) );
    } catch ( error ) {
      Dom.text( Dom.get( "account-mendeley-status" ) , error.message );
    }
  },

  fill( state ) {
    this.state = state;
    const status = Dom.get( "account-mendeley-status" );
    const connect = Dom.get( "account-mendeley-connect" );
    const sync = Dom.get( "account-mendeley-sync" );
    const disconnect = Dom.get( "account-mendeley-disconnect" );
    connect.hidden = !state.configured || ( state.connected && !state.needs_connect );
    sync.hidden = !state.connected || state.needs_connect;
    disconnect.hidden = !state.connected;
    sync.disabled = Boolean( state.running );
    const lines = [];
    if ( !state.configured ) lines.push( I18n.get( "account.mendeley_not_configured" ) );
    else if ( !state.connected ) lines.push( I18n.get( "account.mendeley_not_connected" ) );
    else {
      lines.push( I18n.get( "account.mendeley_connected" ).replace( "{name}" , () => state.name || "Mendeley" ) );
      if ( state.needs_connect ) lines.push( I18n.get( "account.mendeley_needs_connect" ) );
      else if ( state.running ) lines.push( I18n.get( "account.mendeley_running" ).replace( "{step}" , () => state.running ) );
      else if ( !state.last_at ) lines.push( I18n.get( "account.mendeley_never" ) );
      else {
        const when = Dom.ago( new Date( state.last_at * 1000 ) );
        lines.push( state.last_ok
          ? I18n.get( "account.mendeley_last_ok" ).replace( "{when}" , () => when )
          : I18n.get( "account.mendeley_last_error" ).replace( "{when}" , () => when ).replace( "{error}" , () => state.last_error ) );
      }
    }
    Dom.text( status , lines.join( " " ) );
    this.report( state.connected && state.last_ok && !state.running ? state.last_report : null );
    clearTimeout( this.timer );
    if ( state.running ) this.timer = setTimeout( () => this.load() , 2000 );
  },

  report( counts ) {
    const list = Dom.get( "account-mendeley-report" );
    list.replaceChildren();
    list.hidden = !counts;
    if ( !counts ) return;
    const line = ( key , values ) => {
      let text = I18n.get( "account." + key );
      for ( const [ name , value ] of Object.entries( values ) ) text = text.replace( "{" + name + "}" , () => String( value || 0 ) );
      const item = document.createElement( "li" );
      item.textContent = text;
      list.append( item );
    };
    line( "mendeley_report_papers" , { papers: counts.papers , new: counts.new , updated: counts.updated , unchanged: counts.unchanged } );
    if ( counts.notes_new || counts.annotations_new ) line( "mendeley_report_notes" , { notes: counts.notes_new , annotations: counts.annotations_new } );
    if ( counts.files_new ) line( "mendeley_report_files" , { files: counts.files_new } );
    if ( counts.collections_new ) line( "mendeley_report_collections" , { collections: counts.collections_new } );
    if ( counts.duplicates ) line( "mendeley_report_duplicates" , { duplicates: counts.duplicates } );
    if ( counts.deleted_upstream ) line( "mendeley_report_deleted" , { deleted: counts.deleted_upstream } );
  },

  async connect() {
    try {
      const answer = await Api.post( "/api/account/mendeley/connect" , {} );
      window.location.assign( answer.url );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async sync() {
    try {
      this.fill( await Api.post( "/api/account/mendeley/sync" , {} ) );
      // The run starts a moment after the answer.
      clearTimeout( this.timer );
      this.timer = setTimeout( () => this.load() , 1000 );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async disconnect() {
    if ( !await Dom.confirm( I18n.get( "account.mendeley_disconnect_confirm" ) ) ) return;
    try {
      this.fill( await Api.post( "/api/account/mendeley/disconnect" , {} ) );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },
};
