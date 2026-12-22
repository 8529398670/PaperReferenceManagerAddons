// ==UserScript==
// @name         PRMA DOI Button
// @namespace    prma
// @version      1.1.6
// @description  Sci-Hub and library-proxy buttons for every DOI on paper and search pages, and green/orange highlighting for papers already in your PRMA library. Set your PRMA address and API key from the userscript menu: "PRMA settings".
// @match        *://*/*
// @grant        GM.xmlHttpRequest
// @grant        GM_xmlhttpRequest
// @grant        GM.getValue
// @grant        GM.setValue
// @grant        GM.registerMenuCommand
// @grant        GM_registerMenuCommand
// @connect      *
// @updateURL    https://raw.githubusercontent.com/8529398670/PaperReferenceManagerAddons/master/extensions/userscripts/doi-button.user.js
// @downloadURL  https://raw.githubusercontent.com/8529398670/PaperReferenceManagerAddons/master/extensions/userscripts/doi-button.user.js
// @run-at       document-idle
// @noframes
// ==/UserScript==

// What it does on an allowed page:
//   1. finds the article's DOI and shows floating Sci-Hub + library-proxy buttons for it,
//   2. on search/listing pages (and on publisher pages you are not reading through the proxy)
//      puts small Sci-Hub + proxy icons after every link that names a paper,
//   3. asks your PRMA server which of those papers you already have and tints the title
//      green (saved) or orange (not saved), with a floating status badge on article pages,
//   4. polls PRMA's cheap /api/version token while the tab is visible, so a paper you save
//      recolors in place without a reload,
//   5. on Web of Science result lists, outlines records you have opened before.
//
// PRMA References (extensions/browser-connector/) ships this same file as a content script,
// with extensions/browser-connector/prma-gm-shim.js standing in for the userscript manager,
// so people with the extension don't need Tampermonkey. There the PRMA address
// and API key are the extension's own, and its Options page also sets the library
// proxy and can turn the buttons off. This copy stays for people without the
// extension. If both run, the first one to start marks the page and the other
// stops. The Chrome Web Store copy of the extension is different: it has only
// the library-proxy buttons, so this script runs beside it and adds the rest.
//
// Settings (PRMA address, API key, library proxy) are kept in the userscript manager's
// storage for this browser, never in this file. Open them from the userscript menu
// ("PRMA settings") or by clicking the status badge.
//
// The first request to your PRMA server makes the userscript manager ask whether
// this script may reach that domain (Tampermonkey: "A userscript wants to access a
// cross-origin resource"). Choose "Always allow domain": it allows only your PRMA
// server and is remembered. "Allow once" would ask again on every page, and any
// "forbid" choice stops the highlighting until you undo it in the script's
// Settings tab (XHR security / connect whitelist).

( function () {
  "use strict";

  // True inside PRMA References (prma-gm-shim.js), false under a userscript manager.
  const IN_EXTENSION = typeof GM !== "undefined" && GM.prmaConnector === true;

  // True in a userscript manager when the Chrome Web Store copy of PRMA
  // References is installed too: it marks every page before this runs
  // (prma-store-mark.js). That copy does everything except the first kind of
  // button, so here this script adds only that one.
  const BESIDE_STORE = !IN_EXTENSION && document.documentElement.hasAttribute( "data-prma-store" );

  const RUNNING = BESIDE_STORE ? "data-prma-doi-button-extra" : "data-prma-doi-button";
  if ( document.documentElement.hasAttribute( RUNNING ) ) return;
  document.documentElement.setAttribute( RUNNING , "" );

  /* ======================================================================
   * SETTINGS
   * ==================================================================== */

  const SCIHUB_BASE = "https://sci-hub.ru/";
  // EZproxy "login?url=" prefix. A DOI goes through it as https://doi.org/<doi>,
  // a raw article URL as itself.
  const DEFAULT_PROXY = "https://login.ezproxy.libraries.wright.edu/login?url=";
  const POLL_MS = 4000;
  const EXISTS_CHUNK = 1000;   // server allows 5000 queries per request

  const settings = { prmaBase: "" , prmaKey: "" , proxyBase: DEFAULT_PROXY };

  async function loadSettings () {
    settings.prmaBase  = await GM.getValue( "prmaBase" , "" );
    settings.prmaKey   = await GM.getValue( "prmaKey" , "" );
    settings.proxyBase = await GM.getValue( "proxyBase" , DEFAULT_PROXY );
  }

  async function saveSettings ( next ) {
    await GM.setValue( "prmaBase" , next.prmaBase );
    await GM.setValue( "prmaKey" , next.prmaKey );
    await GM.setValue( "proxyBase" , next.proxyBase );
    Object.assign( settings , next );
  }

  function prmaConfigured () {
    return !!( settings.prmaBase && settings.prmaKey );
  }

  // "prma.example.org/" -> "https://prma.example.org". Returns null if unusable.
  function normalizeBase ( raw ) {
    let s = ( raw || "" ).trim();
    if ( !s ) return "";
    if ( !/^https?:\/\//i.test( s ) ) s = ( /^(localhost|127\.)/i.test( s ) ? "http://" : "https://" ) + s;
    try {
      const u = new URL( s );
      return ( u.origin + u.pathname ).replace( /\/+$/ , "" );
    } catch ( e ) { return null; }
  }

  function normalizeProxy ( raw ) {
    const s = ( raw || "" ).trim();
    if ( !s ) return "";
    try { new URL( s ); return s; } catch ( e ) { return null; }
  }

  // Host of the proxy itself, e.g. "ezproxy.libraries.wright.edu", so we can tell
  // when a page or link is already proxied (doi-org.ezproxy.libraries.wright.edu).
  function proxyHost () {
    if ( !settings.proxyBase ) return "";
    try { return new URL( settings.proxyBase ).hostname.toLowerCase().replace( /^login\./ , "" ); }
    catch ( e ) { return ""; }
  }

  /* ======================================================================
   * SITE GATING
   * The header matches every page; this list decides where the script acts.
   * An entry matches the domain itself and any subdomain.
   * ==================================================================== */

  // "domain" or "domain/path"; the path form blocks only that path and below.
  const BLOCKED = [ "docs.google.com" , "pilot.wright.edu" , "auth.wright.edu" , "google.com/maps" , "wikipedia.org" ];

  const ALLOWED_DOMAINS = [
		"80.82.77.83", "aaas.org", "aacrmeetingabstracts.org", "aaiddjournals.org", "aanda.org",
		"aapgbulletin.datapages.com", "aasv.org", "academic.mintel.com", "accessible.com", "aclanthology.org",
		"acm.org", "acs.org", "adisonline.com", "aeaweb.org", "agronomy-journal.org", "agu.org",
		"ahiv.alexanderstreet.com", "aiaa.org", "aimsciences.org", "aip.org", "aip.scitation.org", "ajcn.org",
		"ajcp.ascpjournals.org", "ajevonline.org", "ajh.sagepub.com", "ajhpcontents.com", "ajp.psychiatryonline.org",
		"ajph.aphapublications.org", "ajrccm.atsjournals.org", "ajrcmb.org", "ajslp.asha.org", "ajsonline.org",
		"ajtmh.org", "ala.org", "als.dukejournals.org", "americanliterature.dukejournals.org",
		"americanspeech.dukejournals.org", "amjbot.org", "ams.org", "amsciepub.com", "anb.org",
		"andrologyjournal.org", "annals.org", "annee-philologique.com", "annphys.org", "annualreviews.org",
		"anthrosource.net", "apidologie.org", "app.harpweek.com", "appliedradiology.com", "aps.org",
		"apsjournals.apsnet.org", "arch-anim-breed.net", "archderm.ama-assn.org", "archinte.ama-assn.org",
		"archive.pepublishing.com", "archives.chadwyck.com", "archneur.ama-assn.org", "archopht.ama-assn.org",
		"archpsyc.ama-assn.org", "archsurg.ama-assn.org", "artstor.org", "arxiv.org", "asadl.org",
		"asae.frymulti.com", "ascelibrary.org", "asianannals.ctsnetjournals.org", "aslo.org", "asm.org", "aspet.org",
		"aspresolver.com", "atypon-link.com", "aviationweek.com", "avmajournals.avma.org", "baidu.com", "bbmt.org",
		"bepress.com", "berrymaninstitute.org", "bing.com", "biochemj.org", "biochemsoctrans.org",
		"biol.uni.wroc.pl", "biolbull.org", "biolreprod.org", "biomedcentral.com", "bioon.com", "bioon.com.cn",
		"bioone.org", "bioscirep.org", "biotechniques.com", "blackwell-synergy.com",
		"bloodjournal.hematologylibrary.org", "bmj.com", "bos.frb.org", "botany.org", "boundary2.dukejournals.org",
		"britannica.com", "bsas.org.uk", "bssaonline.org", "bul.sagepub.com", "businessweek.com", "cabdirect.org",
		"cabi.org", "cambridge.org", "cameraobscura.dukejournals.org", "cancerres.aacrjournals.org",
		"canreviews.aacrjournals.org", "cawq.ca", "ccl.sagepub.com", "cell.com", "cgd.aacrjournals.org",
		"checkpoint.riag.com", "chelonianjournals.org", "chemnetbase.com", "chestjournal.chestpubs.org",
		"chicagomanualofstyle.org", "china.eastview.com", "choicesmagazine.org", "chronicle.com", "ci.nii.ac.jp",
		"ciaonet.org", "cindasdata.com", "cjc-online.ca", "cl.uwpress.org", "clevelandfed.org",
		"clincancerres.aacrjournals.org", "clinchem.org", "clinmed.netprints.org", "clinsci.org", "cms.math.ca",
		"cn-ki.net", "cnki.com.cn", "cnki.en.eastview.com", "cnki.net", "collections.chadwyck.com",
		"communicationencyclopedia.com", "complit.dukejournals.org", "computerworld.com", "consumerinterests.org",
		"contemporaryobgyn.net", "corporateaffiliations.com", "cqvip.com", "crcnetbase.com", "crl.acrl.org",
		"crln.acrl.org", "cro2.org", "cshmonographs.org", "cshprotocols.cshlp.org", "csi.sagepub.com", "csiro.au",
		"csis.cn", "darwin.edu.ar", "db.chemsources.com", "dev.biologists.org", "dichtung-digital.de",
		"digital.library.mcgill.ca", "discovermagazine.com", "dl.begellhouse.com", "dlib.eastview.com",
		"dmd.aspetjournals.org", "doi.org", "ebm.rsmjournals.com", "economist.com", "edgj.org", "edm.sagepub.com",
		"edpsciences.org", "edrv.endojournals.org", "edu", "edu.cn", "educationbook.aacrjournals.org",
		"eebo.chadwyck.com", "eenews.net", "ehq.sagepub.com", "ejorel.com", "electrochem.org",
		"elementsmagazine.org", "elifesciences.org", "els.net", "ema.sagepub.com", "emeraldinsight.com",
		"ems-ph.org", "endo.endojournals.org", "engineeringvillage2.com", "enterprise.astm.org",
		"epirev.oupjournals.org", "epjap.org", "epubs.ans.org", "er.uwpress.org", "erc.endocrinology-journals.org",
		"erg.sagepub.com", "esajournals.org", "escholarship.org", "etde.org", "ethnohistory.dukejournals.org",
		"europepmc.org", "europhysicsnews.org", "evolutionary-ecology.com", "exacteditions.com", "facs.org",
		"familiesinsociety.org", "fao.org", "fasebj.org", "fhs.dukejournals.org", "fiaf.chadwyck.com",
		"find.acacamps.org", "find.galegroup.com", "firstsearch.oclc.org", "frontiersin.org", "fundingopps2.cos.com",
		"futuremedicine.com", "genesdev.cshlp.org", "genetics.org", "genome.cshlp.org", "genomebiology.com",
		"geology.gsapubs.org", "global-sci.com", "glq.dukejournals.org", "google.com", "google.com.co.uk",
		"google.com.hk", "google.nl", "gpoaccess.gov", "groveart.com", "grovemusic.com", "gsabulletin.gsapubs.org",
		"gse-journal.org", "hahr.dukejournals.org", "hal.science", "heinonline.org", "hh.um.es",
		"hope.dukejournals.org", "hortsci.ashspublications.org", "horttech.ashspublications.org", "hull.ac.uk",
		"ias.ac.in", "ibe.sagepub.com", "ibisworld.com", "ibra.org.uk", "icevirtuallibrary.com", "icf.uab.es",
		"ici.org", "ida.liu.se", "ieee.org", "ihserc.com", "iimp.chadwyck.com", "ijc.org", "ijdb.ehu.es", "ijee.ie",
		"ijs.sgmjournals.org", "impublications.com", "inda.org", "informahealthcare.com", "informaworld.com",
		"infotrac.galegroup.com", "infoweb.newsbank.com", "ingentaconnect.com", "ingentaselect.com",
		"inscribe.iupress.org", "inspirehep.net", "int-res.com", "interfaces.journal.informs.org", "iop.org",
		"iovs.org", "ipap.jp", "isca-archive.org", "isiknowledge.com", "isr.journal.informs.org", "itergateway.org",
		"itn.is", "iucn.org", "iupac.org", "iwaponline.com", "j-csam.org", "jaaha.org", "jama.ama-assn.org",
		"japr.fass.org", "jas.fass.org", "jbc.org", "jbjs.org", "jbmronline.org", "jcb.rupress.org",
		"jcem.endojournals.org", "jco.ascopubs.org", "jcs.biologists.org", "jeb.biologists.org", "jem.rupress.org",
		"jgp.rupress.org", "jgs.lyellcollection.org", "jgslegacy.lyellcollection.org", "jhortscib.org",
		"jhr.uwpress.org", "jhse.org", "jimmunol.org", "jleukbio.org", "jlr.org", "jme.endocrinology-journals.org",
		"jmems.dukejournals.org", "jmir.org", "jmm.sgmjournals.org", "jn.nutrition.org", "jneurosci.org",
		"jnm.snmjournals.org", "jnrlse.org", "joa.isa-arbor.com", "joc.journal.informs.org", "jocsai.com",
		"joe.endocrinology-journals.org", "john-libbey-eurotext.fr", "journal.ashspublications.org",
		"journal.telospress.com", "journalofinfection.com", "journals.ametsoc.org", "journals.hil.unb.ca",
		"journals.humankinetics.com", "journals.iucr.org", "journals.lww.com", "journals.naspa.org",
		"journals.tdl.org", "journalstp.gracescientific.com", "jove.com", "jp.physoc.org", "jpet.aspetjournals.org",
		"jsad.com", "jsedres.sepmonline.org", "jslhr.asha.org", "jstage.jst.go.jp", "jstor.org", "jswconline.org",
		"jwildlifedis.org", "jyi.org", "karger.com", "kluwerlawonline.com", "kluweronline.com", "knovel.com",
		"la.rsmjournals.com", "labanimal.com", "labor.dukejournals.org", "landesbioscience.com", "le.uwpress.org",
		"lexis-nexis.com", "lexisnexis.com", "library.cqpress.com", "library.pressdisplay.com", "libraryissues.com",
		"liebertonline.com", "link.springer-ny.com", "link.springer.de", "livestockscience.com", "livingbird.org",
		"lj.uwpress.org", "mansci.journal.informs.org", "mapress.com", "math.ualberta.ca", "mcponline.org",
		"mcr.aacrjournals.org", "mcr.sagepub.com", "medrxiv.org", "medscimonit.com", "mend.endojournals.org",
		"metapress.com", "metla.fi", "mic.sgmjournals.org", "millerpublishing.com", "minsocam.org",
		"mitpressjournals.org", "mktsci.journal.informs.org", "mlajournals.org", "mluri.sari.ac.uk",
		"molbiolcell.org", "molpharm.aspetjournals.org", "mor.journal.informs.org", "mp.weixin.qq.com",
		"mq.dukejournals.org", "mr-gut.cn", "msucares.com", "museumoftheearth.org", "mycologia.org",
		"myinsight.ihsglobalinsight.com", "nactateachers.org", "nationaljournal.com", "nature.com", "nber.org",
		"nc-apa.org", "ncbi.nlm.nih.gov", "ncbiotech.org", "nccsdataweb.urban.org", "ncdjjdp.org", "ncjrs.org",
		"nclive.org", "ncph.org", "ncpublicschools.org", "ncsu.naxosmusiclibrary.com", "ncte.org", "nejm.org",
		"netadvantage.standardandpoors.com", "netlibrary.com", "neurology.org", "new.sourceoecd.org",
		"news.reseau-concept.net", "ngc.dukejournals.org", "nho.sagepub.com", "nonlin-processes-geophys.net",
		"novel.dukejournals.org", "npprj.spci.se", "nrcresearchpress.com", "nsarchive.chadwyck.com", "nv-med.com",
		"nybooks.com", "observateurocde.org", "oecd-ilibrary.org", "oecdobserver.org", "oed.com", "ojs.aaai.org",
		"oldcitypublishing.com", "online.sagepub.com", "open.library.ubc.ca", "openaccess.thecvf.com",
		"openreview.net", "ophthalmologytimes.modernmedicine.com", "opticsinfobase.org", "or.journal.informs.org",
		"orgsci.journal.informs.org", "osa-opn.org", "oup.com", "ovidsp.ovid.com", "oxfordjournals.org",
		"oxfordlanguagedictionaries.com", "oxfordmusiconline.com", "pacificarchaeology.org", "pads.dukejournals.org",
		"palgrave-journals.com", "paperpile.com", "pasj.asj.or.jp", "peanutscience.com", "pedagogy.dukejournals.org",
		"peerj.com", "perceptionweb.com", "pgrsa.org", "pharmacists.ca", "pharmrev.aspetjournals.org",
		"philreview.dukejournals.org", "phycologia.org", "physicsweb.org", "physiology.org", "plantcell.org",
		"plantmanagementnetwork.org", "plantphysiol.org", "pld.chadwyck.com", "plos.org", "plosjournals.org",
		"plosone.org", "pnas.org", "podiatrytoday.com", "poeticstoday.dukejournals.org", "polymersdatabase.com",
		"portal.euromonitor.com", "portico.org", "positions.dukejournals.org", "pracademics.com", "priory.com",
		"prisma.chadwyck.com", "proceedings.mlr.press", "proceedings.neurips.cc", "products.asminternational.org",
		"projecteuclid.org", "proquest.com", "proquest.safaribooksonline.com", "proquest.umi.com", "ps.fass.org",
		"psycnet.apa.org", "publicculture.dukejournals.org", "publish.kne-publishing.com", "pubmed.cn", "pubmed.com",
		"pubmedcentral.nih.gov", "pubmedcentralcanada.ca", "pubs.acs.org.ccindex.cn", "pubs.aic.ca",
		"pubs.amstat.org", "pubservices.nrc-cnrc.ca", "purl.access.gpo.gov", "pwq.sagepub.com", "qjps.com",
		"radiology.rsna.org", "railwayage.com", "raj.sagepub.com", "reading.org", "redbooks.com",
		"reference-global.com", "referenceusa.com", "refuniv.odyssi.com", "reproduction-online.org",
		"researcherslinks.com", "researchgate.net", "revophth.com", "rff.org", "rhr.dukejournals.org",
		"rnajournal.cshlp.org", "rothamsted.bbsrc.ac.uk", "royalsociety.org.nz", "royalsocietypublishing.org",
		"rphr.endojournals.org", "rsc.org", "rsh.sagepub.com", "sagamorepub.com", "sanborn.umi.com",
		"saq.dukejournals.org", "sbrnet.com", "schattauer.de", "scholaris.ca", "sci-hub.bz", "sci-hub.cc",
		"sci-hub.ee", "sci-hub.hk", "sci-hub.io", "sci-hub.is", "sci-hub.la", "sci-hub.mu", "sci-hub.org",
		"sci-hub.se", "sci-hub.st", "sci-hub.tv", "sci-hub.tw", "sci-hub.win", "sciencedirect.com", "sciencemag.org",
		"scientific.net", "search.ebscohost.com", "search.epnet.com", "search.marquiswhoswho.com",
		"search.rdsinc.com", "searchcenter.intelecomonline.net", "seg.org", "simplymap.com", "site.ebrary.com",
		"socialtext.dukejournals.org", "societyforchaostheory.org", "spie.org", "spiedl.org", "springer.com",
		"springerlink.com", "springerlink.de", "springerprotocols.com", "ssh.dukejournals.org", "ssrn.com",
		"statpak.gov.pk", "studenttheses.uu.nl", "swissmedic.ch", "symposium.cshlp.org", "tandfonline.com",
		"tappi.micronexx.com", "taw.sagepub.com", "tcsae.org", "technologyreview.com", "theannals.com",
		"theater.dukejournals.org", "thecochranelibrary.com", "theiwrc.org", "thejns.org", "thelancet.com",
		"themerckindex.cambridgesoft.com", "theses.com", "thomist.org", "toxnet.nlm.nih.gov",
		"transci.journal.informs.org", "trb.org", "turpion.org", "uli.org", "ulrichsweb.com", "unesp.br",
		"unstats.un.org", "vdi.sagepub.com", "vetres.org", "victoriandatabase.com", "victorianperiodicals.com",
		"vir.sgmjournals.org", "vnweb.hwwilsonweb.com", "wanfangdata.com.cn", "web.jbjs.org.uk",
		"webofknowledge.com", "webofscience.com", "webthesis.biblio.polito.it", "wgsn.com", "whiv.alexanderstreet.com", "wiley.com",
		"wilsonweb2.hwwilson.com", "wkap.nl", "worldscientific.com", "worldscinet.com", "worldscinetarchives.com",
		"worldshakesbib.org", "wssa.allenpress.com", "wto.org", "www-pub.iaea.org", "www.ajas.info",
		"www.biologicalpsychiatryjournal.com", "www.biorxiv.org", "www.ejog.org", "www.igi-global.com",
		"www.koreascience.or.kr", "www.mdpi.com", "www.osapublishing.org", "www.prophy.science",
		"www.researchsquare.com", "www.scitation.org", "www.semanticscholar.org", "www.taylorfrancis.com",
		"www.x-mol.com", "www3.stat.sinica.edu.tw", "ybook.co.jp", "zenodo.org", "zentralblatt-math.org",
		"zhuanlan.zhihu.com", "znaturforsch.com",
  ];

  function hostMatches ( host , domains ) {
    host = host.toLowerCase();
    return domains.some( d => host === d || host.endsWith( "." + d ) );
  }

  function isBlocked () {
    return BLOCKED.some( entry => {
      const slash = entry.indexOf( "/" );
      const domain = slash === -1 ? entry : entry.slice( 0 , slash );
      const path = slash === -1 ? "" : entry.slice( slash );
      if ( !hostMatches( location.hostname , [ domain ] ) ) return false;
      return !path || location.pathname === path || location.pathname.startsWith( path + "/" );
    } );
  }

  function isAllowedPage () {
    const host = location.hostname.toLowerCase();
    const path = location.pathname.toLowerCase();
    return host.includes( "techrxiv" ) ||
      path.includes( "/doi/abs/" ) ||
      path.includes( "/doi/full/" ) ||
      hostMatches( host , ALLOWED_DOMAINS );
  }

  // Search / aggregator / social hosts: the script runs there, but their own
  // links are not proxy-able articles.
  function isAggregatorHost ( host ) {
    return /(^|\.)(google\.[a-z.]+|wikipedia\.org|baidu\.com|zhihu\.com|researchgate\.net|semanticscholar\.org)$/i.test( host );
  }

  function onProxy () {
    const ph = proxyHost();
    return !!ph && location.hostname.toLowerCase().endsWith( ph );
  }

  // Search / results pages (many papers) as opposed to one article.
  function isListingPage () {
    const host = location.hostname.toLowerCase();
    if ( host.includes( "scholar.google" ) ) return true;
    if ( host.includes( "pubmed.ncbi.nlm.nih.gov" ) ) return !/^\/\d+\/?$/.test( location.pathname );
    if ( host.includes( "webofscience" ) && location.href.toLowerCase().includes( "summary" ) ) return true;
    // generic "search" / "doSearch", ignoring "research" (/research-article/ etc.)
    return location.href.toLowerCase().replace( /research/g , "" ).includes( "search" );
  }

  // Search/reference pages where a "proxy this article" button means nothing.
  function skipFloatingButtons () {
    const h = location.hostname.toLowerCase();
    return h.includes( "wikipedia.org" ) || h.includes( "scholar.google" );
  }

  // A raw file (pdf, image, video, ...) rather than an HTML page.
  function isFilePage () {
    const ct = ( document.contentType || "" ).toLowerCase();
    if ( ct && ct !== "text/html" && ct !== "application/xhtml+xml" ) return true;
    return /\.(pdf|jpe?g|png|gif|webp|bmp|svg|tiff?|ico|mp4|webm|mkv|avi|mov|wmv|flv|m4v|mp3|wav|flac|ogg|aac|m4a|zip|gz|tar|rar|7z|docx?|xlsx?|pptx?|csv|epub|mobi|ps|eps)$/i
      .test( location.pathname );
  }

  // Figure / table / media sub-page of an article: deeper than its canonical
  // path, or a known sub-resource segment. Host-agnostic, so it survives the
  // proxy's host rewrite.
  function isArticleChildPage () {
    const here = location.pathname.replace( /\/+$/ , "" ).toLowerCase();
    const can = document.querySelector( 'link[rel="canonical"]' );
    if ( can && can.href ) {
      try {
        const cp = new URL( can.href ).pathname.replace( /\/+$/ , "" ).toLowerCase();
        if ( cp && here !== cp && here.startsWith( cp + "/" ) ) return true;
      } catch ( e ) {}
    }
    return /\/(figures?|tables?|media|mediaobjects|supplementary-information|metrics)(\/|$)/i.test( here );
  }

  // The allow-list is broad ("edu", "google.com"), so "allowed" alone doesn't
  // mean "article". Publisher article pages carry citation_* / dc.* meta.
  function hasArticleMeta () {
    return !!document.querySelector(
      'meta[name="citation_title" i], meta[name="dc.title" i], meta[name="citation_doi" i], meta[name="prism.doi" i]'
    );
  }

  /* ======================================================================
   * DOI AND TITLE DETECTION
   * ==================================================================== */

  const DOI_RE = /\b10\.\d{4,9}\/[-._;()\/:A-Z0-9]+\b/i;
  const HREF_DOI_RE = /10\.\d{4,9}\/[^\s"'<>?#&]+/i;   // a DOI anywhere in a URL

  // Publisher "view" suffixes stripped only if what remains is still a DOI:
  //   10.1101/2021.05.23.445249.abstract -> 10.1101/2021.05.23.445249
  //   10.1088/1741-2552/aae4b9/meta       -> 10.1088/1741-2552/aae4b9
  const DOI_VIEW_SUFFIX =
    /(?:[./](?:abstract|full(?:[-.]?text)?|pdf|pdfplus|epub|html?|meta|short|long|summary|figures?|tables?|supplementary(?:-information)?))+$/i;

  function cleanDoi ( doi ) {
    if ( !doi ) return doi;
    // drop query/fragment and trailing . , ; (not ) or ], which DOIs may end with)
    const d = String( doi ).trim().split( /[?#]/ )[ 0 ].replace( /[.,;]+$/ , "" );
    const stripped = d.replace( DOI_VIEW_SUFFIX , "" ).replace( /[.,;]+$/ , "" );
    return /^10\.\d{4,9}\/\S+$/.test( stripped ) ? stripped : d;
  }

  function matchDoi ( text ) {
    const m = text && text.match( DOI_RE );
    return m ? m[ 0 ] : null;
  }

  function safeDecode ( s ) {
    try { return decodeURIComponent( s ); } catch ( e ) { return s; }
  }

  function doiFromMeta () {
    // Meta names differ in case between publishers (NEJM: dc.Identifier, with a
    // second dc.Identifier that is not a DOI), so match case-insensitively and
    // take the first value that really holds a DOI.
    for ( const m of document.querySelectorAll(
      'meta[name="citation_doi" i], meta[name="dc.identifier" i], meta[name="prism.doi" i], meta[name="publication_doi" i]'
    ) ) {
      const d = matchDoi( m.content );
      if ( d ) return d;
    }
    return null;
  }

  function doiFromSpringer () {   // Springer Nature bibliographic line
    const el = document.querySelector( "p.c-bibliographic-information__citation" );
    return el && matchDoi( el.innerText || el.textContent );
  }

  function doiFromIEEE () {   // IEEE Xplore DOI box
    const el = document.querySelector( 'div[data-analytics_identifier="document_abstract_doi"] a[href*="doi.org"]' );
    return el && matchDoi( el.href );
  }

  function doiFromLinks () {   // any doi.org link
    const a = document.querySelector( 'a[href*="doi.org/10."]' );
    return a && matchDoi( safeDecode( a.href ) );
  }

  function doiMostFrequent () {   // most repeated DOI in the page text
    const re = new RegExp( DOI_RE.source , "gi" );
    const text = document.body ? document.body.innerText : "";
    const seen = {};
    let m , best = null , bestN = 0;
    while ( ( m = re.exec( text ) ) ) {
      const d = m[ 0 ].replace( /[.,;]+$/ , "" );
      seen[ d ] = ( seen[ d ] || 0 ) + 1;
      if ( seen[ d ] > bestN ) { bestN = seen[ d ]; best = d; }
    }
    return best;
  }

  function findDoi () {
    try {
      const d = doiFromMeta() || doiFromSpringer() || doiFromIEEE() || doiFromLinks() || doiMostFrequent();
      return d ? cleanDoi( d ) : null;
    } catch ( e ) { return null; }
  }

  function norm ( s ) {
    return ( s || "" ).replace( /[\u200B-\u200D\uFEFF]/g , "" ).replace( /\s+/g , " " ).trim().toLowerCase();
  }

  function visible ( el ) {
    if ( !el || !el.offsetParent ) return false;
    const s = getComputedStyle( el );
    return s.display !== "none" && s.visibility !== "hidden";
  }

  function fontSize ( el ) {
    return parseFloat( getComputedStyle( el ).fontSize ) || 0;
  }

  function detectTitle () {
    const meta = document.querySelector(
      'meta[name="citation_title" i], meta[name="dc.title" i], meta[property="og:title"]'
    );
    if ( meta && meta.content ) return meta.content.trim();

    // biggest real heading
    let best = null;
    for ( const el of document.querySelectorAll( "h1,h2,h3,h4,h5,h6,[role='heading']" ) ) {
      const text = el.innerText.trim();
      if ( text.length < 8 ) continue;
      const score = fontSize( el ) * Math.log( text.length + 1 );
      if ( !best || score > best.score ) best = { text , score };
    }
    if ( best ) return best.text;

    // biggest prominent text near the top
    for ( const el of Array.from( document.querySelectorAll( "body *" ) ).slice( 0 , 150 ) ) {
      const text = el.innerText && el.innerText.trim();
      if ( !text || text.length < 10 || text.length > 200 ) continue;
      const size = fontSize( el );
      if ( size < 18 ) continue;
      const score = size * Math.log( text.length + 1 );
      if ( !best || score > best.score ) best = { text , score };
    }
    return best ? best.text : document.title.trim();
  }

  function findTitleElements ( title ) {
    const target = norm( title );
    if ( !target ) return [];
    return Array.from( document.querySelectorAll( "h1,h2,h3,span,p,div" ) )
      .filter( el => visible( el ) && norm( el.innerText ) === target );
  }

  /* ======================================================================
   * PROXY BUTTONS AND INLINE ICONS
   * ==================================================================== */

  const SCIHUB_ICON = "data:image/png;base64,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";
  const PROXY_ICON = "data:image/png;base64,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";

  // A link's paper: { doi } | { pmid } | { pmcid } | { url } (a known publisher's
  // article page with no DOI in the URL, e.g. IEEE's internal ids) | null.
  function refFromHref ( rawHref ) {
    const url = safeDecode( rawHref );

    let m = url.match( HREF_DOI_RE );
    if ( m ) return { doi: cleanDoi( m[ 0 ] ) };

    m = url.match( /(?:pubmed\.ncbi\.nlm\.nih\.gov|ncbi\.nlm\.nih\.gov\/pubmed|pubmed\.com|pubmed\.cn|europepmc\.org\/abstract\/med)\/(\d{4,})/i )
      || url.match( /[?&](?:pmid|list_uids)=(\d{4,})/i )
      || ( /link_type=MED/i.test( url ) && url.match( /access_num=(\d{4,})/i ) );
    if ( m ) return { pmid: m[ 1 ] };

    m = url.match( /\b(PMC\d{4,})\b/i );
    if ( m ) return { pmcid: m[ 1 ].toUpperCase() };

    try {
      const u = new URL( url );
      const host = u.hostname.toLowerCase();
      // An id-like path segment (long-ish, has a digit) keeps nav/footer links out.
      const articlePath = u.pathname.split( "/" ).some( seg => seg.length >= 6 && /\d/.test( seg ) );
      if ( hostMatches( host , ALLOWED_DOMAINS ) && !isAggregatorHost( host ) && articlePath ) {
        // the path identifies the article; a query would break the login?url= form
        return { url: url.split( /[?#]/ )[ 0 ] };
      }
    } catch ( e ) {}
    return null;
  }

  // PMID / PMCID get no icons: PubMed and PMC are free already.
  function sciHubUrlFor ( ref ) {
    if ( ref.doi ) return SCIHUB_BASE + ref.doi;
    if ( ref.url ) return SCIHUB_BASE + ref.url;
    return null;
  }

  function proxyUrlFor ( ref ) {
    if ( BESIDE_STORE || !settings.proxyBase ) return null;
    if ( ref.doi ) return settings.proxyBase + "https://doi.org/" + ref.doi;
    if ( ref.url ) return settings.proxyBase + ref.url;
    return null;
  }

  function iconLink ( href , icon , size ) {
    const a = document.createElement( "a" );
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener";
    a.dataset.prmaIcon = "1";
    const img = document.createElement( "img" );
    img.src = icon;
    img.alt = "";
    img.style.cssText =
      `height:${ size }px !important;width:${ size }px !important;margin:2px !important;display:inline-block;vertical-align:middle;`;
    a.appendChild( img );
    return a;
  }

  function showFloatingButtons ( doi ) {
    const boxId = BESIDE_STORE ? "prma-extra-buttons" : "prma-proxy-buttons";
    let box = document.getElementById( boxId );
    if ( !box ) {
      box = document.createElement( "div" );
      box.id = boxId;
      box.style.cssText = `position:fixed;right:12px;top:${ BESIDE_STORE ? 140 : 100 }px;z-index:999999;display:flex;gap:4px;`;
      document.body.appendChild( box );
    }
    const stamp = doi + "|" + settings.proxyBase;
    if ( box.dataset.stamp === stamp ) return;   // unchanged: don't feed the MutationObserver
    box.dataset.stamp = stamp;
    box.replaceChildren();
    box.appendChild( iconLink( SCIHUB_BASE + doi , SCIHUB_ICON , 30 ) );
    const proxied = proxyUrlFor( { doi } );
    if ( proxied ) box.appendChild( iconLink( proxied , PROXY_ICON , 30 ) );
  }

  // Same host and same (or nested) path as this page: outline anchors, "View PDF",
  // figures. On a root path ("/", search pages) only an exact match counts.
  function isSelfLink ( href ) {
    try {
      const a = new URL( href , location.href );
      if ( a.hostname.toLowerCase() !== location.hostname.toLowerCase() ) return false;
      const pa = a.pathname.replace( /\/+$/ , "" ).toLowerCase();
      const pb = location.pathname.replace( /\/+$/ , "" ).toLowerCase();
      return pa === pb || ( pb !== "" && pa.startsWith( pb + "/" ) );
    } catch ( e ) { return false; }
  }

  const ASSET_RE = /\.(jpe?g|png|gif|svg|webp|bmp|ico|tiff?|mp4|webm|mov|avi|mp3|wav|css|js|json|xml|woff2?|ttf|eot|zip|gz)$/i;

  // Id-like segments of this page's URL (pii, IEEE doc id, arXiv id, ...), to skip
  // links to this article's own assets on CDN hosts. The page DOI is deliberately
  // not included: links to it still get icons.
  function pageSelfIds () {
    return location.pathname.split( "/" )
      .map( seg => safeDecode( seg ) )
      .filter( s => s.length >= 8 && /\d/.test( s ) )
      .map( s => s.toLowerCase() );
  }

  function decorateLinks () {
    const selfIds = pageSelfIds();
    const ph = proxyHost();
    const decorated = BESIDE_STORE ? "prmaDecoratedExtra" : "prmaDecorated";

    for ( const anchor of document.querySelectorAll( "a[href]" ) ) {
      if ( anchor.dataset[ decorated ] || anchor.dataset.prmaIcon ) continue;
      anchor.dataset[ decorated ] = "1";

      const href = anchor.href;
      if ( !/^https?:/i.test( href ) || isSelfLink( href ) ) continue;
      if ( href.startsWith( SCIHUB_BASE ) ) continue;
      try { if ( ph && new URL( href ).hostname.toLowerCase().endsWith( ph ) ) continue; } catch ( e ) {}

      const lower = href.toLowerCase();
      if ( ASSET_RE.test( lower.split( /[?#]/ )[ 0 ] ) ) continue;
      if ( selfIds.some( t => lower.includes( t ) ) ) continue;

      const ref = refFromHref( href );
      if ( !ref ) continue;

      let after = anchor;
      for ( const [ url , icon ] of [ [ sciHubUrlFor( ref ) , SCIHUB_ICON ] , [ proxyUrlFor( ref ) , PROXY_ICON ] ] ) {
        if ( !url ) continue;
        const link = iconLink( url , icon , 15 );
        after.parentNode.insertBefore( link , after.nextSibling );
        after = link;
      }
    }
  }

  /* ======================================================================
   * PRMA CLIENT
   * ==================================================================== */

  const xhr = ( typeof GM !== "undefined" && GM.xmlHttpRequest ) ||
    ( typeof GM_xmlhttpRequest !== "undefined" && GM_xmlhttpRequest ) || null;

  class PrmaError extends Error {
    constructor ( kind , status ) {
      super( kind === "key" ? "API key rejected" : kind === "unreachable" ? "can't reach PRMA" : "PRMA error " + ( status || "" ) );
      this.kind = kind;   // "key" | "unreachable" | "status" | "reply"
      this.status = status;
    }
  }

  function prmaRequest ( method , path , body , conn ) {
    const { prmaBase , prmaKey } = conn || settings;
    return new Promise( ( resolve , reject ) => {
      if ( !xhr ) { reject( new Error( "this userscript manager has no GM.xmlHttpRequest" ) ); return; }
      const headers = { Authorization: "Bearer " + prmaKey };
      if ( body ) headers[ "Content-Type" ] = "application/json";
      xhr( {
        method ,
        url: prmaBase + path ,
        headers ,
        data: body ? JSON.stringify( body ) : undefined ,
        timeout: 15000 ,
        onload: r => {
          if ( r.status === 401 || r.status === 403 ) return reject( new PrmaError( "key" , r.status ) );
          if ( r.status !== 200 ) return reject( new PrmaError( "status" , r.status ) );
          try { resolve( JSON.parse( r.responseText ) ); } catch ( e ) { reject( new PrmaError( "reply" ) ); }
        } ,
        onerror: () => reject( new PrmaError( "unreachable" ) ) ,
        ontimeout: () => reject( new PrmaError( "unreachable" ) ) ,
      } );
    } );
  }

  // Answers we already have, so re-scans and the version poll don't re-ask.
  // Cleared when the library version moves or settings change.
  const existsCache = new Map();   // cacheKey -> boolean

  function cacheKey ( item ) {
    return item.doi ? "doi:" + item.doi.toLowerCase() : "title:" + norm( item.title );
  }

  // items: [{ title, doi? }] -> [boolean] aligned to items. A DOI settles it on
  // the server; the title is used only without one.
  async function lookup ( items ) {
    const misses = [];
    const seen = new Set();
    for ( const it of items ) {
      const k = cacheKey( it );
      if ( existsCache.has( k ) || seen.has( k ) ) continue;
      seen.add( k );
      misses.push( it );
    }
    for ( let i = 0 ; i < misses.length ; i += EXISTS_CHUNK ) {
      const chunk = misses.slice( i , i + EXISTS_CHUNK );
      const reply = await prmaRequest( "POST" , "/api/exists" , {
        queries: chunk.map( ( it , j ) => ( { id: String( j ) , title: it.title || "" , doi: it.doi || "" } ) ) ,
      } );
      const res = reply.results || [];
      chunk.forEach( ( it , j ) => existsCache.set( cacheKey( it ) , !!( res[ j ] && res[ j ].exists === true ) ) );
    }
    return items.map( it => existsCache.get( cacheKey( it ) ) === true );
  }

  /* ======================================================================
   * PAINTING
   * ==================================================================== */

  ( function injectCSS () {
    // Background tint, not an outline: outlines on wrapped inline links draw
    // through the text. box-decoration-break tints each wrapped line.
    const style = document.createElement( "style" );
    style.textContent = `
      [data-prma-exists] {
        border-radius: 3px !important;
        padding: 0 2px !important;
        -webkit-box-decoration-break: clone !important;
        box-decoration-break: clone !important;
      }
      [data-prma-exists="true"]  { background: rgba(34,197,94,.32) !important; }
      [data-prma-exists="false"] { background: rgba(255,152,0,.32) !important; }
      [data-prma-visited] { outline: 2px solid #7c3aed !important; outline-offset: 2px; opacity: .65; }`;
    document.documentElement.appendChild( style );
  } )();

  const BADGES = {
    saved:       { color: "#22c55e" , text: "PRMA \u2713" , tip: "In your PRMA library" } ,
    missing:     { color: "#ff9800" , text: "Not in PRMA" , tip: "Not in your PRMA library" } ,
    setup:       { color: "#6b7280" , text: "PRMA: set up" , tip: "Click to enter your PRMA address and API key" } ,
    key:         { color: "#dc2626" , text: "PRMA: key rejected" , tip: "Click to check your API key" } ,
    unreachable: { color: "#6b7280" , text: "PRMA: offline" , tip: "Couldn't reach PRMA. Click to check the address" } ,
  };

  // Floating badge on article pages, visible even when no title element matched.
  function showBadge ( state ) {
    let box = document.getElementById( "prma-status-badge" );
    if ( !box ) {
      box = document.createElement( "div" );
      box.id = "prma-status-badge";
      box.style.cssText =
        "position:fixed;right:12px;top:140px;z-index:999999;cursor:pointer;" +
        "font:600 14px system-ui,-apple-system,sans-serif;color:#fff;padding:8px 14px;" +
        "border-radius:8px;box-shadow:0 6px 18px rgba(0,0,0,.25);";
      box.addEventListener( "click" , openSettings );
      document.body.appendChild( box );
    }
    if ( box.dataset.state === state ) return;   // unchanged: don't feed the MutationObserver
    box.dataset.state = state;
    const b = BADGES[ state ];
    box.style.background = b.color;
    box.textContent = b.text;
    box.title = b.tip;
  }

  function badgeForError ( e ) {
    showBadge( e && e.kind === "key" ? "key" : "unreachable" );
  }

  function paintArticle ( title , exists ) {
    document.querySelectorAll( "[data-prma-exists]" ).forEach( el => el.removeAttribute( "data-prma-exists" ) );
    for ( const el of findTitleElements( title ) ) el.setAttribute( "data-prma-exists" , String( exists ) );
    showBadge( exists ? "saved" : "missing" );
  }

  // Result titles on a listing page: long, multi-word, title-sized links.
  function listingTitleLinks () {
    const items = [];
    const seen = new Set();
    for ( const a of document.querySelectorAll( "a[href]" ) ) {
      if ( a.hasAttribute( "data-prma-exists" ) || a.dataset.prmaIcon || !visible( a ) ) continue;
      const title = ( a.innerText || "" ).trim();
      if ( title.length < 25 || title.length > 320 || !/\s/.test( title ) ) continue;
      // Scholar source links like "[PDF] worldscientific.com" are a domain, not a title.
      const core = title.replace( /^\s*\[[^\]]*\]\s*/ , "" ).trim();
      if ( !core || /^\S+\.[a-z]{2,}(\/\S*)?$/i.test( core ) ) continue;
      // small action links ("Free Full Text from Publisher", "Find It") are not titles
      if ( fontSize( a ) < 16 ) continue;
      const key = norm( title );
      if ( seen.has( key ) ) continue;
      seen.add( key );
      const ref = refFromHref( a.href );
      items.push( { el: a , title , doi: ref && ref.doi ? ref.doi : "" } );
    }
    return items;
  }

  async function paintListing () {
    const items = listingTitleLinks();
    if ( !items.length ) return;
    try {
      const answers = await lookup( items );
      items.forEach( ( it , i ) => {
        it.el.dataset.prmaDoi = it.doi;
        it.el.setAttribute( "data-prma-exists" , String( answers[ i ] ) );
      } );
      beginWatching();
    } catch ( e ) {
      console.warn( "[PRMA DOI Button]" , e.message );
    }
  }

  // Web of Science: outline records opened before (kept in this site's localStorage).
  const WOS_VISITED_KEY = "wosVisitedRecords_v1";
  const isWos = () => location.hostname.toLowerCase().includes( "webofscience" );

  function wosVisited () {
    try { return new Set( JSON.parse( localStorage.getItem( WOS_VISITED_KEY ) || "[]" ) ); }
    catch ( e ) { return new Set(); }
  }

  function wosId ( a ) {
    const m = ( a && a.href || "" ).match( /WOS:\w+/ );
    return m ? m[ 0 ] : null;
  }

  function paintWosVisited () {
    const visited = wosVisited();
    for ( const a of document.querySelectorAll( 'a[href*="/full-record/"]' ) ) {
      if ( visited.has( wosId( a ) ) ) a.setAttribute( "data-prma-visited" , "" );
    }
  }

  function installWosClickCapture () {
    document.addEventListener( "click" , e => {
      const id = wosId( e.target.closest && e.target.closest( 'a[href*="/full-record/"]' ) );
      if ( !id ) return;
      const visited = wosVisited();
      if ( visited.has( id ) ) return;
      visited.add( id );
      localStorage.setItem( WOS_VISITED_KEY , JSON.stringify( [ ...visited ] ) );
    } , true );
  }

  /* ======================================================================
   * ORCHESTRATION
   * ==================================================================== */

  let lastArticleKey = null;
  let debounceTimer = null;

  async function run () {
    if ( isArticleChildPage() ) return;   // re-checked: single-page apps change the path
    const mainDoi = findDoi();

    // Inline icons on listing pages, and on any page not already read through
    // the proxy (there, you already have access and they're just noise).
    if ( isListingPage() || !onProxy() ) decorateLinks();
    if ( !skipFloatingButtons() && mainDoi ) showFloatingButtons( mainDoi );
    if ( BESIDE_STORE ) return;   // the extension does the rest
    if ( isWos() ) paintWosVisited();

    if ( isListingPage() ) {
      if ( prmaConfigured() ) paintListing();
      return;
    }

    // Only real article pages get a lookup and badge.
    if ( !mainDoi && !hasArticleMeta() ) return;
    if ( !prmaConfigured() ) { showBadge( "setup" ); return; }

    const title = detectTitle();
    const key = ( mainDoi || "" ) + "|" + norm( title );
    if ( !title || key === lastArticleKey ) return;
    lastArticleKey = key;
    try {
      const [ exists ] = await lookup( [ { title , doi: mainDoi || "" } ] );
      paintArticle( title , exists );
      beginWatching();
    } catch ( e ) {
      badgeForError( e );   // not retried until settings are saved or the page changes
    }
  }

  function schedule () {
    clearTimeout( debounceTimer );
    debounceTimer = setTimeout( run , 700 );
  }

  // Re-ask about everything already painted, then run the normal flow.
  async function repaint () {
    lastArticleKey = null;
    existsCache.clear();
    const marked = Array.from( document.querySelectorAll( "a[data-prma-exists]" ) );
    if ( marked.length ) {
      try {
        const answers = await lookup( marked.map( a => ( { title: ( a.innerText || "" ).trim() , doi: a.dataset.prmaDoi || "" } ) ) );
        marked.forEach( ( a , i ) => a.setAttribute( "data-prma-exists" , String( answers[ i ] ) ) );
      } catch ( e ) { console.warn( "[PRMA DOI Button]" , e.message ); }
    }
    run();
  }

  /* Live status: poll /api/version (changes whenever the library does) while
   * this tab is visible and has painted a real result, and repaint when it moves. */

  let prmaVersion = null;
  let watching = false;
  let pollTimer = null;

  function beginWatching () {
    if ( watching ) return;
    watching = true;
    syncPolling();
  }

  function syncPolling () {
    const shouldPoll = watching && prmaConfigured() && document.visibilityState === "visible";
    if ( shouldPoll && !pollTimer ) {
      pollVersion();
      pollTimer = setInterval( pollVersion , POLL_MS );
    } else if ( !shouldPoll && pollTimer ) {
      clearInterval( pollTimer );
      pollTimer = null;
    }
  }

  async function pollVersion () {
    let v;
    try { v = ( await prmaRequest( "GET" , "/api/version" ) ).version; }
    catch ( e ) { return; }   // offline: stay quiet, try again next tick
    if ( v == null ) return;
    if ( prmaVersion === null ) { prmaVersion = v; return; }
    if ( v !== prmaVersion ) { prmaVersion = v; repaint(); }
  }

  /* ======================================================================
   * SETTINGS DIALOG
   * ==================================================================== */

  function openSettings () {
    if ( document.getElementById( "prma-settings-host" ) ) return;
    const host = document.createElement( "div" );
    host.id = "prma-settings-host";
    const root = host.attachShadow( { mode: "closed" } );
    root.innerHTML = `
      <style>
        .back { position: fixed; inset: 0; z-index: 2147483647; background: rgba(0,0,0,.35);
                display: flex; align-items: center; justify-content: center;
                font: 14px/1.4 system-ui, -apple-system, sans-serif; color: #111; }
        form  { background: #fff; width: min(440px, 92vw); padding: 20px 22px; border-radius: 10px;
                box-shadow: 0 12px 40px rgba(0,0,0,.3); }
        h2    { margin: 0 0 14px; font-size: 17px; }
        label { display: block; margin: 12px 0 4px; font-weight: 600; }
        input { box-sizing: border-box; width: 100%; padding: 7px 9px; font: inherit;
                border: 1px solid #bbb; border-radius: 6px; }
        small { display: block; color: #555; margin-top: 4px; }
        .tip  { margin: 14px 0 0; padding: 8px 10px; background: #eff6ff; border-radius: 6px; color: #1e3a8a; }
        .status { min-height: 20px; margin-top: 10px; }
        .ok { color: #15803d; } .bad { color: #b91c1c; }
        .row  { display: flex; gap: 8px; margin-top: 12px; }
        .row .grow { flex: 1; }
        button { font: inherit; padding: 6px 14px; border-radius: 6px; border: 1px solid #bbb;
                 background: #f4f4f5; cursor: pointer; }
        button[type=submit] { background: #2563eb; border-color: #2563eb; color: #fff; }
      </style>
      <div class="back">
        <form>
          <h2>PRMA settings</h2>
          <label for="base">PRMA address</label>
          <input id="base" name="base" placeholder="https://prma.example.org" autocomplete="off" spellcheck="false">
          <label for="key">API key</label>
          <input id="key" name="key" type="password" autocomplete="off" spellcheck="false">
          <small>Make one on PRMA's API keys screen; a user key is enough. Both are kept only in
            <span class="store">this browser's userscript storage</span>.</small>
          <label for="proxy">Library proxy</label>
          <input id="proxy" name="proxy" autocomplete="off" spellcheck="false">
          <small>Your library's EZproxy <code>login?url=</code> prefix. Leave blank for no library button.</small>
          <p class="tip">After you click Test, your userscript manager may ask whether this script
            can reach your PRMA server. Choose <b>Always allow domain</b>.</p>
          <div class="status" role="status"></div>
          <div class="row">
            <button type="button" data-act="test">Test</button>
            <span class="grow"></span>
            <button type="button" data-act="cancel">Cancel</button>
            <button type="submit">Save</button>
          </div>
        </form>
      </div>`;
    // The template stays static (no interpolation); the extension build
    // swaps in its own wording here.
    if ( IN_EXTENSION ) {
      root.querySelector( ".store" ).textContent = "PRMA References' settings (the same as on its Options page)";
      root.querySelector( ".tip" ).remove();
    }

    const form = root.querySelector( "form" );
    const status = root.querySelector( ".status" );
    form.base.value = settings.prmaBase;
    form.key.value = settings.prmaKey;
    form.proxy.value = settings.proxyBase;

    const say = ( text , cls ) => { status.textContent = text; status.className = "status " + ( cls || "" ); };
    const close = () => { host.remove(); document.removeEventListener( "keydown" , onKey , true ); };
    const onKey = e => { if ( e.key === "Escape" ) close(); };
    document.addEventListener( "keydown" , onKey , true );
    root.querySelector( ".back" ).addEventListener( "click" , e => { if ( e.target.classList.contains( "back" ) ) close(); } );
    root.querySelector( '[data-act="cancel"]' ).addEventListener( "click" , close );

    // Read and check the form; returns the settings or null (after saying why).
    const readForm = () => {
      const prmaBase = normalizeBase( form.base.value );
      const proxyBase = normalizeProxy( form.proxy.value );
      if ( prmaBase === null ) { say( "That PRMA address isn't a URL." , "bad" ); return null; }
      if ( proxyBase === null ) { say( "That library proxy isn't a URL." , "bad" ); return null; }
      return { prmaBase , prmaKey: form.key.value.trim() , proxyBase };
    };

    root.querySelector( '[data-act="test"]' ).addEventListener( "click" , async () => {
      const next = readForm();
      if ( !next ) return;
      if ( !next.prmaBase || !next.prmaKey ) { say( "Enter the address and the key first." , "bad" ); return; }
      say( "Testing\u2026" );
      try {
        const v = await prmaRequest( "GET" , "/api/version" , null , next );
        say( `Connected: ${ v.papers } papers in the library.` , "ok" );
      } catch ( e ) {
        say( e.kind === "key" ? "PRMA rejected that API key." :
          e.kind === "unreachable" ? ( IN_EXTENSION ? "Couldn't reach PRMA at that address." :
            "Couldn't reach PRMA at that address. If your userscript manager " +
            "was told to forbid it, allow the domain in this script's Settings tab." ) : e.message , "bad" );
      }
    } );

    form.addEventListener( "submit" , async e => {
      e.preventDefault();
      const next = readForm();
      if ( !next ) return;
      await saveSettings( next );
      close();
      existsCache.clear();
      lastArticleKey = null;
      prmaVersion = null;
      document.querySelectorAll( "[data-prma-exists]" ).forEach( el => el.removeAttribute( "data-prma-exists" ) );
      syncPolling();
      run();
    } );

    document.documentElement.appendChild( host );
    ( settings.prmaBase ? form.key : form.base ).focus();
  }

  /* ======================================================================
   * RIGHT-CLICK MENU (inside PRMA References only)
   *
   * The extension's background adds the copy items to the right-click menus of
   * the page and of the toolbar button and sends the click here, because this is
   * where the page, the DOI detection and the PRMA request code are.
   *   Copy DOI   the DOI of the selected text, else the link under the pointer,
   *              else the page's own paper.
   *   Copy DOI Link    the same as a https://doi.org/ address.
   *   Copy Proxy Link  that address through the library proxy; with no DOI, the
   *              link's or the page's own address through it.
   *   Copy Title the title of the page's paper.
   *   Copy Cit   the in-text citation, e.g. (Smith et al., 2020), in the
   *   Copy Ref   or the full reference, in PRMA's citation style. Both need the
   *              paper to be in the library: PRMA formats from what it holds.
   * ==================================================================== */

  function normDoi ( d ) {
    return String( d || "" ).trim().replace( /^https?:\/\/(dx\.)?doi\.org\//i , "" ).replace( /^doi:\s*/i , "" ).toLowerCase();
  }

  let toastTimer = null;
  function toast ( text , bad ) {
    let box = document.getElementById( "prma-toast" );
    if ( !box ) {
      box = document.createElement( "div" );
      box.id = "prma-toast";
      box.setAttribute( "role" , "status" );
      box.style.cssText =
        "position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:2147483647;max-width:min(560px,90vw);" +
        "font:600 14px/1.35 system-ui,-apple-system,sans-serif;color:#fff;padding:9px 16px;border-radius:8px;" +
        "box-shadow:0 6px 18px rgba(0,0,0,.28);pointer-events:none;white-space:pre-wrap;word-break:break-word;";
      document.documentElement.appendChild( box );
    }
    box.style.background = bad ? "#b91c1c" : "#15803d";
    box.textContent = text;
    clearTimeout( toastTimer );
    toastTimer = setTimeout( () => box.remove() , bad ? 5000 : 2800 );
  }

  async function copyText ( text ) {
    try {
      await navigator.clipboard.writeText( text );
      return true;
    } catch ( e ) { /* page not focused or not allowed: use the old way */ }
    const ta = document.createElement( "textarea" );
    ta.value = text;
    ta.setAttribute( "readonly" , "" );
    ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;";
    document.documentElement.appendChild( ta );
    ta.select();
    let ok = false;
    try { ok = document.execCommand( "copy" ); } catch ( e ) {}
    ta.remove();
    return ok;
  }

  // The DOI a menu click is about: the selected text, else the link, else the page.
  function menuDoi ( msg ) {
    const picked = matchDoi( safeDecode( msg.selectionText || "" ) );
    if ( picked ) return cleanDoi( picked );
    if ( msg.linkUrl ) {
      const ref = refFromHref( msg.linkUrl );
      return ref && ref.doi ? ref.doi : null;
    }
    // A PDF open in the browser has no text here: its address may name the DOI.
    const own = findDoi() || ( refFromHref( location.href ) || {} ).doi;
    return own || null;
  }

  async function copyAndSay ( what , text ) {
    const copied = await copyText( text );
    toast( copied ? "Copied " + what + ": " + text.slice( 0 , 160 ) : "Couldn't copy: the browser refused." , !copied );
  }

  function menuProxyLink ( msg , doi ) {
    if ( doi ) return proxyUrlFor( { doi } );
    const url = msg.linkUrl || location.href;
    const proxy = proxyHost();
    let host = "";
    try { host = new URL( url ).hostname.toLowerCase(); } catch ( e ) {}
    // Already through the proxy: it is the link.
    return host === proxy || host.endsWith( "." + proxy ) ? url : settings.proxyBase + url;
  }

  async function menuAction ( msg ) {
    await loadSettings();
    if ( msg.prmaMenu === "title" ) {
      const title = detectTitle().replace( /\s+/g , " " );
      if ( title ) await copyAndSay( "title" , title );
      else toast( "No title found here." , true );
      return;
    }
    const doi = menuDoi( msg );
    if ( msg.prmaMenu === "proxylink" ) {
      if ( !settings.proxyBase ) toast( "Set your library proxy in the extension's settings first." , true );
      else await copyAndSay( "proxy link" , menuProxyLink( msg , doi ) );
      return;
    }
    if ( !doi ) {
      toast( msg.linkUrl && !msg.selectionText ? "No DOI in that link." : "No DOI found here." , true );
      return;
    }
    if ( msg.prmaMenu === "doi" ) {
      await copyAndSay( "DOI" , doi );
      return;
    }
    if ( msg.prmaMenu === "doilink" ) {
      await copyAndSay( "DOI link" , "https://doi.org/" + doi );
      return;
    }
    if ( !prmaConfigured() ) { toast( "Set your PRMA address and API key first (click the PRMA badge)." , true ); return; }
    try {
      const found = await prmaRequest( "GET" , "/api/papers?mode=title&limit=5&q=" + encodeURIComponent( doi ) );
      const paper = ( found.papers || [] ).find( p => normDoi( p.doi ) === normDoi( doi ) );
      if ( !paper ) { toast( "Not in your PRMA library yet: save it first.\n" + doi , true ); return; }
      const reply = await prmaRequest( "POST" , "/api/cite" , { keys: [ paper.key ] } );
      const cite = ( reply.cites || {} )[ paper.key ] || {};
      const text = msg.prmaMenu === "cite" ? cite.intext : cite.full;
      if ( !text ) { toast( "PRMA couldn't format a citation for this paper." , true ); return; }
      await copyAndSay( msg.prmaMenu === "cite" ? "cit" : "ref" , text );
    } catch ( e ) {
      toast( e && e.kind === "key" ? "PRMA rejected the API key." : "Couldn't reach PRMA." , true );
    }
  }

  function listenForMenu () {
    if ( !IN_EXTENSION ) return;
    const api = globalThis.browser || globalThis.chrome;
    if ( !api || !api.runtime || !api.runtime.onMessage ) return;
    api.runtime.onMessage.addListener( ( msg , sender , answer ) => {
      // Zotero's own messages are arrays; ours carry prmaMenu.
      if ( !msg || Array.isArray( msg ) || !/^(doi|doilink|proxylink|title|cite|ref)$/.test( msg.prmaMenu || "" ) ) return;
      answer( true );   // heard; the background asks for a page reload otherwise
      menuAction( msg );
    } );
  }

  /* ======================================================================
   * START
   * ==================================================================== */

  ( async function start () {
    listenForMenu();
    // Inside PRMA References the Options page can turn the buttons off. Then
    // step aside, so a userscript copy (if any) can still run.
    if ( IN_EXTENSION && ( await GM.getValue( "doiButtons" , true ) ) === false ) {
      document.documentElement.removeAttribute( "data-prma-doi-button" );
      return;
    }
    await loadSettings();
    const register = ( typeof GM !== "undefined" && GM.registerMenuCommand ) ||
      ( typeof GM_registerMenuCommand !== "undefined" && GM_registerMenuCommand );
    if ( register && !BESIDE_STORE ) register( "PRMA settings\u2026" , openSettings );

    if ( isBlocked() || !isAllowedPage() || isFilePage() || isArticleChildPage() ) return;
    if ( isWos() ) installWosClickCapture();
    document.addEventListener( "visibilitychange" , syncPolling );
    new MutationObserver( schedule ).observe( document.documentElement , { childList: true , subtree: true } );
    run();
  } )();
} )();
