// The Paper screen: one paper, #paper/<key>, linked from every title.
//
// Everything the library knows of it (Zotero's record), what the content
// stages have made of it so far (its sections, code and dataset links,
// modality tags, its OpenAlex network) and how each stage stands, with Retry
// on a failed one. Opening it moves its unfinished stages to the front of the
// queue; the "paper" events on the library's stream then fill it in place.
//
// Opened from a list, Prev / Next step through that list (PaperView.context,
// set by the title link that was clicked).
const PaperView = {
  key: "",
  context: null,
  ticket: 0,
  timer: null,
  stages: [ "openalex" , "methods" , "code" , "datasets" , "modalities" , "review" , "figures" , "ocr" ],
  // Run by the optional worker, not the server: with none running, waiting
  // reads "not available".
  heavy: [ "figures" , "ocr" ],

  init() {
    Dom.show( Dom.get( "paper-panel" ) , true );
    window.addEventListener( "nav" , () => this.route() );
    const reload = Content.throttle( () => this.load( false ) , 3000 );
    Content.on( "paper" , ( data ) => {
      if ( data.key !== this.key || Nav.current() !== "paper" ) return;
      reload();
    } );
    Dom.onPress( Dom.get( "paper-prev" ) , () => this.step( -1 ) );
    Dom.onPress( Dom.get( "paper-next" ) , () => this.step( 1 ) );
    this.route();
  },

  // /paper/<key>, or /paper/<key>/<card> to open it at one of its cards
  // (network, stages, figures, sections, found): the badges link there.
  keyOfHash() {
    const hash = Nav.route();
    if ( !hash.startsWith( "paper/" ) ) return "";
    try {
      return decodeURIComponent( hash.slice( "paper/".length ).split( "/" )[ 0 ] );
    } catch ( error ) {
      return "";
    }
  },

  cardOfHash() {
    const hash = Nav.route();
    return hash.startsWith( "paper/" ) ? hash.slice( "paper/".length ).split( "/" )[ 1 ] || "" : "";
  },

  route() {
    const key = this.keyOfHash();
    if ( !key ) return;
    if ( key !== this.key ) {
      this.key = key;
      this.load( true );
    } else {
      this.revealCard();
    }
  },

  // /paper/<key>/methods lands on its first methods section; /stages opens
  // the folded processing card first.
  revealCard() {
    const name = this.cardOfHash();
    if ( !/^[a-z]+$/.test( name ) ) return;
    const card = name === "methods"
      ? document.querySelector( "#paper-sections [data-section-kind=methods]" ) || Dom.get( "paper-sections-card" )
      : Dom.get( "paper-" + name + "-card" );
    if ( !card || card.hidden ) return;
    if ( card.tagName === "DETAILS" ) card.open = true;
    Dom.reveal( card , "start" );
  },

  async load( fresh ) {
    const ticket = ++this.ticket;
    const key = this.key;
    if ( fresh ) {
      Dom.text( Dom.get( "paper-title" ) , I18n.get( "paper.loading" ) );
      Dom.show( Dom.get( "paper-body" ) , false );
      Dom.show( Dom.get( "paper-head-details" ) , false );
      Dom.show( Dom.get( "paper-missing" ) , false );
    }
    let paper;
    let content;
    try {
      [ paper , content ] = await Promise.all( [
        Api.request( "/api/paper?key=" + encodeURIComponent( key ) ),
        Api.request( "/api/paper/content?key=" + encodeURIComponent( key ) ),
      ] );
    } catch ( error ) {
      if ( ticket !== this.ticket ) return;
      Dom.text( Dom.get( "paper-title" ) , I18n.get( "paper.heading" ) );
      Dom.show( Dom.get( "paper-head-details" ) , false );
      Dom.show( Dom.get( "paper-body" ) , false );
      Dom.text( Dom.get( "paper-missing" ) , error.status === 404 ? I18n.get( "paper.not_found" ) : error.message );
      Dom.show( Dom.get( "paper-missing" ) , true );
      return;
    }
    if ( ticket !== this.ticket ) return;
    await PaperLinks.init();
    this.draw( paper.paper , content );
    Dom.show( Dom.get( "paper-head-details" ) , true );
    Dom.show( Dom.get( "paper-body" ) , true );
    if ( fresh ) {
      Nav.announce( "paper" );
      this.revealCard();
    }
  },

  draw( paper , answer ) {
    const content = answer.content;
    Dom.text( Dom.get( "paper-title" ) , paper.title || paper.key );
    this.drawByline( paper );
    const badge = this.badgeOf( content );
    const links = PaperLinks.strip( paper , badge );
    if ( content.openalex_url ) {
      links.appendChild( PaperLinks.link( content.openalex_url , "paper.openalex_link" , "paper.openalex_link_title" ) );
    }
    Dom.swap( Dom.get( "paper-links" ) , links , Content.strip( paper.key , badge ) );
    this.drawTags( paper , answer.lists );
    this.drawNav();
    this.drawStages( content.stages , content.worker );
    this.drawStatus( content.stages , content.worker );
    this.drawFigures( paper , content );
    this.drawAbstract( paper , content );
    this.drawNetwork( paper , content );
    this.drawLinks( content );
    this.drawSections( content.sections || [] );
    SummariesView.showPaper( paper.key );
  },

  // Authors in full, then year and journal, quieter.
  drawByline( paper ) {
    const holder = Dom.get( "paper-meta" );
    Dom.clear( holder );
    const authors = ( paper.authors || [] ).join( ", " );
    if ( authors ) holder.appendChild( Dom.el( "span" , { class: "paper-authors" , text: authors } ) );
    const where = [ paper.year || "" , paper.journal || "" ].filter( Boolean ).join( " · " );
    if ( where ) holder.appendChild( Dom.el( "span" , { class: "paper-where" , text: where } ) );
  },

  // The stages that apply to this paper (OCR only once it was queued).
  shownStages( stages ) {
    return this.stages.filter( ( stage ) => stage !== "ocr" || ( stages[ stage ] || {} ).state !== "none" );
  },

  // One pill in the header saying how far processing is ("5 of 7 ready",
  // red with a failure); it opens the folded processing card. The card opens
  // by itself when a stage failed.
  drawStatus( stages , worker ) {
    const shown = this.shownStages( stages );
    const state = ( stage ) => ( stages[ stage ] || {} ).state || "none";
    const done = shown.filter( ( stage ) => state( stage ) === "done" ).length;
    const failed = shown.filter( ( stage ) => state( stage ) === "failed" ).length;
    const busy = shown.some( ( stage ) => ( state( stage ) === "pending" || state( stage ) === "running" ) && ( worker || !this.heavy.includes( stage ) ) );
    const text = failed
      ? I18n.get( "paper.status_failed" ).replace( "{n}" , failed )
      : I18n.get( "paper.status_ready" ).replace( "{done}" , done ).replace( "{total}" , shown.length );
    const pill = Dom.get( "paper-status" );
    pill.className = "badge content-badge content-badge-link ms-auto " + ( failed
      ? "bg-danger-subtle text-danger-emphasis border border-danger-subtle"
      : done === shown.length ? "bg-success-subtle text-success-emphasis border border-success-subtle" : "text-bg-light border" );
    const icon = busy ? Dom.el( "span" , { class: "spinner-border spinner-border-sm content-spin" , attrs: { "aria-hidden": "true" } } )
      : Dom.el( "i" , { class: "bi bi-" + ( failed ? "exclamation-triangle" : "gear" ) , attrs: { "aria-hidden": "true" } } );
    pill.replaceChildren( icon , Dom.el( "span" , { text: text } ) );
    pill.title = I18n.get( "paper.status_title" );
    if ( !pill._wired ) {
      pill._wired = true;
      pill.addEventListener( "click" , ( event ) => {
        event.preventDefault();
        const card = Dom.get( "paper-stages-card" );
        card.open = true;
        Dom.reveal( card , "start" );
      } );
    }
    Dom.show( pill , true );
    Dom.text( Dom.get( "paper-stages-summary" ) , text );
    if ( failed ) Dom.get( "paper-stages-card" ).open = true;
  },

  // The badge summary, from the full content (the same shape the rows get).
  badgeOf( content ) {
    const states = {};
    const errors = {};
    this.stages.forEach( ( stage ) => {
      const task = content.stages[ stage ] || {};
      states[ stage ] = task.state || "none";
      if ( task.error ) errors[ stage ] = task.error;
    } );
    const methods = ( content.stages.methods || {} ).summary || {};
    return {
      states: states , errors: errors , mods: content.modalities ,
      code: states.code === "done" ? content.code.length : 0,
      data: states.datasets === "done" ? content.data.length + content.names.length : 0,
      methods: Boolean( methods.methods_chars ),
      has_text: Boolean( methods.has_text ),
      figures: states.figures === "done" ? ( ( content.stages.figures || {} ).summary || {} ).n || 0 : 0,
      refs: ( content.network || {} ).refs , citers: ( content.network || {} ).citers,
    };
  },

  drawTags( paper , lists ) {
    const holder = Dom.get( "paper-tags" );
    Dom.clear( holder );
    ( paper.tags || [] ).forEach( ( tag ) => holder.appendChild( TagColors.paint( Dom.el( "span" , { class: "badge tag-chip" , text: tag } ) , tag ) ) );
    ( paper.collections || [] ).forEach( ( name ) => {
      holder.appendChild( Dom.el( "span" , { class: "badge text-bg-light border" , children: [
        Dom.el( "i" , { class: "bi bi-folder2" , attrs: { "aria-hidden": "true" } } ) , Dom.el( "span" , { text: " " + name } ),
      ] } ) );
    } );
    const on = Dom.get( "paper-lists" );
    Dom.clear( on );
    Dom.show( on , lists.length > 0 );
    if ( lists.length ) {
      on.appendChild( Dom.el( "span" , { class: "text-body-secondary" , text: I18n.get( "paper.on_lists" ) + " " } ) );
      lists.forEach( ( list , index ) => {
        if ( index ) on.appendChild( document.createTextNode( ", " ) );
        on.appendChild( Dom.el( "a" , {
          text: I18n.get( "paper.on_list" ).replace( "{name}" , () => list.name ).replace( "{position}" , list.position ),
          attrs: { href: "/lists/" + encodeURIComponent( list.slug ) },
        } ) );
      } );
    }
  },

  drawNav() {
    const context = this.context;
    const index = context ? context.keys.indexOf( this.key ) : -1;
    Dom.show( Dom.get( "paper-nav" ) , index >= 0 );
    if ( index < 0 ) return;
    Dom.get( "paper-prev" ).disabled = index === 0;
    Dom.get( "paper-next" ).disabled = index === context.keys.length - 1;
    const back = Dom.get( "paper-back" );
    back.setAttribute( "href" , "/lists/" + encodeURIComponent( context.slug ) );
    Dom.text( back , I18n.get( "paper.back_to" ).replace( "{name}" , () => context.name ).replace( "{n}" , index + 1 ).replace( "{total}" , context.keys.length ) );
  },

  step( delta ) {
    const context = this.context;
    if ( !context ) return;
    const next = context.keys[ context.keys.indexOf( this.key ) + delta ];
    if ( next ) Nav.go( "/paper/" + encodeURIComponent( next ) );
  },

  drawStages( stages , worker ) {
    const body = Dom.get( "paper-stages" );
    Dom.clear( body );
    // OCR is only ever queued for a scanned PDF; otherwise it has no row.
    this.shownStages( stages ).forEach( ( stage ) => {
      const task = stages[ stage ] || { state: "none" };
      const waiting = this.heavy.includes( stage ) && !worker && ( task.state === "pending" || task.state === "running" );
      const state = Dom.el( "td" , { children: [ waiting
        ? Content.chip( I18n.get( "content.not_available" ) , "text-bg-light border" , "pause-circle" , I18n.get( "content.not_available_title" ) )
        : this.stateBadge( task.state ) ] } );
      const detail = Dom.el( "td" , { class: "small text-body-secondary" , text: waiting ? I18n.get( "paper.no_worker" ) : this.detail( stage , task ) } );
      const action = Dom.el( "td" , { class: "text-end" } );
      if ( task.state === "failed" || task.state === "not_found" || ( stage === "openalex" && task.state === "done" && ( task.summary || {} ).cut ) ) {
        action.appendChild( Dom.el( "button" , {
          class: "btn btn-outline-secondary btn-sm",
          text: I18n.get( "content.retry" ),
          on: { click: () => this.retry( stage ) },
        } ) );
      }
      body.appendChild( Dom.el( "tr" , { children: [ Dom.el( "th" , { attrs: { scope: "row" } , text: Content.stageName( stage ) } ) , state , detail , action ] } ) );
    } );
    Content.label( body.closest( "table" ) );
  },

  stateBadge( state ) {
    const tones = {
      done: "bg-success-subtle text-success-emphasis border", pending: "text-bg-light border", running: "text-bg-light border",
      failed: "bg-danger-subtle text-danger-emphasis border", not_found: "bg-warning-subtle text-warning-emphasis border", none: "text-bg-light border",
    };
    return Content.chip( I18n.get( "content.state_" + state ) , tones[ state ] || tones.none , state === "pending" || state === "running" ? "spin" : "" , "" );
  },

  detail( stage , task ) {
    if ( task.error ) return I18n.get( "content.why" ).replace( "{error}" , () => task.error ).replace( "{attempts}" , task.attempts || 0 );
    const summary = task.summary || {};
    if ( task.state !== "done" ) return "";
    if ( stage === "openalex" ) {
      let text = I18n.get( "paper.openalex_summary" ).replace( "{refs}" , summary.refs || 0 ).replace( "{citers}" , summary.citers || 0 );
      if ( summary.cut ) text += " " + I18n.get( "paper.openalex_cut" );
      if ( summary.via_title ) text += " " + I18n.get( "paper.openalex_via_title" );
      return text;
    }
    if ( stage === "figures" ) {
      const text = I18n.get( "paper.figures_summary" ).replace( "{n}" , summary.n || 0 ).replace( "{boxes}" , summary.boxes || summary.n || 0 );
      return summary.legacy ? text + " " + I18n.get( "paper.figures_legacy" ) : text;
    }
    if ( stage === "ocr" ) return I18n.get( "paper.ocr_summary" ).replace( "{chars}" , ( summary.chars || 0 ).toLocaleString() );
    if ( stage === "methods" ) {
      if ( !summary.has_text ) return I18n.get( "paper.no_text" );
      return summary.methods_chars ? I18n.get( "paper.methods_summary" ).replace( "{sections}" , summary.sections || 0 ) : I18n.get( "paper.no_methods" );
    }
    if ( stage === "code" || stage === "datasets" ) return I18n.get( "paper.links_summary" ).replace( "{n}" , ( summary.n || 0 ) + ( summary.names || 0 ) );
    if ( stage === "review" ) {
      if ( summary.include ) return I18n.get( "paper.review_in" ).replace( "{task}" , () => summary.task || "" );
      const key = summary.borderline ? "paper.review_borderline" : "paper.review_out";
      return I18n.get( key ).replace( "{reason}" , () => ( summary.reason || "" ).replace( /_/g , " " ) );
    }
    if ( stage === "modalities" ) {
      const used = ( summary.used || [] ).join( ", " ) || I18n.get( "paper.no_modalities" );
      return summary.inferred ? I18n.get( "paper.modalities_inferred" ).replace( "{used}" , () => used ) : used;
    }
    return "";
  },

  async retry( stage ) {
    await Api.post( "/api/papers/retry" , { key: this.key , stage: stage } );
    await this.load( false );
  },

  drawAbstract( paper , content ) {
    const text = paper.abstract || content.openalex_abstract || "";
    Dom.text( Dom.get( "paper-abstract" ) , text || I18n.get( "paper.no_abstract" ) );
    Dom.get( "paper-abstract" ).classList.toggle( "text-body-secondary" , !text );
    Dom.show( Dom.get( "paper-abstract-source" ) , !paper.abstract && Boolean( content.openalex_abstract ) );
  },

  drawNetwork( paper , content ) {
    const holder = Dom.get( "paper-network" );
    Dom.clear( holder );
    const network = content.network || {};
    if ( !network.wid ) {
      holder.appendChild( Dom.el( "p" , { class: "text-body-secondary mb-0" , text: I18n.get( "paper.network_pending" ) } ) );
      return;
    }
    const line = ( textKey , n , inLib ) => Dom.el( "li" , {
      text: I18n.get( textKey ).replace( "{n}" , n || 0 ).replace( "{in_lib}" , inLib || 0 ).replace( "{missing}" , Math.max( ( n || 0 ) - ( inLib || 0 ) , 0 ) ),
    } );
    holder.appendChild( Dom.el( "ul" , { class: "list-unstyled mb-2" , children: [
      line( "paper.refs_line" , network.refs , network.refs_in_lib ),
      line( "paper.citers_line" , network.citers , network.citers_in_lib ),
      Dom.el( "li" , { class: "text-body-secondary small" , text: I18n.get( "paper.cited_by_count" ).replace( "{n}" , ( network.cited_by_count || 0 ).toLocaleString() ) } ),
    ] } ) );
    holder.appendChild( Dom.el( "a" , {
      class: "btn btn-outline-primary btn-sm",
      attrs: { href: "/missing/" + encodeURIComponent( paper.key ) },
      children: [ Dom.el( "i" , { class: "bi bi-diagram-3" , attrs: { "aria-hidden": "true" } } ) , Dom.el( "span" , { text: " " + I18n.get( "paper.network_missing" ) } ) ],
    } ) );
  },

  // The paper's figure crops, small; each opens the full crop.
  drawFigures( paper , content ) {
    const holder = Dom.get( "paper-figures" );
    Dom.clear( holder );
    const task = content.stages.figures || {};
    const shown = ( content.figures || [] ).filter( ( figure ) => !figure.dup );
    Dom.show( Dom.get( "paper-figures-card" ) , task.state === "done" );
    if ( task.state !== "done" ) return;
    if ( !shown.length ) {
      holder.appendChild( Dom.el( "p" , { class: "col-12 text-body-secondary mb-0" , text: I18n.get( "paper.figures_none" ) } ) );
      return;
    }
    shown.forEach( ( figure ) => holder.appendChild( Content.figureCard( paper.key , figure ) ) );
  },

  drawLinks( content ) {
    const holder = Dom.get( "paper-found" );
    Dom.clear( holder );
    const group = ( headingKey , items , make ) => {
      if ( !items.length ) return;
      holder.appendChild( Dom.el( "h3" , { class: "h6 mt-2" , text: I18n.get( headingKey ) } ) );
      holder.appendChild( Dom.el( "ul" , { class: "list-unstyled mb-2 paper-found-list" , children: items.map( make ) } ) );
    };
    const link = ( entry ) => Dom.el( "li" , { children: [
      Dom.el( "a" , { class: "paper-found-link" , text: entry.url.replace( /^https?:\/\/(www\.)?/ , "" ) , attrs: { href: entry.url , title: entry.url , target: "_blank" , rel: "noopener" } } ),
      Dom.el( "span" , { class: "text-body-secondary small" , text: [ entry.host , entry.where ].filter( Boolean ).join( " · " ) } ),
    ] } );
    group( "paper.code_heading" , content.code || [] , link );
    group( "paper.data_heading" , content.data || [] , link );
    group( "paper.names_heading" , content.names || [] , ( entry ) => Dom.el( "li" , { children: [
      entry.url ? Dom.el( "a" , { text: entry.name , attrs: { href: entry.url , target: "_blank" , rel: "noopener" } } ) : Dom.el( "span" , { text: entry.name } ),
      Dom.el( "span" , { class: "text-body-secondary small" , text: entry.description ? " · " + entry.description : "" } ),
    ] } ) );
    if ( !holder.children.length ) {
      const done = content.stages.code && content.stages.code.state === "done";
      holder.appendChild( Dom.el( "p" , { class: "text-body-secondary mb-0" , text: I18n.get( done ? "paper.no_links" : "paper.links_pending" ) } ) );
    }
  },

  // The text as one article: every section open, a heading each, and the
  // contents list beside it, the section in view marked as it scrolls.
  drawSections( sections ) {
    const toc = Dom.get( "paper-toc" );
    const article = Dom.get( "paper-sections" );
    Dom.clear( toc );
    Dom.clear( article );
    if ( this.observer ) this.observer.disconnect();
    const shown = sections.filter( ( section ) => ( section.text || "" ).trim() );
    Dom.show( Dom.get( "paper-sections-empty" ) , shown.length === 0 );
    Dom.show( Dom.get( "paper-toc-card" ) , shown.length > 0 );
    const entries = new Map();
    shown.forEach( ( section , index ) => {
      const id = "paper-section-" + index;
      const kind = I18n.get( "paper.section_" + section.key ) || section.key;
      const label = section.heading || kind;
      const link = Dom.el( "a" , {
        class: "paper-toc-link",
        text: label,
        attrs: { href: "#" + id },
        on: { click: ( event ) => {
          event.preventDefault();
          Dom.reveal( Dom.get( id ) , "start" );
        } },
      } );
      toc.appendChild( Dom.el( "li" , { children: [ link ] } ) );
      const heading = Dom.el( "h4" , { class: "paper-section-heading" , children: [
        Dom.el( "span" , { text: label } ),
        label.toLowerCase().includes( kind.toLowerCase() ) ? null : Dom.el( "span" , { class: "paper-section-kind" , text: kind } ),
      ].filter( Boolean ) } );
      const block = Dom.el( "section" , { class: "paper-section" , attrs: { id: id , "data-section-kind": section.key } , children: [ heading ] } );
      ( section.text || "" ).split( /\n{2,}/ ).forEach( ( para ) => {
        const text = para.trim().replace( /\s*\n\s*/g , " " );
        if ( text ) block.appendChild( Dom.el( "p" , { class: "paper-prose" , text: text } ) );
      } );
      article.appendChild( block );
      entries.set( block , link );
    } );
    if ( !entries.size || typeof IntersectionObserver === "undefined" ) return;
    this.observer = new IntersectionObserver( ( seen ) => {
      seen.forEach( ( entry ) => {
        if ( !entry.isIntersecting ) return;
        entries.forEach( ( link ) => link.classList.remove( "is-current" ) );
        entries.get( entry.target ).classList.add( "is-current" );
      } );
    } , { rootMargin: "-20% 0px -70% 0px" } );
    entries.forEach( ( link , block ) => this.observer.observe( block ) );
  },
};
