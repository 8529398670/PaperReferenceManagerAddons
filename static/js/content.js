// What is ready of each paper, shown the same way wherever a paper appears
// (Library rows, list rows, the Paper screen): the content badges.
//
// The server fills each paper in by itself, one stage at a time (OpenAlex,
// methods, code and dataset links, modality tags), and says so on the
// library's stream: "paper" {key, stage, state}. Every badge strip on the page
// carries its paper's key, so when an event arrives the strips showing that
// paper are fetched again and repainted where they are, with no reload.
//
// The library's stream is opened once here (through Live, which shares it with
// the other tabs), so every screen that wants to hear it does so through Content.on.
const Content = {
  source: null,
  handlers: {},
  // Keys waiting for a fresh badge, gathered for one request.
  stale: new Set(),
  timer: null,
  local: [ "methods" , "code" , "datasets" , "modalities" , "review" ],
  refreshSoon: null,

  on( name , handler ) {
    if ( !this.refreshSoon ) this.refreshSoon = this.throttle( () => this.refresh() , 4000 );
    if ( typeof EventSource === "undefined" ) return;
    if ( !this.source ) {
      this.source = "/api/library/stream";
      Live.on( this.source , "paper" , ( event ) => this.heard( event ) );
    }
    if ( !this.handlers[ name ] ) {
      this.handlers[ name ] = [];
      if ( name !== "paper" ) {
        Live.on( this.source , name , ( event ) => this.handlers[ name ].forEach( ( fn ) => fn( this.data( event ) ) ) );
      }
    }
    this.handlers[ name ].push( handler );
  },

  data( event ) {
    try {
      return JSON.parse( event.data );
    } catch ( error ) {
      return {};
    }
  },

  heard( event ) {
    const data = this.data( event );
    ( this.handlers.paper || [] ).forEach( ( fn ) => fn( data ) );
    if ( !data.key ) return;
    const key = CSS.escape( data.key );
    if ( !document.querySelector( '[data-content-key="' + key + '"], [data-content-links="' + key + '"]' ) ) return;
    this.stale.add( data.key );
    this.refreshSoon();
  },

  // While the queue works through the library, stage events arrive several a
  // second; every screen that answers them goes through throttle, so the page
  // stays well under the server's rate limit (server.rate_limit_max a minute).
  // fn runs at most once every ms, the last call always landing.
  throttle( fn , ms ) {
    let last = 0;
    let timer = null;
    return function () {
      if ( timer ) return;
      const wait = Math.max( 0 , last + ms - Date.now() );
      timer = setTimeout( () => {
        timer = null;
        last = Date.now();
        fn();
      } , Math.max( wait , 250 ) );
    };
  },

  async refresh() {
    const keys = Array.from( this.stale );
    this.stale.clear();
    if ( !keys.length ) return;
    try {
      const answer = await Api.post( "/api/papers/badges" , { keys: keys } );
      keys.forEach( ( key ) => {
        Dom.all( '[data-content-key="' + CSS.escape( key ) + '"]' ).forEach( ( strip ) => this.paint( strip , answer.badges[ key ] ) );
        Dom.all( '[data-content-links="' + CSS.escape( key ) + '"]' ).forEach( ( span ) => this.paintLinks( span , answer.badges[ key ] ) );
      } );
    } catch ( error ) { /* the next event tries again */ }
  },

  // A strip of badges for a paper; it repaints itself as stages finish.
  strip( key , badge ) {
    const strip = Dom.el( "span" , { class: "content-badges" , attrs: { "data-content-key": key } } );
    this.paint( strip , badge );
    return strip;
  },

  paint( strip , badge ) {
    Dom.clear( strip );
    const key = strip.getAttribute( "data-content-key" );
    const nodes = strip.hasAttribute( "data-labels" ) ? this.labels( strip , badge ) : this.badges( badge , key );
    nodes.forEach( ( node ) => strip.appendChild( node ) );
  },

  // One strip of coloured labels for a paper (the Lists board): its links
  // and what the stages made, in one fixed order -- DOI, Proxy, PDF,
  // Figures, MD, Methods, Code, Datasets -- then OpenAlex and stage states,
  // then modalities. paper needs key, doi and has_pdf; they ride on the
  // strip so it can repaint itself. content undefined: the paper is not in
  // the library, so only its DOI links show.
  labelStrip( paper , content ) {
    const strip = Dom.el( "span" , { class: "content-badges" , attrs: {
      "data-content-key": paper.key || "",
      "data-labels": "",
      "data-doi": paper.doi || "",
      "data-pdf": paper.has_pdf ? "1" : "",
    } } );
    this.paint( strip , content );
    return strip;
  },

  labels( strip , badge ) {
    const key = strip.getAttribute( "data-content-key" );
    const doi = strip.getAttribute( "data-doi" );
    const b = badge || {};
    const out = [];
    const tone = {
      doi: "bg-primary-subtle text-primary-emphasis border border-primary-subtle",
      proxy: "bg-primary-subtle text-primary-emphasis border border-primary-subtle",
      pdf: "content-badge-pdf border",
      figures: "bg-warning-subtle text-warning-emphasis border border-warning-subtle",
      md: "bg-secondary-subtle text-secondary-emphasis border border-secondary-subtle",
      methods: "bg-dark-subtle text-dark-emphasis border border-dark-subtle",
      code: "bg-success-subtle text-success-emphasis border border-success-subtle",
      data: "bg-info-subtle text-info-emphasis border border-info-subtle",
    };
    if ( doi ) {
      out.push( this.chip( I18n.get( "links.doi" ) , tone.doi , "link-45deg" , I18n.get( "links.doi_title" ) , "https://doi.org/" + doi ) );
      if ( PaperLinks.proxyUrl ) {
        out.push( this.chip( I18n.get( "links.proxy" ) , tone.proxy , "building" , I18n.get( "links.proxy_title" ) , PaperLinks.proxyUrl.replace( "{doi}" , () => doi ) ) );
      }
    }
    if ( key && strip.getAttribute( "data-pdf" ) ) {
      out.push( this.chip( I18n.get( "links.pdf" ) , tone.pdf , "file-earmark-pdf" , I18n.get( "links.pdf_title" ) , "/api/paper/pdf?key=" + encodeURIComponent( key ) ) );
    }
    if ( !badge || !key ) return out;
    if ( b.figures ) {
      out.push( this.figuresChip( key , I18n.get( "content.figures" ).replace( "{n}" , b.figures ) , tone.figures ) );
      out.push( this.chip( I18n.get( "links.montage" ) , tone.figures , "grid-3x3-gap" , I18n.get( "links.montage_title" ) , this.href( key , "montage" ) ) );
    }
    if ( b.has_text || b.methods ) out.push( this.chip( I18n.get( "links.md" ) , tone.md , "file-earmark-text" , I18n.get( "links.md_title" ) , this.href( key , "md" ) ) );
    if ( b.methods ) out.push( this.chip( I18n.get( "links.methods" ) , tone.methods , "journal-text" , I18n.get( "links.methods_title" ) , this.href( key , "methods" ) ) );
    if ( b.code ) out.push( this.chip( I18n.get( "content.code" ).replace( "{n}" , b.code ) , tone.code , "code-slash" , I18n.get( "content.found_title" ) , this.href( key , "found" ) ) );
    if ( b.data ) out.push( this.chip( I18n.get( "content.data" ).replace( "{n}" , b.data ) , tone.data , "database" , I18n.get( "content.found_title" ) , this.href( key , "found" ) ) );
    // The rest of the usual badges: OpenAlex, stage states, modalities --
    // everything badges() makes but the ones drawn above.
    const shown = new Set( [ "methods" , "code" , "data" , "figures" ] );
    return out.concat( this.badges( b , key , shown ) );
  },

  // The links to what the stages made, as the old app had them after PDF:
  // Figures (its place on the Figures screen), Montage (all its figures in
  // one image), MD (the whole text) and Methods. Each shows once
  // there is something to open; they repaint with the badges.
  links( key , badge ) {
    const span = Dom.el( "span" , { class: "paper-links" , attrs: { "data-content-links": key } } );
    this.paintLinks( span , badge );
    return span;
  },

  paintLinks( span , badge ) {
    const key = span.getAttribute( "data-content-links" );
    const links = [];
    const b = badge || {};
    if ( b.figures ) {
      links.push( PaperLinks.link( this.href( key , "figures" ) , "links.figures" , "links.figures_title" ) );
      links.push( PaperLinks.link( this.href( key , "montage" ) , "links.montage" , "links.montage_title" ) );
    }
    if ( b.has_text || b.methods ) links.push( PaperLinks.link( this.href( key , "md" ) , "links.md" , "links.md_title" ) );
    if ( b.methods ) links.push( PaperLinks.link( this.href( key , "methods" ) , "links.methods" , "links.methods_title" ) );
    span.replaceChildren( ...links );
    span.hidden = links.length === 0;
  },

  // Where each thing about a paper opens: a file in a new tab (montage, md,
  // methods), its place on the Figures screen (/figures/<key>), or a card of
  // its Paper screen (/paper/<key>/<card>).
  href( key , what ) {
    const k = encodeURIComponent( key );
    if ( what === "montage" ) return "/api/figures/image?n=0&key=" + k;
    if ( what === "figures" ) return "/figures/" + k;
    if ( what === "md" || what === "methods" ) return "/api/paper/text?part=" + what + "&format=html&key=" + k;
    return "/paper/" + k + "/" + what;
  },

  // A badge that opens what it names (href from Content.href); a file opens
  // in a new tab, a Paper screen card in this one.
  chip( text , tone , icon , title , href ) {
    const children = [];
    if ( icon === "spin" ) {
      children.push( Dom.el( "span" , { class: "spinner-border spinner-border-sm content-spin" , attrs: { "aria-hidden": "true" } } ) );
    } else if ( icon ) {
      children.push( Dom.el( "i" , { class: "bi bi-" + icon , attrs: { "aria-hidden": "true" } } ) );
    }
    children.push( Dom.el( "span" , { text: text } ) );
    const attrs = title ? { title: title } : {};
    if ( !href ) return Dom.el( "span" , { class: "badge content-badge " + tone , attrs: attrs , children: children } );
    attrs.href = href;
    if ( !href.startsWith( "#" ) ) {
      attrs.target = "_blank";
      attrs.rel = "noopener";
    }
    return Dom.el( "a" , { class: "badge content-badge content-badge-link " + tone , attrs: attrs , children: children } );
  },

  // The Figures badge: a plain click shows the paper's figures in a dialog;
  // a click with a modifier key (or the middle button) still opens the
  // Figures screen in a new tab, as its href says.
  figuresChip( key , text , tone ) {
    const chip = this.chip( text , tone , "images" , I18n.get( "links.figures_modal_title" ) , this.href( key , "figures" ) );
    chip.addEventListener( "click" , ( event ) => {
      if ( event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ) return;
      event.preventDefault();
      this.showFigures( key );
    } );
    return chip;
  },

  // One figure as a card: the crop, small (a click opens it full size), its
  // number and page, and its caption. Shared by the Paper screen and the
  // figures dialog.
  figureCard( key , figure ) {
    const src = "/api/figures/image?key=" + encodeURIComponent( key ) + "&n=" + figure.n;
    const img = Dom.el( "img" , { class: "figures-img" , attrs: { src: src , loading: "lazy" , alt: ( figure.caption || "" ).slice( 0 , 160 ) } } );
    if ( figure.w && figure.h ) img.style.aspectRatio = figure.w + " / " + figure.h;
    return Dom.el( "div" , { class: "col" , children: [ Dom.el( "div" , { class: "card h-100" , children: [ Dom.el( "div" , { class: "card-body p-2" , children: [
      Dom.el( "a" , { attrs: { href: src + "&size=full" , target: "_blank" , rel: "noopener" , title: I18n.get( "paper.figures_open" ) } , children: [ img ] } ),
      Dom.el( "div" , { class: "small text-body-secondary mt-1" , text: I18n.get( "figures.figure_label" ).replace( "{n}" , figure.n ).replace( "{page}" , figure.page || "?" ) } ),
      Dom.el( "p" , { class: "figures-caption small mb-0" , text: figure.caption || "" } ),
    ] } ) ] } ) ] } );
  },

  // The figures dialog for one paper, filled once its figures arrive. A
  // later click on another paper wins: a slower answer for an earlier one
  // is dropped.
  async showFigures( key ) {
    const element = Dom.get( "figures-modal" );
    const grid = Dom.get( "figures-modal-grid" );
    const status = Dom.get( "figures-modal-status" );
    const ticket = ( this.figuresTicket = ( this.figuresTicket || 0 ) + 1 );
    Dom.text( Dom.get( "figures-modal-title" ) , I18n.get( "links.figures" ) );
    const screen = Dom.get( "figures-modal-screen" );
    screen.setAttribute( "href" , this.href( key , "figures" ) );
    // Going on to the Figures screen closes the dialog first, so its
    // backdrop does not stay over the new screen.
    if ( !screen._wired ) {
      screen._wired = true;
      screen.addEventListener( "click" , () => bootstrap.Modal.getOrCreateInstance( element ).hide() );
    }
    Dom.get( "figures-modal-montage" ).setAttribute( "href" , this.href( key , "montage" ) );
    Dom.clear( grid );
    Dom.text( status , I18n.get( "links.figures_loading" ) );
    Dom.show( status , true );
    bootstrap.Modal.getOrCreateInstance( element ).show();
    let paper;
    let content;
    try {
      [ paper , content ] = await Promise.all( [
        Api.request( "/api/paper?key=" + encodeURIComponent( key ) ),
        Api.request( "/api/paper/content?key=" + encodeURIComponent( key ) ),
      ] );
    } catch ( error ) {
      if ( ticket === this.figuresTicket ) Dom.text( status , error.message );
      return;
    }
    if ( ticket !== this.figuresTicket ) return;
    const title = ( paper.paper && paper.paper.title ) || "";
    if ( title ) Dom.text( Dom.get( "figures-modal-title" ) , title );
    const shown = ( ( content.content || {} ).figures || [] ).filter( ( figure ) => !figure.dup );
    if ( !shown.length ) {
      Dom.text( status , I18n.get( "paper.figures_none" ) );
      return;
    }
    Dom.show( status , false );
    grid.replaceChildren( ...shown.map( ( figure ) => this.figureCard( key , figure ) ) );
  },

  stageName( stage ) {
    return I18n.get( "content.stage_" + stage );
  },

  // The badges for one paper's summary (null: nothing queued yet). With
  // key, each badge links to what it names.
  badges( badge , key , skip ) {
    const out = [];
    const omit = skip || new Set();
    if ( !badge ) return out;
    const to = ( what ) => ( key ? this.href( key , what ) : "" );
    const states = badge.states || {};
    const errors = badge.errors || {};
    const oa = states.openalex;
    if ( oa === "done" ) out.push( this.chip( I18n.get( "content.openalex" ) , "text-bg-light border" , "check2" , I18n.get( "content.openalex_done_title" ).replace( "{refs}" , badge.refs || 0 ).replace( "{citers}" , badge.citers || 0 ) , to( "network" ) ) );
    else if ( oa === "pending" || oa === "running" ) out.push( this.chip( I18n.get( "content.openalex" ) , "text-bg-light border" , "spin" , I18n.get( "content.pending_title" ) , to( "stages" ) ) );
    else if ( oa === "not_found" ) out.push( this.chip( I18n.get( "content.openalex_not_found" ) , "bg-warning-subtle text-warning-emphasis border" , "question-circle" , errors.openalex || "" , to( "stages" ) ) );
    else if ( oa === "failed" ) out.push( this.chip( I18n.get( "content.openalex_failed" ) , "bg-danger-subtle text-danger-emphasis border" , "exclamation-triangle" , errors.openalex || "" , to( "stages" ) ) );

    const reading = this.local.some( ( stage ) => states[ stage ] === "pending" || states[ stage ] === "running" );
    if ( reading ) out.push( this.chip( I18n.get( "content.reading" ) , "text-bg-light border" , "spin" , I18n.get( "content.pending_title" ) , to( "stages" ) ) );
    this.local.forEach( ( stage ) => {
      if ( states[ stage ] === "failed" ) {
        out.push( this.chip( I18n.get( "content.failed" ).replace( "{stage}" , this.stageName( stage ) ) , "bg-danger-subtle text-danger-emphasis border" , "exclamation-triangle" , errors[ stage ] || "" , to( "stages" ) ) );
      }
    } );
    if ( !omit.has( "methods" ) && badge.methods ) out.push( this.chip( I18n.get( "content.methods" ) , "text-bg-light border" , "check2" , I18n.get( "links.methods_title" ) , to( "methods" ) ) );
    if ( !omit.has( "code" ) && badge.code ) out.push( this.chip( I18n.get( "content.code" ).replace( "{n}" , badge.code ) , "bg-success-subtle text-success-emphasis border" , "code-slash" , I18n.get( "content.found_title" ) , to( "found" ) ) );
    if ( !omit.has( "data" ) && badge.data ) out.push( this.chip( I18n.get( "content.data" ).replace( "{n}" , badge.data ) , "bg-info-subtle text-info-emphasis border" , "database" , I18n.get( "content.found_title" ) , to( "found" ) ) );
    if ( !omit.has( "figures" ) && badge.figures ) {
      out.push( key
        ? this.figuresChip( key , I18n.get( "content.figures" ).replace( "{n}" , badge.figures ) , "text-bg-light border" )
        : this.chip( I18n.get( "content.figures" ).replace( "{n}" , badge.figures ) , "text-bg-light border" , "images" , I18n.get( "links.figures_title" ) , "" ) );
      out.push( this.chip( I18n.get( "links.montage" ) , "text-bg-light border" , "grid-3x3-gap" , I18n.get( "links.montage_title" ) , to( "montage" ) ) );
    }
    ( badge.mods || [] ).forEach( ( mod ) => out.push( this.chip( mod , "bg-secondary-subtle text-secondary-emphasis border" , "" , I18n.get( "content.modality_title" ) , to( "sections" ) ) ) );
    return out;
  },

  // Names each cell after its column, for the stacked phone tables (as
  // Pager.label does), reading the heading's own words and not its sort mark.
  label( table ) {
    const heads = Array.from( table.querySelectorAll( "thead th:not([hidden])" ) ).map( ( th ) => {
      const words = th.querySelector( "[data-i18n]" ) || th;
      return words.textContent.trim();
    } );
    Array.from( table.tBodies[ 0 ].rows ).forEach( ( row ) => {
      if ( row.cells.length !== heads.length ) return;
      Array.from( row.cells ).forEach( ( cell , index ) => {
        if ( heads[ index ] ) cell.setAttribute( "data-label" , heads[ index ] );
      } );
    } );
  },

  // A paper's title as a link to its own screen. context: { slug , keys }
  // when it was opened from a list, for the Prev / Next arrows.
  titleLink( paper , context ) {
    const link = Dom.el( "a" , {
      class: "paper-title paper-title-link",
      text: paper.title || paper.key,
      attrs: { href: "/paper/" + encodeURIComponent( paper.key ) },
    } );
    link.addEventListener( "click" , () => {
      PaperView.context = context || null;
    } );
    return link;
  },
};
