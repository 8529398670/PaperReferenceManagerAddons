// Your Mendeley account on the Account screen (/account/mendeley): connect
// it, look at the preview of an import (the Mendeley import screen,
// mendeley_import.js), sync it now, hourly or not, see how the last sync
// went, disconnect it (app/routes/account_mendeley.py). Connecting leaves for
// Mendeley's consent page and comes back to /account/mendeley?mendeley=connected
// (or =error&reason=); it imports nothing, it makes a preview.
const AccountMendeley = {
  init( me ) {
    this.panel = Dom.get( "mendeley" );
    if ( !this.panel || me.role === "viewer" ) return;
    Dom.onPress( Dom.get( "account-mendeley-connect" ) , () => this.connect() );
    Dom.onPress( Dom.get( "account-mendeley-sync" ) , () => this.sync() );
    Dom.onPress( Dom.get( "account-mendeley-preview" ) , () => this.preview() );
    Dom.onPress( Dom.get( "account-mendeley-pull" ) , () => this.start( "pull" ) );
    Dom.onPress( Dom.get( "account-mendeley-push" ) , () => this.start( "push" ) );
    Dom.onPress( Dom.get( "account-mendeley-twoway-save" ) , () => this.saveTwoWay() );
    Dom.onPress( Dom.get( "account-mendeley-push-preview" ) , () => this.pushPreview() );
    Dom.onPress( Dom.get( "account-mendeley-push-toggle" ) , () => this.pushToggle() );
    // A link to a tab of the import screen: that screen reads which one.
    Dom.all( "[data-mendeley-tab]" , this.panel ).forEach( ( link ) => link.addEventListener( "click" , () => {
      sessionStorage.setItem( "mendeley-import-tab" , link.getAttribute( "data-mendeley-tab" ) );
    } ) );
    Dom.get( "account-mendeley-auto" ).addEventListener( "change" , ( event ) => this.auto( event.target.checked ) );
    Dom.onPress( Dom.get( "account-mendeley-disconnect" ) , () => this.disconnect() );
    this.returned();
    this.load();
    // Back from the import screen (or anywhere): what is true now.
    window.addEventListener( "nav" , () => {
      if ( Nav.current() === "account" ) this.load();
      else clearTimeout( this.timer );
    } );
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
    const ready = state.connected && !state.needs_connect;
    Dom.show( Dom.get( "account-mendeley-connect" ) , state.configured && !ready );
    Dom.show( Dom.get( "account-mendeley-review" ) , ready && !state.running && state.preview_ok );
    Dom.show( Dom.get( "account-mendeley-preview" ) , ready );
    Dom.show( Dom.get( "account-mendeley-sync" ) , ready && state.approved );
    Dom.show( Dom.get( "account-mendeley-disconnect" ) , state.connected );
    Dom.show( Dom.get( "account-mendeley-auto-row" ) , ready && state.approved );
    Dom.get( "account-mendeley-auto" ).checked = Boolean( state.auto );
    Dom.get( "account-mendeley-sync" ).disabled = Boolean( state.running );
    Dom.show( Dom.get( "account-mendeley-pull" ) , ready && state.approved );
    Dom.show( Dom.get( "account-mendeley-push" ) , ready && state.approved && state.push && state.push_approved );
    Dom.get( "account-mendeley-pull" ).disabled = Boolean( state.running );
    Dom.get( "account-mendeley-push" ).disabled = Boolean( state.running );
    this.twoWay( state , ready );
    Dom.get( "account-mendeley-preview" ).disabled = Boolean( state.running );
    // Before the first import, the preview is the button that matters.
    Dom.get( "account-mendeley-preview" ).classList.toggle( "btn-outline-primary" , !state.preview_at );
    const lines = [];
    if ( !state.configured ) lines.push( I18n.get( "account.mendeley_not_configured" ) );
    else if ( !state.connected ) lines.push( I18n.get( "account.mendeley_not_connected" ) );
    else {
      lines.push( I18n.get( "account.mendeley_connected" ).replace( "{name}" , () => state.name || "Mendeley" ) );
      if ( state.needs_connect ) lines.push( I18n.get( "account.mendeley_needs_connect" ) );
      else if ( state.running ) {
        const key = state.running_kind === "preview" ? "account.mendeley_previewing"
          : state.running_kind === "push_preview" ? "account.mendeley_push_previewing" : "account.mendeley_running";
        lines.push( I18n.get( key ).replace( "{step}" , () => state.running ) );
      } else if ( !state.approved ) {
        if ( state.preview_at && state.preview_ok ) {
          const counts = state.preview_counts || {};
          lines.push( I18n.get( "account.mendeley_preview_ready" )
            .replace( "{new}" , () => String( counts.new || 0 ) )
            .replace( "{existing}" , () => String( ( counts.existing || 0 ) + ( counts.mendeley || 0 ) ) ) );
        } else if ( state.preview_at ) {
          lines.push( I18n.get( "account.mendeley_preview_failed" ).replace( "{error}" , () => state.preview_error ) );
        } else lines.push( I18n.get( "account.mendeley_no_preview" ) );
      } else if ( !state.last_at ) lines.push( I18n.get( "account.mendeley_never" ) );
      else {
        const when = Dom.ago( new Date( state.last_at * 1000 ) );
        lines.push( state.last_ok
          ? I18n.get( "account.mendeley_last_ok" ).replace( "{when}" , () => when )
          : I18n.get( "account.mendeley_last_error" ).replace( "{when}" , () => when ).replace( "{error}" , () => state.last_error ) );
        lines.push( I18n.get( "account.mendeley_papers_" + ( state.papers || "all" ) )
          .replace( "{since}" , () => state.future_since ? new Date( state.future_since ).toLocaleString() : "" ) );
      }
    }
    Dom.text( status , lines.join( " " ) );
    this.report( state.connected && state.approved && state.last_ok && !state.running ? state.last_report : null );
    clearTimeout( this.timer );
    if ( state.running ) this.timer = setTimeout( () => this.load() , 2000 );
  },

  // The two-way section: shown once the import is approved.
  twoWay( state , ready ) {
    const shown = ready && state.approved;
    Dom.show( Dom.get( "account-mendeley-twoway" ) , shown );
    if ( !shown ) return;
    // The saved values, unless one is being changed right now.
    [ [ "scope" , state.push_scope ] , [ "conflicts" , state.push_conflicts ] , [ "deletions" , state.push_deletions ] ].forEach( ( [ name , value ] ) => {
      const select = Dom.get( "account-mendeley-" + name );
      if ( document.activeElement !== select ) select.value = value;
    } );
    const on = state.push && state.push_approved;
    const toggle = Dom.get( "account-mendeley-push-toggle" );
    Dom.show( toggle , state.push_approved );
    Dom.text( toggle , I18n.get( on ? "account.mendeley_push_turn_off" : "account.mendeley_push_turn_on" ) );
    toggle.disabled = Boolean( state.running );
    Dom.show( Dom.get( "account-mendeley-push-preview" ) , !state.push_approved );
    Dom.get( "account-mendeley-push-preview" ).disabled = Boolean( state.running );
    Dom.show( Dom.get( "account-mendeley-push-review" ) , !state.push_approved && !state.running && state.push_preview_ok );
    const link = Dom.get( "account-mendeley-conflicts-link" );
    Dom.show( link , state.conflict_count > 0 );
    const linkKey = state.conflict_count === 1 ? "account.mendeley_conflicts_link_one" : "account.mendeley_conflicts_link";
    Dom.text( link , I18n.get( linkKey ).replace( "{count}" , () => String( state.conflict_count ) ) );
    let line;
    if ( state.running && state.running_kind === "push_preview" ) {
      line = I18n.get( "account.mendeley_push_previewing" ).replace( "{step}" , () => state.running );
    } else if ( on ) {
      line = I18n.get( "account.mendeley_push_status_on" ).replace( "{since}" , () => state.push_since ? new Date( state.push_since ).toLocaleString() : "" );
    } else if ( state.push_approved ) line = I18n.get( "account.mendeley_push_status_paused" );
    else if ( state.push_preview_at && !state.push_preview_ok ) {
      line = I18n.get( "account.mendeley_push_preview_failed" ).replace( "{error}" , () => state.push_preview_error );
    } else if ( state.push_preview_at ) {
      const counts = state.push_preview_counts || {};
      line = I18n.get( "account.mendeley_push_preview_ready" )
        .replace( "{created}" , () => String( counts.pushed_new || 0 ) )
        .replace( "{updated}" , () => String( counts.pushed_updated || 0 ) );
    } else line = I18n.get( "account.mendeley_push_status_off" );
    Dom.text( Dom.get( "account-mendeley-push-status" ) , line );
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
    if ( counts.not_added || counts.left_alone || counts.skipped_by_you ) {
      line( "mendeley_report_left_out" , { not_added: counts.not_added , left_alone: counts.left_alone , by_you: counts.skipped_by_you } );
    }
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

  // Pull now or Push now.
  async start( which ) {
    try {
      this.fill( await Api.post( "/api/account/mendeley/" + which , {} ) );
      clearTimeout( this.timer );
      this.timer = setTimeout( () => this.load() , 1000 );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async saveTwoWay() {
    try {
      this.fill( await Api.post( "/api/account/mendeley/two-way" , {
        scope: Dom.get( "account-mendeley-scope" ).value,
        conflicts: Dom.get( "account-mendeley-conflicts" ).value,
        deletions: Dom.get( "account-mendeley-deletions" ).value,
      } ) );
      Dom.toast( I18n.get( "account.mendeley_twoway_saved" ) , "success" );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async pushPreview() {
    try {
      this.fill( await Api.post( "/api/account/mendeley/push-preview" , {} ) );
      clearTimeout( this.timer );
      this.timer = setTimeout( () => this.load() , 1000 );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async pushToggle() {
    const on = Boolean( this.state && this.state.push && this.state.push_approved );
    try {
      this.fill( await Api.post( "/api/account/mendeley/" + ( on ? "push-off" : "push-on" ) , {} ) );
      Dom.toast( I18n.get( on ? "account.mendeley_push_off_toast" : "account.mendeley_push_on_toast" ) , "success" );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async preview() {
    try {
      this.fill( await Api.post( "/api/account/mendeley/preview" , {} ) );
      clearTimeout( this.timer );
      this.timer = setTimeout( () => this.load() , 1000 );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async auto( on ) {
    try {
      this.fill( await Api.post( "/api/account/mendeley/auto" , { auto: on } ) );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      this.load();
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
