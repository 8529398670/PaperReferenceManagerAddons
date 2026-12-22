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
      if ( keys.length ) this.promote( { keys: keys } );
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

  // The papers here with a DOI and no PDF, which the browser extension can try.
  missing( view ) {
    return view.doc.items.filter( ( row ) => {
      const known = view.papers[ row.key ] || {};
      return row.doi && !known.has_pdf && ( known.in_library || known.scratch );
    } ).length;
  },

  // The work is the browser extension's (see missing_pdfs.js): it opens its
  // Get missing PDFs page for this list. An older one, or none, would not.
  getMissing() {
    if ( !document.documentElement.dataset.prmaConnectorLists ) {
      Dom.toast( I18n.get( "lists.scratch_missing_need" ) , "error" );
      return;
    }
    document.dispatchEvent( new CustomEvent( "prma-open-missing" , { detail: this.lists.slug } ) );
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
    Dom.text( Dom.get( "list-scratch-missing-text" ) , I18n.get( "lists.scratch_missing" ).replace( "{count}" , missing ) );
    Dom.show( Dom.get( "list-scratch-missing" ) , missing > 0 );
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
