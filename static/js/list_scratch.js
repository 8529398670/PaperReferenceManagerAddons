// Scratch lists (app/routes/scratch.py): papers sent here are imported and
// worked out in full, but join nobody's library until someone imports them.
// The panel sends URLs / DOIs, shows how the import goes, and imports papers
// by position; the selection bar's "Import to library" imports the rows
// picked (click, Cmd/Ctrl-click, Shift-click a range).
const ListScratch = {
  lists: null,
  timer: null,

  init( lists ) {
    this.lists = lists;
    Dom.onSubmit( Dom.get( "list-scratch-form" ) , ( event ) => {
      event.preventDefault();
      return this.send();
    } );
    Dom.onSubmit( Dom.get( "list-scratch-range-form" ) , ( event ) => {
      event.preventDefault();
      const range = Dom.get( "list-scratch-range" ).value.trim();
      return range ? this.promote( { range: range } ) : null;
    } );
    Dom.onPress( Dom.get( "list-promote" ) , () => {
      const keys = ListTools.selectedKeys();
      if ( keys.length ) this.add( keys );
    } );
    Dom.onPress( Dom.get( "list-scratch-retry" ) , () => this.retry() );
    Dom.onPress( Dom.get( "list-scratch-missing" ) , () => this.getMissing() );
  },

  url( tail ) {
    return "/api/lists/" + encodeURIComponent( this.lists.slug ) + "/scratch" + ( tail || "" );
  },

  on() {
    const view = this.lists.view;
    return Boolean( view && view.kind === "scratch" );
  },

  // The papers here with no PDF. held: the browser extension can try them.
  // bare: put on the list by reference, so there is no copy to put a PDF
  // under until PRMA fetches one. noDoi: nothing to look them up by.
  missing( view ) {
    const out = { held: 0 , bare: 0 , noDoi: 0 };
    view.doc.items.forEach( ( row ) => {
      const known = view.papers[ row.key ] || {};
      if ( known.has_pdf ) return;
      if ( !row.doi ) out.noDoi += 1;
      else if ( known.in_library || known.scratch ) out.held += 1;
      else if ( row.key.toLowerCase() === row.doi.toLowerCase() ) out.bare += 1;
    } );
    return out;
  },

  // First PRMA fetches the bare ones itself, with their PDFs where it can.
  // The rest is the browser extension's work (see missing_pdfs.js): it opens
  // its Get missing PDFs page for this list. An older one, or none, would not.
  async getMissing() {
    const slug = this.lists.slug;
    try {
      let last = -1;
      let bare = this.missing( this.lists.view ).bare;
      // The server takes a limited number at once, so again while that helps.
      while ( bare && bare !== last ) {
        last = bare;
        let status = await Api.post( this.url( "/fill" ) , {} );
        this.stop();
        while ( this.lists.slug === slug ) {
          this.show( status );
          if ( !status.running ) break;
          await new Promise( ( resolve ) => setTimeout( resolve , 2000 ) );
          if ( this.lists.slug === slug ) status = await Api.request( this.url() );
        }
        if ( this.lists.slug !== slug ) return;
        await this.lists.open( slug );
        bare = this.missing( this.lists.view ).bare;
      }
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    if ( !this.missing( this.lists.view ).held ) return;
    if ( !document.documentElement.dataset.prmaConnectorLists ) {
      Dom.toast( I18n.get( "lists.scratch_missing_need" ) , "error" );
      return;
    }
    document.dispatchEvent( new CustomEvent( "prma-open-missing" , { detail: slug } ) );
  },

  // Called from Lists.draw: the panel shows on scratch lists only.
  draw( view ) {
    const on = view.kind === "scratch";
    Dom.show( Dom.get( "list-scratch" ) , on );
    if ( !on ) {
      this.stop();
      Dom.show( Dom.get( "list-promote" ) , false );
      return;
    }
    const missing = this.missing( view );
    const count = missing.held + missing.bare;
    Dom.text( Dom.get( "list-scratch-missing-text" ) , I18n.get( "lists.scratch_missing" ).replace( "{count}" , count ) );
    Dom.show( Dom.get( "list-scratch-missing" ) , count > 0 );
    Dom.text( Dom.get( "list-scratch-nodoi" ) , missing.noDoi ? I18n.get( "lists.scratch_missing_no_doi" ).replace( "{count}" , missing.noDoi ) : "" );
    if ( this.shownFor !== view.slug ) {
      this.shownFor = view.slug;
      Dom.text( Dom.get( "list-scratch-status" ) , "" );
      Dom.show( Dom.get( "list-scratch-retry" ) , false );
      this.poll();
    }
  },

  async send() {
    const box = Dom.get( "list-scratch-urls" );
    const text = box.value.trim();
    if ( !text ) return;
    try {
      const status = await Api.post( this.url() , { text: text } );
      box.value = "";
      this.show( status );
      this.poll();
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async retry() {
    try {
      this.show( await Api.post( this.url( "/retry" ) , {} ) );
      this.poll();
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  // Asks how the import goes every two seconds while it runs.
  async poll() {
    this.stop();
    if ( !this.on() ) return;
    const slug = this.lists.slug;
    let status;
    try {
      status = await Api.request( this.url() );
    } catch ( error ) {
      return;
    }
    if ( this.lists.slug !== slug ) return;
    this.show( status );
    if ( status.running ) this.timer = setTimeout( () => this.poll() , 2000 );
  },

  stop() {
    if ( this.timer ) clearTimeout( this.timer );
    this.timer = null;
  },

  show( status ) {
    const counts = status.counts || {};
    const done = ( counts.added || 0 ) + ( counts.metadata || 0 ) + ( counts.exists || 0 );
    const waiting = ( counts.queued || 0 ) + ( counts.working || 0 );
    const missed = ( counts.failed || 0 ) + ( counts.login || 0 );
    let text = "";
    if ( status.id ) {
      text = I18n.get( status.running ? "lists.scratch_running" : "lists.scratch_done" )
        .replace( "{done}" , done ).replace( "{waiting}" , waiting ).replace( "{missed}" , missed );
    }
    Dom.text( Dom.get( "list-scratch-status" ) , text );
    Dom.show( Dom.get( "list-scratch-retry" ) , !status.running && missed > 0 );
  },

  // Adds rows to the library. One with a copy on the scratch pad is imported
  // from it; one put on the list by reference only has none, so it is fetched
  // by its DOI, as on the Import screen.
  async add( keys ) {
    const view = this.lists.view;
    const bare = keys.filter( ( key ) => {
      const known = view.papers[ key ] || {};
      return !known.in_library && !known.scratch;
    } );
    const rows = bare.map( ( key ) => this.lists.items.get( key ) ).filter( Boolean );
    const dois = rows.filter( ( row ) => row.doi ).map( ( row ) => row.doi );
    const lost = rows.filter( ( row ) => !row.doi );
    const copies = keys.filter( ( key ) => !bare.includes( key ) );
    if ( lost.length ) {
      Dom.toast( I18n.get( "lists.scratch_no_doi" ).replace( "{titles}" , () => lost.map( ( row ) => row.title || row.key ).join( "\n" ) ) , "error" );
    }
    if ( copies.length ) await this.promote( { keys: copies } );
    if ( dois.length ) await this.fetchIn( dois );
  },

  // The server takes 200 at once.
  async fetchIn( dois ) {
    const slug = this.lists.slug;
    try {
      for ( let at = 0; at < dois.length; at += 200 ) await Api.post( "/api/import/urls" , { urls: dois.slice( at , at + 200 ) } );
      Dom.toast( I18n.get( "lists.scratch_fetching" ).replace( "{count}" , dois.length ) , "ok" );
      let status;
      do {
        await new Promise( ( resolve ) => setTimeout( resolve , 2000 ) );
        status = await Api.request( "/api/import" );
      } while ( status.running );
      const latest = new Map( status.rows.map( ( row ) => [ row.input , row ] ) );
      const ended = dois.map( ( doi ) => latest.get( doi ) ).filter( Boolean );
      const failed = ended.filter( ( row ) => row.state === "failed" || row.state === "cancelled" );
      const landed = ended.length - failed.length;
      if ( landed ) Dom.toast( I18n.get( "lists.scratch_imported" ).replace( "{count}" , landed ) , "ok" );
      if ( failed.length ) Dom.toast( failed.map( ( row ) => ( row.title || row.input ) + ": " + ( row.message || row.state ) ).join( "\n" ) , "error" );
      if ( this.lists.slug === slug ) await this.lists.open( slug );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },

  async promote( pick ) {
    try {
      const answer = await Api.post( this.url( "/promote" ) , pick );
      const skipped = answer.results.filter( ( r ) => r.state === "exists" ).length;
      const failed = answer.results.filter( ( r ) => r.state === "failed" );
      let text = I18n.get( "lists.scratch_imported" ).replace( "{count}" , answer.imported );
      if ( skipped ) text += " " + I18n.get( "lists.scratch_skipped" ).replace( "{count}" , skipped );
      Dom.toast( text , failed.length ? "error" : "ok" );
      if ( failed.length ) Dom.toast( failed.map( ( r ) => ( r.title || r.key ) + ": " + r.message ).join( "\n" ) , "error" );
      Dom.get( "list-scratch-range" ).value = "";
      await this.lists.open( this.lists.slug );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },
};
