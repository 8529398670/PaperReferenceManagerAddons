"""The Office add-in's manifest (Word, PowerPoint and Excel): GET /word/manifest.xml.

The add-in itself is plain static files under static/word/ (served by the
catch-all, with the /word/ headers from app/core/middleware.py). Word needs
a manifest that names every page and icon by its full https:// address, so
it is written per request for the address the add-in is served from:
server.public_url when set, else the Host the request came to (the dev HTTPS
proxy, scripts/word_dev.sh, or a reverse proxy in front). Office only loads
add-ins over https, so the address is always https.

One manifest works in Word, PowerPoint and Excel, on Mac, Windows and the
web: the same ribbon group, pages and functions in each, and the pages pick
the host's own document code at runtime (static/word/common.js for Word,
static/word/powerpoint.js for PowerPoint, static/word/excel.js for Excel).
It names no API requirement set, because a WordApi set would hide the add-in
in the other hosts; each page checks its host's version itself. Its labels come from
language.yaml (word.manifest.*). Not part of the API: no @route.
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape

from starlette.requests import Request
from starlette.responses import Response

from app.routes.helpers import get_config

# Fixed for good: Word knows an add-in by this id, so a new one would install
# beside the old instead of replacing it.
ADDIN_ID = "7c99597d-21df-426d-8afa-f0cf6e37beba"
# The store copy (scripts/build_office_site.py, served from the Firebase site)
# has an id of its own, so it and a sideloaded PRMA can be installed together.
STORE_ADDIN_ID = "03f58036-1910-4894-a38a-0ea45aac2026"
# The store requires the publisher name of the Partner Center account here.
STORE_PROVIDER = "Ceberous LLC"
# Icons carry ?v=ADDIN_VERSION: Office caches them by address, so a new
# version is what makes it fetch redrawn ones.
ADDIN_VERSION = "1.0.4.0"
HOST = re.compile(r"^[A-Za-z0-9.-]+(:\d{1,5})?$|^\[[0-9A-Fa-f:.]+\](:\d{1,5})?$")

# The PRMA group on the Home tab, the same in every host.
RIBBON = """        <DesktopFormFactor>
          <FunctionFile resid="Commands.Url"/>
          <ExtensionPoint xsi:type="PrimaryCommandSurface">
            <OfficeTab id="TabHome">
              <Group id="PRMA.Group">
                <Label resid="Group.Label"/>
                <Icon>
                  <bt:Image size="16" resid="Icon.16"/>
                  <bt:Image size="32" resid="Icon.32"/>
                  <bt:Image size="80" resid="Icon.80"/>
                </Icon>
                <Control xsi:type="Button" id="PRMA.Cite">
                  <Label resid="Cite.Label"/>
                  <Supertip><Title resid="Cite.Label"/><Description resid="Cite.Tip"/></Supertip>
                  <Icon><bt:Image size="16" resid="Icon.16"/><bt:Image size="32" resid="Icon.32"/><bt:Image size="80" resid="Icon.80"/></Icon>
                  <Action xsi:type="ExecuteFunction"><FunctionName>addCitation</FunctionName></Action>
                </Control>
                <Control xsi:type="Button" id="PRMA.Bibliography">
                  <Label resid="Bib.Label"/>
                  <Supertip><Title resid="Bib.Label"/><Description resid="Bib.Tip"/></Supertip>
                  <Icon><bt:Image size="16" resid="Bib.16"/><bt:Image size="32" resid="Bib.32"/><bt:Image size="80" resid="Bib.80"/></Icon>
                  <Action xsi:type="ExecuteFunction"><FunctionName>insertBibliography</FunctionName></Action>
                </Control>
                <Control xsi:type="Button" id="PRMA.Refresh">
                  <Label resid="Refresh.Label"/>
                  <Supertip><Title resid="Refresh.Label"/><Description resid="Refresh.Tip"/></Supertip>
                  <Icon><bt:Image size="16" resid="Refresh.16"/><bt:Image size="32" resid="Refresh.32"/><bt:Image size="80" resid="Refresh.80"/></Icon>
                  <Action xsi:type="ExecuteFunction"><FunctionName>refreshAll</FunctionName></Action>
                </Control>
                <Control xsi:type="Button" id="PRMA.Pane">
                  <Label resid="Pane.Label"/>
                  <Supertip><Title resid="Pane.Label"/><Description resid="Pane.Tip"/></Supertip>
                  <Icon><bt:Image size="16" resid="Gear.16"/><bt:Image size="32" resid="Gear.32"/><bt:Image size="80" resid="Gear.80"/></Icon>
                  <Action xsi:type="ShowTaskpane">
                    <TaskpaneId>PRMA.Pane</TaskpaneId>
                    <SourceLocation resid="Pane.Url"/>
                  </Action>
                </Control>
              </Group>
            </OfficeTab>
          </ExtensionPoint>
        </DesktopFormFactor>
"""

TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<OfficeApp xmlns="http://schemas.microsoft.com/office/appforoffice/1.1"
           xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
           xmlns:bt="http://schemas.microsoft.com/office/officeappbasictypes/1.0"
           xmlns:ov="http://schemas.microsoft.com/office/taskpaneappversionoverrides"
           xsi:type="TaskPaneApp">
  <Id>{id}</Id>
  <Version>{version}</Version>
  <ProviderName>{provider}</ProviderName>
  <DefaultLocale>en-US</DefaultLocale>
  <DisplayName DefaultValue="{name}"/>
  <Description DefaultValue="{description}"/>
  <IconUrl DefaultValue="{origin}/word/icons/icon-32.png?v={version}"/>
  <HighResolutionIconUrl DefaultValue="{origin}/word/icons/icon-64.png?v={version}"/>
  <SupportUrl DefaultValue="{support}"/>
  <AppDomains>
    <AppDomain>{origin}</AppDomain>
  </AppDomains>
  <Hosts>
    <Host Name="Document"/>
    <Host Name="Presentation"/>
    <Host Name="Workbook"/>
  </Hosts>
  <Requirements>
    <Sets DefaultMinVersion="1.1">
      <Set Name="AddinCommands" MinVersion="1.1"/>
      <Set Name="DialogApi" MinVersion="1.1"/>
    </Sets>
  </Requirements>
  <DefaultSettings>
    <SourceLocation DefaultValue="{origin}/word/pane.html"/>
  </DefaultSettings>
  <Permissions>ReadWriteDocument</Permissions>
  <VersionOverrides xmlns="http://schemas.microsoft.com/office/taskpaneappversionoverrides" xsi:type="VersionOverridesV1_0">
    <Hosts>
      <Host xsi:type="Document">
{ribbon}      </Host>
      <Host xsi:type="Presentation">
{ribbon}      </Host>
      <Host xsi:type="Workbook">
{ribbon}      </Host>
    </Hosts>
    <Resources>
      <bt:Images>
        <bt:Image id="Icon.16" DefaultValue="{origin}/word/icons/icon-16.png?v={version}"/>
        <bt:Image id="Icon.32" DefaultValue="{origin}/word/icons/icon-32.png?v={version}"/>
        <bt:Image id="Icon.80" DefaultValue="{origin}/word/icons/icon-80.png?v={version}"/>
        <bt:Image id="Bib.16" DefaultValue="{origin}/word/icons/bib-16.png?v={version}"/>
        <bt:Image id="Bib.32" DefaultValue="{origin}/word/icons/bib-32.png?v={version}"/>
        <bt:Image id="Bib.80" DefaultValue="{origin}/word/icons/bib-80.png?v={version}"/>
        <bt:Image id="Refresh.16" DefaultValue="{origin}/word/icons/refresh-16.png?v={version}"/>
        <bt:Image id="Refresh.32" DefaultValue="{origin}/word/icons/refresh-32.png?v={version}"/>
        <bt:Image id="Refresh.80" DefaultValue="{origin}/word/icons/refresh-80.png?v={version}"/>
        <bt:Image id="Gear.16" DefaultValue="{origin}/word/icons/gear-16.png?v={version}"/>
        <bt:Image id="Gear.32" DefaultValue="{origin}/word/icons/gear-32.png?v={version}"/>
        <bt:Image id="Gear.80" DefaultValue="{origin}/word/icons/gear-80.png?v={version}"/>
      </bt:Images>
      <bt:Urls>
        <bt:Url id="Commands.Url" DefaultValue="{origin}/word/commands.html"/>
        <bt:Url id="Pane.Url" DefaultValue="{origin}/word/pane.html"/>
      </bt:Urls>
      <bt:ShortStrings>
        <bt:String id="Group.Label" DefaultValue="{group}"/>
        <bt:String id="Cite.Label" DefaultValue="{cite}"/>
        <bt:String id="Bib.Label" DefaultValue="{bib}"/>
        <bt:String id="Refresh.Label" DefaultValue="{refresh}"/>
        <bt:String id="Pane.Label" DefaultValue="{pane}"/>
      </bt:ShortStrings>
      <bt:LongStrings>
        <bt:String id="Cite.Tip" DefaultValue="{cite_tip}"/>
        <bt:String id="Bib.Tip" DefaultValue="{bib_tip}"/>
        <bt:String id="Refresh.Tip" DefaultValue="{refresh_tip}"/>
        <bt:String id="Pane.Tip" DefaultValue="{pane_tip}"/>
      </bt:LongStrings>
    </Resources>
  </VersionOverrides>
</OfficeApp>
"""


def origin_for(request: Request) -> str:
    cfg = get_config(request)
    if cfg.url_source == "server.public_url" and cfg.url.startswith("https://"):
        return cfg.url.rstrip("/")
    host = request.headers.get("host", "")
    if not HOST.match(host):
        host = f"localhost:{request.url.port}" if request.url.port else "localhost"
    return "https://" + host


def render(origin: str, lang, *, addin_id: str = ADDIN_ID, support: str = "", provider: str = "") -> str:
    """The manifest for pages served from origin (https://host[:port])."""
    def text(key: str) -> str:
        return escape(lang.get(f"word.manifest.{key}"), {'"': "&quot;"})

    def attr(value: str) -> str:
        return escape(value, {'"': "&quot;"})

    return TEMPLATE.format(ribbon=RIBBON,
        id=addin_id, version=ADDIN_VERSION, origin=attr(origin), support=attr(support or origin + "/word/pane.html"),
        provider=attr(provider) if provider else text("provider"), name=text("name"), description=text("description"),
        group=text("group"), cite=text("cite"), bib=text("bibliography"), refresh=text("refresh"), pane=text("pane"),
        cite_tip=text("cite_tip"), bib_tip=text("bibliography_tip"), refresh_tip=text("refresh_tip"), pane_tip=text("pane_tip"),
    )


async def manifest(request: Request) -> Response:
    body = render(origin_for(request), request.app.state.language)
    return Response(body, media_type="application/xml", headers={"content-disposition": 'inline; filename="prma-word-manifest.xml"'})
