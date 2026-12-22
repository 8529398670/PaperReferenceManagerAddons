// Your library proxy (EZproxy) on the Account screen (/account/proxy): the
// login prefix and session cookie the Import screen fetches paywalled PDFs
// with (app/routes/account_proxy.py). The cookie is never sent back, so the
// field is always empty: typing one replaces the stored one. The PRMA browser
// connector can keep it fresh by itself.
const AccountProxy = {
  init( me ) {
    this.fill( me.proxy );
    Dom.onSubmit( Dom.get( "account-proxy-form" ) , ( event ) => {
      event.preventDefault();
      return this.save();
    } );
    Dom.onPress( Dom.get( "account-proxy-test" ) , () => this.test() );
    Dom.onPress( Dom.get( "account-proxy-clear" ) , () => this.clear() );
  },

  fill( proxy ) {
    if ( !proxy ) return;
    this.proxy = proxy;
    const login = Dom.get( "account-proxy-login" );
    login.value = proxy.own_login ? proxy.login : "";
    login.placeholder = proxy.login || I18n.get( "account.proxy_login_placeholder" );
    Dom.get( "account-proxy-cookie" ).value = "";
    const status = Dom.get( "account-proxy-status" );
    if ( !proxy.suffix ) Dom.text( status , I18n.get( "account.proxy_none" ) );
    else if ( !proxy.cookie_set ) Dom.text( status , I18n.get( "account.proxy_no_cookie" ).replace( "{proxy}" , () => proxy.suffix ) );
    else {
      const ended = proxy.state === "ended";
      Dom.text( status , I18n.get( ended ? "account.proxy_ended" : "account.proxy_ready" ).replace( "{proxy}" , () => proxy.suffix )
        .replace( "{when}" , () => Dom.ago( new Date( proxy.cookie_set_at ) ) ) + " " );
      if ( ended && proxy.sign_in_url ) {
        status.appendChild( Dom.el( "a" , { text: I18n.get( "account.proxy_sign_in" ) , attrs: { href: proxy.sign_in_url , target: "_blank" , rel: "noopener" } } ) );
      }
    }
    status.classList.toggle( "text-warning-emphasis" , proxy.state === "ended" );
    Dom.get( "account-proxy-test" ).disabled = !proxy.cookie_set;
    Dom.text( Dom.get( "account-proxy-result" ) , "" );
  },

  async save() {
    try {
      this.fill( await Api.post( "/api/account/proxy" , {
        login: Dom.get( "account-proxy-login" ).value.trim(),
        cookie: Dom.get( "account-proxy-cookie" ).value,
      } ) );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
      return;
    }
    Dom.toast( I18n.get( "account.proxy_saved" ) , "success" );
  },

  async test() {
    const result = Dom.get( "account-proxy-result" );
    Dom.text( result , I18n.get( "account.proxy_testing" ) );
    result.className = "col-12 small mb-0";
    try {
      const answer = await Api.post( "/api/account/proxy/test" , {} );
      Dom.text( result , answer.message );
      result.classList.add( answer.state === "ok" ? "text-success" : answer.state === "login" ? "text-warning-emphasis" : "text-danger" );
    } catch ( error ) {
      Dom.text( result , error.message );
      result.classList.add( "text-danger" );
    }
  },

  async clear() {
    if ( !await Dom.confirm( I18n.get( "account.proxy_clear_confirm" ) ) ) return;
    try {
      this.fill( await Api.post( "/api/account/proxy/clear" , {} ) );
    } catch ( error ) {
      Dom.toast( error.message , "error" );
    }
  },
};
